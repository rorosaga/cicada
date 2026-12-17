import hashlib
import json
import os
import re
import threading
from collections import Counter
from pathlib import Path

import yaml
from loguru import logger

from api.models.schemas import GraphLink, GraphNode, GraphResponse
from api.services import (bank_index, claim_contexts, decay_policy, entity_picture, fact_sources, graph_bubbles, list_pages,
                          logo_service, media_kinds, predicates, quiet_pages, saved_posts, same_name)
from api.services.claims import current_day, current_window, in_window, is_current, parse_claims, strip_claims_block
from api.services.id_utils import sanitize_id
from api.services.markdown_parser import load_yaml, load_yaml_file, parse, write_yaml, write_yaml_if_changed

_SUMMARY_RE = re.compile(r"^##\s+Summary\s*$", re.IGNORECASE | re.MULTILINE)


BYLINE_MAX = 120


def book_byline(fm: dict) -> str | None:
    """ROR-135 — a book page's authors for the graph's hover card ("A, B"), capped; None for every other page."""
    book = (fm or {}).get("book")
    if not isinstance(fm.get("media"), dict) or fm["media"].get("kind") != "book" or not isinstance(book, dict):
        return None
    names = [str(a).strip() for a in book.get("authors") or [] if str(a or "").strip()]
    line = ", ".join(names)
    if len(line) > BYLINE_MAX:
        line = line[: BYLINE_MAX - 1].rstrip(", ") + "…"
    return line or None


def summarize(body: str) -> str | None:
    """Return a short preview: the first non-empty line under a ``## Summary``
    heading, else the first 200 chars of the body with newlines collapsed.

    The ```claims fence is stripped first (F1 R-FX8): `claims.write_claims`
    appends it after the last section, so an empty Summary previewed as the
    fence line and a page with no heading previewed as YAML.
    """
    text = strip_claims_block(body or "").strip()
    if not text:
        return None
    m = _SUMMARY_RE.search(text)
    if m:
        rest = text[m.end():]
        for line in rest.splitlines():
            s = line.strip()
            if s.startswith("#"):
                break
            if s:
                return s[:200]
    flat = " ".join(l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#"))
    return flat[:200] or None


def content_hash(fm: dict, body: str) -> str:
    """sha1 of frontmatter JSON + body, truncated to 12 hex chars."""
    return hashlib.sha1((json.dumps(fm, sort_keys=True, default=str) + "\n" + (body or "")).encode()).hexdigest()[:12]


MAX_NODE_ALIASES = 8


def node_aliases(fm: dict) -> list[str]:
    """G136 S6 — a page's ``aliases:`` for ``GraphNode.aliases``, so the app's
    instant tier finds a node by another name before the server answers.
    Strings (and numbers) only, blanks dropped, order kept, at most
    ``MAX_NODE_ALIASES`` — the cap ``search_service`` already applies, so both
    tiers see the same eight. A hand-written scalar (``aliases: alpha``) is one
    alias, not five letters. Already inside ``content_hash`` (it hashes the
    frontmatter), so a changed alias repaints the node's delta."""
    raw = fm.get("aliases")
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    out = [str(a).strip() for a in raw
           if isinstance(a, (str, int, float)) and not isinstance(a, bool) and str(a).strip()]
    return out[:MAX_NODE_ALIASES]


def synthetic_hash(*parts) -> str:
    """Deterministic 12-hex fingerprint for a node with no file behind it.

    ``hub:*`` and ``repo:*`` nodes are derived at read time, so they have no
    frontmatter/body to hash — they used to ship ``content_hash=""``. The
    companion app's diff treats an empty hash as "assume changed" (the safe
    degradation path for an older backend), so every one of them was re-pushed
    in every single delta. Hashing their defining fields instead means they
    change exactly when they change.
    """
    joined = "\x1f".join("" if p is None else str(p) for p in parts)
    return hashlib.sha1(joined.encode()).hexdigest()[:12]


# Module-level mtime cache. The full (unfiltered) graph is expensive to build
# over ~1882 entities; keying on the entities-dir + edges-file + inbox mtimes
# means the first GET after a sleep cycle pays the scan once and every repeat is
# a dict lookup. Filters are applied on top of the cached full graph cheaply.
_CACHE: dict = {"key": None, "value": None}
#: G246: the graph with every saved post drawn (``include_posts``), its own slot so a client that asks for the rows does
#: not evict the answer everyone else reads. Without the flip (``saved_posts.HIDE_POSTS``) both slots hold the same graph.
_CACHE_ALL: dict = {"key": None, "value": None}


def reset_cache() -> None:
    """Forget both cached graphs (tests; a bank switch)."""
    for slot in (_CACHE, _CACHE_ALL):
        slot.update(key=None, value=None)


def build_graph(
    memory_path: Path,
    *,
    types: set[str] | None = None,
    statuses: set[str] | None = None,
    min_confidence: float = 0.0,
    tags: set[str] | None = None,
    include_hubs: bool = True,
    hubs_only: bool = False,
    include_posts: bool = False,
) -> GraphResponse:
    """Build the graph response, with server-side degree/flags and filtering.

    ``include_posts`` (G246): draw every saved post as a page too. By default a post nobody gave a reason to is a row
    under its list, not a node (``saved_posts``; nothing changes until its ``HIDE_POSTS`` is on)."""
    full = _build_full(Path(memory_path), include_posts=include_posts)
    return _apply_filters(
        full,
        types=types,
        statuses=statuses,
        min_confidence=min_confidence,
        tags=tags,
        include_hubs=include_hubs,
        hubs_only=hubs_only,
    )


def _photos_stamp(memory_path: Path) -> str:
    try:
        from api.services import person_photo

        stamp = person_photo.stamp(logo_service.bank_name(memory_path))
    except Exception:
        stamp = ""
    try:
        # A Messages chat's shared photo (2026-10-16) is a node's picture too: a photo stored or gone, or its link made
        # or lost (a mark, a page Sleep creates), rebuilds the graph like a people-photo fetch does.
        from api.services import messages_photos

        return f"{stamp}:{messages_photos.stamp(memory_path)}"
    except Exception:
        return stamp


#: Per page file, across builds, keyed on its stamp (speed 2026-12-04): what the build reads from a page's claims and
#: text. A rebuild after one page changed parsed every page's claims again (3 of 4.3 s on a 4,700-page bank). Compact on
#: purpose: the parsed claims themselves are ~3.6 KB each (146 MB for 40,000), so only the fields the build reads are
#: kept, and the questions that depend on the day or on other files (is a claim current, is an episode a conversation)
#: are asked again on every build. Bounded: a bank switch or a mass rewrite simply refills it.
_PAGE_READS: dict[str, tuple[int, int, "_PageRead"]] = {}
_PAGE_READS_MAX = 65536
_PAGE_READS_LOCK = threading.Lock()


class _PageRead:
    __slots__ = ("summary", "content_hash", "facts", "marks")

    def __init__(self, summary, content_hash_, facts, marks):
        self.summary = summary
        self.content_hash = content_hash_
        #: One per claim: (window, observer, context, predicate, object, id) — `claims.current_window` for the day check.
        self.facts = facts
        #: `quiet_pages.claim_marks`.
        self.marks = marks


def _read_page(f, fm: dict, body: str) -> _PageRead:
    key = str(f.path)
    with _PAGE_READS_LOCK:
        hit = _PAGE_READS.get(key)
    if hit is not None and hit[0] == f.mtime_ns and hit[1] == f.size:
        return hit[2]
    try:
        page_claims = parse_claims(body)
    except Exception:
        page_claims = []
    read = _PageRead(
        summarize(body), content_hash(fm, body),
        tuple((current_window(c), c.observer, c.context, c.predicate, c.object, c.id) for c in page_claims),
        quiet_pages.claim_marks(page_claims),
    )
    try:
        st = os.stat(f.path)
        unchanged = (st.st_mtime_ns, st.st_size) == (f.mtime_ns, f.size)
    except OSError:
        unchanged = False
    if unchanged:  # never file a read under a stamp it does not match
        with _PAGE_READS_LOCK:
            if len(_PAGE_READS) >= _PAGE_READS_MAX:
                _PAGE_READS.clear()
            _PAGE_READS[key] = (f.mtime_ns, f.size, read)
    return read


def _page_reads_of(bank: str) -> dict:
    """For `header_snapshot`: this bank's page reads as plain tuples (the snapshot holds builtins and dates only)."""
    prefix = os.path.join(bank, "entities") + os.sep
    # Only a page the bank still holds, at the version read: a removed page's words never reach the disk again.
    listed = bank_index.listing(Path(bank), "entities")
    with _PAGE_READS_LOCK:
        return {k: (m, n, r.summary, r.content_hash, r.facts, r.marks)
                for k, (m, n, r) in _PAGE_READS.items()
                if k.startswith(prefix) and tuple(listed.get(os.path.basename(k)) or ()) == (m, n)}


def _seed_page_reads(bank: str, data: dict) -> None:
    """Back after a restart. Safe as it stands: `_read_page` uses an entry only at its file's stamp."""
    prefix = os.path.join(bank, "entities") + os.sep
    with _PAGE_READS_LOCK:
        for key, row in data.items():
            if not (isinstance(key, str) and key.startswith(prefix) and isinstance(row, tuple) and len(row) == 6):
                continue
            mtime_ns, size, summary, hash_, facts, marks = row
            _PAGE_READS.setdefault(key, (mtime_ns, size, _PageRead(summary, hash_, facts, marks)))


def _keep_across_restarts() -> None:
    """Speed 2026-12-04: the first `/graph` after a restart parsed every page's claims. Kept in `header_snapshot` beside
    the headers (the same kind of bank data: a page's summary line and its facts' fields), only under this code."""
    import sys

    from api.services import claim_contexts, claims, header_snapshot, promotion

    header_snapshot.keep("graph_builder.page_reads", _page_reads_of, _seed_page_reads,
                         header_snapshot.code_mark(sys.modules[__name__], claims, quiet_pages, promotion, claim_contexts))


def _claims_loader(body: str):
    """``same_name.prime``'s claims for one page, read only if another page shares its title."""
    def load():
        try:
            return parse_claims(body)
        except Exception:  # noqa: BLE001
            return []
    return load


def _cache_key(memory_path: Path, entities_dir: Path, edges_file: Path, hubs_dir: Path) -> tuple:
    return (
        # Fingerprints, not "the newest mtime" (audit 2026-10-05 P2-9): an edit beside a future-dated page must still
        # miss the cache.
        bank_index.dir_fingerprint(entities_dir),
        _mtime_ns(edges_file),
        bank_index.dir_fingerprint(hubs_dir),
        _inbox_stamp(memory_path),
        # G59: the logo cache lives outside the bank, so a warm-up or an
        # on-demand fetch moves no other key here — without this the cached
        # response keeps every node's stale `has_logo` (and `content_hash`).
        _mtime(logo_service.meta_path(logo_service.bank_name(memory_path))),
        # G159 (review B1): the people-photo index, outside the bank too — a stored photo or a miss aging out moves
        # a node's `picture` (`person_photo.stamp`: the index's mtime plus the misses past their window).
        _photos_stamp(memory_path),
        # G246: a reason stamped on a save moves neither the pages folder nor the edges, yet it changes which posts are
        # rows; this moves only when the set of earned posts does ("" until the flip).
        saved_posts.stamp(memory_path),
        # G246: a list's page is drawn while it holds something and moves with its count (``list_pages``; "" until the flip).
        list_pages.stamp(memory_path),
        # Owner 2026-11-25: which pages sit inside which list's bubble (``graph_bubbles``).
        graph_bubbles.stamp(memory_path),
    )


def _build_full(memory_path: Path, include_posts: bool = False) -> GraphResponse:
    entities_dir = memory_path / "entities"
    edges_file = memory_path / "graph_edges.yaml"
    hubs_dir = memory_path / "hubs"

    # One listing of each folder for the whole key: the pages folder's fingerprint and the saved posts' stamp read it alike.
    with bank_index.shared_scans():
        key = _cache_key(memory_path, entities_dir, edges_file, hubs_dir)
    slot = _CACHE_ALL if include_posts else _CACHE
    if slot["key"] == key:
        return slot["value"]

    # G246: the posts drawn as a row, decided before the first node (a post's edges count toward its targets' degree).
    hidden = frozenset() if include_posts else saved_posts.hidden_ids(memory_path)
    earned = saved_posts.earned_ids(memory_path)
    # G246: a list of saved posts is a node only while it holds something (empty or renamed folders draw nothing), with the
    # count it holds; empty until the flip, so a list page is never a node before it.
    lists = list_pages.state(memory_path).drawn

    pending_ids = _load_pending_entity_ids(memory_path)
    raw_links = _load_edges(memory_path)

    # Degree from canonical edges (string endpoints at this stage).
    degree: Counter = Counter()
    for link in raw_links:
        if link.source in hidden or link.target in hidden:
            continue
        degree[link.source] += 1
        degree[link.target] += 1

    nodes: list[GraphNode] = []
    entity_ids: set[str] = set()
    # M5b claim overlay (additive): per-subject observers/contexts from valid
    # claims, plus a (subject, predicate, object) -> claim-id/context lookup that
    # tags graph edges with their backing claim. Empty when no page has claims,
    # so a claimless graph behaves exactly as before.
    subject_observers: dict[str, set[str]] = {}
    subject_contexts: dict[str, set[str]] = {}
    edge_claim_index: dict[tuple[str, str, str], tuple[str, str | None]] = {}
    all_observers: set[str] = set()
    # G-repo: read-time repo:<slug> synthetic nodes + "has repo" edges, derived
    # from each entity's declared `repos:` frontmatter — nothing persisted to
    # disk. One node per distinct repo PATH (not per entity), so two entities
    # pointing at the same checkout share a single node with an edge from each
    # owner (mirrors the hub: injection just below).
    repo_node_names: dict[str, str] = {}  # "repo:<slug>" -> display name
    repo_node_paths: dict[str, set[str]] = {}  # "repo:<slug>" -> declared paths
    repo_links: list[GraphLink] = []
    # G61 S3-a: a source's own memory node — `sources[].entity` — read-time edges like `has repo`, never persisted.
    source_links: list[GraphLink] = []
    # G59: which entities already have a cached logo. One read of a small JSON
    # index — never a fetch, never a per-node stat storm.
    try:
        logo_ids = logo_service.cached_ids(logo_service.bank_name(memory_path))
    except Exception:
        logo_ids = set()
    # C11 (G146 plan R-PE9) — the logos known to miss, so the picture precedence offers the logo rung only while a
    # fetch could still succeed. Read-only, like `logo_ids`: `/graph` never fetches.
    try:
        logo_misses = logo_service.missed_ids(logo_service.bank_name(memory_path))
    except Exception:
        logo_misses = {}
    # G159 (2026-10-09) — the people-photo index, read once: the public-profile rung is offered while not known to
    # miss, versioned once a copy is stored. Read-only, like the logo sets.
    try:
        from api.services import person_photo

        people_photos = person_photo.read_meta(logo_service.bank_name(memory_path))
    except Exception:
        people_photos = {}
    try:
        # Rung 2a (2026-10-16): each ticked Messages chat's shared photo at the page it links, read once per build.
        from api.services import messages_photos

        chat_photos = messages_photos.links(memory_path)
    except Exception:
        chat_photos = {}
    episode_kind = quiet_pages.episode_lookup(memory_path)
    # G227: the qualifier map is built from what this loop reads anyway (`same_name.prime`), keyed on the stamp taken
    # before the read — never a second listing and read of the pages.
    same_stamp = same_name.stamp_of(memory_path)
    same_rows: list[tuple] = []
    today = current_day()   # one day for the whole build
    for f in bank_index.files(memory_path, "entities"):
        fm = f.frontmatter
        eid = f.stem
        try:
            body = f.body()
        except Exception:
            continue
        try:
            read = _read_page(f, fm, body)
        except Exception:  # noqa: BLE001 - one malformed page never costs the graph its answer
            continue
        if eid in hidden:
            # A saved post drawn as a row under its list (G246): no node, no line, no degree. It still counts toward a
            # shared title (`same_name`'s map is every page's, keyed on the folder's stamp: a partial map would be what
            # the card and search read too).
            same_rows.append((eid, fm, read.summary, _claims_loader(body)))
            continue
        if list_pages.is_list(fm) and eid not in lists:
            same_rows.append((eid, fm, read.summary, _claims_loader(body)))
            continue
        entity_ids.add(eid)
        # Owner ruling 2026-10-20: a page only an import made, until the person mentions it — derived here, never stored.
        quiet = quiet_pages.dimmed(quiet_pages.is_quiet_marked(fm, read.marks, episode_kind), eid, earned)
        node_summary = read.summary
        same_rows.append((eid, fm, node_summary, _claims_loader(body)))
        try:
            for window, observer, context, predicate, obj, claim_id in read.facts:
                if not in_window(window, now=today):
                    continue  # overlay reflects currently-valid beliefs only
                if observer:
                    subject_observers.setdefault(eid, set()).add(observer)
                    all_observers.add(observer)
                if claim_contexts.is_valid(context):
                    subject_contexts.setdefault(eid, set()).add(context)
                if predicate and obj:
                    # F1 R-FX1: a value that is not a context (a `folder:` id,
                    # G60's `as of <date>`) never colours an edge.
                    edge_claim_index.setdefault(
                        (eid, predicate, obj),
                        (claim_id, context if claim_contexts.is_valid(context) else None),
                    )
        except Exception:
            pass
        # One malformed page must never cost the whole graph its answer (final review, finding 2): no picture, a ring.
        try:
            picture, _ = entity_picture.resolve_page(memory_path, eid, fm, body, page_mtime=f.mtime_ns / 1e9,
                                                     cached=logo_ids, missed=logo_misses, photos=people_photos,
                                                     chats=chat_photos)
        except Exception:
            picture = entity_picture.NOTHING
        nodes.append(
            GraphNode(
                id=eid,
                name=fm.get("name", eid.replace("-", " ").title()),
                type=fm.get("type", "concept"),
                status=fm.get("status", "active"),
                confidence=fm.get("confidence", 0.5),
                tags=fm.get("tags", []) or [],
                degree=degree.get(eid, 0),
                has_pending=eid in pending_ids,
                observers=sorted(subject_observers.get(eid, set())),
                contexts=sorted(subject_contexts.get(eid, set())),
                summary=node_summary,
                content_hash=read.content_hash,
                has_logo=eid in logo_ids,
                decay_class=decay_policy.resolve(fm)[0],
                is_owner=bool(fm.get("owner")),
                aliases=node_aliases(fm),
                picture=picture.url,
                picture_source=picture.source,
                last_referenced=entity_picture.day(fm.get("last_referenced")),
                quiet=quiet,
                byline=book_byline(fm),
                member_count=lists[eid].count if eid in lists else 0,
                media_kind=media_kinds.kind_of(fm),
                origin=media_kinds.origin_of(fm) if media_kinds.kind_of(fm) else None,
                media_channel=media_kinds.channel_of(fm) if media_kinds.kind_of(fm) else None,
            )
        )
        raw_sources = fm.get("sources")
        for src in raw_sources if isinstance(raw_sources, list) else []:
            # Ruling 36 D5: a proposal is never drawn until the person takes it — a saved link's where-to-check
            # proposal carries `entity:` (its saved-link page) from the moment Sleep files it.
            if not isinstance(src, dict) or fact_sources.is_proposed(src):
                continue
            target = str(src.get("entity") or "").strip()
            if target and target != eid:
                predicate = str(src.get("predicate") or "").strip() or "source"
                source_links.append(GraphLink(source=eid, target=target, label=predicate, kind="source"))
        for repo_decl in fm.get("repos") or []:
            if not isinstance(repo_decl, dict):
                continue
            repo_path = str(repo_decl.get("path", "") or "").strip()
            if not repo_path:
                continue
            display_name = Path(repo_path).name or repo_path
            repo_id = f"repo:{sanitize_id(display_name)}"
            repo_node_names.setdefault(repo_id, display_name)
            repo_node_paths.setdefault(repo_id, set()).add(repo_path)
            repo_links.append(GraphLink(source=eid, target=repo_id, label="has repo"))

    for repo_id, display_name in repo_node_names.items():
        # Paths are sorted so the hash does not depend on entity scan order.
        paths = sorted(repo_node_paths.get(repo_id, set()))
        nodes.append(
            GraphNode(
                id=repo_id,
                name=display_name,
                type="repo",
                status="active",
                confidence=1.0,
                content_hash=synthetic_hash("repo", repo_id, display_name, *paths),
            )
        )

    # Inject hub anchor nodes + `member of` edges from memory/hubs/*.md.
    hub_links: list[GraphLink] = []
    member_to_hub: dict[str, str] = {}
    if hubs_dir.exists():
        for filepath in sorted(hubs_dir.glob("*.md")):
            try:
                fm = parse(filepath).frontmatter
            except Exception:
                continue
            if fm.get("type") != "hub":
                continue
            hub_id = f"hub:{filepath.stem}"
            members = fm.get("members") or []
            # A hub's page on the graph is its members (the app draws it from these `member of` links, never from a
            # request): a hub none of whose members is a node here would open empty, so it is no node either
            # (owner 2026-12-04). Sleep's hub tier removes the file itself at its next run.
            if not any(isinstance(m, dict) and m.get("id") in entity_ids for m in members):
                continue
            nodes.append(
                GraphNode(
                    id=hub_id,
                    name=fm.get("name", filepath.stem),
                    type="hub",
                    status="active",
                    confidence=1.0,
                    tags=[],
                    degree=len(members),
                    is_hub=True,
                    member_count=int(fm.get("member_count", len(members)) or 0),
                    hub_kind=fm.get("hub_kind"),
                    # `len(members)` is in the hash because it is also the
                    # node's `degree`, and because a membership change rewrites
                    # this hub's `member of` edges — the client replaces the
                    # whole link list when the edge set moves, so the hub node
                    # should report as updated in the same delta rather than
                    # lagging a cycle behind its own edges. Note this tracks
                    # the member *count*, not identity: swapping one member for
                    # another leaves the hash unchanged, which is acceptable
                    # because the edge diff carries that change already.
                    content_hash=synthetic_hash(
                        "hub",
                        hub_id,
                        fm.get("name", filepath.stem),
                        fm.get("hub_kind"),
                        int(fm.get("member_count", len(members)) or 0),
                        len(members),
                    ),
                )
            )
            for m in members:
                mid = m.get("id") if isinstance(m, dict) else None
                if not mid or mid not in entity_ids:
                    continue
                hub_links.append(GraphLink(source=hub_id, target=mid, label="member of"))
                # First hub claiming a member wins for the gravity anchor.
                member_to_hub.setdefault(mid, hub_id)

    # Surface hubId on member entity nodes so the d3 layout can apply hub gravity.
    for node in nodes:
        if node.id in member_to_hub:
            node.hub_id = member_to_hub[node.id]

    # G227: a page whose title another page shares carries its qualifier and the name to show (`same_name`, derived
    # from the same entity files this cache is keyed on).
    same = same_name.prime(memory_path, same_rows, same_stamp)
    if same:
        for node in nodes:
            if node.id in entity_ids and (q := same.get(node.id)):
                node.qualifier, node.display_name = q, same_name.display(node.name, q)

    # Fold the server-derived fields into each entity node's content hash.
    # `degree`, `has_pending` and `hub_id` are computed here, not stored in the
    # entity file, so a change in any of them leaves `content_hash(fm, body)`
    # identical — and the companion app's `GraphDiff` would never report the
    # node as updated (the pending-clarification pulse never appeared live).
    # The file hash stays the base; the extras are folded in deterministically.
    # F1 final review: `contexts` and `summary` are derived from the file by
    # code (the valid-context filter, R-FX1; the fence strip, R-FX8), so a
    # change in THAT code left the hash still — an app that took the new body
    # kept the old satellites and YAML previews because `GraphDiff` saw no
    # change. Folding them in moves every such node exactly once.
    # Runs after hub injection (so `hub_id` is known) and before facet nodes are
    # built (they fold the parent's hash in, so they follow their subject).
    # C11: the resolved picture is derived from the logo index too (a fetch that
    # misses changes it with no page edit), so it folds in like has_logo.
    for node in nodes:
        if node.id in entity_ids:
            node.content_hash = synthetic_hash(
                node.content_hash, node.degree, node.has_pending, node.hub_id,
                node.has_logo, node.decay_class.value,
                "\x1e".join(node.contexts), node.summary,
                node.picture, node.picture_source, node.last_referenced,
                *(("quiet",) if node.quiet else ()),
                *(("qualifier", node.qualifier) if node.qualifier else ()),
                *(("byline", node.byline) if node.byline else ()),
                *(("members", node.member_count) if node.member_count else ()),
            )

    # Filter canonical edges to endpoints that exist (drops legacy dangling slugs).
    # repo:<slug> ids join valid_ids so `has repo` edges survive filtering too.
    valid_ids = entity_ids | {n.id for n in nodes if n.is_hub} | set(repo_node_names)
    links = [l for l in raw_links if l.source in valid_ids and l.target in valid_ids]
    links.extend(repo_links)
    # A source's link: only to a page that is a node, and never a second edge for a pair+label a link already draws.
    drawn = {(l.source, l.target, l.label) for l in links}
    for link in source_links:
        if link.target in entity_ids and (link.source, link.target, link.label) not in drawn:
            drawn.add((link.source, link.target, link.label))
            links.append(link)

    # G246: an earned post joined to the list it is saved in, and a folder's page to its list's page — computed here, on
    # every build, never stored (a link of the same kind as a source's, which a list of relationships skips).
    for source, target, label in list_pages.read_time_edges(memory_path, entity_ids, earned):
        if (source, target, label) not in drawn:
            drawn.add((source, target, label))
            links.append(GraphLink(source=source, target=target, label=label, kind="source"))

    # M5b: tag each edge with the backing claim's id + context when a valid claim
    # matches (subject, normalized-label, object). Additive — leaves context/
    # claim_id None when no claim backs the edge. The claim index is keyed on the
    # NORMALIZED predicate the seeder writes (e.g. "depends-on"), but raw edge
    # labels are free-form ("depends on"), so normalize the label through the same
    # predicate map before the lookup — otherwise every multi-word edge misses.
    if edge_claim_index:
        normalize = predicates.load_normalizer(memory_path)
        for link in links:
            hit = edge_claim_index.get(
                (link.source, normalize(link.label), link.target)
            )
            if hit:
                link.claim_id, link.context = hit[0], hit[1]

    links.extend(hub_links)

    # M5b: facet sub-nodes for a subject whose claims sit in >= 2 REAL contexts
    # (d2 §2c). F1 R-FX2: `general` is "no particular context" and a non-slug
    # value is not a context at all (claim_contexts), so neither is ever a
    # satellite — the owner's graph had two per annotated paper, one named after
    # a raw folder id. Each satellite is `id: "<subject>#<context>"`,
    # parentId=<subject>, joined to the parent by a short `facetOf` edge routed
    # through the existing node-click channel (the app opens the parent, R-FX3).
    facet_nodes: list[GraphNode] = []
    facet_links: list[GraphLink] = []
    node_by_id = {n.id: n for n in nodes}
    for subject, contexts in subject_contexts.items():
        facets = sorted(c for c in contexts if claim_contexts.is_facet(c))
        if len(facets) < 2 or subject not in node_by_id:
            continue
        parent = node_by_id[subject]
        for ctx in facets:
            name = claim_contexts.display_name(ctx)
            facet_nodes.append(
                GraphNode(
                    id=f"{subject}#{ctx}",
                    name=name,
                    type=parent.type,
                    status=parent.status,
                    confidence=parent.confidence,
                    is_facet=True,
                    parent_id=subject,
                    context=ctx,
                    # Facets are synthetic too — derived from the parent's
                    # claim contexts, with no file of their own. Fold the
                    # parent's own hash in so a facet moves when its subject
                    # does. (Same empty-hash re-push problem as hub:/repo:.)
                    # F1 R-FX3: the display name is folded in as well —
                    # `GraphDiff` re-pushes a node only when its hash moves, so
                    # the relabel ("engineering" → "Engineering") must move it.
                    content_hash=synthetic_hash(
                        "facet", subject, ctx, name, parent.type, parent.status,
                        parent.confidence, parent.content_hash,
                    ),
                )
            )
            facet_links.append(
                GraphLink(source=f"{subject}#{ctx}", target=subject, label="facetOf", context=ctx)
            )
    nodes.extend(facet_nodes)
    links.extend(facet_links)

    resp = GraphResponse(nodes=nodes, links=links, observers=sorted(all_observers), hidden_posts=len(hidden),
                         bubbles=graph_bubbles.build(memory_path, entity_ids))
    slot.update(key=key, value=resp)
    return resp


def _apply_filters(
    full: GraphResponse,
    *,
    types: set[str] | None,
    statuses: set[str] | None,
    min_confidence: float,
    tags: set[str] | None,
    include_hubs: bool,
    hubs_only: bool,
) -> GraphResponse:
    if (
        not types
        and not statuses
        and not tags
        and min_confidence <= 0.0
        and include_hubs
        and not hubs_only
    ):
        return full

    nodes = full.nodes
    if hubs_only:
        kept_hubs = [n for n in nodes if n.is_hub]
        hub_ids = {n.id for n in kept_hubs}
        member_ids = {
            l.target for l in full.links if l.label == "member of" and l.source in hub_ids
        }
        members = [n for n in nodes if n.id in member_ids]
        kept_nodes = kept_hubs + members
        kept_ids = {n.id for n in kept_nodes}
        kept_links = [
            l for l in full.links if l.source in kept_ids and l.target in kept_ids
        ]
        return GraphResponse(nodes=kept_nodes, links=kept_links, observers=full.observers, hidden_posts=full.hidden_posts,
                             bubbles=graph_bubbles.filtered(full.bubbles, kept_ids))

    def keep(n: GraphNode) -> bool:
        if n.is_hub:
            return include_hubs
        if types and n.type not in types:
            return False
        if statuses and n.status.value not in statuses:
            return False
        if min_confidence > 0.0 and n.confidence < min_confidence:
            return False
        if tags and not (set(n.tags) & tags):
            return False
        return True

    kept_nodes = [n for n in nodes if keep(n)]
    kept_ids = {n.id for n in kept_nodes}
    kept_links = [l for l in full.links if l.source in kept_ids and l.target in kept_ids]
    return GraphResponse(nodes=kept_nodes, links=kept_links, observers=full.observers, hidden_posts=full.hidden_posts,
                         bubbles=graph_bubbles.filtered(full.bubbles, kept_ids))


def _claim_edge_row(claim, page_stem: str) -> dict | None:
    """One claim's row in ``graph_edges.yaml``, or ``None`` (M5e Stage 5.7's rule).

    Shared by :func:`regenerate_edges_from_claims` and :func:`upsert_claim_edges`
    so the full projection Sleep writes and the per-page one a folder sync writes
    can never disagree about a row's shape (F1 R-FX7). Only an open, node-valued
    claim is an edge; closed and superseded beliefs live on in the page and git."""
    return _edge_row(edge_fields(claim), page_stem)


def edge_fields(claim) -> tuple:
    """What :func:`_claim_edge_row` reads of a claim, builtins and dates only, so a page version's claims are read once
    (``tail_reads``) and the day-dependent question (is it current) is asked again on every build."""
    return (current_window(claim), claim.object_kind, claim.subject, claim.object, claim.predicate, claim.observer,
            claim.context, claim.id, claim.valid_from)


def _edge_row(fields: tuple, page_stem: str, *, now=None) -> dict | None:
    window, object_kind, subject, obj, predicate, observer, context, claim_id, valid_from = fields
    if not in_window(window, now=now):
        return None
    if object_kind not in ("", "node"):
        return None
    source = (subject or page_stem).strip()
    target = (obj or "").strip()
    label = (predicate or "relates-to").strip()
    if not source or not target or source == target:
        return None
    return {
        "source": source,
        "target": target,
        "label": label,
        "observer": observer or "agent",
        "context": context or "general",
        "claim_id": claim_id,
        "valid_from": valid_from,
    }


def _row_key(row: dict) -> tuple:
    return (row["source"], row["target"], row["label"], row["observer"], row["context"])


def _in_claim_order(rows: list[dict]) -> list[dict]:
    """One page's claim-edge rows in claim-id order, not the order its claims are written in (G171, 2026-12-07). A
    page's claims move whenever one changes on a large page (a changed ledger line spills back at the ledger's end,
    `claims_ledger.split`), and a night's decay moved ~3,800 of the owner's: the edges file, in claim order, rewrote
    ~38,000 lines for 13 new edges. Which of two rows with one key is kept is then the lower claim id's, every time."""
    return sorted(rows, key=lambda r: (str(r.get("claim_id") or ""), _row_key(r), str(r.get("valid_from") or "")))


def regenerate_edges_from_claims(memory_path: Path) -> int:
    """Refresh the claim-derived edges in ``graph_edges.yaml`` (M5e Stage 5.7).

    Per D2 Stage 5: claim-backed edges in ``graph_edges.yaml`` are a **derived,
    valid-only** projection of the claims layer — each tagged with the backing
    claim's ``observer`` / ``context`` / ``claim_id`` / ``valid_from``. Only claims
    with a node object (``object_kind == 'node'``), an open window, and no
    ``superseded_by`` produce an edge; closed/superseded beliefs are excluded
    (they live on in the page + git for the timeline).

    CRITICAL (M5e review MUST-FIX): this runs AFTER Stage 5 / 5.5 / 5.55 have
    already written relationship, wikilink-``mentions`` and media-``about`` edges
    into the SAME file. It must therefore **merge** — it replaces only the
    claim-derived edges (rows carrying a ``claim_id``, which are the only ones
    this function ever writes) and preserves every non-claim edge verbatim.
    Replacing the file wholesale here silently destroyed the rest of the edge
    graph the first time any page carried a claim.

    Idempotent and non-destructive when there are NO claims: a bank that has not
    been consolidated yet (no ``claims`` blocks on any page) leaves the existing
    ``graph_edges.yaml`` untouched. Returns the number of claim-derived edges
    written (0 = left as-is).
    """
    entities_dir = memory_path / "entities"
    if not entities_dir.exists():
        return 0

    from api.services import tail_reads

    claim_edges: list[dict] = []
    seen: set[tuple[str, str, str, str, str]] = set()
    any_claims = False
    # Each page's claims are read once per version of the page (speed 2026-12-06, `tail_reads`); which are current is
    # asked here, today, as a parse of every page did.
    today = current_day()
    for stem, _fm, tail in tail_reads.pages(memory_path):
        if tail.facts is None:
            raise ValueError("a page's claims could not be read")
        any_claims = any_claims or bool(tail.facts)
        rows = [row for row in (_edge_row(fields, stem, now=today) for fields in tail.facts) if row is not None]
        for row in _in_claim_order(rows):
            if _row_key(row) in seen:
                continue
            seen.add(_row_key(row))
            claim_edges.append(row)

    # No claims anywhere => don't clobber a legacy/seeded edge graph.
    if not any_claims:
        return 0

    # Merge: keep every existing NON-claim edge (no ``claim_id`` tag), drop the
    # old claim-derived rows (we are about to rewrite them from the current valid
    # claim set), then append the freshly-projected claim edges. This preserves
    # relationship / mentions / media edges written earlier in the same cycle.
    edges_file = memory_path / "graph_edges.yaml"
    preserved: list[dict] = []
    if edges_file.exists():
        # Unreadable or not a mapping: written as nothing at all, as `upsert_claim_edges` does. Read as empty, it was
        # rewritten as the claim rows alone and every other edge — relationships, `mentions`, media `about`,
        # `draws on` — was gone (review 2026-10-14).
        try:
            data = load_yaml_file(edges_file) or {}
        except Exception as exc:
            logger.warning(f"graph_edges.yaml is unreadable ({type(exc).__name__}); claim edges not regenerated")
            return 0
        if not isinstance(data, dict):
            logger.warning("graph_edges.yaml is not a mapping; claim edges not regenerated")
            return 0
        for edge in data.get("edges", []) or []:
            if not isinstance(edge, dict):
                continue
            # A row this function owns is exactly one carrying ``claim_id``.
            if edge.get("claim_id"):
                continue
            preserved.append(edge)

    merged = preserved + claim_edges
    # Unchanged (most rows of a small batch): the file already holds these bytes; a rewrite is a 2 s dump.
    write_yaml_if_changed(edges_file, {"edges": merged})
    return len(claim_edges)


def upsert_claim_edges(memory_path: Path, page_ids) -> bool:
    """Re-project the claim-derived edges of just the pages ``page_ids`` names (F1 R-FX7).

    A folder sync writes paper claims (``cited-in`` the folder's project,
    ``about`` a concept) that only Sleep's Stage 5.7 used to turn into edges, so
    the owner's papers floated unattached until a cycle ran. This is
    :func:`regenerate_edges_from_claims`'s merge rule at page granularity: the
    rows it owns are those whose ``claim_id`` is a claim on one of these pages
    (open or closed — a closed claim's row must go), and they are replaced by
    those pages' open node-valued claims through the same
    :func:`_claim_edge_row`, so Stage 5.7 later writes the same rows. Every
    other row is kept verbatim — including one whose ``source`` is a named page
    but whose claim lives elsewhere. Writes nothing when the rows already match
    (no git churn on a no-change sync) and never rewrites a file it could not
    parse; a page whose claims block is corrupt owns nothing, so its rows stay.
    A row whose claim was deleted from its page outright (a hand edit, never a
    writer's path) waits for Stage 5.7. Returns True when ``graph_edges.yaml``
    was written."""
    memory_path = Path(memory_path)
    ids = sorted({str(s) for s in (page_ids or ()) if s})
    if not ids:
        return False
    owned: set[str] = set()
    fresh: list[dict] = []
    seen: set[tuple] = set()
    for stem in ids:
        page = memory_path / "entities" / f"{stem}.md"
        if not page.exists():
            continue
        try:
            body = parse(page).body
        except Exception:
            continue
        rows = []
        for claim in parse_claims(body):
            if claim.id:
                owned.add(claim.id)
            row = _claim_edge_row(claim, stem)
            if row is not None:
                rows.append(row)
        for row in _in_claim_order(rows):
            if _row_key(row) in seen:
                continue
            seen.add(_row_key(row))
            fresh.append(row)
    edges_file = memory_path / "graph_edges.yaml"
    edges: list[dict] = []
    if edges_file.exists():
        try:
            data = load_yaml_file(edges_file) or {}
        except Exception:
            return False
        if not isinstance(data, dict):
            return False
        edges = [e for e in (data.get("edges") or []) if isinstance(e, dict)]

    def mine(edge: dict) -> bool:
        return bool(edge.get("claim_id")) and edge.get("claim_id") in owned

    def canon(rows: list[dict]) -> list[str]:
        return sorted(json.dumps(r, sort_keys=True, default=str) for r in rows)

    if canon([e for e in edges if mine(e)]) == canon(fresh):
        return False
    merged = [e for e in edges if not mine(e)] + fresh
    write_yaml(edges_file, {"edges": merged})
    return True


def _load_edges(memory_path: Path) -> list[GraphLink]:
    """Load labeled edges from graph_edges.yaml — the sole canonical edge source."""
    edges_file = memory_path / "graph_edges.yaml"
    if not edges_file.exists():
        return []
    try:
        data = load_yaml_file(edges_file) or {}
    except Exception:
        return []
    return [
        GraphLink(source=e["source"], target=e["target"], label=e.get("label", "related to"))
        for e in data.get("edges", [])
        if e.get("source") and e.get("target")
    ]


def _load_pending_entity_ids(memory_path: Path) -> set[str]:
    """Entity ids referenced by any pending inbox item.

    Reads memory/inbox/ first; falls back to legacy nudges/+clarifications/ so
    the has_pending flag works both before and after the inbox migration.
    """
    ids: set[str] = set()
    inbox = memory_path / "inbox"
    dirs = [inbox] if inbox.exists() else [
        d for d in (memory_path / "nudges", memory_path / "clarifications") if d.exists()
    ]
    for d in dirs:
        for filepath in d.glob("*.md"):
            try:
                fm = parse(filepath).frontmatter
            except Exception:
                continue
            eid = str(fm.get("entity_id", "") or "")
            if eid:
                ids.add(eid)
    return ids


# ---------- mtime helpers (cache invalidation) ----------


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _dir_mtime(path: Path) -> float:
    """Max mtime across a directory's .md files + the dir itself.

    One ``os.scandir`` (audit A10) instead of ``glob`` plus a ``stat`` call per
    file: the SSE loop stamps entities, hubs and three inbox directories every
    second. The same set ``Path.glob("*.md")`` yields on Python 3.12 — hidden
    names and a directory named ``*.md`` included — and the same answer for a
    path that cannot be listed (its own mtime) or does not exist (0)."""
    try:
        latest = os.stat(path).st_mtime
    except OSError:
        return 0.0
    try:
        with os.scandir(path) as it:
            for entry in it:
                if not entry.name.endswith(".md"):
                    continue
                try:
                    m = entry.stat().st_mtime
                except OSError:
                    continue
                if m > latest:
                    latest = m
    except OSError:
        pass
    return latest


def _mtime_ns(path: Path) -> tuple[int, int]:
    """One file's ``(mtime_ns, size)`` — a write always moves it, whatever the clock says."""
    try:
        st = path.stat()
    except OSError:
        return (0, 0)
    return (st.st_mtime_ns, st.st_size)


def _inbox_stamp(memory_path: Path) -> str:
    """The inbox as a change stamp: the fingerprints of ``inbox/`` and the two
    legacy directories (``nudges/``, ``clarifications/``), joined with ``+``
    (audit 2026-10-05 P2-9)."""
    return "+".join(bank_index.dir_fingerprint(memory_path / sub)
                    for sub in ("inbox", "nudges", "clarifications"))


def _inbox_mtime(memory_path: Path) -> float:
    latest = 0.0
    for sub in ("inbox", "nudges", "clarifications"):
        m = _dir_mtime(memory_path / sub)
        if m > latest:
            latest = m
    return latest


# Public aliases for callers outside this module (e.g. sync_service) that only
# need the cheap mtime helpers, not the full cached graph build.
dir_mtime = _dir_mtime
file_mtime = _mtime
inbox_mtime = _inbox_mtime
inbox_stamp = _inbox_stamp


_keep_across_restarts()

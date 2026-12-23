# api/services/entity_merge.py
"""Merge two rich entity pages into one (the G21 primitive the inbox lacks).

Unions list frontmatter, section-merges bodies (human-prose-safe), carries the
loser's claims with their provenance and supersession history (audit
2026-10-05 P1-1), repoints graph_edges.yaml endpoints and every other page's
references loser->winner, then deletes the loser. Reversible via git.
"""
from __future__ import annotations
import contextlib
import contextvars
import json
import re
from pathlib import Path
import yaml
from loguru import logger

from api.services import entity_article, entity_body, markdown_parser, page_lock
from api.services.claims import (
    Claim, MalformedClaimsBlockError, parse_claims, strip_claims_block, write_claims,
)

_LIST_FIELDS = ("source_episodes", "tags", "related", "aliases")
#: The lists :func:`_carry_lists` leaves to the step that already carries them.
_OWN_RULE = frozenset({
    *_LIST_FIELDS,
    "sources", "sources_removed",                   # `_merge_sources`: capped, entity links repointed
    "corrections", "aliases_removed",               # `page_edits.carry_marks`
    "conversations_added", "conversations_removed", "entities_added", "entities_removed", "provider_projects",
    "repositories", "repositories_removed",         # these seven: `project_ownership.carry_on_merge`
    "kept_on",                                      # `decay_policy.merged_keeps`
    "decided",                                      # `decision_why`
    "owner_roles",                                  # only on the person's own join (`role_people`)
})


def _union(a, b):
    seen, out = set(), []
    for x in list(a or []) + list(b or []):
        if x not in seen:
            seen.add(x); out.append(x)
    return out


def _row_id(row):
    """What makes two rows of a list one: a repository or folder by its path on its device (the winner's wins), any
    other row by its whole value."""
    if isinstance(row, dict) and row.get("path"):
        return str(row.get("path")), str(row.get("device") or "")
    return json.dumps(row, sort_keys=True, default=str)


def _carry_lists(wfm: dict, lfm: dict) -> None:
    """Every list on the loser's page travels, the winner's rows first. Before this a list with no rule of its own
    (``repos:``, ``collections:``, ``paths:``) went with the page. The keys in ``_OWN_RULE`` are carried by
    their own step, which may cap them, filter them or leave them behind on purpose."""
    for key, rows in lfm.items():
        if key in _OWN_RULE or not isinstance(rows, list) or not rows:
            continue
        have = wfm.get(key)
        merged = list(have) if isinstance(have, list) else [] if have is None else [have]
        seen = {_row_id(r) for r in merged}
        for row in rows:
            if _row_id(row) not in seen:
                seen.add(_row_id(row))
                merged.append(row)
        wfm[key] = merged


def _merge_sources(winner_id: str, loser_id: str, wfm: dict, lfm: dict) -> None:
    """G61 S3-a: the loser's ``sources:`` and ``sources_removed:`` travel to the
    winner — before this a page merge silently dropped them. Deduped on the
    ``(ref, predicate)`` key (the winner's entry wins), capped as a page is, and
    an ``entity:`` link that pointed at the loser now points at the winner (one
    that would point at its own page is dropped)."""
    from api.services import fact_sources as fs

    def key(row):
        return (str(row.get("ref", "")).strip(), str(row.get("predicate") or "").strip().lower())

    candidates: list[dict] = []
    seen: set = set()
    for row in fs.as_sources(wfm.get("sources")) + fs.as_sources(lfm.get("sources")):
        if key(row) in seen:
            continue
        seen.add(key(row))
        candidates.append(row)
    # The caps hold on a merge too, and the person's own entries are the last to go: they are taken first, then
    # everyone else's while the page and each fact have room. File order is kept in the result.
    person = [r for r in candidates if (str(r.get("added_by") or fs.USER).strip() or fs.USER) == fs.USER]
    others = [r for r in candidates if r not in person]
    kept: list[dict] = []
    per: dict[str, int] = {}
    for row in person + others:
        if len(kept) >= fs.MAX_SOURCES:
            break
        pred = str(row.get("predicate") or "").strip().lower()
        if row not in person and per.get(pred, 0) >= fs.MAX_PER_PREDICATE:
            continue
        per[pred] = per.get(pred, 0) + 1
        kept.append(row)
    merged = [r for r in candidates if any(r is k for k in kept)]
    for row in merged:
        if str(row.get("entity") or "") == loser_id:
            row["entity"] = winner_id
        if str(row.get("entity") or "") == winner_id:
            row.pop("entity", None)
    if merged:
        wfm["sources"] = merged
    tombs: list[dict] = []
    seen = set()
    for row in fs._tombstones(lfm) + fs._tombstones(wfm):   # the winner's are the newer word
        if key(row) in seen:
            tombs = [t for t in tombs if key(t) != key(row)]
        seen.add(key(row))
        tombs.append(row)
    if tombs:
        wfm[fs.REMOVED_KEY] = tombs[-fs.MAX_TOMBSTONES:]


def _names(eid: str, name: str) -> set[str]:
    return {eid.lower(), (name or eid).lower()}


def _wikilink_re(old_id: str, old_name: str) -> re.Pattern:
    """``[[target]]``, ``[[target|label]]`` and ``[[target#Section]]`` — group 1
    and group 2 are kept, only the target between them is replaced."""
    targets = {old_id, old_name}
    return re.compile(r"(\[\[\s*)(?:" + "|".join(re.escape(t) for t in targets if t) + r")(\s*(?:[|#][^\]]*)?\]\])",
                      re.IGNORECASE)


def _relink(pattern: re.Pattern, new_name: str, text: str) -> tuple[str, int]:
    return pattern.subn(lambda m: f"{m.group(1)}{new_name}{m.group(2)}", text)


def append_note(body: str, note: str) -> str:
    """Append ``note`` to a page's prose — above its ```claims fence, which
    stays the page's last block (the fence's one writer, `write_claims`)."""
    prose = strip_claims_block(body)
    if prose == (body or "").strip():
        return (body or "").rstrip() + note
    return write_claims(prose.rstrip() + note, parse_claims(body, strict=True))


def _repoint_claim(c: Claim, old: set[str], old_id: str, new_id: str) -> bool:
    """Point one claim's references at ``new_id`` — its subject and a node
    object naming the old entity.
    Everything else — observer, trust, sessions, validity, supersession and
    evidence — is provenance and travels untouched. A ``page`` span that cited
    the old page keeps naming it: its offsets and hash are into THAT text, which
    git still holds; pointed at the new page it would only ever read stale."""
    changed = False
    if c.subject and c.subject.lower() in old:
        c.subject = new_id
        changed = True
    if c.object_kind != "literal" and c.object and c.object.strip().lower() in old:
        c.object = new_id
        changed = True
    return changed


def _same_as(existing: Claim | None, c: Claim, as_id: str) -> bool:
    if existing is None:
        return False
    mine = c.to_dict()
    mine["id"] = as_id
    return existing.to_dict() == mine


def _carry_claims(winner: list[Claim], loser: list[Claim], loser_id: str, loser_name: str,
                  winner_id: str) -> list[Claim]:
    """The winner's claims, then every claim the loser held (audit 2026-10-05 P1-1).

    A loser claim keeps its id, history and provenance, re-subjected to the
    winner. An id the winner already uses is kept under ``<id>-from-<loser>``
    (and the loser's own supersedes/superseded_by/premises follow the rename),
    unless the two claims are identical once re-subjected — then it is one
    claim, kept once. Nothing is reconciled or closed here: two open claims
    that disagree stay two, for Sleep's conflict stage and the person."""
    old = _names(loser_id, loser_name)
    taken = {c.id for c in winner}
    by_id = {c.id: c for c in winner}
    renames: dict[str, str] = {}
    carried: list[Claim] = []
    for c in loser:
        _repoint_claim(c, old, loser_id, winner_id)
        if c.id in taken:
            if by_id.get(c.id) is not None and by_id[c.id].to_dict() == c.to_dict():
                continue
            new_id, n = f"{c.id}-from-{loser_id}", 2
            # A merge re-run after a crash finds its own earlier copy: same claim, kept once.
            while new_id in taken and not _same_as(by_id.get(new_id), c, new_id):
                new_id, n = f"{c.id}-from-{loser_id}-{n}", n + 1
            renames[c.id] = new_id
            if new_id in taken:
                continue
            c.id = new_id
        taken.add(c.id)
        carried.append(c)
    for c in carried:
        if c.supersedes in renames:
            c.supersedes = renames[c.supersedes]
        if c.superseded_by in renames:
            c.superseded_by = renames[c.superseded_by]
        c.premises = [renames.get(p, p) for p in c.premises]
    for c in winner:
        _repoint_claim(c, old, loser_id, winner_id)
    return [*winner, *carried]


def _repoint_page(ep: Path, old: set[str], old_id: str, new_id: str, new_name: str, wikilink_re,
                  *, warn: bool = True) -> tuple[bool, dict, str]:
    """One page's references to the old entity, pointed at the new one, without
    writing: ``(changed, frontmatter, body)``. The ONE matcher — both
    :func:`repoint_references` (which writes) and :func:`merge_footprint` (which
    only asks) call it, so what a merge is predicted to touch and what it
    touches cannot drift."""
    epar = markdown_parser.parse(ep)
    efm = dict(epar.frontmatter)
    changed = False

    related = efm.get("related")
    if isinstance(related, list):
        new_related, seen_r = [], set()
        for r in related:
            if isinstance(r, str) and r.lower() in old:
                r = new_name
            dedup_key = r.lower() if isinstance(r, str) else r
            if dedup_key in seen_r:
                continue
            seen_r.add(dedup_key)
            new_related.append(r)
        if new_related != related:
            efm["related"] = new_related
            changed = True

    srcs = efm.get("sources")
    if isinstance(srcs, list):
        for src in srcs:
            if isinstance(src, dict) and str(src.get("entity") or "") == old_id:
                src["entity"] = new_id   # G61 S3-a: a source's link follows the merge
                changed = True

    try:
        page_claims = parse_claims(epar.body, strict=True)
    except MalformedClaimsBlockError:
        if warn:
            logger.warning(f"merge: {ep.stem} has an unparseable claims block; its claims keep their references")
        page_claims = []
    claims_changed = False
    for c in page_claims:
        claims_changed |= _repoint_claim(c, old, old_id, new_id)

    new_body, n_subs = _relink(wikilink_re, new_name, epar.body)
    if n_subs:
        # A renamed link is a mechanical edit: an article stamp that held before still holds (`entity_article`).
        entity_article.carry_stamp(efm, epar.body, new_body)
    if claims_changed:
        new_body = write_claims(new_body, page_claims)
    if n_subs or claims_changed:
        changed = True
    return changed, efm, new_body


def _needles(old_id: str, old_name: str) -> tuple[str, ...] | None:
    """What a page's text must hold, case folded and with its whitespace runs as one space, to name the old entity at
    all: every match :func:`_repoint_page` makes (a ``related`` entry, a source's ``entity``, a claim's subject or node
    object, a wikilink target) is one of these two strings as written. ``None`` (read every page, as before) when a
    name could be written escaped or quoted (a quote, a backslash, an unprintable character), so the test could miss."""
    out = []
    for t in (old_id, old_name):
        t = str(t or "")
        if not t:
            continue
        if any(ch in t for ch in "\"'\\") or not t.isprintable():
            return None
        out.append(" ".join(t.casefold().split()))
    return tuple(n for n in out if n) or None


#: Within :func:`reference_scan_cache` only: a page's folded text by its stamp, so a run of joins (a bring-in's)
#: reads each unchanged page once instead of once per join.
_SCAN_CACHE: contextvars.ContextVar[dict | None] = contextvars.ContextVar("entity_merge_scan_cache", default=None)


@contextlib.contextmanager
def reference_scan_cache():
    """Many joins in a row (G132's bring-in): each page's folded text is read once while it is unchanged. Exact: a page
    whose stamp moved is read again."""
    token = _SCAN_CACHE.set({})
    try:
        yield
    finally:
        _SCAN_CACHE.reset(token)


def _could_name(ep: Path, needles: tuple[str, ...]) -> bool:
    """A cheap, exact pre-test (never a false "no"): the raw text, folded, holds one of ``needles``. Anything
    unreadable answers yes, and the page is parsed as before."""
    cache = _SCAN_CACHE.get()
    try:
        st = ep.stat() if cache is not None else None
    except OSError:
        return True
    hit = cache.get(str(ep)) if cache is not None else None
    if hit is not None and hit[0] == (st.st_mtime_ns, st.st_size):
        low = hit[1]
    else:
        try:
            low = " ".join(ep.read_text(encoding="utf-8", errors="replace").casefold().split())
        except OSError:
            return True
        if cache is not None:
            cache[str(ep)] = ((st.st_mtime_ns, st.st_size), low)
    return any(n in low for n in needles)


def repoint_references(memory_path: Path, old_id: str, old_name: str, new_id: str, new_name: str,
                       *, skip: tuple[str, ...] = ()) -> list[str]:
    """Point every OTHER entity page's references at ``new_id`` before the old
    page goes: ``related:`` entries, ``[[wikilinks]]``, a source's ``entity:``
    link (G61 S3-a), and claims whose subject or node object names the old
    entity. Returns the memory-relative paths it rewrote. A page whose claims
    block will not parse keeps that block byte-for-byte (the strict-parse rule)
    and still has its frontmatter and prose repointed. The raw layer
    (``episodes/``) is never rewritten."""
    ents = Path(memory_path) / "entities"
    old = _names(old_id, old_name)
    wikilink_re = _wikilink_re(old_id, old_name)
    skip_names = {f"{s}.md" for s in (old_id, new_id, *skip)}
    needles = _needles(old_id, old_name)
    touched: list[str] = []
    for ep in sorted(ents.glob("*.md")):
        if ep.name in skip_names:
            continue
        if needles is not None and not _could_name(ep, needles):
            continue
        changed, efm, new_body = _repoint_page(ep, old, old_id, new_id, new_name, wikilink_re)
        if changed:
            markdown_parser.write(ep, efm, new_body)
            touched.append(f"entities/{ep.name}")
    return touched


def _file_may_name(path: Path, page_id: str) -> bool:
    """Could this YAML file name ``page_id``? A look at its bytes, so a merge of a page the graph never drew does not
    parse the whole graph (45,000 edges: 1.3 s a parse, two a merge, and a bring-in runs thousands of merges). Only a
    plain slug is looked for this way; any other id (YAML may write it escaped) is always a maybe."""
    if not path.exists():
        return False
    return not re.fullmatch(r"[A-Za-z0-9_-]+", page_id) or page_id.encode("ascii") in path.read_bytes()


def _edges_name(memory_path: Path, old_id: str) -> bool:
    """Does an edge in ``graph_edges.yaml`` end at ``old_id``? (:func:`repoint_edges` rewrites it exactly then.)"""
    edges_file = Path(memory_path) / "graph_edges.yaml"
    if not _file_may_name(edges_file, old_id):
        return False
    data = markdown_parser.load_yaml_file(edges_file) or {}
    return any(e.get(end) == old_id for e in data.get("edges", []) for end in ("source", "target"))


def _both_people(lfm: dict, wfm: dict) -> bool:
    return str(lfm.get("type") or "") == "person" and str(wfm.get("type") or "") == "person"


def merge_footprint(memory_path: Path, loser_id: str, winner_id: str, *, by_sleep: bool = False) -> list[str]:
    """Every memory-relative path :func:`merge_entities` would write or remove,
    computed before it runs and without writing (G183(e)): the winner, the
    loser, ``graph_edges.yaml`` when an edge names the loser, each page the
    shared matcher (:func:`_repoint_page`) would repoint, and the person's
    picture files the merge moves or removes (``entity_picture.merge_footprint``)."""
    ents = Path(memory_path) / "entities"
    lp, wp = ents / f"{loser_id}.md", ents / f"{winner_id}.md"
    lfm, wfm = markdown_parser.parse(lp).frontmatter, markdown_parser.parse(wp).frontmatter
    loser_name = str(lfm.get("name", loser_id))
    winner_name = str(wfm.get("name", winner_id))
    paths = [f"entities/{winner_id}.md", f"entities/{loser_id}.md"]
    # The person's picture files the merge moves or removes (G146), by the same plan `carry_on_merge` follows.
    from api.services import entity_picture

    paths += entity_picture.merge_footprint(memory_path, loser_id, lfm, winner_id, wfm)
    if _edges_name(memory_path, loser_id):
        paths.append("graph_edges.yaml")
    old = _names(loser_id, loser_name)
    wikilink_re = _wikilink_re(loser_id, loser_name)
    for ep in sorted(ents.glob("*.md")):
        if ep.name in (lp.name, wp.name):
            continue
        if _repoint_page(ep, old, loser_id, winner_id, winner_name, wikilink_re, warn=False)[0]:
            paths.append(f"entities/{ep.name}")
    # The loser's looks move to the winner (owner 2026-10-20: a look lives on the page of the thing it shows).
    from api.services import design_refs

    paths += [p for p in design_refs.repoint_footprint(memory_path, loser_id, winner_id) if p not in paths]
    # G230: the repository pages whose back-link names either page, or that either project lists.
    from api.services import github_repos

    paths += [f"entities/{e}.md" for e in github_repos.backlink_pages(memory_path, [loser_id, winner_id], (lfm, wfm))
              if f"entities/{e}.md" not in paths]
    # Each page's claims ledger that exists: the merge folds it in and writes it back (the loser's is removed). A ledger
    # a write creates is committed with its page (`git_service`), never left behind.
    # The loser's id keeps resolving to the winner (`page_redirects`): its table is always written by a merge.
    from api.services import page_redirects

    paths.append(page_redirects.FILE)
    # The people held in doubt, and the pages Sleep never splits (`same_name_doubts`), when this merge changes them.
    from api.services import same_name_doubts

    if same_name_doubts.fold(memory_path, loser_id, winner_id, people=_both_people(lfm, wfm) and not by_sleep, dry=True):
        paths.append(same_name_doubts.FILE)
    # The open "same as?" questions between the two pages close with the merge (`merge_closes`).
    from api.services import merge_closes

    paths += [p for p in merge_closes.footprint(memory_path, loser_id, winner_id) if p not in paths]
    from api.services import page_ledgers

    return page_ledgers.with_ledgers(memory_path, paths, existing_only=True)


def carry_in_edges(memory_path: Path, rows: list[dict]) -> int:
    """Another home's relationships (a reviewed bring-in, ruling 109), their ends already the pages here, after this
    graph's own. One already here, field for field, or from a page to itself is left out. How many were added."""
    import json

    edges_file = Path(memory_path) / "graph_edges.yaml"
    data = (markdown_parser.load_yaml(edges_file.read_text(encoding="utf-8")) or {}) if edges_file.exists() else {}
    edges = list(data.get("edges") or [])
    have = {json.dumps(e, sort_keys=True, default=str) for e in edges}
    added = 0
    for row in rows:
        key = json.dumps(row, sort_keys=True, default=str)
        if key not in have and row.get("source") != row.get("target"):
            have.add(key)
            edges.append(row)
            added += 1
    if added:
        markdown_parser.write_yaml(edges_file, {**data, "edges": edges})
    return added


def repoint_edges(memory_path: Path, old_id: str, new_id: str) -> int | None:
    """Repoint ``graph_edges.yaml`` endpoints old -> new. The number of endpoints moved, or ``None`` when nothing was
    written: no edges file, or no endpoint named ``old_id`` (G183(e): an untouched graph is never rewritten, so it
    never enters a merge's manifest — or its commit).

    Only an edge that named ``old_id`` changes, and only its ``source``/``target``: every other field — a
    claim-backed row's ``claim_id``, ``observer``, ``context``, ``valid_from`` — and every other edge stay exactly as
    they were, in their order. A moved edge is dropped only when it now runs from a page to itself (the merge made
    it, and the claim projection never draws one, ``graph_builder._claim_edge_row``) or is now identical, field for
    field, to an edge already in the file. Edges that differ in any field are never collapsed: before 2026-10-14 this
    deduped the WHOLE file by (source, target, label), which on a real bank turned a 45,786-edge file into 31,545 and
    dropped the claim fields of all but 59 of its 14,298 claim-backed rows on one merge."""
    import json

    edges_file = Path(memory_path) / "graph_edges.yaml"
    if not _file_may_name(edges_file, old_id):
        return None
    data = markdown_parser.load_yaml_file(edges_file) or {}
    edges = data.get("edges") or []

    def canon(edge: dict) -> str:
        return json.dumps(edge, sort_keys=True, default=str)

    def names_old(edge) -> bool:
        return isinstance(edge, dict) and old_id in (edge.get("source"), edge.get("target"))

    if not any(names_old(e) for e in edges):
        return None
    kept_keys = {canon(e) for e in edges if isinstance(e, dict) and not names_old(e)}
    repointed = 0
    out = []
    for e in edges:
        if not names_old(e):
            out.append(e)
            continue
        moved = dict(e)
        for end in ("source", "target"):
            if moved.get(end) == old_id:
                moved[end] = new_id
                repointed += 1
        if moved.get("source") == moved.get("target"):
            continue
        key = canon(moved)
        if key in kept_keys:
            continue
        kept_keys.add(key)
        out.append(moved)
    data["edges"] = out
    markdown_parser.write_yaml(edges_file, data)   # atomic: tens of thousands of rows on a real bank
    return repointed


@page_lock.locked
def rename_references(memory_path: Path, old_id: str, old_name: str, new_id: str, new_name: str) -> list[str]:
    """After a page moved from ``old_id`` to ``new_id`` (the inbox's
    keep-the-cleaner-name merge): its own claims, ``related`` and wikilinks
    that named the old id, its uploaded picture's file, the graph's edges, and
    every other page's references. Returns the memory-relative paths written."""
    page = Path(memory_path) / "entities" / f"{new_id}.md"
    parsed = markdown_parser.parse(page)
    fm, body = dict(parsed.frontmatter), parsed.body
    # G146: the person's uploaded picture lives at a path derived from the id, so it moves with the page — first, as the
    # page has already moved and a corrupt claims block below raises.
    from api.services import entity_picture

    picture_paths = entity_picture.carry_on_rename(memory_path, old_id, new_id, fm)
    own = parse_claims(body, strict=True)
    old = _names(old_id, old_name)
    changed = False
    for c in own:
        changed |= _repoint_claim(c, old, old_id, new_id)
    before = body
    body, n = _relink(_wikilink_re(old_id, old_name), new_name, body)
    if n:
        entity_article.carry_stamp(fm, before, body)
    if changed:
        body = write_claims(body, own)
    self_names = old | _names(new_id, new_name)
    if isinstance(fm.get("related"), list):
        related = [r for r in fm["related"] if not (isinstance(r, str) and r.lower() in self_names)]
        if related != fm["related"]:
            fm["related"] = related
            changed = True
    paths = []
    if changed or n:
        markdown_parser.write(page, fm, body)
        paths.append(f"entities/{new_id}.md")
    paths += picture_paths
    if repoint_edges(memory_path, old_id, new_id) is not None:
        paths.append("graph_edges.yaml")
    # The old id keeps resolving to the renamed page (`page_redirects`).
    from api.services import page_redirects

    if page_redirects.add(memory_path, old_id, new_id):
        paths.append(page_redirects.FILE)
    return paths + repoint_references(memory_path, old_id, old_name, new_id, new_name)


@page_lock.locked
def merge_entities(memory_path: Path, loser_id: str, winner_id: str,
                   *, author: str = "user", by_sleep: bool = False) -> dict:
    """Fold ``loser_id`` into ``winner_id`` and delete the loser's page.

    Returns ``paths``: every memory-relative path written or removed, so the
    caller commits exactly those (a merge is one writer's change).

    ``by_sleep``: Sleep's own join with no word of the person's behind it (the dedup sweep). Every other merge of two
    people is the person's word that they are one (their merge, their answer, their words on the record), and marks the
    page as one Sleep never splits (`same_name_doubts.one`); Sleep's own join does not bind Sleep that way."""
    if loser_id == winner_id:
        raise ValueError(f"cannot merge an entity into itself: {winner_id}")
    ents = memory_path / "entities"
    lp, wp = ents / f"{loser_id}.md", ents / f"{winner_id}.md"
    if not lp.exists() or not wp.exists():
        raise FileNotFoundError(f"merge needs both pages: {loser_id}, {winner_id}")
    if lp.samefile(wp):
        # Two ids for one file (a case-insensitive disk): deleting the "loser"
        # would delete the page itself.
        raise ValueError(f"cannot merge an entity into itself: {loser_id} is {winner_id}")

    lpar, wpar = markdown_parser.parse(lp), markdown_parser.parse(wp)
    lfm, wfm = dict(lpar.frontmatter), dict(wpar.frontmatter)
    from api.services import list_pages

    if list_pages.is_list(lfm) or list_pages.is_list(wfm):
        # G246 (ruling 81): a list's page stands for the list itself, whose address (`list:`) would be orphaned.
        raise ValueError(f"a list's own page is never merged: {loser_id}, {winner_id}")
    winner_name = str(wfm.get("name", winner_id))
    loser_name = str(lfm.get("name", loser_id))
    # G230: the repository pages whose back-link (`github.projects`) this merge changes, read before anything moves.
    from api.services import github_repos

    repo_pages = github_repos.backlink_pages(memory_path, [loser_id, winner_id], (lfm, wfm))

    # strict, both sides: a corrupt block must abort the merge — a lenient parse
    # would read as "no claims", and the rewrite (winner) or the delete (loser)
    # below would destroy it.
    winner_claims = parse_claims(wpar.body, strict=True)
    loser_claims = parse_claims(lpar.body, strict=True)

    from api.services import alias_policy

    # The loser's aliases are NEW names of the winner: a reference or a pronoun the loser carried never travels
    # (G169, 2026-10-29) — what the winner already lists stays as it is.
    lfm["aliases"] = alias_policy.keep(lfm.get("aliases")) if isinstance(lfm.get("aliases"), list) else lfm.get("aliases")
    if isinstance(lfm.get("aliases"), list):
        # A title outranks an alias (`wrong_aliases.title_of_other_page`): a name the loser listed that is another live
        # page's own title is that page's, and does not travel to the winner as one of its names.
        from api.services import wrong_aliases

        wtype = str(wfm.get("type") or "")
        lfm["aliases"] = [a for a in lfm["aliases"] if not wrong_aliases.title_of_other_page(
            memory_path, winner_id, a, wtype, exclude=(loser_id,))]
    for f in _LIST_FIELDS:
        merged = _union(wfm.get(f), lfm.get(f))
        if merged:
            wfm[f] = merged
    if isinstance(wfm.get("aliases"), list):
        wfm["aliases"] = [a for a in wfm["aliases"] if str(a).lower() != winner_name.lower()]
        if not wfm["aliases"]:
            wfm.pop("aliases")
    # The merged page never lists itself, or the page it absorbed, as related.
    self_names = _names(winner_id, winner_name) | _names(loser_id, loser_name)
    if isinstance(wfm.get("related"), list):
        wfm["related"] = [r for r in wfm["related"] if not (isinstance(r, str) and r.lower() in self_names)]
        if not wfm["related"]:
            wfm.pop("related")
    # The loser's name stays findable: a later mention of it resolves here.
    if loser_name.lower() != winner_name.lower() and alias_policy.admits(loser_name):
        aliases = list(wfm.get("aliases") or [])
        if loser_name.lower() not in {str(a).lower() for a in aliases}:
            wfm["aliases"] = [*aliases, loser_name]
    _merge_sources(winner_id, loser_id, wfm, lfm)
    _carry_lists(wfm, lfm)
    # G198: both pages' pinned corrections and removed aliases travel to the winner, and an alias either page had
    # removed is not unioned back in (the loser's own name included).
    from api.services import page_edits

    page_edits.carry_marks(wfm, lfm)
    # Ruling 45: the person's word on a project — mine / not mine, their description, conversations tied or untied by
    # hand, a provider's project id — survives a merge.
    from api.services import project_ownership

    project_ownership.carry_on_merge(wfm, lfm)
    # G147: the person's "keep" answers on either page count for the merged one.
    from api.services import decay_policy

    kept = decay_policy.merged_keeps(wfm, lfm)
    if kept:
        wfm[decay_policy.KEPT_ON_KEY] = kept
    # G274: the relation a page with no name stood for ("Partner") is now held by the person it was folded into, so the next
    # "my partner" reaches them instead of a new page and a new question.
    from api.services import role_people

    if not by_sleep and str(wfm.get("type") or "") == "person":
        held = role_people.roles_of(wfm)
        roles = [*held, *(r for r in role_people.roles_of(lfm) if r not in held)]
        if roles != held:
            wfm[role_people.ROLES_KEY] = roles
    # G146: the person's own picture choice travels when the winner has none of its own (its file moves to the
    # winner's id); a loser's upload the winner's own choice outranks is removed — git keeps it. The file is copied
    # beside the winner's write and the loser's removed beside its page's: some doors have no rollback.
    from api.services import entity_picture

    picture = entity_picture.carry_on_merge(memory_path, loser_id, lfm, winner_id, wfm)
    wfm["confidence"] = max(float(wfm.get("confidence", 0) or 0),
                            float(lfm.get("confidence", 0) or 0))
    # Mentioned most recently on either page: a merge must not make the
    # surviving page look staler than what it absorbed (decay reads this).
    last = [v for v in (wfm.get("last_referenced"), lfm.get("last_referenced")) if v]
    if last:
        wfm["last_referenced"] = max(last, key=str)
    # And read most recently: a silence the loser's mention proves is still the merged page's to charge.
    learned = [str(v)[:10] for v in (wfm.get("learned_on"), lfm.get("learned_on")) if v]
    if learned:
        wfm["learned_on"] = max(learned)
    # G118 slice 4: what Sleep decided on either page, and why, stays with the merged page (oldest first).
    from api.services import decision_why

    decided = sorted([*decision_why.page_rows(lfm), *decision_why.page_rows(wfm)], key=lambda r: r.get("at", ""))
    if decided:
        wfm.pop(decision_why.PAGE_KEY, None)
        for row in decided:
            decision_why.add_to_page(wfm, row)

    # Section-merge loser body into winner (human-safe: never drop winner prose).
    # merge_sections_human_safe needs the STRUCTURED new_fields shape, so convert
    # the loser's sections via sections_to_fields (a raw sections dict merges nothing).
    # Both bodies are merged claims-stripped so a fence can never end up
    # mid-section; the claims are re-attached below as one block.
    winner_sections = entity_body.parse_sections(strip_claims_block(wpar.body))
    human = entity_body.has_human_prose(wfm, winner_sections)
    loser_sections = entity_body.parse_sections(strip_claims_block(lpar.body))
    loser_fields = entity_body.sections_to_fields(loser_sections)
    merged_sections = entity_body.merge_sections_human_safe(
        winner_sections, loser_fields, human_edited=human)
    # Preserve any non-canonical (human-authored) loser sections too — the
    # structured merge only carries the canonical fields. If the winner
    # already has a same-titled custom section with different content,
    # append rather than silently dropping the loser's content.
    for title, content in loser_sections.items():
        if not title or title in entity_body.CANONICAL_SECTIONS:
            continue
        content = (content or "").strip()
        if not content:
            continue
        existing = (merged_sections.get(title) or "").strip()
        if not existing:
            merged_sections[title] = content
        elif content not in existing:
            merged_sections[title] = existing + "\n\n" + content
        # identical content: keep winner's, no dup
    # The loser's `## Article` (G194). Canonical, so neither loop above carries it. A person's article (a hand-written
    # one, or a machine one edited since its stamp) is never lost: it joins the winner's Article, after the winner's
    # own, which makes the winner's prose the person's too (its stamp no longer matches: additive-only from now on).
    # A machine article is not carried: it was compiled from the loser's record, which merged in above, and the
    # winner's next article is rewritten from the merged record; git keeps the loser's page.
    loser_article = (loser_sections.get(entity_article.SECTION) or "").strip()
    if loser_article and not entity_article.stamped(lfm, loser_sections):
        winner_article = (merged_sections.get(entity_article.SECTION) or "").strip()
        if loser_article not in winner_article:
            merged_sections[entity_article.SECTION] = (
                f"{winner_article}\n\n{loser_article}" if winner_article else loser_article)
            if not (merged_sections.get("Summary") or "").strip():
                merged_sections["Summary"] = (loser_sections.get("Summary") or "").strip()
            merged_sections = {t: merged_sections[t] for t in sorted(
                merged_sections, key=lambda t: -1 if not t else entity_body.CANONICAL_SECTIONS.index(t)
                if t in entity_body.CANONICAL_SECTIONS else len(entity_body.CANONICAL_SECTIONS))}
    elif loser_article:
        logger.info(f"merge: {loser_id}'s machine article is not carried; {winner_id}'s next article is written "
                    "from the merged record")
    new_body = "\n\n".join(f"## {t}\n{c}" if t else c
                           for t, c in merged_sections.items() if c).strip()
    # A wikilink to the loser inside the merged prose now names this page.
    relinked, _n = _relink(_wikilink_re(loser_id, loser_name), winner_name, new_body)
    if _n:
        entity_article.carry_stamp(wfm, new_body, relinked)
    new_body = relinked
    all_claims = _carry_claims(winner_claims, loser_claims, loser_id, loser_name, winner_id)
    if all_claims:
        new_body = write_claims(new_body, all_claims)
    placed = entity_picture.copy_on_merge(memory_path, picture)
    try:
        markdown_parser.write(wp, wfm, new_body)
    except BaseException:
        if placed is not None:
            placed.unlink(missing_ok=True)   # no page names it
        raise
    paths = [f"entities/{winner_id}.md", *picture.paths]

    repointed = repoint_edges(memory_path, loser_id, winner_id)
    if repointed is not None:
        paths.append("graph_edges.yaml")

    # Repoint OTHER entities' references to the loser before it's deleted —
    # otherwise they become dangling references that accumulate across dedup runs.
    others = repoint_references(memory_path, loser_id, loser_name, winner_id, winner_name)
    paths.extend(others)

    # The loser's looks now show on the winner: their records name it and its `## Looks` section lists them.
    from api.services import design_refs

    paths += [p for p in design_refs.repoint(memory_path, loser_id, winner_id) if p not in paths]

    # The merge answers "Is A the same as B?": the open question between these two pages closes in this same change
    # (`merge_closes`, owner 2026-11-06), on every door that merges. Read before the loser's page is gone.
    from api.services import merge_closes

    paths += [p for p in merge_closes.close(memory_path, loser_id, winner_id) if p not in paths]

    from api.services import settle_guard

    settle_guard.writing(lp)   # inside a Sleep settle: the loser's page as it is now is its picture (`settle_guard`)
    lp.unlink()
    settle_guard.wrote(lp, None)
    entity_picture.drop_on_merge(memory_path, picture)
    paths.append(f"entities/{loser_id}.md")
    # Old links and ids that name the loser keep resolving: to the winner (`page_redirects`).
    from api.services import page_redirects

    if page_redirects.add(memory_path, loser_id, winner_id):
        paths.append(page_redirects.FILE)
    # G230: each repository page names the merged project, never the page that is gone (its projects re-derived).
    if repo_pages:
        paths += [p for p in github_repos.sync_backlinks(memory_path, repo_pages) if p not in paths]
    # The loser's ledgers were read with its page (`markdown_parser.parse` folds them in) and what they held now sits on the
    # winner's page or its ledgers; git keeps the loser's files.
    from api.services import page_ledgers

    paths += page_ledgers.remove(lp)
    # 2026-11-23: a pair of people held in doubt (`same_name_doubts`) that this merge settles is gone, the loser's other
    # doubts are now the winner's, and a person page something was folded into is one Sleep never splits again.
    from api.services import same_name_doubts

    if same_name_doubts.fold(memory_path, loser_id, winner_id, people=_both_people(lfm, wfm) and not by_sleep):
        paths.append(same_name_doubts.FILE)
    return {"winner": winner_id, "merged_source_episodes": len(wfm.get("source_episodes", [])),
            "merged_claims": len(all_claims) - len(winner_claims),
            "repointed_edges": repointed or 0, "repointed_refs": len(others), "paths": paths}

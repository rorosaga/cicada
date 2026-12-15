"""Stage 5.6 — regenerate the hub tier (`hubs/*.md`) and root `_index.md`.

Hubs are *persisted markdown files*, not render-time virtual nodes, so a small
LLM can ``cat`` them while traversing the filesystem without the API (see
docs/design/hubs-and-traversal.md). Two hub kinds:

- type hubs   — one per non-empty entity type (people, projects, tools, ...).
- tag hubs    — one per tag shared by >= ``hub_tag_min_members`` active entities.

Each hub carries its member list TWICE: a structured ``members:`` list in the
frontmatter (for API-side consumers using real pyyaml) and a wikilinked bullet
list in the BODY (the MCP flat parser cannot read nested YAML, so it returns the
body verbatim). Generation is fully deterministic — no LLM calls — so it is
free to run every sleep cycle.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from api.config import Settings
from api.services import inbox_service, markdown_parser, saved_posts
from api.services import private_store
from api.services.claims import strip_claims_block
from api.services.id_utils import provenance_tags

# type -> (hub file stem, friendly display name). Order drives _index.md listing.
TYPE_HUBS: list[tuple[str, str, str]] = [
    ("person", "people", "People & Contacts"),
    ("project", "projects", "Projects"),
    ("company", "companies", "Companies"),
    ("concept", "concepts", "Concepts"),
    ("tool", "tools", "Tools"),
    ("deadline", "deadlines", "Deadlines"),
    ("skill", "skills", "Skills"),
    ("location", "places", "Places"),
    ("directory", "directories", "Directories"),
    ("media", "media", "Media"),
]

_ARCHIVED_STATUSES = {"archived", "dropped"}


def _one_line_summary(body: str, limit: int = 140) -> str:
    """Derive a one-line blurb from an entity body without an LLM call.

    Prefers the ``## Summary`` section of a v2-layout page; otherwise unwraps
    wikilinks, strips markdown noise, collapses whitespace, takes the first
    sentence, and truncates to ``limit`` chars.
    """
    # F1 R-FX8 — the claims fence follows the last section; unstripped, a
    # Summary-only page's blurb (or a page with no Summary) read as YAML.
    body = strip_claims_block(body or "")
    if body and "## Summary" in body:
        try:
            from api.services.entity_body import parse_sections
            summary = (parse_sections(body).get("Summary") or "").strip()
            if summary:
                body = summary
        except Exception:
            pass
    text = re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", body or "")
    text = re.sub(r"[#>*`_-]", " ", text)
    text = " ".join(text.split())
    if not text:
        return ""
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return (first[:limit] + "…") if len(first) > limit else first


def _topic_tags(fm: dict) -> list[str]:
    """A page's tags that may gather it into a tag hub: every tag but its provenance (``id_utils.provenance_tags``).

    A playlist, board, collection or bookmark folder is where a save came from — the page's ``folder:`` /
    ``collections:`` — and so are its media type, kind and origin: none is a topic (owner 2026-10-19). Pages written
    before still carry those tags, so the hub tier leaves them out and a bank's list and provenance hubs go at its
    next Sleep; ``list_hub_repair`` also takes the list tags off the pages.
    """
    drop = provenance_tags(fm)
    return [str(t) for t in (fm.get("tags", []) or []) if t and str(t) not in drop]


def _is_list_page(fm: dict) -> bool:
    media = fm.get("media")
    return isinstance(media, dict) and media.get("kind") == "list"


def _load_active_entities(entities_dir: Path) -> tuple[list[dict], int]:
    """Return (member-eligible entities, total entity count incl. archived).

    Each eligible entity dict carries id/name/type/confidence/tags/summary.
    Archived/dropped entities are excluded from membership but still counted.
    """
    members: list[dict] = []
    total = 0
    if not entities_dir.exists():
        return members, total
    # G246: a saved post nobody gave a reason to is a row under its list, so it is no member of a hub (an earned one is,
    # like any page); a list's own page is no member either — a list is never a hub (2026-10-19). Still counted below.
    hidden = saved_posts.hidden_ids(entities_dir.parent)
    # Each page is read once per version of it (speed 2026-12-06, `tail_reads`): its header from `bank_index`, its
    # summary line from what the tail kept.
    from api.services import tail_reads

    for stem, fm, tail in tail_reads.pages(entities_dir.parent):
        total += 1
        fm = fm or {}
        status = str(fm.get("status", "active") or "active").lower()
        if status in _ARCHIVED_STATUSES or stem in hidden or _is_list_page(fm):
            continue
        members.append({
            "id": stem,
            "name": str(fm.get("name", stem.replace("-", " ").title())),
            "type": str(fm.get("type", "concept") or "concept"),
            "confidence": float(fm.get("confidence", 0.5) or 0.0),
            "tags": _topic_tags(fm),
            "summary": tail.summary,
        })
    return members, total


def _hub_body(name: str, blurb: str, members: list[dict], cap: int, generated: str) -> str:
    """Render the hub body: wikilinked member bullets + a generation footer."""
    shown = members[:cap]
    lines = [f"## {name}", "", blurb, ""]
    for m in shown:
        summary = m["summary"]
        suffix = f": {summary}" if summary else ""
        lines.append(f"- [[{m['name']}]] ({m['type']}, {m['confidence']:.2f}){suffix}")
    lines.append("")
    overflow = len(members) - len(shown)
    if overflow > 0:
        lines.append(
            f"> {len(shown)} of {len(members)} members shown "
            f"(highest-confidence first); {overflow} more lower-confidence "
            f"members exist: query `cicada_recall` to find them. "
            f"Generated {generated} by sleep cycle."
        )
    else:
        lines.append(
            f"> {len(shown)} members shown of {len(members)}. "
            f"Generated {generated} by sleep cycle."
        )
    return "\n".join(lines)


def _existing(filepath: Path) -> tuple[dict, str] | None:
    """The hub file as it stands (frontmatter, body), or None when it is missing or unreadable."""
    if not filepath.exists():
        return None
    try:
        parsed = markdown_parser.parse(filepath)
    except Exception:
        return None
    return parsed.frontmatter or {}, parsed.body


def _write_hub(
    hubs_dir: Path,
    stem: str,
    name: str,
    hub_kind: str,
    members: list[dict],
    cap: int,
    generated: str,
    *,
    source_type: str | None = None,
    source_tag: str | None = None,
) -> str:
    """Write one hub file. Returns the filename written (e.g. ``people.md``)."""
    filepath = hubs_dir / f"{stem}.md"
    existing = _existing(filepath)
    version = int(existing[0].get("version", 0) or 0) + 1 if existing else 1
    capped = members[:cap]
    # All scalar identity keys MUST precede the nested ``members`` list. The
    # MCP server's pyyaml-free flat parser stops reading at ``members:`` (it
    # cannot parse nested dicts), so any key placed after ``members`` would be
    # invisible to MCP-side hub matching (see docs/design/hubs-and-traversal.md
    # critic fix). ``version`` is intentionally placed before ``members`` too.
    frontmatter: dict = {
        "type": "hub",
        "hub_kind": hub_kind,
        "status": "active",
        "generated": generated,
        "name": name,
        "member_count": len(members),
        "version": version,
    }
    if source_type is not None:
        frontmatter["source_type"] = source_type
    if source_tag is not None:
        frontmatter["source_tag"] = source_tag
    frontmatter["members"] = [
        {
            "id": m["id"],
            "name": m["name"],
            "type": m["type"],
            "confidence": round(m["confidence"], 4),
            "summary": m["summary"],
        }
        for m in capped
    ]

    if hub_kind == "type":
        blurb = (
            f"{len(members)} {name.lower()} Cicada is tracking. Highest-confidence "
            f"first. Click a name to open the entity page; an agent opens one "
            f"with `cicada_recall_detail(<id>)`."
        )
    else:
        blurb = (
            f"{len(members)} entities tagged '{source_tag}', spanning types. "
            f"Highest-confidence first. A cross-cutting topic anchor."
        )
    if existing is not None:
        # G171 (2026-12-07): a hub whose members and words are as they stand is left alone, its version and date
        # with it. Rewritten only to bump `version` and restamp the day, all 39 hubs went into every batch's commit.
        old_fm, old_body = existing
        stamp = str(old_fm.get("generated") or generated)
        if old_fm == {**frontmatter, "version": old_fm.get("version"), "generated": old_fm.get("generated")} and \
                old_body == _hub_body(name, blurb, members, cap, stamp):
            return filepath.name
    body = _hub_body(name, blurb, members, cap, generated)
    markdown_parser.write(filepath, frontmatter, body)
    return filepath.name


def _write_index(
    memory_path: Path,
    type_hubs: list[dict],
    tag_hubs: list[dict],
    *,
    entity_count: int,
    active_entity_count: int,
    episode_count: int,
    edge_count: int,
    hub_count: int,
    pending_inbox_count: int,
    generated: str,
) -> None:
    """Write the root map-of-content ``_index.md``."""
    frontmatter = {
        "type": "index",
        "generated": generated,
        "entity_count": entity_count,
        "active_entity_count": active_entity_count,
        "episode_count": episode_count,
        "edge_count": edge_count,
        "hub_count": hub_count,
        "pending_inbox_count": pending_inbox_count,
    }
    lines = [
        "# Cicada Memory: Map of Content",
        "",
        "This is a personal knowledge graph. To find something:",
        "1. Skim the hubs below and pick the most relevant topic.",
        "2. Read that hub file in `memory/hubs/`. It lists member entities with one-line summaries.",
        "3. Open the member entity at `memory/entities/<id>.md`.",
        "4. Follow its wikilinks, `related`, or `source_episodes` for more depth.",
        "For fuzzy/semantic search, call the `cicada_recall` MCP tool instead of scanning.",
        "",
        "## Type hubs",
    ]
    for h in type_hubs:
        lines.append(
            f"- [[{h['name']}]]: `hubs/{h['stem']}.md` ({h['member_count']} members)"
        )
    if tag_hubs:
        lines.append("")
        lines.append("## Topic hubs (cross-cutting)")
        for h in tag_hubs:
            lines.append(
                f"- [[{h['name']}]]: `hubs/{h['stem']}.md` ({h['member_count']} members)"
            )
    lines += [
        "",
        "## Stats",
        f"- {entity_count} entities ({active_entity_count} active), "
        f"{episode_count} episodes, {edge_count} edges, {hub_count} hubs.",
        f"- Last sleep cycle: {generated}.",
    ]
    markdown_parser.write(memory_path / "_index.md", frontmatter, "\n".join(lines))


def _count_edges(memory_path: Path) -> int:
    edges_file = memory_path / "graph_edges.yaml"
    if not edges_file.exists():
        return 0
    try:
        # The parse Stage 5.5 or 5.7 just left, or one parse per change of the file (`load_yaml_file`).
        data = markdown_parser.load_yaml_file(edges_file) or {}
        return len(data.get("edges", []) or [])
    except Exception:
        return 0


def _count_pending_inbox(memory_path: Path) -> int:
    """Count the items the inbox serves, falling back to legacy nudges/+clarifications/."""
    if (memory_path / "inbox").exists():
        return inbox_service.served_counts(memory_path)[0]
    total = 0
    for sub in ("nudges", "clarifications"):
        d = memory_path / sub
        if d.exists():
            total += sum(1 for _ in d.glob("*.md"))
    return total


#: Tags that only repeat a type hub (owner 2026-12-04, "clean these up"): a page tagged ``tool`` is already in Tools, so
#: a ``topic-tool`` hub beside it was the same anchor twice on the graph. "Contacts" is the people hub's own name.
TYPE_WORDS = frozenset(
    {w for etype, stem, _ in TYPE_HUBS for w in (etype, stem)}
    | {"persons", "tools", "concepts", "companies", "skills", "deadlines", "locations", "place", "directory", "contact",
       "contacts"}
)

#: Tags that say how a page arrived, never what it is about (owner 2026-10-19: provenance is a property of the markdown,
#: never a topic). ``id_utils.provenance_tags`` catches these on a media page; Sleep also left them on other pages.
NOT_TOPICS = frozenset({"bookmark", "bookmarks", "bookmarked", "saved", "saved-link"})


def _plural_folds(key: str) -> tuple[str, ...]:
    """The singular spellings ``key`` may be the plural of, most specific first (``companies`` → ``company``)."""
    out = []
    if key.endswith("ies") and len(key) > 4:
        out.append(key[:-3] + "y")
    if key.endswith("es") and len(key) > 3:
        out.append(key[:-2])
    if key.endswith("s") and not key.endswith("ss") and len(key) > 2:
        out.append(key[:-1])
    return tuple(out)


def tag_keys(members: list[dict]) -> dict[str, str]:
    """Each topic tag on ``members`` → the key of the one hub it gathers into, or no entry when it makes none.

    One topic is one hub (owner 2026-12-04): ``Python`` and ``python`` share a key, and ``agents`` folds into ``agent``
    when ``agent`` is a tag too, only then, so ``robotics`` or ``news`` alone are never cut to a word nobody wrote. A
    tag that repeats a type hub or says where a page came from makes no hub at all. The key is ``sanitize_id``'s, so
    the hub's file is ``topic-<key>.md``.
    """
    from api.services.id_utils import sanitize_id

    raw = {str(t) for m in members for t in m["tags"]}
    keys = {sanitize_id(t) for t in raw}
    out: dict[str, str] = {}
    for tag in raw:
        key = sanitize_id(tag)
        key = next((s for s in _plural_folds(key) if s in keys), key)
        if key in TYPE_WORDS or key in NOT_TOPICS or sanitize_id(tag) in TYPE_WORDS | NOT_TOPICS:
            continue
        out[tag] = key
    return out


def group_by_tag(members: list[dict], folds: dict[str, str] | None = None) -> dict[str, list[dict]]:
    """Topic hub key → its member pages, each page once (a page tagged ``agent`` and ``agents`` is one member).
    ``folds``: :func:`tag_keys` of ``members``, when the caller has it."""
    folds = tag_keys(members) if folds is None else folds
    groups: dict[str, list[dict]] = {}
    seen: dict[str, set[str]] = {}
    for m in members:
        for tag in m["tags"]:
            key = folds.get(str(tag))
            if key is None or m["id"] in seen.setdefault(key, set()):
                continue
            seen[key].add(m["id"])
            groups.setdefault(key, []).append(m)
    return groups


def tag_spelling(key: str, members: list[dict], folds: dict[str, str] | None = None) -> str:
    """The spelling of topic ``key`` its pages use most (ties: the shorter, then the first in order). ``folds``:
    :func:`tag_keys` of ``members``, when the caller has it."""
    folds = tag_keys(members) if folds is None else folds
    counts: dict[str, int] = {}
    for m in members:
        for tag in m["tags"]:
            if folds.get(str(tag)) == key:
                counts[str(tag)] = counts.get(str(tag), 0) + 1
    if not counts:
        return key
    return sorted(counts, key=lambda t: (-counts[t], len(t), t))[0]


def topic_title(spelling: str) -> str:
    """A topic's name as the panel shows it: ``ai`` → ``AI``, ``open-source`` → ``Open source``, ``Python`` kept."""
    words = spelling.replace("-", " ").replace("_", " ").split()
    if not words:
        return spelling
    if any(ch.isupper() for ch in spelling):
        return " ".join(words)
    if len(words) == 1 and len(words[0]) <= 3 and words[0].isalpha():
        return words[0].upper()
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def tag_hub_plan(tag_groups: dict[str, list[dict]], tag_min: int, tag_max: int) -> list[tuple[str, list[dict]]]:
    """The topic keys that get a ``topic-<key>`` hub: shared by ``tag_min``+ pages, the ``tag_max`` largest."""
    eligible = [(tag, grp) for tag, grp in tag_groups.items() if len(grp) >= tag_min]
    eligible.sort(key=lambda x: (-len(x[1]), x[0]))
    return eligible[:tag_max]


def regenerate_hubs_and_index(memory_path: Path, settings: Settings) -> dict:
    """Rewrite ``memory/hubs/*.md`` and ``memory/_index.md`` from entity files.

    Returns ``{"hub_files": [...], "index_file": "_index.md", "hub_count": N}``.
    Fully deterministic, no LLM calls. Idempotent.
    """
    memory_path = Path(memory_path)
    entities_dir = memory_path / "entities"
    hubs_dir = memory_path / "hubs"
    hubs_dir.mkdir(parents=True, exist_ok=True)

    cap = settings.hub_member_cap
    tag_min = settings.hub_tag_min_members
    tag_max = settings.hub_tag_max_hubs
    generated = str(date.today())

    members, total_entities = _load_active_entities(entities_dir)
    active_count = len(members)

    written: list[str] = []
    written_stems: set[str] = set()
    type_index: list[dict] = []
    tag_index: list[dict] = []

    # --- Type hubs ---
    by_type: dict[str, list[dict]] = {}
    for m in members:
        by_type.setdefault(m["type"], []).append(m)

    from api.services.id_utils import sanitize_id

    for etype, stem, friendly in TYPE_HUBS:
        group = by_type.get(etype, [])
        if not group:
            continue
        group_sorted = sorted(group, key=lambda m: -m["confidence"])
        filename = _write_hub(
            hubs_dir, stem, friendly, "type", group_sorted, cap, generated,
            source_type=etype,
        )
        written.append(filename)
        written_stems.add(stem)
        type_index.append({"stem": stem, "name": friendly, "member_count": len(group_sorted)})

    # --- Tag hubs ---
    folds = tag_keys(members)   # once, not once a hub (~1 s of 30 at owner scale)
    tag_groups = group_by_tag(members, folds)

    for key, grp in tag_hub_plan(tag_groups, tag_min, tag_max):
        stem = f"topic-{sanitize_id(key)}"
        tag = tag_spelling(key, members, folds)
        friendly = topic_title(tag)
        group_sorted = sorted(grp, key=lambda m: -m["confidence"])
        filename = _write_hub(
            hubs_dir, stem, friendly, "tag", group_sorted, cap, generated,
            source_tag=tag,
        )
        written.append(filename)
        written_stems.add(stem)
        tag_index.append({"stem": stem, "name": friendly, "member_count": len(group_sorted)})

    # --- Stale hub cleanup (only delete hubs/ files whose type == "hub") ---
    for filepath in hubs_dir.glob("*.md"):
        if filepath.stem in written_stems:
            continue
        try:
            fm = markdown_parser.parse(filepath).frontmatter or {}
        except Exception:
            continue
        if fm.get("type") == "hub":
            filepath.unlink()

    hub_count = len(written)

    # --- _index.md ---
    episode_count = (
        len(private_store.names(private_store.folder(memory_path)))
        if private_store.exists(private_store.folder(memory_path))
        else 0
    )
    _write_index(
        memory_path,
        type_index,
        tag_index,
        entity_count=total_entities,
        active_entity_count=active_count,
        episode_count=episode_count,
        edge_count=_count_edges(memory_path),
        hub_count=hub_count,
        pending_inbox_count=_count_pending_inbox(memory_path),
        generated=generated,
    )

    return {"hub_files": written, "index_file": "_index.md", "hub_count": hub_count}

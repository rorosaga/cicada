"""Pages in this project (decision 10, owner 2026-10-28): the pages around a project plus the ones tied by hand.

Three layers, read at request time from what the bank already holds — pure, engine-free, writes nothing:

1. **said** — the automatic layer the detail already computes (``project_timeline._neighbours`` plus event
   participants): a page a claim on the project's tree names, or that takes part in one of its events. Only an
   explicit claim or participant counts, never co-occurrence (G141). The commons guard (R-PJ20) keeps a page that
   sits in a dozen projects out, as before.
2. **user / agent / proposed** — ``entities_added`` on the project page (``project_ownership.tie_page``, its one
   writer): the person's own tie, a trusted agent's, or another agent's proposal waiting for the person; and its
   GitHub repositories (``repositories:``, ``github_repos.link``, ruling 53), as the person's or that agent's tie
   (one linked by the checkout's origin counts as said).
3. ``entities_removed`` — "Not part of it": the person's word, which wins over both layers above.

Ruling 119 groups them (:func:`_group`): people, pages, files and saves. The files of a watched folder the person gave to the
project are kept as conversations, not pages, so they come as rows of their own (:func:`_files`).

The project's own tree (its sub-projects) and the owner page are never listed here: the list shows sub-projects under
their parent and the owner is part of every project.
"""
from __future__ import annotations

import hashlib

from api.services import media_kinds, project_ownership

#: The wire carries at most this many rows (the panel shows 5 and opens the rest as a full view; ``pagesTotal`` is the
#: honest count).
MAX_ROWS = 200
_TIE_ORDER = {"proposed": 0, "user": 1, "agent": 2, "said": 3}


#: Media that is a page about a thing, not a link someone kept.
_PAGE_KINDS = frozenset({"book", "paper", "repository", "list"})


def _group(fm: dict) -> str:
    if fm.get("type") == "person":
        return "people"
    kind = media_kinds.kind_of(fm)
    if kind is None or kind in _PAGE_KINDS:
        return "pages"
    return "files" if (fm.get("media") or {}).get("kind") == "file" else "saves"


def _folders(memory_path) -> list[tuple[str, str, str]]:
    """``(id, label, project)`` of every watched folder of notes the person gave to a project."""
    from api.services import folder_source

    return [(str(f["id"]), str(f.get("label") or ""), str(f["project_id"])) for f in folder_source.list_folders(memory_path)
            if f.get("project_id") and not folder_source.is_meetings(f)]


def folders_token(memory_path) -> str:
    """The folders above, for the timeline's ETag: one can be given or forgotten with no episode moving."""
    return hashlib.sha256(repr(sorted(_folders(memory_path))).encode()).hexdigest()[:12]


def _files(bank, root: str, fm: dict) -> list:
    """The files of the watched folders whose project this is, newest change first: name, day and, when an agent's hook
    recorded the edit that made the words Cicada holds, that agent. A file the person took out stays out."""
    from api.models.schemas import ProjectPageRow
    from api.services import source_edits, when

    folders = {fid: label for fid, label, project in _folders(bank.path) if bank.resolve(project) == root}
    if not folders:
        return []
    untied = set(project_ownership.tied(fm, project_ownership.REMOVED_KEY))
    held: dict[tuple[str, str], str] = {}
    out: set[tuple[str, str]] = set()
    for ep, f in bank.episodes.items():
        efm = f.frontmatter or {}
        if efm.get("folder_id") not in folders or not efm.get("relpath") or efm.get("source_deleted_at"):
            continue
        key = (efm["folder_id"], str(efm["relpath"]))   # a long note is one episode a section
        if ep in untied:
            out.add(key)
        if key not in held or bank.ep_key(ep) > bank.ep_key(held[key]):
            held[key] = ep
    for key in out:
        held.pop(key, None)
    writers = source_edits.editors(bank.path, list(held.values()))

    def day(ep: str) -> str | None:
        efm = bank.episodes[ep].frontmatter or {}
        at = when.parse_instant(efm.get("source_updated_at") or efm.get("timestamp"))
        return when.local_day(at, bank.tz).isoformat() if at else None

    rows = [ProjectPageRow(id=ep, name=relpath.rsplit("/", 1)[-1], group="files", episode_id=ep, folder=folders[folder],
                           last_seen=day(ep), by=writers.get(ep))
            for (folder, relpath), ep in held.items()]
    return sorted(sorted(rows, key=lambda r: (r.name.lower(), r.id)), key=lambda r: r.last_seen or "", reverse=True)


def build(bank, root: str, tree: list[str], around: dict[str, dict], commons: set[str], owner: str | None,
          member_fact) -> tuple[list, int, dict[str, int]]:
    """``(rows, total, counts)`` for the detail wire. ``around`` is the detail's merged neighbours (``{page: {count,
    last, phrases, roles?}}``); ``member_fact`` the cluster's one-fact helper."""
    from api.models.schemas import ProjectPageRow
    from api.services.project_timeline import _neg

    from api.services import same_name

    same = same_name.qualifiers(bank.path)
    fm = bank.fm(root)
    skip = set(tree) | ({owner} if owner else set())
    removed = {bank.resolve(e) or e for e in project_ownership.pages(fm, project_ownership.PAGES_REMOVED_KEY)}
    rows: dict[str, ProjectPageRow] = {}
    order: dict[str, int] = {}

    def row(eid: str, tie: str, by: str | None, n: int, reason: str | None = None) -> None:
        info = around.get(eid) or {}
        roles = info.get("roles")
        phrases = info.get("phrases")
        phrase = roles.most_common(1)[0][0] if roles else (phrases.most_common(1)[0][0] if phrases else "")
        q = same.get(eid)
        efm = bank.fm(eid)
        group = _group(efm)
        rows[eid] = ProjectPageRow(id=eid, name=bank.name(eid), type=bank.type_of(eid), role_phrase=phrase,
                                   fact=member_fact(bank, eid), count=int(info.get("count") or 0),
                                   last_seen=info.get("last"), tie=tie, by=by, qualifier=q, reason=reason, group=group,
                                   origin=media_kinds.origin_of(efm) if group in ("files", "saves") else None,
                                   display_name=same_name.display(bank.name(eid), q) if q else None)
        order[eid] = n

    # The hand ties first, newest first: what the person (or an agent) just added is what they look for.
    for n, entry in enumerate(reversed(project_ownership.page_entries(fm, project_ownership.PAGES_ADDED_KEY))):
        raw = entry if isinstance(entry, str) else str(entry.get("entity") or "")
        eid = bank.resolve(raw) or raw
        if eid in rows or eid in skip or eid in removed or not bank.live(eid):
            continue
        if isinstance(entry, str):
            row(eid, "user", "user", n)
        else:
            row(eid, "proposed" if entry.get("proposed") else "agent", str(entry.get("by") or "agent"), n,
                reason=entry.get("reason"))
    # Ruling 53: the project's GitHub repositories (`repositories:`, `github_repos` their one writer) are pages in it
    # too — the person's link, a trusted agent's, or Cicada's own by the checkout's origin.
    from api.services import github_repos

    for n, entry in enumerate(reversed(github_repos.link_entries(fm)), start=len(order)):
        raw = str(entry.get("entity") or "")
        eid = bank.resolve(raw) or raw
        if not eid or eid in rows or eid in skip or eid in removed or not bank.live(eid):
            continue
        how, by = str(entry.get("how") or github_repos.HOW_USER), str(entry.get("by") or "user")
        if how == github_repos.HOW_ORIGIN:
            row(eid, "said", None, 0)
        elif by == "user":
            row(eid, "user", "user", n)
        else:
            row(eid, "agent", by, n, reason=entry.get("reason"))
    for eid in around:
        if eid in rows or eid in skip or eid in removed or eid in commons or not bank.live(eid):
            continue
        row(eid, "said", None, 0)
    counts = {k: 0 for k in _TIE_ORDER}
    for r in rows.values():
        counts[r.tie] += 1
    ordered = sorted(rows.values(), key=lambda r: (_TIE_ORDER[r.tie], order[r.id] if r.tie != "said" else 0,
                                                    -r.count, "" if r.last_seen is None else _neg(r.last_seen),
                                                    r.name.lower(), r.id))
    ordered += _files(bank, root, fm)
    return ordered[:MAX_ROWS], len(ordered), {k: v for k, v in counts.items() if v}


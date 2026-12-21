"""Remove a bookmark from Cicada on the person's click (G191 v3, owner 2026-10-15).

The menu bar's bookmark history opens a bookmark's page in the app, where the person can remove it. Cicada forgets it
the way it already forgets a bookmark the person removed in the browser (G129 slice 2's ``remove`` answer): the media
page is **archived, never deleted** (it may be claim-linked; git keeps every version), and the bookmark's episode is
stamped ``source_deleted_at`` — the tombstone every source-keyed writer uses for a deletion, never an unlink. The
person's earlier answers stay on the episode: what they once said about it is still what they said.

The browser's own copy is the app's business: the backend never opens a browser or its files (the ``~/Library``
rail). The app removes it from Chrome through Apple Events after asking, and says Safari cannot be edited by another
app. A link saved again later comes back (``bookmark_sync._revive``).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from api.services import episode_ids, episode_staging, markdown_parser, saved_why, private_store

#: The commit trigger.
TRIGGER = "user/bookmark_remove"
#: The Undo of a removal of many.
RESTORE_TRIGGER = "user/saves_restore"
#: The stamp on the episode (``episode_staging``'s tombstone key) and on the archived page.
TOMBSTONE = "source_deleted_at"


def forget(memory_path: Path, *, url: str) -> dict:
    """Archive the saved link's media page and tombstone its episode, on every copy of the link (one saved again under
    another spelling has two, ``saved_why.find_copies``). Returns ``episode_id`` and ``media_entity_id`` (the copy a lookup
    finds), ``status`` and ``paths`` (memory-relative, what changed — the caller commits them inside its write admission).
    :class:`saved_why.SavedWhyError` 404 for a link Cicada does not hold, 422 for a URL that is not one."""
    memory_path = Path(memory_path)
    held = saved_why.find_copies(memory_path, url)
    now = episode_ids.utc_now_seconds()
    paths = [p for copy in held for p in _forget_one(memory_path, *copy, now)]
    return {"episode_id": held[0][0], "media_entity_id": held[0][1], "status": "archived", "paths": paths}


def _forget_one(memory_path: Path, episode_id: str, media_entity_id: str, path: Path, now: str) -> list[str]:
    paths: list[str] = []
    entity_path = memory_path / "entities" / f"{media_entity_id}.md"
    if media_entity_id and entity_path.is_file():
        parsed = markdown_parser.parse(entity_path)
        if str(parsed.frontmatter.get("status") or "active") not in ("archived", "dropped"):
            parsed.frontmatter["status"] = "archived"
            parsed.frontmatter["last_referenced"] = str(date.today())
            parsed.frontmatter["removed_at"] = now
            markdown_parser.write(entity_path, parsed.frontmatter, parsed.body)
            paths.append(f"entities/{media_entity_id}.md")
    if _tombstone(path, now):
        paths.append(private_store.rel(episode_id))
    return paths


def _tombstone(path: Path, at: str) -> bool:
    """Stamp ``source_deleted_at`` unless the episode already carries one (``episode_staging.mark_removed``)."""
    return episode_staging.mark_removed(path, at)


def _by_page(memory_path: Path) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """The url index read once: its rows by page, and by the link they are (every spelling of one link together), so a
    removal of thousands finds each save's copies without walking the index for each."""
    from api.services import media_ingestor

    pages: dict[str, list[dict]] = {}
    links: dict[str, list[dict]] = {}
    for entry in media_ingestor.load_url_index(memory_path).values():
        if not isinstance(entry, dict) or entry.get("alias_of") or not entry.get("media_entity_id"):
            continue
        pages.setdefault(str(entry["media_entity_id"]), []).append(entry)
        if entry.get("url"):
            links.setdefault(media_ingestor.url_hash(str(entry["url"])), []).append(entry)
    return pages, links


def _copies_of(entity_ids, pages: dict, links: dict) -> list[dict]:
    """The index rows of ``entity_ids`` and of every other copy of the same links, each once."""
    from api.services import media_ingestor

    out: dict[tuple[str, str], dict] = {}
    for entity_id in entity_ids:
        for entry in pages.get(str(entity_id), ()):
            for copy in (entry, *links.get(media_ingestor.url_hash(str(entry.get("url") or "")), ())):
                out.setdefault((str(copy["media_entity_id"]), str(copy.get("episode_id") or "")), copy)
    return list(out.values())


def held(memory_path: Path, entity_ids) -> list[str]:
    """Which of ``entity_ids`` are saves Cicada holds and has not removed, each once, in the order given."""
    from api.services import bank_index

    pages, _links = _by_page(Path(memory_path))
    out = []
    for entity_id in dict.fromkeys(str(i) for i in entity_ids):
        entry = bank_index.file(Path(memory_path), "entities", f"{entity_id}.md") if entity_id in pages else None
        if entry is not None and str((entry.frontmatter or {}).get("status") or "active") not in ("archived", "dropped"):
            out.append(entity_id)
    return out


def forget_many(memory_path: Path, entity_ids: list[str]) -> list[str]:
    """:func:`forget` for many saves at once (G245, owner 2026-12-21: the saves of one account or one folder in one step).
    The same removal, one by one: pages archived, episodes tombstoned, every copy of each link. Returns the paths."""
    memory_path = Path(memory_path)
    pages, links = _by_page(memory_path)
    now = episode_ids.utc_now_seconds()
    paths: list[str] = []
    for entry in _copies_of(entity_ids, pages, links):
        episode_id = str(entry.get("episode_id") or "")
        path = private_store.path(memory_path, episode_id) if episode_id and "/" not in episode_id else None
        if path is None or not private_store.exists(path):
            continue
        paths += _forget_one(memory_path, episode_id, str(entry["media_entity_id"]), path, now)
    return list(dict.fromkeys(paths))


def restore_many(memory_path: Path, entity_ids: list[str]) -> list[str]:
    """Take back a removal of :func:`forget_many` (its Undo): the pages are active again and their episodes lose the
    stamp, on every copy. Only a page this module archived (``removed_at``) comes back. Returns the paths."""
    memory_path = Path(memory_path)
    pages, links = _by_page(memory_path)
    paths: list[str] = []
    for entry in _copies_of(entity_ids, pages, links):
        page = memory_path / "entities" / f"{entry['media_entity_id']}.md"
        parsed = markdown_parser.parse(page) if page.is_file() else None
        if parsed is None or parsed.frontmatter.get("status") != "archived" or not parsed.frontmatter.get("removed_at"):
            continue
        fm = {k: v for k, v in parsed.frontmatter.items() if k != "removed_at"} | {"status": "active"}
        markdown_parser.write(page, fm, parsed.body)
        paths.append(f"entities/{entry['media_entity_id']}.md")
        episode_id = str(entry.get("episode_id") or "")
        path = private_store.path(memory_path, episode_id) if episode_id and "/" not in episode_id else None
        if path is not None and private_store.exists(path) and clear_removed(path):
            paths.append(private_store.rel(episode_id))
    return list(dict.fromkeys(paths))


def commit_many(memory_path: Path, paths: list[str], *, restored: bool = False) -> None:
    """Commit a bulk removal (or its undo) as the person, ``history_index.COMMIT_STEP`` paths to a commit. Synchronous:
    the caller is inside its write admission, off the event loop."""
    from api.services import git_service, history_index

    trigger, subject = (RESTORE_TRIGGER, "Put saves back") if restored else (TRIGGER, "Removed saves")
    for i in range(0, len(paths), history_index.COMMIT_STEP):
        part = paths[i:i + history_index.COMMIT_STEP]
        git_service.commit_paths_sync(memory_path, git_service.build_commit_message(
            subject, [f"{p}: updated (trigger: {trigger})" for p in part], authors=[git_service.USER_AUTHOR]), part)


def clear_removed(path: Path) -> bool:
    """The link was saved again: the episode loses its removal stamp. Returns whether it changed."""
    return episode_staging.mark_removed(path, None)


def commit_message(paths: list[str]) -> str:
    from api.services import git_service

    return git_service.build_commit_message(
        "Removed a bookmark", [f"{p}: updated (trigger: {TRIGGER})" for p in paths],
        authors=[git_service.USER_AUTHOR])

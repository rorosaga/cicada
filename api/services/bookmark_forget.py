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


def clear_removed(path: Path) -> bool:
    """The link was saved again: the episode loses its removal stamp. Returns whether it changed."""
    return episode_staging.mark_removed(path, None)


def commit_message(paths: list[str]) -> str:
    from api.services import git_service

    return git_service.build_commit_message(
        "Removed a bookmark", [f"{p}: updated (trigger: {TRIGGER})" for p in paths],
        authors=[git_service.USER_AUTHOR])

"""The person's Delete of a conversation (ruling 97, owner 2026-12-03: "yes 100% also in sleep queue").

One confirm, on a Chats row or on a conversation waiting in Sleep's queue. The conversation's words leave the bank:
the episode keeps only who and when (``KEPT``) and a ``deleted`` record, with an empty body. Before a word changes,
the files are committed as they are (``sensitive_flags.keep_older``, as G235's Remove does), so git keeps the older
version on this computer; history is never rewritten.

* **Unread** (still waiting for Sleep): it leaves every queue (``processed: true``, ``processed_by: deleted``) and is
  never read.
* **Read**: what Sleep taught from it stays. No ``revised`` record is written, so Sleep never treats the change as a
  revision that withdraws its facts (ruling 75's cascade is for a source that changed, not one the person deleted);
  each citation says it was deleted (``source_spans.deleted_at``).

The derived indexes forget its words at once (``sensitive_flags.forget_in_indexes``), and no writer brings it back: a
source that sends it again is skipped (``episode_staging.stage``) and a session that goes on is not captured into it
(``transcript_capture``, ``turn_capture``: status ``deleted``).
"""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from api.services import private_store
from api.services import episode_ids, markdown_parser

logger = logging.getLogger(__name__)

KEY = "deleted"
PROCESSED_BY = "deleted"
TRIGGER = "chats/deleted"
#: What a deleted episode keeps: who and when, never a word of it (the title is its first words, so it goes too).
KEPT = ("id", "timestamp", "received_at", "source", "origin", "harness", "session_id", "source_id", "conversation",
        "processed", "processed_by", "capture_kind", "evidence_kind", "device", "host", "bank")


class DeleteRefused(Exception):
    """Nothing was deleted; the sentence says why."""


def is_deleted(fm: dict | None) -> bool:
    return isinstance((fm or {}).get(KEY), dict)


def deleted_at(fm: dict | None) -> str | None:
    """The day the person deleted this conversation, in their zone (ruling 34), or ``None``."""
    record = (fm or {}).get(KEY)
    at = record.get("at") if isinstance(record, dict) else None
    if not at:
        return None
    day = episode_ids.local_day(at)
    return day.isoformat() if day is not None else str(at)[:10]


def emptied(fm: dict, *, at: str, by: str) -> dict:
    """The frontmatter a deleted episode keeps."""
    from api.services import window_join

    kept = {k: fm[k] for k in KEPT if k in fm}
    read = bool(fm.get("processed")) and not window_join.never_read(fm)
    if not read:
        kept["processed"] = True
        kept["processed_by"] = PROCESSED_BY
    from api.services import episode_staging

    kept["content_hash"] = episode_staging.content_hash("")
    kept[KEY] = {"at": at, "by": by, "read": read}
    return kept


def _paths(memory_path: Path, ids: list[str]) -> list[Path]:
    out = []
    for raw in dict.fromkeys(ids):
        stem = str(raw or "").strip()
        if not stem or "/" in stem or "\\" in stem or stem.startswith("."):
            continue
        path = private_store.path(memory_path, stem)
        if private_store.exists(path):
            out.append(path)
    return out


def delete(memory_path: Path, ids: list[str], *, by: str = "person", before=None) -> dict:
    """Delete these conversations (episode ids). The caller holds write admission. ``{"deleted", "read", "unread",
    "committed"}``, counts only; an id that is no episode, or one already deleted, is left alone. Raises
    :class:`DeleteRefused` when the older version could not be kept: then nothing changed."""
    from api.services import bank_index, git_service, page_lock, sensitive_flags

    from api.services import window_join

    memory_path = Path(memory_path)
    # G255: a relay episode folded into a window episode holds a copy of its words; it goes with it.
    ids = list(ids) + window_join.copies_of(memory_path, [str(i) for i in ids])
    targets = [p for p in _paths(memory_path, ids) if not is_deleted(markdown_parser.parse(p).frontmatter)]
    if not targets:
        return {"deleted": 0, "read": 0, "unread": 0, "committed": True}
    rels = [p.relative_to(memory_path).as_posix() for p in targets]
    # A note locked since it was read: its words were set apart (`notes_sync`), and go too.
    from api.services import notes_sync

    apart = [rel for rel in (notes_sync.set_apart(memory_path, p.stem) for p in targets) if (memory_path / rel).is_file()]
    rels += apart
    read = unread = 0
    committed = True
    with page_lock.page_lock(memory_path):
        try:
            sensitive_flags.keep_older(memory_path, rels)
        except sensitive_flags.RemovalRefused as exc:
            raise DeleteRefused(str(exc)) from exc
        at = episode_ids.utc_now_iso()
        with episode_ids.episode_lock(private_store.folder(memory_path)):
            for path in targets:
                fm = dict(markdown_parser.parse(path).frontmatter)
                if fm.get("processed") and not window_join.never_read(fm):
                    read += 1
                else:
                    unread += 1
                markdown_parser.write(path, emptied(fm, at=at, by=by), "")
                (memory_path / ".awake" / f"{path.stem}.json").unlink(missing_ok=True)
            for rel in apart:
                (memory_path / rel).unlink(missing_ok=True)
        bank_index.invalidate(memory_path)
        message = git_service.build_commit_message(
            f"Deleted by the person {date.today().isoformat()}", [f"{rel}: updated (trigger: {TRIGGER})" for rel in rels],
            authors=["user"])
        try:
            git_service.commit_touched_sync(memory_path, message, rels, before=before,
                                            kept_subject=f"Uncommitted edit kept apart {date.today().isoformat()}",
                                            kept_trigger="chats/kept-apart")
        except Exception as exc:  # noqa: BLE001 - never restore: that would put the words back
            committed = False
            logger.warning(f"A delete was left uncommitted: {type(exc).__name__}")
    sensitive_flags.forget_in_indexes(memory_path, {}, tuple(p.stem for p in targets))
    return {"deleted": len(targets), "read": read, "unread": unread, "committed": committed}

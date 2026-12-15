"""How long a waiting episode has really waited (2026-12-02, owner via the coordinator): from its oldest UNREAD part.

A Claude Code session Sleep read last night and that went on today is waiting again, for its new turns only. Its
``timestamp`` is when the session began (a week ago, say), which made the queue say "Claude Code 7d" and the page
"Overdue" for something that arrived this morning. The age the Mac's queue, its "Overdue" and the phone show is
:func:`waiting_since`: the first turn after Sleep last read the episode, else its last capture after that read, else
when it was read; an episode Sleep never read waits from its own ``timestamp``, as before.

When Sleep last read an episode is ``read_at``, stamped beside ``processed: true`` by the Sleep cycle (it survives the
re-queue: a capture pops ``processed_by``, never ``read_at``). An episode read before the stamp existed answers from
the bank's git instead (:func:`legacy_reads`): its last ``Sleep cycle`` commit. That read runs once per bank per
process, bounded to :data:`LEGACY_DAYS`, on its own thread (never on a status tick); every later Sleep read stamps
``read_at``, which wins. Frontmatter only, never a body.
"""
from __future__ import annotations

import logging
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from api.services import private_store

logger = logging.getLogger(__name__)

#: The Sleep cycle's stamp: when it last read this episode (UTC ISO). Written by ``sleep_cycle._mark_episodes_processed``.
READ_AT = "read_at"
#: How far back the one-time git read looks for an episode read before ``read_at`` existed.
LEGACY_DAYS = 30
LEGACY_TIMEOUT_S = 8

_legacy: dict[str, dict[str, datetime]] = {}
_reading: dict[str, threading.Thread] = {}
_legacy_lock = threading.Lock()


def _when(raw) -> datetime | None:
    """An aware datetime from a frontmatter or git value; a naive one is read as UTC; anything else is None."""
    if isinstance(raw, datetime):
        dt = raw
    else:
        text = str(raw or "").strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def stamp_read(fm: dict, now: datetime | None = None) -> None:
    """Sleep read this episode now (called beside ``processed: true``)."""
    fm[READ_AT] = _iso(now or datetime.now(timezone.utc))


def legacy_reads(memory_path: Path, *, wait: bool = False) -> dict[str, datetime]:
    """Episode id -> its newest ``Sleep cycle`` commit in the last :data:`LEGACY_DAYS` days, for episodes Sleep read
    before ``read_at`` was stamped. One ``git log`` per bank per process, on its own thread: the first caller gets
    ``{}`` and the answer is there from the next call (a status tick never waits on git), unless ``wait``. ``{}`` for a
    bank with no git or a git that fails (the episode then waits from its own time, as before)."""
    key = str(memory_path)
    with _legacy_lock:
        if key in _legacy:
            return _legacy[key]
        running = _reading.get(key)
        if running is None:
            running = threading.Thread(target=_read_legacy, args=(Path(memory_path), key), daemon=True,
                                       name="episode-waiting-legacy")
            _reading[key] = running
            running.start()
    if wait:
        running.join(LEGACY_TIMEOUT_S + 2)
        with _legacy_lock:
            return _legacy.get(key, {})
    return {}


def _read_legacy(memory_path: Path, key: str) -> None:
    found: dict[str, datetime] = {}
    if (memory_path / ".git").exists():
        try:
            out = subprocess.run(
                ["git", "-C", str(memory_path), "log", f"--since={LEGACY_DAYS}.days", "--grep=^Sleep cycle",
                 "--format=%x00%cI", "--name-only", "--", "episodes"],
                capture_output=True, text=True, encoding="utf-8", timeout=LEGACY_TIMEOUT_S, check=False,
            ).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            logger.info(f"episode_waiting: no legacy read times ({type(exc).__name__})")
            out = ""
        when: datetime | None = None
        for line in out.splitlines():
            if line.startswith("\x00"):
                when = _when(line[1:])
                continue
            name = line.strip()
            if when is None or not private_store.is_rel(name):
                continue
            ep = name[len(private_store.REL_PREFIX):-3]
            if ep not in found:   # newest first: the first commit seen is the last read
                found[ep] = when
    with _legacy_lock:
        _legacy[key] = found
        _reading.pop(key, None)


def forget() -> None:
    """Drop the cached legacy reads (tests, a bank switch)."""
    with _legacy_lock:
        _legacy.clear()
        _reading.clear()


def _turn_times(fm: dict):
    """Every dated turn: the stamped sidecar through its one reader (``evidence.turn_stamps``, R-PJ16), then the
    ``tail_turns`` a hook capture appends (``at``)."""
    from api.services import evidence

    for stamp in evidence.turn_stamps(fm).values():
        if (t := _when(stamp.get("ts"))) is not None:
            yield t
    rows = fm.get("tail_turns")
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and (t := _when(row.get("at"))) is not None:
                yield t


def waiting_since(fm: dict, legacy: dict[str, datetime] | None = None,
                  full: Callable[[], dict] | None = None) -> str | None:
    """Since when a WAITING episode's unread part has waited (UTC ISO); None for one that is not waiting or has no
    readable time. Over the frontmatter, plus the legacy read times when the caller has them. ``full`` gives the
    frontmatter WITH its ``turns`` sidecar (``bank_index.with_turns``), which the cached header leaves out: it is asked
    only for an episode Sleep has read before (a re-opened conversation, a handful), never for a new one."""
    if not isinstance(fm, dict) or fm.get("processed"):
        return None
    base = _when(fm.get("timestamp"))
    read = _when(fm.get(READ_AT))
    if read is None and legacy:
        read = legacy.get(str(fm.get("id") or ""))
    if read is None:
        return _iso(base) if base is not None else None
    if full is not None:   # the cached header leaves the sidecar out; a re-read episode is a handful, never the bank
        try:
            fm = {**fm, **(full() or {})}
        except Exception:  # noqa: BLE001 — a file gone since it was listed: its header's times answer
            pass
    after = [t for t in _turn_times(fm) if t > read]
    captured = _when(fm.get("captured_at"))
    if not after and captured is not None and captured > read:
        after = [captured]
    if after:
        return _iso(min(after))
    # Waiting again with no new turn to date it (an edit in place, a redate): it has waited since it was read at most.
    return _iso(max(read, base) if base is not None else read)

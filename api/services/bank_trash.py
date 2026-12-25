"""A deleted bank in Recently Deleted (ruling 98 (2), owner 2026-12-04; G139): kept 30 days in `<root>/.trash/`, then gone.

``DELETE /banks/<name>`` moves a bank to ``<root>/.trash/<name>-<UTC stamp>`` and drops it from the registry
(:func:`bank_registry.trash_bank`); before this module nothing ever emptied that folder. The stamp is the day it moved,
and ruling 98's 30 days count from it, the same date arithmetic as ``recently_deleted.days_left``. The daily pass that
empties conversations (``hard_delete.schedule``) also calls :func:`purge` here, and the person's Delete All and Delete Now
reach it through ``hard_delete.start``, so there is one sweeper and one timer.

A trashed bank is a whole folder that left the registry, so emptying it is a plain recursive delete (its own `.git`
included) plus the number vault parked beside it (`<dir>.numbers.json`, ruling 55). Nothing in it is read. Only a
direct child of `.trash/` named ``<slug>-<YYYYMMDDTHHMMSSZ>`` is ever touched (never a symlink), and never a folder a
registered bank still resolves to: a bank put back by hand leaves the trash first, and the registry check is the belt for
a name that was re-added in place. There is no Restore route: moving the folder back by hand is how a bank returns today
(`phone_numbers._restore_parked`), so the list offers none.

The list row carries the bank's name, its size in bytes (``counts.bytes``, outside git, never read from the pages) and
the day it was deleted, the same shape the app draws for a conversation (``kind: "bank"``).
"""
from __future__ import annotations

import os
import re
import shutil
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from loguru import logger

from api.services import bank_registry, private_store
from api.services.recently_deleted import DAYS

ID_PREFIX = "bank_"
_DIR = re.compile(r"(?P<name>.+)-(?P<stamp>\d{8}T\d{6}Z)")
_SIZES: dict[str, tuple[float, int]] = {}
_LOCK = threading.Lock()


def _trash(root: Path) -> Path:
    return Path(root) / bank_registry.TRASH_DIRNAME


def _moved_at(dirname: str) -> datetime | None:
    m = _DIR.fullmatch(dirname)
    if not m:
        return None
    try:
        return datetime.strptime(m["stamp"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def days_left(moved: datetime, *, today: date | None = None) -> int:
    """Whole days before it goes: 30 on the day it moved, 0 from day 30 on (the rule `recently_deleted.days_left` has)."""
    expires = moved.date() + timedelta(days=DAYS)
    return max(0, (expires - (today or datetime.now(timezone.utc).date())).days)


def _live_dirs(root: Path) -> set[Path]:
    out: set[Path] = set()
    try:
        for name in (bank_registry.load_registry(root).get("banks") or {}):
            out.add(Path(bank_registry.bank_dir(root, name)).resolve())
    except Exception as exc:  # noqa: BLE001 - an unreadable registry means touch nothing
        raise _Unsafe from exc
    return out


class _Unsafe(Exception):
    pass


@private_store.raw("a size, never what a file says")
def _size(path: Path) -> int:
    """Bytes under a trashed bank, symlinks not followed. A trashed folder never changes, so a size is kept for its life."""
    try:
        key = str(path)
        mtime = path.stat().st_mtime
    except OSError:
        return 0
    with _LOCK:
        hit = _SIZES.get(key)
        if hit and hit[0] == mtime:
            return hit[1]
    total = 0
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        for fn in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, fn)).st_size
            except OSError:
                pass
    with _LOCK:
        _SIZES[key] = (mtime, total)
    return total


def _entries(root: Path) -> list[tuple[str, Path, datetime]]:
    trash = _trash(root)
    if not trash.is_dir():
        return []
    out = []
    for child in trash.iterdir():
        moved = _moved_at(child.name)
        if moved is not None and child.is_dir() and not child.is_symlink():
            out.append((child.name, child, moved))
    return out


def rows(root: Path, *, today: date | None = None) -> list[dict]:
    """What Recently Deleted draws for trashed banks, newest first: no word of a page, only the name, size and day."""
    out = []
    for dirname, path, moved in sorted(_entries(root), key=lambda e: e[2], reverse=True):
        name = _DIR.fullmatch(dirname)["name"]
        out.append({"id": ID_PREFIX + dirname, "kind": "bank", "state": "deleted", "title": name,
                    "day": moved.date().isoformat(), "at": moved.isoformat(timespec="seconds"), "by": "person",
                    "counts": {"bytes": _size(path)}, "conversations": 0,
                    "days_left": days_left(moved, today=today)})
    return out


def ids(root: Path) -> set[str]:
    return {ID_PREFIX + d for d, _p, _m in _entries(root)}


def due(root: Path, *, today: date | None = None) -> bool:
    return any(days_left(m, today=today) <= 0 for _d, _p, m in _entries(root))


def _rm_error(func, path, _exc) -> None:
    # git packs are read-only: make the entry writable and try once more.
    try:
        os.chmod(path, 0o700)
        func(path)
    except OSError:
        pass


def purge(root: Path, only: set[str] | None = None, *, expired: bool = False, today: date | None = None) -> int:
    """Remove trashed banks for good: every one (``only`` None), the named ones, or just those past their 30 days
    (``expired``). Returns how many went. Never raises for one bank that would not go; it is tried again next pass."""
    root = Path(root)
    try:
        live = _live_dirs(root)
    except _Unsafe:
        logger.warning("Trashed banks were not emptied: the registry could not be read")
        return 0
    gone = 0
    for dirname, path, moved in _entries(root):
        if only is not None and ID_PREFIX + dirname not in only:
            continue
        if expired and days_left(moved, today=today) > 0:
            continue
        if path.resolve() in live:
            continue   # a registered bank is never emptied from here
        try:
            with private_store.raw("removing a whole trashed memory, never reading it"):
                shutil.rmtree(path, onerror=_rm_error)   # by path on Windows, so the tripwire would see it list
            (path.parent / f"{dirname}.numbers.json").unlink(missing_ok=True)
        except OSError as exc:
            logger.warning(f"A trashed bank was not emptied ({type(exc).__name__})")
            continue
        if path.exists():
            continue
        with _LOCK:
            _SIZES.pop(str(path), None)
        gone += 1
    if gone:
        logger.info(f"Emptied {gone} trashed bank{'s' if gone != 1 else ''}")
    return gone


def trash(root: Path, name: str) -> Path:
    """Move a bank into the trash (``bank_registry.trash_bank``, whose refusals pass through) with everything kept for
    it outside the bank: its numbers wait beside it (ruling 55), its people directory and the counters, records and
    headers derived from it go. Called by ``DELETE /banks/{name}`` and by a computer's own kept memory once it was
    brought into another one (G132); each refuses in its own words."""
    from api.services import (fading_offers, given_away, header_snapshot, lazy_articles, page_reads, people_directory,
                              phone_numbers, question_seen, saved_posts, source_edits, training_record)

    # The bank's id, read first: the trash drops its registry record, and its read counter (`page_reads`, outside every
    # bank, ruling 70) is named by it.
    counter_id = bank_registry.bank_id(root, name)
    held_path = bank_registry.bank_dir(root, name)
    training_record.forget_bank(held_path)    # G283: what Cicada asked its models about it goes with it
    dst = bank_registry.trash_bank(root, name)
    phone_numbers.park_for_trash(name, dst)
    # Kept LinkedIn connections and Contacts' waiting cards live outside every bank: names never outlive their bank.
    people_directory.forget(name)
    page_reads.forget_bank(counter_id)        # which pages the person read is theirs: it goes with the bank
    lazy_articles.forget_bank(counter_id)     # the Writer shadow's ids go with the bank too
    source_edits.forget_bank(counter_id)      # G244: an agent's edit waiting for a sync goes with its bank
    given_away.forget_bank(counter_id)        # G279: to whom pages of it were given goes with it
    fading_offers.forget_bank(counter_id)     # ruling 86 (e): when a fading question was offered goes with its bank
    question_seen.forget_bank(counter_id)     # G98: when its questions were opened goes with it
    saved_posts.forget(held_path)             # G246: the records derived from its files go with it
    header_snapshot.forget(held_path)         # its parsed headers go with it
    return dst

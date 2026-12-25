"""When a fading question was offered in a conversation (ruling 86 (e), owner 2026-11-30, approved 2026-12-01).

A fading ("decay") question comes up only rarely, by meaning (`question_meaning.FADING_MARGIN`). Each day one is handed
to an agent (the prompt hook's card, `cicada_check_nudges(mode="ask")`, recall) is one **offer**. A question still open
after :data:`PARK_OFFERS` offers whose first and last are at least :data:`PARK_SPAN_DAYS` apart is **unanswered**: Sleep
parks its page quietly (archived, undoable, `inbox_tend`'s ``unanswered`` rule). The count started on 2026-12-01, empty.

**Where, and what a row is.** ``$CICADA_HOME/fading-offers/<bank id>.json`` (0700 dir, 0600 file), one file per memory
named by the bank's id (as `page_reads` names its own): ``{inbox item id: [day, ...]}``, at most one day per offer day and at
most :data:`KEEP_DAYS` days per item. Ids and days only: no words, no page names. Outside every bank and git, never
served by any route or tool. Not counted: a demo bank, a replica, Cicada's own spawns (``CICADA_CAPTURE`` or
``CICADA_RECALL`` off). A missing or unreadable file is no offers, never an error. Deleting a bank deletes its file
(:func:`forget_bank`).
"""
from __future__ import annotations

import json
import os
import threading
from datetime import date
from pathlib import Path
from api.services import private_store

#: Offers before a question counts as unanswered, and the least days between the first and the last.
PARK_OFFERS = 2
PARK_SPAN_DAYS = 14
#: Days kept per question (the newest).
KEEP_DAYS = 8

_LOCK = threading.Lock()


def _bank_id(memory_path: Path) -> str | None:
    """The bank's id from the registry beside it (as `page_reads` names its files), or None: nothing is counted until
    the backend has given the bank one."""
    from api.services import bank_registry

    mp = Path(memory_path)
    try:
        if mp.parent.name == bank_registry.BANKS_SUBDIR and bank_registry.registry_path(mp.parent.parent).exists():
            root, name = mp.parent.parent, mp.name
        else:
            root, name = mp, bank_registry.name_of(mp)
        return bank_registry.bank_id(root, name) or None
    except Exception:  # noqa: BLE001 - an id is never worth an error
        return None


def _file(memory_path: Path) -> Path | None:
    return file_in("fading-offers", memory_path)


def file_in(area: str, memory_path: Path) -> Path | None:
    """This bank's file in one of Cicada's home areas, or None where nothing is counted (the module's note)."""
    from api.services import demo_guard, runtime_layout

    if any(str(os.environ.get(k, "")).strip().lower() == "off" for k in ("CICADA_CAPTURE", "CICADA_RECALL")):
        return None
    try:
        if runtime_layout.is_replica() or demo_guard.is_demo(Path(memory_path)):
            return None
    except Exception:  # noqa: BLE001
        return None
    key = _bank_id(Path(memory_path))
    if not key:
        return None
    return private_store.home(area, f"{key}.json")


def _read(path: Path) -> dict[str, list[str]]:
    try:
        raw = json.loads(private_store.read_text(path))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): [str(d) for d in v if isinstance(d, str)] for k, v in raw.items() if isinstance(v, list)}


def offered(memory_path: Path, item_id: str, *, today: str | None = None) -> None:
    """Note that a fading question was handed to an agent today. Never raises."""
    path = _file(memory_path)
    if path is None or not item_id:
        return
    day = today or date.today().isoformat()
    try:
        with _LOCK:
            rows = _read(path)
            days = rows.get(item_id, [])
            if day in days:
                return
            rows[item_id] = sorted(days + [day])[-KEEP_DAYS:]
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            private_store.write_text(path, json.dumps(rows, sort_keys=True))
    except OSError:
        pass


def days(memory_path: Path, item_id: str) -> list[str]:
    """The days a question was offered, oldest first."""
    path = _file(memory_path)
    return _read(path).get(item_id, []) if path is not None else []


def unanswered(memory_path: Path, item_id: str, since: str | None = None) -> bool:
    """Offered at least :data:`PARK_OFFERS` times, the first and last at least :data:`PARK_SPAN_DAYS` apart. ``since``:
    the question's own creation day, so an id a later question reuses never inherits an older one's offers."""
    offered_days = [d for d in days(memory_path, item_id) if not since or d >= str(since)[:10]]
    if len(offered_days) < PARK_OFFERS:
        return False
    try:
        span = (date.fromisoformat(offered_days[-1]) - date.fromisoformat(offered_days[0])).days
    except ValueError:
        return False
    return span >= PARK_SPAN_DAYS


def forget(memory_path: Path, item_id: str) -> None:
    """Drop a question's offers (its page was parked or answered)."""
    path = _file(memory_path)
    if path is None:
        return
    try:
        with _LOCK:
            rows = _read(path)
            if rows.pop(item_id, None) is None:
                return
            private_store.write_text(path, json.dumps(rows, sort_keys=True))
    except OSError:
        pass


def forget_bank(bank_id: str | None, *, area: str = "fading-offers") -> None:
    """Deleting a bank deletes its offers. Never raises."""

    key = str(bank_id or "").strip()
    if not key or "/" in key or "\\" in key or key.startswith("."):
        return
    try:
        private_store.unlink(private_store.home(area, f"{key}.json"), missing_ok=True)
    except OSError:
        pass

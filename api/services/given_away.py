"""What the person gave to someone else (G279, stage 3): to whom, when, and which pages and conversations, by id.

Kept outside every memory, in ``$CICADA_HOME/given/<memory id>.json``, for one use: when the person deletes something
they gave away, Cicada can't reach the other copy, and says so. It never holds a title or a word that was given. A row
is written when the file is made; there is no telling whether it was ever sent.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from loguru import logger

from api.services import private_store

FOLDER = "given"
_LOCK = threading.Lock()


def _path(bank: Path) -> Path:
    from api.services import fading_offers

    key = fading_offers._bank_id(Path(bank))   # noqa: SLF001 - the one way from a memory's folder to its id
    if not key:
        raise OSError("this memory has no id")
    return private_store.home(FOLDER) / f"{key}.json"


def forget_bank(bank_id: str | None) -> None:
    """The memory went to the trash: what was given from it goes with it."""
    if bank_id:
        private_store.unlink(private_store.home(FOLDER) / f"{bank_id}.json", missing_ok=True)


def _read(path: Path) -> list[dict]:
    try:
        rows = json.loads(private_store.read_text(path)).get("given")
    except FileNotFoundError:
        return []
    return [r for r in rows or [] if isinstance(r, dict)]


def add(bank: Path, to: str, pages: list[str], episodes: list[str], *, now: datetime) -> None:
    path = _path(bank)
    with _LOCK:
        rows = _read(path)
        rows.append({"to": to, "at": now.isoformat(timespec="seconds"), "pages": pages, "episodes": episodes})
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        private_store.write_text(path, json.dumps({"version": 1, "given": rows}, ensure_ascii=False))


def of_conversations(bank: Path, episodes) -> list[dict]:
    """``[{to, on}]``: who holds a copy of something these conversations stood behind, each person once, latest day."""
    wanted, last = set(episodes), {}
    try:
        rows = _read(_path(bank))
    except (OSError, ValueError, AttributeError) as exc:
        logger.warning(f"what was given away can't be read: {type(exc).__name__}")
        return []
    for row in rows:
        if wanted & set(row.get("episodes") or []):
            last[str(row.get("to") or "")] = max(last.get(str(row.get("to") or ""), ""), str(row.get("at") or "")[:10])
    return [{"to": to, "on": on} for to, on in last.items() if to]

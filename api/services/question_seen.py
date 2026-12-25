"""On which days an open question reached the person (G98; the orchestrator, 2026-12-25): its card opened in the app
(:data:`OPENED`), or it was carried into a conversation for an agent to ask (:data:`CARRIED`: the prompt hook's note once it
reached the session, `cicada_check_nudges(mode="ask")`, recall's question block).

Before this nothing said whether a question left open had ever been looked at. Opened is something the person saw; carried is
something an agent was handed, asked or not, so the two are never added up. **Nothing decides by it yet**: silence
(`silence_close`) counts days since a question could be answered, as before.

``$CICADA_HOME/question-seen/<bank id>.json`` (0600), ``{item id: {"opened": [day, ...], "carried": [day, ...]}}``: ids and days,
at most :data:`KEEP_DAYS` days each, never a word. Outside every bank and git; what is not counted is `fading_offers`'
(a demo bank, a replica, Cicada's own spawns). A question's number is kept when it settles, so a row is never another
question's. Deleting a bank deletes its file.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import date
from pathlib import Path

from api.services import fading_offers, private_store

AREA = "question-seen"
OPENED, CARRIED = "opened", "carried"
KEEP_DAYS = 30

_LOCK = threading.Lock()


def _read(path: Path) -> dict[str, dict[str, list[str]]]:
    try:
        raw = json.loads(private_store.read_text(path))
    except (OSError, ValueError):
        return {}
    rows = raw.items() if isinstance(raw, dict) else ()
    return {str(k): {how: [str(d) for d in v.get(how) or []] for how in (OPENED, CARRIED) if isinstance(v.get(how), list)}
            for k, v in rows if isinstance(v, dict)}


def note(memory_path: Path, item_ids, how: str, *, today: str | None = None) -> None:
    """Note that these questions were opened or carried today, once a day each. Never raises."""
    ids = [i for i in item_ids if re.fullmatch(r"inbox-\d{3,}", str(i or ""))]
    path = fading_offers.file_in(AREA, memory_path) if ids and how in (OPENED, CARRIED) else None
    if path is None:
        return
    day = today or date.today().isoformat()
    try:
        with _LOCK:
            rows = _read(path)
            fresh = [i for i in ids if day not in rows.get(i, {}).get(how, [])]
            for i in fresh:
                row = rows.setdefault(i, {})
                row[how] = sorted([*row.get(how, []), day])[-KEEP_DAYS:]
            if fresh:
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                private_store.write_text(path, json.dumps(rows, sort_keys=True))
    except OSError:
        pass


def days(memory_path: Path, item_id: str) -> dict[str, list[str]]:
    """``{"opened": [...], "carried": [...]}`` for one question, oldest first."""
    path = fading_offers.file_in(AREA, memory_path)
    row = _read(path).get(item_id, {}) if path is not None else {}
    return {OPENED: row.get(OPENED, []), CARRIED: row.get(CARRIED, [])}


def forget_bank(bank_id: str | None) -> None:
    """Deleting a bank deletes its file. Never raises."""
    fading_offers.forget_bank(bank_id, area=AREA)

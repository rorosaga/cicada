"""What a paired phone may look for in the memory (ruling 116, owner 2026-12-21: "the phone may search, ask and list page
names"; amends rulings 38 and 95): page names by group, pages that match some words, and a question answered by Cicada's
own Ask.

Everything here names pages and conversations and says what Ask wrote; a conversation's text never leaves through it.
Nothing is written: a question and its answer live in this process only, for the phone that asked, and go
:data:`KEEP_S` after the answer. Never logged, never in telemetry (the training record of ruling 115, while on, keeps
Ask's model calls as it does for the Mac).
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import OrderedDict, deque
from pathlib import Path

logger = logging.getLogger(__name__)

#: The Memory tab's groups, in order: key and the page types it holds.
GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("projects", ("project",)),
    ("people", ("person",)),
    ("ideas", ("concept",)),
    ("saved", ("media",)),
    ("tools", ("tool", "skill")),
    ("organizations", ("company", "organization")),
    ("places", ("location", "place")),
)
_TYPES = dict(GROUPS)
PAGE_MAX = 100
FIND_MAX = 20
QUERY_MAX = 500
#: How long an answer waits for the phone that asked, how many wait at once, and how many it may ask in an hour (each
#: spends the person's plan or key, and a lost phone holds this door open until it is removed).
KEEP_S = 15 * 60
RUNNING_MAX = 2
KEPT_MAX = 10
PER_HOUR = 40
CONVERSATIONS_MAX = 8
PAGES_MAX = 12
FAILED = "Cicada couldn't answer that just now. Try again."


def _grouped(entries) -> dict[str, list[dict]]:
    by_type = {t: key for key, types in GROUPS for t in types}
    out: dict[str, list[dict]] = {key: [] for key, _ in GROUPS}
    for entry in entries:
        fm = entry.frontmatter or {}
        key = by_type.get(str(fm.get("type") or ""))
        if key is None or str(fm.get("status") or "active") in ("dropped", "archived"):
            continue
        out[key].append({"id": entry.path.stem, "name": str(fm.get("name") or entry.path.stem), "type": fm.get("type"),
                         "lastHeard": str(fm.get("last_referenced") or "")[:10] or None})
    for rows in out.values():
        rows.sort(key=lambda r: r["name"].casefold())
        rows.sort(key=lambda r: r["lastHeard"] or "", reverse=True)
    return out


def groups(memory_path: Path, *, first: int = 5) -> list[dict]:
    """Each group that has a page: how many, and its most recently heard ones by name."""
    from api.services import bank_index

    held = bank_index.derived(memory_path, "entities", "phone-groups", _grouped)
    return [{"key": key, "count": len(rows), "pages": rows[:first]} for key, rows in held.items() if rows]


def group(memory_path: Path, key: str, *, offset: int = 0, limit: int = PAGE_MAX) -> dict | None:
    """One group's page names, most recently heard first, a stretch at a time; None for a group that is not one."""
    from api.services import bank_index

    if key not in _TYPES:
        return None
    rows = bank_index.derived(memory_path, "entities", "phone-groups", _grouped)[key]
    return {"key": key, "count": len(rows), "pages": rows[offset:offset + limit]}


def find(memory_path: Path, query: str, *, whole: bool = False) -> list[dict]:
    """Pages for what the person typed: names as they type (words only), and by meaning too once they ask (``whole``).
    Pages alone: a fact or a conversation that matches is what asking is for."""
    from api.services import search_service

    text = " ".join((query or "").split())[:200]
    if not text:
        return []
    got = search_service.search(memory_path, text, kinds=("entity", "media"), mode="hybrid" if whole else "prefix",
                                per_kind=FIND_MAX)
    hits = got["results"] if isinstance(got, dict) else got.results
    rows = []
    for hit in hits:
        h = hit if isinstance(hit, dict) else hit.model_dump()
        rows.append({"id": h["id"], "name": h["name"], "type": h.get("type")})
    return rows[:FIND_MAX]


def _conversations(memory_path: Path, result: dict) -> tuple[list[dict], int]:
    """The conversations an answer rests on, by title and day, newest first, and how many there are in all."""
    from api.services import bank_index, sensitive_titles

    days = {c["episode_id"]: c.get("day") or "" for c in result.get("conversations") or [] if c.get("episode_id")}
    ids = list(dict.fromkeys([e for c in result.get("citations") or [] for e in c.get("source_episodes") or []] + list(days)))
    rows = []
    for eid in ids:
        entry = bank_index.file(memory_path, "episodes", f"{eid}.md") if re.fullmatch(r"ep_[A-Za-z0-9._-]{1,200}", str(eid)) else None
        fm = dict(entry.frontmatter or {}) if entry is not None else {}
        if not fm or fm.get("deleted"):
            continue
        rows.append({"title": sensitive_titles.title_shown(fm.get("title"), fm) or "A conversation",
                     "day": days.get(eid) or str(fm.get("timestamp") or "")[:10] or None})
    rows.sort(key=lambda r: r["day"] or "", reverse=True)
    return rows[:CONVERSATIONS_MAX], len(rows)


def shown(memory_path: Path, result: dict) -> dict:
    """Ask's answer, cut to what a phone shows: the words, how sure, what is not known, the pages by name and the
    conversations by title. Never a snippet, a span, a file path or an id that opens someone else's words."""
    pages = {c["entity_id"]: c.get("display_name") or c.get("entity_name") or c["entity_id"]
             for c in result.get("citations") or [] if c.get("entity_id")}
    conversations, total = _conversations(memory_path, result)
    return {"text": str(result.get("answer") or ""), "confidence": float(result.get("confidence") or 0),
            "gaps": [str(g) for g in result.get("gaps") or []],
            "pages": [{"id": i, "name": n} for i, n in list(pages.items())[:PAGES_MAX]],
            "conversations": conversations, "conversationCount": total,
            "failure": result.get("failure"), "resetsAt": result.get("resets_at")}


class TooMany(Exception):
    """This phone has as many questions out, or has asked as many this hour, as it may; the message says which."""


class Asks:
    """The questions phones asked, each one's answer kept for the device that asked it (and the memory it asked)."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._jobs: dict[str, OrderedDict[str, dict]] = {}
        self._times: dict[str, deque[float]] = {}

    def _sweep(self, now: float) -> None:
        for device, jobs in list(self._jobs.items()):
            for key in [k for k, j in jobs.items() if j["done"] is not None and now - j["done"] > KEEP_S]:
                del jobs[key]
            if not jobs:
                del self._jobs[device]

    def start(self, device_id: str, ask_id: str, memory: str) -> bool:
        """True when this question is new and should be answered; False when it is already here (a repeated send)."""
        with self._lock:
            now = self._clock()
            self._sweep(now)
            jobs = self._jobs.get(device_id) or OrderedDict()
            if ask_id in jobs:
                return False
            if sum(1 for j in jobs.values() if j["done"] is None) >= RUNNING_MAX:
                raise TooMany("Cicada is still answering your last questions.")
            times = self._times.setdefault(device_id, deque())
            while times and now - times[0] > 3600:
                times.popleft()
            if len(times) >= PER_HOUR:
                raise TooMany("That is a lot of questions in one hour. Try again later, or ask on your computer.")
            times.append(now)
            while len(jobs) >= KEPT_MAX:
                jobs.popitem(last=False)
            jobs[ask_id] = {"memory": memory, "done": None, "answer": None}
            self._jobs[device_id] = jobs
            return True

    def finish(self, device_id: str, ask_id: str, answer: dict) -> None:
        with self._lock:
            job = self._jobs.get(device_id, {}).get(ask_id)
            if job is not None:
                job.update(done=self._clock(), answer=answer)

    def get(self, device_id: str, ask_id: str, memory: str) -> dict | None:
        """The question as it stands, or None: never asked by this device, asked of another memory, or gone."""
        with self._lock:
            self._sweep(self._clock())
            job = self._jobs.get(device_id, {}).get(ask_id)
            if job is None or job["memory"] != memory:
                return None
            return {"id": ask_id, "state": "working" if job["done"] is None else "done", "answer": job["answer"]}


asks = Asks()


def failed() -> dict:
    return {"text": FAILED, "confidence": 0.0, "gaps": [], "pages": [], "conversations": [], "conversationCount": 0,
            "failure": "error", "resetsAt": None}


def answer(memory_path: Path, query: str, *, resolved) -> dict:
    """The Mac's own Ask, the same loop and rules, cut to :func:`shown`. Never raises: a fault is said in words."""
    from api.services import ask_loop, engine_readiness

    try:
        return shown(memory_path, ask_loop.ask(memory_path, query, resolved=resolved,
                                               no_engine=engine_readiness.key_missing(resolved)))
    except Exception as exc:  # noqa: BLE001 - a phone waits on this; the kind of fault only, never the question
        logger.warning("phone ask failed: %s", type(exc).__name__)
        return failed()

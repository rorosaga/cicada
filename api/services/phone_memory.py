"""What a paired phone may look for in the memory (ruling 117, owner 2026-12-21: "the phone may search, ask and list page
names"; amends rulings 38 and 95): page names by group, pages that match some words, and a question answered by Cicada's
own Ask.

Everything here names pages and conversations and says what Ask wrote; a conversation's text never leaves through it.
A question and its answer are never written: they live in this process only, for the phone that asked, and go
:data:`KEEP_S` after the answer. The times it asked are kept (``phone_asks.json``), so a restart does not start its hour or its day again. Never logged, never in telemetry (the training record of ruling 115, while on, keeps
Ask's model calls as it does for the Mac).
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path

from api.services import day_words, device_tokens, private_store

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
#: How long an answer waits for the phone that asked, how many wait at once, and how many it may ask in an hour and in a day (each
#: spends the person's plan or key, and a lost phone holds this door open until it is removed).
KEEP_S = 15 * 60
RUNNING_MAX = 2
KEPT_MAX = 10
PER_HOUR = 40
PER_DAY = 200
DAY_S = 24 * 3600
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
    from api.services import bank_index, episode_ids, sensitive_titles

    days = {c["episode_id"]: c.get("day") or "" for c in result.get("conversations") or [] if c.get("episode_id")}
    ids = list(dict.fromkeys([e for c in result.get("citations") or [] for e in c.get("source_episodes") or []] + list(days)))
    rows = []
    for eid in ids:
        entry = bank_index.file(memory_path, "episodes", f"{eid}.md") if episode_ids.EPISODE_STEM_RE.fullmatch(str(eid)) else None
        fm = dict(entry.frontmatter or {}) if entry is not None else {}
        if not fm or fm.get("deleted"):
            continue
        rows.append({"title": sensitive_titles.title_shown(fm.get("title"), fm) or "A conversation",
                     "day": days.get(eid) or str(episode_ids.local_day(fm.get("timestamp")) or "") or None})
    rows.sort(key=lambda r: r["day"] or "", reverse=True)
    return rows[:CONVERSATIONS_MAX], len(rows)


_EPISODE_ID = r"`?\bep_[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*`?"
#: Ids alone in brackets, which only cite; then an id inside a sentence, with the word for it before it.
_CITED = re.compile(rf"\s*[\[(]{{1,2}}\s*{_EPISODE_ID}(?:\s*(?:,|;|and)\s*{_EPISODE_ID})*\s*[\])]{{1,2}}")
_NAMED = re.compile(rf"(?:\b(?:the |an? )?(?:episode|conversation)s? )?{_EPISODE_ID}", re.IGNORECASE)


def _without_ids(text: str) -> str:
    """Ask's words with no episode id in them: a citation goes, a mention becomes the conversation's day."""
    def day(m: re.Match) -> str:
        on = re.search(r"ep_(\d{4}-\d{2}-\d{2})", m.group(0))
        return f"a conversation from {on.group(1)}" if on else "a conversation"

    return _NAMED.sub(day, _CITED.sub("", text))


def _said(text, names=()) -> str:
    return day_words.in_answer(_without_ids(str(text)), keeping=names)


def _names(result: dict) -> list[str]:
    """The pages and conversations an answer rests on, by name: a day inside one stays as it is written."""
    return [str(n) for n in (*(c.get(k) for c in result.get("citations") or [] for k in ("display_name", "entity_name")),
                             *(c.get("title") for c in result.get("conversations") or [])) if n]


def shown(memory_path: Path, result: dict) -> dict:
    """Ask's answer, cut to what a phone shows: the words, how sure, what is not known, the pages by name and the
    conversations by title; days in words. Never a snippet, a span, a file path or an id that opens someone else's
    words."""
    pages = {c["entity_id"]: c.get("display_name") or c.get("entity_name") or c["entity_id"]
             for c in result.get("citations") or [] if c.get("entity_id")}
    conversations, total = _conversations(memory_path, result)
    names = _names(result)
    return {"text": _said(result.get("answer") or "", names), "confidence": float(result.get("confidence") or 0),
            "gaps": [_said(g, names) for g in result.get("gaps") or []],
            "pages": [{"id": i, "name": n} for i, n in list(pages.items())[:PAGES_MAX]],
            "conversations": conversations, "conversationCount": total,
            "failure": result.get("failure"), "resetsAt": result.get("resets_at")}


def _times_path() -> Path:
    return device_tokens.store_dir() / "phone_asks.json"


class TooMany(Exception):
    """This phone has as many questions out, or has asked as many this hour, as it may; the message says which."""


class Asks:
    """The questions phones asked, each one's answer kept for the device that asked it (and the memory it asked)."""

    def __init__(self, clock=time.monotonic, wall=time.time):
        self._clock = clock
        self._wall = wall
        self._lock = threading.Lock()
        self._jobs: dict[str, OrderedDict[str, dict]] = {}
        self._times: dict[str, list[float]] | None = None   # read at the first question

    def _asked(self) -> dict[str, list[float]]:
        """When each phone asked in the last day, by the wall clock: device ids and times, nothing else."""
        now = self._wall()
        if self._times is None:
            try:
                held = json.loads(private_store.read_text(_times_path()))
                self._times = {str(d): [float(t) for t in times] for d, times in held.items()}
            except FileNotFoundError:
                self._times = {}
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                logger.warning("phone ask times not read: %s", type(exc).__name__)
                self._times = {}
        # A time ahead of the clock counts: setting it back clears neither limit.
        self._times = {d: kept for d, times in self._times.items() if (kept := [t for t in times if now - t <= DAY_S])}
        return self._times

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
            asked = self._asked()
            times = asked.setdefault(device_id, [])
            if len(times) >= PER_DAY:
                raise TooMany(f"You've asked {PER_DAY} questions from this phone in the last day, which is its limit. "
                              "Ask on your computer, or here again later.")
            now_wall = self._wall()
            if sum(1 for t in times if now_wall - t <= 3600) >= PER_HOUR:
                raise TooMany("That is a lot of questions in one hour. Try again later, or ask on your computer.")
            times.append(now_wall)
            try:
                device_tokens.store_dir()
                private_store.write_text(_times_path(), json.dumps(asked))
            except OSError as exc:
                logger.warning("phone ask times not kept: %s", type(exc).__name__)
            # The oldest answered one makes room, never one still running: that would stop counting as running.
            while len(jobs) >= KEPT_MAX:
                del jobs[next(k for k, j in jobs.items() if j["done"] is not None)]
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


def _question(memory_path: Path, query: str, result: dict, skip: list[str]) -> dict | None:
    """The open question that belongs under this answer (ruling 120), whole, as the phone's list has it: chosen by
    `ask_question`, as for the Mac. ``gaps``: the "not in memory" lines it says already, in the words the phone shows."""
    from api.services import ask_question, catchup_queue, inbox_service

    found = ask_question.for_answer(memory_path, query, result, skip=skip)
    if found is None:
        return None
    try:
        items = catchup_queue.build(inbox_service.load_inbox(memory_path))["items"]
    except Exception as exc:  # noqa: BLE001 - the answer is written; a question is never worth losing it
        logger.warning("no question for the phone: %s", type(exc).__name__)
        return None
    item = next((i for i in items if i["itemId"] == found["id"]), None)
    return {"item": item, "gaps": [_said(g, _names(result)) for g in found["gaps"]]} if item else None


def answer(memory_path: Path, query: str, *, resolved, skip: list[str] | None = None) -> dict:
    """The Mac's own Ask, the same loop and rules, cut to :func:`shown`. Never raises: a fault is said in words.
    ``skip``: the phone shows a question under the answer, and has shown these; None when it shows none."""
    from api.services import ask_loop, engine_readiness

    try:
        result = ask_loop.ask(memory_path, query, resolved=resolved, no_engine=engine_readiness.key_missing(resolved))
        out = shown(memory_path, result)
        if skip is not None:
            out["question"] = _question(memory_path, query, result, skip)
        return out
    except Exception as exc:  # noqa: BLE001 - a phone waits on this; the kind of fault only, never the question
        logger.warning("phone ask failed: %s", type(exc).__name__)
        return failed()

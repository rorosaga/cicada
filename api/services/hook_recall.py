"""Implicit recall through the harnesses' own hooks (G149).

G105 took capture away from the chatting model: the harness's Stop hook saves
every session whether or not a model calls ``cicada_save_episode``. Recall
never got the same treatment. ``cicada_recall``, ``cicada_ask`` and the rest
reach a model only when it chooses to call them, and a skipped call is silent
(G149; G105's own measurement was zero MCP invocations in 12 days). This
module is what the SessionStart and UserPromptSubmit hooks
(``api/hooks/recall.py`` → ``POST /capture/hook-context``) put in front of the
model instead:

* SessionStart → the connection primer (G75, ``handshake.load_or_build``)
  under a "From Cicada" header. This is G76(b)(iv)'s unshipped half, and it
  replaces ``HOOK_POINTER``'s request that the model call a tool (R-H8).
* UserPromptSubmit → at most three pages the message NAMES (R-H2), each with
  its one-line summary and at most two current claims with their dates, plus
  at most one open inbox question about what the message is about (the ask
  gate, ``inbox_ask_gate``: naming the page is not enough). The note is ≤ 400 tokens, or
  nothing (R-H5).

Rails:
* Engine-free: FTS reads from the derived index (G136), plus one query
  embedding only when the on-device embedder is already loaded (R-H4).
* Read-only: nothing here writes a bank.
* The prompt is never logged, stored or sent to telemetry (G136 K9, R-H10),
  so nothing on this path calls ``logger.exception``. Loguru's ``diagnose``
  would print the prompt from a frame's locals.
* A miss injects nothing.
"""
from __future__ import annotations

import contextlib
import contextvars
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from functools import partial
from pathlib import Path

from loguru import logger

from api.services import (
    bank_registry, continuity, continuity_sessions, episode_ids, handshake, mcp_tools, page_use, recall_text,
    saved_lookup, saved_words, search_index, state_dictionary, telemetry, text_fold,
)
from api.services.claims import is_current, is_record, parse_claims, unsure_note

# Budgets (R-H5, R-H6).
PROMPT_BUDGET_S = 0.300
PRIMER_BUDGET_S = 0.800
HYBRID_RESERVE_S = 0.150
MAX_TOKENS = 400
MAX_PAGES = 3
MAX_CLAIMS_PER_PAGE = 2
NAME_CHARS = 80
SUMMARY_CHARS = 140
CLAIM_CHARS = 140
QUESTION_CHARS = 120
# The prompt window (R-H5); PROMPT_MAX_CHARS is the route's hard limit (a 422 past it).
PROMPT_MAX_CHARS = 20_000
HEAD_CHARS = 6_000
TAIL_CHARS = 2_000
MAX_TERMS = 48
# The candidate cut (G149 final review). Eligibility is applied in SQL before
# it, but eligible pages that can never count as named — one-word concepts and
# skills — still compete on bm25, and short titles win: at 40 a prompt naming
# 45 of them crowded out the person it also named. `docs()` is one IN query and
# `mention_strength` a dict lookup per row, so 400 keeps the p95 (latency test).
CANDIDATES = 400
MAX_NAME_WORDS = 8
MIN_WORD_CHARS = 3
# The floor (R-H2).
SINGLE_WORD_TYPES = frozenset({"person", "project", "company", "tool", "location"})
SKIP_TYPES = frozenset({"media", "directory", "deadline"})
LIVE_STATUSES = frozenset({"active", "decaying"})
# Freshness and memory (R-H7).
FRESHNESS_S = 30.0
RECENT_TURNS = 2
MAX_SESSIONS = 512
MODEL_TTL_S = 60.0
SEMANTIC_K = 30
SEMANTIC_CHARS = 2_000

REASONS = ("injected", "primer", "no_terms", "no_match", "recently_shown", "index_not_ready", "no_bank",
           "timeout", "error", "reading", "topic", "saved", "unread", "not_typed", "rule")
#: A harness runs the prompt hook for text it wrote itself too (Claude Code: a background task reporting back). Such a
#: prompt opens with the harness's own notice and then the tag capture knows it by, so the tag is looked for here.
NOT_TYPED_HEAD_CHARS = 1_000
# The topic leg (2026-10-29): a message that names no page gets at most TOPIC_LINES current claims its words find.
TOPIC_LINES = 3
#: Ruling 86 (b): the longest the note's question card may be (the card clips its quote first).
NOTE_QUESTION_CHARS = 700
TOPIC_PER_PAGE = 2
#: The message's own subject words read for the leg, from its end (the question closes a message).
TOPIC_TERMS = 16
#: Rows counted per word for its rarity: past this the word is common in any bank that has it.
TOPIC_DF_CAP = 2_000
#: A word held by more than this share of the bank's claims finds nothing (the person's own name, "project").
TOPIC_COMMON_SHARE = 0.02
#: …never fewer claims than this: in a small bank no word is common.
TOPIC_COMMON_FLOOR = 5
#: Rare subject words a claim must share with the message (its own words, its page's name, its predicate/object):
#: every one when the message has two or three, :data:`TOPIC_FULL` of them when it has more — "fix the failing test in
#: the parser" is not about a belief that holds "test" and "parser".
TOPIC_MIN_SHARED = 2
TOPIC_FULL = 3
#: …and the share of the message's rare-word weight they must carry: two incidental words of a long paste are not
#: what it is about.
TOPIC_MIN_COVER = 0.4
#: Candidates read for text and payload, best-scored first.
TOPIC_CANDIDATES = 40
# G110 slice 1a (plan C4): where the last session in this folder stopped.
#: SessionStart sources that get a continuity block; resume/compact/fork carry their
#: own history, and a missing or unknown source is treated as unknown — no block
#: (fail closed: an older hook that never sends it must not inject into a resume).
CONTINUITY_SOURCES = ("startup", "clear")
SESSION_SOURCES = ("startup", "resume", "clear", "compact", "fork")
#: Tokens the primer leaves free when a block will ride beside it.
CONTINUITY_RESERVE = 300
#: What the note's own header takes of the same rail. Fitted to all of it, the primer and its header came to 1,827 and the
#: session got one line saying the primer did not fit: about 190 of the 470 starts that got a note (G274, 2026-12-11).
HEADER_RESERVE = len(recall_text.PRIMER_HEADER) // 4 + 2
#: The registry's slice of a request's deadline; the time kept after assembly
#: for composition; the least left for the post-assembly `continues` write.
REGISTRY_SLICE_S = 0.05
ASSEMBLY_RESERVE_S = 0.12
CONTINUES_MIN_S = 0.03
#: ``kept``: the pointer came from the session list as last read, because the look at what is new ran past the budget.
#: ``kept_none``: that list was read and holds no session for this folder (a new folder or worktree: no pointer is the
#: right note), and the look at what is new did not finish. ``kept_cold``: this process holds no list yet (it is still
#: warming up after a restart) or the session it named changed since, and the look did not finish. ``deadline`` is then
#: left for a start whose budget ran out before the list was asked: the primer or the registry took it.
CONTINUITY_STATES = ("latest", "explicit", "ambiguous", "none", "skipped_source", "no_room", "kept", "kept_none",
                     "kept_cold", "deadline", "error")
REGISTRY_STATES = ("ok", "busy", "skipped", "error", "unavailable", "none")

#: Folded words that name nothing (R-H2, R-H3): English and Spanish function
#: words plus the verbs and nouns every coding prompt uses. A name made only of
#: them is never a mention; a term that is one never becomes an FTS candidate.
STOPWORDS = frozenset("""
a about above after again all also am an and any are as at be because been before being below between both but by
can cannot could did do does doing done down during each else ever every few for from further get gets getting give
go goes going gone got had has have having he her here hers him his how however i if in into is it its just let lets
like made make makes many may me might more most much must my need needs no nor not now of off ok okay on once only
or other our ours out over own please quite rather really same see seem she should so some still such sure than
thank thanks that the their theirs them then there these they thing things this those though through thus to too
under until up upon us use used using very via want wants was way we well were what whatever when where whether which
while who whom whose why will with within without would yes yet you your yours yourself
add check fix help look show tell write run try new old one two first last next today tomorrow yesterday time file
files code change changes update work working
al algo alguna algun como con contra cual cuando del desde donde ella ellas ellos entre era esa ese eso esta estas
este esto estos fue hay las les los mas muy nada nos otra otro para pero poco por porque que quien sea ser sin sobre
son sus tambien tengo una uno unos gracias hola hacer puedes quiero
""".split())


@dataclass(frozen=True)
class Injection:
    """What one hook firing gets: the note (or ``None``), the pages it shows
    (what the session window remembers), and why, as an enum from ``REASONS``
    that the ledger and ``recall.log`` carry instead of text."""

    text: str | None
    injected: tuple[str, ...] = ()
    reason: str = "no_match"
    inbox_id: str | None = None
    # G110: enums for the ledger, request-scoped (never a shared counter).
    continuity: str = "none"
    rendering: str = "none"
    registry: str = "none"
    #: G274: the key of the rule it carries, for the route to mark told once it went out.
    rule: str | None = None

    @property
    def tokens(self) -> int:
        """The chars/4 proxy the handshake uses (its R10): no tokenizer offline."""
        return len(self.text) // 4 if self.text else 0

    @classmethod
    def none(cls, reason: str) -> "Injection":
        return cls(None, (), reason)


class Ready:
    """What a note has finished so far (G149, 2026-12-08): the route sends it when the budget runs out, instead
    of nothing. The note is built leg by leg (the pages it names, then the saved hits, then a conversation Sleep has not
    read); each finished leg is offered here, so a leg that overruns (a long message, pages read back in after a pause)
    costs only itself. Live on 2026-12-07, 17 of 20 long messages timed out and sent nothing, though on a copy of the bank
    their pages took ~50 ms of a 4,000-character message's note and the unread leg ~150."""

    __slots__ = ("note", "bank", "registry", "stages", "at", "cpu_ms", "_arrived", "_cpu0", "steps", "step_at", "whole",
                 "_late", "_lock")

    def __init__(self) -> None:
        self.note: Injection | None = None
        self.bank: str | None = None
        #: A session start's registry write, once it is done: the ledger row of a note sent late still says how it went.
        self.registry: str | None = None
        #: Where the time went (2026-12-15, brief start_latency): milliseconds per finished stage (:data:`STAGES`), the
        #: stage still running when the row was written (``at``: the one a late note was held up in), and the CPU the
        #: note's own thread used. Wall time far above that CPU is a thread waiting for its turn (the machine or this
        #: process's other threads), not a slow step. Numbers and enums only.
        self.stages: dict[str, int] = {}
        self.at: str | None = None
        self.cpu_ms: int | None = None
        self._arrived = time.perf_counter()
        self._cpu0: float | None = None
        #: 2026-12-22: the parts of the ``note`` stage (:data:`STEPS`) the same way, and the one running now. ``vector`` is
        #: the wait for the message's vector and its lookup; inside ``question`` and ``topic`` it counts in both.
        self.steps: dict[str, int] = {}
        self.step_at: str | None = None
        #: What the note came to once its thread ended, late or not: a reason, two counts and two durations.
        self.whole: dict | None = None
        self._late = None
        self._lock = threading.Lock()

    def finished(self, reason: str, shown: int) -> None:
        """The note's thread has ended: a late note's ledger row was waiting to say what it would have been."""
        cpu = None if self._cpu0 is None else int((time.thread_time() - self._cpu0) * 1000)
        with self._lock:
            self.whole = {"would": reason, "would_show": int(shown),
                          "done_ms": int((time.perf_counter() - self._arrived) * 1000), "done_cpu_ms": cpu}
            write, self._late = self._late, None
        if write is not None:
            write()

    def when_finished(self, write) -> None:
        """Call ``write`` once: when the note's thread ends (now, if it has), or after :data:`LATE_ROW_S` without that."""
        with self._lock:
            ended = self.whole is not None
            if not ended:
                self._late = write
        if ended:
            write()
            return
        timer = threading.Timer(LATE_ROW_S, self._give_up)
        timer.daemon = True
        timer.start()

    def _give_up(self) -> None:
        with self._lock:
            write, self._late = self._late, None
        if write is not None:
            write()

    @contextlib.contextmanager
    def step(self, name: str):
        outer, self.step_at = self.step_at, name
        t = time.perf_counter()
        try:
            yield
        finally:
            self.steps[name] = self.steps.get(name, 0) + int((time.perf_counter() - t) * 1000)
            self.step_at = outer

    def begun(self) -> None:
        """The note's thread has started: the wait before it is the ``queue`` stage."""
        self.stages["queue"] = int((time.perf_counter() - self._arrived) * 1000)
        self._cpu0 = time.thread_time()

    @contextlib.contextmanager
    def stage(self, name: str):
        self.at = name
        t = time.perf_counter()
        try:
            yield
        finally:
            self.stages[name] = self.stages.get(name, 0) + int((time.perf_counter() - t) * 1000)
            if self._cpu0 is not None:
                self.cpu_ms = int((time.thread_time() - self._cpu0) * 1000)
            self.at = None


#: The request's :class:`Ready`, set by :func:`respond` for the note's own thread.
_READY: contextvars.ContextVar[Ready | None] = contextvars.ContextVar("hook_recall_ready", default=None)


#: The stages a note's time is told in (the ledger keeps only these names). ``queue``: from the request's arrival to its
#: thread's start; ``bank``: which bank answers; the rest are the start's own steps in order, then a prompt's legs.
STAGES = ("queue", "bank", "primer", "registry", "kept", "walk", "reading", "continues", "rule", "note")


#: The parts of a prompt's ``note`` stage, in order: which pages the message names, their lines, the vector's wait, the
#: open question, the topic lines, the saved hits, the unread conversations.
STEPS = ("names", "pages", "vector", "question", "topic", "saved", "unread")
#: A late note's ledger row waits this long for its thread to end, to say what the note would have been.
LATE_ROW_S = 10.0


def _step(name: str):
    """Time one part of the ``note`` stage on the request's :class:`Ready` (none: nothing is timed)."""
    ready = _READY.get()
    return ready.step(name) if ready is not None else contextlib.nullcontext()


def _stage(name: str):
    """Time one stage of the request's note on its :class:`Ready` (none: nothing is timed)."""
    ready = _READY.get()
    return ready.stage(name) if ready is not None else contextlib.nullcontext()


def _offer(note: Injection) -> Injection:
    """Keep ``note`` as the request's best finished note when it says something; returns it unchanged."""
    ready = _READY.get()
    if ready is not None and note.text:
        ready.note = note   # one reference swap: the route reads whichever note was last whole
    return note


@dataclass(frozen=True)
class PageNote:
    """One page as a note shows it."""

    id: str
    name: str
    type: str
    summary: str
    claims: tuple[tuple[str, str | None], ...] = ()


def prompt_window(prompt: str) -> str:
    """The part of a prompt the hook reads (R-H5): all of it up to 8,000
    characters, else the first 6,000 and the last 2,000. A question typed after
    a pasted log sits at the end, and a 1 MB paste must not cost the budget."""
    prompt = prompt or ""
    if len(prompt) <= HEAD_CHARS + TAIL_CHARS:
        return prompt
    return prompt[:HEAD_CHARS] + "\n" + prompt[-TAIL_CHARS:]


def typed(prompt: str) -> bool:
    """False for a prompt the harness wrote and nobody typed: one that carries, near its start, a tag capture drops as
    unasked (``transcript_extract.UNASKED_TAGS``, a background task's report). The note is for the person's message;
    the words of an agent's report name pages nobody asked about."""
    from api.services import transcript_extract

    head = (prompt or "")[:NOT_TYPED_HEAD_CHARS]
    return not any(f"<{tag}>" in head or f"<{tag} " in head for tag in transcript_extract.UNASKED_TAGS)


def prompt_terms(prompt: str) -> tuple[list[str], list[str]]:
    """``(words, terms)``: the window's folded words in order (phrase matching)
    and its distinct content terms for the FTS candidate read (R-H3), taken from
    the END backwards, because the question usually closes the message."""
    words = text_fold.words(prompt_window(prompt))
    terms: list[str] = []
    seen: set[str] = set()
    for w in reversed(words):
        if len(w) < MIN_WORD_CHARS or w in STOPWORDS or w.isdigit() or w in seen:
            continue
        seen.add(w)
        terms.append(w)
        if len(terms) == MAX_TERMS:
            break
    return words, terms


def clip(text: str, limit: int) -> str:
    """Whitespace collapsed, cut on a word boundary with "…" past ``limit``."""
    flat = " ".join(str(text or "").split())
    if len(flat) <= limit:
        return flat
    cut = flat.rfind(" ", 0, limit - 1)
    return flat[: cut if cut > limit // 2 else limit - 1].rstrip() + "…"


def _says(words: list[str], positions: dict[str, list[int]], phrase: list[str]) -> bool:
    n = len(phrase)
    return any(words[i:i + n] == phrase for i in positions.get(phrase[0], ()))


#: A one-word alias whose word is in this many other page names is a common noun, not a name (2026-10-27):
#: "hackathon", "the hackathon" on one event's page named that event in every message about any hackathon.
COMMON_NAME_PAGES = 3
COMMON_TTL_S = 600.0
_COMMON: dict[str, tuple[float, frozenset[str]]] = {}
_COMMON_LOCK = threading.Lock()


def common_name_words(reader: "search_index.Reader", memory_path: Path, *, fresh: bool = False) -> frozenset[str]:
    """The words at least :data:`COMMON_NAME_PAGES` page names share (folded), from the index's entity rows, cached
    per bank for :data:`COMMON_TTL_S`. Derived from the bank, never a list of nouns. Inside a prompt's note an older
    answer is served and renewed after it (`search_index.warm_reads`); ``fresh`` counts now."""
    key, now = str(memory_path), time.monotonic()
    with _COMMON_LOCK:
        hit = _COMMON.get(key)
    if hit and not fresh and now - hit[0] < COMMON_TTL_S:
        return hit[1]
    if hit and not fresh and search_index._AS_IS.get():
        search_index.request_catch_up(Path(memory_path))
        return hit[1]
    import json

    counts: dict[str, int] = {}
    try:
        rows = reader.conn.execute("SELECT meta FROM docs WHERE kind = 'entity'").fetchall()
    except Exception:  # noqa: BLE001 — no index: nothing is common
        rows = []
    for (raw,) in rows:
        try:
            name = str(json.loads(raw or "{}").get("name") or "")
        except ValueError:
            continue
        for w in set(text_fold.words(name)):
            counts[w] = counts.get(w, 0) + 1
    common = frozenset(w for w, n in counts.items() if n >= COMMON_NAME_PAGES)
    with _COMMON_LOCK:
        _COMMON[key] = (now, common)
    return common


def _content_words(phrase: list[str]) -> list[str]:
    return [w for w in phrase if len(w) >= MIN_WORD_CHARS and w not in STOPWORDS and not w.isdigit()]


def mention_strength(words: list[str], positions: dict[str, list[int]], meta: dict,
                     common: frozenset[str] = frozenset()) -> int:
    """How many words of this page's name, or its best alias, the message says
    in a row. 0 when nothing it says passes the floor (R-H2).

    A name is matched whole, folded the way the index folds it, anywhere in the
    prompt window. A name of two words or more needs at least one real word
    (≥ 3 characters, not a stopword, not a number), so "The One" is not named
    by every "the one". A one-word name counts only for the types one word
    names (a person, a project, a company, a tool, a place): a concept called
    "Memory" is not named by "a memory leak". An alias whose one real word is
    in several page names (``common``, :func:`common_name_words`) — "hackathon",
    "the hackathon" — is a common noun, not this page's name."""
    etype = str(meta.get("type") or "concept")
    best = 0
    for n, label in enumerate([meta.get("name") or "", *(meta.get("aliases") or [])]):
        phrase = text_fold.words(str(label))
        if not phrase or len(phrase) > MAX_NAME_WORDS or len(phrase) <= best:
            continue
        content = _content_words(phrase)
        if not content:
            continue
        if n and len(content) == 1 and content[0] in common:
            continue
        if len(phrase) == 1 and etype not in SINGLE_WORD_TYPES:
            continue
        if _says(words, positions, phrase):
            best = len(phrase)
    return best


def _eligible(doc: search_index.Doc, owner: str | None) -> bool:
    meta = doc.meta
    return (doc.kind == "entity" and doc.ref != owner
            and str(meta.get("status") or "active") in LIVE_STATUSES
            and str(meta.get("type") or "concept") not in SKIP_TYPES)


def _rank_key(meta: dict, strength: int, bm25: float, lately: float = 0.0) -> tuple:
    """The longer name said first, then a one-word-nameable type, then what has come up lately (never confidence, which
    ranks no recall), then FTS's own bm25 (lower is better)."""
    return (-strength, 0 if meta.get("type") in SINGLE_WORD_TYPES else 1, -lately, bm25)


#: Subject words a claim must share with the message, beyond its page's own name, to ride the note on words alone.
CLAIM_SHARED_TERMS = 2


def _claim_fits(text: str, about: set[str], own: set[str], others: tuple[str, ...]) -> bool:
    """Is a claim about what the message is about? It shares :data:`CLAIM_SHARED_TERMS` subject words with the message
    beyond its page's own name, or it names (whole) another page the message names — "<A> works on <B>" when the
    message names both."""
    if len((text_fold.subject_terms(text) - own) & about) >= min(CLAIM_SHARED_TERMS, len(about)):
        return True
    folded = " " + " ".join(text_fold.words(text)) + " "
    return any(f" {name} " in folded for name in others)


def _said(text: str, payload: dict) -> str:
    """A claim as the note shows it, with its mark when nobody confirmed it (`claims.unsure_note`), which no clip cuts."""
    note = unsure_note(payload)
    return clip(text, CLAIM_CHARS) + (f" ({note})" if note else "")


def current_claims(rows: list[tuple[str, dict]], about: set[str] | None = None,
                   own: set[str] = frozenset(), others: tuple[str, ...] = ()) -> list[tuple[str, str | None]]:
    """At most two CURRENT claims, newest first, each with the day it became
    true (R-H5). Closed and superseded claims are history, not recall, and a
    done happening is born closed (G141), so it drops out with them.

    ``about`` (the message's subject words beyond the names it says, :func:`message_subject`) keeps only the claims
    about what the message is about (:func:`_claim_fits`; ``own`` the page's own name words, ``others`` the folded
    names of the other pages the message names) — 2026-10-27: the newest two claims of a city named in a message
    about a job were two lines about other people's affairs. A page the message names keeps its
    summary; no claim is better than an unrelated one. ``None`` or an empty ``about`` — a message that only names the
    page ("how is Alpha going?") — keeps the newest current claims: the page itself is the subject."""
    live = [(text, p) for text, p in rows
            if text.strip() and isinstance(p, dict) and is_current(p)]
    if about:
        live = [(text, p) for text, p in live if _claim_fits(text, about, own, others)]
    live.sort(key=lambda r: (str(r[1].get("valid_from") or ""), float(r[1].get("confidence") or 0.0)),
              reverse=True)
    return [(_said(text, p), str(p.get("valid_from") or "")[:10] or None)
            for text, p in live[:MAX_CLAIMS_PER_PAGE]]


def message_subject(prompt: str, named: tuple[str, ...]) -> set[str]:
    """What a message is about beyond the names it says: its subject words (``text_fold.subject_terms``) without the
    hook's own stopwords (the verbs and nouns every prompt uses) and without the words of the pages it names."""
    names: set[str] = set()
    for name in named:
        names |= text_fold.subject_terms(name)
    return {t for t in text_fold.subject_terms(prompt_window(prompt)) if t not in STOPWORDS} - names


#: A page's live claim rows per file and its stat (G149, 2026-12-07): the pages a message names come back message after
#: message (the project being worked on), and a big page's parse took ~140 ms of the 300 ms note.
_CLAIM_ROWS: "OrderedDict[str, tuple[tuple[int, int], list[tuple[str, dict]] | None]]" = OrderedDict()
_CLAIM_ROWS_LOCK = threading.Lock()
CLAIM_ROWS_PAGES = 128


def _live_claim_rows(memory_path: Path, ref: str) -> list[tuple[str, dict]] | None:
    """A bounded hook page read: old FTS metadata cannot undo a closure. Read again whenever the file changes."""
    from api.services import markdown_parser
    path = memory_path / "entities" / f"{ref}.md"
    try:
        st = path.stat()
    except OSError:
        return None
    key, stamp = str(path), (st.st_mtime_ns, st.st_size)
    with _CLAIM_ROWS_LOCK:
        hit = _CLAIM_ROWS.get(key)
        if hit is not None and hit[0] == stamp:
            _CLAIM_ROWS.move_to_end(key)
            return None if hit[1] is None else list(hit[1])
    try:
        parsed = markdown_parser.parse(path)
        rows = (None if parsed.frontmatter.get("status") == "dropped" else
                [(c.text, search_index.claim_payload(c)) for c in parse_claims(parsed.body) if not is_record(c)])
    except Exception:
        return None
    with _CLAIM_ROWS_LOCK:
        _CLAIM_ROWS[key] = (stamp, rows)
        _CLAIM_ROWS.move_to_end(key)
        while len(_CLAIM_ROWS) > CLAIM_ROWS_PAGES:
            _CLAIM_ROWS.popitem(last=False)
    return None if rows is None else list(rows)


def _page_note(doc: search_index.Doc, claim_rows: list[tuple[str, dict]],
               about: set[str] | None = None, named: tuple[str, ...] = ()) -> PageNote | None:
    meta = doc.meta
    own: set[str] = set()
    labels = [meta.get("name") or doc.ref, *(meta.get("aliases") or [])]
    for label in labels:
        own |= text_fold.subject_terms(str(label))
    mine = {" ".join(text_fold.words(str(label))) for label in labels}
    others = tuple(n for n in named if n and n not in mine)
    claims = tuple(current_claims(claim_rows, about, own, others))
    summary = clip(str(meta.get("summary") or ""), SUMMARY_CHARS)
    if not claims and not summary:
        return None
    return PageNote(doc.ref, clip(str(meta.get("name") or doc.ref), NAME_CHARS),
                    str(meta.get("type") or "concept"), summary, claims)


def compose(pages: list[PageNote], question: str | None) -> str:
    lines = [recall_text.RECALL_HEADER]
    for p in pages:
        lines.append(f"- {p.name} ({p.type}, `{p.id}`)" + (f": {p.summary}" if p.summary else ""))
        lines += [f"  · {text}" + (f" (since {since})" if since else "") for text, since in p.claims]
    if question:
        lines.append(question)
    lines.append(recall_text.RECALL_FOOTER)
    return "\n".join(lines)


def fit(pages: list[PageNote], question: str | None) -> tuple[str, list[PageNote], str | None]:
    """The note within ``MAX_TOKENS`` (R-H5). Cuts, in this order, until it
    fits: each page's second claim (the last page first), the inbox line, every
    page after the first, the summaries to 60 characters, the claims. Returns
    the text and what survived, so the ledger and the session window record
    only what the model was shown. ``("", [], None)`` if even a header, one
    name line and the footer cannot fit (a pathological page id)."""
    pages = list(pages)

    def over() -> bool:
        return len(compose(pages, question)) // 4 > MAX_TOKENS

    for i in reversed(range(len(pages))):
        if not over():
            break
        if len(pages[i].claims) > 1:
            pages[i] = replace(pages[i], claims=pages[i].claims[:1])
    if over():
        question = None
    while over() and len(pages) > 1:
        pages.pop()
    if over():
        pages = [replace(p, summary=clip(p.summary, 60)) for p in pages]
    if over():
        pages = [replace(p, claims=()) for p in pages]
    if over():
        return "", [], None
    return compose(pages, question), pages, question


def _open_question(reader: search_index.Reader, pages: list[PageNote], today: str, *,
                   memory_path: Path | None = None, prompt: str = "") -> tuple[str | None, str | None]:
    """At most one open inbox item about what the message is ABOUT (R-H5; owner, 2026-10-14).

    Chosen by the SAME visibility filter ``cicada_check_nudges`` applies (``mcp_tools.nudge_visible``) over
    the index's inbox rows, then by the in-conversation ask gate (``inbox_ask_gate.relevant``) against the
    message itself: naming a page is no longer enough — the message must be about the question's own
    subject (its predicate, options or words). Only the few items about the shown pages are read from disk,
    for their predicate and options (the index row carries neither). A pointer, never the card. A
    follow-up's question is synthesised at read (G141 PJ-6), not stored, so the gate has nothing to compare
    and a follow-up never rides a note; ``cicada_check_nudges`` still serves it."""
    from api.services import bank_index, inbox_ask_gate

    names = {p.id: p.name for p in pages}
    asked, may_ask = _ASKED_SKIP.get()
    if not may_ask:
        return None, None   # ruling 86 (f): this session had its share
    # Ruling 86 (d): by meaning when the loaded search model and the questions' vectors can answer now (no load here).
    from api.services import inbox_ask_gate as _gate
    from api.services import question_meaning

    with _step("vector"):
        meaning = question_meaning.margins(memory_path, prompt) if memory_path is not None and prompt else None

    def _candidate(d) -> bool:
        if meaning is None or str(d.meta.get("kind") or "") in _gate.IDENTITY_KINDS:
            return mcp_tools.nudge_visible(d.meta, wanted=frozenset(names), today=today, memory_path=memory_path)
        return (meaning.get(d.ref, -1.0) >= question_meaning.NAMED_MARGIN
                and mcp_tools.nudge_visible(d.meta, wanted=frozenset(), today=today, memory_path=memory_path))

    items = [d for d in reader.inbox_docs() if d.ref not in asked and _candidate(d)]
    if not items:
        return None, None
    # The same order the app and the agent's ask mode serve (`question_order`, ruling 70), never the stored priority. The
    # tables are built only when there is more than one item to choose between.
    from api.services import question_order

    if meaning is not None:
        # The closest in meaning first; a fading question only after every other (ruling 86 (e)), the weightiest first.
        def _key(d):
            if str(d.meta.get("kind") or "") == "decay":
                return (1, -question_meaning.fading_weight(memory_path, dict(d.meta), meaning.get(d.ref, 0.0)), d.ref)
            return (0, -meaning.get(d.ref, -1.0), d.ref)

        items.sort(key=_key)
    elif len(items) > 1 and memory_path is not None:
        by_ref = {d.ref: d for d in items}
        rows = []
        for d in items:
            fm = dict(d.meta)
            entry = bank_index.file(memory_path, "inbox", f"{d.ref}.md")
            if entry is not None:
                fm = {**entry.frontmatter, **{k: v for k, v in fm.items() if v not in (None, "")}}
            rows.append((d.ref, fm))
        items = [by_ref[ref] for ref in question_order.ranked(memory_path, rows)]
    else:
        items.sort(key=lambda d: d.ref)
    for item in items:
        if item.meta.get("kind") == "followup":
            continue
        fm = dict(item.meta)
        if memory_path is not None:
            entry = bank_index.file(memory_path, "inbox", f"{item.ref}.md")
            if entry is not None:
                fm = {**entry.frontmatter, **{k: v for k, v in fm.items() if v not in (None, "")}}
            fm = inbox_ask_gate.with_page_names(memory_path, fm)
        margin = meaning.get(item.ref) if meaning is not None else None
        if not inbox_ask_gate.relevant(fm, prompt, names, everyday=inbox_ask_gate.everyday(memory_path, fm),
                                       margin=margin)[0]:
            continue
        entity_id = str(item.meta.get("entity_id") or "")
        names.setdefault(entity_id, str(item.meta.get("entity_name") or entity_id))
        fading = str(item.meta.get("kind") or "") == "decay"
        if memory_path is not None:
            # Ruling 86 (b): the same card every door hands (`nudge_card`): the question as a person would ask it, when it
            # came up and what was said there — built off the request path, read here when ready (`cached_note`).
            from api.services import nudge_card

            if (card := nudge_card.cached_note(memory_path, item.ref)) is not None:
                if fading:
                    from api.services import fading_offers

                    fading_offers.offered(memory_path, item.ref)   # ruling 86 (e): counted toward parking its page
                return clip(card, NOTE_QUESTION_CHARS), item.ref
            nudge_card.warm_note(memory_path, item.ref, names[entity_id], today)
        if fading:
            continue   # a fading question's words exist only in its card (served at read): next prompt, once built
        words = clip(str(item.meta.get("question") or ""), QUESTION_CHARS)
        return recall_text.question_line(names[entity_id], item.ref, entity_id, words), item.ref
    return None, None


def _owner_id(memory_path: Path) -> str | None:
    """The person's own page (G117, via ``_state.md``'s cursor). The primer
    carries it already, and "I" would otherwise name it in every message."""
    state = state_dictionary.read_state(memory_path) or {}
    return str(state.get("owner_id") or "").strip() or None


_MODELS: dict[str, tuple[float, str | None]] = {}
_MODELS_LOCK = threading.Lock()


def _recorded_model(memory_path: Path) -> str | None:
    """The embedding model this bank's vectors were built with (``index_meta``),
    re-read at most once a minute, because opening the vector db loads an
    extension."""
    key, now = str(memory_path), time.monotonic()
    with _MODELS_LOCK:
        hit = _MODELS.get(key)
    if hit and now - hit[0] < MODEL_TTL_S:
        return hit[1]
    from api.services.vector_index import SqliteVecIndexer

    try:
        # The ENTITY table's model — the one the hook queries (audit 2026-10-05 P2-4).
        model = SqliteVecIndexer(memory_path).kind_model("entities")
    except Exception:  # noqa: BLE001 — no vectors is an ordinary state
        model = None
    with _MODELS_LOCK:
        _MODELS[key] = (now, model)
    return model


def _semantic_ranks(memory_path: Path, prompt: str) -> dict[str, int] | None:
    """Each page's rank by the stored vectors, or ``None`` unless the bank's
    embedder runs on this Mac and is already loaded (R-H4)."""
    from api.services import providers

    model = _recorded_model(memory_path)
    embed = providers.warm_local_embed_fn(model)
    if embed is None:
        return None
    from api.services.vector_index import SqliteVecIndexer

    try:
        rows = SqliteVecIndexer(memory_path, embed_fn=embed, model_name=model).search_kinds(
            prompt_window(prompt)[:SEMANTIC_CHARS], {"entities": SEMANTIC_K}).get("entities", [])
    except Exception:  # noqa: BLE001 — the lexical order stands
        return None
    return {Path(str((r.get("metadata") or {}).get("file_path") or "")).stem: i for i, r in enumerate(rows)}


#: The stored vectors' order is waited for only while this much is left for the rest of the note, the lookup included:
#: the vector itself always had such a limit, but the lookup reads ~45 MB of an index the Mac had dropped from memory
#: (none of its 604 MB was in memory on 2026-12-25), and 21 of the 60 notes lost on 2026-12-24 were still inside it.
RANKS_RESERVE_S = 0.12
_RANKS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="cicada-hook-ranks")


def _in_time(ranks, memory_path: Path, prompt: str, deadline: float | None, clock) -> dict[str, int] | None:
    """``ranks(memory_path, prompt)``, or ``None`` (the word order stands) once :data:`RANKS_RESERVE_S` is all that is left."""
    if deadline is None:
        return ranks(memory_path, prompt)
    asked = _RANKS.submit(contextvars.copy_context().run, ranks, memory_path, prompt)
    try:
        # At most a minute, which no note has: Windows refuses a wait of more than about 49 days.
        return asked.result(timeout=min(60.0, max(0.0, deadline - clock() - RANKS_RESERVE_S)))
    except TimeoutError:
        asked.cancel()
        return None


@dataclass(frozen=True)
class TopicLine:
    """One current claim a message's words found, on the page it is about."""

    page: str
    name: str
    text: str
    since: str | None
    claim_id: str | None = None


def topic_stems(prompt: str) -> list[str]:
    """The message's subject words for the topic leg: the hook's own content terms (from the end, R-H3) folded to
    ``text_fold.stem`` — the form ``text_fold.subject_terms`` gives a claim — distinct, at most :data:`TOPIC_TERMS`."""
    _words, terms = prompt_terms(prompt)
    out: list[str] = []
    for w in terms:
        if w in text_fold.SUBJECT_STOPWORDS:
            continue
        s = text_fold.stem(w)
        if s not in out:
            out.append(s)
        if len(out) == TOPIC_TERMS:
            break
    return out


def _topic_weights(reader: "search_index.Reader", stems: list[str]) -> tuple[dict[str, float], dict[str, set[int]]]:
    """Each stem's rarity over the bank's claims (``log(n / df)``) and the claim rows holding it — in the claim's
    own words, its page's name or its predicate/object, as a whole word or its suffixed form. A stem past
    :data:`TOPIC_COMMON_SHARE` of the claims weighs nothing and finds nothing."""
    import math

    n = search_index.row_count(reader.conn, "clm")
    weights: dict[str, float] = {}
    rows: dict[str, set[int]] = {}
    if not n:
        return weights, rows
    for s in stems:
        found = set(search_index.rowids_at_once(
            reader.conn, f"SELECT rowid FROM clm WHERE clm MATCH ? LIMIT {TOPIC_DF_CAP}",
            (f'{{title aliases keywords}} : "{s}"*',)))
        if not found or len(found) >= TOPIC_DF_CAP or len(found) > max(TOPIC_COMMON_FLOOR, TOPIC_COMMON_SHARE * n):
            continue
        weights[s] = math.log((n + 1) / (len(found) + 0.5))
        rows[s] = found
    return weights, rows


def topic_lines(reader: "search_index.Reader", memory_path: Path, prompt: str, *,
                recent: frozenset[str] = frozenset(), deadline: float | None = None,
                clock=time.monotonic) -> list[TopicLine]:
    """At most :data:`TOPIC_LINES` current claims a message that names no page is about (2026-10-29, the topic leg).

    Engine-free and lexical: a claim rides only when it shares the message's RARE subject words — all of them up to
    :data:`TOPIC_FULL`, never fewer than :data:`TOPIC_MIN_SHARED` — (rarity over the bank's claims, :func:`_topic_weights`) and those carry :data:`TOPIC_MIN_COVER` of the
    message's rare-word weight — checked again on the claim's own folded words, never on a prefix alone. The order is
    that score, then the stored vectors' order when the bank's embedder is already warm on this Mac (R-H4: the
    vectors order what the words found, never add a line), then the newest. The page must be live and of a type a
    note shows; the person's own page counts (what they said about themselves is about them); a page the session was
    just shown steps aside (R-H7). A page changed on disk since the index read it is read again, so a claim closed
    since then never rides (:func:`_current_ids_if_changed`)."""
    stems = topic_stems(prompt)
    if len(stems) < TOPIC_MIN_SHARED:
        return []
    weights, rows = _topic_weights(reader, stems)
    if len(weights) < TOPIC_MIN_SHARED:
        return []
    total = sum(weights.values())
    need = min(TOPIC_FULL, len(weights))
    score: dict[int, float] = {}
    held: dict[int, int] = {}
    for s, found in rows.items():
        for r in found:
            score[r] = score.get(r, 0.0) + weights[s]
            held[r] = held.get(r, 0) + 1
    floor = TOPIC_MIN_COVER * total
    cands = sorted((r for r in score if held[r] >= need and score[r] >= floor),
                   key=lambda r: (-score[r], -r))[:TOPIC_CANDIDATES]
    if not cands:
        return []
    import json

    marks = ",".join("?" * len(cands))
    texts = {int(r): (str(t or ""), str(a or ""), str(k or ""), p) for r, t, a, k, p in search_index.rows_at_once(
        reader.conn, "row, title, aliases, keywords, payload",
        f"SELECT rowid AS row, title, aliases, keywords, payload FROM clm WHERE rowid IN ({marks})", cands)}
    docs = reader.docs(list({r >> search_index.ROW_BITS for r in cands}))
    picked: list[tuple[float, int, search_index.Doc, str, dict]] = []
    for r in cands:
        row = texts.get(r)
        doc = docs.get(r >> search_index.ROW_BITS)
        if row is None or doc is None or doc.ref in recent:
            continue
        if not (doc.kind == "entity" and str(doc.meta.get("status") or "active") in LIVE_STATUSES
                and str(doc.meta.get("type") or "concept") not in SKIP_TYPES):
            continue
        text, name, keywords, raw = row
        try:
            payload = json.loads(raw or "{}")
        except ValueError:
            continue
        if not text.strip() or not is_current(payload):
            continue
        own = text_fold.subject_terms(f"{text} {name} {keywords}")
        shared = [s for s in weights if s in own]
        exact = sum(weights[s] for s in shared)
        if len(shared) < need or exact < floor:
            continue
        picked.append((exact, r, doc, text, payload))
    if not picked:
        return []
    picked.sort(key=lambda p: str(p[4].get("valid_from") or ""), reverse=True)   # newest first among equals
    picked.sort(key=lambda p: -round(p[0], 6))
    if len(picked) > 1 and deadline is not None and deadline - clock() >= HYBRID_RESERVE_S:
        with _step("vector"):
            ranks = _in_time(_semantic_claim_ranks, memory_path, prompt, deadline, clock)
        if ranks:
            picked.sort(key=lambda p: (-round(p[0], 6), ranks.get(str(p[4].get("id") or ""), len(ranks))))
    out: list[TopicLine] = []
    per_page: dict[str, int] = {}
    live: dict[str, set[str] | None] = {}
    for _score, _r, doc, text, payload in picked:
        if per_page.get(doc.ref, 0) >= TOPIC_PER_PAGE:
            continue
        if doc.ref not in live:
            live[doc.ref] = _current_ids_if_changed(memory_path, doc)
        current = live[doc.ref]
        if current is not None and str(payload.get("id") or text) not in current:
            continue
        per_page[doc.ref] = per_page.get(doc.ref, 0) + 1
        out.append(TopicLine(doc.ref, clip(str(doc.meta.get("name") or doc.ref), NAME_CHARS), _said(text, payload),
                             str(payload.get("valid_from") or "")[:10] or None, payload.get("id")))
        if len(out) == TOPIC_LINES:
            break
    return out


def _current_ids_if_changed(memory_path: Path, doc: "search_index.Doc") -> set[str] | None:
    """``None`` when the page on disk is the one the index read (its stamp, and no claims ledger written since): the
    indexed payload stands. Otherwise the page is read (``_live_claim_rows``) and its current claims' ids (or texts)
    are returned — empty when it is gone or dropped. A stat per page, so the person's own page (the largest, often
    with a ledger) is parsed only when it changed since the index read it."""
    path = memory_path / "entities" / f"{doc.ref}.md"
    try:
        st = path.stat()
    except OSError:
        return set()
    stamp = (st.st_mtime_ns, st.st_size)
    if doc.stamp is not None and tuple(doc.stamp) == stamp:
        try:
            ledger = path.with_name(f"{doc.ref}.claims.jsonl").stat().st_mtime_ns
        except OSError:
            ledger = None
        if ledger is None or ledger <= st.st_mtime_ns:
            return None
    rows_now = _live_claim_rows(memory_path, doc.ref)
    if rows_now is None:
        return set()
    return {str(p.get("id") or t) for t, p in rows_now if isinstance(p, dict) and is_current(p)}


def _semantic_claim_ranks(memory_path: Path, prompt: str) -> dict[str, int] | None:
    """Each current claim's rank by the stored claim vectors, or ``None`` unless the bank's embedder runs on this Mac
    and is already loaded (R-H4) — the topic leg's re-rank, never a load."""
    from api.services import providers

    embed = providers.warm_local_embed_fn(_recorded_model(memory_path))
    if embed is None:
        return None
    from api.services.vector_index import SqliteVecIndexer

    try:
        rows = SqliteVecIndexer(memory_path, embed_fn=embed, model_name=_recorded_model(memory_path)).search_kinds(
            prompt_window(prompt)[:SEMANTIC_CHARS], {"claims": SEMANTIC_K}).get("claims", [])
    except Exception:  # noqa: BLE001 — the lexical order stands
        return None
    return {str((r.get("metadata") or {}).get("claim_id") or ""): i for i, r in enumerate(rows)}


def compose_topic(lines: list[TopicLine]) -> str:
    out = [recall_text.TOPIC_HEADER]
    out += [f"- {ln.text}, {ln.name} (`{ln.page}`" + (f", since {ln.since}" if ln.since else "") + ")"
            for ln in lines]
    out.append(recall_text.TOPIC_FOOTER)
    return "\n".join(out)


def fit_topic(lines: list[TopicLine]) -> tuple[str, list[TopicLine]]:
    """The topic note within ``MAX_TOKENS``: the last line goes first; ``("", [])`` when none fits."""
    lines = list(lines)
    while lines and len(compose_topic(lines)) // 4 > MAX_TOKENS:
        lines.pop()
    return (compose_topic(lines), lines) if lines else ("", [])


def _topic_injection(reader, memory_path: Path, prompt: str, *, recent: frozenset[str],
                     deadline: float | None, clock) -> Injection:
    if deadline is not None and deadline - clock() < TOPIC_RESERVE_S:
        return Injection.none("no_match")
    try:
        with _step("topic"):
            lines = topic_lines(reader, memory_path, prompt, recent=recent, deadline=deadline, clock=clock)
    except Exception as exc:  # noqa: BLE001 — K9: the class, never the message; the named note's miss stands
        logger.warning(f"hook-context: topic leg failed ({type(exc).__name__})")
        return Injection.none("no_match")
    text, shown = fit_topic(lines)
    if not text:
        return Injection.none("no_match")
    return Injection(text, tuple(dict.fromkeys(ln.page for ln in shown)), "topic")


#: The least of the route's budget the topic leg starts with (one FTS pass per word plus at most three page reads).
TOPIC_RESERVE_S = 0.08
#: Ruling 62: the saved leg's lines, how long each may be, and the least of the budget it starts with.
SAVED_LINES = 2
SAVED_LINE_CHARS = 280
SAVED_RESERVE_S = 0.04


def _with_saved(reader, memory_path: Path, prompt: str, note: Injection, *, recent: frozenset[str],
                deadline: float | None, clock) -> Injection:
    """Ruling 62: at most :data:`SAVED_LINES` saved links the message's words find, below whatever else the note says,
    inside the same token cap: the note's own lines are never dropped for one. A miss changes nothing, and a hit wakes
    nothing (``saved_mentions``). Ids join the session's window, so the same link is not shown turn after turn."""
    if deadline is not None and deadline - clock() < SAVED_RESERVE_S:
        return note
    try:
        with _step("saved"):
            hits = saved_lookup.find(memory_path, prompt_window(prompt), k=SAVED_LINES, min_shared=TOPIC_MIN_SHARED,
                                     exclude=recent | frozenset(note.injected), episodes=True, reader=reader)
    except Exception as exc:  # noqa: BLE001 — K9: the class, never the message
        logger.warning(f"hook-context: saved leg failed ({type(exc).__name__})")
        return note
    while hits:
        lines = [clip(saved_lookup.line(h), SAVED_LINE_CHARS) for h in hits]
        block = "\n".join([recall_text.SAVED_HEADER, *lines, saved_words.note_footer()])
        # G246: a save the message is plainly about (every hit here: two rare words, `Hit.strong`) leads a topic note,
        # whose lines are claims found by words with no strength of their own; a page the message NAMES leads it.
        lead = note.text and note.reason == "topic" and any(h.strong for h in hits)
        text = (f"{block}\n\n{note.text}" if lead else f"{note.text}\n\n{block}") if note.text else block
        if len(text) // 4 <= MAX_TOKENS:
            ids = tuple(h.page or h.episode or h.id for h in hits)
            return replace(note, text=text, injected=(*note.injected, *ids),
                           reason=note.reason if note.text else "saved")
        hits.pop()
    return note


def shown_line(note: Injection) -> str | None:
    """One line the person sees when memory shaped a message (2026-11-06, "transparency over magic"): what rode, in
    counts and ids, never the words themselves. Only a note about a message: the session's primer is always there."""
    if not note.text or not note.injected or note.reason not in ("injected", "topic", "saved", "unread"):
        return None
    conversations = [i for i in note.injected if str(i).startswith("ep_")]
    pages = [i for i in note.injected if not str(i).startswith("ep_")]
    parts = []
    if pages:
        parts.append(f"{len(pages)} page{'s' if len(pages) != 1 else ''}")
    if conversations:
        parts.append(f"{len(conversations)} conversation{'s' if len(conversations) != 1 else ''}")
    return f"◪ Cicada added {' and '.join(parts)} to this message: {', '.join(str(i) for i in note.injected)}"


#: Before Sleep (G207, 2026-11-06): conversations not yet read whose turns hold this message's rare words together.
UNREAD_LINES = 2
UNREAD_LINE_CHARS = 280
UNREAD_RESERVE_S = 0.06
#: The note's own deadline comes this long before the route stops waiting for it (`capture.hook_context_answer`): the
#: answer still crosses from its thread back to the event loop, and a note done at 301 ms is a timeout.
HANDOFF_S = 0.015
#: The unread leg gives up this long before the deadline: what is left composes the note and sends it.
UNREAD_FINISH_S = 0.03
#: The page notes stop being built this long before the deadline, keeping those already built (a long message names
#: many pages; their claim rows took ~140 ms at 2,500 characters).
PAGES_FINISH_S = 0.08
#: The open question's pointer is looked for only with this much left: by meaning it scores every inbox item against the
#: message (~150 ms at 2,500 characters on the owner-sized bank), and the pages' note goes out without it.
QUESTION_RESERVE_S = 0.12
UNREAD_POOL = 12


def _unread_turn_lines(memory_path: Path, prompt: str, *, recent: frozenset[str],
                       session_id: str | None, until: float | None = None, clock=time.monotonic) -> list[tuple[str, str]]:
    """``[(episode, line)]`` from conversations Sleep has not read yet: the person's own turn holding the message's rare
    words together (``ask_sources.rare_word_turns``, engine-free). Never this session's own conversation (it would hand
    the agent its own turn back), a save with no reason (ruling 62) or a record no one said. Retrieval, not belief: no
    claim, no question."""
    from api.services import ask_sources

    window = prompt_window(prompt)
    if len(topic_stems(window)) < TOPIC_MIN_SHARED:
        return []

    out: list[tuple[str, str]] = []
    for ep, turn, fm, text in ask_sources.rare_word_turns(memory_path, window, UNREAD_LINES, recent=recent,
                                                          session_id=session_id, pool=UNREAD_POOL, until=until,
                                                          clock=clock):
        said = clip(" ".join(text[turn.content_start:turn.end].split()), UNREAD_LINE_CHARS)
        day = str(episode_ids.local_day(fm.get("timestamp")) or ep[3:13])
        out.append((ep, f"- [{ep}] ({day}, not yet read by Sleep): {said}"))
    return out


def _with_unread(memory_path: Path, prompt: str, note: Injection, *, recent: frozenset[str], session_id: str | None,
                 deadline: float | None, clock) -> Injection:
    """A conversation waiting for Sleep helps here too: at most :data:`UNREAD_LINES` of its own lines below whatever
    else the note says, inside the same token cap; the note's own lines are never dropped for one."""
    if deadline is not None and deadline - clock() < UNREAD_RESERVE_S:
        return note
    try:
        with _step("unread"):
            hits = _unread_turn_lines(memory_path, prompt, recent=recent | frozenset(note.injected),
                                      session_id=session_id, clock=clock,
                                      until=None if deadline is None else deadline - UNREAD_FINISH_S)
    except Exception as exc:  # noqa: BLE001 — K9: the class, never the message
        logger.warning(f"hook-context: unread leg failed ({type(exc).__name__})")
        return note
    while hits:
        block = "\n".join([recall_text.UNREAD_HEADER, *(line for _ep, line in hits), recall_text.UNREAD_FOOTER])
        # An unread conversation's lines are no saved hits and have no strength: they always follow the note.
        text = f"{note.text}\n\n{block}" if note.text else block
        if len(text) // 4 <= MAX_TOKENS:
            return replace(note, text=text, injected=(*note.injected, *(ep for ep, _line in hits)),
                           reason=note.reason if note.text else "unread")
        hits.pop()
    return note


def prompt_context(memory_path: Path, prompt: str, *, recent: frozenset[str] = frozenset(),
                   deadline: float | None = None, clock=time.monotonic, session_id: str | None = None) -> Injection:
    """The note for one message: :func:`_named_or_topic_note`, plus any conversation still waiting for Sleep. A prompt
    nobody typed (:func:`typed`) gets none."""
    if not typed(prompt):
        return Injection.none("not_typed")
    note = _offer(_named_or_topic_note(memory_path, prompt, recent=recent, deadline=deadline, clock=clock))
    if note.reason in ("no_terms", "index_not_ready"):
        return note
    return _offer(_with_unread(memory_path, prompt, note, recent=recent, session_id=session_id, deadline=deadline,
                               clock=clock))


def _named_or_topic_note(memory_path: Path, prompt: str, *, recent: frozenset[str] = frozenset(),
                         deadline: float | None = None, clock=time.monotonic) -> Injection:
    """The UserPromptSubmit note for one message, or ``Injection.none(reason)``.

    ``recent`` is the session's window (R-H7): pages named again within it step
    aside. ``deadline`` is a ``clock()`` value, the end of the route's budget:
    the stored-vector re-rank starts only with ``HYBRID_RESERVE_S`` left."""
    memory_path = Path(memory_path)
    words, terms = prompt_terms(prompt)
    if not terms:
        return Injection.none("no_terms")
    if search_index.ensure_fresh(memory_path, max_age_s=FRESHNESS_S) not in ("ready", "stale"):
        return Injection.none("index_not_ready")
    owner = _owner_id(memory_path)
    positions: dict[str, list[int]] = {}
    for i, w in enumerate(words):
        positions.setdefault(w, []).append(i)
    with search_index.Reader(memory_path) as reader:
        with _step("names"):
            rows = reader.name_candidates(terms, CANDIDATES, statuses=LIVE_STATUSES, skip_types=SKIP_TYPES,
                                           exclude_ref=owner)
            docs = reader.docs([d for d, _ in rows])
            common = common_name_words(reader, memory_path)
            ranked: list[tuple[tuple, int, search_index.Doc]] = []
            lately = page_use.lately_cached(memory_path)
            for doc_id, bm25 in rows:
                doc = docs.get(doc_id)
                if doc is None or not _eligible(doc, owner):
                    continue
                strength = mention_strength(words, positions, doc.meta, common)
                if strength:
                    ranked.append((_rank_key(doc.meta, strength, bm25, lately.get(doc.ref, 0.0)), strength, doc))
        if not ranked:
            # Nothing named: the topic leg — a few current claims the message's words find (2026-10-29).
            return _with_saved(reader, memory_path, prompt, _offer(_topic_injection(
                reader, memory_path, prompt, recent=recent, deadline=deadline, clock=clock)),
                recent=recent, deadline=deadline, clock=clock)
        ranked.sort(key=lambda r: r[0])
        fresh = [(strength, doc) for _key, strength, doc in ranked if doc.ref not in recent]
        if not fresh:
            return _with_saved(reader, memory_path, prompt, Injection.none("recently_shown"),
                               recent=recent, deadline=deadline, clock=clock)
        if len(fresh) > MAX_PAGES and deadline is not None and deadline - clock() >= HYBRID_RESERVE_S:
            with _step("vector"):
                ranks = _in_time(_semantic_ranks, memory_path, prompt, deadline, clock)
            if ranks:
                # R-H4: the vectors order pages the message named equally
                # loudly; they never add one it did not name.
                fresh.sort(key=lambda r: (-r[0], ranks.get(r[1].ref, len(ranks))))
        notes: list[PageNote] = []
        named = tuple(" ".join(text_fold.words(str(d.meta.get("name") or d.ref))) for _s, d in fresh[:MAX_PAGES * 2])
        about = message_subject(prompt, named)
        with _step("pages"):
            for _strength, doc in fresh:
                if notes and deadline is not None and deadline - clock() < PAGES_FINISH_S:
                    break   # the pages already built go out; one more would cost the note
                claim_rows = _live_claim_rows(memory_path, doc.ref)
                if claim_rows is None:
                    continue
                note = _page_note(doc, claim_rows, about, named)
                if note is not None:
                    notes.append(note)
                if len(notes) == MAX_PAGES:
                    break
        if not notes:
            return _with_saved(reader, memory_path, prompt, Injection.none("no_match"),
                               recent=recent, deadline=deadline, clock=clock)
        # The pages are whole: they go out even if the open question, which a note can go without, runs out of time.
        text, shown, _kept = fit(notes, None)
        if text:
            _offer(Injection(text, tuple(p.id for p in shown), "injected"))
        question, inbox_id = None, None
        if deadline is None or deadline - clock() >= QUESTION_RESERVE_S:   # a pointer the note can go without
            with _step("question"):
                question, inbox_id = _open_question(reader, notes, date.today().isoformat(), memory_path=memory_path,
                                                    prompt=prompt_window(prompt))
        text, shown, kept = fit(notes, question)
        if not text:
            return _with_saved(reader, memory_path, prompt, Injection.none("no_match"),
                               recent=recent, deadline=deadline, clock=clock)
        return _with_saved(reader, memory_path, prompt,
                           _offer(Injection(text, tuple(p.id for p in shown), "injected", inbox_id if kept else None)),
                           recent=recent, deadline=deadline, clock=clock)


def session_primer(memory_path: Path, harness: str) -> Injection:
    """The SessionStart note: the connection primer (G75) under the "From
    Cicada" header. It is the text MCP ``initialize`` sends, cached the same way
    (``handshake.load_or_build``), because Claude Code truncates an MCP server's
    instructions (R-H8) and a harness that never asks for ``cicada_handshake``
    should still start informed. Claude Code gets the short text
    (``handshake.session_contract``). The handshake's ≤ 1,800-token budget keeps it
    inside both harnesses' caps. ``handshake.record`` is not called: its row
    lands in the events file and would tick the app's consumption domain."""
    variant = harness if harness in handshake.VARIANTS else "generic"
    text, _meta = handshake.load_or_build(Path(memory_path), variant=variant, session=True)
    return Injection(f"{recall_text.PRIMER_HEADER}\n\n{text}", (), "primer")


class RecentPages:
    """Per-session memory of what the last ``turns`` prompt firings showed
    (R-H7). Process-local, bounded to ``sessions`` (least recently used out)
    and thread-safe: the route reads it on the loop and ``respond`` resets it
    in a worker thread."""

    def __init__(self, turns: int = RECENT_TURNS, sessions: int = MAX_SESSIONS):
        self._turns = turns
        self._sessions = sessions
        self._lock = threading.Lock()
        self._data: OrderedDict[str, deque] = OrderedDict()

    def recent(self, session_id: str) -> frozenset[str]:
        with self._lock:
            window = self._data.get(session_id)
            return frozenset().union(*window) if window else frozenset()

    def remember(self, session_id: str, ids) -> None:
        with self._lock:
            window = self._data.pop(session_id, None) or deque(maxlen=self._turns)
            window.append(frozenset(ids))
            self._data[session_id] = window
            while len(self._data) > self._sessions:
                self._data.popitem(last=False)

    def reset(self, session_id: str) -> None:
        with self._lock:
            self._data.pop(session_id, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


RECENT = RecentPages()


class AskedQuestions:
    """Ruling 86 (f), never nag: per session, the questions a note already carried. One rides a note at most once per
    session within :data:`ASKED_TTL_S`, and a session gets at most :data:`ASKED_PER_SESSION` of them. Process-local,
    bounded to ``MAX_SESSIONS`` (least recently used out), thread-safe; ids only."""

    def __init__(self, sessions: int = MAX_SESSIONS):
        self._sessions = sessions
        self._lock = threading.Lock()
        self._data: OrderedDict[str, dict[str, float]] = OrderedDict()

    def state(self, session_id: str | None, now: float | None = None) -> tuple[frozenset[str], bool]:
        """``(ids not to carry again, whether another may ride)`` for this session."""
        if not session_id:
            return frozenset(), True
        now = time.monotonic() if now is None else now
        with self._lock:
            seen = {k: t for k, t in (self._data.get(session_id) or {}).items() if now - t < ASKED_TTL_S}
        return frozenset(seen), len(seen) < ASKED_PER_SESSION

    def remember(self, session_id: str | None, item_id: str | None, now: float | None = None) -> None:
        if not session_id or not item_id:
            return
        with self._lock:
            entry = self._data.setdefault(session_id, {})
            entry[item_id] = time.monotonic() if now is None else now
            self._data.move_to_end(session_id)
            while len(self._data) > self._sessions:
                self._data.popitem(last=False)


#: Ruling 86 (f): how long a question that rode a note stays out of that session's notes, and how many a session gets.
ASKED_TTL_S = 12 * 3600.0
ASKED_PER_SESSION = 3
ASKED = AskedQuestions()
#: The asking session's state for one note (`respond` sets it around `prompt_context`).
_ASKED_SKIP: contextvars.ContextVar[tuple[frozenset[str], bool]] = contextvars.ContextVar(
    "hook_asked_skip", default=(frozenset(), True))


class _RulesTold:
    """G274: per session, since when this process has known it (its start, else the first message seen here) and the
    rules learned since that it was told. Process-local: after a restart it counts from the next message, so a rule
    may be missed there, never said twice."""

    def __init__(self, sessions: int = MAX_SESSIONS):
        self._sessions, self._lock = sessions, threading.Lock()
        self._data: OrderedDict[str, tuple[str, frozenset[str]]] = OrderedDict()

    def state(self, session_id: str, now: str) -> tuple[str, frozenset[str]]:
        with self._lock:
            entry = self._data.setdefault(session_id, (now, frozenset()))
            self._data.move_to_end(session_id)
            while len(self._data) > self._sessions:
                self._data.popitem(last=False)
            return entry

    def begin(self, session_id: str, now: str) -> None:
        with self._lock:
            self._data.pop(session_id, None)
        self.state(session_id, now)

    def remember(self, session_id: str, key: str) -> None:
        with self._lock:
            since, told = self._data.get(session_id, ("", frozenset()))
            self._data[session_id] = (since, told | {key})

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


RULES_TOLD = _RulesTold()


def rule_news(memory_path: Path, session_id: str, cwd: str | None) -> dict | None:
    """A rule another session learned since this one began (``working_rules.news_for``): one small file, no bank walk and
    no model. Never raises."""
    from api.services import working_rules

    try:
        since, told = RULES_TOLD.state(session_id, datetime.now(timezone.utc).isoformat())
        return working_rules.news_for(memory_path, session_id=session_id, cwd=cwd, since=since, told=told)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"rule news skipped: {type(exc).__name__}")
        return None


def with_rule(inj: Injection, news: dict | None) -> Injection:
    """The note with the rule under it when both fit :data:`MAX_TOKENS`; the rule alone when there is no note. With no
    room it waits for the next message (the route marks one told only when it went out)."""
    if news is None:
        return inj
    block = f"{recall_text.RULE_HEADER}\n{news['text']}"
    if not inj.text:
        return replace(inj, text=block, reason="rule", rule=news["key"])
    text = f"{inj.text}\n\n{block}"
    return replace(inj, text=text, rule=news["key"]) if len(text) // 4 <= MAX_TOKENS else inj


class _ReadingSeen:
    """Per-session memory of how many waiting links the hook last mentioned (G166).

    The waiting count is per request and never written to ``_state.md`` (it is
    machine-wide state outside the bank); this only keeps the sentence from
    repeating every turn. A session hears it again when MORE of the person's own
    asks are waiting than it was last told about, or when pages of allowed sites
    grew by ``REPEAT_STEP`` or more (a long-lived session is not re-told for every
    save). Process-local, bounded, thread-safe."""

    #: How much the derived (allowed-site) count must grow before a running session hears it again.
    REPEAT_STEP = 10
    #: G245 (track C1): a list that stays due is said again on a later prompt of the same session only this long after
    #: it was last said — a floor, never every prompt. A different list newly due is said at once.
    LIST_REPEAT_S = 900.0

    def __init__(self, sessions: int = MAX_SESSIONS):
        self._sessions = sessions
        self._lock = threading.Lock()
        self._data: OrderedDict[str, tuple[int, int]] = OrderedDict()
        self._lists: OrderedDict[str, tuple[tuple[str, ...], float]] = OrderedDict()

    def lists_told(self, session_id: str) -> tuple[tuple[str, ...], float] | None:
        """The due lists this session was last told, and when (a monotonic stamp), or ``None``."""
        with self._lock:
            return self._lists.get(session_id)

    def lists_to_say(self, session_id: str, names: tuple[str, ...], *, now: float) -> bool:
        """Say these due lists now? Always at a session's start; otherwise when one was not said yet or the floor
        since the last time has passed. Nothing due is nothing to say."""
        if not names:
            return False
        told = self.lists_told(session_id)
        if told is None:
            return True
        return bool(set(names) - set(told[0])) or now - told[1] >= self.LIST_REPEAT_S

    def told(self, session_id: str) -> int:
        with self._lock:
            return self._data.get(session_id, (0, 0))[0]

    def told_asks(self, session_id: str) -> int:
        with self._lock:
            return self._data.get(session_id, (0, 0))[1]

    def remember(self, session_id: str, waiting: int, asks: int | None = None,
                 lists: tuple[str, ...] | None = None, *, at: float | None = None) -> None:
        """``lists`` (G245): the due lists just said (``()`` forgets them, ``None`` leaves what is kept)."""
        with self._lock:
            held = self._data.pop(session_id, (0, 0))
            self._data[session_id] = (waiting, held[1] if asks is None else asks)
            while len(self._data) > self._sessions:
                self._data.popitem(last=False)
            if lists is not None:
                self._lists.pop(session_id, None)
                if lists:
                    self._lists[session_id] = (tuple(lists), _mono() if at is None else at)
                while len(self._lists) > self._sessions:
                    self._lists.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._lists.clear()


def _mono() -> float:
    return time.monotonic()


READING_SEEN = _ReadingSeen()
#: The slice of the route's budget the reading count leaves free, so a count that runs late
#: gives up (unknown) rather than costing the page note its answer.
READING_RESERVE_S = 0.04


def waiting_links(memory_path: Path, *, include_words_origin: bool = True) -> int:
    """How many links are waiting for an agent to read — 0 unless agent reading is
    on. The person's asks, plus saved pages of sites they allowed that Cicada's own
    reader could not read (``reading_queue``). Engine-free, and inside the hook's
    budget: the derived part is counted only when the bank's page cache is warm (a
    cold cache counts the asks and warms in the background, so the next prompt
    counts the rest)."""
    from api.services import reading_queue

    return reading_queue.count_waiting(memory_path, warm_only=True, include_words_origin=include_words_origin)


def with_reading_note(inj: Injection, memory_path: Path, session_id: str, *, event: str,
                      deadline: float | None = None, harness: str | None = None) -> Injection:
    """G166: append one sentence — "N links are waiting in Cicada's reading queue for
    an agent to read" — to the note (or make it the whole note), only while agent
    reading is on and more links wait than this session was last told (see
    ``_ReadingSeen``). Per request, never stored, never in ``_state.md``. It rides
    beside the page note rather than inside its 400-token budget: it is one
    sentence, and it is what makes the person's "Ask an agent" reach an agent that
    was never told to look. G245: the same sentence names a list that is due."""
    line, seen = reading_line_for(memory_path, session_id, event=event, deadline=deadline, harness=harness)
    if line is None:
        return inj
    READING_SEEN.remember(session_id, *seen)
    if inj.text:
        return replace(inj, text=f"{inj.text}\n\n{line}")
    return replace(inj, text=f"{recall_text.READING_HEADER}\n{line}", reason="reading")


def reading_line_for(memory_path: Path, session_id: str, *, event: str, deadline: float | None = None,
                     harness: str | None = None) -> tuple[str | None, tuple | None]:
    """The reading sentence this request would carry, and what to remember IF it is sent — ``(waiting, asks)``, plus the
    due lists said when there were any (``READING_SEEN.remember(session_id, *seen)``; G110: the SessionStart
    compositor may drop it, and then the first prompt must still hear it).

    G245 (track C1): a list the person turned on that is due to be read (X Bookmarks, YouTube Watch later…) is named in
    their terms, **only to a harness that has recorded a list read before** (``saved_lists.readers``). Cicada has no
    table of which harness can drive a browser and cannot see an agent's tools (ruling 14), so a recorded read is the
    one thing it knows; every other harness hears what it always did — "N links are waiting", a due list among the N —
    so a first read can start from normal use, and a list nobody has read is never silent. A list that stays due is said again on a later prompt of the same session, at most once per
    ``READING_SEEN.LIST_REPEAT_S`` (a list newly due is said at once), never on every prompt."""
    from api.services import reading_queue, saved_lists

    asks, derived = reading_queue.counts(memory_path, warm_only=True,
                                         deadline=None if deadline is None else deadline - READING_RESERVE_S)
    # A harness that has recorded a list read hears the due lists by name, and they are no longer "links". Any other
    # harness hears the count as before, the lists among its asks: a first read can still start from normal use.
    names = ()
    if harness and harness in saved_lists.readers(memory_path):
        names = tuple(reading_queue.lists_due(memory_path))
        asks = max(0, asks - len(names))
    known = derived is not None  # a cold cache leaves the derived part unknown, never zero
    waiting = asks + (derived or 0)
    told = READING_SEEN.told(session_id)
    told_asks = READING_SEEN.told_asks(session_id)
    if known and waiting < told:
        # The queue drained since this session was told: forget the higher count,
        # so the next ask counts as new instead of hiding behind it.
        READING_SEEN.remember(session_id, waiting, asks)
        told, told_asks = waiting, asks
    elif not known and asks < told_asks:
        READING_SEEN.remember(session_id, told, asks)
        told_asks = asks
    if not names and READING_SEEN.lists_told(session_id) is not None:
        READING_SEEN.remember(session_id, told, told_asks, ())   # the list was read or paused: the next due one is new
    say_lists = READING_SEEN.lists_to_say(session_id, names, now=_mono())
    say_links = waiting > 0
    if say_links and event == "user_prompt_submit" and told > 0:
        new_ask = asks > told_asks
        grew = known and waiting - told >= READING_SEEN.REPEAT_STEP
        say_links = new_ask or grew
    if not (say_links or say_lists):
        return None, None
    line = recall_text.reading_line(waiting if say_links else 0, lists=names if say_lists else ())
    seen = (waiting, asks) if say_links else (told, told_asks)
    return line, (*seen, names) if say_lists else seen


#: How old the kept count of tracked sources due may be before a start counts it again, after its answer (brief
#: start_latency, 2026-12-15): counting walks every page's frontmatter and lists the pages folder twice, ~70 ms with every
#: page parsed on a 15,000-page bank and several times that on a busy Mac, inside every start's budget.
REFRESH_KEEP_S = 60.0
#: A count found old is counted again this long after the request that found it: never beside its answer.
KEPT_COUNT_AFTER_S = 1.0


class _KeptRefresh:
    """The number of tracked sources due for the person's agent, as last counted, per bank and per state of the person's
    switches (a change of those is counted at once, as before). A start reads it; an old one is counted again in the
    background."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by: dict[str, tuple[float, object, int]] = {}
        self._running: set[str] = set()

    @staticmethod
    def count(memory_path: Path) -> int | None:
        from api.services import source_refresh

        items = source_refresh.agent_due(memory_path, warm_only=True)
        return None if items is None else len(items)

    def keep(self, memory_path: Path, consent=None) -> int | None:
        from api.services import source_refresh

        consent = consent if consent is not None else source_refresh.Consent.load()
        n = self.count(memory_path)
        if n is not None:   # a cold cache says nothing and keeps nothing
            with self._lock:
                self._by[str(memory_path)] = (time.monotonic(), consent, n)
        return n

    def _later(self, memory_path: Path) -> None:
        key = str(memory_path)
        with self._lock:
            if key in self._running:
                return
            self._running.add(key)

        def run() -> None:
            try:
                self.keep(memory_path)
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"hook-context: refresh count not kept ({type(exc).__name__})")
            finally:
                with self._lock:
                    self._running.discard(key)

        timer = threading.Timer(KEPT_COUNT_AFTER_S, run)
        timer.daemon = True
        timer.start()

    def read(self, memory_path: Path) -> int | None:
        from api.services import source_refresh

        consent = source_refresh.Consent.load()
        with self._lock:
            kept = self._by.get(str(memory_path))
        if kept is None or kept[1] != consent:
            return self.keep(memory_path, consent)
        if time.monotonic() - kept[0] >= REFRESH_KEEP_S:
            self._later(memory_path)
        return kept[2]

    def keep_if_old(self, memory_path: Path) -> None:
        with self._lock:
            kept = self._by.get(str(memory_path))
        if kept is None or time.monotonic() - kept[0] >= REFRESH_KEEP_S:
            self.keep(memory_path)

    def clear(self) -> None:
        with self._lock:
            self._by.clear()


KEPT_REFRESH = _KeptRefresh()


def refresh_line_for(memory_path: Path) -> str | None:
    """G61, ruling 26: the SessionStart sentence on tracked sources due for the person's own agent — only while their
    Reading-the-web switches allow it, counted from the warm frontmatter cache (a cold cache says nothing), read from the
    count an earlier start or the recall process kept (:data:`KEPT_REFRESH`). Never raises; never stored."""
    try:
        n = KEPT_REFRESH.read(Path(memory_path))
    except Exception as exc:  # noqa: BLE001 — K9: the class, never the message
        logger.warning(f"hook-context: refresh count failed ({type(exc).__name__})")
        return None
    return recall_text.refresh_line(n) if n else None


def _slice(deadline: float, seconds: float) -> float:
    return min(deadline, time.monotonic() + seconds)


def _primer(memory_path: Path, harness: str, reserve: int) -> str:
    variant = harness if harness in handshake.VARIANTS else "generic"
    return handshake.load_or_build(Path(memory_path), variant=variant, reserve=reserve, session=True)[0]


def _has_pointer(ctx) -> bool:
    return ctx is not None and (ctx.selection.chosen is not None or ctx.selection.kind == "ambiguous")


def keep_start_ready(root: Path, memory_path: Path, harness: str = "claude-code") -> None:
    """What a session start reads, read while nothing waits (the recall process, warming up and idling): both primers
    (the one a pointer rides beside is fitted smaller) and the list of sessions."""
    for reserve in (HEADER_RESERVE, CONTINUITY_RESERVE):
        _primer(memory_path, harness, reserve)
    continuity.keep_ready(memory_path, bank_paths=continuity_sessions.bank_paths_for(Path(root)))
    # The reading sentence's counts, kept for the starts and the prompts to read (brief start_latency): each walks every
    # page, so only an old one is counted again.
    from api.services import reading_queue

    reading_queue.keep_counted(Path(memory_path))
    KEPT_REFRESH.keep_if_old(Path(memory_path))


def offer_primer(memory_path: Path, harness: str) -> str:
    """The primer, whole, kept as this request's ready note (:class:`Ready`) before anything else is looked up."""
    text = _primer(memory_path, harness, HEADER_RESERVE)
    _offer(Injection(f"{recall_text.PRIMER_HEADER}\n\n{text}", (), "primer", continuity="deadline"))
    return text


def session_start_note(memory_path: Path, *, harness: str, session_id: str, cwd: str | None, source: str | None,
                       bank_paths, deadline: float, plain: str | None = None) -> Injection:
    """The whole SessionStart note (G110 slice 1a, plan C4): the primer, where
    the last session in this folder stopped, and the reading sentence — one
    compositor, measured as the final string, inside ``handshake.MAX_TOKENS``.

    Each better note is offered as soon as it is whole (:class:`Ready`): the primer, then with the pointer from the session
    list as last read (``kept``), then with the one found by looking at what is new, then with the reading sentence. A
    late step costs only itself: on 2026-12-11 the pointer was late in 5 of 5 starts, behind a walk of every file.

    The block is found only for ``startup``/``clear`` (never for a missing
    or unknown ``source``) and a ``cwd``; it reads the pinned ``memory_path`` only. When a block is
    sent for one session (not a question) and time remains, the registry
    records ``continues`` for this session (first write wins).

    The primer comes first and is offered as it is (:class:`Ready`, G274): it is a cached read of ~10 ms, while finding
    where the last session stopped walks every captured conversation. Built last, a late walk took the primer with it:
    708 of 1,178 session starts on one machine got nothing."""
    plain = offer_primer(memory_path, harness) if plain is None else plain
    ctx, kept, state = None, None, "skipped_source"

    def note(found, line: str | None = None, state: str | None = None) -> tuple[Injection, bool]:
        has_block = _has_pointer(found)
        text, rendering, reading_kept = recall_text.compose_note(
            recall_text.PRIMER_HEADER, _primer(memory_path, harness, CONTINUITY_RESERVE) if has_block else plain,
            block_for=(lambda room: continuity.startup_block(found, max_chars=room)) if has_block else None,
            reading=line, max_tokens=handshake.MAX_TOKENS)
        if has_block and rendering == "none":
            state = "no_room"
        return Injection(text, (), "primer", continuity=state or "none", rendering=rendering), reading_kept

    if source in CONTINUITY_SOURCES and cwd:
        find = partial(continuity.pointer, memory_path, bank_paths=bank_paths, session_id=session_id, cwd=cwd)
        try:
            with _stage("kept"):
                kept = find(deadline=None, kept=True)
                asked = "kept_cold" if kept is None else "kept" if _has_pointer(kept) else "kept_none"
                _offer(note(kept, state=asked)[0])   # the ledger tells a start that got this far from one that did not
            with _stage("walk"):
                ctx = find(deadline=deadline - ASSEMBLY_RESERVE_S)
            state = ctx.selection.kind if _has_pointer(ctx) else "none" if ctx.complete else asked
        except Exception as exc:  # noqa: BLE001 — K9: the class, never the message
            logger.warning(f"hook-context: continuity failed ({type(exc).__name__})")
            ctx, state = (kept, "kept") if _has_pointer(kept) else (None, "error")
        _offer(note(ctx, state=state)[0])   # before the counts below: they walk every page, and a late one took the pointer with it
    with _stage("reading"):
        line, seen = reading_line_for(memory_path, session_id, event="session_start", deadline=deadline,
                                      harness=harness)
        refresh = refresh_line_for(memory_path)
        if refresh:
            line = f"{line}\n\n{refresh}" if line else refresh
        whole, reading_kept = note(ctx, line, state)
    if reading_kept and seen:
        READING_SEEN.remember(session_id, *seen)
    if whole.rendering == "pointer" and deadline - time.monotonic() >= CONTINUES_MIN_S:
        # Its own slice, short of the deadline: a held lock never costs the note.
        with _stage("continues"):
            continuity_sessions.apply(memory_path, bank_paths=bank_paths, harness=harness, session_id=session_id,
                                      events={"continues": ctx.selection.chosen[1]["id"]},
                                      deadline=_slice(deadline - CONTINUES_MIN_S / 2, REGISTRY_SLICE_S))
    return whole

def respond(root: Path, *, event: str, harness: str, session_id: str, prompt: str,
            deadline: float, cwd: str | None = None, source: str | None = None,
            start: str | None = None, workspace=None, ready: Ready | None = None) -> tuple[Injection, str | None]:
    """The route's one worker call: the bank a capture would write into
    (``bank_registry.capture_bank``, R-H16) — resolved ONCE and pinned for the
    whole request — then the primer or the note. SessionStart resets the
    session's window (R-H7): after compact or clear the earlier notes are gone
    from the model's context.

    G110 slice 1a: before any assembly, one bounded registry transaction records
    the session start (``started_at``, the cwd's hash) or the prompt's arrival
    (``last_prompt_at``) — ``start`` is the request's arrival time — inside a
    slice of the deadline; a busy or slow registry never costs the answer.

    ``ready``: each finished part of the note is kept there as it is built (:class:`Ready`), for the route to send if
    the whole note misses its budget (a session start's finished part is the primer)."""
    root = Path(root)
    if ready is not None:
        ready.begun()
    ready_token = _READY.set(ready)
    reason, shown = "error", 0
    try:
        note, bank = _respond(root, event=event, harness=harness, session_id=session_id, prompt=prompt,
                              deadline=deadline, cwd=cwd, source=source, start=start, workspace=workspace, ready=ready)
        reason, shown = note.reason, len(note.injected)
        return note, bank
    finally:
        _READY.reset(ready_token)
        if ready is not None:
            ready.finished(reason, shown)


def _respond(root: Path, *, event: str, harness: str, session_id: str, prompt: str, deadline: float, cwd: str | None,
             source: str | None, start: str | None, workspace, ready: Ready | None) -> tuple[Injection, str | None]:
    with _stage("bank"):
        target = bank_registry.capture_bank(root)
    if target is None:
        return Injection.none("no_bank"), None
    if ready is not None:
        ready.bank = target.name
    bank_paths = continuity_sessions.bank_paths_for(root)
    start = start or episode_ids.utc_now_iso()
    from api.services import workspace_identity
    observed = workspace_identity.parse(cwd, workspace)
    workspace_event = {"workspace_identity": observed} if observed else {}
    if event == "session_start":
        RECENT.reset(session_id)
        READING_SEEN.remember(session_id, 0, 0, ())
        RULES_TOLD.begin(session_id, datetime.now(timezone.utc).isoformat())
        with _stage("primer"):
            plain = offer_primer(target.path, harness)
        events = {"started_at": start, **workspace_event}
        if cwd:
            events["cwd_hash"] = continuity_sessions.cwd_hash(cwd)
        with _stage("registry"):
            registry = continuity_sessions.apply(target.path, bank_paths=bank_paths, harness=harness,
                                                 session_id=session_id, events=events,
                                                 deadline=_slice(deadline, REGISTRY_SLICE_S))
        if ready is not None:
            ready.registry = registry
        note = session_start_note(target.path, harness=harness, session_id=session_id, cwd=cwd,
                                  source=source if source in SESSION_SOURCES else None, bank_paths=bank_paths,
                                  deadline=deadline, plain=plain)
        return replace(note, registry=registry), target.name
    with _stage("registry"):
        registry = continuity_sessions.apply(target.path, bank_paths=bank_paths, harness=harness,
                                             session_id=session_id, events={"last_prompt_at": start, **workspace_event},
                                             deadline=_slice(deadline, REGISTRY_SLICE_S))
    # Ruling 86 (a): a prompt's note serves the index as it is; the catch-up runs in the background for the next one.
    with _stage("rule"):
        news = rule_news(target.path, session_id, cwd)
    token = _ASKED_SKIP.set(ASKED.state(session_id))
    try:
        _offer(with_rule(Injection.none("rule"), news))   # whatever the rest costs
        with _stage("note"), search_index.serving_as_is():
            note = prompt_context(target.path, prompt, recent=RECENT.recent(session_id), deadline=deadline,
                                  session_id=session_id)
    finally:
        _ASKED_SKIP.reset(token)
    note = with_rule(note, news)
    with _stage("reading"):
        note = with_reading_note(note, target.path, session_id, event=event, deadline=deadline, harness=harness)
    return replace(note, registry=registry), target.name


def session_starts(days: int = 7, *, today=None) -> dict:
    """How the last ``days`` days' session starts went, per harness, from the ledger's enums: ``{harness: {"starts",
    "empty", "bare", "late"}}``. ``empty``: the session got nothing. ``bare``: a note with no primer in it, only a line
    saying so (told by its size: a primer is never under 400 tokens). ``late``: it got the primer, but not where the last
    session in its folder stopped. Counts only, for `cicada status` and the problem report: in October to December 2026 60% of
    the starts on one machine were empty, and nothing anywhere said so."""
    from datetime import timedelta

    today = today or episode_ids.own_today()
    out: dict[str, dict[str, int]] = {}
    for _, e in telemetry.read_own_days(today - timedelta(days=days - 1), today):
        refs = e.refs if e.kind == telemetry.HOOK_RECALL_KIND and isinstance(e.refs, dict) else {}
        if refs.get("event") != "session_start" or refs.get("reason") == "no_bank":
            continue
        row = out.setdefault(str(refs.get("harness") or "unknown"), {"starts": 0, "empty": 0, "bare": 0, "late": 0})
        row["starts"] += 1
        dropped = refs.get("dropped") is True   # built, then not sent: nobody could check it in time
        row["empty"] += dropped or refs.get("reason") in ("timeout", "error")
        got = refs.get("reason") == "primer" and not dropped
        bare = got and refs.get("tokens") != ">400"
        row["bare"] += bare
        # ``kept_none`` is not late: the list said this folder has no session, and a new folder has nothing to point to.
        row["late"] += got and not bare and refs.get("continuity") in ("deadline", "kept_cold", "error")
    return out


def session_start_lines(days: int = 7, *, today=None) -> list[str]:
    """One line per harness for a person to read; none when no session started."""
    from api.services import agent_name

    lines = []
    for harness, n in sorted(session_starts(days, today=today).items()):
        whole = n["starts"] - n["empty"] - n["bare"] - n["late"]
        lines.append(f"Session starts, last {days} days, {agent_name.name(harness)}: {n['starts']}, {whole} with the "
                     f"whole note, {n['late']} without where the last one stopped, {n['bare']} with a line but no primer, "
                     f"{n['empty']} with nothing")
    return lines


LATENCY_BUCKETS = ((50, "<50"), (100, "50-100"), (200, "100-200"), (300, "200-300"))
TOKEN_BUCKETS = ((0, "0"), (100, "1-100"), (200, "101-200"), (300, "201-300"), (400, "301-400"))


def _bucket(value: int, buckets, top: str) -> str:
    return next((label for limit, label in buckets if value <= limit), top)


def _model_id(model: str | None) -> str | None:
    """A model id as the harness sent it, only when it is id-shaped (D7)."""
    m = str(model or "").strip()
    return m if m and len(m) <= 80 and all(c.isalnum() or c in "._:/-[]" for c in m) else None


def _stage_refs(ready: Ready | None) -> dict:
    """The stage clock for the ledger: known stage names to whole milliseconds, the stage a late note was held up in,
    and the note thread's CPU. Nothing else."""
    if ready is None:
        return {}
    stages = {k: int(v) for k, v in dict(ready.stages).items() if k in STAGES and isinstance(v, int)}
    out = {"stages": stages, "late_in": ready.at if ready.at in STAGES else None}
    steps = {k: int(v) for k, v in dict(ready.steps).items() if k in STEPS and isinstance(v, int)}
    if steps or ready.step_at in STEPS:
        out["steps"] = steps
        out["late_step"] = ready.step_at if ready.step_at in STEPS else None
    if isinstance(ready.cpu_ms, int):
        out["cpu_ms"] = ready.cpu_ms
    return out


def record_late(event: str, harness: str, result: Injection, *, latency_ms: int, model: str | None,
                bank: str | None, ready: Ready, dropped: bool = False) -> None:
    """The ledger row of a note its budget cut off, written once its thread ends: the clocks as they stood when it was
    cut off, then what the note came to (``would``: its reason, ``no_match`` when there was nothing to say)."""
    refs = _stage_refs(ready)

    def write() -> None:
        whole = ready.whole or {"would": None, "would_show": None, "done_ms": None, "done_cpu_ms": None}
        if whole["would"] not in REASONS:
            whole = {**whole, "would": None}
        record(event, harness, result, latency_ms=latency_ms, model=model, bank=bank, clocks={**refs, **whole},
               dropped=dropped)

    ready.when_finished(write)


def record(event: str, harness: str, result: Injection, *, latency_ms: int, model: str | None,
           bank: str | None, ready: Ready | None = None, clocks: dict | None = None, dropped: bool = False) -> None:
    """One ``hook_recall`` ledger row (R-H9): ids, enums and buckets only,
    filed beside ``read``. ``dropped``: the note was built and then dropped, because it could not be checked in time
    (83 of them on 2026-12-24, in rows that read as sent). Never raises: the ledger never costs a prompt."""
    try:
        telemetry.record(telemetry.UsageEvent(
            kind=telemetry.HOOK_RECALL_KIND, stage="hook_recall", bank=bank, invocations=0, billing="free",
            refs={"harness": harness, "event": event, "reason": result.reason,
                  "injected": len(result.injected), "entity_ids": list(result.injected),
                  "inbox": result.inbox_id is not None,
                  "tokens": _bucket(result.tokens, TOKEN_BUCKETS, ">400"),
                  "latency": _bucket(latency_ms, LATENCY_BUCKETS, ">300"),
                  "model": _model_id(model),
                  # G110: request-scoped enums only.
                  "continuity": result.continuity if result.continuity in CONTINUITY_STATES else "none",
                  "rendering": result.rendering if result.rendering in ("full", "compact", "pointer", "ambiguous",
                                                                          "none") else "none",
                  "registry": result.registry if result.registry in REGISTRY_STATES else "none",
                  **({"dropped": True} if dropped else {}),
                  **(_stage_refs(ready) if clocks is None else clocks)}))
    except Exception:  # noqa: BLE001
        pass


def reset() -> None:
    """Forget every session window and cached model id (tests)."""
    RECENT.clear()
    READING_SEEN.clear()
    RULES_TOLD.clear()
    KEPT_REFRESH.clear()
    from api.services import reading_queue

    with reading_queue._warm_lock:
        reading_queue._derived_kept.clear()
    with _MODELS_LOCK:
        _MODELS.clear()
    with _COMMON_LOCK:
        _COMMON.clear()
    from api.services import everyday_names

    everyday_names.reset()

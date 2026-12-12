"""The raw-log door for agents (rec #2 of the 2026-12-04 bitter-lesson analysis, G257): search the stored conversations
turn by turn, and read a window of turns.

`cicada_recall` and `cicada_ask` hand an agent ONE prompt Cicada assembled; when the answer is in a conversation that
prompt did not quote, the agent had no way to look again (14 of 20 LoCoMo losses were "in the bank, not in the
prompt"). :func:`search` gives many ranked hits, each a turn of one conversation with its id, number, day, source and
speaker kind, so an agent can loop: search, read around a hit (``cicada_sources(ep, from_turn, to_turn)``,
:func:`window`), search again.

What it reads, and what it never shows:

* **Two legs, fused by rank, as recall fuses them** (G207): the word index's passages (``search_index``, fresh on read,
  bm25 over the query's subject words, so a plain-words question finds the turn that holds its rarer words) and the
  vector index's episode chunks (``vector_index``, by meaning). Each passage or chunk is mapped to the turn it falls in
  (``evidence.turns``, the gap marker skipped), and the fused unit is the turn, so one long conversation yields several
  hits. Neither leg is required: a missing index is a leg fewer, never an error.
* **Only conversations** (:func:`excluded`): never a retired locked note (G234), a deleted conversation (rulings 97,
  98: its body is empty; a turn masked by a tombstone holds only the mark and is never a hit), an index-only record
  (ruling 30: a watched day, a month's summary, a trace, reading or listening day, a save in the pile or another
  service's record), a feed item (what a feed published), any save (ruling 80: a save's words are its author's; recall
  shows saves in their own block) or a book scan. The same predicate refuses a window.
* **As stored** (ruling 60): an agent the person talks to reads the record as stored until they remove it; a value
  they removed (``sensitive_purge``) is gone from the body and from both indexes, so no hit or window shows it.
* **No raw SQL is exposed, the query is never logged**, nothing is written, no model is called beyond the search
  model's query embed recall already makes.

The caller passes the active bank (the split-brain rule). Turn numbers are the conversation's turns from 1, the
same in a hit and in a window.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math
from pathlib import Path

from loguru import logger

from api.services import agent_name
from api.services import evidence, history_index, search_index, text_fold

#: The most hits one search returns (the schema's ``maximum``), its default, and the remote connector's cap.
MAX_LIMIT = 50
DEFAULT_LIMIT = 10
REMOTE_MAX_LIMIT = 20
#: How many passages and chunks each leg reads before the filters and the fusion; with a date, source or speaker
#: filter the pool is wider, since most of what the legs find may fall outside it.
POOL = 80
FILTERED_POOL = 300
#: How deep the tail looks for a conversation not yet shown, in multiples of ``limit`` (a hit far down the fused
#: list does not jump ahead of a near one).
TAIL_REACH = 3
#: One hit's text: about this many characters around where the query's words are.
SNIPPET_CHARS = 200
#: A window: at most this many turns per read, and this many when only one end is given.
WINDOW_MAX_TURNS = 50
WINDOW_DEFAULT_TURNS = 10

SPEAKERS = ("person", "agent", "other")
#: Words that plainly mean one of :data:`SPEAKERS`, as chat formats and people say them.
_SPEAKER_WORDS = {"user": "person", "owner": "person", "human": "person", "me": "person",
                  "assistant": "agent", "ai": "agent", "model": "agent"}
#: Said with a search whose ``speaker`` was none of those (most often somebody's name).
SPEAKER_NOT_USED = ("`speaker` takes only person, agent or other, so it was not used: these turns are from everyone, "
                    "and each one says who spoke.")


def speaker_filter(value) -> tuple[str | None, str | None]:
    """The speaker kind a caller's ``speaker`` means, and the note to show when it means none. A search is never
    refused for this filter: an engine that wrote a name, or a chat role, lost the whole search and the question its
    first look (G274: 164 of 414 uses in Ask's loop, on the public benchmarks)."""
    word = str(value if value is not None else "").strip().lower()
    if not word:
        return None, None
    kind = word if word in SPEAKERS else _SPEAKER_WORDS.get(word)
    return kind, None if kind else SPEAKER_NOT_USED


@dataclass
class Hit:
    id: str
    turn: int
    date: str
    source: str
    speaker: str
    text: str
    #: Ruling 106: on an agent's turn, that agent by name ("Claude Code (Opus)", "an unknown agent"); else None.
    agent: str | None = None

    def wire(self) -> dict:
        return {"id": self.id, "turn": self.turn, "date": self.date, "source": self.source,
                "speaker": self.speaker, "text": self.text}

    @property
    def said_by(self) -> str:
        """The speaker as a line shows it: the agent's name on an agent's turn, else the speaker word."""
        return self.agent if self.speaker == "agent" and self.agent else self.speaker


@dataclass
class Turn:
    n: int
    role: str
    speaker: str
    marker: str | None
    day: str
    stamp: str
    start: int
    content_start: int
    end: int


# --------------------------------------------------------------------------- what is a conversation


def excluded(fm: dict | None) -> str | None:
    """Why this episode is never a hit nor a window, or ``None`` for a conversation the door reads. One predicate for
    both tools, so a row the search hides is never read by turn either."""
    from api.services import episode_delete, episode_time, window_join

    fm = fm or {}
    if fm.get(evidence.LOCKED_NOTE_KEY):
        return "locked"
    if episode_delete.is_deleted(fm):
        return "deleted"
    if window_join.kept_in(fm):
        return "kept_in_window"     # G255: its words are searched in the window episode they were folded into
    if str(fm.get("origin") or "") == "book-scan":
        return "book-scan"
    kind = history_index.kind(fm)
    if kind is not None:
        return kind
    if episode_time.is_feed_item(fm):
        return "feed"
    if history_index.save_shaped(fm) is not None:
        return "saved"
    return None


def speaker_kind(role: str) -> str:
    """``person`` for the person's own turn, ``agent`` for an assistant's, ``other`` for everyone and everything else
    (another speaker in a meeting, a media item, a saved page's text). Read from the turn's role exactly as Ask and the
    claim spans read it (``evidence.turns``): a relayed or agent-saved episode's turns are ``agent``."""
    if role == "user":
        return "person"
    if role == "assistant":
        return "agent"
    return "other"


def source_of(fm: dict) -> str:
    """The one word a hit names its channel by: the episode's ``source``, else its ``harness``, else its ``origin``."""
    for key in ("source", "harness", "origin"):
        value = str(fm.get(key) or "").strip()
        if value and value != "unknown":
            return value
    return "unknown"


def _matches_source(fm: dict, wanted: str) -> bool:
    want = wanted.strip().lower()
    return any(str(fm.get(k) or "").strip().lower() == want for k in ("source", "harness", "origin"))


def turns_of(fm: dict, text: str) -> list[Turn]:
    """The conversation's turns, numbered from 1, the dropped-middle marker (gate B2) not a turn."""
    from api.services import ask_sources

    gaps = evidence.gap_ranges(fm, text)
    spans = [t for t in evidence.turns(text, stamps=evidence.turn_stamps(fm), override=_override(fm), gaps=gaps)
             if t.role != evidence.GAP_KIND]
    out: list[Turn] = []
    fallback = str(fm.get("timestamp") or "")
    for n, t in enumerate(spans, start=1):
        said = ask_sources.local_day(t.ts or fallback)
        day = said.isoformat() if said is not None else ""
        out.append(Turn(n=n, role=t.role, speaker=speaker_kind(t.role), marker=t.marker, day=day,
                        stamp=str(t.ts or ""), start=t.start, content_start=t.content_start, end=t.end))
    return out


def _override(fm: dict) -> str | None:
    from api.services import authorship

    return authorship.of(fm)


def _turn_at(turns: list[Turn], offset: int) -> Turn | None:
    for t in turns:
        if t.start <= offset < max(t.end, t.start + 1):
            return t
    return turns[-1] if turns and offset >= turns[-1].start else None


# --------------------------------------------------------------------------- the two legs


def _word_leg(memory_path: Path, terms: list[str], pool: int) -> list[tuple[str, int, int]]:
    """``[(episode id, start, end)]`` best first: the passages holding the query's words, bm25 over all of them (any
    word may match, the rarer weigh more). Never raises."""
    if not terms:
        return []
    try:
        if search_index.ensure_fresh(memory_path) not in ("ready", "stale"):
            return []
        match = " OR ".join(f'"{t}"*' for t in terms)
        out: list[tuple[str, int, int]] = []
        with search_index.Reader(memory_path) as reader:
            rows = reader.passages(match, pool, recent_first=False)
            docs = reader.docs(sorted({d for _r, d, _s, _e, _b in rows}))
            for _rowid, doc_id, s, e, _bm in rows:
                doc = docs.get(doc_id)
                if doc is None or doc.kind != "episode" or doc.meta.get("index_only"):
                    continue
                out.append((doc.ref, s, e))
        return out
    except Exception as exc:  # noqa: BLE001 - a leg fewer (the query is never logged)
        logger.debug(f"conversation search: word leg unavailable ({type(exc).__name__})")
        return []


def _meaning_leg(memory_path: Path, query: str, pool: int, bodies: dict) -> list[tuple[str, int, int]]:
    """``[(episode id, start, end)]`` best first: the vector index's episode chunks, each located in its stored body
    (exactly, never fuzzily; a chunk that no longer locates is dropped). Never raises."""
    try:
        from api.services.vector_index import SqliteVecIndexer

        chunks = SqliteVecIndexer(memory_path).search_episodes(query, top_k=pool)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"conversation search: meaning leg unavailable ({type(exc).__name__})")
        return []
    out: list[tuple[str, int, int]] = []
    for c in chunks:
        meta = c.get("metadata") or {}
        ep = str(meta.get("episode_id") or "")
        path = str(meta.get("file_path") or "")
        stem = Path(path).stem if path else ep
        text = (c.get("text") or "").strip()
        if not stem or not text:
            continue
        doc = _load(memory_path, stem, bodies)
        if doc is None:
            continue
        masked = doc[2]
        at = masked.find(text[:160])
        if at < 0:
            continue
        out.append((stem, at, at + len(text)))
    return out


def _load(memory_path: Path, episode_id: str, cache: dict):
    """``(frontmatter, body, gap-masked body)`` of one episode, once per search; ``None`` for one that is not there."""
    if episode_id in cache:
        return cache[episode_id]
    doc = evidence.source_document(memory_path, episode_id) if evidence.is_episode_id(episode_id) else None
    if doc is None:
        cache[episode_id] = None
        return None
    fm, text = doc
    cache[episode_id] = (fm, text, evidence.mask_gaps(text, evidence.gap_ranges(fm, text)))
    return cache[episode_id]


# --------------------------------------------------------------------------- search


def _day(value) -> date | None:
    if value in (None, ""):
        return None
    return date.fromisoformat(str(value).strip()[:10])


def search(memory_path: Path, query: str, *, since: str | None = None, until: str | None = None,
           source: str | None = None, speaker: str | None = None, limit: int = DEFAULT_LIMIT) -> list[Hit]:
    """The turns that best match ``query``, best first, at most ``limit``: the two legs rank-fused by turn, then the
    filters, then the tail (other conversations first in the second half, :data:`TAIL_REACH`). ``since``/``until``:
    inclusive days (the day the turn was said, locally, ruling 34). ``source``: the episode's source, harness or
    origin, exactly (case ignored). ``speaker``: ``person``, ``agent`` or ``other``. Raises ``ValueError`` for a
    malformed day; never for an index that is missing."""
    from api.services import ask_sources, delete_tombstone, search_service

    lo, hi = _day(since), _day(until)
    filtered = bool(lo or hi or source or speaker)
    pool = FILTERED_POOL if filtered else POOL
    terms = sorted(ask_sources.search_terms(query)) or sorted(ask_sources.question_terms(query))
    memory_path = Path(memory_path)
    bodies: dict = {}
    legs = [_word_leg(memory_path, terms, pool), _meaning_leg(memory_path, query, pool, bodies)]
    turns_cache: dict[str, list[Turn]] = {}

    wanted = set(terms)

    held_cache: dict[tuple[str, int], frozenset[str]] = {}

    def covered_of(ep: str, start: int, end: int) -> list[tuple[Turn, frozenset[str]]] | None:
        """The turns a passage or chunk covers, each with the query words it holds (a prefix, as the index matches);
        ``None`` for a conversation that is gone or excluded."""
        doc = _load(memory_path, ep, bodies)
        if doc is None or excluded(doc[0]) is not None:
            return None
        turns = turns_cache.get(ep)
        if turns is None:
            turns = turns_cache[ep] = turns_of(doc[0], doc[1])
        text = doc[2]
        covered = [t for t in turns if t.start < max(end, start + 1) and t.end > start] or \
            [t for t in [_turn_at(turns, start)] if t is not None]
        out = []
        for t in covered:
            held = held_cache.get((ep, t.n))
            if held is None:
                words = text_fold.subject_terms(text[t.content_start:t.end])
                held = held_cache[(ep, t.n)] = frozenset(w for w in wanted if any(x.startswith(w) for x in words))
            out.append((t, held))
        return out

    # A query word's weight is its rarity among the turns the legs found (IDF over that pool): inside a passage, the
    # turn holding the one rare word ("pergola") beats the turn holding two common ones ("garden project"). Alone it
    # moves little; with the tail below it decides which further turn of an already-shown conversation keeps a place
    # (LoCoMo-200, turn reached in the 25: 158 with it, 153 without; Neon, 2026-12-09).
    for leg in legs:
        for ep, start, end in leg:
            covered_of(ep, start, end)
    weight = {w: 1.0 for w in wanted}
    if held_cache:
        n = len(held_cache)
        for w in wanted:
            df = sum(1 for held in held_cache.values() if w in held)
            weight[w] = math.log((n + 1.0) / (df + 1.0)) + 1.0

    def keyed(leg: list[tuple[str, int, int]]) -> list[dict]:
        """A leg's passages or chunks as turns, in the leg's order: inside one, the turns it covers that hold the most
        query-word weight first (a passage often spans several turns, and its first matched word is rarely the turn
        that says it); one that holds none of them only when nothing it covers does (a match by meaning)."""
        out: list[dict] = []
        seen: set[str] = set()
        for ep, start, end in leg:
            covered = covered_of(ep, start, end)
            if covered is None:
                continue
            scored = [(sum(weight[w] for w in held), t) for t, held in covered]
            best = [p for p in scored if p[0] > 0]
            if best:
                best.sort(key=lambda p: (-p[0], p[1].n))
            else:
                best = sorted(scored, key=lambda p: -(min(p[1].end, end) - max(p[1].start, start)))[:1]
            for _held, t in best:
                key = f"{ep}#{t.n}"
                if key not in seen:
                    seen.add(key)
                    out.append({"id": key, "ep": ep, "turn": t})
        return out

    ranked = [keyed(leg) for leg in legs]
    fused = search_service.rrf_fuse(*[r for r in ranked if r], key=lambda r: r["id"]) if any(ranked) else []
    eligible: list[tuple[str, Turn, dict, str, str]] = []
    for row in fused:
        ep, t = row["ep"], row["turn"]
        fm, text, _masked = bodies[ep]
        if speaker and t.speaker != speaker:
            continue
        if source and not _matches_source(fm, source):
            continue
        if lo or hi:
            if not t.day:
                continue
            d = date.fromisoformat(t.day)
            if (lo and d < lo) or (hi and d > hi):
                continue
        body = text[t.content_start:t.end]
        if not body.strip() or body.strip() == delete_tombstone.MARK:
            continue   # ruling 98: a masked turn is only the mark, never a hit
        eligible.append((ep, t, fm, text, body))

    # The tail goes to other conversations (G257, Neon 2026-12-09): the first half of the hits stays in fused order, so
    # the best conversation keeps its turns; the second half shows first one turn of each conversation not yet shown,
    # taken from the first TAIL_REACH x limit candidates, then the rest in order. One long chat no longer fills the 25
    # (LoCoMo-200, every answer conversation among the 25: 150 -> 181 of 199; LongMemEval-S: 82 -> 85 of 86).
    ordered = eligible[:limit]
    if limit > 3 and len(eligible) > limit:
        head = eligible[:limit // 2]
        shown = {item[0] for item in head}
        fresh, rest = [], []
        for i, item in enumerate(eligible[len(head):], start=len(head)):
            if item[0] not in shown and i < TAIL_REACH * limit:
                shown.add(item[0])
                fresh.append(item)
            else:
                rest.append(item)
        ordered = (head + fresh + rest)[:limit]

    hits: list[Hit] = []
    for ep, t, fm, _text, body in ordered:
        at = ask_sources._first_match(body, wanted)  # noqa: SLF001 - the one matcher
        snippet = ask_sources._clip(body, at, SNIPPET_CHARS)  # noqa: SLF001 - the one clipper
        hits.append(Hit(id=ep, turn=t.n, date=t.day, source=source_of(fm), speaker=t.speaker, text=snippet,
                        agent=agent_name.of_episode(fm) if t.speaker == "agent" else None))
    return hits


# --------------------------------------------------------------------------- a window of turns


@dataclass
class Window:
    turns: list[Turn]
    total: int
    text: str
    first: int
    last: int


def window(fm: dict, text: str, from_turn: int | None, to_turn: int | None) -> Window:
    """Turns ``from_turn``..``to_turn`` (inclusive, from 1) of one conversation, at most :data:`WINDOW_MAX_TURNS`. One
    end alone reads :data:`WINDOW_DEFAULT_TURNS` from (or up to) it. A range past the last turn is cut to it."""
    turns = turns_of(fm, text)
    total = len(turns)
    if from_turn is None and to_turn is None:
        first, last = 1, min(total, WINDOW_DEFAULT_TURNS)
    elif from_turn is None:
        last = min(total, to_turn)
        first = max(1, last - WINDOW_DEFAULT_TURNS + 1)
    elif to_turn is None:
        first, last = from_turn, min(total, from_turn + WINDOW_DEFAULT_TURNS - 1)
    else:
        first, last = from_turn, min(total, to_turn)
    last = min(last, first + WINDOW_MAX_TURNS - 1)
    chosen = [t for t in turns if first <= t.n <= last]
    return Window(turns=chosen, total=total, text=text, first=first, last=last)

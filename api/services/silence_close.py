"""Ruling 105, amended 2026-12-21 (owner): after 30 days without an answer, silence settles three more kinds of question.

- (a) a **conflict** keeps the value said last, marked unsure (:data:`NEWEST`, ``Claim.unsure``);
- (b) a **"same as?"** keeps the pages apart (:data:`APART`): nothing joined, nothing written, what was held stays held;
- (c) a **page edit suggestion** is dropped (:data:`DROPPED`): the page stays as it is. One that quotes the person's own words
  waits for them.

Engine-free, undoable, listed under "Settled by Sleep" like every settle (`inbox_tend`), which calls :class:`Pass` last,
for a question no rule, judge or record search could close. This module holds what is silence's own:

* **The clock** (:func:`since`): 30 days from when the question could be answered. A day it was put off, or not served (its page
  gone or quiet), does not count, nor does the time before the last value on it was said.
* **The person's own words beat silence** (:func:`newest`): a side they said is never closed by one they did not. With something
  newer beside it the question stays theirs. So does one with a side no conversation of its says in those words (a label the
  model made, "spring launch" for "we go live in April"): whose it is cannot be read, and it may be theirs. Whose words a side
  is, is judged now, not read off the claim (:func:`_kind`); a value they picked is never closed at all; and a question an
  unread conversation names waits for Sleep to read it.
* **No guess at an order.** Two values of one day are ordered by the message each was last said in (one conversation) or when (two).
  With neither, or both in one message, there is no newest and the question stays.
* **Not asked again the next night** (:func:`asked_and_quiet`, :func:`dropped_edit`): every writer that raises a "same as?" or
  Cicada's own page edit asks here first. A conversation on or after the close raises it anew, with 30 new days.
* **The first run is held** (:meth:`Pass.start`): a memory that already holds a question older than 30 days settles none of them
  until someone says go (``POST /inbox/silence``), so an update never empties an inbox by itself. A go may carry a list
  (:meth:`Pass.listed`): then only the questions on it settle, each as it was read, and everything else waits for a full go.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from loguru import logger

from api.services import bank_index, inbox_questions, markdown_parser
from api.services.fading_close import QUIET_DAYS, days_since

NEWEST = "silence_newest"
APART = "silence_apart"
DROPPED = "silence_dropped"
RULES: dict[str, str] = {
    NEWEST: "Not answered in 30 days; the value said last is kept, marked unsure",
    APART: "Not answered in 30 days; the two stay apart, and it is asked again if a conversation brings it up",
    DROPPED: "Not answered in 30 days; the page stays as it is",
}
KINDS = frozenset({"conflict", "merge_suggestion", "page_edit"})
STATE_DIR = "inbox_silence"


# --------------------------------------------------------------------------- the switch and the days a question was hidden


def _state_file(memory_path: Path) -> Path:
    from api.services import auth, continuity_sessions

    return auth.cicada_home() / STATE_DIR / f"{continuity_sessions.bank_file_id(Path(memory_path))}.json"


def _load(memory_path: Path) -> dict:
    """``{"on": true|false, "hidden": {item id: the last day it was seen hidden}, "only": {item id: :func:`mark`}}`` (``only``:
    the go was for these alone). Unreadable or missing reads as never started, which settles nothing on a memory with a backlog."""
    try:
        data = json.loads(_state_file(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(memory_path: Path, data: dict) -> None:
    from api.services import inbox_tend

    path = _state_file(memory_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    inbox_tend._write_bytes(path, json.dumps(data, sort_keys=True).encode("utf-8"))


def switch(memory_path: Path, on: bool, only: dict[str, str] | None = None) -> None:
    """The go or the stop. ``only`` (``{item id: mark}``, from :func:`status`): a go for those questions alone, as they were
    read; without it the go is for every question, and a list from an earlier go is gone."""
    saved = {k: v for k, v in _load(memory_path).items() if k != "only"}
    _save(memory_path, {**saved, "on": bool(on), **({"only": dict(only)} if on and only is not None else {})})


def mark(question: bytes, d) -> str:
    """One question as somebody read it: its file and what silence would do with it, as a digest. Any change to either is
    another mark."""
    settle = json.dumps([d.item_id, d.rule, d.request, d.answer, d.unsure], sort_keys=True)
    return hashlib.sha256(question + b"\0" + settle.encode("utf-8")).hexdigest()[:20]


def _backlog(rows: list, today: date) -> bool:
    """Is one of these open questions of silence's kinds and raised :data:`QUIET_DAYS` ago or more?"""
    return any(str(fm.get("kind") or "") in KINDS
               and (days_since(str(fm.get("created_date") or ""), today) or 0) >= QUIET_DAYS for _path, fm, _body in rows)


def state(memory_path: Path, today: date | None = None, *, rows: list | None = None) -> str:
    """``on``, ``off`` (someone said stop) or ``held`` (a backlog from before this rule waits for a go). ``rows``: the open
    questions (`inbox_tend.pending`), when the caller has read them."""
    from api.services import inbox_tend

    on = _load(memory_path).get("on")
    if isinstance(on, bool):
        return "on" if on else "off"
    rows = inbox_tend.pending(Path(memory_path)) if rows is None else rows
    return "held" if _backlog(rows, today or date.today()) else "on"


def status(memory_path: Path, *, marks: bool = False) -> dict:
    """What a pass would settle now, as counts: ``{"state", "waiting": {kind: n}, "left": {why: n}}``. ``marks`` adds
    ``{"marks": {item id: mark}}``, what a go for these alone hands back (:func:`switch`). Writes nothing."""
    from api.services import inbox_tend

    memory_path = Path(memory_path)
    run = Pass(memory_path)
    rows = inbox_tend.pending(memory_path)
    waiting: dict[str, int] = {}
    left: dict[str, int] = {}
    read: dict[str, str] = {}
    for path, fm, _body in rows:
        if str(fm.get("kind") or "") not in KINDS or inbox_tend.policy(memory_path, path, fm)[0] is not None:
            continue
        d, why = run.decide(path, fm)
        question = path.read_bytes() if d is not None else b""
        if d is not None and not run.listed(question, d):
            d, why = None, "not_listed"
        if d is not None:
            waiting[d.kind] = waiting.get(d.kind, 0) + 1
            read[d.item_id] = mark(question, d)
        else:
            left[why] = left.get(why, 0) + 1
    return {"state": state(memory_path, rows=rows), "waiting": waiting, "left": left, **({"marks": read} if marks else {})}


# --------------------------------------------------------------------------- the clock


def is_hidden(memory_path: Path, fm: dict, today: str) -> bool:
    """Not served to the person for a reason other than their own "later" (`inbox_service._hidden`)."""
    from api.services import inbox_service

    return inbox_service._hidden(
        memory_path, kind=inbox_service._hiding_kind(str(fm.get("kind") or ""), fm.get("asks")),
        entity_id=str(fm.get("entity_id") or ""), remind_after=None, today=today)


def since(fm: dict, hidden_on: str | None = None) -> str:
    """The day the question, as it now stands, could first be answered; ``""`` when its own date is not a day."""
    created = str(fm.get("created_date") or "")[:10]
    if days_since(created) is None:
        return ""
    days = [created, str(fm.get("remind_after") or "")[:10], str(hidden_on or "")[:10]]
    if str(fm.get("kind") or "") == "conflict":
        days += [str(o.get("observed_at") or "")[:10] for o in inbox_questions.normalize_options(fm.get("options"))]
    return max(d for d in days if days_since(d) is not None)


# --------------------------------------------------------------------------- (a) which value was said last


#: The space between a number and its unit.
_SENTENCE_END = re.compile(r"[.!?]\s|\n")
_UNIT_GAP = re.compile(r"(?<=\d)\s+(?=[A-Za-z%°])")


@dataclass
class _Side:
    option: dict
    claim: object | None
    mine: bool          # the person's own words say it
    day: str
    episode: str = ""   # where it was last said on that day, and the span
    start: int = -1
    end: int = -1
    kind: str = ""
    ts: str = ""
    turn: int = -1      # where the message holding it starts
    found: bool = False # a conversation of its says it, so whose words it is can be read


def _turn_of(turns: list, start: int):
    """The message ``start`` lies in."""
    return next((t for t in reversed(turns) if t.start <= start), None)


def _pasted(text: str, start: int, turns: list) -> bool:
    """Is ``start`` inside something pasted into its message? What the person pasted is someone else's words."""
    from api.services import who_typed

    turn = _turn_of(turns, start)
    return turn is not None and any(m.start() <= start - turn.start < m.end()
                                    for m in who_typed._PASTE.finditer(text[turn.start:turn.end]))


def _kind(episode: str, doc: tuple[dict, str], start: int, turns: list, gaps) -> str:
    """Whose words ``start`` is in, judged now: the kind stored on a claim is from the night it was written, and a turn another
    agent typed may have been found out since."""
    from api.services import authorship, evidence

    kind = evidence.kind_for(episode, doc[1], start, override=authorship.of(doc[0]), gaps=gaps)
    return "pasted" if kind == "user" and _pasted(doc[1], start, turns) else kind


def _topic(fm: dict) -> set[str]:
    """The words that say what a question is about: its predicate's, else its page's name."""
    words = {w for w in re.findall(r"[^\W_]+", str(fm.get("predicate") or "").casefold()) if len(w) > 2} - {"value", "the"}
    return words or {w for w in re.findall(r"[^\W_]+", str(fm.get("entity_name") or "").casefold()) if len(w) > 2}


def _by_chance(text: str, m: re.Match, value: str, topic: set[str]) -> bool:
    """Could these be the same letters about something else? A number or one plain word ("6", "off", "open") turns up anywhere
    ("image #6", "broke off"), so it counts only in a sentence that is about the question. A name or a phrase speaks for itself."""
    if len(value.split()) > 1 or any(ch.isupper() for ch in value):
        return False
    if m.start() and text[m.start() - 1] == "#":
        return True
    before = max((e.end() for e in _SENTENCE_END.finditer(text, 0, m.start())), default=0)
    after = _SENTENCE_END.search(text, m.end())
    said = text[before:m.start()] + " " + text[m.end():after.start() if after else len(text)]
    return not topic & set(re.findall(r"[^\W_]+", said.casefold()))


def _hits(memory_path: Path, episode: str, value: str, topic: set[str], claim=None) -> list[tuple[int, int, str, str, int]]:
    """Every place a conversation says ``value``: what ``claim`` quotes there, and the value itself (whole words, exact but for
    case and the space before a unit: people type "25.8mm"), less what matches by chance. ``(start, end, whose words, turn time,
    where its message starts)``, in the order said."""
    from api.services import evidence

    doc = evidence.source_document(memory_path, episode) if episode and value else None
    if doc is None:
        return []
    ep_fm, text = doc
    gaps = evidence.gap_ranges(ep_fm, text)
    turns = evidence.turns(text, stamps=evidence.turn_stamps(ep_fm), gaps=gaps)
    spellings = dict.fromkeys((value, _UNIT_GAP.sub("", value)))
    found = [m for v in spellings for m in evidence._pattern(v, whole_word=True, flags=re.IGNORECASE).finditer(text)]
    places = {m.span() for m in found if not _by_chance(text, m, value, topic)}
    for ev in (claim.evidence or [] if claim is not None else []):
        if ev.episode == episode and ev.is_span() and ev.end <= len(text):
            inside = {m.span() for m in found if ev.start <= m.start() and m.end() <= ev.end}
            places |= inside or {(ev.start, ev.end)}
    out = []
    for start, end in sorted(places):
        turn = _turn_of(turns, start)
        out.append((start, end, _kind(episode, doc, start, turns, gaps), (turn.ts if turn else None) or "",
                    turn.start if turn else 0))
    return out


def _side(memory_path: Path, fm: dict, option: dict, claim) -> _Side:
    from api.services import episode_ids, inbox_service, inbox_tend
    from api.services.claim_reconciler import is_human

    label = str(option.get("label") or "").strip()
    if claim is not None:
        episodes = [ev.episode for ev in claim.evidence or [] if ev.is_span()] or list(claim.source_episodes or [])
        side = _Side(option, claim, is_human(claim), inbox_tend._said(claim))
    else:
        episodes = inbox_service._option_episodes(option, fm)
        side = _Side(option, None, False, str(option.get("last_referenced") or option.get("observed_at") or "")[:10])
    for episode in dict.fromkeys(str(e) for e in episodes):
        hits = _hits(memory_path, episode, label, _topic(fm), claim)
        side.found = side.found or bool(hits)
        side.mine = side.mine or any(h[2] == "user" for h in hits)
        parsed = episode_ids.parse_episode_id(episode)
        if not hits or parsed is None or str(parsed[0]) != side.day:
            continue
        # Their own last word for it, when they said it: an assistant repeating a value later says nothing new.
        start, end, kind, ts, turn = ([h for h in hits if h[2] == "user"] or hits)[-1]
        if (ts, episode, start) > (side.ts, side.episode, side.start):
            side.episode, side.start, side.end, side.kind, side.ts, side.turn = episode, start, end, kind, ts, turn
    return side


def _instant(ts: str) -> float | None:
    from datetime import datetime

    try:
        when = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when.timestamp() if when.tzinfo is not None else None


def _last(sides: list[_Side]) -> _Side | None:
    """The side said last, or ``None`` when the record does not say which."""
    if any(not s.day for s in sides):
        return None
    day = max(s.day for s in sides)
    tied = [s for s in sides if s.day == day]
    if len(tied) == 1:
        return tied[0]
    if any(s.start < 0 for s in tied):
        return None
    if len({s.episode for s in tied}) == 1:
        order = [(s.turn, s) for s in tied]   # by message: two values in one message are no change of mind
    else:
        order = [(_instant(s.ts), s) for s in tied]
        if any(at is None for at, _s in order):
            return None
    best = max(at for at, _s in order)
    top = [s for at, s in order if at == best]
    return top[0] if len(top) == 1 else None


def newest(memory_path: Path, fm: dict) -> tuple[_Side | None, bool, str]:
    """``(the side to keep, is it unsure, why not)`` for a conflict nobody answered: the side said last. Their own word, last and
    against someone else's, is kept as it stands, not unsure. Their word with someone else's newer one beside it is theirs to
    decide: closing it would beat what they said, and keeping it could keep "not started" over last week's "done"."""
    from api.services import inbox_tend
    from api.services.claims import MalformedClaimsBlockError, is_event, parse_claims

    page = inbox_tend._page(memory_path, str(fm.get("entity_id") or ""))
    if page is None:
        return None, False, "no_page"
    try:
        claims = {c.id: c for c in parse_claims(page[2], strict=True)}
    except MalformedClaimsBlockError:
        return None, False, "unreadable_page"
    options = [o for o in inbox_questions.normalize_options(fm.get("options"))
               if str(o.get("key")) not in inbox_tend._GENERIC_KEYS]
    if len(options) < 2 or not all(o.get("claim_id") and str(o.get("label") or "").strip() for o in options):
        return None, False, "labels_only"
    found = [claims.get(str(o["claim_id"])) for o in options]
    if any(c is not None and (c.valid_to is not None or c.superseded_by or is_event(c)) for c in found):
        return None, False, "value_closed"
    sides = [_side(memory_path, fm, o, c) for o, c in zip(options, found)]
    mine = [s for s in sides if s.mine]
    if any(not (s.found or s.mine) for s in sides):
        return None, False, "unknown_speaker"
    kept = _last(sides)
    if kept is None:
        return None, False, "no_newest"
    if mine and not kept.mine:
        return None, False, "persons_words"
    if any(s is not kept and s.claim is not None and s.claim.picked for s in sides):
        return None, False, "picked"
    return kept, len(mine) != 1, ""


# --------------------------------------------------------------------------- one pass


class Pass:
    """Silence over one night's open questions. ``dry_run`` keeps no state."""

    def __init__(self, memory_path: Path, *, today: str | None = None, dry_run: bool = True):
        self.memory_path = Path(memory_path)
        self.today = today or date.today().isoformat()
        self.dry_run = dry_run
        saved = _load(memory_path)
        self.hidden: dict[str, str] = {str(k): str(v) for k, v in (saved.get("hidden") or {}).items()}
        #: The questions the go was for, by :func:`mark`; ``None``: every one. A list that is there but not a list allows none.
        self.only: dict | None = (saved["only"] if isinstance(saved["only"], dict) else {}) if "only" in saved else None
        self._unread: list[str] | None = None
        self._asked: set[str] | None = None

    def start(self, rows: list) -> bool:
        """May this pass over ``rows`` (`inbox_tend.pending`) settle? The first one on a memory with nothing older than 30 days starts the rule there; one with a
        backlog waits for a go. Either way the pass notes the questions the person cannot see today."""
        saved = _load(self.memory_path)
        now = state(self.memory_path, date.fromisoformat(self.today), rows=rows)
        open_ids = set()
        for path, fm, _body in rows:
            if str(fm.get("kind") or "") in KINDS:
                open_ids.add(path.stem)
                if is_hidden(self.memory_path, fm, self.today):
                    self.hidden[path.stem] = self.today
        self.hidden = {k: v for k, v in self.hidden.items() if k in open_ids}
        if not self.dry_run:
            fresh = {**saved, "hidden": self.hidden, **({"on": True} if now == "on" else {})}
            if fresh != saved:
                try:
                    _save(self.memory_path, fresh)
                except OSError as exc:
                    logger.info(f"inbox silence: state not saved ({type(exc).__name__})")
                    return False   # what it cannot remember it does not act on
        return now == "on"

    def listed(self, question: bytes, d) -> bool:
        """Is this settle, of the question as its file stands (``question``), one the go was for?"""
        return self.only is None or self.only.get(d.item_id) == mark(question, d)

    def decide(self, path: Path, fm: dict) -> tuple[object | None, str]:
        """The settle for one open question, or why it waits."""
        from api.services import alias_collisions, inbox_tend

        kind = str(fm.get("kind") or "")
        if kind not in KINDS or str(fm.get("status") or "pending") != "pending":
            return None, "not_silences"
        if str(fm.get(inbox_tend.UNDONE_KEY) or "") == "undone" or str(fm.get("web_check") or "") == "undone":
            return None, "undone"
        if inbox_questions.is_deferred(fm, self.today):
            return None, "deferred"
        if kind == "conflict" and str(fm.get("asks") or "") == "still":
            return None, "needs_person"   # one fact about their own life, no second value: nothing for silence to choose
        if is_hidden(self.memory_path, fm, self.today):
            return None, "hidden"
        waited = days_since(since(fm, self.hidden.get(path.stem)), date.fromisoformat(self.today))
        if waited is None or waited < QUIET_DAYS:
            return None, "waiting"
        entity, target = str(fm.get("entity_id") or ""), str(fm.get("merge_target_hint") or "")
        if kind == "page_edit":
            if any(isinstance(ev, dict) and ev.get("kind") == "user" for ev in fm.get("evidence") or []):
                return None, "persons_words"   # it carries what they said to the page: silence never beats their words
            if self._asked is None and fm.get("origin"):
                self._asked = alias_collisions.asked_pairs(self.memory_path)
            if alias_collisions.stays_open(self.memory_path, path, fm, asked=self._asked):
                return None, "wrong_name"   # Cicada takes the name off itself, or the person decides: never dropped
            return inbox_tend.Decision(path.stem, kind, DROPPED, None, answer="Left the page as it is"), ""
        if self.named_unread(fm):
            return None, "unread"
        guard = inbox_tend._guard(self.memory_path, entity, target)
        if kind == "merge_suggestion":
            return inbox_tend.Decision(path.stem, kind, APART, None, answer="Kept apart", guard=guard), ""
        kept, unsure, why = newest(self.memory_path, fm)
        if kept is None:
            return None, why
        spans = ([{"episode": kept.episode, "start": kept.start, "end": kept.end, "kind": kept.kind}]
                 if kept.start >= 0 else [])
        return inbox_tend.Decision(
            path.stem, kind, NEWEST, {"action": "resolve", "option_key": str(kept.option.get("key"))},
            answer=str(kept.option.get("label") or ""), guard=guard, spans=spans, unsure=unsure,
            reason="" if unsure else "Not answered in 30 days; what you said yourself is kept"), ""

    def named_unread(self, fm: dict) -> bool:
        """Does the person name what the question is about in a conversation Sleep has not read? It may hold their answer."""
        from api.services import authorship, evidence, history_index, inbox_tend, who_typed

        if self._unread is None:
            self._unread = []
            for f in bank_index.files(self.memory_path, "episodes"):
                ep = f.frontmatter or {}
                if not ep.get("processed") and not history_index.is_index_only(ep):
                    doc = evidence.source_document(self.memory_path, f.path.stem)
                    if doc is not None:
                        said = inbox_tend.person_turns({"content": doc[1], authorship.KEY: authorship.of(doc[0]),
                                                        "gaps": evidence.gap_ranges(*doc), "source": doc[0].get("source")})
                        self._unread += [inbox_tend._fold_name(who_typed._PASTE.sub(" ", t)) for t in said]
        names = {inbox_tend._fold_name(fm.get("entity_name") or fm.get("entity_mention"))}
        page = inbox_tend._page(self.memory_path, str(fm.get("entity_id") or ""))
        if page is not None:
            names |= inbox_tend._names(page[1])
        return any(inbox_tend._phrase_in(n, text) for n in names if n for text in self._unread)


def still_holds(memory_path: Path, d) -> bool:
    """:func:`inbox_tend.still_holds` for silence's settles: the same question, read again now, comes out the same."""
    path = Path(memory_path) / "inbox" / f"{d.item_id}.md"
    try:
        fm = dict(markdown_parser.parse(path).frontmatter)
    except Exception:  # noqa: BLE001 - gone or unreadable: nothing to settle
        return False
    again = Pass(memory_path).decide(path, fm)[0]
    return again is not None and (again.rule, again.request, again.unsure) == (d.rule, d.request, d.unsure)


# --------------------------------------------------------------------------- not asked again


def _closed(memory_path: Path, rule: str) -> Iterable[tuple[dict, str]]:
    """``(the question's frontmatter, the day it closed)`` for each settled record of one of silence's rules. An undone close is
    no longer a record, so it holds nothing."""
    for f in bank_index.files(Path(memory_path), "inbox/settled"):
        fm = f.frontmatter or {}
        rec = fm.get("settled")
        if isinstance(rec, dict) and rec.get("rule") == rule:
            yield fm, str(rec.get("at") or "")[:10]


def asked_and_quiet(memory_path: Path, a: str, b: str, episode: str | None = None) -> bool:
    """Was "is ``a`` the same as ``b``?" closed by silence, with nothing new since? ``episode``, the conversation raising it now,
    is new when it is from the day of the close or later."""
    from api.services import episode_ids

    parsed = episode_ids.parse_episode_id(str(episode or ""))
    said = str(parsed[0]) if parsed is not None else ""
    pair = {str(a or ""), str(b or "")}
    return any({str(fm.get("entity_id") or ""), str(fm.get("merge_target_hint") or "")} == pair and not (said and said >= day)
               for fm, day in _closed(memory_path, APART))


def dropped_edit(memory_path: Path, page_id: str, edit: dict) -> bool:
    """Did silence drop this very suggestion for this page?"""
    return any(str(fm.get("entity_id") or "") == page_id and fm.get("edit") == edit
               for fm, _day in _closed(memory_path, DROPPED))

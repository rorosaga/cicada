"""A project's Work (ruling 119, owner 2026-12-22): every conversation and line of the person's, newest first, and the
days they lit. **One rule makes both**: the strip's days are counted from the very rows the list pages through, so a lit
day can never open empty.

A row is one of:

- ``conversation``: a conversation tied to the project (`project_conversations.tie_reasons`: never co-occurrence), once
  on **every** local day it had a turn. `ProjectTimeline.conversation_days` counts it once, on its newest day, and keeps
  doing so for its other readers.
- ``line``: something the person wrote in the app themselves, on the day it says.
- ``happening``: something a conversation said happened on another day than the one it was said on.

Its one line is what is on record from that conversation that day (``said``: ``sleep``), else the conversation's title
(``title``). Nothing is worded here and no model runs.

The list folds one app's conversations of one day into one row (a chat only with its own sittings); ``day=`` answers a
single day unfolded. Pages hold whole days, so a fold never breaks across two. A memory export's entry has no day of
activity (owner 2026-10-08) and is never a row. Pure and engine-free; writes nothing.
"""
from __future__ import annotations

import contextlib
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from api.models.schemas import ActivityDay, ProjectWork, ProjectWorkGoal, ProjectWorking, ProjectWorkRow
from api.services import (claim_expiry, continuity_sessions, name_guard, page_relevance, project_birth, project_conversations, project_ownership,
                          project_timeline, search_index, when)
from api.services.claims import HAPPENED, MILESTONE, Claim, is_event, is_persons_words
from api.services.project_timeline import _Bank

PAGE_ROWS = 40
MAX_ROWS = 200
#: Turns further apart than this are two stretches of work; the time between them is nobody's.
BREAK_SECONDS = 30 * 60
#: How many conversations are asked whether they can be reopened before the page offers none.
RESUME_SCAN = 40
_NOTE = "companion_app"


@dataclass
class _Entry:
    """One conversation on one day, a line, or a happening: what a row is made of before anything folds."""
    kind: str
    day: str
    key: str
    episode: str | None = None
    at: str | None = None
    kept: str | None = None
    seconds: int = 0
    said: list[tuple[int, tuple, Claim]] = field(default_factory=list)   # (rank, order, claim), best first once sorted


def _days_of(bank: _Bank, ep: str) -> list[tuple[str, str, int]]:
    """``[(local day, the last turn's instant that day, seconds at work that day)]`` of one episode. Offsets and times
    come from `_turn_times` (cached by the file's stamp); an episode that stores none is its own timestamp's day."""
    memo = bank._work_days
    hit = memo.get(ep)
    if hit is not None:
        return hit
    f = bank.episodes[ep]
    times = project_timeline._turn_times(f, lambda: bank.episode_text(ep)) if f.has_turns else None
    per: dict[str, list] = defaultdict(list)
    for ts in (times[1] if times else ()):
        instant = when.parse_instant(ts) if ts else None
        if instant is not None:
            per[when.local_day(instant, bank.tz).isoformat()].append(instant)
    if not per and (instant := bank.ep_key(ep)[1]) is not None:
        per[when.local_day(instant, bank.tz).isoformat()].append(instant)
    out = []
    for day, instants in sorted(per.items()):
        instants.sort()
        gaps = [(b - a).total_seconds() for a, b in zip(instants, instants[1:])]
        out.append((day, when.utc_z(instants[-1]), int(sum(g for g in gaps if g <= BREAK_SECONDS))))
    memo[ep] = out
    return out


def _kept(fm: dict) -> str | None:
    instant = when.parse_instant(fm.get("received_at") or fm.get("timestamp"))
    return when.utc_z(instant) if instant else None


def _is_note(fm: dict) -> bool:
    """The small episode the app writes when the person logs something: a line of theirs, never a conversation."""
    return fm.get("origin") == _NOTE or str(fm.get("source_id") or "").startswith("companion-app:")


def _entries(bank: _Bank, root: str, tree: list[str], reasons: dict[str, set[str]]) -> list[_Entry]:
    owner = bank.owner()
    fm = bank.fm(root)
    untied = set(project_ownership.tied(fm, project_ownership.REMOVED_KEY))
    talks: dict[tuple[str, str], _Entry] = {}
    notes: dict[str, str] = {}
    for ep in reasons:
        efm = bank.episodes[ep].frontmatter or {}
        if not bank.timed(ep):
            continue
        if _is_note(efm):
            notes[ep] = project_timeline._ep_day(bank, ep) or ""
            continue
        key = project_timeline._conv_key(bank, ep)
        for day, at, seconds in _days_of(bank, ep):
            e = talks.get((key, day))
            if e is None:
                e = talks[key, day] = _Entry("conversation", day, key)
            if e.at is None or at >= e.at:
                e.at, e.episode = at, ep
            e.seconds += seconds
            e.kept = max(filter(None, (e.kept, _kept(efm), at)), default=None)
    out: list[_Entry] = []
    logged: set[str] = set()

    def talk(ep: str | None, day: str | None) -> _Entry | None:
        return talks.get((project_timeline._conv_key(bank, ep), day or "")) if ep in reasons else None

    for c, _page in project_timeline._events(bank, tree, owner):
        day = project_timeline._day(c.valid_from)
        eps = [e.episode for e in c.evidence if e.is_span() and e.episode in bank.episodes]
        ep = eps[0] if eps else None
        if ep is not None and ep in untied or not day:
            continue
        a = project_timeline._anchor(bank, c)
        if c.predicate == MILESTONE:
            # A goal set or moved in a conversation is that conversation's line; one set in the app is on the plan.
            if a is not None and (e := talk(a.episode, a.day)) is not None:
                e.said.append((1, (c.id,), c))
            continue
        if c.predicate != HAPPENED or not c.text:
            continue
        if is_persons_words(c):
            logged.update(eps)
            same = a is not None and a.day == day
            out.append(_Entry("line", day, c.id, ep, a.at if same else None, None, said=[(0, (c.id,), c)]))
        elif a is not None and a.day == day and (e := talk(a.episode, day)) is not None:
            e.said.append((0, (-(a.span.start if a.span else 0), c.id), c))
        else:
            out.append(_Entry("happening", day, c.id, ep, None, _kept(bank.episodes[ep].frontmatter or {}) if ep else None,
                              said=[(0, (c.id,), c)]))
    # What else was said about the project there: the claims' own order (`_lead_key`) decides which leads.
    rows = []
    for page in dict.fromkeys([*tree, *([owner] if owner and bank.live(owner) else [])]):
        for c in bank.claims(page):
            if is_event(c) or (page == owner and page not in tree
                               and not (c.object_kind in project_timeline._NODE and bank.resolve(c.object) in tree)):
                continue
            a = project_timeline._anchor(bank, c)
            if a is not None and talk(a.episode, a.day) is not None:
                rows.append((c, page, a))
    lead = project_timeline._lead_key(tree, owner, {c.id for c, _, _ in rows})
    for c, page, a in rows:
        talk(a.episode, a.day).said.append((2, (not project_timeline._open(c), *lead((c, page, a))), c))
    # A note no event cites (why something shaped the project): their words all the same.
    for ep, day in notes.items():
        if day and ep not in logged:
            out.append(_Entry("line", day, ep, ep, bank.ep_key(ep)[1] and when.utc_z(bank.ep_key(ep)[1])))
    for e in talks.values():
        e.said.sort(key=lambda s: s[:2])
    return [*talks.values(), *out]


def _order(e: _Entry) -> tuple:
    return (e.day, e.at or "", e.key)


class _Rows:
    """Turns entries into wire rows, with the project's ties and names at hand."""

    def __init__(self, bank: _Bank, root: str, reasons: dict[str, set[str]]):
        self.bank, self.reasons = bank, reasons
        self.fm = bank.fm(root)
        self.added = set(project_ownership.tied(self.fm, project_ownership.ADDED_KEY))
        self.names = _Names(bank)

    def app(self, e: _Entry) -> str | None:
        if e.episode is None:
            return None
        fm = self.bank.episodes[e.episode].frontmatter or {}
        return fm.get("harness") or fm.get("origin")

    def is_chat(self, e: _Entry) -> bool:
        fm = (self.bank.episodes[e.episode].frontmatter or {}) if e.episode else {}
        return fm.get("origin") in name_guard.CHAT_SOURCES

    def fold_key(self, e: _Entry) -> tuple:
        if e.kind != "conversation":
            return (e.day, e.kind, e.key)
        title = (self.bank.episodes[e.episode].frontmatter or {}).get("title") if self.is_chat(e) else ""
        return (e.day, "app", self.app(e) or "", str(title or ""))

    def row(self, group: list[_Entry], *, claim: Claim | None = None, suffix: str = "") -> ProjectWorkRow:
        """``group`` newest first; ``claim`` draws one of the lead's happenings as its own row (the open day)."""
        lead = next((e for e in group if e.said and e.said[0][0] == 0), None) or \
            next((e for e in group if e.said), None) or group[0]
        c = claim or (lead.said[0][2] if lead.said else None)
        conv = project_timeline._conversation(self.bank, lead.episode) if lead.episode else None
        title = conv.title if conv else ""
        text, said, goal = title, "title", None
        if c is not None:
            text, said = page_relevance.said(c, self.names), "person" if is_persons_words(c) else "sleep"
            if c.predicate == MILESTONE:
                goal = ProjectWorkGoal(name=c.text or "", status=c.status or "planned", target=project_timeline._day(c.target),
                                       was=self._was(c))
            elif c.predicate == "due" and said == "sleep" and (end := claim_expiry.stated_end(c)):
                goal = ProjectWorkGoal(name=project_timeline._due_name(c, self.names.get(c.subject, c.subject)), target=end)
        elif lead.kind == "line":
            text, said = _words(self.bank.episode_text(lead.episode) or ""), "person"
        tied = project_ownership.tie_row(self.fm, lead.episode) or {} if lead.episode else {}
        first = group[0]
        return ProjectWorkRow(
            id=(f"{first.day}:{first.key}" if len(group) == 1 else f"{first.day}:{self.app(first)}:{len(group)}") + suffix,
            kind=lead.kind, day=first.day, at=first.at, kept=max(filter(None, (e.kept for e in group)), default=None),
            text=text, said=said, app=self.app(lead), chat=title if self.is_chat(lead) and said != "title" and not text.startswith(title) else None,
            conversations=len(group) if lead.kind == "conversation" else 0,
            lines=1 if claim else max(1, sum(sum(1 for s in e.said if s[0] == 0) for e in group)),
            minutes=sum(e.seconds for e in group) // 60, conversation=conv if lead.kind != "line" else None,
            claim_id=c.id if c is not None and c.predicate == HAPPENED else None, goal=goal, settled=self._settled(c),
            why=[s for s in project_conversations.SIGNALS if s in self.reasons.get(lead.episode or "", ())],
            manual=lead.episode in self.added, by=tied.get("by"), reason=tied.get("reason"))

    def _settled(self, c: Claim | None) -> str | None:
        """"Done" and "Stopped" write the thread's own line again, closed: an answer, not a sentence of theirs."""
        if c is None or c.predicate != HAPPENED or not c.supersedes or c.status not in ("done", "dropped") or not is_persons_words(c):
            return None
        old = next((x for x in self.bank.all_claims(self.bank.resolve(c.subject) or c.subject) if x.id == c.supersedes), None)
        return c.status if old is not None and old.text == c.text else None

    def _was(self, c: Claim) -> str | None:
        """The day a moved goal had before this change."""
        if not c.supersedes:
            return None
        old = next((x for x in self.bank.all_claims(self.bank.resolve(c.subject) or c.subject) if x.id == c.supersedes), None)
        day = project_timeline._day(old.target) if old is not None else None
        return day if day and day != project_timeline._day(c.target) else None

    def unfolded(self, e: _Entry) -> list[ProjectWorkRow]:
        told = [c for rank, _, c in e.said if rank == 0]
        if e.kind != "conversation" or len(told) < 2:
            return [self.row([e])]
        return [self.row([e], claim=c, suffix=f":{c.id}" if n else "") for n, c in enumerate(told)]


class _Names(dict):
    """Page names by id, read from the bank only for the ids a fact holds."""

    def __init__(self, bank: _Bank):
        super().__init__()
        self._bank = bank

    def get(self, key, default=None):
        return self._bank.name(key) if key in self._bank.entities else default


def _words(text: str) -> str:
    """A note's own words without the speaker marker its episode opens with."""
    line = " ".join(text.split())
    return line.split(":", 1)[1].strip() if line.lower().startswith("user:") else line


def _resume(bank: _Bank, rows: _Rows, entries: list[_Entry]) -> ProjectWorkRow | None:
    seen: set[str] = set()
    for e in entries:
        if e.kind != "conversation" or e.key in seen:
            continue
        seen.add(e.key)
        if len(seen) > RESUME_SCAN:
            return None
        conv = project_timeline._conversation(bank, e.episode)
        if conv is not None and conv.resumable:
            return rows.row([e])
    return None


def _working(bank: _Bank, root: str, reasons: dict[str, set[str]], now) -> list[ProjectWorking]:
    """The sessions at work on this project now (`continuity_sessions.working`). A session with a conversation is the
    project's when that conversation is; one whose first reply is not in yet, when it runs in a repository the project's
    own conversations ran in. A project he took a conversation out of never shows it."""
    live = continuity_sessions.working(bank.path, now=now)
    if not live:
        return []
    kept: dict[str, list[str]] = {r["session_id"]: [] for r in live}
    for ep, f in bank.episodes.items():
        sid = str((f.frontmatter or {}).get("session_id") or "").strip()
        if sid in kept:
            kept[sid].append(ep)
    families = {str(project_birth.born_repo(bank.fm(root)).get("family") or "")} - {""}
    for ep, why in reasons.items():
        if "repo" in why and (repo := project_birth.observed_repo(bank.episodes[ep].frontmatter or {})) is not None:
            families.add(str(repo["family"]))
    out = []
    for r in live:
        eps = sorted(kept[r["session_id"]], key=bank.ep_key)
        if not eps:
            if r["family"] in families:
                out.append(ProjectWorking(app=r["harness"], since=r["since"]))
            continue
        if not any(ep in reasons for ep in eps):
            continue
        if not r["ended"]:   # hooks from before this never told an end: a turn kept since the prompt is one
            last = max((i for ep in eps if (i := when.parse_instant((bank.episodes[ep].frontmatter or {}).get("last_turn_at")))),
                       default=None)
            if last is not None and last >= when.parse_instant(r["since"]):
                continue
        out.append(ProjectWorking(app=r["harness"], since=r["since"],
                                  conversation=project_timeline._conversation(bank, eps[-1])))
    return out


def newest(memory_path: Path, stems: list[str], *, tz_name: str | None) -> dict[str, ProjectWorkRow]:
    """Each project's newest row, for the list: the very one its page's Work opens with, one bank read for all."""
    if not stems:
        return {}
    bank = _Bank(memory_path, tz_name, None)
    try:
        reader = search_index.Reader(memory_path) if search_index.ensure_fresh(memory_path) == "ready" else None
    except (sqlite3.Error, OSError):
        reader = None
    with contextlib.closing(reader) if reader is not None else contextlib.nullcontext():
        return _newest(bank, stems, reader)


def _newest(bank: _Bank, stems: list[str], reader: search_index.Reader | None) -> dict[str, ProjectWorkRow]:
    out = {}
    for stem in stems:
        reasons, _ = project_conversations.tie_reasons(bank.path, stem, tz_name=bank.tz_name, bank=bank, reader=reader)
        entries = sorted(_entries(bank, stem, project_timeline._tree(bank, stem)[0], reasons), key=_order, reverse=True)
        if entries:
            rows = _Rows(bank, stem, reasons)
            key = rows.fold_key(entries[0])
            out[stem] = rows.row([e for e in entries if e.day == entries[0].day and rows.fold_key(e) == key])
    return out


def build(memory_path: Path, stem: str, *, tz_name: str | None, day: str | None = None, before: str | None = None,
          limit: int = PAGE_ROWS, transcript_exists=None, now=None) -> ProjectWork:
    """``GET /projects/{id}/work``. ``before`` is the day a page ended on (exclusive); ``day`` one day, unfolded."""
    bank = _Bank(memory_path, tz_name, transcript_exists)
    tree = project_timeline._tree(bank, stem)[0]
    reasons, partial = project_conversations.tie_reasons(memory_path, stem, tz_name=tz_name, bank=bank)
    entries = sorted(_entries(bank, stem, tree, reasons), key=_order, reverse=True)
    rows = _Rows(bank, stem, reasons)
    per_day: dict[str, int] = defaultdict(int)
    for e in entries:
        per_day[e.day] += 1
    limit = max(1, min(int(limit or PAGE_ROWS), MAX_ROWS))
    shown: list[ProjectWorkRow] = []
    next_before = None
    if day:
        for e in entries:
            if e.day == day:
                shown += rows.unfolded(e)
        shown = shown[:MAX_ROWS]
    else:
        folds: dict[tuple, list[_Entry]] = {}
        for e in entries:
            if before and e.day >= before:
                continue
            key = rows.fold_key(e)
            if key not in folds and len(folds) >= limit and e.day != last:
                next_before = last
                break
            folds.setdefault(key, []).append(e)
            last = e.day
        shown = [rows.row(group) for group in folds.values()]
    first_page = not day and not before
    talks = {e.key for e in entries if e.kind == "conversation"}
    return ProjectWork(
        project=stem, total=len(talks) + sum(1 for e in entries if e.kind != "conversation"), conversations=len(talks),
        days=[ActivityDay(day=d, n=n) for d, n in sorted(per_day.items())], rows=shown, next_before=next_before,
        working=_working(bank, stem, reasons, now) if first_page else [],
        resume=_resume(bank, rows, entries) if first_page else None,
        proposed=project_conversations.proposed(bank, rows.fm, {project_timeline._conv_key(bank, ep) for ep in reasons})
        if first_page else [],
        partial=partial or bank.partial)

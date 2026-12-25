"""Which ``user:`` turns of a captured session another agent typed (the rail "an agent's words are never the person's").

A harness records a prompt another agent types into it (a brief sent to a worker's terminal, ``agy -p "…"`` from a
shell) exactly as it records the person typing, so its body line says ``user:``. Read on its own that line was the
person speaking: on 2026-12-13 Sleep settled a question as "You answered this in a conversation" on the words of a brief
that opened "I am Claude, working for <owner>". This module is the one place that says which turns those are; the
answer is stored as offsets in the episode's own metadata (:data:`KEY`), and `authorship.of` hands it to every reader,
so no reader decides again.

Signals, none of them a model:

* **the harness says so** — a turn another session of it sent (Claude Code's ``turnOrigin: peer``), at capture;
* **the sender's own record** — the turn's text is one another captured session's agent passed to a tool (`chat_marks`:
  salted hashes, never words), and that session had it first (:class:`_Senders`). The turn must be that text WHOLE
  (:func:`_proofs`), and no earlier turn may hold it: the person's words an agent passed on, or words they typed around an
  agent's, stay theirs. A turn with no recorded time, or a text too short to be one sender's, is doubt, and doubt leaves
  the turn the person's;
* **a script's way of typing** (2026-12-25, :func:`_typed_by_scripts`) — an agent that steers others types through a script,
  which adds its own words, so no hash of the whole turn fits (186 of one day's 189 orders were missed). Three shapes, each
  counted from what is already proven, never from a list of openings: a sent text behind the same added words again and
  again, one text typed into several sessions within seconds, and an opening most of whose turns are proven;
* **the turn says so** — it introduces an agent: "I am Claude, working for …" (:func:`introduces_an_agent`).

``promptSource: sdk`` is **not** one: an app that hosts the harness (the Claude desktop app) records the person's own
typing that way. A turn with no signal stays the person's: a session is never marked whole, because the person types into
sessions agents run.

**When.** At capture for what the capture can see (:func:`at_capture`): it also records the marks of every text the agent
sent. Then at the start of every Sleep, before anything is read (:func:`mark`, ``sleep_cycle``), because the sender is
usually captured after the session it sent to. That pass looks only at sessions Sleep has not read and that have carried
:data:`KEY` since their first capture; an earlier session has none, no capture adds it, and no transcript is read again.
It writes that one key: the body, ``content_hash`` and ``processed`` stay as they are."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from loguru import logger

from api.services import private_store

#: ``[{offset}]``, ascending: where (in the body) each ``user:`` line another agent typed starts. Under ``offset`` like the
#: other sidecars, so masking a turn or a held-back value moves it with them (`sensitive_flags._shift_offsets`).
KEY = "typed_by_agent"
TRIGGER = "sleep/who-typed"
AUTHOR = "cicada"

#: A sent text shorter than this proves nothing: two people write "continue from where you stopped" alike.
_MIN_SENT_CHARS = 60
#: How far into a turn an introduction may stand.
_INTRO_CHARS = 600
#: The words a script adds before a sent text are few, and the same each time: in this many turns, of this many sessions.
_HEAD_CHARS, _HEAD_TURNS, _HEAD_SESSIONS = 60, 3, 2
#: One text typed into this many sessions this close together: a loop does that, hands don't (measured: 5 s finds as many
#: as 10). One of those sessions must also hold a turn an agent provably typed.
_BURST_SESSIONS, _BURST_WITHIN = 3, timedelta(seconds=5)
#: An opening is an agent's when this many turns, of this many sessions, are proven, and they are this share of all the
#: turns that open so. The person's own openings ("can you …") are nearly all unproven. The same long opening, word for
#: word, is no habit of speech (a script's brief to every worker it starts), so a smaller share of it is enough.
_OPENING_WORDS, _OPENING_CHARS, _OPENING_TURNS, _OPENING_SESSIONS, _OPENING_SHARE = 6, 12, 5, 3, 0.5
_LONG_OPENING_CHARS, _LONG_OPENING_SHARE = 50, 0.2
#: Only recent sessions teach an opening.
_LEARN_FROM = timedelta(days=60)
_AGENT_NAMES = r"Claude\s+Code|Claude|Codex|ChatGPT|Gemini\s+CLI|Gemini|Antigravity|Cursor"
#: "I am <agent>" opening the turn, then what it is doing or for whom, in the same sentence. Only a brief's own "You are …"
#: may stand before it: any other words there may be the person's, passing on what an agent wrote ("it told me this. I am
#: Claude…"), and doubt leaves the turn theirs. A product somebody uses is not who they are.
_INTRO = re.compile(
    rf"\A\s*(?:(?:you\s+are|eres)\b[^\n]{{0,400}}?[.!?]\s+)?(?:(?:hi|hello|hey|hola)[,!.]?\s+)?(?:I\s+am|I['’]m|soy)\s+(?P<who>{_AGENT_NAMES})\b"
    r"(?:\s*\(an?\s+AI\b|(?:\s*\([^)\n]{0,60}\))?\s*,?\s*(?:and\s+)?(?:I\s+am\s+|I['’]m\s+)?"
    r"(?:working|acting|helping|assisting|writing|speaking|asking|reviewing|running|coordinating|on\s+behalf"
    r"|an?\s+AI\b|the\s+(?:orchestrator|coordinator|main)\b|trabajando|actuando|ayudando))",
    re.IGNORECASE)
_WRAP = re.compile(r"</?pasted_content[^>]*>\n?")
_SLASH = re.compile(r"\A\s*/[a-z][\w:-]*\s+", re.IGNORECASE)
_PASTE = re.compile(r"<pasted_content[^>]*>.*?(?:</pasted_content[^>]*>|\Z)", re.DOTALL)


def introduces_an_agent(text: str, owner: str | None = None) -> bool:
    """Does this turn open by saying an agent wrote it? ``owner``: the person's own name, whose first name may be an
    agent's ("Claude Example"): then a bare "I am Claude" is theirs."""
    text = str(text or "")
    if _PASTE.search(text) and _PASTE.sub("", text).strip():
        return False   # words around a paste are whoever pasted it
    hit = _INTRO.match(_WRAP.sub("", text)[:_INTRO_CHARS])
    if hit is None:
        return False
    first = str(owner or "").split()[:1]
    return not (first and first[0].casefold() == " ".join(hit.group("who").split()).casefold())


def _marks(text: str, salt: str | None) -> set[str]:
    """The marks a turn could have been sent under: as it is, and without the slash command typed before it."""
    from api.services import chat_marks

    return {m for m in (chat_marks.mark(text, salt), chat_marks.mark(_SLASH.sub("", text), salt)) if m}


def _proofs(text: str, salt: str | None) -> set[str]:
    """What proves a sent text is this WHOLE turn: its whole-text mark (`chat_marks.whole`), or its ordinary one when the
    turn is short enough for that to cover it all. Words the person typed after an agent's text in one turn break it."""
    from api.services import chat_marks

    out = set()
    for spelled in (text, _SLASH.sub("", text)):
        out.add(chat_marks.whole(spelled, salt))
        if len(chat_marks.fold(spelled)) < chat_marks.MARK_CHARS:
            out.add(chat_marks.mark(spelled, salt))
    return {m for m in out if m}


def stored(fm: dict | None) -> tuple[int, ...]:
    """The offsets an episode's record holds; anything malformed is no mark."""
    raw = (fm or {}).get(KEY) if isinstance(fm, dict) else None
    if not isinstance(raw, list):
        return ()
    at = (row.get("offset") for row in raw if isinstance(row, dict))
    return tuple(sorted({v for v in at if isinstance(v, int) and not isinstance(v, bool) and v >= 0}))


def rows(offsets) -> list[dict]:
    """The stored shape of :data:`KEY`."""
    return [{"offset": at} for at in sorted(offsets)]


# --------------------------------------------------------------------------- at capture

def at_capture(conv, offsets: list[int], before: dict | None, memory_path: Path | None = None) -> list[int]:
    """What a capture can say of its own turns: a peer's, one that introduces an agent, and whatever an earlier pass
    found in this session (``before``: the stored record). A kept turn's offset never moves until the session cap drops
    a middle, so what lies past that point is left for the next pass to find again."""
    until = offsets[conv.gap.after] if conv.gap is not None and conv.gap.after < len(offsets) else None
    known = {at for at in stored(before) if until is None or at < until}
    said = {i for i, turn in enumerate(conv.turns) if turn.role == "user" and introduces_an_agent(turn.text)}
    if said and memory_path is not None:   # the owner's page is read only when some turn introduces anybody
        from api.services import owner_identity

        owner = owner_identity.owner_name(memory_path)
        said = {i for i in said if introduces_an_agent(conv.turns[i].text, owner)}
    return [at for i, (at, turn) in enumerate(zip(offsets, conv.turns))
            if turn.role == "user" and (turn.origin == "peer" or at in known or i in said)]


# --------------------------------------------------------------------------- before Sleep reads

def _when(raw) -> datetime | None:
    try:
        got = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return got if got.tzinfo else got.replace(tzinfo=timezone.utc)


class _Senders:
    """Which captured sessions passed a text on, and whether they had it before a turn that holds it.

    Words the person types into one session can be passed on by its agent, or by another session it told: those sessions
    sent the same text, but later. So a sender counts only when its session had begun by then, and when it was not itself
    handed the text after the turn in question."""

    def __init__(self, files):
        self.by_mark: dict[str, set[str]] = {}
        self.began: dict[str, datetime] = {}
        self.got: dict[tuple[str, str], list] = {}
        self.holding: dict[str, dict[str, list]] = {}
        self.harness: dict[str, str] = {}
        self._turns: dict[Path, list] = {}
        for f in files:
            fm = f.frontmatter or {}
            sid = str(fm.get("session_id") or "")
            if not sid:
                continue
            self.harness.setdefault(sid, str(fm.get("harness") or "").strip())
            start = _when(fm.get("timestamp"))
            if start is not None and (sid not in self.began or start < self.began[sid]):
                self.began[sid] = start
            for m in (*(fm.get("sent_marks") or []), *(fm.get("sent_whole") or [])):
                if isinstance(m, str):
                    self.by_mark.setdefault(m, set()).add(sid)
            for m in fm.get("prompt_marks") or []:
                if isinstance(m, str):
                    self.got.setdefault((sid, m), []).append(f)
                    self.holding.setdefault(m, {}).setdefault(sid, []).append(f)

    def others(self, mark: str, session: str) -> set[str]:
        return self.by_mark.get(mark, set()) - {session}

    def sent_first(self, text: str, session: str, at: datetime | None, salt: str | None) -> bool:
        return next(self.sent_by(text, session, at, salt), None) is not None

    def sent_by(self, text: str, session: str, at: datetime | None, salt: str | None):
        """The sessions that had this whole text before ``at``, and passed it on."""
        for sender in {s for proof in _proofs(text, salt) for s in self.others(proof, session)}:
            began = self.began.get(sender)
            if at is not None and began is not None and began > at:
                continue
            handed = min((h for m in _marks(text, salt) if (h := self._handed(sender, m, salt))), default=None)
            if at is not None and handed is not None and handed > at:
                continue
            yield sender

    def his_first(self, text: str, path: Path, offset: int, at: datetime, salt: str | None, agents: set) -> bool:
        """Whether a turn that holds all of these words, in any session, came before this one (or at no known time) and is
        no agent's: the person's own words, passed on or pasted again, stay theirs. The whole text is compared: many
        briefs open with the same line."""
        from api.services import chat_marks

        marks, all_of_it = _marks(text, salt), chat_marks.packed(text)
        for f in {f.path: f for m in marks for fs in self.holding.get(m, {}).values() for f in fs}.values():
            for o, when, words in self.turns(f.path):
                if (f.path, o) in agents or (f.path, o) == (path, offset) or (when is not None and when >= at):
                    continue
                if all_of_it in chat_marks.packed(words):
                    return True
        return False

    def turns(self, path: Path) -> list:
        """:func:`_user_turns`, read once a pass: the sessions that open alike are asked about each other."""
        if path not in self._turns:
            self._turns[path] = _user_turns(path)
        return self._turns[path]

    def _handed(self, sender: str, mark: str, salt: str | None) -> datetime | None:
        """When ``sender`` was itself given this text, first; ``None`` when it was not, or no time says."""
        times = []
        for f in self.got.get((sender, mark), ()):
            times += [at for _o, at, text in self.turns(f.path) if at is not None and mark in _marks(text, salt)]
        return min(times, default=None)


def _user_turns(path: Path):
    """``(offset, time, words)`` of each ``user:`` line of a stored session."""
    from api.services import evidence, markdown_parser

    try:
        parsed = markdown_parser.parse(path)
    except Exception:  # noqa: BLE001 — an unreadable episode has no turns to mark
        return []
    fm, body = parsed.frontmatter, parsed.body
    return [(t.start, _when(t.ts), body[t.content_start:t.end])
            for t in evidence.turns(body, stamps=evidence.turn_stamps(fm), gaps=evidence.gap_ranges(fm, body))
            if t.role == "user" and t.marker == "user"]


def _hands(text: str) -> bool:
    """Words typed around a paste: whoever pasted it typed them."""
    return bool(_PASTE.search(text) and _PASTE.sub("", text).strip())


def _openings(folded: str):
    """The openings a turn can share with others: its first word when that is a label ("name:"), its first words, and a
    long run of its characters."""
    words = folded.split(" ")
    if words[0][-1:] in (":", ",") and len(words[0]) >= 5:
        yield words[0]
    for n in range(2, min(_OPENING_WORDS, len(words) - 1) + 1):
        if len(said := " ".join(words[:n])) >= _OPENING_CHARS:
            yield said
    if len(folded) > _LONG_OPENING_CHARS:
        yield folded[:_LONG_OPENING_CHARS]


def _behind_a_head(text: str, session: str, at: datetime, senders: _Senders, salt: str | None) -> tuple[str, str] | None:
    """``(added words, sent text)`` when all of the turn past a few first words is a text another session had sent."""
    from api.services import chat_marks

    text = _WRAP.sub("", text).strip()
    for gap in re.finditer(r"\s+(?=\S)", text[:_HEAD_CHARS]):
        rest = text[gap.end():]
        if len(chat_marks.fold(rest)) < _MIN_SENT_CHARS:
            return None
        if senders.sent_first(rest, session, at, salt):
            return chat_marks.fold(text[:gap.end()]), rest
    return None


def _typed_by_scripts(turns: list[tuple], proven: set, senders: _Senders, salt: str | None) -> dict[tuple, str]:
    """``{(file, offset): rule}`` of the turns whose typing, not their wording, shows a script: ``headed``, ``burst``,
    ``opening``. ``turns``: every recent ``(file, session, offset, time, words)``; ``proven``: those a sender's own record
    already names, the only thing an opening is learned from, so one wrong mark never teaches the next."""
    from api.services import chat_marks

    found: dict[tuple, str] = {}
    folded = {(path, o): chat_marks.fold(text) for path, _s, o, _at, text in turns}
    open_ = [t for t in turns if (t[0], t[2]) not in proven and not _hands(t[4])]

    heads = defaultdict(list)
    for path, session, o, at, text in open_:
        if at is not None and (hit := _behind_a_head(text, session, at, senders, salt)):
            heads[hit[0]].append((session, path, o, at, hit[1]))
    for rows_ in heads.values():
        if len(rows_) >= _HEAD_TURNS and len({r[0] for r in rows_}) >= _HEAD_SESSIONS:
            for _session, path, o, at, rest in rows_:
                if not senders.his_first(rest, path, o, at, salt, proven):
                    found[path, o] = "headed"

    typed_into = {s for path, s, o, _at, _t in turns if (path, o) in proven or (path, o) in found}
    alike = defaultdict(list)
    for path, session, o, at, _text in turns:
        if at is not None and len(folded[path, o]) >= _MIN_SENT_CHARS:
            alike[folded[path, o][:chat_marks.MARK_CHARS]].append((at, session, path, o))
    theirs = {(t[0], t[2]) for t in open_}
    for same in alike.values():
        if len({row[1] for row in same}) < _BURST_SESSIONS:
            continue
        for at, _s, path, o in same:
            near = {row[1] for row in same if abs(row[0] - at) <= _BURST_WITHIN}
            if (path, o) in theirs and len(near) >= _BURST_SESSIONS and near & typed_into:
                found.setdefault((path, o), "burst")

    known, total, hits, among = proven | set(found), Counter(), Counter(), defaultdict(set)
    since: dict[str, datetime] = {}
    for path, session, o, at, _text in turns:
        for said in _openings(folded[path, o]):
            total[said] += 1
            if (path, o) in known:
                hits[said] += 1
                among[said].add(session)
                since[said] = min(since.get(said, at), at)   # a known turn always has a time
    learned = {said for said, n in hits.items() if n >= _OPENING_TURNS and len(among[said]) >= _OPENING_SESSIONS
               and n >= (_LONG_OPENING_SHARE if len(said) >= _LONG_OPENING_CHARS else _OPENING_SHARE) * total[said]}
    for path, _s, o, at, _text in open_:
        # What was typed before any agent is known to have opened so may be the person's, which the agents then took over.
        if (path, o) not in found and at is not None and any(
                said in learned and at >= since[said] for said in _openings(folded[path, o])):
            found[path, o] = "opening"
    return found


def find(memory_path: Path, *, skip: frozenset[str] = frozenset(), already_read: bool = False,
         ) -> list[tuple[Path, str, dict[int, str]]]:
    """``(file, bank path, {offset: rule})`` of every captured session whose stored marks are missing a turn: the turns
    already stored (``stored``), one another session had sent (``sent``), one that introduces an agent (``introduced``),
    or one a script typed (:func:`_typed_by_scripts`). Reads only. ``already_read``: what a repair would mark, in the
    sessions Sleep read too; Sleep itself never asks for that."""
    from api.services import bank_index, chat_marks, chat_shelf, owner_identity

    memory_path = Path(memory_path)
    files = list(bank_index.files(memory_path, "episodes"))
    sessions = [f for f in files if (f.frontmatter or {}).get("capture_kind") == "transcript"
                and str((f.frontmatter or {}).get("session_id") or "")]
    said_theirs = {cid for cid, row in chat_shelf.load(memory_path).items() if row.get("role") == "person"}
    # Only what Sleep is about to read, and only a session born with the record: what it already read stays as it was read.
    asked = [f for f in sessions if str(f.frontmatter["session_id"]) not in said_theirs
             and private_store.rel(f.path.stem) not in skip
             and (already_read or (KEY in f.frontmatter and not f.frontmatter.get("processed")))]
    if not asked:
        return []
    senders = _Senders(files)
    salt = chat_marks._salt(create=False)
    owner = owner_identity.owner_name(memory_path)
    known: dict[Path, set[int]] = {f.path: set(stored(f.frontmatter)) for f in sessions}

    last = {f.path: _when(f.frontmatter.get("last_turn_at")) or _when(f.frontmatter.get("timestamp")) for f in sessions}
    newest = max((at for at in last.values() if at is not None), default=None)
    wanted = {f.path for f in asked}
    turns, proven, sent, introduced = [], set(), [], set()
    for f in sessions:
        session = str(f.frontmatter["session_id"])
        recent = newest is None or last[f.path] is None or newest - last[f.path] <= _LEARN_FROM
        if f.path not in wanted and (not recent or session in said_theirs):
            continue
        for offset, at, text in senders.turns(f.path):
            by_record = (at is not None and len(chat_marks.fold(text)) >= _MIN_SENT_CHARS
                         and senders.sent_first(text, session, at, salt))
            if by_record:
                sent.append((at, f.path, offset, text))
            elif introduces_an_agent(text, owner):
                introduced.add((f.path, offset))
            # A stored mark nothing proves again (a peer's turn, an older rule's) teaches nothing either way.
            if by_record or offset not in known[f.path]:
                turns.append((f.path, session, offset, at, text))
    agents = {(path, at) for path, starts in known.items() for at in starts} | introduced
    rule = dict.fromkeys(introduced, "introduced")
    # Oldest first, so a brief sent on by an agent that was itself sent it is not taken for the person's.
    for at, path, offset, text in sorted(sent, key=lambda row: row[0]):
        if (path, offset) in agents or not senders.his_first(text, path, offset, at, salt, agents):
            proven.add((path, offset))
            agents.add((path, offset))
            rule[path, offset] = "sent"
    rule = {**_typed_by_scripts(turns, proven, senders, salt), **rule}
    found: dict[Path, dict[int, str]] = {}
    for (path, offset), why in rule.items():
        if path in wanted and offset not in known[path]:
            found.setdefault(path, {})[offset] = why
    return [(path, private_store.rel(path.stem), dict(sorted({**{at: "stored" for at in known[path]}, **new}.items())))
            for path, new in sorted(found.items())]


def sent_from(memory_path: Path, episode: str) -> dict[int, str]:
    """``{offset: harness}`` of the marked turns of one episode whose sender the sent texts name, for a reader that says
    who wrote them. Worked out on read and never stored: a turn nobody's record matches, or two harnesses' do, is absent.
    Reads only the metadata of the other sessions, and the turns of those that sent one of these texts."""
    from api.services import bank_index, chat_marks

    memory_path = Path(memory_path)
    held = bank_index.file(memory_path, "episodes", f"{episode}.md")
    starts = set(stored(held.frontmatter)) if held is not None else set()
    salt = chat_marks._salt(create=False) if starts else None
    if not salt:
        return {}
    session = str(held.frontmatter.get("session_id") or "")
    turns = [(offset, at, text) for offset, at, text in _user_turns(held.path)
             if offset in starts and at is not None and len(chat_marks.fold(text)) >= _MIN_SENT_CHARS]
    wanted = {proof for _o, _at, text in turns for proof in _proofs(text, salt)}
    if not wanted:
        return {}
    senders = _Senders(f for f in bank_index.files(memory_path, "episodes") if any(
        m in wanted for key in ("sent_whole", "sent_marks") for m in (f.frontmatter or {}).get(key) or []
        if isinstance(m, str)))
    out = {}
    for offset, at, text in turns:
        by = {senders.harness.get(s) for s in senders.sent_by(text, session, at, salt)} - {None, ""}
        if len(by) == 1:
            out[offset] = by.pop()
    return out


def mark(memory_path: Path, *, skip: frozenset[str] = frozenset(), already_read: bool = False) -> list[str]:
    """Write :func:`find`'s answer into each episode's metadata; the bank paths changed, for the caller to commit.
    ``skip``: paths dirty in git before this ran (an uncommitted capture keeps its own author). ``already_read``: a repair
    the person asked for, never Sleep (:func:`find`). Each file is re-read under
    the episode lock, and one whose body moved since is left for the next run."""
    from api.services import episode_ids, markdown_parser, transcript_capture

    changed: list[str] = []
    folder = private_store.folder(Path(memory_path))
    for path, rel, offsets in find(memory_path, skip=skip, already_read=already_read):
        with episode_ids.episode_lock(folder):
            try:
                parsed = markdown_parser.parse(path)
                starts = [parsed.body.startswith("user:", at) and (at == 0 or parsed.body[at - 1] == "\n")
                          for at in offsets]
                if not all(starts):
                    continue
                markdown_parser.write(path, transcript_capture.with_meta(dict(parsed.frontmatter), {KEY: rows(offsets)}),
                                      parsed.body)
            except Exception as exc:  # noqa: BLE001 — one malformed file never stops the rest
                logger.warning(f"who_typed: one session skipped ({type(exc).__name__})")
                continue
        changed.append(rel)
    return changed


def commit_message(paths: list[str], day: str, *, part: int = 1, parts: int = 1) -> str:
    from api.services import git_service

    suffix = f" (part {part} of {parts})" if parts > 1 else ""
    return git_service.build_commit_message(
        f"Turns another agent typed are marked as the agent's {day}{suffix}",
        [f"{p}: updated (source: n/a, trigger: {TRIGGER})" for p in paths], authors=[AUTHOR])

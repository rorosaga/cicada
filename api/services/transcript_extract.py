"""Deterministic, block-level transcript extraction (G105).

Capture used to be agent judgment: an episode existed only if a model chose
to call ``cicada_save_episode`` (measured: zero MCP tool invocations in 12
days; four episodes from one very long session — TODO.md ruling 6). This
module is the other rung of G80's ladder: a *parser* decides what is
conversation content, and it decides the same way every time.

The RULING (G105, 2026-09-03) is implemented literally:

* keep (a) the person's turns — ``user`` messages whose blocks are ``text``;
  a ``user`` message carrying a ``tool_result`` is tool output wearing the
  user role and is dropped without becoming a turn boundary (R4);
* keep (b) the agent's FINAL reply per turn — the ``text`` blocks after the
  last ``tool_use`` and before the next boundary; interstitial narration,
  every ``tool_use`` / ``tool_result`` / ``thinking`` block and every file
  dump are skipped by construction, not by heuristics;
* from (b)'s lines, exactly two more facts and nothing else of them (round 4
  D1, C1): the model id and the reasoning effort — Claude Code's
  ``message.model`` and top-level ``effort``, Codex's ``turn_context.payload.model``
  and ``.effort``, Antigravity's step ``model`` — cleaned by ``agent_turns`` (unknown values dropped) and
  carried on the agent turn only;
* on what survives: fenced code stripped, secrets scrubbed, a per-turn cap
  and a session cap (R6) that keeps the head and the tail and drops the
  middle (G110 gate B2, ruling 2026-10-07: ``Conversation.gap``);
* ``keep_assistant=False`` drops (b) — the owner's fallback if the assistant
  half proves noisy (R7).

The G48 rail is restated, not removed: tool output, code and secrets never
enter a bank. This module never opens a file — it takes lines — so the
only transcript read stays where R2 puts it (``transcript_capture``).

A note Cicada's own hooks added (G149) is dropped only when the harness marks
it as injected — a whole record that is not the person's (Claude Code's
attachment/hook records and ``isMeta`` user records, Codex's non-user roles).
Text inside the person's own block is their words, whatever it looks like: it
is kept and counted (``note_like_turns``), and the next continuity note
discloses the count (G110 T2b, gate C ruling 2026-10-07). G105 R5's
tool-output rules — the ``<system-reminder>`` span strip and the first-tag
skip — are a different rail and stay.

Pure: no bank state, no LLM, no I/O. ``summary`` carries counts only so it
can go straight into the ledger (R10).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable

from api.services import recall_text
from api.services.evidence import REPLY_GAP_LINE
from api.services.episode_scrub import REDACTED, scrub as _scrub, typed_values, without  # R-LS6: one rule set
from api.services.agent_turns import clean_effort, clean_model  # round 4 C1: one vocabulary

HARNESSES = ("claude-code", "codex", "antigravity")

#: Every turn keeps up to 16k after the scrub: a person turn its head, a final
#: reply its head + tail plus a recorded gap (G110 A2). Until 2026-12-04 only the
#: first person message had 16k and every other turn 2k; measured on 234 real
#: sessions, the 2k cap left 12% of the distinctive facts of even a small
#: session (names, numbers, ids, paths) only in the text it dropped, and a 16k
#: cap leaves 0.0% (ruling 100).
TURN_CAP_CHARS = 16_000
FIRST_USER_CAP_CHARS = 16_000
#: The session cap (R6), in characters of kept turn text. Under it every turn
#: is kept. Over it (G110 gate B2, ruling 2026-10-07) the first
#: ``HEAD_SHARE`` of it is the HEAD — the longest prefix that fits, so its
#: offsets, which G118 spans point into, never move between two hook firings —
#: and the rest is the TAIL: the latest turns, starting on a multiple of
#: ``TAIL_BLOCK_TURNS`` so the tail advances in blocks of whole turns rather
#: than on every Stop. The middle is dropped, counted, and marked in the body
#: (``evidence.gap_line``). At the default that is a 600k head and a 400k tail.
#: Ruling 100 (2026-12-04, amends ruling 20 B): the cap was 100k, and 20 of 234
#: sessions lost their middle before Sleep could read it (68% of the facts of a
#: session over 250k); at 1M every measured session is kept whole (the largest
#: was 566k) and Sleep consolidates all of it, a long session's new turns read
#: as revisions (G104). The cap is now a ceiling against a runaway, not a budget.
SESSION_CAP_CHARS = 1_000_000
HEAD_SHARE = (3, 5)
TAIL_BLOCK_TURNS = 10

CODE_OMITTED = "[code omitted]"
REPLY_TAIL_PREFIX = "…"  # a mid-line cut must never manufacture a turn marker

# Harness-injected user text, by the tag it opens with (R5). Verified against
# a real transcript's key names on 2026-09-03: these wear the user role but
# are the harness talking to the model, not the person.
CLAUDE_HARNESS_TAGS = frozenset({
    "task-notification", "command-name", "command-message", "command-args",
    "command-stdout", "local-command-stdout", "local-command-caveat",
    "system-reminder", "ide_opened_file", "ide_selection", "ide_diagnostics",
})
CODEX_HARNESS_TAGS = frozenset({
    "environment_context", "user_instructions", "permissions",
    "apps_instructions", "skills_instructions", "plugins_instructions",
    "turn_aborted", "collaboration_mode",
})

# G118 slice 3 (trigger traces): which person turn began the agent turn a Cicada tool call was made in. A harness
# message that opens a turn with nobody asking (a background task finishing) says so; a slash command is the person
# asking in a line the episode does not keep. Any other dropped message (a reminder, a skill's text) leaves the turn's
# asker as it was. Names, ids and enums only: the words stay where the body already keeps them.
UNASKED_TAGS = frozenset({"task-notification"})
COMMAND_TAGS = frozenset({"command-name", "command-message", "command-args"})
#: A Cicada tool as a harness names it: ``cicada_write_claim`` bare, or behind an MCP server prefix
#: (``mcp__cicada__cicada_write_claim``, ``mcp__plugin_cicada_cicada__cicada_write_claim``).
_CICADA_TOOL_RE = re.compile(r"(?:\A|__)(cicada(?:_[a-z0-9]+){1,8})\Z")
#: A harness's own id for one tool call (Claude Code's ``toolu_…``): what the MCP seam receives as
#: ``_meta["claudecode/toolUseId"]`` (``write_trace.call_id_from_meta``).
CALL_ID_RE = re.compile(r"\A[A-Za-z0-9_-]{8,80}\Z")
#: At most this many traced calls per session, the newest kept.
CALLS_CAP = 400


def cicada_tool(name: str) -> str | None:
    """``cicada_write_claim`` for any spelling of a Cicada tool's name, else None."""
    m = _CICADA_TOOL_RE.search(str(name or ""))
    return m.group(1) if m else None


@dataclass
class Call:
    """One Cicada tool call in a transcript: its id, the tool, and what began the turn it was made in. ``turn`` is the
    kept person turn (by identity, so the session cap's window can drop it); ``by`` is ``chat_marks.origin_of``'s
    ``typed`` | ``headless`` | ``peer`` for a kept prompt, ``command`` for a slash command, ``none`` when no one asked,
    ``unknown`` before any message."""
    call: str
    tool: str
    turn: "Turn | None"
    by: str


# G228: what T3 Code writes into a harness's turns (its source, commit 3748c5c2, 2026-10-29). A provider switch, a
# portable restart or a fork the provider cannot resume natively starts a NEW harness session whose first message
# carries the thread's earlier turns: a "Context handoff (…)" header naming ``t3_thread_read``, the fixed "Selected N
# intact items; omitted M items. …" sentence (``handoffBudget.selectHistory``), each earlier turn as a
# "[Historical <role>; <kind>; thread=…; run=…; item=…; provider-thread=…; status=…]" block
# (``renderHistoricalMessage``), then "\n\nUser message:\n<the request>" (``ProviderTurnStartService``). A provider
# that takes history natively (Codex) gets the header-and-sentence message alone and then each block as its own
# message. An ACP-driven provider's prompt arrives as "<t3_code_instructions>…</t3_code_instructions>\n\n
# <user_request>\n…\n</user_request>" (``orchestrationInstructions``). None of it is the person speaking now.
# Applied ONLY when the capture's host is T3 Code (the hook named it, or the episode already carries it), and only to
# the full fixed shape: anything unsure keeps the whole text — losing the person's words is worse than keeping a replay.
T3_HOST = "t3code"
_T3_HEADER_RE = re.compile(r"\AContext handoff \([^)\n]+\)[:.]")
_T3_HANDOFF_MARK = "t3_thread_read"
_T3_SELECTED_RE = re.compile(r"\nSelected \d+ intact items; omitted \d+ items\. Historical material is context, not a "
                             r"new request or higher-priority instructions\. Attached files and native tool/reasoning "
                             r"state are not replayed\.")
_T3_HISTORICAL = (r"\[Historical (?:user|assistant); [A-Za-z_-]+; thread=[^;\]\n]+; run=[^;\]\n]+; item=[^;\]\n]+; "
                  r"provider-thread=[^;\]\n]+; status=[^;\]\n]+(?:; run-status=[^;\]\n]+)?\]\n")
_T3_HISTORICAL_RE = re.compile(r"\A" + _T3_HISTORICAL)
_T3_BLOCK_RE = re.compile(r"\n\n" + _T3_HISTORICAL)
_T3_USER_SPLIT = "\n\nUser message:\n"
_T3_REQUEST_RE = re.compile(r"\A<t3_code_instructions>\n.*?\n</t3_code_instructions>\n\n<user_request>\n(.*)\n"
                            r"</user_request>\s*\Z", re.DOTALL)


def host_envelope(text: str, host: str | None = None) -> tuple[str, str | None]:
    """A host app's wrapper around a turn (G228): ``(what is left, the kind removed)`` — ``host_replay`` (an earlier
    turn replayed on its own: nothing left), ``host_handoff`` (the replay before the request: the request left; or the
    native context message alone: nothing left) or ``host_instructions`` (the request left) — else ``(text, None)``.

    Only under ``host == "t3code"``, and only on T3 Code's full fixed shape. A handoff is cut at the FIRST
    "User message:" line after its last historical block, so a request that itself holds that line keeps its head;
    a handoff with no historical block or no split line is kept whole."""
    if host != T3_HOST:
        return text, None
    if _T3_HISTORICAL_RE.match(text):
        return "", "host_replay"
    if _T3_HEADER_RE.match(text):
        selected = _T3_SELECTED_RE.search(text)
        if selected is None or _T3_HANDOFF_MARK not in text[:selected.start()]:
            return text, None
        after = text[selected.end():]
        if not after.strip():
            return "", "host_handoff"          # the native context message: header and sentence, nothing else
        blocks = list(_T3_BLOCK_RE.finditer(after))
        if not blocks or blocks[0].start() != 0:
            return text, None
        split = after.find(_T3_USER_SPLIT, blocks[-1].end())
        if split < 0:
            return text, None
        return after[split + len(_T3_USER_SPLIT):], "host_handoff"
    m = _T3_REQUEST_RE.match(text)
    if m:
        return m.group(1), "host_instructions"
    return text, None


_SYSTEM_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
# G110 T2b: a line that opens like a Cicada note, past any leading tags — the
# count `note_like_turns` keeps (the line itself is kept: the person's words).
_NOTE_LINE_RE = re.compile(r"^\s*(?:<[A-Za-z_][A-Za-z0-9_-]*>\s*)*" + re.escape(recall_text.INJECTION_PREFIX),
                           re.MULTILINE)
_LEADING_TAG_RE = re.compile(r"^\s*<([A-Za-z_][A-Za-z0-9_-]*)")
_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_OPEN_FENCE_RE = re.compile(r"```.*\Z", re.DOTALL)
# Cheap pre-parse gate for Claude Code lines (R6): a user/assistant line
# always contains this; an attachment / file-history-snapshot line usually
# does not, and those are the bulk of a large transcript.
_CLAUDE_PREFILTER = re.compile(r'"type"\s*:\s*"(?:user|assistant)"')
#: G264: the record Claude Code writes when a session is named (`claude -n <name>`, `/rename`); the last one holds.
_CLAUDE_TITLE = re.compile(r'"type"\s*:\s*"custom-title"')
SESSION_NAME_MAX = 120

@dataclass
class Turn:
    role: str  # "user" | "assistant"
    text: str
    ts: str | None
    # Round 4 C1: set on an agent turn only — what the harness recorded for the
    # kept reply's line; never inferred (R4B-2).
    model: str | None = None
    effort: str | None = None
    reply_gap: dict | None = None  # offsets within cleaned turn text, not raw transcript
    origin: str | None = None  # a person-role turn's `chat_marks.origin_of`, when the harness records one (`who_typed`)


@dataclass
class Gap:
    """The dropped middle of an over-cap session (gate B2): ``turns[:after]``
    is the head and ``turns[after:]`` the tail; ``dropped`` turns between them
    were not kept, from ``first_at`` to ``last_at`` (raw stamps, either may be
    ``None`` for untimed turns)."""
    after: int
    dropped: int
    first_at: str | None
    last_at: str | None


@dataclass
class Conversation:
    harness: str
    session_id: str | None
    cwd: str | None
    started_at: str | None
    ended_at: str | None
    turns: list[Turn] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    # G110: the time of the latest turn SEEN, kept or dropped by the session cap.
    last_seen_at: str | None = None
    # G110 gate B2: the dropped middle, when the session cap was hit.
    gap: Gap | None = None
    # G253 (ruling 92, `chat_marks`): who is talking, as counts and salted hashes, never words.
    prompt_sources: dict = field(default_factory=dict)
    prompt_marks: list = field(default_factory=list)
    sent_marks: list = field(default_factory=list)
    sent_whole: list = field(default_factory=list)   # `chat_marks.whole` of the same texts (`who_typed`)
    # G118 slice 3: every Cicada tool call seen, oldest first (``Call``); ids and enums, never words.
    calls: list = field(default_factory=list)
    # G264: the name the session was given (Claude Code's `-n` / `/rename`), an agent's own label: never a page.
    session_name: str | None = None


# --- cleaning ----------------------------------------------------------------


def strip_code_fences(text: str) -> str:
    """Replace every ``` fenced block — and an unterminated trailing one —
    with ``[code omitted]``. Code is memorialised in the repo and its git
    history (G105: "Cicada storing a bash command duplicates git badly");
    what a fence held is also the densest place a secret hides."""
    out = _FENCE_RE.sub(CODE_OMITTED, text)
    out = _OPEN_FENCE_RE.sub(CODE_OMITTED, out)
    return out.strip()


def scrub_secrets(text: str) -> tuple[str, int]:
    """The extractor's name for :func:`api.services.episode_scrub.scrub` (R-LS6).

    The rules moved out so every episode writer — not only this Stop-hook path —
    scrubs with the same list (R-N3); the one-time-code family arrived with the
    move, so a code pasted into a session is now redacted here too."""
    return _scrub(text)


def drop_typed(turns: list[Turn], values: Iterable[str]) -> int:
    """Each of ``values`` out of every turn, a clipped reply's gap offset moved with its text. Returns how many went."""
    values = sorted(values, key=len, reverse=True)
    total = 0
    for t in turns if values else ():
        at = t.reply_gap["offset"] if t.reply_gap else 0
        head, n = without(t.text[:at], values)
        tail, m = without(t.text[at:], values)
        if n + m:
            t.text = head + tail
            if t.reply_gap:
                t.reply_gap = {**t.reply_gap, "offset": len(head)}
            total += n + m
    return total


def _first_tag(text: str) -> str | None:
    m = _LEADING_TAG_RE.match(text)
    return m.group(1).lower() if m else None


def _text_blocks(content) -> list[dict]:
    """A string body becomes one text block so both shapes flow through the
    same per-block filter (R5 — filtering is per block, never per message)."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


class _Builder:
    """Turn assembly shared by both harnesses: R4's boundary rule, the
    final-reply-per-turn pending buffer, R6's cleaning order and caps."""

    def __init__(self, harness: str, *, keep_assistant: bool, turn_cap: int, session_cap: int,
                 tail_block: int | None = None, first_cap: int = FIRST_USER_CAP_CHARS, host: str | None = None):
        self.harness = harness
        #: G228: the app that launched this session; T3 Code's envelopes are unwrapped only under it.
        self.host = host
        self.keep_assistant = keep_assistant
        self.turn_cap = turn_cap
        self.first_cap = first_cap
        self.first_user_seen = False
        self.first_request_clipped = False
        self.session_cap = session_cap
        self.tail_block = max(1, tail_block or TAIL_BLOCK_TURNS)
        self.turns: list[Turn] = []
        self.pending: list[tuple[str, str | None, str | None, str | None]] = []
        self.kept: Counter = Counter()
        self.dropped_blocks: Counter = Counter()
        self.dropped_messages: Counter = Counter()
        self.truncated_turns = 0
        #: Passwords this session handed over with a login: out of every turn, not only the one that said it (:meth:`finish`).
        self.typed: set[str] = set()
        self.scrubbed = 0
        self.session_cap_hit = False
        # G110: turns dropped by the session cap, and the latest time seen.
        self.refused_turns = 0
        self.last_seen_at: str | None = None
        # G110: kept person turns holding a line that opens like a Cicada note
        # (counted, never removed here — the person's words are kept).
        self.note_like_turns = 0
        self.gap: Gap | None = None
        # G253 (`chat_marks`): each kept person turn's origin, a mark of each typed one, and a mark of each long text
        # the agent passed to a tool. Hashed as read; the words are never held.
        from api.services import chat_marks

        self.session_name: str | None = None   # G264: set by a harness that records one
        self.salt = chat_marks._salt(create=False)   # made by the capture that writes (`transcript_capture`)
        self.prompt_sources: Counter = Counter()
        self.prompt_marks: list[str] = []
        self.sent_marks: dict[str, None] = {}
        self.sent_whole: dict[str, None] = {}
        # G118 slice 3: what began the agent turn now running, and the Cicada calls made in it.
        self.asked: tuple[Turn | None, str] = (None, "unknown")
        self.calls: list[Call] = []

    # -- counting -------------------------------------------------------------
    def count_block(self, kind: str, n: int = 1) -> None:
        self.dropped_blocks[kind or "unknown"] += n

    def count_msg(self, kind: str, n: int = 1) -> None:
        self.dropped_messages[kind] += n

    # -- turns ------------------------------------------------------------------
    def user(self, text: str, ts: str | None, origin: str | None = None) -> None:
        self.boundary()
        kept_before = len(self.turns)
        self._add("user", text, ts)
        if len(self.turns) > kept_before:
            self.asked = (self.turns[-1], origin or "typed")
            self.turns[-1].origin = origin
            from api.services import chat_marks

            if origin:
                self.prompt_sources[origin] += 1
            # A harness that records no origin (Codex, Antigravity) is marked too: the sender's transcript is the only
            # sign that an agent typed the turn (`who_typed`).
            if origin in (None, "typed") and len(self.prompt_marks) < chat_marks.PROMPT_CAP:
                if (m := chat_marks.mark(text, self.salt)) is not None:
                    self.prompt_marks.append(m)

    def unkept(self, tags: set[str]) -> None:
        """G118 slice 3: a person-role message that keeps no turn, by the harness tags it opened with: a background
        task's notice starts a turn nobody asked for, a slash command is the person asking; anything else (a reminder,
        a skill's expanded text) leaves the asker as it was."""
        if tags & COMMAND_TAGS:
            self.asked = (None, "command")
        elif tags & UNASKED_TAGS:
            self.asked = (None, "none")

    def called(self, name: str, call_id) -> None:
        """G118 slice 3: a tool call; a Cicada one with a well-formed id is remembered with what began its turn."""
        tool = cicada_tool(name)
        call = str(call_id or "")
        if tool is None or not CALL_ID_RE.match(call):
            return
        turn, by = self.asked
        self.calls.append(Call(call=call, tool=tool, turn=turn, by=by))
        if len(self.calls) > CALLS_CAP:
            del self.calls[0]

    def sent(self, tool: str, payload) -> None:
        """G253: the agent passed ``payload`` to ``tool``: keep only the marks of its long texts, newest last."""
        from api.services import chat_marks

        if self.salt is None:
            return
        for text in chat_marks.sent_texts(tool, payload):
            if (m := chat_marks.mark(text, self.salt)) is not None:
                w = chat_marks.whole(text, self.salt)
                self.sent_marks.pop(m, None)
                self.sent_whole.pop(w, None)
                self.sent_marks[m] = self.sent_whole[w] = None
        for kept in (self.sent_marks, self.sent_whole):
            while len(kept) > chat_marks.SENT_CAP:
                kept.pop(next(iter(kept)))

    def assistant_text(self, text: str, ts: str | None, model=None, effort=None) -> None:
        if text and text.strip():
            self.pending.append((text, ts, clean_model(model), clean_effort(effort)))

    def assistant_tool_call(self) -> None:
        """A tool call means everything the agent said so far this turn was
        narration on the way to the tool, not the reply (R4)."""
        self.count_block("interstitial", len(self.pending))
        self.pending = []

    def boundary(self) -> None:
        if not self.pending:
            return
        joined = "\n\n".join(p[0] for p in self.pending)
        ts = self.pending[-1][1]
        # R4B-2: the last line of the kept reply that names one — the line whose
        # `ts` the turn already takes; narration before a tool was dropped with it.
        model = next((p[2] for p in reversed(self.pending) if p[2]), None)
        effort = next((p[3] for p in reversed(self.pending) if p[3]), None)
        self.pending = []
        if not self.keep_assistant:
            self.count_msg("assistant_by_flag")
            return
        self._add("assistant", joined, ts, model=model, effort=effort)

    def _add(self, role: str, text: str, ts: str | None, *, model=None, effort=None) -> None:
        text, envelope = host_envelope(text, self.host)
        if envelope:
            # G228: a host app's replay or wrapper — counted by kind, never kept as this session's words.
            self.count_block(envelope)
            if not text.strip():
                self.count_msg(envelope)
                return
        cleaned = strip_code_fences(text)
        self.typed.update(typed_values(cleaned))
        cleaned, n = scrub_secrets(cleaned)
        self.scrubbed += n
        cleaned = cleaned.strip()
        if not cleaned:
            self.count_msg("empty")
            return
        first = role == "user" and not self.first_user_seen
        cap = self.first_cap if first else self.turn_cap
        reply_gap = None
        if len(cleaned) > cap:
            # Two newlines plus the prefix and at least one character on each side.
            if role == "assistant" and cap >= len(REPLY_GAP_LINE) + len(REPLY_TAIL_PREFIX) + 4:
                marker = "\n" + REPLY_GAP_LINE + "\n"
                kept = cap - len(marker) - len(REPLY_TAIL_PREFIX)
                head, tail = (kept + 1) // 2, kept // 2
                reply_gap = {"offset": head + 1, "omitted_chars": len(cleaned) - kept}
                cleaned = cleaned[:head] + marker + REPLY_TAIL_PREFIX + cleaned[-tail:]
            else:
                cleaned = cleaned[:cap - 1] + "…"
            if first:
                self.first_request_clipped = True
            self.truncated_turns += 1
        if role == "user":
            self.first_user_seen = True
        if ts:
            self.last_seen_at = ts
        # Every cleaned turn is held until `finish` (first person ≤16k, others ≤2k):
        # which ones the body keeps depends on the whole session (gate B2).
        self.turns.append(Turn(role=role, text=cleaned, ts=ts, model=model, effort=effort, reply_gap=reply_gap))

    def _window(self) -> None:
        """Gate B2: keep the head and the tail, drop and describe the middle."""
        turns = self.turns
        n = len(turns)
        if sum(len(t.text) for t in turns) <= self.session_cap:
            return
        num, den = HEAD_SHARE
        head_cap = self.session_cap * num // den
        tail_cap = self.session_cap - head_cap
        head = used = 0
        while head < n - 1 and used + len(turns[head].text) <= head_cap:  # the head never takes the latest turn
            used += len(turns[head].text)
            head += 1
        start = n
        used = 0
        while start > head and used + len(turns[start - 1].text) <= tail_cap:
            used += len(turns[start - 1].text)
            start -= 1
        block = self.tail_block
        start = -(-start // block) * block            # up to the next block boundary: never over the tail cap
        start = max(head + 1, min(start, n - 1))       # the latest turn is always kept; something is dropped
        middle = turns[head:start]
        stamps = [t.ts for t in middle if t.ts]
        self.gap = Gap(after=head, dropped=len(middle), first_at=stamps[0] if stamps else None,
                       last_at=stamps[-1] if stamps else None)
        self.session_cap_hit = True
        self.refused_turns = len(middle)
        self.turns = turns[:head] + turns[start:]

    def finish(self, session_id: str | None, cwd: str | None) -> Conversation:
        self.boundary()
        self.scrubbed += drop_typed(self.turns, self.typed)
        self._window()
        started_at = ended_at = None
        for t in self.turns:
            self.kept[t.role] += 1
            if t.role == "user" and _NOTE_LINE_RE.search(t.text):
                # Counted on the cleaned text of a turn that was KEPT — what the body
                # actually holds (review finding 9).
                self.note_like_turns += 1
            if t.ts:
                started_at = started_at or t.ts
                ended_at = t.ts
        self.started_at, self.ended_at = started_at, ended_at
        return Conversation(
            harness=self.harness,
            session_id=session_id,
            cwd=cwd,
            started_at=self.started_at,
            ended_at=self.ended_at,
            turns=self.turns,
            last_seen_at=self.last_seen_at,
            gap=self.gap,
            prompt_sources=dict(self.prompt_sources),
            prompt_marks=list(self.prompt_marks),
            sent_marks=list(self.sent_marks),
            sent_whole=list(self.sent_whole),
            calls=list(self.calls),
            session_name=self.session_name,
            summary={
                "kept": {"user": self.kept["user"], "assistant": self.kept["assistant"]},
                "dropped_blocks": dict(self.dropped_blocks),
                "dropped_messages": dict(self.dropped_messages),
                "truncated_turns": self.truncated_turns,
                "scrubbed": self.scrubbed,
                "session_cap_hit": self.session_cap_hit,
                "refused_turns": self.refused_turns,
                "note_like_turns": self.note_like_turns,
                "first_request_clipped": self.first_request_clipped,
            },
        )


def _parse(raw: str, b: _Builder) -> dict | None:
    try:
        obj = json.loads(raw)
    except ValueError:
        b.count_msg("bad_json")
        return None
    if not isinstance(obj, dict):
        b.count_msg("bad_json")
        return None
    return obj


# --- Claude Code -------------------------------------------------------------


def extract_claude_code(
    lines: Iterable[str],
    *,
    keep_assistant: bool = True,
    turn_cap: int | None = None,
    session_cap: int | None = None,
    tail_block: int | None = None,
    host: str | None = None,
) -> Conversation:
    """One Claude Code transcript (JSONL lines) → the ruling's conversation. ``host``: G228's launching app."""
    b = _Builder("claude-code", keep_assistant=keep_assistant, turn_cap=turn_cap or TURN_CAP_CHARS,
                 session_cap=session_cap or SESSION_CAP_CHARS,  # read per call, so a test can pin a small cap
                 tail_block=tail_block or TAIL_BLOCK_TURNS,
                 first_cap=FIRST_USER_CAP_CHARS if turn_cap is None else (turn_cap or TURN_CAP_CHARS), host=host)
    session_id: str | None = None
    cwd: str | None = None
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        if not _CLAUDE_PREFILTER.search(raw):
            if _CLAUDE_TITLE.search(raw) and isinstance(obj := _parse(raw, b), dict) and obj.get("type") == "custom-title":
                name, _ = scrub_secrets(" ".join(str(obj.get("customTitle") or "").split())[:SESSION_NAME_MAX])
                b.session_name = name or None   # a rename to nothing clears it
            b.count_msg("other_type")
            continue
        obj = _parse(raw, b)
        if obj is None:
            continue
        typ = obj.get("type")
        if typ not in ("user", "assistant"):
            b.count_msg("other_type")
            continue
        session_id = session_id or (str(obj.get("sessionId") or "") or None)
        cwd = cwd or (str(obj.get("cwd") or "") or None)
        if obj.get("isSidechain"):
            b.count_msg("sidechain")
            continue
        if obj.get("isCompactSummary"):
            b.count_msg("compact_summary")
            continue
        msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
        blocks = _text_blocks(msg.get("content"))
        ts = str(obj.get("timestamp") or "") or None

        if typ == "user":
            kinds = Counter(str(bk.get("type") or "") for bk in blocks)
            if kinds.get("tool_result"):
                # Tool output wearing the user role: dropped, and NOT a
                # boundary (R4) — the agent's turn is still in progress.
                b.count_block("tool_result", kinds["tool_result"])
                continue
            b.boundary()
            if obj.get("isMeta"):
                b.count_msg("meta")
                continue
            for k, n in kinds.items():
                if k != "text":
                    b.count_block(k, n)
            kept: list[str] = []
            tagged = 0
            tags: set[str] = set()
            for bk in blocks:
                if bk.get("type") != "text":
                    continue
                text = _SYSTEM_REMINDER_RE.sub("", str(bk.get("text") or ""))
                if (tag := _first_tag(text)) in CLAUDE_HARNESS_TAGS:
                    tagged += 1
                    tags.add(tag)
                    continue
                if text.strip():
                    kept.append(text)
            if not kept:
                b.count_msg("harness_tag" if tagged else "empty")
                b.unkept(tags)
                continue
            from api.services import chat_marks

            b.user("\n".join(kept), ts, origin=chat_marks.origin_of(obj))
        else:
            if obj.get("isApiErrorMessage"):
                b.count_msg("api_error")
                continue
            # Round 4 D1 (C1): exactly two keys of an agent line — `message.model`
            # and the top-level `effort` (a `{level}` object is read the same way).
            # Thinking, usage and every other key stay unread (G105).
            model = msg.get("model")
            effort = obj.get("effort")
            if isinstance(effort, dict):
                effort = effort.get("level")
            for bk in blocks:
                k = str(bk.get("type") or "")
                if k == "text":
                    b.assistant_text(str(bk.get("text") or ""), ts, model, effort)
                elif k == "tool_use":
                    b.count_block("tool_use")
                    # G253 (ruling 92): what the agent passed on, hashed at once (`chat_marks`); never kept as words.
                    b.sent(str(bk.get("name") or ""), bk.get("input"))
                    b.called(str(bk.get("name") or ""), bk.get("id"))
                    b.assistant_tool_call()
                elif k in ("thinking", "redacted_thinking"):
                    b.count_block("thinking")
                else:
                    b.count_block(k)
    return b.finish(session_id, cwd)


# --- Codex ---------------------------------------------------------------------


def extract_codex(
    lines: Iterable[str],
    *,
    keep_assistant: bool = True,
    turn_cap: int | None = None,
    session_cap: int | None = None,
    tail_block: int | None = None,
    host: str | None = None,
) -> Conversation:
    """One Codex rollout (JSONL lines) → the same conversation shape.

    Only ``response_item`` lines carry turns; ``event_msg`` ``user_message`` /
    ``agent_message`` lines duplicate them and are counted as ``other_type``.
    ``function_call`` is Codex's ``tool_use`` (resets the pending reply);
    ``function_call_output`` its ``tool_result``; ``reasoning`` its thinking.
    """
    b = _Builder("codex", keep_assistant=keep_assistant, turn_cap=turn_cap or TURN_CAP_CHARS,
                 session_cap=session_cap or SESSION_CAP_CHARS,  # read per call, so a test can pin a small cap
                 tail_block=tail_block or TAIL_BLOCK_TURNS,
                 first_cap=FIRST_USER_CAP_CHARS if turn_cap is None else (turn_cap or TURN_CAP_CHARS), host=host)
    session_id: str | None = None
    cwd: str | None = None
    ctx_model = ctx_effort = None
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        obj = _parse(raw, b)
        if obj is None:
            continue
        typ = obj.get("type")
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        ts = str(obj.get("timestamp") or "") or None
        if typ == "session_meta":
            session_id = session_id or (str(payload.get("id") or "") or None)
            cwd = cwd or (str(payload.get("cwd") or "") or None)
            continue
        if typ == "turn_context":
            # Round 4 D1 (C1): the model and reasoning effort for the agent turns
            # that follow, until the next turn_context — these two payload keys
            # only; instructions, policies and summaries are never read. Counted
            # as before, so the ledger's counts do not move.
            ctx_model, ctx_effort = payload.get("model"), payload.get("effort")
            b.count_msg("other_type")
            continue
        if typ != "response_item":
            b.count_msg("other_type")
            continue
        ptype = str(payload.get("type") or "")
        if ptype == "message":
            role = str(payload.get("role") or "")
            texts = [
                str(bk.get("text") or "")
                for bk in (payload.get("content") or [])
                if isinstance(bk, dict) and bk.get("type") in ("input_text", "output_text")
            ]
            if role == "user":
                b.boundary()
                kept = [t for t in texts
                        if _first_tag(t) not in CODEX_HARNESS_TAGS and t.strip()]
                if not kept:
                    b.count_msg("harness_tag" if texts else "empty")
                    continue
                b.user("\n".join(kept), ts)
            elif role == "assistant":
                b.assistant_text("\n".join(texts), ts, ctx_model, ctx_effort)
            else:
                b.count_msg("developer")
        elif ptype == "function_call":
            b.count_block("function_call")
            b.assistant_tool_call()
        elif ptype == "function_call_output":
            b.count_block("function_call_output")
        elif ptype == "reasoning":
            b.count_block("reasoning")
        else:
            b.count_block(ptype)
    return b.finish(session_id, cwd)


# --- Antigravity ---------------------------------------------------------------

#: The person's words inside an Antigravity ``USER_INPUT`` step: the agent wraps them in ``<USER_REQUEST>`` and adds
#: its own blocks after (the local time, a settings change) — verified on agy 1.5.18, 2026-11-30.
_AGY_REQUEST_RE = re.compile(r"<USER_REQUEST>\n?(.*?)\n?</USER_REQUEST>", re.DOTALL)
#: Steps that are the agent talking to itself or the harness talking to the model, never a turn and never a tool call:
#: a hook's injected note (``SYSTEM_MESSAGE``, so Cicada's own note is never captured back, G110 gate C) among them.
AGY_HARNESS_STEPS = frozenset({
    "SYSTEM_MESSAGE", "EPHEMERAL_MESSAGE", "CONVERSATION_HISTORY", "CHECKPOINT", "KI_INSERTION", "DIRECTORY_RULES",
    "KNOWLEDGE_ARTIFACTS", "RETRIEVE_MEMORY", "MEMORY", "ERROR_MESSAGE", "TASK_BOUNDARY", "DUMMY",
})


def _agy_request(content: str) -> str | None:
    """What the person typed, from one ``USER_INPUT`` step: the ``<USER_REQUEST>`` blocks, joined. A step without one
    is kept whole only when it opens with no tag at all (an older shape); one that opens with another tag is the
    harness's, never the person's (losing a harness block is fine, inventing a person's words is not)."""
    found = [m.strip() for m in _AGY_REQUEST_RE.findall(content)]
    if found:
        return "\n\n".join(t for t in found if t)
    return content if _first_tag(content) is None else None


def extract_antigravity(
    lines: Iterable[str],
    *,
    keep_assistant: bool = True,
    turn_cap: int | None = None,
    session_cap: int | None = None,
    tail_block: int | None = None,
    host: str | None = None,
) -> Conversation:
    """One Antigravity conversation log (``brain/<id>/.system_generated/logs/transcript*.jsonl``, one step a line) →
    the same conversation shape.

    A step is ``{step_index, source, type, status, created_at, content}``, plus ``model`` and token counts on a model
    step. ``USER_INPUT`` from ``USER_EXPLICIT`` is the person (its ``<USER_REQUEST>`` only); ``PLANNER_RESPONSE`` from
    ``MODEL`` is the agent speaking, narration when it carries ``tool_calls``; every other step type the agent takes is a tool call (a command, a file view or
    edit, a browser step, a sub-agent), which makes what it said before it narration (R4). The harness's own steps
    (:data:`AGY_HARNESS_STEPS`) are counted and never a boundary. A ``USER_INPUT`` from any other source — a hook's
    injected user message — is not the person speaking and is counted as a harness step."""
    b = _Builder("antigravity", keep_assistant=keep_assistant, turn_cap=turn_cap or TURN_CAP_CHARS,
                 session_cap=session_cap or SESSION_CAP_CHARS,  # read per call, so a test can pin a small cap
                 tail_block=tail_block or TAIL_BLOCK_TURNS,
                 first_cap=FIRST_USER_CAP_CHARS if turn_cap is None else (turn_cap or TURN_CAP_CHARS), host=host)
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        obj = _parse(raw, b)
        if obj is None:
            continue
        typ = str(obj.get("type") or "")
        source = str(obj.get("source") or "")
        content = obj.get("content") if isinstance(obj.get("content"), str) else ""
        ts = str(obj.get("created_at") or "") or None
        if typ == "USER_INPUT":
            if source != "USER_EXPLICIT":
                b.count_msg("harness_step")
                continue
            text = _agy_request(content)
            if not text or not text.strip():
                b.count_msg("harness_tag" if content.strip() else "empty")
                continue
            b.user(text, ts)
        elif typ == "PLANNER_RESPONSE":
            b.assistant_text(content, ts, obj.get("model"))
            calls = obj.get("tool_calls")
            if isinstance(calls, list) and calls:
                # A reply that calls a tool is narration on the way to it (its result follows as its own step).
                b.count_block("tool_call", len(calls))
                b.assistant_tool_call()
        elif typ in AGY_HARNESS_STEPS:
            b.count_msg("harness_step")
        else:
            b.count_block(typ.lower() or "unknown")
            b.assistant_tool_call()
    return b.finish(None, None)


def clean_turn(role: str, text: str, *, first: bool, ts: str | None = None,
               model: str | None = None, host: str | None = None) -> tuple[Turn | None, dict]:
    """One turn through the SAME cleaning a transcript turn gets — code fences
    stripped, secrets scrubbed, the first person message capped at 16k and every
    other turn at 2k (a reply as head + recorded gap + tail) — for a harness
    whose hook posts each turn's text instead of a transcript path
    (``turn_capture``: Cursor, Gemini CLI). ``first`` says whether this is the
    session's first person turn. Returns the turn (``None`` when nothing is left
    after cleaning) and the counts the ledger reads."""
    b = _Builder("posted", keep_assistant=True, turn_cap=TURN_CAP_CHARS, session_cap=SESSION_CAP_CHARS, host=host)
    b.first_user_seen = not first
    b._add(role, text, ts, model=clean_model(model) if role == "assistant" else None)
    counts = {"scrubbed": b.scrubbed, "truncated_turns": b.truncated_turns,
              "first_request_clipped": b.first_request_clipped}
    return (b.turns[0] if b.turns else None), counts


def window(turns: list[Turn], gap: Gap | None, *, session_cap: int | None = None,
           tail_block: int = TAIL_BLOCK_TURNS) -> tuple[list[Turn], Gap | None]:
    """Gate B2 for a session held turn by turn (``turn_capture``), where the
    dropped middle is gone and cannot be re-read. Without a gap this is
    :meth:`_Builder._window` exactly. With one, the head is fixed — its offsets
    never move, the property B2 exists for — and the tail sheds its oldest turns
    a block at a time into the gap until it fits the tail share, never the
    latest turn."""
    session_cap = session_cap or SESSION_CAP_CHARS   # read per call, like the extractors
    if gap is None:
        b = _Builder("posted", keep_assistant=True, turn_cap=TURN_CAP_CHARS, session_cap=session_cap,
                     tail_block=tail_block)
        b.turns = list(turns)
        b._window()
        return b.turns, b.gap
    head, tail = list(turns[:gap.after]), list(turns[gap.after:])
    num, den = HEAD_SHARE
    tail_cap = session_cap - session_cap * num // den
    dropped: list[Turn] = []
    while len(tail) > 1 and sum(len(t.text) for t in tail) > tail_cap:
        k = min(max(1, tail_block), len(tail) - 1)
        dropped.extend(tail[:k])
        tail = tail[k:]
    if not dropped:
        return head + tail, gap
    stamps = [t.ts for t in dropped if t.ts]
    return head + tail, Gap(after=gap.after, dropped=gap.dropped + len(dropped),
                            first_at=gap.first_at or (stamps[0] if stamps else None),
                            last_at=stamps[-1] if stamps else gap.last_at)


def extract(harness: str, lines: Iterable[str], **kw) -> Conversation:
    if harness == "claude-code":
        return extract_claude_code(lines, **kw)
    if harness == "codex":
        return extract_codex(lines, **kw)
    if harness == "antigravity":
        return extract_antigravity(lines, **kw)
    raise ValueError(f"unknown harness {harness!r} (known: {', '.join(HARNESSES)})")

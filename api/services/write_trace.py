"""G118 slice 3: trigger traces. Which turn of the conversation made an agent write.

Owner 2026-09-02: "also the user's prompts that made the model act like this, like traces." An agent's write already
names who wrote it (harness, model, session: `Cicada-Author`, `Cicada-Session`, a claim's `origin` and `session_id`).
This module adds the moment: the person turn that began the agent turn the write was made in, or the fact that no one
asked.

Three pieces, each an id or an offset, never a copy of the words:

* **The call id, at the seam.** A harness names each tool call; Claude Code sends that name to the MCP server as
  ``_meta["claudecode/toolUseId"]`` (``toolu_…``, verified on 2.1.337). The door that runs the call (the stdio server,
  the remote runtime, the HTTP tool door) holds it in :data:`_CALL` for the call (:func:`calling`); every write the
  call makes stamps it where its other provenance already lives: a claim's ``call`` (beside ``recorded_ts``), the
  ``Cicada-Call:`` trailer of the write's commit, a saved episode's ``call`` key.
* **The turn, at capture.** The Stop hook's capture already reads the transcript (the only reader of it); the same
  read records each Cicada tool call's id with what began its turn (``transcript_extract.Call``) as the session
  episode's ``agent_calls``: ``[{call, tool, by, at?}]``, ``at`` the offset of that person turn's line in the body.
* **The join, at read** (:func:`resolve`): call id + session → that session's capture episode → ``agent_calls`` →
  a span over the person's own words in the body, judged like every other span (``evidence.user_span``).

Why the call id and not the clock: `turn_authorship` joins a claim's ``recorded_ts`` to "the last person turn at or
before it". That guess cannot see a turn nobody asked for (a background task's notice opens a turn and is never kept,
so the clock lands on an older prompt), it has nothing for writes that carry no ``recorded_ts`` (a page edit, a
backlog item, a save), and past the 500-stamp sidecar it gives up. The call id names the one turn; when it is missing
the trace says so rather than guess (a guess in provenance is worse than a blank, D1).

Rails: capture by hook (the turn comes from the capture's own read, never from the agent saying so); never a
transcript outside the capture path (this module reads bank files only); spans, never fuzzy; telemetry ids and enums
only (a call id is an id; ``by`` and ``status`` are enums).
"""

from __future__ import annotations

import contextvars
import re
from contextlib import contextmanager
from dataclasses import dataclass

from api.services import who_typed

#: The keys a harness's tool-call ``_meta`` names its own call id under. Claude Code's is the one verified.
META_KEYS = ("claudecode/toolUseId",)
#: One shape for a call id, the capture's own (`transcript_extract.CALL_ID_RE`): letters, digits, ``_`` and ``-``.
CALL_ID_RE = re.compile(r"\A[A-Za-z0-9_-]{8,80}\Z")

#: Who began the agent turn a call was made in (`transcript_extract.Call.by`): the person typed it (or ran a command),
#: a script or another agent sent it, or nothing asked (a background task's notice).
ASKED_BY_PERSON = frozenset({"typed", "command"})
ASKED_BY_AGENT = frozenset({"headless", "peer"})

_CALL: contextvars.ContextVar[str | None] = contextvars.ContextVar("cicada_write_call", default=None)


def call_id_from_meta(meta) -> str | None:
    """The harness's id for this tool call, from a ``tools/call`` request's ``_meta``; None when it sent none."""
    if not isinstance(meta, dict):
        return None
    for key in META_KEYS:
        value = meta.get(key)
        if isinstance(value, str) and CALL_ID_RE.match(value):
            return value
    return None


def clean_call(value) -> str | None:
    """A call id as stored, or None for anything that is not one."""
    return value if isinstance(value, str) and CALL_ID_RE.match(value) else None


@contextmanager
def calling(call_id: str | None):
    """Around one tool call at a door: every write it makes reads this call id (:func:`current`)."""
    token = _CALL.set(clean_call(call_id))
    try:
        yield
    finally:
        _CALL.reset(token)


def current() -> str | None:
    """The call id of the tool call running now, or None (Sleep, the app, a call whose harness sent none)."""
    return _CALL.get()


def call_for(recorded_ts) -> str | None:
    """What a claim built by an agent's call stores as ``call``: the running call's id, only beside a seam-stamped
    ``recorded_ts`` (`mcp_tools._now_ts`), so a claim an in-process writer builds is never stamped."""
    return current() if (recorded_ts or "").strip() else None


# --- the join ------------------------------------------------------------------------------------------------------

#: How a trace resolved. ``asked``: the person began the turn, and ``span`` (when the body keeps that turn) is their
#: words. ``agent``: a script or another agent began it. ``unasked``: nothing asked (a background task's notice).
#: ``pending``: the call is recorded, its session's capture has not landed it yet (a Stop comes after the call).
#: ``untraced``: the write named no call (written before slice 3, by a harness that sends no id, or by Sleep).
STATUSES = ("asked", "agent", "unasked", "pending", "untraced")


@dataclass(frozen=True)
class Trace:
    status: str
    call: str | None = None
    tool: str | None = None
    by: str | None = None
    episode: str | None = None
    start: int | None = None
    end: int | None = None
    #: Ruling 106: who began the turn when it was not the person, by name: "another Claude Code session" (a peer
    #: prompt, which only the same harness sends), "a script" (headless), else "an unknown agent". None otherwise.
    asker: str | None = None


UNTRACED = Trace(status="untraced")


def asker_words(by: str | None, harness: str | None) -> str:
    """Ruling 106: who began an ``agent`` turn, in words. A peer prompt comes from another session of the same harness
    (Claude Code's own messaging); a headless one from a script; nothing else is known, and the words say so."""
    from api.services import agent_name

    if by == "headless":
        return "a script"
    if by == "peer" and agent_name.known(harness):
        return f"another {agent_name.label(harness)} session"
    return agent_name.UNKNOWN


def _entry(fm: dict | None, call: str) -> dict | None:
    for e in (fm or {}).get("agent_calls") or []:
        if isinstance(e, dict) and e.get("call") == call:
            return e
    return None


def _status(by: str | None) -> str:
    if by in ASKED_BY_PERSON:
        return "asked"
    if by in ASKED_BY_AGENT:
        return "agent"
    if by == "none":
        return "unasked"
    return "pending"


def resolve(join, session_ids, call: str | None) -> Trace:
    """The trace of one write, from its call id and the sessions that may hold it (a claim's ``all_session_ids``, a
    commit's ``Cicada-Session`` trailers). ``join`` is the request's `turn_authorship.TurnAuthorship`: its session →
    capture-episode index, cached frontmatter and bodies, so a page of claims reads each episode once. Engine-free."""
    call = clean_call(call)
    if call is None:
        return UNTRACED
    for sid in [s for s in (session_ids or []) if isinstance(s, str) and s]:
        episode = join.capture_of(sid)
        if episode is None:
            continue
        entry = _entry(join.frontmatter(episode), call)
        if entry is None:
            continue
        by = str(entry.get("by") or "") or None
        status = _status(by)
        if status == "asked" and entry.get("at") in who_typed.stored(join.frontmatter(episode)):
            status, by = "agent", "agent"   # recorded as typed, but another agent typed it (`who_typed`)
        tool = str(entry.get("tool") or "") or None
        span = span_at(join.body(episode), entry.get("at")) if status in ("asked", "agent") else None
        start, end = span if span is not None else (None, None)
        asker = asker_words(by, (join.frontmatter(episode) or {}).get("harness")) if status == "agent" else None
        return Trace(status=status, call=call, tool=tool, by=by, episode=episode, start=start, end=end, asker=asker)
    return Trace(status="pending", call=call)


def span_at(body: str | None, at) -> tuple[int, int] | None:
    """The person's words of the turn whose ``user:`` line starts at ``at``: ``(start, end)`` past the role marker, to
    the line's end. None when the line there is not a person's turn (the body moved since): never a guess."""
    marker = "user: "
    if body is None or not isinstance(at, int) or isinstance(at, bool) or at < 0:
        return None
    if (at and body[at - 1] != "\n") or not body.startswith(marker, at):
        return None
    start = at + len(marker)
    end = body.find("\n", start)
    end = len(body) if end < 0 else end
    return (start, end) if end > start else None


def trace_dict(trace: Trace) -> dict | None:
    """The wire shape (``TraceModel``), or None for an untraced write so the payload carries nothing new."""
    if trace.status == "untraced":
        return None
    out = {"status": trace.status, "call": trace.call}
    for key in ("tool", "by", "episode", "start", "end", "asker"):
        if getattr(trace, key) is not None:
            out[key] = getattr(trace, key)
    return out

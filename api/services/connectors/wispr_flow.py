"""Wispr Flow's Notetaker — the person's recorded meetings, Wispr Flow's notes and summary on them and their
transcripts, read through a sign-in (2026-12-01). Meetings only: never a dictation, never a Scratchpad note.

Not ``api.services.wispr_flow`` (the app's reader of Wispr Flow's local database, off the offer since 2026-11-04):
this source reads no file on this Mac. It is built like Granola and Circleback: ``tier2`` the capture path,
``wispr_flow_mcp`` the sign-in and the read-only session on Wispr Flow's hosted MCP server, ``hosted_meetings`` the one
shape every recorder's meeting takes.

**Written from Wispr Flow's tool descriptions, with no real sign-in tested.** Every read starts with the server's own
``tools/list``; a reply this module cannot read is never guessed at.

**What is read.** ``search_meetings`` with no query, newest first by ``next_cursor``: all history on the first walk,
then meetings that started since the last complete walk began, minus :data:`REREAD_DAYS`. Each meeting with
``get_meeting`` and ``view_transcript``, page by page (a truncated range names the ``start_char`` to continue from).
**One episode per meeting**, keyed ``wispr-flow:<meeting id>``, dated by its start (UTC, as Wispr Flow gives it).

**Whose words — G95.** Wispr Flow's summary and its notes are its model's ("the notes are an auto-generated summary"):
one ``assistant:`` turn, every line quoted. Each transcript line is its speaker's; only a line Wispr Flow itself labels
``You``/``Me`` is the person's (ruling 52a). Attendees come without addresses.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services.connectors import base, hosted_meetings as hm, tier2, wispr_flow_mcp

CHANNEL_ID = "wispr-flow-api"
LABEL = "Wispr Flow"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "meeting"
TIER = tier2.TIER
ORIGIN = "wispr-flow-api"
SOURCE_PREFIX = "wispr-flow:"
#: Not the local reader's ``wispr-flow`` writer: a different source with its own rules.
SCRUB_WRITER = "wispr-flow-api"
RECORDER = "wispr-flow"
FORMAT = "wispr-flow-api"
TOKEN_ENV = wispr_flow_mcp.TOKEN_ENV
#: No field: Wispr Flow is connected by signing in, never by a pasted key (owner 2026-11-05).
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = wispr_flow_mcp.SECRET_NAMES
#: Only the MCP endpoint is ever a request's target (`tier2.Client` refuses any other URL).
API_BASE = wispr_flow_mcp.MCP_URL
TOKEN_HELP = None
READS = "Read-only. Signs in as you: your Notetaker meetings, their notes and transcripts. Never your dictation."
REFUSED_WORDS = "Wispr Flow signed Cicada out. Connect Wispr Flow again in Sources → Wispr Flow."
ACCOUNT_WORDS = ("Wispr Flow's notes and summary are kept as its own; only lines it marks as yours count as your "
                 "words.")

PAGE = 50
MAX_MEETINGS_PER_SYNC = 30
MAX_LIST_PAGES = 4
MAX_TRANSCRIPT_PAGES = 6
REREAD_DAYS = 3
#: The continuation marker a truncated range ends with names the next ``start_char``.
_CONTINUE = re.compile(r"start_char\W{0,6}(\d+)")

app_available = wispr_flow_mcp.app_available
authorize_url = wispr_flow_mcp.authorize_url
exchange_code = wispr_flow_mcp.exchange_code
how = wispr_flow_mcp.how
needs_reconnect = wispr_flow_mcp.needs_reconnect
revoke = wispr_flow_mcp.revoke
prepare = wispr_flow_mcp.prepare


def _self():
    return sys.modules[__name__]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


def is_connected() -> bool:
    return tier2.is_connected(_self()) and not wispr_flow_mcp.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    tier2.forget(_self())


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Wispr Flow connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- reading a reply -----------------------------------------------------------------------------------------------


def row_id(row: dict) -> str:
    return str(hm.first(row, "id", "meeting_id", "meetingId") or "").strip()


def listing(data: dict) -> tuple[list[dict], str | None] | None:
    """A ``search_meetings`` page as ``(rows, next_cursor)``, or ``None`` when the reply is not a listing."""
    rows = next((data[k] for k in ("meetings", "results", "items") if isinstance(data.get(k), list)), None)
    if rows is None:
        return None
    cursor = data.get("next_cursor") if data.get("has_more") is not False else None
    return [r for r in rows if isinstance(r, dict) and row_id(r)], (str(cursor) if cursor else None)


def _range(value) -> tuple[str, int | None]:
    """A bounded range (``transcript`` / ``content``) as ``(text, next start_char)``: a dict's ``text`` and
    ``next_start_char``, or text whose trailing marker names where to continue (the marker itself is dropped)."""
    if isinstance(value, dict):
        nxt = hm.first(value, "next_start_char", "next_offset", "continuation_offset")
        text = str(hm.first(value, "text", "content", "transcript") or "")
        more = value.get("truncated") is not False
        return text, int(nxt) if more and isinstance(nxt, (int, float)) and not isinstance(nxt, bool) else None
    if not isinstance(value, str):
        return "", None
    rows = value.rstrip().split("\n")
    if rows and (m := _CONTINUE.search(rows[-1])) and ("truncat" in rows[-1].lower() or "continu" in rows[-1].lower()):
        return "\n".join(rows[:-1]), int(m[1])
    return value, None


def meeting_of(data: dict) -> tuple[hm.Meeting, str] | None:
    """A ``get_meeting`` reply as ``(Meeting without lines, first transcript range)``, or ``None`` when it is not one."""
    row = data.get("meeting") if isinstance(data.get("meeting"), dict) else data
    if not row_id(row) and not row.get("title"):
        return None
    summary = row.get("summary") if isinstance(row.get("summary"), str) else ""
    notes, _ = _range(row.get("content"))
    parts = [p for p in (summary.strip(), f"Notes\n{notes.strip()}" if notes.strip() else "") if p]
    meeting = hm.Meeting(id=row_id(row), title=str(row.get("title") or ""),
                         start=hm.when(hm.first(row, "start_time", "startTime", "started_at", "start", "created_at")),
                         attendees=hm.names(hm.first(row, "attendees", "participants")),
                         summary="\n\n".join(parts))
    raw = row.get("transcript")
    return meeting, raw if raw is not None else ""


# --- the walk ------------------------------------------------------------------------------------------------------


async def _read_meeting(session: wispr_flow_mcp.Session, mid: str) -> hm.Meeting | None:
    """One meeting whole: its first range, then the transcript page by page. ``None``: a reply this module cannot
    read."""
    got = meeting_of(await session.call("get_meeting", {"meeting_id": mid, "view_transcript": {}}))
    if got is None:
        return None
    meeting, raw = got
    meeting.id = meeting.id or mid
    text, nxt = _range(raw)
    for _ in range(MAX_TRANSCRIPT_PAGES - 1):
        if nxt is None:
            break
        more = meeting_of(await session.call("get_meeting", {"meeting_id": mid, "view_transcript": {"start_char": nxt}}))
        if more is None:
            return None
        page, after = _range(more[1])
        text += page
        nxt = after if after is not None and after > nxt else None
    lines = hm.text_lines(text)
    if lines is None:
        return None
    meeting.lines = lines
    return meeting


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    """The person's meetings since the last complete walk, a page at a time, each read whole as it comes."""
    session = wispr_flow_mcp.Session(client)
    await session.require_tools()
    high_water = cursor.get("high_water")
    walk = dict(cursor.get("walk") or {})       # {"since", "cursor", "skip", "started", "failed"}
    if walk:
        since = walk.get("since")
    elif high_water and hm.when(high_water):
        since = (hm.when(high_water) - timedelta(days=REREAD_DAYS)).isoformat().replace("+00:00", "Z")
    else:
        since = None
    page_cursor = walk.get("cursor")
    skip = int(walk.get("skip") or 0)
    walk_started = walk.get("started") or datetime.now(timezone.utc).isoformat()
    batch = tier2.Batch()
    unreadable = read = pages = parsed = 0
    finished = stopped = False
    while not stopped and pages < MAX_LIST_PAGES and read < MAX_MEETINGS_PER_SYNC:
        args: dict = {"limit": PAGE}
        if since:
            args["since"] = since
        if page_cursor:
            args["cursor"] = page_cursor
        try:
            page = listing(await session.call("search_meetings", args))
        except wispr_flow_mcp.RequestLimit:
            break
        pages += 1
        if page is None:
            raise wispr_flow_mcp.ProviderChanged(LABEL)
        rows, next_cursor = page
        while skip < len(rows):
            if read >= MAX_MEETINGS_PER_SYNC:
                stopped = True
                break
            row = rows[skip]
            try:
                meeting = await _read_meeting(session, row_id(row))
            except (tier2.Refused, wispr_flow_mcp.WriteToolRefused):
                raise
            except wispr_flow_mcp.RequestLimit:
                stopped = True
                break
            except base.ConnectorError:
                meeting = None
            skip += 1
            read += 1
            if meeting is None:
                unreadable += 1
                continue
            parsed += 1
            meeting.title = meeting.title or str(row.get("title") or "")
            meeting.start = meeting.start or hm.when(hm.first(row, "start_time", "startTime", "start", "created_at"))
            draft = hm.draft(_self(), meeting)
            if draft is None:
                continue                    # nothing written yet: seen again inside the re-read window
            batch.drafts.append(draft)
            batch.replaced.append(draft.source_id)
            batch.seen += 1
        if stopped or skip < len(rows):
            break
        skip = 0
        page_cursor = next_cursor
        if not next_cursor:
            finished = True
            break
    if unreadable and not parsed and read and not batch.drafts:
        raise wispr_flow_mcp.ProviderChanged(LABEL)
    failed = bool(walk.get("failed")) or unreadable > 0
    if finished:
        batch.cursor = {"high_water": high_water if failed else walk_started}
    else:
        batch.cursor = {"high_water": high_water, "walk": {"since": since, "cursor": page_cursor, "skip": skip,
                                                          "started": walk_started, "failed": failed}}
    words = []
    if not finished:
        words.append(f"Reading your Wispr Flow meetings: {batch.seen} this time; the next sync carries on.")
    elif not batch.seen and not high_water:
        words.append("Wispr Flow listed no meetings of yours.")
    if batch.drafts:
        words.append(ACCOUNT_WORDS)
    if unreadable:
        words.append(f"{unreadable} meeting(s) could not be read; the next sync tries again.")
    batch.words = " ".join(words) or None
    return batch


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "fetch", "listing", "meeting_of", "sync"]

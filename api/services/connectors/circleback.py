"""Circleback — the person's own meetings, Circleback's notes on them and their transcripts, read through a sign-in
(2026-12-01).

Built like Granola and Fireflies: ``tier2`` is the capture path, ``circleback_mcp`` the browser sign-in (Circleback's
read-only ``user`` scope) and the read-only session on Circleback's hosted MCP server, and ``hosted_meetings`` the one
shape every recorder's meeting takes. Nothing is pasted and nothing is ever written to Circleback.

**Written from Circleback's tool descriptions, with no real sign-in tested.** Every read starts with the server's own
``tools/list`` and refuses in words when a tool or argument is gone; a reply this module cannot read is never guessed
at (the meeting is skipped and said; a sync in which nothing reads stops with the "changed how it answers" sentence).

**What is read.** ``SearchMeetings`` with no search term, 20 a page by ``pageIndex``: all history on the first walk,
then from the last complete walk's day minus :data:`REREAD_DAYS`, so notes Circleback finished later are seen. A walk
holds its ``endDate`` (the day it started) for every page, as Circleback asks, so a meeting recorded mid-walk never
shifts a page; it is read by the next walk. Each page is read whole: ``ReadMeetings`` (notes, attendees, action
items) and ``GetTranscriptsForMeetings``. **One episode per meeting**, keyed ``circleback:<meeting id>``, dated by its
creation.

**Whose words — G95.** Circleback's notes and action items are its model's: one ``assistant:`` turn, every line quoted.
Each transcript line is its speaker's (``speaker:<name>``); Circleback names speakers, so no line is the person's own
unless Circleback itself labels it ``You``/``Me`` (ruling 52a). Attendees are kept by name, never an address.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

from api.services.connectors import base, circleback_mcp, hosted_meetings as hm, tier2

CHANNEL_ID = "circleback-api"
LABEL = "Circleback"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "meeting"
TIER = tier2.TIER
ORIGIN = "circleback-api"
SOURCE_PREFIX = "circleback:"
SCRUB_WRITER = "circleback"
RECORDER = "circleback"
FORMAT = "circleback-api"
TOKEN_ENV = circleback_mcp.TOKEN_ENV
#: No field: Circleback is connected by signing in, never by a pasted key (owner 2026-11-05).
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = circleback_mcp.SECRET_NAMES
#: Only the MCP endpoint is ever a request's target (`tier2.Client` refuses any other URL).
API_BASE = circleback_mcp.MCP_URL
TOKEN_HELP = None
READS = "Read-only. Signs in as you: your meetings, Circleback's notes on them and their transcripts."
REFUSED_WORDS = "Circleback signed Cicada out. Connect Circleback again in Sources → Circleback."
ACCOUNT_WORDS = ("Circleback names each speaker; none of those lines is kept as your own words, and its notes are "
                 "Circleback's own.")

PAGE = 20
TRANSCRIPT_BATCH = 5
MAX_LIST_PAGES = 2
REREAD_DAYS = 3
#: Every call says why it reads (Circleback's ``intent``): no names, no meeting content, no ids.
INTENT = "Keep the person's own meetings in their personal memory."

app_available = circleback_mcp.app_available
authorize_url = circleback_mcp.authorize_url
exchange_code = circleback_mcp.exchange_code
how = circleback_mcp.how
needs_reconnect = circleback_mcp.needs_reconnect
revoke = circleback_mcp.revoke
prepare = circleback_mcp.prepare


def _self():
    return sys.modules[__name__]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


def is_connected() -> bool:
    return tier2.is_connected(_self()) and not circleback_mcp.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    tier2.forget(_self())


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Circleback connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- reading a reply -----------------------------------------------------------------------------------------------


def _rows(data: dict) -> list[dict] | None:
    for key in ("results", "meetings", "items", "data", "transcripts"):
        value = data.get(key)
        if isinstance(value, dict):
            value = value.get("meetings") or value.get("results")
        if isinstance(value, list):
            return [r for r in value if isinstance(r, dict)]
    return None


def row_id(row: dict) -> str:
    return str(hm.first(row, "id", "meetingId", "meeting_id") or "").strip()


def summary_of(row: dict) -> str:
    """Circleback's notes and action items as plain text ('' when it has none)."""
    parts = []
    notes = hm.first(row, "notes", "summary", "markdown")
    if isinstance(notes, str) and notes.strip():
        parts.append(notes.strip())
    items = hm.listed(hm.first(row, "actionItems", "action_items"))
    if items:
        parts.append("Action items\n" + "\n".join(f"- {i}" for i in items))
    return "\n\n".join(parts)


def meeting_of(row: dict) -> hm.Meeting:
    return hm.Meeting(id=row_id(row), title=str(hm.first(row, "name", "title") or ""),
                      start=hm.when(hm.first(row, "createdAt", "created_at", "startTime", "date")),
                      attendees=hm.names(hm.first(row, "attendees", "participants")), summary=summary_of(row))


def transcripts_of(data: dict) -> dict[str, list | None] | None:
    """``GetTranscriptsForMeetings`` as ``{meeting id: lines}`` (a meeting with no transcript yet is ``[]``), or ``None``
    when the reply is not one."""
    rows = _rows(data)
    if rows is None:
        return None
    out: dict[str, list] = {}
    for row in rows:
        mid = row_id(row)
        raw = hm.first(row, "transcript", "segments")
        if not mid:
            continue
        if raw is None:
            out[mid] = []
            continue
        # ``None``: a transcript this module cannot read — that meeting is unreadable, never kept as notes alone
        out[mid] = hm.text_lines(raw) if isinstance(raw, str) else hm.segment_lines(raw)
    return out


# --- the walk ------------------------------------------------------------------------------------------------------


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    """The person's meetings a page at a time, each page read whole. A sync that reaches its budget keeps its page; a
    meeting that could not be read holds the high-water mark back so the next walk reads it again."""
    session = circleback_mcp.Session(client)
    await session.require_tools()
    high_water = cursor.get("high_water")            # the day the last complete walk started (yyyy-MM-dd)
    walk = dict(cursor.get("walk") or {})           # {"since", "until", "page", "failed"}
    if walk:
        since, until, page = walk.get("since"), walk["until"], int(walk.get("page") or 0)
    else:
        since = ((date.fromisoformat(high_water) - timedelta(days=REREAD_DAYS)).isoformat()
                 if high_water else None)
        until, page = date.today().isoformat(), 0
    batch = tier2.Batch()
    unreadable = read = parsed = pages = 0
    finished = False
    while pages < MAX_LIST_PAGES:
        args = {"intent": INTENT, "pageIndex": page, "endDate": until}
        if since:
            args["startDate"] = since
        try:
            listed = _rows(await session.call("SearchMeetings", args))
        except circleback_mcp.RequestLimit:
            break
        pages += 1
        if listed is None or (listed and not any(row_id(r) for r in listed)):
            raise circleback_mcp.ProviderChanged(LABEL)
        ids = [row_id(r) for r in listed if row_id(r)]
        try:
            if ids:
                details = _rows(await session.call("ReadMeetings", {"intent": INTENT, "meetingIds": ids}))
                if details is None:
                    raise circleback_mcp.ProviderChanged(LABEL)
                texts: dict[str, list | None] = {}
                for i in range(0, len(ids), TRANSCRIPT_BATCH):
                    chunk = ids[i:i + TRANSCRIPT_BATCH]
                    try:
                        got = transcripts_of(await session.call(
                            "GetTranscriptsForMeetings", {"intent": INTENT, "meetingIds": chunk}))
                    except (tier2.Refused, circleback_mcp.WriteToolRefused, circleback_mcp.RequestLimit):
                        raise
                    except base.ConnectorError:
                        got = None
                    # a reply that is not transcripts at all: those meetings are unreadable, never summary-only
                    texts.update(got if got is not None else dict.fromkeys(chunk))
            else:
                details, texts = [], {}
        except circleback_mcp.RequestLimit:
            pages -= 1
            break                               # this page again next time (a repeat is a hash skip)
        by_id = {row_id(r): r for r in details}
        for mid in ids:
            read += 1
            row = by_id.get(mid)
            if row is None:
                unreadable += 1
                continue
            meeting = meeting_of(row)
            lines = texts.get(mid)
            if lines is None and mid in texts:
                unreadable += 1
                continue
            parsed += 1
            meeting.lines = lines or []
            draft = hm.draft(_self(), meeting)
            if draft is None:
                continue                        # nothing written yet: seen again inside the re-read window
            batch.drafts.append(draft)
            batch.replaced.append(draft.source_id)
            batch.seen += 1
        page += 1
        if len(listed) < PAGE:
            finished = True
            break
    if unreadable and not parsed and read and not batch.drafts:
        raise circleback_mcp.ProviderChanged(LABEL)
    failed = bool(walk.get("failed")) or unreadable > 0
    if finished:
        batch.cursor = {"high_water": high_water if failed else until}
    else:
        batch.cursor = {"high_water": high_water,
                        "walk": {"since": since, "until": until, "page": page, "failed": failed}}
    words = []
    if not finished:
        words.append(f"Reading your Circleback meetings: {batch.seen} this time; the next sync carries on.")
    elif not batch.seen and not high_water:
        words.append("Circleback listed no meetings of yours.")
    if batch.drafts:
        words.append(ACCOUNT_WORDS)
    if unreadable:
        words.append(f"{unreadable} meeting(s) could not be read; the next sync tries again.")
    batch.words = " ".join(words) or None
    return batch


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "fetch", "meeting_of", "sync", "transcripts_of"]

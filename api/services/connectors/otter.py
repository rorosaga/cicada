"""Otter — the person's meetings, Otter's summary, outline and action items on them and their transcripts, read through
a sign-in (2026-12-01).

Built like Granola and Read AI: ``tier2`` the capture path, ``otter_mcp`` the sign-in and the read-only session on
Otter's hosted MCP server, ``hosted_meetings`` the one shape every recorder's meeting takes.

**Written from Otter's tool descriptions, with no real sign-in tested.** Every read starts with the server's own
``tools/list``; a reply this module cannot read is never guessed at.

**What is read.** ``otter_search`` with no query, by day windows (``created_after`` / ``created_before``): Otter's
search may stop early on a long listing (its ``pagination_completion_reason``), so a walk asks one window of
:data:`WINDOW_DAYS` at a time, newest first, each walked by ``cursor``. The first walk goes back :data:`FIRST_WALK_DAYS`;
later ones from the last complete walk's day minus :data:`REREAD_DAYS`. Each meeting whole with ``otter_fetch``.
**One episode per meeting**, keyed ``otter:<id>``, dated by its start.

**Whose words — G95.** Otter's summary, outline and action items are its model's: one ``assistant:`` turn, every line
quoted. Each transcript turn is its speaker's; only a line Otter itself labels ``You``/``Me`` is the person's
(ruling 52a). Otter's ``Unknown Speaker`` is a placeholder, never a person. Attendees by name, never an address.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

from api.services.connectors import base, hosted_meetings as hm, otter_mcp, tier2

CHANNEL_ID = "otter-api"
LABEL = "Otter"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "meeting"
TIER = tier2.TIER
ORIGIN = "otter-api"
SOURCE_PREFIX = "otter:"
SCRUB_WRITER = "otter"
RECORDER = "otter"
FORMAT = "otter-api"
TOKEN_ENV = otter_mcp.TOKEN_ENV
#: No field: Otter is connected by signing in, never by a pasted key (owner 2026-11-05).
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = otter_mcp.SECRET_NAMES
#: Only the MCP endpoint is ever a request's target (`tier2.Client` refuses any other URL).
API_BASE = otter_mcp.MCP_URL
TOKEN_HELP = None
READS = "Read-only. Signs in as you: your meetings, Otter's summaries of them and their transcripts."
REFUSED_WORDS = "Otter signed Cicada out. Connect Otter again in Sources → Otter."
ACCOUNT_WORDS = "Otter names each speaker; none of those lines is kept as your own words, and its summary is Otter's own."

PAGE = 25
WINDOW_DAYS = 30
FIRST_WALK_DAYS = 730
MAX_MEETINGS_PER_SYNC = 30
MAX_LIST_PAGES = 6
REREAD_DAYS = 3

app_available = otter_mcp.app_available
authorize_url = otter_mcp.authorize_url
exchange_code = otter_mcp.exchange_code
how = otter_mcp.how
needs_reconnect = otter_mcp.needs_reconnect
revoke = otter_mcp.revoke
prepare = otter_mcp.prepare


def _self():
    return sys.modules[__name__]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


def is_connected() -> bool:
    return tier2.is_connected(_self()) and not otter_mcp.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    tier2.forget(_self())


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Otter connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- reading a reply -----------------------------------------------------------------------------------------------


def _inner(data: dict) -> dict:
    return data["result"] if isinstance(data.get("result"), dict) else data


def listing(data: dict) -> tuple[list[dict], str | None] | None:
    """An ``otter_search`` page as ``(rows, next_cursor)``, or ``None`` when the reply is not a listing."""
    data = _inner(data)
    rows = next((data[k] for k in ("meetings", "results", "items", "speeches") if isinstance(data.get(k), list)), None)
    if rows is None:
        return None
    rows = [r for r in rows if isinstance(r, dict) and row_id(r)]
    cursor = data.get("next_cursor")
    return rows, (str(cursor) if cursor else None)


def row_id(row: dict) -> str:
    return str(hm.first(row, "id", "meeting_id", "otid", "speech_id") or "").strip()


def _summary(row: dict) -> str:
    parts = []
    summary = hm.first(row, "summary", "abstract_summary", "short_summary")
    if isinstance(summary, str) and summary.strip():
        parts.append(summary.strip())
    outline = hm.listed(hm.first(row, "outline"))
    if outline:
        parts.append("Outline\n" + "\n".join(f"- {o}" for o in outline))
    items = hm.listed(hm.first(row, "action_items", "actionItems"))
    if items:
        parts.append("Action items\n" + "\n".join(f"- {i}" for i in items))
    return "\n\n".join(parts)


def meeting_of(data: dict, listed: dict | None = None) -> hm.Meeting | None:
    """An ``otter_fetch`` reply as a Meeting with its lines, or ``None`` when its transcript cannot be read."""
    row = _inner(data)
    raw = hm.first(row, "transcript", "transcripts", "speaker_turns", "segments")
    if raw is None and isinstance(row.get("text"), str):
        raw = row["text"]
    if raw is None:
        lines = []
    elif isinstance(raw, str):
        lines = hm.text_lines(raw)
    else:
        lines = hm.segment_lines(raw, start_keys=("start_offset", "start", "offset"))
    if lines is None:
        return None
    listed = listed or {}
    return hm.Meeting(id=row_id(row) or row_id(listed), title=str(hm.first(row, "title") or listed.get("title") or ""),
                      start=hm.when(hm.first(row, "start_time", "created_at", "date") or
                                    hm.first(listed, "start_time", "created_at", "date")),
                      attendees=hm.names(hm.first(row, "attendees", "participants", "speakers")),
                      summary=_summary(row) or _summary(listed), lines=lines)


# --- the walk ------------------------------------------------------------------------------------------------------


def _slash(day: date) -> str:
    return day.strftime("%Y/%m/%d")


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    """The person's meetings a day window at a time, newest first, each read whole."""
    session = otter_mcp.Session(client)
    await session.require_tools()
    high_water = cursor.get("high_water")           # the day the last complete walk started
    walk = dict(cursor.get("walk") or {})           # {"floor", "top", "cursor", "skip", "started", "failed"}
    today = date.today()
    if walk:
        floor, top = date.fromisoformat(walk["floor"]), date.fromisoformat(walk["top"])
        started = walk["started"]
    else:
        floor = (date.fromisoformat(high_water) - timedelta(days=REREAD_DAYS) if high_water
                 else today - timedelta(days=FIRST_WALK_DAYS))
        top, started = today, today.isoformat()
    page_cursor, skip = walk.get("cursor"), int(walk.get("skip") or 0)
    batch = tier2.Batch()
    unreadable = read = parsed = pages = 0
    finished = stopped = False
    while not stopped and pages < MAX_LIST_PAGES and read < MAX_MEETINGS_PER_SYNC:
        bottom = max(floor, top - timedelta(days=WINDOW_DAYS - 1))
        args = {"created_after": _slash(bottom), "created_before": _slash(top), "page_size": str(PAGE)}
        if page_cursor:
            args["cursor"] = page_cursor
        try:
            page = listing(await session.call("otter_search", args))
        except otter_mcp.RequestLimit:
            break
        pages += 1
        if page is None:
            raise otter_mcp.ProviderChanged(LABEL)
        rows, next_cursor = page
        while skip < len(rows):
            if read >= MAX_MEETINGS_PER_SYNC:
                stopped = True
                break
            row = rows[skip]
            try:
                meeting = meeting_of(await session.call("otter_fetch", {"id": row_id(row)}), row)
            except (tier2.Refused, otter_mcp.WriteToolRefused):
                raise
            except otter_mcp.RequestLimit:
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
            meeting.id = meeting.id or row_id(row)
            draft = hm.draft(_self(), meeting)
            if draft is None:
                continue
            batch.drafts.append(draft)
            batch.replaced.append(draft.source_id)
            batch.seen += 1
        if stopped or skip < len(rows):
            break
        skip = 0
        if next_cursor:
            page_cursor = next_cursor
            continue
        page_cursor = None
        if bottom <= floor:
            finished = True
            break
        top = bottom - timedelta(days=1)
    if unreadable and not parsed and read and not batch.drafts:
        raise otter_mcp.ProviderChanged(LABEL)
    failed = bool(walk.get("failed")) or unreadable > 0
    if finished:
        batch.cursor = {"high_water": high_water if failed else started}
    else:
        batch.cursor = {"high_water": high_water, "walk": {
            "floor": floor.isoformat(), "top": top.isoformat(), "cursor": page_cursor, "skip": skip,
            "started": started, "failed": failed}}
    words = []
    if not finished:
        words.append(f"Reading your Otter meetings: {batch.seen} this time; the next sync carries on.")
    elif not batch.seen and not high_water:
        words.append("Otter listed no meetings of yours.")
    if batch.drafts:
        words.append(ACCOUNT_WORDS)
    if unreadable:
        words.append(f"{unreadable} meeting(s) could not be read; the next sync tries again.")
    batch.words = " ".join(words) or None
    return batch


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "fetch", "listing", "meeting_of", "sync"]

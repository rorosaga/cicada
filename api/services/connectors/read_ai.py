"""Read AI — the person's meetings, Read AI's summary and action items on them and their transcripts, read through a
sign-in (2026-12-01).

Built like Granola and Circleback: ``tier2`` the capture path, ``read_ai_mcp`` the sign-in and the read-only session on
Read AI's hosted MCP server, ``hosted_meetings`` the one shape every recorder's meeting takes. Nothing is pasted and
nothing is ever written to Read AI.

**Written from Read AI's tool description, with no real sign-in tested.** Every read starts with the server's own
``tools/list``; a reply this module cannot read is never guessed at.

**What is read.** ``list_meetings`` ten at a time with ``expand`` = summary, action items and transcript, so one call
reads ten meetings whole: all history on the first walk, then from the last complete walk's start minus
:data:`REREAD_DAYS` (``start_datetime_gte``), walked by ``cursor`` (the last id of the page before). **One episode per
meeting**, keyed ``read-ai:<meeting id>``, dated by its start. A meeting the person may see only as a recap
(``viewer_recap_only``) keeps its summary and no transcript; one over the person's Read AI quota is skipped and said.

**Whose words — G95.** Read AI's summary and action items are its model's: one ``assistant:`` turn, every line quoted.
Each transcript block is its speaker's; Read AI names speakers, so no line is the person's own unless Read AI itself
labels it ``You``/``Me`` (ruling 52a). Participants are kept by name, never an address.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services.connectors import hosted_meetings as hm, read_ai_mcp, tier2

CHANNEL_ID = "read-ai-api"
LABEL = "Read AI"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "meeting"
TIER = tier2.TIER
ORIGIN = "read-ai-api"
SOURCE_PREFIX = "read-ai:"
SCRUB_WRITER = "read-ai"
RECORDER = "read-ai"
FORMAT = "read-ai-api"
TOKEN_ENV = read_ai_mcp.TOKEN_ENV
#: No field: Read AI is connected by signing in, never by a pasted key (owner 2026-11-05).
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = read_ai_mcp.SECRET_NAMES
#: Only the MCP endpoint is ever a request's target (`tier2.Client` refuses any other URL).
API_BASE = read_ai_mcp.MCP_URL
TOKEN_HELP = None
READS = "Read-only. Signs in as you: your meetings, Read AI's summaries of them and their transcripts."
REFUSED_WORDS = "Read AI signed Cicada out. Connect Read AI again in Sources → Read AI."
ACCOUNT_WORDS = ("Read AI names each speaker; none of those lines is kept as your own words, and its summary is "
                 "Read AI's own.")

PAGE = 10
MAX_LIST_PAGES = 4
REREAD_DAYS = 3
EXPAND = ["summary", "action_items", "transcript"]

app_available = read_ai_mcp.app_available
authorize_url = read_ai_mcp.authorize_url
exchange_code = read_ai_mcp.exchange_code
how = read_ai_mcp.how
needs_reconnect = read_ai_mcp.needs_reconnect
revoke = read_ai_mcp.revoke
prepare = read_ai_mcp.prepare


def _self():
    return sys.modules[__name__]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


def is_connected() -> bool:
    return tier2.is_connected(_self()) and not read_ai_mcp.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    tier2.forget(_self())


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Read AI connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- reading a reply -----------------------------------------------------------------------------------------------


def transcript_lines(value) -> list | None:
    """Read AI's ``Transcript`` as speaker lines: its ``speaker_blocks`` (each a ``speaker`` and its ``words``), or a
    transcript given as text. ``[]`` when there is none; ``None`` when it is something else."""
    if value in (None, "", {}):
        return []
    if isinstance(value, str):
        return hm.text_lines(value)
    if isinstance(value, dict):
        key = next((k for k in ("speaker_blocks", "blocks", "segments") if isinstance(value.get(k), list)), None)
        blocks = value[key] if key else None
        if blocks is None:
            text = value.get("text")
            return hm.text_lines(text) if isinstance(text, str) else None
        # timestamps are left out: Read AI's are epoch milliseconds, not offsets into the meeting
        return hm.segment_lines(blocks, start_keys=())
    return hm.segment_lines(value, start_keys=())


def meeting_of(row: dict) -> hm.Meeting | None:
    mid = str(row.get("id") or "").strip()
    if not mid:
        return None
    parts = []
    if isinstance(row.get("summary"), str) and row["summary"].strip():
        parts.append(row["summary"].strip())
    items = hm.listed(row.get("action_items"))
    if items:
        parts.append("Action items\n" + "\n".join(f"- {i}" for i in items))
    return hm.Meeting(id=mid, title=str(row.get("title") or ""),
                      start=hm.when(hm.first(row, "start_time_ms", "start_time", "scheduled_start_time_ms")),
                      attendees=hm.names(row.get("participants")), summary="\n\n".join(parts))


# --- the walk ------------------------------------------------------------------------------------------------------


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    """The person's meetings since the last complete walk, ten at a time, each page read whole in one call."""
    session = read_ai_mcp.Session(client)
    await session.require_tools()
    high_water = cursor.get("high_water")
    walk = dict(cursor.get("walk") or {})       # {"since", "after", "started", "failed"}
    if walk:
        since = walk.get("since")
    elif high_water and hm.when(high_water):
        since = (hm.when(high_water) - timedelta(days=REREAD_DAYS)).isoformat().replace("+00:00", "Z")
    else:
        since = None
    after = walk.get("after")
    walk_started = walk.get("started") or datetime.now(timezone.utc).isoformat()
    batch = tier2.Batch()
    unreadable = read = parsed = pages = 0
    finished = False
    while pages < MAX_LIST_PAGES:
        args: dict = {"limit": PAGE, "expand": EXPAND}
        if since:
            args["start_datetime_gte"] = since
        if after:
            args["cursor"] = after
        try:
            data = await session.call("list_meetings", args)
        except read_ai_mcp.RequestLimit:
            break
        pages += 1
        rows = data.get("data")
        if not isinstance(rows, list):
            raise read_ai_mcp.ProviderChanged(LABEL)
        rows = [r for r in rows if isinstance(r, dict)]
        for row in rows:
            meeting = meeting_of(row)
            if meeting is None:
                continue
            read += 1
            lines = transcript_lines(row.get("transcript"))
            if lines is None:
                unreadable += 1
                continue
            parsed += 1
            meeting.lines = lines
            draft = hm.draft(_self(), meeting)
            if draft is None:
                continue                    # nothing written yet: seen again inside the re-read window
            batch.drafts.append(draft)
            batch.replaced.append(draft.source_id)
            batch.seen += 1
        if rows and rows[-1].get("id"):
            after = str(rows[-1]["id"])
        if data.get("has_more") is not True or not rows:
            finished = True
            break
    if unreadable and not parsed and read and not batch.drafts:
        raise read_ai_mcp.ProviderChanged(LABEL)
    failed = bool(walk.get("failed")) or unreadable > 0
    if finished:
        batch.cursor = {"high_water": high_water if failed else walk_started}
    else:
        batch.cursor = {"high_water": high_water,
                        "walk": {"since": since, "after": after, "started": walk_started, "failed": failed}}
    words = []
    if not finished:
        words.append(f"Reading your Read AI meetings: {batch.seen} this time; the next sync carries on.")
    elif not batch.seen and not high_water:
        words.append("Read AI listed no meetings of yours.")
    if batch.drafts:
        words.append(ACCOUNT_WORDS)
    if unreadable:
        words.append(f"{unreadable} meeting(s) could not be read; the next sync tries again.")
    batch.words = " ".join(words) or None
    return batch


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "fetch", "meeting_of", "sync", "transcript_lines"]

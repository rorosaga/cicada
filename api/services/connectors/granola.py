"""Granola — the person's own meeting notes, their summaries and (on a paid Granola plan) their transcripts, read
through a sign-in (2026-12-01).

Built like Fireflies: ``tier2`` is the capture path (``episode_staging``, scrub, one writer, no model at capture),
``granola_mcp`` the browser sign-in and the read-only session on Granola's own hosted MCP server, and
``hosted_meetings`` the one shape every recorder's meeting takes. Nothing is pasted and nothing is ever written to
Granola: the session calls only the read tools in ``granola_mcp.ALLOWED_TOOLS``.

**Written from Granola's tool descriptions, with no real sign-in tested.** Every read starts with the server's own
``tools/list`` and refuses in words when a tool or argument is gone. Granola answers meetings as XML-like text
(``<meeting id="…" title="…">`` with ``<known_participants>``, the AI summary and the private notes inside) and the
transcript as text; JSON is read too. A reply none of these reads is never guessed at: the meeting is skipped and
said, and a sync where *no* meeting reads stops with the "changed how it answers" sentence.

**What is read.** ``list_meetings`` with ``updated_after`` — all accessible history on the first walk (Granola's free
plan keeps 30 days), then everything changed since the last complete walk, minus :data:`REREAD_DAYS` so a transcript
or summary finished later is seen — walked by ``next_cursor``; ``get_meetings`` ten at a time; and
``get_meeting_transcript`` per meeting, page by page. **One episode per meeting**, keyed ``granola:<meeting id>``,
dated by ``meeting_at`` (the calendar event's start, else when the note was made). A meeting the person can see but did
not record (a shared note) is read like their own: it is in their account.

**Whose words — G95.** Granola's summary is its model's: one ``assistant:`` turn, every line quoted. The private
notes are what the person typed in their own account: their words, under "Your own notes in Granola" (Granola returns
them only for notes the person owns). Transcript lines are their speaker's; Granola labels the microphone ``Me`` and
the call's audio ``Them``, and only the recorder's own ``Me``/``You`` is the person's (ruling 52a) — ``Them`` is a group
placeholder, never a person. On Granola's free plan there is no transcript: the summary and notes are kept, and the
sync says so once.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services.connectors import base, granola_mcp, hosted_meetings as hm, tier2

CHANNEL_ID = "granola-api"
LABEL = "Granola"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "meeting"
TIER = tier2.TIER
ORIGIN = "granola-api"
SOURCE_PREFIX = "granola:"
SCRUB_WRITER = "granola"
RECORDER = "granola"
FORMAT = "granola-api"
TOKEN_ENV = granola_mcp.TOKEN_ENV
#: No field: Granola is connected by signing in, never by a pasted key (owner 2026-11-05).
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = granola_mcp.SECRET_NAMES
#: Only the MCP endpoint is ever a request's target (`tier2.Client` refuses any other URL).
API_BASE = granola_mcp.MCP_URL
TOKEN_HELP = None
READS = "Read-only. Signs in as you: your meeting notes, their summaries and, on a paid Granola plan, transcripts."
REFUSED_WORDS = "Granola signed Cicada out. Connect Granola again in Sources → Granola."
ACCOUNT_WORDS = ("Granola's summary is kept as Granola's own; only your typed notes and the lines Granola marks as "
                 "yours count as your words.")
NO_TRANSCRIPT_WORDS = "Granola gives transcripts on its paid plans, so only the notes and summaries were kept."

PAGE = 50
BATCH = 10
MAX_MEETINGS_PER_SYNC = 30
MAX_LIST_PAGES = 4
MAX_TRANSCRIPT_PAGES = 6
REREAD_DAYS = 3
FIRST_WALK_FROM = "2000-01-01"
#: Every call says why it reads, in the words Granola asks for: no names, no meeting content, no ids.
INTENT = "Keep the person's own meeting notes in their personal memory."

_FROM_COMPANY = re.compile(r"\s+from\s+[^,]+$", re.IGNORECASE)

app_available = granola_mcp.app_available
authorize_url = granola_mcp.authorize_url
exchange_code = granola_mcp.exchange_code
how = granola_mcp.how
needs_reconnect = granola_mcp.needs_reconnect
revoke = granola_mcp.revoke
prepare = granola_mcp.prepare


def _self():
    return sys.modules[__name__]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


def is_connected() -> bool:
    return tier2.is_connected(_self()) and not granola_mcp.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    tier2.forget(_self())


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Granola connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- reading a reply -----------------------------------------------------------------------------------------------


def _text(data: dict) -> str:
    return data.get("text") if isinstance(data.get("text"), str) else ""


def _attendees(raw) -> list[str]:
    """``known_participants`` by name only: ``Ana Example (note creator) from Acme <ana@…>`` is ``Ana Example``."""
    if isinstance(raw, str):
        raw = [_FROM_COMPANY.sub("", re.sub(r"<[^>]*>|\([^)]*\)", "", part)) for part in re.split(r",|\n", raw)]
    return hm.names(raw)


def listing(data: dict) -> tuple[list[dict], str | None] | None:
    """A ``list_meetings`` page as ``([{"id", "title", "when"}], next_cursor)``, or ``None`` when the reply is not a
    listing at all. JSON (``meetings`` / ``notes`` / ``results``) or Granola's ``<meeting …>`` elements."""
    rows: list[dict] | None = None
    cursor = None
    for key in ("meetings", "notes", "results", "items"):
        if isinstance(data.get(key), list):
            rows = [{"id": str(hm.first(r, "id", "meeting_id", "note_id") or ""), "title": str(r.get("title") or ""),
                     "when": hm.first(r, "meeting_at", "date", "created_at", "start")}
                    for r in data[key] if isinstance(r, dict)]
            page = data.get("pagination") if isinstance(data.get("pagination"), dict) else data
            more = page.get("has_more")
            cursor = page.get("next_cursor") if more is not False else None
            break
    text = _text(data)
    if rows is None and text:
        elements = hm.xml_elements(text, "meeting")
        if elements or re.search(r"<meetings?(?:_data)?\b", text):
            rows = [{"id": a.get("id", ""), "title": a.get("title", ""),
                     "when": a.get("meeting_at") or a.get("date") or a.get("created_at")} for a, _ in elements]
            pages = hm.xml_elements(text, "pagination")
            attrs = pages[0][0] if pages else {}
            found = attrs.get("next_cursor") or (re.search(r"next_cursor=\"([^\"]+)\"", text) or [None, None])[1]
            more = attrs.get("has_more")
            cursor = found if found and more != "false" else None
    if rows is None:
        return None
    return [r for r in rows if r["id"]], (str(cursor) if cursor else None)


def meetings_detail(data: dict) -> dict[str, hm.Meeting] | None:
    """A ``get_meetings`` reply as ``{id: Meeting}`` (no transcript yet), or ``None`` when it is not one."""
    out: dict[str, hm.Meeting] = {}
    rows = next((data[k] for k in ("meetings", "notes", "results") if isinstance(data.get(k), list)), None)
    if rows is not None:
        for r in rows:
            if not isinstance(r, dict) or not hm.first(r, "id", "meeting_id"):
                continue
            mid = str(hm.first(r, "id", "meeting_id"))
            summary = hm.first(r, "summary", "summary_markdown", "summary_text", "ai_summary", "enhanced_notes")
            notes = hm.first(r, "private_notes", "private_notes_markdown", "private_notes_text")
            out[mid] = hm.Meeting(
                id=mid, title=str(r.get("title") or ""),
                start=hm.when(hm.first(r, "meeting_at", "date", "created_at")),
                attendees=_attendees(hm.first(r, "known_participants", "attendees", "participants")),
                summary=summary if isinstance(summary, str) else "",
                own_notes=notes if isinstance(notes, str) else "")
        return out
    text = _text(data)
    elements = hm.xml_elements(text, "meeting")
    if not elements:
        return None
    for attrs, body in elements:
        mid = attrs.get("id", "")
        if not mid:
            continue
        summary = next((v for v in (hm.xml_child(body, t) for t in ("summary", "ai_summary", "enhanced_notes", "notes"))
                        if v), "")
        notes = hm.xml_child(body, "private_notes") or ""
        start = attrs.get("meeting_at") or hm.xml_child(body, "meeting_at") or attrs.get("date")
        out[mid] = hm.Meeting(id=mid, title=attrs.get("title", ""), start=hm.when(start),
                              attendees=_attendees(hm.xml_child(body, "known_participants") or ""),
                              summary=summary, own_notes=notes)
    return out


def transcript_page(data: dict) -> tuple[str | None, int | None]:
    """One ``get_meeting_transcript`` page as ``(text, next_offset)``: ``("", None)`` for a meeting with no transcript
    (yet), ``(None, None)`` for a reply this module cannot read."""
    if data.get("transcript_unavailable") or data.get("transcript", "missing") is None:
        return "", None
    value = data.get("transcript")
    if isinstance(value, dict):
        value = value.get("text")
    if not isinstance(value, str):
        value = _text(data) if "text" in data else None
        inner = hm.xml_child(value, "transcript") if isinstance(value, str) else None
        value = inner if inner is not None else value
    if value is None:
        return None, None
    more = data.get("truncated") is True or str(data.get("truncated")).lower() == "true"
    nxt = data.get("next_offset")
    return value, (int(nxt) if more and isinstance(nxt, (int, float)) and not isinstance(nxt, bool) else None)


# --- the walk ------------------------------------------------------------------------------------------------------


async def _transcript(session: granola_mcp.Session, mid: str) -> tuple[list | None, bool]:
    """The meeting's transcript lines and whether Granola refused transcripts (its free plan). ``None`` lines: a reply
    this module cannot read."""
    text = ""
    offset = 0
    for _ in range(MAX_TRANSCRIPT_PAGES):
        args = {"meeting_id": mid, "intent": INTENT}
        if offset:
            args["offset"] = offset
        try:
            data = await session.call("get_meeting_transcript", args)
        except (tier2.Refused, granola_mcp.WriteToolRefused, granola_mcp.RequestLimit):
            raise
        except base.ConnectorError:
            return [], True
        page, nxt = transcript_page(data)
        if page is None:
            return None, False
        text += page
        if nxt is None or nxt <= offset:
            break
        offset = nxt
    return hm.text_lines(text), False


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    """The person's meetings changed since the last complete walk, a page at a time, each read whole as it comes. A
    sync that reaches its budget keeps its place (the page's cursor and how far into it); a meeting that could not be
    read holds the high-water mark back so the next complete walk reads it again."""
    session = granola_mcp.Session(client)
    await session.require_tools()
    high_water = cursor.get("high_water")
    walk = dict(cursor.get("walk") or {})       # {"since", "cursor", "skip", "started", "failed"}
    if walk:
        since = walk["since"]
    elif high_water and hm.when(high_water):
        since = (hm.when(high_water) - timedelta(days=REREAD_DAYS)).isoformat()
    else:
        since = FIRST_WALK_FROM
    page_cursor = walk.get("cursor")
    skip = int(walk.get("skip") or 0)
    walk_started = walk.get("started") or datetime.now(timezone.utc).isoformat()
    batch = tier2.Batch()
    unreadable = read = pages = parsed = 0
    no_transcripts = finished = stopped = False
    while not stopped:
        if pages >= MAX_LIST_PAGES or read >= MAX_MEETINGS_PER_SYNC:
            break
        args = {"updated_after": since, "limit": PAGE, "intent": INTENT}
        if page_cursor:
            args["cursor"] = page_cursor
        try:
            page = listing(await session.call("list_meetings", args))
        except granola_mcp.RequestLimit:
            break
        pages += 1
        if page is None:
            raise granola_mcp.ProviderChanged(LABEL)
        rows, next_cursor = page
        while skip < len(rows) and not stopped:
            if read >= MAX_MEETINGS_PER_SYNC:
                stopped = True
                break
            chunk = rows[skip:skip + min(BATCH, MAX_MEETINGS_PER_SYNC - read)]
            try:
                details = meetings_detail(await session.call(
                    "get_meetings", {"meeting_ids": [r["id"] for r in chunk], "intent": INTENT}))
            except (tier2.Refused, granola_mcp.WriteToolRefused):
                raise
            except granola_mcp.RequestLimit:
                stopped = True
                break
            except base.ConnectorError:
                details = {}
            if details is None:
                unreadable += len(chunk)
                read += len(chunk)
                skip += len(chunk)
                continue
            for row in chunk:
                meeting = details.get(row["id"])
                if meeting is None:
                    unreadable += 1         # left out of the reply (Granola's size limit): read on the next walk
                    read += 1
                    skip += 1
                    continue
                meeting.title = meeting.title or row["title"]
                meeting.start = meeting.start or hm.when(row["when"])
                try:
                    # one refusal (Granola's free plan) is enough: no transcript call for the rest of this sync
                    lines, refused = ([], True) if no_transcripts else await _transcript(session, row["id"])
                except granola_mcp.RequestLimit:
                    stopped = True
                    break
                read += 1
                skip += 1
                no_transcripts = no_transcripts or refused
                if lines is None:
                    unreadable += 1
                    continue
                parsed += 1
                meeting.lines = lines
                draft = hm.draft(_self(), meeting)
                if draft is None:
                    continue            # nothing written yet: seen again inside the re-read window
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
        raise granola_mcp.ProviderChanged(LABEL)
    failed = bool(walk.get("failed")) or unreadable > 0
    if finished:
        batch.cursor = {"high_water": high_water if failed else walk_started}
    else:
        batch.cursor = {"high_water": high_water, "walk": {"since": since, "cursor": page_cursor, "skip": skip,
                                                          "started": walk_started, "failed": failed}}
    words = []
    if not finished:
        words.append(f"Reading your Granola meetings: {batch.seen} this time; the next sync carries on.")
    elif not batch.seen and not high_water:
        words.append("Granola listed no meetings of yours.")
    if batch.drafts:
        words.append(ACCOUNT_WORDS)
    if no_transcripts:
        words.append(NO_TRANSCRIPT_WORDS)
    if unreadable:
        words.append(f"{unreadable} meeting(s) could not be read; the next sync tries again.")
    batch.words = " ".join(words) or None
    return batch


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "fetch", "listing", "meetings_detail", "sync", "transcript_page"]

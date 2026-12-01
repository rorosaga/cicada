"""Fireflies — the person's own meeting transcripts and their summaries, read through a sign-in (2026-12-01).

Built like Linear and ClickUp: ``tier2`` is the capture path (``episode_staging``, scrub, one writer, no model at
capture) and ``fireflies_mcp`` the browser sign-in and read-only session on Fireflies' own hosted MCP server. Nothing is
asked for or pasted and nothing is ever written to Fireflies: the session calls only the read tools in
``fireflies_mcp.ALLOWED_TOOLS``.

**Written from Fireflies' public documentation, with no real sign-in tested.** Tool names, arguments and the transcript
line grammar come from https://docs.fireflies.ai/mcp-tools/overview.md (see ``fireflies_mcp``). Every read starts by
asking the server for its own ``tools/list`` and refuses in words when a tool or argument is gone
(:class:`fireflies_mcp.ProviderChanged`); a reply whose shape this module cannot read is never guessed at: one meeting
is skipped and said, and a sync in which *no* transcript can be read stops with the same "changed how it answers"
sentence.

**What is read.** The meetings that are the person's own (``fireflies_get_transcripts`` with ``mine: true``), each with
its transcript (``fireflies_get_transcript``) and summary (``fireflies_get_summary``): **one episode per meeting**, keyed
``fireflies:<meeting id>``, dated by the meeting's own start. The listing is filtered by ``fromDate`` (the last complete
sync's newest meeting, minus :data:`REREAD_DAYS` so a transcript that finished processing later is seen) and walked by
``skip``; the first walk is capped per sync and carries on from where it stopped. A meeting deleted in Fireflies is
not detected: it is kept as it was. Only the signed-in account's own meetings are asked for, never a team's.

**Whose words — G95, exactly.** Meetings are conversations: a recorder's speakers are ``speaker:<label>``, and only a
line the recorder labels ``You`` or ``Me`` is the person's own (``user``, ruling 52a). Fireflies labels people by name
(or ``Speaker 1``), so in practice every transcript line is its speaker's, never the person's: a name is never guessed
to be the person's. The summary and action items are Fireflies' model's, one ``assistant:`` turn with every line quoted,
never the person's words. The episode carries a ``meeting`` record (``recorder: fireflies``, its speakers, its
attendees' names without addresses) so Sleep's meeting note, placeholder-speaker naming and span kind apply as they do
for a Hex folder.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services import episode_ids, episode_staging, evidence, meeting_transcripts as mt
from api.services.connectors import base, fireflies_mcp, tier2
from api.services.id_utils import sanitize_id

CHANNEL_ID = "fireflies-api"
LABEL = "Fireflies"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "meeting"
TIER = tier2.TIER
ORIGIN = "fireflies-api"
SOURCE_PREFIX = "fireflies:"
SCRUB_WRITER = "fireflies"
RECORDER = "fireflies"
TOKEN_ENV = fireflies_mcp.TOKEN_ENV
#: No field: Fireflies is connected by signing in, never by a pasted key (owner 2026-11-05).
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = fireflies_mcp.SECRET_NAMES
#: Only the MCP endpoint is ever a request's target (`tier2.Client` refuses any other URL).
API_BASE = fireflies_mcp.MCP_URL
TOKEN_HELP = None
READS = "Read-only. Signs in as you: your meetings, their transcripts and summaries."
REFUSED_WORDS = "Fireflies signed Cicada out. Connect Fireflies again in Sources → Fireflies."
ACCOUNT_WORDS = ("Fireflies names each speaker; none of those lines is kept as your own words, and the summary is "
                 "Fireflies' own.")

PAGE = 50
MAX_MEETINGS_PER_SYNC = 20
MAX_LIST_PAGES = 4
REREAD_DAYS = 3
TITLE_CAP = 200
TURN_CAP = 12000
MAX_TURNS = mt.MAX_TURNS
MAX_ATTENDEES = 60
CHANGED = f"{LABEL} changed how it answers, so Cicada can't read it safely until it is updated. Nothing was saved this time."

#: ``[00:05 - 00:08] Speaker: text`` (``h:mm:ss`` past an hour) — the grammar Fireflies documents for a transcript.
_LINE = re.compile(r"^\[(?P<a>\d{1,3}:\d{2}(?::\d{2})?)\s*[-–]\s*(?P<b>\d{1,3}:\d{2}(?::\d{2})?)\]\s+"
                   r"(?P<label>[^:\n]{1,64}?):\s?(?P<text>.*)$")

app_available = fireflies_mcp.app_available
authorize_url = fireflies_mcp.authorize_url
exchange_code = fireflies_mcp.exchange_code
how = fireflies_mcp.how
needs_reconnect = fireflies_mcp.needs_reconnect
revoke = fireflies_mcp.revoke
prepare = fireflies_mcp.prepare


def _self():
    return sys.modules[__name__]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


def is_connected() -> bool:
    return tier2.is_connected(_self()) and not fireflies_mcp.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    tier2.forget(_self())


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Fireflies connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- reading a reply -----------------------------------------------------------------------------------------------


def _when(value) -> datetime | None:
    """A meeting's time from whatever Fireflies gives: an ISO string, or epoch milliseconds / seconds."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        n = float(str(value).strip())
    except ValueError:
        try:
            at = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    if n <= 0:
        return None
    n = n / 1000 if n > 1e11 else n
    try:
        return datetime.fromtimestamp(n, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _clip(text, cap: int) -> str:
    value = str(text or "").strip()
    return value if len(value) <= cap else value[: cap - 1].rstrip() + "…"


def _first(row: dict, *keys: str):
    for key in keys:
        if row.get(key) not in (None, "", [], {}):
            return row[key]
    return None


def _rows(data: dict) -> list[dict] | None:
    """The listing's meetings, or ``None`` when the reply is not a listing at all (a plain-text answer)."""
    for key in ("transcripts", "meetings", "results", "items", "data"):
        value = data.get(key)
        if isinstance(value, dict):
            value = value.get("transcripts") or value.get("meetings")
        if isinstance(value, list):
            return [r for r in value if isinstance(r, dict)]
    return None


def row_id(row: dict) -> str:
    return str(_first(row, "id", "transcript_id", "transcriptId", "meetingId", "meeting_id") or "").strip()


def row_when(row: dict) -> datetime | None:
    return _when(_first(row, "dateString", "date_string", "date", "startTime", "start_time", "started_at"))


def _attendees(row: dict) -> list[str]:
    """The participants' names; an address is never kept (the label cleaner drops it)."""
    raw = _first(row, "participants", "attendees")
    out: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        name = mt.clean_label(item.get("name") if isinstance(item, dict) else item)
        if name and name not in out and len(out) < MAX_ATTENDEES:
            out.append(name)
    return out


def _seconds(stamp) -> float | None:
    return mt._seconds(str(stamp)) if stamp is not None else None


def transcript_lines(data: dict) -> list[mt.Line] | None:
    """A transcript reply as speaker lines, or ``None`` when it is neither structured sentences nor Fireflies' documented
    ``[start - end] Speaker: text`` lines. Consecutive sentences by one speaker are one line."""
    lines: list[mt.Line] = []

    def add(label: str, text: str, offset: float | None) -> None:
        text = text.strip()
        if not text:
            return
        if lines and lines[-1].label == label:
            lines[-1].text += " " + text
        else:
            lines.append(mt.Line(label, text, offset))

    sentences = data.get("sentences") if isinstance(data.get("sentences"), list) else None
    if sentences is None and isinstance(data.get("transcript"), dict):
        sentences = data["transcript"].get("sentences")
    if isinstance(sentences, list):
        for s in sentences:
            if isinstance(s, dict):
                add(mt.clean_label(_first(s, "speaker_name", "speakerName", "speaker")),
                    str(_first(s, "text", "raw_text") or ""), _seconds(_first(s, "start_time", "startTime", "start")))
        return lines
    text = next((data[k] for k in ("text", "transcript", "content") if isinstance(data.get(k), str)), None)
    if text is None:
        return None
    if not text.strip():
        return []                   # a meeting whose transcript has not been written yet
    for raw in text.replace("\r\n", "\n").split("\n"):
        m = _LINE.match(raw.strip())
        if m:
            add(mt.clean_label(m["label"]), m["text"], _seconds(m["a"]))
        elif lines and raw.strip():
            lines[-1].text += " " + raw.strip()       # a sentence that ran onto a second line
    return lines or None


def _listed(value) -> list[str]:
    if isinstance(value, str):
        return [line.strip(" -•\t") for line in value.splitlines() if line.strip(" -•\t")]
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return []


def summary_of(data: dict) -> str:
    """Fireflies' own overview, bullets and action items as plain text ('' when it has none)."""
    src = data.get("summary") if isinstance(data.get("summary"), dict) else data
    parts: list[str] = []
    for keys, head in ((("overview", "short_summary", "gist"), "Overview"), (("shorthand_bullet", "bullet_gist"), "Notes"),
                       (("action_items",), "Action items")):
        value = next((src[k] for k in keys if src.get(k)), None)
        items = _listed(value)
        if items:
            parts.append(head + "\n" + "\n".join(items if head != "Overview" else [" ".join(items)]))
    return "\n\n".join(parts)


# --- the draft -----------------------------------------------------------------------------------------------------


def draft_for(row: dict, lines: list[mt.Line], summary: str) -> episode_staging.EpisodeDraft | None:
    """One meeting as one episode (G95): the summary as an ``assistant`` turn, every line as its speaker's."""
    raw_id = row_id(row)
    key = sanitize_id(raw_id) if raw_id else ""
    if not key or not lines:
        return None
    start = row_when(row)
    turns: list[episode_staging.Turn] = []
    if summary:
        turns.append(episode_staging.Turn(evidence.quote_markers(_clip(mt.summary_text(summary, LABEL), TURN_CAP)),
                                          "assistant"))
    labels: list[str] = []
    for line in lines[:MAX_TURNS]:
        if line.label and line.label not in labels and len(labels) < mt.MAX_LABELS:
            labels.append(line.label)
        ts = (episode_ids.to_utc_iso(start + timedelta(seconds=line.offset))
              if start is not None and line.offset is not None else None)
        turns.append(episode_staging.Turn(evidence.quote_markers(_clip(line.text, TURN_CAP)), mt.marker(line.label), ts))
    meeting: dict = {"recorder": RECORDER, "format": "fireflies-api", "speakers": labels}
    own = [label for label in labels if mt.is_own(label)]
    if own:
        meeting["own_labels"] = own         # ruling 52a: only the recorder's own `You` / `Me`
    if summary:
        meeting["summary_writer"] = LABEL
    people = _attendees(row)
    if people:
        meeting["attendees"] = people
    title = " ".join(str(row.get("title") or "").split())
    draft = episode_staging.EpisodeDraft(
        title=_clip(title or "Meeting", TITLE_CAP), source_id=SOURCE_PREFIX + key,
        source_updated_at=start.isoformat() if start else None,
        timestamp=episode_staging.normalise_timestamp(start.isoformat()) if start else None,
        original_date=episode_ids.id_day(start) if start else None,
        source=ORIGIN, origin=ORIGIN, turns=turns, writer=SCRUB_WRITER,
        extra={"source": ORIGIN, "fireflies_meeting": key, "meeting": meeting})
    draft.redate = False
    return draft


# --- the walk ------------------------------------------------------------------------------------------------------


def _since(high_water, reread: str) -> str | None:
    if not high_water:
        return None
    a, b = _when(high_water), _when(reread)
    return high_water if a is not None and b is not None and a < b else reread


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    """The person's meetings from the lower bound, a page at a time, each read whole as it comes. A sync that reaches
    its budget keeps its place (a repeated meeting is a hash skip downstream); a meeting whose transcript could not be
    read holds the high-water mark back so the next sync tries it again."""
    session = fireflies_mcp.Session(client)
    await session.require_tools()
    reread = (datetime.now(timezone.utc) - timedelta(days=REREAD_DAYS)).isoformat()
    high_water = cursor.get("high_water")
    walk = dict(cursor.get("walk") or {})       # {"since", "skip", "newest", "failed"}
    since = walk["since"] if walk else _since(high_water, reread)
    skip = int(walk.get("skip") or 0)
    newest = walk.get("newest") or high_water or ""
    batch = tier2.Batch()
    unreadable = read = pages = 0
    parsed = 0
    stopped = finished = False
    while not stopped and not finished:
        if pages >= MAX_LIST_PAGES or read >= MAX_MEETINGS_PER_SYNC:
            stopped = True
            break
        args = {"mine": True, "limit": PAGE, "skip": skip, "format": "json"}
        if since:
            args["fromDate"] = since[:10]
        try:
            data = await session.call("fireflies_get_transcripts", args)
        except fireflies_mcp.RequestLimit:
            stopped = True
            break
        pages += 1
        rows = _rows(data)
        if rows is None or (rows and not any(row_id(r) for r in rows)):
            raise fireflies_mcp.ProviderChanged(LABEL)
        for i, row in enumerate(rows):
            if read >= MAX_MEETINGS_PER_SYNC:
                stopped = True
                break
            mid = row_id(row)
            if not mid:
                skip += 1
                continue
            at = row_when(row)
            if at and at.isoformat() > newest:
                newest = at.isoformat()
            try:
                lines = transcript_lines(await session.call("fireflies_get_transcript", {"transcriptId": mid}))
                try:
                    summary = summary_of(await session.call("fireflies_get_summary", {"transcriptId": mid}))
                except (tier2.Refused, fireflies_mcp.WriteToolRefused, fireflies_mcp.RequestLimit):
                    raise
                except base.ConnectorError:
                    summary = ""            # a summary that will not read is no reason to lose the transcript
            except (tier2.Refused, fireflies_mcp.WriteToolRefused):
                raise
            except fireflies_mcp.RequestLimit:
                stopped = True
                break
            except base.ConnectorError:
                unreadable += 1
                skip += 1
                continue
            skip += 1
            read += 1
            if lines is None:
                unreadable += 1             # a reply this module does not know how to read: never guessed at
                continue
            parsed += 1
            draft = draft_for(row, lines, summary)
            if draft is None:
                continue                    # a meeting with no transcript yet: seen again inside the re-read window
            batch.drafts.append(draft)
            batch.replaced.append(draft.source_id)
            batch.seen += 1
        else:
            if len(rows) < PAGE:
                finished = True
    if unreadable and not parsed and read and not batch.drafts:
        raise fireflies_mcp.ProviderChanged(LABEL)
    failed = bool(walk.get("failed")) or unreadable > 0
    batch.cursor = {"high_water": (newest or high_water) if finished and not failed else high_water}
    if not finished:
        batch.cursor["walk"] = {"since": since, "skip": skip, "newest": newest, "failed": failed}
    words = []
    if not finished:
        words.append(f"Reading your Fireflies meetings: {batch.seen} this time; the next sync carries on.")
    elif not batch.seen and not high_water:
        words.append("Fireflies listed no meetings of yours.")
    if batch.drafts:
        words.append(ACCOUNT_WORDS)
    if unreadable:
        words.append(f"{unreadable} meeting(s) could not be read; the next sync tries again.")
    batch.words = " ".join(words) or None
    return batch


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "draft_for", "fetch", "sync", "transcript_lines"]

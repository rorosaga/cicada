"""A meeting recorder read through the person's own sign-in on the vendor's hosted MCP server: what every such reader
shares (Fireflies, Granola, Circleback, Wispr Flow …; G95, 2026-12-01).

Each recorder has two modules, like every hosted-MCP source: ``<vendor>_mcp`` (the sign-in and the read-only session,
on ``hosted_mcp``) and ``<vendor>`` (its walk over the vendor's tools and how to read their replies). Both hand this
module a :class:`Meeting`, and :func:`draft` turns it into **one episode per meeting** under G95's rule, identically for
every vendor:

* the recorder's own summary is one ``assistant:`` turn, every line quoted (``meeting_transcripts.summary_text``), never
  the person's words;
* each transcript line is its speaker's, ``speaker:<label>``; only a line the recorder itself labels ``You`` or ``Me``
  is the person's own (``user``, ruling 52a), and a name is never guessed to be the person's;
* notes the person typed in their own account (Granola's private notes) are theirs, under their own heading;
* attendees are kept by name only, never an address;
* the episode is keyed ``<vendor>:<meeting id>`` and dated by the meeting's own start, so a resend is a hash skip and an
  edited meeting a revision in place (``episode_staging``).

The parsers here read the reply shapes vendors document — JSON, the XML-like text several MCP servers answer with
(``<meeting id="…" title="…">…</meeting>``), and the transcript grammars ``meeting_transcripts.parse`` already reads.
Nothing is guessed: a reply none of them reads is ``None``, and the vendor module says so in words.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from api.services import episode_ids, episode_staging, evidence, meeting_transcripts as mt
from api.services.id_utils import sanitize_id

TITLE_CAP = 200
TURN_CAP = 12000
MAX_ATTENDEES = 60
#: Kept apart from the summary so the person's own words are never inside a quoted model turn.
OWN_NOTES_HEADING = "Your own notes in {label}"


@dataclass
class Meeting:
    id: str
    title: str = ""
    start: datetime | None = None
    attendees: list[str] = field(default_factory=list)
    lines: list[mt.Line] = field(default_factory=list)
    summary: str = ""
    #: Notes the person typed in their own account: their words (never a model's, never another speaker's).
    own_notes: str = ""


# --- small readers ---------------------------------------------------------------------------------------------------


_HUMAN_DATES = ("%b %d, %Y %I:%M %p", "%B %d, %Y %I:%M %p", "%b %d, %Y, %I:%M %p", "%B %d, %Y, %I:%M %p",
                "%b %d, %Y", "%B %d, %Y", "%Y-%m-%d %H:%M", "%Y-%m-%d")


def when(value) -> datetime | None:
    """A meeting's time from whatever a vendor gives: an ISO string, epoch milliseconds / seconds, or a plain
    ``Oct 6, 2026 2:00 PM`` (read as UTC: no zone is guessed)."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    raw = str(value).strip()
    try:
        n = float(raw)
    except ValueError:
        try:
            at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            at = None
            for fmt in _HUMAN_DATES:
                try:
                    at = datetime.strptime(raw, fmt)
                    break
                except ValueError:
                    continue
            if at is None:
                return None
        return at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    if n <= 0:
        return None
    n = n / 1000 if n > 1e11 else n
    try:
        return datetime.fromtimestamp(n, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def clip(text, cap: int) -> str:
    value = str(text or "").strip()
    return value if len(value) <= cap else value[: cap - 1].rstrip() + "…"


def first(row: dict, *keys: str):
    for key in keys:
        if isinstance(row, dict) and row.get(key) not in (None, "", [], {}):
            return row[key]
    return None


def listed(value) -> list[str]:
    if isinstance(value, str):
        return [line.strip(" -•\t") for line in value.splitlines() if line.strip(" -•\t")]
    if isinstance(value, list):
        out = []
        for v in value:
            text = first(v, "title", "text", "name", "description") if isinstance(v, dict) else v
            if str(text or "").strip():
                out.append(str(text).strip())
        return out
    return []


def names(raw) -> list[str]:
    """Attendees by name only: a dict's ``name`` (or the part of ``Name <address>`` before the address), never an
    address; at most :data:`MAX_ATTENDEES`."""
    items = raw if isinstance(raw, list) else re.split(r",|\n", raw) if isinstance(raw, str) else []
    out: list[str] = []
    for item in items:
        value = first(item, "name", "displayName", "display_name", "fullName") if isinstance(item, dict) else item
        text = re.sub(r"<[^>]*>|\([^)]*\)", "", str(value or ""))
        name = mt.clean_label(text)
        if name and name not in out and len(out) < MAX_ATTENDEES:
            out.append(name)
    return out


_SPOKEN = re.compile(r"^(?:\[(?P<t>\d{1,2}(?::\d{2}){1,2}(?:[.,]\d{1,3})?)\]\s*)?(?P<label>[^:\n\[\]]{1,64}?):\s+(?P<text>.+)$")


def text_lines(text) -> list[mt.Line] | None:
    """A transcript a recorder gave as text. A vendor's transcript reply *is* a transcript, so ``Label: text`` lines
    (optionally ``[00:01:02] Label: text``) are read whenever the first line is one, however short the meeting; any
    other grammar goes to ``meeting_transcripts.parse`` (cues, Hex …). ``[]`` for an empty transcript, ``None`` for
    text that holds no speaker lines."""
    if not isinstance(text, str):
        return None
    rows = [r.strip() for r in text.replace("\r\n", "\n").split("\n") if r.strip()]
    if not rows:
        return []
    if _SPOKEN.match(rows[0]):
        lines: list[mt.Line] = []
        for row in rows:
            m = _SPOKEN.match(row)
            if m is None:
                lines[-1].text += " " + row     # a sentence that ran onto a second line
                continue
            label, said = mt.clean_label(m["label"]), m["text"].strip()
            if lines and lines[-1].label == label:
                lines[-1].text += " " + said
            else:
                lines.append(mt.Line(label, said, mt._seconds(m["t"]) if m["t"] else None))
        return lines
    parsed = mt.parse(text, "transcript.txt")
    if parsed is None:
        return None
    lines = [line for line in parsed.lines if line.text.strip()]
    if not lines or not any(line.label for line in lines):
        return None
    return lines


def segment_lines(segments, *, label_keys=("speaker", "speaker_name", "speakerName", "name"),
                  text_keys=("text", "words", "content"),
                  start_keys=("start", "startTimestamp", "start_time", "startTime", "timestamp")) -> list[mt.Line] | None:
    """Structured transcript segments as speaker lines (consecutive segments by one speaker are one line), or ``None``
    when ``segments`` is not a list of segments at all."""
    if not isinstance(segments, list):
        return None
    lines: list[mt.Line] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        label_raw = first(seg, *label_keys)
        if isinstance(label_raw, dict):
            label_raw = first(label_raw, "name", "display_name", "displayName", "label")
        label = mt.clean_label(label_raw)
        text = str(first(seg, *text_keys) or "").strip()
        if not text:
            continue
        start = first(seg, *start_keys)
        offset = start if isinstance(start, (int, float)) and not isinstance(start, bool) else (
            mt._seconds(start) if isinstance(start, str) and ":" in start else None)
        if lines and lines[-1].label == label:
            lines[-1].text += " " + text
        else:
            lines.append(mt.Line(label, text, float(offset) if offset is not None else None))
    return lines


# --- the XML-like text some servers answer with ----------------------------------------------------------------------


_ATTR = re.compile(r"([\w:-]+)\s*=\s*\"([^\"]*)\"")


def _attrs(raw: str) -> dict[str, str]:
    return {k.lower(): html.unescape(v) for k, v in _ATTR.findall(raw or "")}


def xml_elements(text: str, tag: str) -> list[tuple[dict[str, str], str]]:
    """Every ``<tag …>body</tag>`` in ``text`` (not nested in another of the same tag) as ``(attributes, body)``."""
    out = []
    pattern = re.compile(rf"<{tag}\b(?P<attrs>(?:\s+[\w:-]+\s*=\s*\"[^\"]*\")*)\s*(?:/>|>(?P<body>.*?)</{tag}>)",
                         re.DOTALL | re.IGNORECASE)
    for m in pattern.finditer(text or ""):
        out.append((_attrs(m["attrs"]), m["body"] or ""))
    return out


def xml_child(body: str, tag: str) -> str | None:
    """The text of the first ``<tag>`` inside ``body`` (``None`` when there is none), entities decoded."""
    found = xml_elements(body, tag)
    return html.unescape(found[0][1]).strip() if found else None


# --- the draft -------------------------------------------------------------------------------------------------------


def draft(adapter, meeting: Meeting) -> episode_staging.EpisodeDraft | None:
    """One meeting as one episode (G95). ``adapter`` is the vendor module: its ``LABEL``, ``RECORDER``, ``ORIGIN``,
    ``SOURCE_PREFIX``, ``SCRUB_WRITER`` and ``FORMAT``. ``None`` for a meeting with nothing to keep yet (no transcript,
    no summary and no notes: seen again on a later sync)."""
    key = sanitize_id(meeting.id) if meeting.id else ""
    if not key or not (meeting.lines or meeting.summary.strip() or meeting.own_notes.strip()):
        return None
    label = adapter.LABEL
    start = meeting.start
    turns: list[episode_staging.Turn] = []
    if meeting.summary.strip():
        turns.append(episode_staging.Turn(evidence.quote_markers(clip(mt.summary_text(meeting.summary, label), TURN_CAP)),
                                          "assistant"))
    if meeting.own_notes.strip():
        heading = OWN_NOTES_HEADING.format(label=label)
        turns.append(episode_staging.Turn(evidence.quote_markers(clip(f"{heading}\n{meeting.own_notes.strip()}", TURN_CAP)),
                                          "user"))
    labels: list[str] = []
    for line in meeting.lines[:mt.MAX_TURNS]:
        if line.label and line.label not in labels and len(labels) < mt.MAX_LABELS:
            labels.append(line.label)
        ts = (episode_ids.to_utc_iso(start + timedelta(seconds=line.offset))
              if start is not None and line.offset is not None else None)
        turns.append(episode_staging.Turn(evidence.quote_markers(clip(line.text, TURN_CAP)), mt.marker(line.label), ts))
    record: dict = {"recorder": adapter.RECORDER, "format": adapter.FORMAT, "speakers": labels}
    own = [lab for lab in labels if mt.is_own(lab)]
    if own:
        record["own_labels"] = own          # ruling 52a: only the recorder's own `You` / `Me`
    if meeting.summary.strip():
        record["summary_writer"] = label
    if meeting.own_notes.strip():
        record["own_notes"] = True
    people = [p for p in meeting.attendees if p][:MAX_ATTENDEES]
    if people:
        record["attendees"] = people
    title = " ".join(str(meeting.title or "").split())
    out = episode_staging.EpisodeDraft(
        title=clip(title or "Meeting", TITLE_CAP), source_id=adapter.SOURCE_PREFIX + key,
        source_updated_at=start.isoformat() if start else None,
        timestamp=episode_staging.normalise_timestamp(start.isoformat()) if start else None,
        original_date=episode_ids.id_day(start) if start else None,
        source=adapter.ORIGIN, origin=adapter.ORIGIN, turns=turns, writer=adapter.SCRUB_WRITER,
        extra={"source": adapter.ORIGIN, f"{adapter.RECORDER.replace('-', '_')}_meeting": key, "meeting": record})
    out.redate = False
    return out


__all__ = ["Meeting", "draft", "names", "segment_lines", "text_lines", "when", "xml_child", "xml_elements"]

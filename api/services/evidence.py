"""G118 slice 1 — evidence spans: WHERE in the stored text a belief came from.

The G118 row's first layer, "spans, not copies": a claim records character
offsets into text Cicada already holds — an episode body, or a media page's
stored description — plus a hash of that text, and never a quoted copy. The
bank already has the words; the claim only needs to point. That keeps the
ledger ids-only (G113), keeps a claim's YAML small, and makes staleness
detectable (R2) instead of silently mis-highlighting.

Three writers call :func:`verify`: Stage-1 extraction (the quote the model
says it relied on, against the exact body it chunked — R11), the agentic
write path (an agent citing what the person just said, through
``cicada_write_claim``), and link recon (the surface form it grounded on,
against the media page's prose — R12). One reader, the ``episodes`` router,
calls :func:`source_text` to slice a span back out.

Rails this module enforces rather than documents:

* **Engine-free** (G80): imports ``markdown_parser`` and ``claims`` only (and,
  inside :func:`verify`'s own disk read, ``authorship``'s frontmatter rule). A
  verification is string search over one parsed file.
* **Never fuzzy** (R5): exact, then whitespace-normalised, then
  case-insensitive — and an unlocatable quote becomes ``reasoning``, never a
  guessed span. Provenance must never block memory, so nothing here raises.
* **Only bank text** (G48): :func:`source_path` resolves ids inside the bank
  and refuses anything that is not a bare document id. Transcripts under
  ``~/.claude`` are never opened.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from api.services import markdown_parser
from api.services.claims import EVIDENCE_KINDS, Evidence, strip_claims_block

__all__ = [
    "EVIDENCE_KINDS", "MAX_QUOTE_CHARS", "body_hash", "is_episode_id", "source_path",
    "source_text", "locate", "speaker_kind", "reasoning", "verify", "verify_many",
    "attach_relationship_evidence",
    # G118 slice 2
    "SPAN_CURRENT", "SPAN_GROWN", "SPAN_STALE", "turn_starts", "span_status", "TurnSpan", "turns",
    "turn_stamps", "source_document",
    # G133 / G134 (R-LS7, R-LS2)
    "kind_for", "turn_at", "OVERRIDE_KINDS", "gap_ranges", "mask_gaps", "GAP_KIND",
    # G140 Q-R9
    "media_time",
    # A saved item's own words (2026-10-29)
    "SAVE_KIND", "PERSON_SECTIONS",
    # An agent's saved note (ruling 50, 2026-10-29)
    "AGENT_KIND", "agent_words",
    # Filing labels (2026-10-29)
    "LABEL_FIELDS", "label_ranges", "in_label", "mask_labels",
]

# The longest quote a writer may cite. A longer one is clipped, not refused:
# the clipped head is still a verbatim substring, so the span is simply
# shorter than the writer offered. 240 chars is a sentence or two — enough to
# highlight, small enough that the prompt never asks for a paragraph.
MAX_QUOTE_CHARS = 240

# A source-document id (R3): a bare stem, no separators that could escape the
# bank. `episode_ids.EPISODE_ID_RE` is stricter for episodes; media ids are
# `media-<slug>`; both fit here.
_DOC_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")
_EPISODE_PREFIX = "ep_"

# R4: the turn markers Cicada's own writers produce. Imported conversations
# write `<role>: <text>` per message (`episode_staging.render`, since R-F1
# moved the G20 stager out of the conversations router), roles
# user/assistant/system and `unknown` for a message the export did not
# attribute; `human`/`ai` are accepted for hand-written or third-party episodes. `system` is the person's configured context and
# `unknown` is unattributed, so both count as `user` below — the only way a
# span is labelled the model's is a line that says so.
#
# G140 Q-R9: a `video`/`media` line is what a video said — a watch record's
# cited excerpt (`video [12:34]: …`, `watch_record`). Its `[m:ss]`/`[h:mm:ss]`
# is REQUIRED: "Video:" opens ordinary lines in a person's own messages, and
# reading those as a video's words would be R5 §2 defect 3 in reverse. The six
# original words keep their alternative byte for byte, so no stored episode
# reads differently. `media_time` reads the time back at read time.
_TURN_RE = re.compile(
    r"^(?:(user|human|assistant|ai|system|unknown)"
    r"|(video|media)\s*\[(?P<t>\d{1,2}(?::\d{2}){1,2})\])\s*:",
    re.IGNORECASE,
)
_ASSISTANT_ROLES = frozenset({"assistant", "ai"})
# R-N2 / R-LS7: a meeting utterance is written `speaker:<label>: text` by the
# note-taker adapters (`wispr_flow.speaker_marker`). It is someone other than
# the owner — never `user`, and not `assistant` either (a colleague is not a model).
_SPEAKER_RE = re.compile(r"^speaker:[^:\n]{1,64}:")
# The text Claude extracted from a file the person uploaded, written by the
# chat importer as `attachment [<file name>]:` with every line of the document
# quoted (`> `), so nothing inside it can open a turn. It is `page` evidence —
# the document's words, never the person's (a pasted contract is not "You said").
_ATTACHMENT_RE = re.compile(r"^attachment\s*\[[^\]\n]{1,128}\]\s*:", re.IGNORECASE)
# Ruling 58 (owner, 2026-11-04): what the person said after an export upgraded their chat, as the app's model relayed it
# (`episode_staging.append_relayed`), written `relayed [Claude]: text`. In one episode with their own imported words, so
# no episode-wide override can say it: the marker does. It is `assistant`, the relaying model's words, never `user`.
# Bracketed as `attachment` is, so a stored episode's plain "relayed: ..." line reads as it always did.
_RELAYED_RE = re.compile(r"^relayed\s*\[[^\]\n]{1,64}\]\s*:", re.IGNORECASE)
# G110 gate B2: the one line a captured session's body carries where the
# session cap dropped its middle (`transcript_capture`). It is Cicada's line,
# nobody's words, and it is known ONLY by the episode's own record
# (`capture_gap`, validated by :func:`gap_ranges`) — never inferred from what a
# line says, so a person who pastes the same words keeps them as theirs. Every
# reader takes those ranges as ``gaps``: inside one, ``speaker_kind``/
# ``kind_for`` answer ``gap``; it is its own block in :func:`turns` (the Reader
# labels it, :func:`turn_at` skips it); a span touching it is ``reasoning``
# (:func:`verify`); derived indexes blank it (:func:`mask_gaps`); Sleep masks it
# before chunking and is told about it apart from the conversation.
_GAP_LINE_RE = re.compile(r"^\[Cicada: \d+ turns? (?:from \S+ to \S+ )?were not kept\]$", re.MULTILINE)
GAP_PREFIX = "[Cicada: "
REPLY_GAP_LINE = "[Cicada: part of this reply was not kept]"
GAP_KIND = "gap"
Gaps = tuple  # of (start, end) ranges, ascending
# R-F2 / R-LS7: an episode may declare whose words it holds (a folder file's
# authorship). Only these two values are honoured; anything else falls back to markers.
OVERRIDE_KINDS = frozenset({"user", "assistant"})
# 2026-10-29: a SAVED item (a bookmark, a saved link, a saved-list post, a feed item, a watched day, a tab group) holds
# the page's words — its title, its site, its description — never the person's, except the sections only the person's
# own words fill. It is never stored: `authorship.of` derives it from the episode's own record, and every reader passes
# it as ``override``. Before it, a save had no turn marker, so R4's default read the whole save, the fetched description
# included, as the person's writing (promotion, ruling 42, the Contacts-card rule).
SAVE_KIND = "save"
#: The sections only the person's own words fill on a save: ``saved_why``'s answer, a ``/save`` reason (Telegram, the
#: share sheet), the person's note. Each is a ``user`` block in a save; every other ``## `` section is ``page``.
PERSON_SECTIONS = ("## Why it was saved", "## Saved because", "## User note")
#: Ruling 50 (owner, 2026-10-29): a note an AGENT saved through a tool door (``cicada_save_episode`` over stdio, the
#: remote connector or an agent's shell) holds the agent's words, never the person's. It carries no turn marker, so
#: before this R4's default read it as the person's own writing: its paragraphs were "exchanges in the person's own
#: words" (promotion), its spans ``user`` evidence, and agent notes minted pages. Derived on read like
#: :data:`SAVE_KIND` (``authorship.of``), never stored: every span the markers would give the person (an unmarked line,
#: a ``user:`` line the agent wrote) is ``assistant``; a ``speaker:`` line (the meeting bridge), a timed video line and
#: an ``attachment [..]:`` quote keep their own kind, since none of those is the person either.
AGENT_KIND = "agent"


def agent_words(kind: str) -> str:
    """The kind a span of an agent's saved note takes (:data:`AGENT_KIND`): the person's becomes the agent's."""
    return "assistant" if kind == "user" else kind


class AgentTurns(str):
    """The ``override`` of a captured session in which another agent typed some of the ``user:`` turns (`who_typed`,
    from the episode's own record through ``authorship.of``). Unlike :data:`AGENT_KIND` it says *which*: ``starts`` are
    the offsets of those lines, whose words are ``assistant``; every other turn keeps what its marker says."""

    starts: frozenset[int]

    def __new__(cls, starts):
        made = super().__new__(cls, "agent-turns")
        made.starts = frozenset(starts)
        return made

    def __reduce__(self):
        return (AgentTurns, (sorted(self.starts),))

    @classmethod
    def of(cls, starts) -> "AgentTurns | None":
        """From a stored list, or ``None`` when it names no turn."""
        kept = [v for v in starts or () if isinstance(v, int) and not isinstance(v, bool) and v >= 0]
        return cls(kept) if kept else None


def _typed_by_agent(kind: str, marker: str | None, start: int, override) -> bool:
    return kind == "user" and marker is not None and isinstance(override, AgentTurns) and start in override.starts


def relabel_agent_turns(text: str, override, word: str = "peer") -> str:
    """``text`` with each turn another agent typed opened by ``word`` instead of ``user``, for a reader that sees only the
    text (a model, a private session's copy). The default is as long as ``user``, so every offset stays."""
    if not isinstance(override, AgentTurns):
        return text
    out, at = [], 0
    for start in sorted(override.starts):
        if start >= at and text.startswith("user:", start) and (start == 0 or text[start - 1] == "\n"):
            out += [text[at:start], word]
            at = start + len("user")
    return "".join([*out, text[at:]])


#: ...plus a repeat save's ``## Note`` (``media_ingestor.write_note_episode``): the person's note as written, or an
#: agent's behind its own ``assistant:`` marker, which still wins. Not a PERSON_SECTION for ``history_index``: an
#: agent's note there must never make a list save the person's to read.
_PERSON_HEADINGS = frozenset((*PERSON_SECTIONS, "## Note"))
#: A record's FILING LABELS (owner 2026-10-29): the folder a bookmark or note sits in, the list a reminder is on, the
#: calendar an event is in, the database a Notion page belongs to, the tags a highlight carries. The person typed the
#: name once, to file things — a label, never something they said: a span in one is ``page`` whatever the episode's
#: authorship, and no exchange counts it (`promotion.exchanges`, :func:`mask_labels`). Only in the record's header —
#: the lines Cicada's own writers put above the body (a title, blank lines and ``**Field:**`` lines) — never a line
#: the person typed further down.
LABEL_FIELDS = ("**Folder:**", "**List:**", "**Calendar:**", "**Database:**", "**Tags:**")
_HEADER_FIELD = re.compile(r"^\*\*[^*\n]{1,40}:\*\*")


def label_ranges(text: str) -> list[tuple[int, int]]:
    """``(start, end)`` of each filing label's value in the record's header (:data:`LABEL_FIELDS`), ascending."""
    out: list[tuple[int, int]] = []
    pos = 0
    for line in (text or "").splitlines(keepends=True):
        bare = line.strip()
        if bare and not bare.startswith("# ") and not _HEADER_FIELD.match(bare):
            break   # the body starts: nothing below is a header line
        field = next((f for f in LABEL_FIELDS if line.startswith(f)), None)
        if field is not None:
            out.append((pos + len(field), pos + len(line.rstrip("\r\n"))))
        pos += len(line)
    return out


def in_label(text: str, start: int) -> bool:
    """Does offset ``start`` sit in a filing label's value (:func:`label_ranges`)?"""
    return any(a <= start < b for a, b in label_ranges(text))


def mask_labels(text: str) -> str:
    """``text`` with every filing label's value blanked to spaces (offsets kept): what an exchange counts."""
    ranges = label_ranges(text)
    if not ranges:
        return text or ""
    chars = list(text)
    for a, b in ranges:
        chars[a:b] = " " * (b - a)
    return "".join(chars)


def gap_line(dropped: int, first_at: str | None, last_at: str | None) -> str:
    """The marker for ``dropped`` turns not kept between a session's head and
    its tail (gate B2) — the ONE spelling, so :func:`is_gap_line` reads every
    line the writer wrote."""
    first, last = first_at or last_at, last_at or first_at
    when = f" from {first} to {last}" if first else ""
    return f"[Cicada: {int(dropped)} turn{'' if int(dropped) == 1 else 's'}{when} were not kept]"


def is_gap_line(line: str) -> bool:
    return bool(_GAP_LINE_RE.fullmatch(line or ""))


def _line_at(text: str, at: int) -> tuple[int, int] | None:
    """The whole line starting exactly at ``at`` (a line start), else None."""
    if not isinstance(at, int) or isinstance(at, bool) or not 0 <= at < len(text):
        return None
    if at and text[at - 1] != "\n":
        return None
    end = text.find("\n", at)
    return at, (len(text) if end == -1 else end)


def _session_gap_ranges(frontmatter: dict | None, text: str) -> tuple[tuple[int, int], ...]:
    """The episode's dropped-middle marker as ``((start, end),)``, from its OWN
    record only (gate B2), or ``()``. No ``capture_gap`` → no gap, whatever the
    body's words look like.

    1. ``capture_gap.offset`` names a line start whose line opens with
       ``[Cicada: `` — that whole line, even if it was edited since;
    2. else (an episode written before the offset was stored, or a body an edit
       shifted) the ONE whole line that spells the record's own marker
       (:func:`gap_line` of its ``dropped_turns`` and times);
    3. else ``()`` — a record that matches nothing names no gap."""
    gap = (frontmatter or {}).get("capture_gap")
    text = text or ""
    if not isinstance(gap, dict) or not text:
        return ()
    line = _line_at(text, gap.get("offset"))
    if line and text.startswith(GAP_PREFIX, line[0]):
        return (line,)
    try:
        spelled = gap_line(int(gap.get("dropped_turns")), gap.get("first_dropped_at"), gap.get("last_dropped_at"))
    except (TypeError, ValueError):
        return ()
    hits = [m.span() for m in re.finditer(r"(?m)^" + re.escape(spelled) + r"$", text)]
    return (hits[0],) if len(hits) == 1 else ()


def gap_ranges(frontmatter: dict | None, text: str) -> tuple[tuple[int, int], ...]:
    """Recorded session/reply gaps only; matching words alone never mark a gap.

    Reply gaps require an exact marker at the recorded offset. Unlike legacy
    session gaps they have no spelling fallback: a person can type this line.
    """
    fm = frontmatter or {}
    ranges = list(_session_gap_ranges(fm, text))
    entries = fm.get("reply_gaps")
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        omitted = entry.get("omitted_chars")
        if not isinstance(omitted, int) or isinstance(omitted, bool) or omitted <= 0:
            continue
        line = _line_at(text or "", entry.get("offset"))
        if line and text[line[0]:line[1]] == REPLY_GAP_LINE:
            ranges.append(line)
    return tuple(sorted(set(ranges)))


def mask_gaps(text: str, gaps: Gaps = ()) -> str:
    """``text`` with each of ``gaps`` blanked to spaces of the same length, so a
    derived index keeps exact offsets into the body but never holds the marker's
    words as anyone's (search passages, vector chunks, Sleep's chunks)."""
    if not gaps:
        return text
    out, at = [], 0
    for g0, g1 in sorted(gaps):
        g0, g1 = max(g0, at), min(g1, len(text))
        if g1 <= g0:
            continue
        out.append(text[at:g0])
        out.append(" " * (g1 - g0))
        at = g1
    out.append(text[at:])
    return "".join(out)


GAP_NOTE = "[Cicada's note, not part of the conversation and nobody's words: text here was not captured]"


def label_gaps(text: str, gaps: Gaps = ()) -> str:
    """``text`` for a reader that gets prose, not offsets (an agent reading an
    episode's text): each gap line becomes :data:`GAP_NOTE`, so it can never be
    read as the turn before it. Offsets change — never use this for evidence."""
    for g0, g1 in sorted(gaps or (), reverse=True):
        text = text[:g0] + GAP_NOTE + text[g1:]
    return text


def touches_gap(start: int, end: int, gaps: Gaps = ()) -> bool:
    return any(g0 < end and start < g1 for g0, g1 in gaps or ())


def body_hash(text: str) -> str:
    """R2: ``sha256[:12]`` of the evidence text — same width as the episode
    ``content_hash`` the MCP seam already stamps."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


def is_episode_id(doc_id: str) -> bool:
    return (doc_id or "").startswith(_EPISODE_PREFIX)


def source_path(memory_path: Path | None, doc_id: str) -> Path | None:
    """Resolve a source-document id to its file inside the bank, or ``None``.

    ``ep_*`` lives under ``episodes/``; everything else under ``entities/``
    (R3). An id that is not a bare stem is refused outright — the only text a
    span may index is text Cicada stored (G48), and this is the one place
    that rule is enforced for every reader and writer.
    """
    doc_id = (doc_id or "").strip()
    if memory_path is None or not _DOC_ID_RE.match(doc_id):
        return None
    subdir = "episodes" if is_episode_id(doc_id) else "entities"
    path = Path(memory_path) / subdir / f"{doc_id}.md"
    return path if path.is_file() else None


#: G234: frontmatter on a retired Apple Notes episode (`notes_sync.retire_locked`): the note is locked, so its record is
#: never read back by anything, whatever door asks.
LOCKED_NOTE_KEY = "locked_note"


def source_document(memory_path: Path | None, doc_id: str) -> tuple[dict, str] | None:
    """``(frontmatter, evidence text)`` from ONE parse and the same resolver
    as :func:`source_text`, so the Reader's header and its text can never
    come from two different files (slice 2). ``None`` for an unknown or
    non-bare id. The frontmatter is a copy — it carries an episode's
    ``evidence_kind`` (R-LS7) and its ``turns`` sidecar (R-PB4)."""
    path = source_path(memory_path, doc_id)
    if path is None:
        return None
    try:
        parsed = markdown_parser.parse(path)
    except Exception:
        return None
    if (parsed.frontmatter or {}).get(LOCKED_NOTE_KEY):
        return None   # G234: a locked note's record reads as no document at all
    body = parsed.body if is_episode_id(doc_id) else strip_claims_block(parsed.body)
    return dict(parsed.frontmatter or {}), body


def source_text(memory_path: Path | None, doc_id: str) -> str | None:
    """The evidence text of a document (R1): the parsed body for an episode;
    for an entity page, the body with the ```claims fence stripped — so the
    claim that cites a page never stales its own span by being written."""
    doc = source_document(memory_path, doc_id)
    return None if doc is None else doc[1]


def _pattern(quote: str, *, whole_word: bool, flags: int = 0) -> re.Pattern[str]:
    core = r"\s+".join(re.escape(tok) for tok in quote.split())
    if whole_word:
        core = rf"(?<![A-Za-z0-9]){core}(?![A-Za-z0-9])"
    return re.compile(core, flags)


def _exact_matches(text: str, quote: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    i = text.find(quote)
    while i != -1:
        out.append((i, i + len(quote)))
        i = text.find(quote, i + 1)
    return out


def _first(matches: list[tuple[int, int]], window: tuple[int, int] | None) -> tuple[int, int] | None:
    if window is not None:
        lo, hi = window
        for s, e in matches:
            if s >= lo and e <= hi:
                return (s, e)
    return matches[0] if matches else None


def locate(
    text: str,
    quote: str,
    *,
    window: tuple[int, int] | None = None,
    whole_word: bool = False,
) -> tuple[int, int] | None:
    """R5: find ``quote`` in ``text`` — exact, then whitespace-normalised,
    then case-insensitive — and stop. ``window`` (a Stage-1 chunk) prefers an
    occurrence inside it over the first in the document. ``whole_word``
    refuses a hit inside a longer token ("Go" in "Google") and skips the
    plain-substring rung for the same reason. ``None`` means "not there".
    """
    quote = (quote or "").strip()
    if not quote or not text:
        return None
    if len(quote) > MAX_QUOTE_CHARS:
        quote = quote[:MAX_QUOTE_CHARS].rstrip()
    rungs: list[list[tuple[int, int]]] = []
    if not whole_word:
        rungs.append(_exact_matches(text, quote))
    rungs.append([(m.start(), m.end()) for m in _pattern(quote, whole_word=whole_word).finditer(text)])
    rungs.append([
        (m.start(), m.end())
        for m in _pattern(quote, whole_word=whole_word, flags=re.IGNORECASE).finditer(text)
    ])
    for matches in rungs:
        hit = _first(matches, window)
        if hit is not None:
            return hit
    return None


def _marker(line: str) -> tuple[str, str, int, str | None] | None:
    """``(kind, marker, marker end, time)`` when ``line`` opens a turn, else ``None``.

    The ONE marker grammar in this module (R-PB3): :func:`speaker_kind`,
    :func:`media_time`, :func:`_marker_lines`, :func:`turn_starts`,
    :func:`turns` and :func:`span_status` all read it, so a span's kind, its
    ``t`` and the Reader's turn role can never disagree — including for the
    note-taker ``speaker:`` family (R-LS7), which is ``speaker``, never
    ``user``, and a timed ``video [m:ss]:`` / ``media [h:mm:ss]:`` line
    (G140 Q-R9), which is ``media``. ``marker`` is the R4 role word (or
    ``video``/``media``) lower-cased, or ``speaker:<label>`` as written (a
    label is a name, not a keyword); ``marker end`` is just past the marker's
    colon; ``time`` is the raw ``m:ss`` of a media line, ``None`` otherwise.
    """
    m = _SPEAKER_RE.match(line)
    if m:
        return "speaker", m.group(0)[:-1], m.end(), None
    m = _ATTACHMENT_RE.match(line)
    if m:
        return "page", m.group(0)[:-1].rstrip(), m.end(), None
    m = _RELAYED_RE.match(line)
    if m:
        return "assistant", m.group(0)[:-1].rstrip(), m.end(), None
    m = _TURN_RE.match(line)
    if m:
        if m.group(2):
            return "media", m.group(2).lower(), m.end(), m.group("t")
        role = m.group(1).lower()
        return ("assistant" if role in _ASSISTANT_ROLES else "user"), role, m.end(), None
    return None


def quote_markers(text: str) -> str:
    """Words that may sit after someone's own in one episode: any line that would open a turn is quoted, so a relayed
    "user: I said so" can never read as the person's (the attachment rule). Split as the grammar splits (`splitlines`, so a
    bare CR or a U+2028 opens a line there too) and rejoined on plain newlines, which also survive a read of the file."""
    return "\n".join(f"> {line}" if _marker(line) else line for line in text.splitlines())


def speaker_kind(text: str, start: int, gaps: Gaps = (), *, saved: bool = False) -> str:
    """R4: ``assistant`` when the last turn marker at or before ``start`` is
    the model's, ``speaker`` when it is a note-taker's ``speaker:<label>:``
    line (R-LS7), ``media`` when it is a timed video line (G140); ``user``
    otherwise — including no marker at all, because every marker-less writer
    except a save captures the person's own input. ``saved``
    (:data:`SAVE_KIND`): a saved item is ``page`` outside the person's own
    sections (:data:`PERSON_SECTIONS`) and ``user`` inside one; a turn marker
    inside it still reads as a marker.

    Scans through the END of the line that contains ``start`` (not just
    ``text[:start]``): a marker only ever matches at a line's first column,
    which is at or before ``start`` by construction, so this is exactly "at
    or before" — and it is what makes a quote that begins with
    ``assistant: …`` land on that marker instead of the previous turn's.

    ``gaps`` (gate B2, :func:`gap_ranges`): inside one the answer is ``gap``;
    a line after it that opens no turn goes back to the speaker before it.
    """
    text = text or ""
    start = max(int(start), 0)
    line_end = text.find("\n", start)
    head = text if line_end == -1 else text[:line_end]
    if saved:
        lines = _marker_lines(head, gaps, saved=True)
        return lines[-1][1] if lines else "page"
    if not gaps:
        kind = "user"
        for line in head.splitlines():
            hit = _marker(line)
            if hit:
                kind = hit[0]
        return kind
    lines = _marker_lines(head, gaps)
    return lines[-1][1] if lines else "user"


def _seconds(raw: str | None) -> int | None:
    """``m:ss`` / ``h:mm:ss`` → seconds. Local on purpose: this module
    imports only ``markdown_parser`` and ``claims`` (G80)."""
    if not raw:
        return None
    total = 0
    for part in raw.split(":"):
        if not part.isdigit():
            return None
        total = total * 60 + int(part)
    return total


def media_time(text: str, start: int, override: str | None = None) -> int | None:
    """Seconds into the video for a span on a ``video [m:ss]:`` line (G140
    Q-R9) — read at read time from the marker line at or before ``start``,
    the same line :func:`speaker_kind` reads through the same :func:`_marker`
    grammar, and never stored on the evidence. ``None`` on any other line, and
    ``None`` when the episode's declared ``evidence_kind`` (R-LS7) relabels
    the span — the override wins before per-line markers, so ``t`` exists
    exactly where :func:`kind_for` answers ``media``."""
    if override in OVERRIDE_KINDS:
        return None
    text = text or ""
    start = max(int(start), 0)
    line_end = text.find("\n", start)
    head = text if line_end == -1 else text[:line_end]
    found = None
    for line in head.splitlines():
        hit = _marker(line)
        if hit:
            found = hit
    if found is None or found[0] != "media":
        return None
    return _seconds(found[3])


def kind_now(kind: str, text: str, start: int, override, gaps: Gaps = ()) -> str:
    """The kind of a STORED span as its conversation's record says it today. A ``user`` label is from the night the claim
    was written; since then the turn may have been found to be another agent's (`who_typed`), or the conversation to be an
    agent's saved note or a saved page (``authorship.of``). It is judged by the same rule a new span is
    (:func:`_episode_kind`). Any other stored kind stands; nothing is written."""
    if kind != "user":
        return kind
    now = _episode_kind(text, start, override, gaps)
    return kind if now == GAP_KIND else now   # a line of Cicada's own is no speaker: the label stands


def whose_now(memory_path: Path | None, ev: Evidence) -> str:
    """:func:`kind_now` for one stored span, its conversation found by id: what a rule that acts on "the person's own words"
    asks, so an old label settles nothing. Judged on read, never written: the ledger keeps what it said. The label stands
    when nothing can be read against it: no bank, a conversation that is gone, or a span whose text moved (it is never
    re-anchored), unless the whole conversation is one agent's note. Text the person pasted is :data:`PASTED`."""
    from api.services import authorship, bank_index

    if ev.kind != "user" or not ev.is_span() or memory_path is None or not is_episode_id(ev.episode):
        return ev.kind
    held = bank_index.file(Path(memory_path), "episodes", f"{ev.episode}.md")
    text = held.body() if held is not None else None
    if not text:
        return ev.kind
    override = authorship.of(held.frontmatter)
    if override != AGENT_KIND and span_status(text, end=ev.end, hash=ev.hash) == SPAN_STALE:
        return ev.kind
    gaps = gap_ranges(held.frontmatter, text)
    kind = kind_now(ev.kind, text, ev.start, override, gaps)
    return PASTED if kind == "user" and in_paste(text, ev.start, gaps) else kind


#: What :func:`whose_now` answers for words the person pasted into their own message: someone else's, or another agent's,
#: until they say otherwise. That they pasted it stays on record (the stored kind, the Reader); no rule settles on it.
PASTED = "pasted"


def in_paste(text: str, start: int, gaps: Gaps = ()) -> bool:
    """Does ``start`` stand inside a ``<pasted_content>`` block of its own turn? One left open runs to the turn's end."""
    from api.services import who_typed

    turn = next((t for t in reversed(turns(text, gaps=gaps)) if t.start <= start), None)
    return turn is not None and any(m.start() <= start - turn.start < m.end()
                                    for m in who_typed._PASTE.finditer(text[turn.start:turn.end]))


def kind_for(doc_id: str, text: str, start: int, override: str | None = None, gaps: Gaps = ()) -> str:
    """The one evidence-kind decision (R-LS7): ``page`` for an entity document;
    for an episode, its declared ``evidence_kind`` when it is one of
    :data:`OVERRIDE_KINDS`, else the turn marker at ``start``."""
    return _episode_kind(text, start, override, gaps) if is_episode_id(doc_id) else "page"


def _episode_kind(text: str, start: int, override: str | None, gaps: Gaps) -> str:
    if in_label(text, start):
        return "page"                   # a filing label is never anyone's words (owner 2026-10-29)
    kind = speaker_kind(text, start, gaps, saved=override == SAVE_KIND)
    if kind == GAP_KIND:
        return kind                     # gate B2: no declared authorship covers Cicada's own line
    if override == AGENT_KIND:
        return agent_words(kind)        # ruling 50: an agent's saved note is never the person's words
    if kind == "user" and isinstance(override, AgentTurns):
        line_end = text.find("\n", max(int(start), 0))
        opened = [ln for ln in _marker_lines(text if line_end == -1 else text[:line_end], gaps) if ln[2] is not None
                  and ln[1] != GAP_KIND]
        return "assistant" if opened and opened[-1][0] in override.starts else kind
    return override if override in OVERRIDE_KINDS else kind


def _marker_lines(text: str, gaps: Gaps = (), *,
                  saved: bool = False) -> list[tuple[int, str, str | None, int, str | None]]:
    """``(line start, kind, marker, content start, time)`` for every
    turn-marker line — ``time`` is the raw ``m:ss`` of a timed video line
    (G140 Q-R9), ``None`` for every other marker.

    The SAME lines :func:`speaker_kind` treats as turn boundaries — same
    :func:`_marker` grammar, same ``splitlines`` — so a turn's role and a
    span's kind can never disagree (slice 2, R-PB3: one parser, server-side).
    ``content start`` skips the marker and the spaces after it, so no client
    runs a regex of its own. Ascending by construction.

    ``gaps`` (gate B2): a line starting a gap range is a ``gap`` entry whose
    content is the whole line; a following line that opens no turn resumes the
    speaker before the gap (marker ``None``), so nothing after the marker is
    ever read as the gap's.

    ``saved`` (:data:`SAVE_KIND`): every ``## `` heading line is a boundary
    too, with marker ``None`` — a :data:`PERSON_SECTIONS` heading opens a
    ``user`` block whose content starts on the next line, any other heading a
    ``page`` block. A saved item's text before its first heading is ``page``.
    """
    out: list[tuple[int, str, str | None, int, str | None]] = []
    starts = {g0 for g0, _ in gaps or ()}
    pos = 0
    before = "page" if saved else "user"
    after_gap = False
    for line in (text or "").splitlines(keepends=True):
        if pos in starts:
            out.append((pos, GAP_KIND, GAP_KIND, pos, None))
            after_gap = True
        elif saved and line.startswith("## "):
            before = "user" if line.strip() in _PERSON_HEADINGS else "page"
            out.append((pos, before, None, pos + len(line), None))
            after_gap = False
        else:
            hit = _marker(line)
            if hit:
                kind, marker, content, raw_t = hit
                while content < len(line) and line[content] in " \t":
                    content += 1
                out.append((pos, kind, marker, pos + content, raw_t))
                before = kind
            elif after_gap:
                out.append((pos, before, None, pos, None))
            after_gap = False
        pos += len(line)
    return out


def turn_starts(text: str) -> list[int]:
    """Offsets of every turn-marker line, ascending (R-PB3)."""
    return [start for start, *_ in _marker_lines(text)]


@dataclass
class TurnSpan:
    """One turn of a document, as offsets into its evidence text (slice 2).

    ``start`` is the first character of the turn's marker line (``user: …``),
    or of the document for a block before any marker; ``content_start`` skips
    the marker and the spaces after it; ``end`` is exclusive and stops before
    the newline that separates it from the next turn. ``role`` is exactly what
    :func:`kind_for` answers inside the turn (``user`` | ``assistant`` |
    ``speaker`` | ``media``), or ``page`` for an entity page. ``marker`` is the
    word as written, lower-cased — ``system``/``unknown`` count as the person
    under R4 and the Reader may say so — or ``speaker:<label>`` as written for
    a note-taker line (R-LS7), and ``None`` for a block with no marker line.
    ``ts``/``speaker`` come only from a stored ``turns`` sidecar entry at
    exactly ``start`` (a fragment resuming after a recorded gap reuses the
    original turn's stored stamp): a time is never inferred (§4.4). ``t`` is the seconds
    into the video for a ``video [m:ss]:`` turn (G140 Q-R9) — derived from the
    marker, never stored, and ``None`` whenever the turn's role is not
    ``media`` (so :func:`media_time` agrees at every offset).
    """

    index: int
    start: int
    content_start: int
    end: int
    role: str
    marker: str | None = None
    ts: str | None = None
    speaker: str | None = None
    t: int | None = None


def turns(text: str, *, page: bool = False, stamps: dict[int, dict] | None = None,
          override: str | None = None, gaps: Gaps = ()) -> list[TurnSpan]:
    """The document as turns (R-PB3, R-PB5) — the marker lines
    :func:`speaker_kind` reads, so a turn's ``role`` and a span's ``kind``
    never disagree (``test_turns_agree_with_speaker_kind_at_every_offset``).

    A page is one ``page`` block. An episode with no marker at all (a legacy
    MCP note, a Telegram capture) is one ``user`` block — never an error — and
    text before the first marker is its own block under R4's default.
    ``override`` is the episode's declared ``evidence_kind`` (R-LS7): when it
    is one of :data:`OVERRIDE_KINDS` every turn carries it, exactly as
    :func:`kind_for` labels every span in that episode. :data:`SAVE_KIND` (a
    saved item, ``authorship.of``) splits it at its ``## `` sections: ``page``
    blocks, and one ``user`` block per section of the person's own.
    :data:`AGENT_KIND` (an agent's saved note, ruling 50) keeps its markers but
    every turn that would be the person's is ``assistant``. :class:`AgentTurns` (a captured session another agent typed
    into, `who_typed`): the turns it names are ``assistant``, the rest as marked.
    """
    text = text or ""
    if not text:
        return []
    if page:
        return [TurnSpan(index=1, start=0, content_start=0, end=len(text), role="page")]
    stamps = stamps or {}
    forced = override if override in OVERRIDE_KINDS else None
    saved = override == SAVE_KIND
    blocks: list[tuple[int, str, str | None, int, str | None]] = list(_marker_lines(text, gaps, saved=saved))
    if not blocks or blocks[0][0] > 0:
        blocks.insert(0, (0, "page" if saved else "user", None, 0, None))
    out: list[TurnSpan] = []
    previous_stamp = {}
    by_agent = False
    for i, (start, kind, marker, content_start, raw_t) in enumerate(blocks):
        nxt = blocks[i + 1][0] if i + 1 < len(blocks) else len(text)
        end = start + len(text[start:nxt].rstrip("\r\n"))
        stamp = stamps.get(start) or {}
        # The fragment after a recorded reply gap belongs to the same turn.
        if kind != GAP_KIND:
            if marker is None and i and blocks[i - 1][1] == GAP_KIND:
                stamp = previous_stamp
            else:
                previous_stamp = stamp
        if marker is not None and kind != GAP_KIND:
            by_agent = _typed_by_agent(kind, marker, start, override)   # a fragment after a gap keeps its turn's answer
        role = kind if kind == GAP_KIND else (forced or (
            agent_words(kind) if override == AGENT_KIND or by_agent else kind))
        out.append(TurnSpan(
            index=i + 1, start=start, content_start=min(content_start, end), end=end,
            role=role, marker=marker, ts=stamp.get("ts"), speaker=stamp.get("speaker"),
            t=_seconds(raw_t) if role == "media" else None,
        ))
    return out


def turn_stamps(frontmatter: dict | None) -> dict[int, dict]:
    """The ``turns: [{offset, ts, speaker}]`` sidecar (R-PB4), keyed by offset.

    Written by ONE writer, ``episode_staging`` — the chat importer (through the
    router's compat wrappers), every Local-sources draft (a watched folder, a
    Wispr Flow meeting or dictation day), and since G141 PJ-4 the Stop hook
    (through ``stamps_for``) — which IS the coordination contract. Tolerant by
    design: a Stop-hook episode written before PJ-4 holds ``turns: <count>``,
    an int that reads as no stamps;
    a malformed or duplicate entry is skipped, never raised. ``ts``/``speaker``
    pass through verbatim (``None`` when absent) — nothing here infers a time.
    """
    raw = (frontmatter or {}).get("turns")
    if not isinstance(raw, list):
        return {}
    out: dict[int, dict] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            offset = int(entry.get("offset"))
        except (TypeError, ValueError):
            continue
        if offset < 0 or offset in out:
            continue
        ts, speaker = entry.get("ts"), entry.get("speaker")
        out[offset] = {
            "ts": str(ts) if ts not in (None, "") else None,
            "speaker": str(speaker) if speaker not in (None, "") else None,
        }
    return out


def turn_at(text: str, start: int, stamps: dict[int, dict] | None, gaps: Gaps = (), *,
            spans: list[TurnSpan] | None = None) -> dict | None:
    """Which turn a span starts in (R-LS2): ``{number, of, ts, speaker}``, or
    ``None`` when the episode stores no ``turns`` sidecar (written before it
    existed, or nothing it holds had a time). ``number``/``of`` count the
    turns :func:`turns` reads — a gate-B2 ``gap`` block is not a turn and is
    skipped, and a resumed reply fragment is part of the preceding turn
    (the Reader's block ``index`` still counts blocks);
    ``ts`` is the sidecar entry at exactly that turn's start and ``speaker``
    falls back to the turn's own written marker — never an inferred value.
    Computed at read, never stored on a claim. ``spans``: this document's :func:`turns` with these stamps and gaps,
    for a caller that asks about many places in one document."""
    if not stamps:
        return None
    # Gate B2: the gap marker is a block, not a turn — never counted or landed on.
    spans = turns(text, stamps=stamps, gaps=gaps) if spans is None else spans
    hit, number = None, 0
    count = 0
    for i, t in enumerate(spans):
        if t.role == GAP_KIND:
            if t.start <= start < t.end:
                return None
            continue
        resumed = t.marker is None and i and spans[i - 1].role == GAP_KIND
        if not resumed:
            count += 1
        if t.start <= start and not resumed:
            hit, number = t, count
    if hit is None:
        return None
    return {"number": number, "of": count, "ts": hit.ts, "speaker": hit.speaker or hit.marker}


# G118 slice 2 (design amendment A7) — what a stored span's hash says about the
# text it is read against NOW. `grown` is exact: the offsets still index the
# words that were cited, so it highlights; `stale` never does (§4.9).
SPAN_CURRENT = "current"
SPAN_GROWN = "grown"
SPAN_STALE = "stale"


def span_status(
    text: str,
    *,
    end: int,
    hash: str | None,  # noqa: A002 - the field's own name
    appendable: bool = True,
) -> str:
    """A7 (amends slice-1 R2): is a span minted against ``hash`` still exact here?

    Slice 1 compared the stored hash with the WHOLE current text, so every
    span in a conversation that continued after Sleep read ``stale``: the Stop
    hook rewrites a session's one episode in place with appended turns
    (``transcript_capture.capture_transcript``), G20 rewrites a grown chat
    export the same way, and ``transcript_extract.SESSION_CAP_CHARS`` keeps a
    stable head precisely so those offsets do not move (past the cap, the tail
    after the gap marker moves in blocks — a span there reads ``stale`` once it
    slides, the cost gate B2 accepted). So when the whole text
    does not match, try every prefix that ends at the newline just before a
    turn-marker line and still covers the span (``cut >= end``): if one hashes
    to ``hash``, the cited text is byte-identical and the answer is ``grown``.

    One incremental pass (``update`` + ``copy``), so it costs O(len) however
    many turns there are. Exact — a 48-bit hash over a string that was once
    the whole body — and never fuzzy. ``appendable=False`` for a ``page``
    document: a description is rewritten, not appended, so a prefix match
    there would be a coincidence. No ``hash`` means nothing to be stale
    against: ``current`` (slice-1 R2).
    """
    if not hash:
        return SPAN_CURRENT
    text = text or ""
    if body_hash(text) == hash:
        return SPAN_CURRENT
    if not appendable:
        return SPAN_STALE
    digest = hashlib.sha256()
    pos = 0
    for start in turn_starts(text):
        cut = start - 1
        if cut < 0 or text[cut] != "\n":
            continue
        digest.update(text[pos:cut].encode("utf-8"))
        pos = cut
        if cut >= end and digest.copy().hexdigest()[:12] == hash:
            return SPAN_GROWN
    return SPAN_STALE


def reasoning(doc_id: str = "", *, hash: str = "") -> Evidence:  # noqa: A002 - the field's own name
    """R6: the contributor cited itself. ``hash`` is kept when the document
    was readable so a viewer can still open it."""
    return Evidence(episode=(doc_id or "").strip(), start=-1, end=-1, kind="reasoning", hash=hash)


def verify(
    memory_path: Path | None,
    doc_id: str,
    quote: str,
    *,
    text: str | None = None,
    window: tuple[int, int] | None = None,
    whole_word: bool = False,
    kind_override: str | None = None,
    gaps: Gaps | None = None,
) -> Evidence:
    """Turn a cited quote into an :class:`Evidence` — a span when the quote is
    in the document, ``reasoning`` when it is not. Never raises.

    ``text`` short-circuits the disk read when the caller already holds the
    evidence text (Stage 1 holds the body it chunked — R11). Kind is the
    speaker for an episode and ``page`` for an entity document.
    ``gaps`` (gate B2) are the episode's own gap ranges (:func:`gap_ranges`):
    read from its frontmatter when the document is read here, passed by a
    caller that holds the text (Stage 1).
    ``kind_override`` (R-LS7) is the episode's ``evidence_kind`` when the caller
    already holds the text (Stage 1); without ``text`` it is read from the
    document's own frontmatter.
    """
    doc_id = (doc_id or "").strip()
    if not doc_id:
        return reasoning("")
    if text is None:
        doc = source_document(memory_path, doc_id)
        if doc is None:
            return reasoning(doc_id)
        fm, text = doc
        if kind_override is None:
            from api.services import authorship   # data only: whose words the record says the episode holds
            kind_override = authorship.of(fm)
        if gaps is None:
            gaps = gap_ranges(fm, text)
    digest = body_hash(text)
    span = locate(text, quote, window=window, whole_word=whole_word)
    if span is None:
        return reasoning(doc_id, hash=digest)
    start, end = span
    kind = kind_for(doc_id, text, start, kind_override, gaps or ())
    if kind == GAP_KIND or touches_gap(start, end, gaps):
        # Gate B2: the dropped-middle marker is Cicada's line, not anyone's words.
        return reasoning(doc_id, hash=digest)
    return Evidence(episode=doc_id, start=start, end=end, kind=kind, hash=digest)


def verify_many(memory_path: Path | None, items: Iterable | None) -> list[Evidence]:
    """The agent-write shape: ``[{episode, quote}, ...]`` → deduped evidence.
    Entries without an ``episode`` or that are not mappings are skipped — an
    agent's malformed citation must not fail its claim. An optional
    ``window: [start, end]`` per item is an internal hint for writers that
    know which section the words are in (the Telegram ``saved-because``
    claim, R13); the MCP schema does not advertise it and an agent passing
    it is harmless."""
    out: list[Evidence] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        doc_id = str(item.get("episode") or "").strip()
        if not doc_id:
            continue
        raw_window = item.get("window")
        window: tuple[int, int] | None = None
        if isinstance(raw_window, (list, tuple)) and len(raw_window) == 2:
            try:
                window = (int(raw_window[0]), int(raw_window[1]))
            except (TypeError, ValueError):
                window = None
        ev = verify(memory_path, doc_id, str(item.get("quote") or ""), window=window)
        if ev not in out:
            out.append(ev)
    return out


def attach_relationship_evidence(
    rel: dict, episode_id: str, body: str, *, window: tuple[int, int] | None = None,
    kind_override: str | None = None, gaps: Gaps = (),
) -> None:
    """Stage 1: consume ``rel["evidence_quote"]`` and set ``rel["evidence"]``.

    The quote is POPPED, not kept — spans, not copies, holds even for the
    transient extraction dict. ``body`` is the full episode content
    ``extract`` chunked (R11), so offsets land in the stored body and the
    hash is the stored hash without a second read. Mutates in place.
    """
    quote = rel.pop("evidence_quote", None)
    ev = verify(None, episode_id, str(quote or ""), text=body, window=window,
                kind_override=kind_override, gaps=gaps)
    rel["evidence"] = [ev.to_dict()]

"""Hook-driven transcript capture: validate, extract, write one episode per
session (G105 R2, R3, R10, R12, R13).

The hook (``api/hooks/capture.py``) forwards the harness's own stdin JSON;
THIS module is the only place a transcript is opened, and only after the
path has been proven to be the file the harness just named for the session
that just ended: under that harness's known root after symlink resolution,
a ``.jsonl`` regular file, within the size cap, and — for Claude Code —
named exactly ``<session_id>.jsonl`` (the same key the MCP seam's
``isfile()`` resumability check uses, ``session_stats.py:72``). Anything
else is refused with an enum reason and never read. That is the G48 rail
restated: transcripts are not a corpus Cicada mines; the one that just
ended is a stream intake, and what enters the bank is what the extractor
keeps.

Writes mirror the conversation importer byte-for-byte (``conversations.py``
``_stage_episodes`` / ``_update_episode_in_place``): the body is
``role: text`` lines, the hash is ``sha256(body)[:12]``, and a grown session
rewrites the same file with ``processed: false`` so Sleep re-consolidates
exactly one episode (the G104-safe path). Ids and stamps come from
``episode_ids`` (G114). No LLM anywhere.

Each turn's own time rides in G118's sidecar ``turns: [{offset, ts, speaker}]``
(G141 PJ-4, R-PJ16), written by ``episode_staging.stamps_for`` — the body here
is that module's line shape byte for byte — outside the hash, the last key,
head-stable at 500. The episode ``timestamp`` stays the session's start, so a
session resumed over three days keeps one id while its day-3 turns read day 3.
Round 4 (C1): an agent turn's entry also carries `model`/`effort` when the
transcript (or, for the last reply, the Stop hook) recorded them.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from loguru import logger

from api.services import (
    agent_turns, capture_commit, continuity_sessions, demo_guard, episode_delete, episode_ids, episode_staging, episode_title, evidence,
    markdown_parser, sensitive_flags, session_stats, telemetry,
)
from api.services.transcript_extract import HARNESSES, Conversation, extract
from api.services import private_store

#: 256 MiB. The largest transcript seen on the author's machine during the
#: 2026-09-03 schema peek was 85 MB; the cap is a ceiling against a runaway
#: file, not a budget.
MAX_TRANSCRIPT_BYTES = 256 * 1024 * 1024
TITLE_MAX = episode_title.TITLE_MAX
CAPTURE_KIND = "transcript"
PRODUCT = episode_title.PRODUCT

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,127}$")
_lock = threading.Lock()
# resolved episodes dir -> :class:`_SessionIndex`, so finding a session's episode never reads every episode file
# again. Keyed by the episodes dir because the active bank can change under a running backend
# (``POST /banks/{name}/activate``) — a key without it would hand one bank's episode path to another bank's capture
# (plan critic 2026-09-03: the un-keyed cache also bled across the test suite's tmp banks). A hit is re-verified by
# parsing the one file — it must still be a transcript episode for this session, since a bank rename, duplicate or
# restore can leave a stale path behind.
_episode_cache: dict[str, "_SessionIndex"] = {}
_episode_cache_guard = threading.Lock()

_FM_SESSION_RE = re.compile(r"^session_id:[ \t]*['\"]?([^'\"\r\n]*?)['\"]?[ \t]*$", re.M)
_FM_KIND_RE = re.compile(r"^capture_kind:[ \t]*['\"]?([^'\"\r\n]*?)['\"]?[ \t]*$", re.M)


def _head_session(fp: Path) -> str | None:
    """The ``session_id`` of a transcript episode, read from its frontmatter's top-level lines (a regex, never a YAML
    parse), or ``None`` when the file is no transcript episode. A lookup confirms a hit with a real parse."""
    text = private_store.read_text(fp, errors="replace")
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    head = text[: end if end != -1 else len(text)]
    kind = _FM_KIND_RE.search(head)
    if kind is None or kind.group(1).strip() != CAPTURE_KIND:
        return None
    sid = _FM_SESSION_RE.search(head)
    return sid.group(1).strip() if sid else None


class _SessionIndex:
    """One episodes dir's ``session_id -> files`` map, kept current by a stat of each file (≈30 ms at 8,700 files):
    only a file that is new or whose mtime/size moved is read again. Before it, every new session's first Stop read
    every episode in full under the capture lock — 0.45 s warm, 1.4 s cold at 8,700 episodes, serialised across every
    session firing at once (7-9 s answers measured 2026-10-29, the hook's 3 s timeout)."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[int, int, str | None]] = {}   # name -> (mtime_ns, size, session_id)
        self.found: dict[str, str] = {}   # session_id -> the name a lookup or a create last returned
        self.lock = threading.Lock()

    def refresh(self, episodes_dir: Path) -> None:
        with self.lock:
            seen: dict[str, tuple[int, int, str | None]] = {}
            try:
                # In bulk (`folder_list`): a `stat` a file held every capture up for seconds beside a busy thread.
                listing = private_store.listing(episodes_dir, (".md",))
            except OSError:
                self.files = {}
                return
            for name, stamp in listing.items():
                if not name.startswith("ep_"):
                    continue
                old = self.files.get(name)
                if old is not None and old[:2] == stamp:
                    seen[name] = old
                    continue
                try:
                    sid = _head_session(Path(episodes_dir) / name)
                except OSError:
                    continue
                seen[name] = (*stamp, sid)
            self.files = seen

    def candidates(self, session_id: str) -> list[str]:
        return sorted(name for name, (_m, _s, sid) in self.files.items() if sid == session_id)


def _session_index(episodes_dir: Path) -> _SessionIndex:
    key = str(episodes_dir.resolve())
    with _episode_cache_guard:
        index = _episode_cache.get(key)
        if index is None:
            index = _episode_cache[key] = _SessionIndex()
        return index


class TranscriptRefused(Exception):
    """A path the endpoint will not open. ``reason`` is one of
    ``bad_harness | bad_session_id | outside_root | not_jsonl | not_a_file |
    too_large | stem_mismatch`` — an enum, so the ledger row and the 400
    body never carry the offending path itself."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def harness_root(harness: str) -> Path:
    """Where each harness keeps its transcripts. A function (not a constant)
    so tests can point it at ``tmp_path``; never derived from a request."""
    if harness == "claude-code":
        return session_stats.transcripts_root()
    if harness == "codex":
        return Path.home() / ".codex" / "sessions"
    if harness == "antigravity":
        return Path.home() / ".gemini"
    raise TranscriptRefused("bad_harness")


#: Antigravity keeps one data folder per surface under ``~/.gemini`` — the CLI (``agy``), the desktop app and the IDE
#: (its hook reference, read 2026-11-30) — and each conversation's log in its own ``brain/<conversation id>`` folder.
ANTIGRAVITY_APPS = ("antigravity-cli", "antigravity", "antigravity-ide")
#: The compact log and the full one; the CLI's hook names the full one (agy 1.5.18), the docs the compact one.
ANTIGRAVITY_LOGS = ("transcript_full.jsonl", "transcript.jsonl")


def _antigravity_log(root: Path, path: Path, sid: str) -> Path:
    """R2 for Antigravity: ``<root>/<app>/brain/<sid>/.system_generated/logs/<log>`` exactly, nothing deeper or
    shallower, the session id the conversation's own folder. The compact log is read as its full sibling when that
    exists (same folder, same checks): the compact one cuts long steps, and a cut person turn would be stored cut."""
    parts = path.relative_to(root).parts
    if (len(parts) != 6 or parts[0] not in ANTIGRAVITY_APPS or parts[1] != "brain" or parts[2] != sid
            or parts[3:5] != (".system_generated", "logs") or parts[5] not in ANTIGRAVITY_LOGS):
        raise TranscriptRefused("stem_mismatch")
    full = path.with_name(ANTIGRAVITY_LOGS[0])
    if path.name != full.name and full.is_file() and not full.is_symlink():
        return full
    return path


def validate_transcript_path(harness: str, session_id: str, raw_path: str) -> Path:
    """R2: prove the path is the harness's own transcript for this session.

    Order matters: ``resolve(strict=True)`` first so a symlink planted inside
    the root that points elsewhere is judged by where it lands, not where it
    sits; the root check before anything that would stat or open the target;
    the size check last because it is the only step that touches the file.
    """
    if harness not in HARNESSES:
        raise TranscriptRefused("bad_harness")
    sid = (session_id or "").strip()
    if not _SESSION_ID_RE.match(sid):
        raise TranscriptRefused("bad_session_id")
    root = harness_root(harness).expanduser().resolve()
    try:
        path = Path(raw_path or "").expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise TranscriptRefused("not_a_file")
    if not path.is_relative_to(root):
        raise TranscriptRefused("outside_root")
    if path.suffix != ".jsonl":
        raise TranscriptRefused("not_jsonl")
    if not path.is_file():
        raise TranscriptRefused("not_a_file")
    if harness == "claude-code" and path.stem != sid:
        raise TranscriptRefused("stem_mismatch")
    if harness == "codex" and sid not in path.name:
        raise TranscriptRefused("stem_mismatch")
    if harness == "antigravity":
        path = _antigravity_log(root, path, sid)
    if path.stat().st_size > MAX_TRANSCRIPT_BYTES:
        raise TranscriptRefused("too_large")
    return path


#: G110 slice 1a: how many final turns carry exact offsets in `tail_turns`.
TAIL_TURNS = 8
#: G110: the capture metadata this writer owns, kept out of `content_hash` and
#: always before `turns` (which stays the last key, R-PB4), so the continuity
#: index reads them from an episode's head.
META_KEYS = ("last_turn_at", "turn_count", "capture_gap", "capture_flags", "reply_gaps", "tail_turns",
             # G253 (ruling 92, `chat_marks`): who is talking — counts and salted hashes, never words.
             "prompt_sources", "prompt_marks", "sent_marks", "sent_whole",
             # G118 slice 3: each Cicada tool call and the offset of the person turn that began it — ids, enums, offsets.
             "agent_calls",
             # `who_typed`: the offsets of the `user:` lines another agent typed.
             "typed_by_agent",
             # G264: the session's own name (`claude -n`, `/rename`): an agent's label, which Stage 1 never makes a page.
             "session_name")


def capture_meta(conv: Conversation, body: str) -> dict:
    """Where capture stopped, for the next session (G110 slice 1a, plan C7):

    * ``last_turn_at`` — the last KEPT turn's own time (absent when untimed);
    * ``turn_count`` — kept turns;
    * ``tail_turns`` — the last ``TAIL_TURNS`` kept turns as ``{offset,
      speaker, at?}`` with exact offsets into the body (``_body``'s join), so a
      reader never guesses turn boundaries from text — the G118 sidecar stops
      at 500 entries and skips untimed turns;
    * ``capture_gap`` — only while the session cap dropped the middle (gate
      B2): how many turns, and the first and last of their times;
    * ``reply_gaps`` — recorded offsets/counts for clipped final replies;
    * ``capture_flags`` — a kept person turn looks like a Cicada note (counted,
      kept, disclosed), or the first request exceeded its cleaned 16k cap."""
    meta: dict = {}
    if conv.turns and conv.turns[-1].ts:
        meta["last_turn_at"] = _utc(conv.turns[-1].ts)
    meta["turn_count"] = len(conv.turns)
    if conv.gap is not None:
        meta["capture_gap"] = {**_gap_meta(conv), "offset": _gap_offset(conv)}
    note_like = int(conv.summary.get("note_like_turns") or 0)
    if note_like:
        meta["capture_flags"] = {"note_like_turns": note_like}
    if conv.summary.get("first_request_clipped"):
        meta.setdefault("capture_flags", {})["first_request_clipped"] = True
    offsets = _turn_offsets(conv)
    reply_gaps = [{**t.reply_gap, "offset": offsets[i] + len(t.role) + 2 + t.reply_gap["offset"]}
                  for i, t in enumerate(conv.turns) if t.reply_gap]
    if reply_gaps:
        meta["reply_gaps"] = reply_gaps
    tail = []
    for i in range(max(0, len(conv.turns) - TAIL_TURNS), len(conv.turns)):
        entry = {"offset": offsets[i], "speaker": conv.turns[i].role}
        if conv.turns[i].ts:
            entry["at"] = _utc(conv.turns[i].ts)
        tail.append(entry)
    meta["tail_turns"] = tail
    if conv.prompt_sources:
        meta["prompt_sources"] = dict(sorted(conv.prompt_sources.items()))
    if conv.prompt_marks:
        meta["prompt_marks"] = list(conv.prompt_marks)
    if conv.sent_marks:
        meta["sent_marks"] = list(conv.sent_marks)
        meta["sent_whole"] = list(conv.sent_whole)
    if calls := _calls_meta(conv, offsets):
        meta["agent_calls"] = calls
    if conv.session_name:
        meta["session_name"] = conv.session_name
    return meta


def _calls_meta(conv: Conversation, offsets: list[int]) -> list[dict]:
    """G118 slice 3 (trigger traces): ``[{call, tool, by, at?}]``, oldest first — a Cicada tool call's harness id, the
    tool, who began the turn it was made in (``transcript_extract.Call.by``) and, when that turn is a person's turn the
    body keeps, where its line starts. A turn the session cap dropped has no ``at``; the words are never copied."""
    where = {id(t): offsets[i] for i, t in enumerate(conv.turns)}
    out = []
    for c in conv.calls or []:
        entry = {"call": c.call, "tool": c.tool, "by": c.by}
        if c.turn is not None and id(c.turn) in where:
            entry["at"] = where[id(c.turn)]
        out.append(entry)
    return out


def _apply_meta(fm: dict, meta: dict, continues: str | None, workspace: dict | None = None) -> bool:
    """Write ``meta`` into ``fm`` (absent keys removed) and stamp
    ``continues`` once. True when anything changed. ``continues`` is never
    rewritten once set (plan C1: first write wins, bounded to one id)."""
    before = {k: fm.get(k) for k in (*META_KEYS, "continues", "workspace_identity")}
    for key in META_KEYS:
        if key in meta:
            fm[key] = meta[key]
        else:
            fm.pop(key, None)
    if continues and not fm.get("continues"):
        fm["continues"] = continues
    if workspace is not None:
        from api.services import workspace_identity
        if workspace_identity.current(workspace, fm.get("project_dir")):
            fm["workspace_identity"] = workspace
        else:
            fm.pop("workspace_identity", None)
    return before != {k: fm.get(k) for k in (*META_KEYS, "continues", "workspace_identity")}


def _continues(memory_path: Path, harness: str, session_id: str, bank_paths) -> str | None:
    """The one episode Cicada pointed this session at (registry ``continues``),
    or None. Read only when the caller passed the configured banks (the
    registry's every-bank guard needs them)."""
    if bank_paths is None:
        return None
    row = continuity_sessions.get(memory_path, harness, session_id, bank_paths=bank_paths) or {}
    return row.get("continues") or None


#: Fix round 1 (review blocker 2): the transcript bytes the write that produced
#: this body had read — outside `content_hash`, before `turns`.
EXTENT_KEY = "transcript_bytes"


def _stored_extent(fm: dict) -> int | None:
    v = fm.get(EXTENT_KEY)
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _superseded(fm: dict, read_bytes: int, path: Path | None, size: int | None = None) -> bool:
    """True when this capture's read is OLDER than what the episode stores:
    it read fewer transcript bytes, and the file now holds at least the stored
    extent — so a newer capture really saw more. Checked under the writer lock.
    A file that truly shrank (replaced, not grown) is never "superseded", so a
    session cannot get stuck; neither windowed turn counts nor body hashes nor
    hook order decide this."""
    stored = _stored_extent(fm)
    if stored is None or read_bytes >= stored:
        return False
    if size is not None:
        # A session read on another machine (G181 phase 2): the client stats its own file when it sends, and the
        # server never opens a path a client names.
        return size >= stored
    try:
        return path.stat().st_size >= stored
    except OSError:
        return False


@dataclass
class CaptureResult:
    status: str  # created | updated | unchanged | metadata | superseded | empty | refused | upgraded | elsewhere
    episode_id: str | None
    turns_user: int
    turns_assistant: int
    summary: dict
    reason: str | None = None  # a TranscriptRefused enum, or "demo_bank" (G141 capture-side track)


def _utc(ts: str | None) -> str:
    """A transcript stamp (``…Z``) → the R2 ``+00:00`` shape; now() when absent."""
    if ts:
        try:
            return episode_ids.to_utc_iso(datetime.fromisoformat(ts.replace("Z", "+00:00")))
        except ValueError:
            pass
    return episode_ids.utc_now_iso()


def _gap_meta(conv: Conversation) -> dict:
    gap: dict = {"dropped_turns": conv.gap.dropped}
    if conv.gap.first_at:
        gap["first_dropped_at"] = _utc(conv.gap.first_at)
    if conv.gap.last_at:
        gap["last_dropped_at"] = _utc(conv.gap.last_at)
    return gap


def _gap_offset(conv: Conversation) -> int | None:
    """Where the marker line starts in :func:`_body` — its authoritative range
    is ``[offset, offset + len(marker))``, stored in ``capture_gap``."""
    if conv.gap is None:
        return None
    lines = _lines(conv)
    return sum(len(line) + 1 for line in lines[: conv.gap.after])


def _lines(conv: Conversation) -> list[str]:
    """The body's lines: one ``role: text`` per kept turn and, over the session
    cap (gate B2), the ONE marker line between the head and the tail
    (``evidence.gap_line``). Every offset this module records is taken here."""
    out = [f"{t.role}: {t.text}" for t in conv.turns]
    if conv.gap is not None:
        g = _gap_meta(conv)
        out.insert(conv.gap.after, evidence.gap_line(g["dropped_turns"], g.get("first_dropped_at"),
                                                     g.get("last_dropped_at")))
    return out


def _turn_offsets(conv: Conversation) -> list[int]:
    """Where each kept turn's line starts in :func:`_body` — the marker line is skipped."""
    offsets: list[int] = []
    at = 0
    for i, line in enumerate(_lines(conv)):
        if not (conv.gap is not None and i == conv.gap.after):
            offsets.append(at)
        at += len(line) + 1
    return offsets


def _body(conv: Conversation) -> str:
    """The importer's exact body shape (``conversations.py:792``), so G118
    spans and ``evidence.speaker_kind`` read a captured episode unchanged —
    plus, over the cap, the gap marker line (gate B2)."""
    return "\n".join(_lines(conv))


def _turn_sidecar(conv: Conversation, body: str) -> list[dict]:
    """G141 PJ-4 (R-PJ16, R-CS6): the per-turn ``[{offset, ts, speaker}]``
    sidecar, in the ONE shape ``evidence.turn_stamps`` reads.

    :func:`_body` renders ``"{role}: {text}"`` lines joined by ``\\n`` — byte
    for byte ``episode_staging._line`` — so the stager's own ``stamps_for``
    builds it: one writer of the shape, its head-stable 500 cap, aware-UTC
    times, and ``[]`` rather than offsets into text the body does not hold.
    Before this the hook wrote ``turns: <count>`` and every Claude Code turn
    dated to the session's first day."""
    def piece(turns) -> tuple[episode_staging.EpisodeDraft, str]:
        draft = episode_staging.EpisodeDraft(turns=[
            episode_staging.Turn(text=t.text, speaker=t.role, ts=t.ts, model=t.model, effort=t.effort)
            for t in turns])
        return draft, "\n".join(f"{t.role}: {t.text}" for t in turns)

    if conv.gap is None:
        return episode_staging.stamps_for(piece(conv.turns)[0], body)
    # Gate B2: the head and the tail are each the stager's own rendering; the
    # tail's offsets start after the marker line. Head first under the 500 cap.
    head_draft, head_body = piece(conv.turns[: conv.gap.after])
    tail_draft, tail_body = piece(conv.turns[conv.gap.after:])
    base = _turn_offsets(conv)[conv.gap.after]
    if body[base:] != tail_body or (head_body and not body.startswith(head_body + "\n")):
        return []
    tail = [{**e, "offset": e["offset"] + base} for e in episode_staging.stamps_for(tail_draft, tail_body)]
    head = episode_staging.stamps_for(head_draft, head_body) if head_body else []
    return (head + tail)[: episode_staging.MAX_TURN_STAMPS]


def _place_turns(fm: dict, sidecar: list[dict]) -> None:
    """The sidecar is the LAST key (R-PB4), replaced whole on every rewrite; a
    body with no timed turn drops the key rather than keep stale offsets — the
    stager's ``_apply_common`` rule. Never in ``content_hash``: a time never
    re-queues a session."""
    fm.pop("turns", None)
    if sidecar:
        fm["turns"] = sidecar


def with_meta(fm: dict, meta: dict) -> dict:
    """A copy of ``fm`` with ``meta``'s keys set and the turn sidecar kept the last key (R-PB4): for a writer that adds
    capture metadata to an episode already written (`chat_marks.backfill`)."""
    out = {k: v for k, v in fm.items() if k != "turns"}
    out.update(meta)
    if "turns" in fm:
        out["turns"] = fm["turns"]
    return out


def _last_offset(conv: Conversation, body: str) -> int | None:
    """Where the body's LAST turn starts — `_body` joins `"{role}: {text}"`
    chunks with `\\n`, so it is the body's length minus that chunk's."""
    if not conv.turns:
        return None
    return _turn_offsets(conv)[-1]


def _turn_chunks(conv: Conversation) -> dict[int, str]:
    """Each kept turn's rendered ``role: text`` keyed by its offset in :func:`_body`."""
    return {at: f"{t.role}: {t.text}" for at, t in zip(_turn_offsets(conv), conv.turns)}


def _agent_fields(sidecar: list[dict], previous, effort: str | None, last_offset: int | None, *,
                  previous_body: str | None = None, chunks: dict[int, str] | None = None) -> list[dict]:
    """Round 4 C1 (R4B-3): what the transcript did not say about an agent turn.

    1. An agent entry the new read left without a `model`/`effort` keeps what the
       previous sidecar held for the SAME reply. Fix round 1 (review should-fix
       3): a reply is identified by its own time AND its exact rendered text at
       the previous entry's offset in the previous body — never by offset alone,
       because past the session cap the tail slides (gate B2) and another reply
       can land on an old offset. An entry is remapped to wherever that reply
       sits now; with no proof of identity the fields stay absent.
    2. The Stop hook's `effort.level` fills the LAST body turn only, only when it
       is the agent's and the transcript gave it none: the transcript wins, and a
       reply not yet flushed leaves the hook's value with no turn to land on
       rather than labelling the previous reply.
    Keys stay in `TURN_STAMP_KEYS` order."""
    by_ts: dict[str, list[dict]] = {}
    if isinstance(previous, list) and previous_body is not None and chunks:
        for e in previous:
            if isinstance(e, dict) and e.get("speaker") == "assistant" and isinstance(e.get("ts"), str):
                by_ts.setdefault(e["ts"], []).append(e)

    def same_reply(old: dict, line: str) -> bool:
        try:
            at = int(old.get("offset"))
        except (TypeError, ValueError):
            return False
        end = at + len(line)
        return (at >= 0 and previous_body.startswith(line, at)
                and (end == len(previous_body) or previous_body[end] == "\n"))

    for entry in sidecar:
        if entry.get("speaker") != "assistant":
            continue
        line = (chunks or {}).get(entry["offset"])
        was = next((e for e in by_ts.get(entry.get("ts"), []) if line and same_reply(e, line)), {})
        if "model" not in entry and (model := agent_turns.clean_model(was.get("model"))):
            entry["model"] = model
        if "effort" not in entry and (kept := agent_turns.clean_effort(was.get("effort"))):
            entry["effort"] = kept
    hook = agent_turns.clean_effort(effort)
    if hook and sidecar and last_offset is not None:
        tail = sidecar[-1]
        if tail.get("offset") == last_offset and tail.get("speaker") == "assistant" and "effort" not in tail:
            tail["effort"] = hook
    return [{k: e[k] for k in episode_staging.TURN_STAMP_KEYS if k in e} for e in sidecar]


def _title(conv: Conversation, harness: str) -> str:
    """R12: the first person turn's own first line — never a wrapper tag (``episode_title``) — else
    ``<Product> session``."""
    return episode_title.title_for((t.text for t in conv.turns if t.role == "user"), harness)


def _is_session_episode(fp: Path, session_id: str) -> bool:
    """R3: only a ``capture_kind: transcript`` page for this session counts.
    An MCP ``cicada_save_episode`` from the same session carries the same
    ``session_id`` but no ``capture_kind`` — a deliberate, separate episode
    that is never rewritten here.

    Final review (G141 PJ-4): the raw-text check comes first. PJ-4 made a
    Stop-hook episode carry up to 500 ``turns`` stamps instead of one
    integer, so YAML-parsing every episode on a cache miss (every new
    session's first Stop, every session after a restart) went from 0.06 s to
    0.86 s at 1000 episodes x 80 turns — under ``_lock``, against the hook's
    3 s timeout. A session id is a UUID, so "not in the bytes" is an exact
    miss and only the one real candidate pays for a parse."""
    try:
        if session_id not in private_store.read_text(fp, errors="replace"):
            return False
        fm = markdown_parser.parse(fp).frontmatter
    except Exception:  # noqa: BLE001 - one malformed episode must not block capture
        return False
    return fm.get("capture_kind") == CAPTURE_KIND and str(fm.get("session_id") or "") == session_id


def _find_session_episode(episodes_dir: Path, harness: str, session_id: str) -> Path | None:
    """The session's one transcript episode, or ``None``. The index is brought current first (a stat per file, a read
    only of what changed), so a file another writer or process made since is seen; the hit is confirmed by a parse."""
    index = _session_index(episodes_dir)
    known = index.found.get(session_id)
    if known is not None and _is_session_episode(episodes_dir / known, session_id):
        return episodes_dir / known   # a live session's every later Stop: one read of its own file, no stat sweep
    index.found.pop(session_id, None)
    index.refresh(episodes_dir)
    for name in index.candidates(session_id):
        fp = episodes_dir / name
        if _is_session_episode(fp, session_id):
            index.found[session_id] = name
            return fp
    return None


#: G110 gate A: the hook events capture runs under; the ledger names one of
#: these or ``other``, never the raw string the hook forwarded. The last three
#: are the per-turn hooks ``turn_capture`` serves: Cursor's prompt and reply
#: events and Gemini CLI's end of an agent turn.
HOOK_EVENTS = ("Stop", "PreCompact", "SessionEnd", "beforeSubmitPrompt", "afterAgentResponse", "AfterAgent")


def hook_event_enum(raw) -> str:
    return raw if isinstance(raw, str) and raw in HOOK_EVENTS else "other"


def _record(harness: str, session_id: str, status: str, conv: Conversation | None, bank: str | None,
            reason: str | None = None, event: str | None = None) -> None:
    """R10: one ``capture`` ledger row — ids, enums and counts only. Never a
    turn's text, a title, or the cwd: the ledger is machine-global and
    outside the bank. ``telemetry.record`` swallows its own failures, so this
    can never raise into the capture path.

    Final review (2026-09-03) F1: ``invocations=0`` and ``stage="capture"``.
    A Stop hook fires after every reply of every session, so with the
    dataclass default ``invocations=1`` and ``stage=<harness>`` the Usage
    page grew a ``claude-code`` stage whose invocation count was the
    person's reply cadence, not a unit of Cicada's LLM work. The harness
    already lives in ``refs`` for anyone reading the ledger row itself.
    ``consumption_stats`` additionally keeps ``capture`` rows out of every
    activity view (``by_stage``/``by_bank``/hour histogram/daily series)."""
    summary = conv.summary if conv else {}
    refs = {
        "harness": harness, "status": status, "session_id": session_id,
        "turns_user": summary.get("kept", {}).get("user", 0),
        "turns_assistant": summary.get("kept", {}).get("assistant", 0),
        "dropped_blocks": summary.get("dropped_blocks", {}),
        "dropped_messages": summary.get("dropped_messages", {}),
        "truncated_turns": summary.get("truncated_turns", 0),
        "scrubbed": summary.get("scrubbed", 0),
        "session_cap_hit": summary.get("session_cap_hit", False),
        # G110: counts only.
        "refused_turns": summary.get("refused_turns", 0),
        "note_like_turns": summary.get("note_like_turns", 0),
        # G110 gate A: which hook ran this capture (Stop, or a flush).
        "event": hook_event_enum(event),
    }
    if reason:
        refs["reason"] = reason
    telemetry.record(telemetry.UsageEvent(kind="capture", stage="capture", bank=bank, billing="free",
                                          invocations=0, refs=refs, ok=status != "refused"))


def capture_transcript(
    memory_path: Path,
    *,
    harness: str,
    session_id: str,
    transcript_path: str,
    cwd: str | None,
    keep_assistant: bool,
    bank: str | None = None,
    effort: str | None = None,
    bank_paths: tuple | None = None,
    hook_event: str | None = None,
    workspace=None,
    host: str | None = None,
    revise_only: bool = False,
) -> CaptureResult:
    """Validate (R2), extract, and write or update the session's one episode (R3).

    ``status``: ``refused`` (nothing read, nothing written — an unsafe path,
    or a demo bank, reason ``demo_bank``), ``empty`` (read,
    nothing worth keeping, nothing written), ``created``, ``updated`` (body
    changed — re-queued for Sleep), ``unchanged`` (same hash — no write, so
    a Stop that fires after every reply costs no git noise).

    ``effort``: the Stop hook's ``effort.level`` for the reply it fired after
    (round 4 C1, R4B-3).

    ``hook_event``: the hook that ran this capture — ``Stop``, or a
    ``PreCompact``/``SessionEnd`` flush (G110 gate A); the ledger row names it
    as an enum. The write is the same whichever event fired.

    ``host`` (G228): the app that launched the harness (``agent_catalog.HOSTS``,
    T3 Code), as the hook read it from its ancestors. It is a label on the
    harness's one episode (``host:``, outside the hash, kept once written) and a
    sighting of that app; an unknown value is dropped.

    G110 slice 1a: every write also records :func:`capture_meta` and, once,
    ``continues`` from the continuity registry (``bank_paths`` — the memory
    root and every bank, which the registry's guard needs; ``None`` skips the
    lookup). An unchanged body whose metadata moved (a turn refused by the cap,
    a late ``continues``) is rewritten in place with the same body, hash and
    ``processed`` state — status ``metadata``, nothing re-queued.
    """
    if demo_guard.is_demo(memory_path):
        # G141 capture-side track (R-CS12): a demo bank holds only made-up
        # examples, so a real session is never written into it — refused
        # before the transcript is even validated, and recorded like every
        # other refusal. The router sends the session to a real bank first;
        # this is the guard for any caller that does not.
        _record(harness, session_id, "refused", None, bank, "demo_bank", event=hook_event)
        return CaptureResult("refused", None, 0, 0, {}, reason="demo_bank")
    try:
        path = validate_transcript_path(harness, session_id, transcript_path)
    except TranscriptRefused as exc:
        _record(harness, session_id, "refused", None, bank, exc.reason, event=hook_event)
        return CaptureResult("refused", None, 0, 0, {}, reason=exc.reason)

    # Fix round 1 (review blocker 2): count the bytes this read consumed — the
    # transcript's EXTENT. A transcript only grows, so a read that saw less than
    # what an episode already stores is a stale snapshot (a flush or Stop that
    # stalled while a newer one committed) and must not replace it.
    read_bytes = 0
    from api.services import chat_marks

    chat_marks._salt()   # G253: this install's salt, made before the extraction that marks who is talking
    with path.open("rb") as fh:
        def lines():
            nonlocal read_bytes
            for raw in fh:
                read_bytes += len(raw)
                yield raw.decode("utf-8", "replace")
        conv = extract(harness, lines(), keep_assistant=keep_assistant,
                       host=envelope_host(host, private_store.folder(memory_path), harness, session_id))
    from api.services import workspace_identity
    observed = workspace_identity.parse(cwd, workspace)
    if observed and bank_paths is not None and conv.turns:
        continuity_sessions.apply(memory_path, bank_paths=bank_paths, harness=harness, session_id=session_id,
                                  events={"workspace_identity": observed}, deadline=None)
    registry_workspace = None
    if bank_paths is not None:
        row = continuity_sessions.get(memory_path, harness, session_id, bank_paths=bank_paths) or {}
        registry_workspace = row.get("workspace_identity") or {}

    episodes_dir = private_store.folder(memory_path)
    # Audit K01/A01: the process lock orders this backend's threads; the episode
    # lock makes find-or-create one step across processes (one episode per
    # session, G104) and fences the update against Sleep's retirement.
    with _lock, episode_ids.episode_lock(episodes_dir):
        existing = _find_session_episode(episodes_dir, harness, session_id) if conv.turns else None
        result = write_session(memory_path, harness=harness, session_id=session_id, conv=conv, existing=existing,
                               cwd=cwd, bank=bank, effort=effort, bank_paths=bank_paths, hook_event=hook_event,
                               registry_workspace=registry_workspace, read_bytes=read_bytes, source_path=path,
                               extra=host_extra(host), revise_only=revise_only)
    saw_host(host, result)
    return result


#: How much of an episode's head :func:`stored_host` reads looking for its ``host:`` line.
_HOST_SCAN_BYTES = 256 * 1024


def stored_host(path: Path | None) -> str | None:
    """G228: the ``host`` an episode already carries, read from its frontmatter's top-level lines (never YAML-parsed:
    a long session's sidecar made that too slow for the Stop hook's budget), stopping at the sidecar or the fence."""
    from api.services import agent_catalog

    if path is None:
        return None
    try:
        with private_store.open_bytes(path) as fh:
            head = fh.read(_HOST_SCAN_BYTES).decode("utf-8", "replace")
    except OSError:
        return None
    lines = head.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---" or line.startswith(("turns:", "hook_turns:")):
            return None
        if line.startswith("host:"):
            return agent_catalog.clean_host(line[5:].strip().strip("'\""))
    return None


def envelope_host(host: str | None, episodes_dir: Path, harness: str, session_id: str) -> str | None:
    """G228: the host whose turn envelopes a capture unwraps — the one the hook named, else the one the session's
    episode already carries (a later firing that could not read its launch chain), else none."""
    from api.services import agent_catalog

    known = agent_catalog.clean_host(host)
    if known:
        return known
    try:
        return stored_host(_find_session_episode(episodes_dir, harness, session_id))
    except OSError:
        return None


def host_extra(host: str | None) -> dict | None:
    """G228: the episode's ``host`` field for a known host, else nothing (an older episode is never cleared)."""
    from api.services import agent_catalog

    known = agent_catalog.clean_host(host)
    return {"host": known} if known else None


def saw_host(host: str | None, result: "CaptureResult", device: str | None = None) -> None:
    """G228: a host app is seen only through the hook that names it (``agent_seen`` via ``hook``), after a write that
    kept something — never for a refusal or an empty session. Outside the episode lock; never raises."""
    from api.services import agent_catalog, agent_seen

    known = agent_catalog.clean_host(host)
    if known and result.status not in ("refused", "empty"):
        agent_seen.stamp_agent(known, via="hook", device=device)


def capture_posted(
    memory_path: Path,
    *,
    harness: str,
    session_id: str,
    conversation,
    transcript_bytes: int,
    transcript_size: int,
    cwd: str | None,
    keep_assistant: bool,
    bank: str | None = None,
    effort: str | None = None,
    bank_paths: tuple | None = None,
    hook_event: str | None = None,
    workspace=None,
    device: str | None = None,
    utc_offset_minutes: int | None = None,
    host: str | None = None,
) -> CaptureResult:
    """A session read on another machine by Cicada's own extractor and posted as turns (G181 phase 2, owner ruling 2,
    2026-10-16): the transcript rail amended, never relaxed. Nothing here opens a path. What arrived is re-checked
    (``session_post.from_wire``: caps, scrub, the session cap) and then written exactly as :func:`capture_transcript`
    writes a session it read itself — same lock, same find-or-create (one episode per session, G104), ids minted here,
    the same body, hash, sidecar and G110 metadata, the same demo refusal. ``transcript_bytes`` is the extent the
    client read and ``transcript_size`` the file's size when it sent, so a stale snapshot (a resend after an outage
    that a newer read already beat) is ``superseded`` while a replaced, shorter file is not stuck. ``device`` is the
    id of the device token that signed the post (``request.state.device``), recorded on the episode as ``device``.
    ``utc_offset_minutes`` is the client's UTC offset at the conversation's first turn (ruling 34): a new episode's id
    carries that day in the person's zone, not this server's."""
    from api.services import session_post

    if demo_guard.is_demo(memory_path):
        _record(harness, session_id, "refused", None, bank, "demo_bank", event=hook_event)
        return CaptureResult("refused", None, 0, 0, {}, reason="demo_bank")
    if harness not in HARNESSES:
        _record(harness, session_id, "refused", None, bank, "bad_harness", event=hook_event)
        return CaptureResult("refused", None, 0, 0, {}, reason="bad_harness")
    sid = (session_id or "").strip()
    if not _SESSION_ID_RE.match(sid):
        _record(harness, session_id, "refused", None, bank, "bad_session_id", event=hook_event)
        return CaptureResult("refused", None, 0, 0, {}, reason="bad_session_id")
    try:
        conv = session_post.from_wire(conversation, harness=harness, session_id=sid, cwd=cwd,
                                      keep_assistant=keep_assistant)
    except session_post.PostRefused as exc:
        _record(harness, sid, "refused", None, bank, exc.reason, event=hook_event)
        return CaptureResult("refused", None, 0, 0, {}, reason=exc.reason)
    from api.services import workspace_identity
    observed = workspace_identity.parse(cwd, workspace)
    if observed and bank_paths is not None and conv.turns:
        continuity_sessions.apply(memory_path, bank_paths=bank_paths, harness=harness, session_id=sid,
                                  events={"workspace_identity": observed}, deadline=None)
    registry_workspace = None
    if bank_paths is not None:
        row = continuity_sessions.get(memory_path, harness, sid, bank_paths=bank_paths) or {}
        registry_workspace = row.get("workspace_identity") or {}
    episodes_dir = private_store.folder(memory_path)
    with _lock, episode_ids.episode_lock(episodes_dir):
        existing = _find_session_episode(episodes_dir, harness, sid) if conv.turns else None
        result = write_session(memory_path, harness=harness, session_id=sid, conv=conv, existing=existing,
                               cwd=cwd, bank=bank, effort=effort, bank_paths=bank_paths, hook_event=hook_event,
                               registry_workspace=registry_workspace, read_bytes=transcript_bytes,
                               source_size=max(transcript_size, transcript_bytes),
                               extra={**({"device": device} if device else {}), **(host_extra(host) or {})} or None,
                               utc_offset_minutes=utc_offset_minutes)
    saw_host(host, result, device=device)
    return result


def _bytes_if(memory_path: Path, path: Path) -> bytes | None:
    """What ``path`` holds before this writer rewrites it — only while the home publishes its log (G132 51e1, the
    capture commit's record); ``None`` otherwise, so the capture path is unchanged with publishing off."""
    if not capture_commit.recording(memory_path):
        return None
    try:
        return private_store.read_bytes(path)
    except OSError:
        return None


def write_session(memory_path: Path, *, harness: str, session_id: str, conv: Conversation, existing: Path | None,
                  cwd: str | None, bank: str | None, effort: str | None, bank_paths, hook_event: str | None,
                  registry_workspace, read_bytes: int | None = None, source_path: Path | None = None,
                  extra: dict | None = None, stored=None, source_size: int | None = None,
                  utc_offset_minutes: int | None = None, revise_only: bool = False) -> CaptureResult:
    """Write or update the session's ONE episode from ``conv`` (R3, G104).

    The caller holds ``_lock`` and the bank's episode lock and has found
    ``existing``. Shared by the transcript path above and ``turn_capture`` (a
    harness whose hook posts each turn — Cursor, Gemini CLI), so both write the
    same body, hash, sidecar and G110 metadata. ``read_bytes``/``source_path``
    are the transcript extent (``None`` for posted turns: there is no file to be
    superseded by). ``extra`` is writer-owned frontmatter kept, like
    :data:`META_KEYS`, outside ``content_hash`` and before ``turns``; ``stored``
    is the already-parsed ``existing`` when the caller read it. A new episode's id carries the conversation's first
    day in the person's zone (ruling 34, ``episode_ids.id_day``): this machine's, or ``utc_offset_minutes`` when a
    client posted its own; an existing episode keeps its id."""
    episodes_dir = private_store.folder(memory_path)
    kept = conv.summary["kept"]
    extra = dict(extra or {})
    if not conv.turns:
        _record(harness, session_id, "empty", conv, bank, event=hook_event)
        return CaptureResult("empty", None, 0, 0, conv.summary)

    if existing is not None:
        stored = stored if stored is not None else markdown_parser.parse(existing)
        # Ruling 97: the person deleted this conversation; what it says next is not kept in it.
        if episode_delete.is_deleted(stored.frontmatter):
            _record(harness, session_id, "unchanged", conv, bank, event=hook_event)
            return CaptureResult("deleted", None, 0, 0, conv.summary)
        # G235: text the person took out stays out, though the transcript still says it.
        sensitive_flags.reapply_conversation(conv, stored.frontmatter)
    # Ruling 98 (4): a turn naming something the person deleted is masked before it is stored, every recapture again.
    from api.services import delete_tombstone

    delete_tombstone.mask_turns(conv.turns, memory_path)
    body = _body(conv)
    from api.services import episode_staging

    content_hash = episode_staging.content_hash(body)
    now = episode_ids.utc_now_iso()
    meta = capture_meta(conv, body)
    from api.services import who_typed

    # A session first captured before the mark existed has no record of it, and capture never starts one there: its earlier
    # turns are the person's until they say otherwise. A new session carries the key from birth, empty when nothing is marked.
    held = (stored if stored is not None else markdown_parser.parse(existing)).frontmatter if existing is not None else None
    if held is None or who_typed.KEY in held:
        meta[who_typed.KEY] = who_typed.rows(who_typed.at_capture(conv, _turn_offsets(conv), held, memory_path))
    continues = _continues(memory_path, harness, session_id, bank_paths)

    if existing is None:
        timestamp = _utc(conv.started_at)
        episode_id = episode_ids.next_episode_id(
            episodes_dir, episode_ids.id_day(timestamp, utc_offset_minutes=utc_offset_minutes))
        fm = {
            "id": episode_id,
            "timestamp": timestamp,
            "source": harness,
            "origin": harness,
            "title": _title(conv, harness),
            "processed": False,
            "content_hash": content_hash,
            "session_id": session_id,
            "harness": harness,
            "capture_kind": CAPTURE_KIND,
            "captured_at": now,
        }
        if cwd:
            fm["project_dir"] = cwd
        _apply_meta(fm, meta, continues, registry_workspace)
        if read_bytes is not None:
            fm[EXTENT_KEY] = read_bytes
        fm.update(extra)
        _place_turns(fm, _agent_fields(_turn_sidecar(conv, body), None, effort, _last_offset(conv, body)))
        episode_id = episode_ids.create_episode(episodes_dir, fm, body)
        path_out = episodes_dir / f"{episode_id}.md"
        if capture_commit.recording(memory_path):
            capture_commit.note_written(memory_path, path_out, before=None)   # G132 51e1: committed once settled
        _session_index(episodes_dir).found[session_id] = path_out.name
        _record(harness, session_id, "created", conv, bank, event=hook_event)
        logger.info(f"capture: created {episode_id} from {harness} session ({len(conv.turns)} turns)")
        return CaptureResult("created", episode_id, kept["user"], kept["assistant"], conv.summary)

    stored = stored if stored is not None else markdown_parser.parse(existing)
    fm = dict(stored.frontmatter)
    previous = fm.get("turns")
    episode_id = str(fm.get("id") or existing.stem)
    if read_bytes is not None and (source_path is not None or source_size is not None) \
            and _superseded(fm, read_bytes, source_path, source_size):
        _record(harness, session_id, "superseded", conv, bank, event=hook_event)
        logger.info(f"capture: {episode_id} already holds a later read of this {harness} session; kept")
        return CaptureResult("superseded", episode_id, kept["user"], kept["assistant"], conv.summary)
    if fm.get("content_hash") == content_hash:
        if revise_only:
            # The one-time recapture (``session_recapture``) writes a changed BODY only: a session already whole is
            # left byte for byte, its metadata with it.
            _record(harness, session_id, "unchanged", conv, bank, event=hook_event)
            return CaptureResult("unchanged", episode_id, kept["user"], kept["assistant"], conv.summary)
        moved = _apply_meta(fm, meta, continues, registry_workspace)
        if any(fm.get(k) != v for k, v in extra.items()):
            fm.update(extra)
            moved = True
        if moved:
            # G110: same body, same hash, same `processed` — only where
            # capture stopped (or which episode it was pointed at) moved.
            if read_bytes is not None:
                fm[EXTENT_KEY] = max(read_bytes, _stored_extent(fm) or 0)
            _place_turns(fm, previous)
            before = _bytes_if(memory_path, existing)
            markdown_parser.write(existing, fm, stored.body)
            if before is not None:
                capture_commit.note_written(memory_path, existing, before=before)
            _record(harness, session_id, "metadata", conv, bank, event=hook_event)
            return CaptureResult("metadata", episode_id, kept["user"], kept["assistant"], conv.summary)
        _record(harness, session_id, "unchanged", conv, bank, event=hook_event)
        return CaptureResult("unchanged", episode_id, kept["user"], kept["assistant"], conv.summary)

    # R3: same file, same id, same original timestamp; new body, re-queued,
    # and the whole per-turn sidecar rewritten (G141 PJ-4, R-PJ16).
    # `processed_by` is written only beside `processed: true` (G114 R6),
    # so a re-queued episode must not carry a stale "sleep" stamp.
    fm["title"] = _title(conv, harness)
    fm["content_hash"] = content_hash
    fm["captured_at"] = now
    fm["processed"] = False
    fm.pop("processed_by", None)
    if cwd and not fm.get("project_dir"):
        fm["project_dir"] = cwd
    _apply_meta(fm, meta, continues, registry_workspace)
    if read_bytes is not None:
        fm[EXTENT_KEY] = read_bytes
    fm.update(extra)
    _place_turns(fm, _agent_fields(_turn_sidecar(conv, body), previous, effort, _last_offset(conv, body),
                                   previous_body=stored.body, chunks=_turn_chunks(conv)))
    before = _bytes_if(memory_path, existing)
    markdown_parser.write(existing, fm, body)
    if before is not None:
        capture_commit.note_written(memory_path, existing, before=before)
    _record(harness, session_id, "updated", conv, bank, event=hook_event)
    logger.info(f"capture: updated {episode_id} from {harness} session ({len(conv.turns)} turns), re-queued")
    return CaptureResult("updated", episode_id, kept["user"], kept["assistant"], conv.summary)

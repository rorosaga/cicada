"""One-time recapture of Claude Code sessions whose episodes were cut before Sleep read them (G110, ruling 100).

Before ruling 100 the extractor kept a session's head and tail (2k a turn, 100k a session) and dropped the middle. The
transcripts of many of those sessions are still on disk. This reads each one again **through the capture path**
(:func:`transcript_capture.capture_transcript`: the same path rules, extractor, scrub and writer a Stop hook uses), so
the missing middle lands in the session's ONE episode as a revision (same file, same id, ``processed: false``) and
Sleep, reading a revision (``episode_revision``), reads only what is new. Nothing here opens a transcript another way;
no model runs; an episode file is never replaced.

* The writes are held in the bank's write admission (:func:`write_admission.admitted`), so Sleep cannot open its window
  while they land; a process other than the backend cannot see the backend's flag, so the caller also asks the
  backend (``scripts/recapture_sessions.py``).
* The capture commit's own recording is off for the run: every changed episode goes in ONE commit
  (:func:`commit`, trailers), so a revert undoes the whole recapture.
* A report row carries ids, numbers and an enum, never a title or a word of a conversation.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from api.services import (
    capture_commit, episode_delete, git_service, markdown_parser, transcript_capture as tc, write_admission,
)
from api.services import private_store

#: The harnesses this recaptures: the one whose transcripts the owner's check named.
HARNESSES = ("claude-code",)
#: The ledger and the commit say what ran.
TRIGGER = "capture/recapture"
_HEAD_BYTES = 8192

#: Row ``action`` values: a revision is written; a skip is not.
REVISION = "revision"
SKIP = "skip"


@dataclass(frozen=True)
class Row:
    episode_id: str
    session_id: str
    stored_chars: int
    disk_chars: int | None      # the body the transcript yields now (None: it could not be read)
    add_chars: int
    action: str                 # REVISION | SKIP
    why: str                    # an enum-like phrase, never content

    def cells(self) -> list[str]:
        return [self.episode_id, self.session_id, str(self.stored_chars),
                "-" if self.disk_chars is None else str(self.disk_chars), str(self.add_chars), self.action, self.why]


HEADER = ["episode", "session", "chars_stored", "chars_on_disk", "chars_to_add", "action", "why"]


def _front(path: Path) -> dict:
    """The session episode's head fields, read from its first bytes (a body can be a megabyte)."""
    try:
        with private_store.open_bytes(path) as fh:
            head = fh.read(_HEAD_BYTES).decode("utf-8", "replace")
    except OSError:
        return {}
    out = {}
    for key in ("capture_kind", "harness", "session_id", "project_dir"):
        m = re.search(rf"^{key}: (.+)$", head, re.M)
        if m:
            out[key] = m.group(1).strip().strip("'\"")
    return out


def candidates(memory_path: Path, harnesses=HARNESSES) -> list[tuple[Path, str, str, str | None]]:
    """``(episode file, harness, session id, project dir)`` of every transcript episode of the harnesses, by id."""
    out = []
    for path in sorted(private_store.paths(private_store.folder(Path(memory_path)), "ep_*.md")):
        fm = _front(path)
        if fm.get("capture_kind") != tc.CAPTURE_KIND or fm.get("harness") not in harnesses or not fm.get("session_id"):
            continue
        out.append((path, fm["harness"], fm["session_id"], fm.get("project_dir")))
    return out


def transcript_index(harness: str = "claude-code") -> dict[str, list[Path]]:
    """Session id -> the files named ``<id>.jsonl`` under the harness root. Directory listings only: no file is opened
    here (the capture path opens it)."""
    root = tc.harness_root(harness)
    found: dict[str, list[Path]] = {}
    if not root.is_dir():
        return found
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        try:
            names = list(folder.iterdir())
        except OSError:
            continue
        for f in names:
            if f.suffix == ".jsonl":
                found.setdefault(f.stem, []).append(f)
    return found


def _best(files: list[Path]) -> Path:
    """Several folders can hold one session id (a resumed session): the biggest file, the newest on a tie."""
    def key(p: Path):
        try:
            st = p.stat()
            return (st.st_size, st.st_mtime)
        except OSError:
            return (-1, 0.0)
    return max(files, key=key)


def _row(path: Path, session_id: str, stored: int, result, disk: int | None) -> Row:
    eid = path.stem
    status = result.status
    if status in ("updated", "created"):
        return Row(eid, session_id, stored, disk, max(0, (disk or 0) - stored), REVISION,
                   "middle_added" if (disk or 0) > stored else "body_changed")
    if status == "metadata":
        return Row(eid, session_id, stored, disk, 0, SKIP, "body_whole_already")
    if status == "unchanged":
        return Row(eid, session_id, stored, disk, 0, SKIP, "body_whole_already")
    why = {"superseded": "stored_read_is_later", "deleted": "deleted_by_owner", "empty": "nothing_kept"}.get(status)
    if status == "refused":
        why = f"refused_{result.reason}"
    return Row(eid, session_id, stored, None, 0, SKIP, why or f"status_{status}")


def run(memory_path: Path, *, keep_assistant: bool = True, only: set[str] | None = None,
        limit: int | None = None) -> tuple[list[Row], dict[str, bytes]]:
    """Recapture every candidate through the capture path. ``(rows, written)``: a row per session and the bytes of each
    episode this wrote (``{private_store.rel(id): bytes}``) for :func:`commit`. The caller holds the admission
    (:func:`write_admission.admitted`) when the bank is live."""
    memory_path = Path(memory_path)
    index = transcript_index()
    rows: list[Row] = []
    written: dict[str, bytes] = {}
    off = capture_commit.recording
    capture_commit.recording = lambda _mp: False     # one commit for the whole run, ours
    try:
        for path, harness, sid, cwd in candidates(memory_path):
            if only is not None and path.stem not in only:
                continue
            if limit is not None and len(rows) >= limit:
                break
            try:
                stored_doc = markdown_parser.parse(path)
            except Exception:  # noqa: BLE001 — a file that does not parse is left alone
                rows.append(Row(path.stem, sid, 0, None, 0, SKIP, "episode_unreadable"))
                continue
            stored = len(stored_doc.body)
            if episode_delete.is_deleted(stored_doc.frontmatter):
                rows.append(Row(path.stem, sid, stored, None, 0, SKIP, "deleted_by_owner"))
                continue
            files = index.get(sid)
            if not files:
                rows.append(Row(path.stem, sid, stored, None, 0, SKIP, "transcript_gone"))
                continue
            before = private_store.read_bytes(path)
            result = tc.capture_transcript(
                memory_path, harness=harness, session_id=sid, transcript_path=str(_best(files)), cwd=cwd,
                keep_assistant=keep_assistant, bank=memory_path.name, hook_event="other", bank_paths=None,
                revise_only=True)
            after = private_store.read_bytes(path)
            disk = len(markdown_parser.parse(path).body) if result.status != "refused" else None
            rows.append(_row(path, sid, stored, result, disk))
            if after != before:
                written[private_store.rel(path.stem)] = after
    finally:
        capture_commit.recording = off
    return rows, written


def message(rows: list[Row], written: dict[str, bytes], day: date | None = None) -> str:
    """The commit's message: a subject, one line per episode, the trailers."""
    day = day or date.today()
    lines = [f"{rel}: updated (trigger: {TRIGGER})" for rel in sorted(written)]
    return git_service.build_commit_message(f"Recapture sessions {day.isoformat()}", lines, authors=["cicada"])


def commit(memory_path: Path, rows: list[Row], written: dict[str, bytes], *, tries: int = 4) -> bool:
    """ONE commit of exactly the bytes this wrote (a private index; the working tree is never touched). Another
    process's git writer (the backend's capture or state commit) can move HEAD between our read of it and our
    update of it: git refuses, and the commit is built again on the new HEAD."""
    if not written:
        return False
    for attempt in range(tries):
        try:
            return git_service.commit_contents_sync(Path(memory_path), written, message(rows, written))
        except git_service.GitError:
            if attempt == tries - 1:
                raise
            time.sleep(1.0 + attempt)
    return False


def uncommitted(memory_path: Path, episode_ids) -> dict[str, bytes]:
    """The listed episodes whose file differs from HEAD: what a run wrote and could not commit (resume)."""
    out = {}
    for eid in sorted(episode_ids):
        rel = private_store.rel(eid)
        try:
            data = private_store.read_bytes(Path(memory_path) / rel)
        except OSError:
            continue
        if git_service.head_blob_sync(Path(memory_path), rel) != data:
            out[rel] = data
    return out


def apply(memory_path: Path, *, keep_assistant: bool = True, sleep_is_idle=None, only: set[str] | None = None,
          limit: int | None = None) -> tuple[list[Row], bool]:
    """The live run: hold admission, ask ``sleep_is_idle()`` INSIDE the hold (a window cannot open under it), write,
    commit once. ``(rows, committed)``. Raises :class:`write_admission.SleepHolding` when Sleep holds the pages."""
    memory_path = Path(memory_path)
    with write_admission.admitted(memory_path):    # refuses (SleepHolding) when this process sees Sleep's flag
        if sleep_is_idle is not None and not sleep_is_idle():
            raise write_admission.SleepHolding()
        rows, written = run(memory_path, keep_assistant=keep_assistant, only=only, limit=limit)
        with git_service.write_lock(memory_path):
            return rows, commit(memory_path, rows, written)


def totals(rows: list[Row]) -> dict:
    rev = [r for r in rows if r.action == REVISION]
    reasons: dict[str, int] = {}
    for r in rows:
        if r.action == SKIP:
            reasons[r.why] = reasons.get(r.why, 0) + 1
    return {"sessions": len(rows), "revisions": len(rev), "chars_added": sum(r.add_chars for r in rev),
            "chars_stored_in_revisions": sum(r.stored_chars for r in rev), "skips": reasons}


__all__ = ["HARNESSES", "Row", "HEADER", "candidates", "run", "commit", "uncommitted", "apply", "totals"]

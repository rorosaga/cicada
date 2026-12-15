"""A watched folder of notes as a memory source (G133 · R-F1 · R-F2).

The APP owns the folder: it holds a bookmark to it, runs a recursive FSEvents
watch, and posts the bytes of changed files with their relative paths. The
backend never opens the folder path — the rail CLAUDE.md states for
``~/Library`` applies to ``~/Documents``, ``~/Desktop`` and ``~/Downloads`` too
(TCC-gated; the launchd backend has no grant). The absolute path is stored per
device only to display it and to relink a moved folder (the G27 shape).

One episode per file through the G20 stager (``episode_staging``): the same
bytes skip, an edit rewrites the file's episode in place and re-queues it, a
rename keeps identity by content hash, a deletion stamps ``source_deleted_at``
and keeps the episode. A file past ``SPLIT_CHARS`` (4 × Stage 1's chunk) is one
episode per H2 section, so an edit re-reads one section (R-LS12).

One meeting, one episode (G104 slice 3): in a ``kind: meetings`` folder, files whose names carry the same recorder stamp
(``YYYY-MM-DD HHMM`` — the date AND the time; a date alone never joins) are copies of one meeting. The episode holds the
newest copy by ``(mtime, relpath)`` and remembers the others (``replaced_files``): a corrected export that lands as a new
file revises the episode in place instead of becoming a second conversation, and a copy it replaced never wins again by a
touch. Deleting the held file keeps the episode's words while another copy remains (``held_gone_at``) and asks the app,
in the sync response, to post that copy again (``resend``). An edit of a note that still exists is a revision, a split
note's sections included: a renamed heading is matched to its section by position, a lost section (or a note crossing
``SPLIT_CHARS``) is revised to an empty body, never tombstoned — only a file that is gone is.

Authorship (R-F2): a per-folder glob list decides whose words a file holds.
``archive/**`` defaults to ``agent`` — dated research sweeps an agent wrote. An
agent-written file is stored and searchable but never credited to the person
(``evidence_kind: assistant``) and never queued for Sleep (R-LS10). A changed
rule re-derives every existing episode of the folder in place
(:func:`reapply_authorship`, F2-back R-B6), so the app never has to re-post a
byte for it.

Concurrency (Task 2 review, round 1): ``sync`` runs in the threadpool, and the
watcher's batch can overlap a manual Sync. ``_LOCK`` is held across the whole
of ``sync`` (scan → decide → stage → registry stamp) and around every registry
read-modify-write, so two batches never decide against the same stale scan and
two saves never lose each other's edit. ``episode_staging.STAGE_LOCK`` still
guards the id mint for every other writer; the order is always ``_LOCK`` then
``STAGE_LOCK``, never the reverse.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import os
import re
import threading
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from loguru import logger

from api.services import (bank_index, decay_policy, episode_ids, episode_staging, markdown_parser, meeting_transcripts,
                          project_birth, source_edits)
from api.services.id_utils import sanitize_id
from api.services import private_store

FOLDERS_FILENAME = "folders.json"
ORIGIN = "folder"
CHANNEL_PREFIX = "folder:"
#: A meeting folder's channel (G95, 2026-11-03): its own prefix, so the Sources page shows it under Meeting recorders
#: and never among the notes folders. Its episodes keep ``origin: folder`` and the folder's ``folder_id``.
MEETINGS_CHANNEL_PREFIX = "meetings:"
#: What a folder holds: notes (G133, the default) or meeting transcripts (``meeting_transcripts``).
KINDS = ("notes", "meetings")
#: The commit trigger when saved rules relabel existing episodes (F2-back R-B6).
AUTHORSHIP_TRIGGER = "folder/authorship"
DEFAULT_INCLUDE = ("**/*.md", "**/*.markdown", "**/*.txt")
DEFAULT_EXCLUDE = ("**/.git/**", "**/node_modules/**", "**/.obsidian/**", "**/.trash/**")
DEFAULT_AUTHORSHIP = ({"glob": "archive/**", "authorship": "agent"},)
AUTHORSHIPS = ("user", "agent")
# Stage 1's chunking, mirrored rather than imported: `entity_extractor` pulls the
# LLM stack, and this module is a capture path (no LLM at capture time). The
# test suite pins both numbers to `entity_extractor.CHUNK_SIZE`/`CHUNK_OVERLAP`.
STAGE1_CHUNK = 12_000
STAGE1_OVERLAP = 500
SPLIT_CHARS = STAGE1_CHUNK * 4
MAX_FILE_BYTES = 2_000_000
MAX_BATCH_FILES = 200
MAX_BATCH_BYTES = 8_000_000
_MAX_RELPATH = 512
_H2 = re.compile(r"^##[ \t]+(.+?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^[ \t]*(`{3}|~{3})")
#: Re-entrant: ``sync`` holds it and then calls ``set_flags``, which takes it too.
_LOCK = threading.RLock()


@dataclass
class IncomingFile:
    relpath: str
    mtime: float
    sha256: str
    content_b64: str


# --- Registry ---------------------------------------------------------------


def registry_path(memory_path: Path) -> Path:
    return Path(memory_path) / "sources" / FOLDERS_FILENAME


def list_folders(memory_path: Path) -> list[dict]:
    """Every registered folder; a missing or corrupt registry is an empty list,
    never an error (the `feed_registry` convention)."""
    try:
        data = json.loads(registry_path(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    folders = data.get("folders") if isinstance(data, dict) else None
    return [f for f in (folders or []) if isinstance(f, dict) and f.get("id")]


def _save(memory_path: Path, folders: list[dict]) -> None:
    path = registry_path(memory_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # A per-writer temp name: a shared ``folders.json.tmp`` let one writer's
    # ``replace`` move the other's file away mid-save (FileNotFoundError → 500).
    tmp = path.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps({"folders": folders}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def get_folder(memory_path: Path, folder_id: str) -> dict | None:
    return next((f for f in list_folders(memory_path) if f.get("id") == folder_id), None)


def channel_id(folder_id: str, kind: str | None = None) -> str:
    return f"{MEETINGS_CHANNEL_PREFIX if kind == 'meetings' else CHANNEL_PREFIX}{folder_id}"


def kind_of(folder: dict) -> str:
    """What a registered folder holds: ``meetings``, else ``notes`` — a folder added before G95 has no ``kind`` key and
    is a notes folder."""
    return "meetings" if folder.get("kind") == "meetings" else "notes"


def is_meetings(folder: dict | None) -> bool:
    return isinstance(folder, dict) and kind_of(folder) == "meetings"


#: Why the same folder cannot be added again as the other kind (the route's 409; the app shows it as written).
KIND_REFUSAL = {
    "notes": "Cicada already watches this folder as notes. Remove it under Folders first to read it as meetings.",
    "meetings": "Cicada already reads this folder as meetings. Remove it under Meeting recorders first to watch it "
                "as notes.",
}


def channel_for(folder: dict) -> str:
    """The channel a registered folder syncs as — ``meetings:<id>`` for a meeting folder, else ``folder:<id>``."""
    return channel_id(folder["id"], folder.get("kind"))


def folder_id_of(channel: str) -> str | None:
    """The folder id a ``folder:`` or ``meetings:`` channel names, else ``None``."""
    for prefix in (CHANNEL_PREFIX, MEETINGS_CHANNEL_PREFIX):
        if channel.startswith(prefix) and len(channel) > len(prefix):
            return channel[len(prefix):]
    return None


def _clean_rules(rules) -> list[dict]:
    out: list[dict] = []
    for rule in rules or []:
        rule = rule if isinstance(rule, dict) else {}
        glob = str(rule.get("glob") or "").strip()
        who = str(rule.get("authorship") or "").strip()
        if glob and who in AUTHORSHIPS and len(glob) <= 200:
            out.append({"glob": glob, "authorship": who})
    return out


def register(memory_path: Path, *, label: str, path: str, include=None, exclude=None,
             authorship=None, project_id: str | None = None, device: str | None = None,
             kind: str | None = None, recorder: str | None = None) -> dict:
    """Create or update the folder at ``(device, path)`` (R-LS9: an upsert, so a
    re-pick of the same folder keeps its id, its episodes and its history).

    On an existing record a rule list left as ``None`` keeps what is stored — a
    re-pick, or the add sheet's second POST without rules, must not wipe what
    the person set in Manage (``authorship: []`` coming back as ``archive/** =
    agent`` would park those files again; Task 2 review, round 1). Only a new
    record gets the defaults."""
    from api.services import local_refs

    device = device or local_refs.current_device_id()
    with _LOCK:
        return _register_locked(memory_path, label=label, path=path, include=include, exclude=exclude,
                                authorship=authorship, project_id=project_id, device=device,
                                kind=kind, recorder=recorder)


def _register_locked(memory_path: Path, *, label: str, path: str, include, exclude, authorship,
                     project_id: str | None, device: str, kind: str | None = None,
                     recorder: str | None = None) -> dict:
    from api.services import local_refs, meeting_transcripts

    folders = list_folders(memory_path)
    existing = next((f for f in folders
                     if local_refs.same_device(f.get("device"), device) and f.get("path") == path), None)
    key = hashlib.sha1(f"{device}\x00{path}".encode()).hexdigest()[:6]
    slug = (sanitize_id(label) or "folder")[:40].strip("-") or "folder"
    record = existing if existing is not None else {"id": f"{slug}-{key}", "created_at": episode_ids.utc_now_iso()}
    # A folder's kind is set when it is first added and never flips: its episodes, channel and source ids follow it.
    # A folder added before G95 has no ``kind`` and is notes: an existing record never takes the asked-for kind.
    kind = kind_of(record) if existing is not None else (kind if kind in KINDS else "notes")
    meetings = kind == "meetings"
    recorder = recorder if recorder in meeting_transcripts.RECORDERS else record.get("recorder")
    default_include = meeting_transcripts.DEFAULT_INCLUDE if meetings else DEFAULT_INCLUDE
    default_exclude = DEFAULT_EXCLUDE + (meeting_transcripts.RECORDER_EXCLUDE.get(recorder or "", ()) if meetings else ())
    record.update({
        "label": (label or "").strip() or Path(path).name or "Folder",
        "path": path,
        "device": device,
        "kind": kind,
        "include": list(include) if include else list(record.get("include") or default_include),
        "exclude": list(exclude) if exclude else list(record.get("exclude") or default_exclude),
        # A meeting's words are its speakers' (`meeting_transcripts`), never decided by a glob.
        "authorship": [] if meetings
        else _clean_rules(authorship) if authorship is not None
        else _clean_rules(record["authorship"]) if "authorship" in record
        else [dict(r) for r in DEFAULT_AUTHORSHIP],
        "project_id": None if meetings else project_id or record.get("project_id"),
    })
    if meetings and recorder:
        record["recorder"] = recorder
    if existing is None:
        folders.append(record)
    _save(memory_path, folders)
    return record


def update(memory_path: Path, folder_id: str, *, label: str | None = None, authorship=None) -> dict | None:
    with _LOCK:
        folders = list_folders(memory_path)
        record = next((f for f in folders if f.get("id") == folder_id), None)
        if record is None:
            return None
        if label is not None and label.strip():
            record["label"] = label.strip()
        if authorship is not None and not is_meetings(record):
            record["authorship"] = _clean_rules(authorship)
        _save(memory_path, folders)
        return record


def remove(memory_path: Path, folder_id: str) -> bool:
    """Forget the registration. Episodes stay — the history is the history (R-F1)."""
    with _LOCK:
        folders = list_folders(memory_path)
        kept = [f for f in folders if f.get("id") != folder_id]
        if len(kept) == len(folders):
            return False
        _save(memory_path, kept)
        return True


def set_flags(memory_path: Path, folder_id: str, **fields) -> None:
    with _LOCK:
        folders = list_folders(memory_path)
        for f in folders:
            if f.get("id") == folder_id:
                f.update(fields)
                _save(memory_path, folders)
                return


# --- Paths and globs --------------------------------------------------------


@lru_cache(maxsize=512)
def _glob_re(pattern: str) -> re.Pattern[str]:
    """``**/`` = any number of directories (zero included), ``**`` = anything,
    ``*`` = anything but ``/``, ``?`` = one character but ``/``. Python's
    ``fnmatch`` lets ``*`` cross ``/`` and gives ``**`` no meaning, which would
    make ``*.md`` match a nested file and ``**/*.md`` miss a root one."""
    i, out = 0, []
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out))


def glob_match(pattern: str, relpath: str) -> bool:
    return _glob_re(pattern).fullmatch(relpath) is not None


def is_included(relpath: str, include, exclude) -> bool:
    return (any(glob_match(p, relpath) for p in include)
            and not any(glob_match(p, relpath) for p in exclude))


def authorship_for(relpath: str, rules) -> str:
    """First matching rule wins; no match is the person's own words."""
    for rule in rules or []:
        if glob_match(str(rule.get("glob") or ""), relpath):
            return str(rule.get("authorship") or "user")
    return "user"


def clean_relpath(raw) -> str | None:
    """A relative path inside the folder, or ``None``: no absolute paths, no
    ``..``, no empty segments, no NUL — the app sends paths it computed, but the
    backend never trusts a path it is about to key an episode on."""
    rel = str(raw or "").replace("\\", "/").strip()
    if not rel or rel.startswith("/") or "\x00" in rel or len(rel) > _MAX_RELPATH:
        return None
    if any(part in ("", ".", "..") for part in rel.split("/")):
        return None
    return rel


# --- Drafts -----------------------------------------------------------------


def split_sections(text: str) -> list[tuple[str, str, str]]:
    """``[(slug, heading, section_text)]`` split on H2 lines outside code fences
    (R-LS12). Text before the first H2 is the ``intro`` section when not blank;
    repeated headings get ``-2``, ``-3``."""
    sections: list[tuple[str | None, str]] = []
    heading: str | None = None
    buf: list[str] = []
    in_fence = False
    for line in text.splitlines(keepends=True):
        if _FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else _H2.match(line.rstrip("\r\n"))
        if m:
            sections.append((heading, "".join(buf)))
            heading, buf = m.group(1).strip(), [line]
        else:
            buf.append(line)
    sections.append((heading, "".join(buf)))
    out: list[tuple[str, str, str]] = []
    seen: dict[str, int] = {}
    for head, body in sections:
        if head is None:
            if not body.strip():
                continue
            slug, title = "intro", ""
        else:
            slug = (sanitize_id(head) or "section")[:60].strip("-") or "section"
            title = head
        seen[slug] = seen.get(slug, 0) + 1
        if seen[slug] > 1:
            slug = f"{slug}-{seen[slug]}"
        out.append((slug, title, body))
    return out


def drafts_for_file(folder: dict, relpath: str, text: str, *, mtime_iso: str, sha: str,
                    tz_name: str | None = None, memory_path: Path | None = None) -> list[episode_staging.EpisodeDraft]:
    if is_meetings(folder):
        # G95 (2026-11-03): one meeting per file, its own date, its speakers' words (`meeting_transcripts`).
        from api.services import meeting_speakers, meeting_transcripts

        # ROR-142: the person's answers about this file's unnamed speakers, applied on every sync.
        names = (meeting_speakers.names_for(memory_path, meeting_transcripts.source_id(folder["id"], relpath))
                 if memory_path is not None else {})
        draft = meeting_transcripts.draft_for_file(folder, relpath, text, mtime_iso=mtime_iso, sha=sha,
                                                   tz_name=tz_name, speaker_names=names)
        return [draft] if draft is not None else []
    authorship = authorship_for(relpath, folder.get("authorship") or [])
    base = f"{channel_id(folder['id'])}:{relpath}"
    extra = {"folder_id": folder["id"], "relpath": relpath, "authorship": authorship,
             "evidence_kind": "user" if authorship == "user" else "assistant"}
    label = folder.get("label") or "Folder"
    split = len(text) > SPLIT_CHARS
    parts = split_sections(text) if split else [("", "", text)]
    return [
        episode_staging.EpisodeDraft(
            title=f"{label} › {relpath}" + (f" › {heading}" if heading else ""),
            source_id=base if not slug else f"{base}#{slug}",
            source_updated_at=mtime_iso, timestamp=mtime_iso, original_date=episode_ids.id_day(mtime_iso),
            source=ORIGIN, origin=ORIGIN, body=section,
            # G104 slice 3: a section's ids carry only the heading's slug, so its position in the file is recorded —
            # the one thing that says which old section a renamed heading is (`_matched_sections`).
            extra={**extra, **({episode_staging.SECTION_KEY: {"index": i}} if split else {})},
            queue_for_sleep=authorship == "user", content_sha=sha, writer="folder",
        )
        for i, (slug, heading, section) in enumerate(parts)
    ]


def stage1_passes(text: str) -> int:
    """How many Stage-1 calls Sleep will spend on ``text`` — shown as a count,
    never a price (the 2026-09-03 ruling)."""
    return math.ceil(len(text) / (STAGE1_CHUNK - STAGE1_OVERLAP)) if text.strip() else 0


def _by_relpath(index: dict, folder_id: str) -> dict[str, list[tuple[str, episode_staging.IndexEntry]]]:
    out: dict[str, list[tuple[str, episode_staging.IndexEntry]]] = {}
    for sid, entry in index.items():
        if entry.fm.get("folder_id") == folder_id and entry.fm.get("relpath"):
            out.setdefault(str(entry.fm["relpath"]), []).append((sid, entry))
    return out


def live_file_count(memory_path: Path, folder_id: str) -> int:
    index, _ = episode_staging.scan(private_store.folder(Path(memory_path)))
    return sum(1 for entries in _by_relpath(index, folder_id).values()
               if any(not e.fm.get("source_deleted_at") for _, e in entries))


def reapply_authorship(memory_path: Path, folder_id: str) -> dict:
    """Re-derive whose words each existing episode of the folder holds, from the
    folder's CURRENT rules (F2-back R-B6). Before this, a changed rule reached
    only the files the app happened to re-post, and the owner's review found a
    folder's episodes still labelled by the old rule.

    Idempotent — an episode already matching its rule is not touched, so it runs
    on every save that carries rules. Returns ``{"paths": [bank-relative
    episodes written], "touched": {source_id: episode id — live ones, for the
    paper step}, "to_owner": n, "to_agent": n}``. Holds ``_LOCK`` then (inside
    ``reattribute``) ``STAGE_LOCK`` — the module's documented order."""
    memory_path = Path(memory_path)
    out: dict = {"paths": [], "touched": {}, "to_owner": 0, "to_agent": 0}
    with _LOCK:
        folder = get_folder(memory_path, folder_id)
        if folder is None or is_meetings(folder):   # a meeting's words are its speakers', never a rule's
            return out
        rules = folder.get("authorship") or []
        index, _ = episode_staging.scan(private_store.folder(memory_path))
        for rel, entries in sorted(_by_relpath(index, folder_id).items()):
            who = authorship_for(rel, rules)
            kind = "user" if who == "user" else "assistant"
            for sid, entry in entries:
                if entry.fm.get("authorship") == who and entry.fm.get("evidence_kind") == kind:
                    continue
                if not episode_staging.reattribute(entry.path, extra={"authorship": who, "evidence_kind": kind},
                                                   queue_for_sleep=who == "user"):
                    continue
                out["paths"].append(private_store.rel(entry.path.stem))
                out["to_owner" if who == "user" else "to_agent"] += 1
                # A deleted file's paper claims closed when it was tombstoned:
                # only a live episode goes to the paper step (R-B7).
                if not entry.fm.get("source_deleted_at"):
                    out["touched"][sid] = entry.id
    return out


# --- Sync -------------------------------------------------------------------


def sync(memory_path: Path, folder: dict, files: list[IncomingFile], deleted: list[str], *,
         preview: bool = False, tz_name: str | None = None) -> dict:
    """Stage (or, with ``preview``, only count) one posted batch. Never opens
    the folder; decodes and re-hashes what the app sent. Returns the counts the
    route serialises, plus ``_staged`` (the ``StageResult``) and ``_texts``
    (relpath -> decoded text) for the paper step (Task 3).

    Held under ``_LOCK`` end to end (see the module docstring). ``last_sync`` is
    stamped only when something landed: ``folders.json`` is versioned, and a
    no-change rescan (the app's full pass on launch) stamping it made a
    ``Folder sync`` commit and moved the ``sources`` ETag every time — the
    projection churn ``sleep.next_at`` was taken out of ``_state.md`` for.
    ``sync_state.json`` still records that the sync ran."""
    with _LOCK:
        return _sync_locked(Path(memory_path), folder, files, deleted, preview=preview, tz_name=tz_name)


@dataclass
class _Posted:
    """One posted file that passed the checks: its path, bytes, hash and modification time (UTC ISO)."""
    rel: str
    raw: bytes
    sha: str
    mtime: str


def _matched_sections(vanished: list, appeared: list[episode_staging.EpisodeDraft]) -> dict[str, str]:
    """``{new source id: old source id}`` — a section whose heading was renamed in place (G104 slice 3, ruling 3).

    Only when exactly one section of the file vanished and exactly one appeared, at the SAME position (``section.index``
    on the old episode and on the new draft): deterministic, never by text similarity. An episode written before the
    position was recorded has none, and is never matched (it is emptied, as a removed section is)."""
    if len(vanished) != 1 or len(appeared) != 1:
        return {}
    (old_sid, old), (draft,) = vanished[0], appeared
    held = old.fm.get(episode_staging.SECTION_KEY)
    now = draft.extra.get(episode_staging.SECTION_KEY)
    if isinstance(held, dict) and isinstance(now, dict) and isinstance(held.get("index"), int) \
            and held["index"] == now.get("index"):
        return {draft.source_id: old_sid}
    return {}


def _emptied(folder: dict, relpath: str, old: episode_staging.IndexEntry, sid: str, *, mtime_iso: str, sha: str
            ) -> episode_staging.EpisodeDraft:
    """A section the file no longer has, while the file stays: its episode is revised to an empty body (G104 slice 3,
    ruling 3) — an edit of a source that still exists, so what only its words said settles as removed text, never a
    tombstone (that is a source that is gone, and keeps what it taught)."""
    authorship = authorship_for(relpath, folder.get("authorship") or [])
    extra = {"folder_id": folder["id"], "relpath": relpath, "authorship": authorship,
             "evidence_kind": "user" if authorship == "user" else "assistant"}
    if isinstance(old.fm.get(episode_staging.SECTION_KEY), dict):
        extra[episode_staging.SECTION_KEY] = dict(old.fm[episode_staging.SECTION_KEY])
    return episode_staging.EpisodeDraft(
        title=str(old.fm.get("title") or ""), source_id=sid, source_updated_at=mtime_iso,
        timestamp=str(old.fm.get("timestamp") or mtime_iso), original_date=episode_ids.id_day(mtime_iso),
        source=ORIGIN, origin=ORIGIN, body="", extra=extra, queue_for_sleep=authorship == "user",
        content_sha=sha, writer="folder")


def _sync_locked(memory_path: Path, folder: dict, files: list[IncomingFile], deleted: list[str], *,
                 preview: bool, tz_name: str | None = None) -> dict:
    # Re-read under the lock: the caller's copy may predate a Manage save that
    # landed while this batch waited, and the rules decide authorship.
    folder = get_folder(memory_path, folder["id"]) or folder
    episodes_dir = private_store.folder(memory_path)
    index, _ = episode_staging.scan(episodes_dir)
    mine = _by_relpath(index, folder["id"])
    include = folder.get("include") or DEFAULT_INCLUDE
    exclude = folder.get("exclude") or DEFAULT_EXCLUDE
    rules = folder.get("authorship") or []
    meetings = is_meetings(folder)
    out = {"preview": preview, "files_new": 0, "files_changed": 0, "files_unchanged": 0,
           "files_deleted": 0, "agent_files": 0, "stage1_passes": 0, "errors": [],
           "created": 0, "updated": 0, "renamed": 0, "tombstoned": 0, "resend": []}
    drafts: list[episode_staging.EpisodeDraft] = []
    deleted_sids: list[str] = []
    texts: dict[str, str] = {}
    posted: list[_Posted] = []
    for f in files:
        rel = clean_relpath(f.relpath)
        if rel is None:
            out["errors"].append({"relpath": str(f.relpath)[:200], "reason": "unsafe path"})
            continue
        if not is_included(rel, include, exclude):
            out["errors"].append({"relpath": rel, "reason": "excluded"})
            continue
        try:
            raw = base64.b64decode(f.content_b64, validate=True)
        except (binascii.Error, ValueError):
            out["errors"].append({"relpath": rel, "reason": "bad encoding"})
            continue
        if len(raw) > MAX_FILE_BYTES:
            out["errors"].append({"relpath": rel, "reason": "too large"})
            continue
        sha = hashlib.sha256(raw).hexdigest()
        if sha != (f.sha256 or "").strip().lower():
            out["errors"].append({"relpath": rel, "reason": "checksum mismatch"})
            continue
        try:
            mtime_iso = episode_ids.to_utc_iso(float(f.mtime))
        except (OverflowError, ValueError, OSError, TypeError):
            # NaN, ±inf or a year past 9999: one bad file, not a 500 for the batch.
            out["errors"].append({"relpath": rel, "reason": "bad mtime"})
            continue
        posted.append(_Posted(rel, raw, sha, mtime_iso))

    def take(p: _Posted, *, replaces: str | None = None) -> episode_staging.EpisodeDraft | None:
        """One posted file as drafts for the stager — today's per-file decision: unchanged, new or changed, and a split
        note's sections matched, emptied or created. Returns the file's own draft (a meeting's) for the caller that
        names what it replaces."""
        who = "meeting" if meetings else authorship_for(p.rel, rules)
        kind = None if meetings else "user" if who == "user" else "assistant"
        existing = mine.get(p.rel, [])
        live = [e for _, e in existing if not e.fm.get("source_deleted_at")]
        # Idempotent on (relpath, sha256) AND the authorship the rules give it now
        # — a glob flip must re-stage the same bytes (R-LS10). A meeting declares none: its speakers decide.
        if live and all(e.fm.get("content_sha") == p.sha and e.fm.get("evidence_kind") == kind for e in live):
            out["files_unchanged"] += 1
            return None
        text = p.raw.decode("utf-8", errors="replace").lstrip("﻿")
        texts[p.rel] = text
        new = drafts_for_file(folder, p.rel, text, mtime_iso=p.mtime, sha=p.sha, tz_name=tz_name,
                              memory_path=memory_path)
        if meetings and not new:
            out["errors"].append({"relpath": p.rel, "reason": "not a meeting transcript"})
            return None
        out["files_changed" if existing else "files_new"] += 1
        edits = source_edits.pending_for(memory_path, folder["id"], p.rel, p.sha)   # G244: an agent's edit of these bytes
        for d in new:
            d.edits = edits
        if who == "agent":
            out["agent_files"] += 1
        else:
            out["stage1_passes"] += stage1_passes(text)
        if replaces is not None:
            new[0].replaces = [replaces]
        old_sids = {sid for sid, _ in existing}
        new_sids = {d.source_id for d in new}
        vanished = [(sid, e) for sid, e in existing if sid not in new_sids and not e.fm.get("source_deleted_at")]
        # G104 slice 3, ruling 3: the file still exists, so a section it lost is an edit of it — a renamed heading
        # revises the section it was, a removed one (or a note crossing SPLIT_CHARS either way) is revised to an
        # empty body; only a file that is gone is tombstoned.
        matched = _matched_sections(vanished, [d for d in new if d.source_id not in old_sids]) if not meetings else {}
        for d in new:
            if d.source_id in matched:
                d.replaces = [matched[d.source_id]]
        drafts.extend(new)
        for sid, e in vanished:
            if sid not in matched.values():
                drafts.append(_emptied(folder, p.rel, e, sid, mtime_iso=p.mtime, sha=p.sha))
                drafts[-1].edits = edits
        return new[0] if new else None

    def gone(rel: str) -> list[str]:
        return [sid for sid, e in mine.get(rel, []) if not e.fm.get("source_deleted_at")]

    groups: dict[str, list[_Posted]] = {}
    for p in posted:
        key = meeting_transcripts.file_key(p.rel) if meetings else None
        if key is None:
            take(p)
        else:
            groups.setdefault(key, []).append(p)
    keyed_deleted: dict[str, list[str]] = {}
    for raw_rel in deleted:
        rel = clean_relpath(raw_rel)
        if rel is None:
            continue
        key = meeting_transcripts.file_key(rel) if meetings else None
        if key is not None:
            keyed_deleted.setdefault(key, []).append(rel)
        elif gone(rel):
            out["files_deleted"] += 1
            deleted_sids += gone(rel)
    records: list[tuple[str, list[dict], str | None]] = []
    if meetings:
        holders: dict[str, list[tuple[str, episode_staging.IndexEntry]]] = {}
        for rel, entries in mine.items():
            key = meeting_transcripts.file_key(rel)
            if key is not None:
                holders.setdefault(key, []).extend((sid, e) for sid, e in entries
                                                   if not e.fm.get("source_deleted_at"))
        for key in [*groups, *(k for k in keyed_deleted if k not in groups)]:
            group, dels = groups.get(key, []), keyed_deleted.get(key, [])
            held_by = holders.get(key, [])
            if len(held_by) > 1:
                # Two live episodes already carry this stamp (made before one meeting was one episode): which a copy
                # belongs to would be a guess, so each file keeps its own episode, as before. Never repaired here.
                for p in group:
                    take(p)
                for rel in dels:
                    if gone(rel):
                        out["files_deleted"] += 1
                        deleted_sids += gone(rel)
                continue
            _meeting(key, group, dels, held_by[0] if held_by else None, mine=mine, out=out, take=take,
                     deleted_sids=deleted_sids, records=records)
    out["_texts"] = texts
    if preview:
        out["_staged"] = None
        return out
    staged = episode_staging.stage(drafts, episodes_dir, deleted_source_ids=deleted_sids, bank=memory_path.name)
    out.update(created=staged.created, updated=staged.updated, renamed=staged.renamed,
               tombstoned=staged.tombstoned)
    # A file deleted before Sleep ever read it taught nothing and leaves the queue (`episode_staging.DELETED_UNREAD`):
    # this run's tombstones did so already; one stamped before the rule is settled the same way, once.
    for entries in mine.values():
        for sid, e in entries:
            if sid not in staged.touched and episode_staging.is_deleted_unread(e.fm) \
                    and episode_staging.settle_deleted_unread(e.path):
                staged.paths.append(episode_staging._rel(e.path, episodes_dir))
    # G244: an edit an episode carries now is no longer waiting; one whose words the stager left alone still is (it
    # expires), because nothing carried it.
    source_edits.consume(memory_path, [(folder["id"], d.extra["relpath"], d.content_sha) for d in drafts
                                       if d.edits and d.source_id in staged.touched])
    if meetings:
        _write_records(episodes_dir, records, staged)
        out["resend"] = _resend(episodes_dir, folder["id"])
    out["_staged"] = staged
    if staged.paths:
        set_flags(memory_path, folder["id"], last_sync=episode_ids.utc_now_iso())
    return out



def _meeting(key: str, group: list[_Posted], dels: list[str], holder, *, mine: dict, out: dict, take,
             deleted_sids: list[str], records: list) -> None:
    """One meeting's files in this batch (G104 slice 3): ``key`` is the recorder's stamp, so every file of ``group`` and
    the file the episode already ``holder``s are copies of one meeting. The newest copy by ``(mtime, relpath)`` is the
    one episode's words (:func:`meeting_transcripts.winner`); a newer copy revises the episode in place (same id, one
    conversation for every count), an older or already-replaced copy changes no word and is only recorded
    (``replaced_files``). A deletion of the held file keeps the episode while another copy remains (``held_gone_at``,
    answered by ``resend``) and tombstones it only when none does. ``rename by content`` stays first: a held file
    deleted and posted again under a new name with the same bytes is a rename, never a replacement."""
    Rec = meeting_transcripts.FileRec
    held_sid, held = holder if holder is not None else (None, None)
    fm = held.fm if held is not None else {}
    held_rel = fm.get("relpath") if held is not None else None
    known = [r for r in (Rec.from_dict(x) for x in fm.get(episode_staging.REPLACED_KEY) or []) if r is not None]
    gone_before = bool(fm.get(episode_staging.HELD_GONE_KEY))
    held_deleted = held is not None and held_rel in dels
    out["files_deleted"] += sum(1 for rel in dels if rel == held_rel or any(r.rel == rel for r in known))
    known = [r for r in known if r.rel not in dels]
    held_rec = (Rec(str(held_rel), str(fm.get("content_sha") or ""), str(fm.get("source_updated_at") or ""))
                if held is not None and not gone_before and not held_deleted else None)
    barred = {(r.rel, r.sha) for r in known} if held_rec is not None else set()
    pool: list = []
    for p in group:
        rec = Rec(p.rel, p.sha, p.mtime)
        if held is not None and p.rel == held_rel and fm.get("content_sha") == p.sha:
            pool.append(rec)                    # the held file again: its bytes are the ones the episode holds
        elif (p.rel, p.sha) in barred:
            out["files_unchanged"] += 1         # a copy the episode replaced already: it never wins again
        elif meeting_transcripts.parse(p.raw.decode("utf-8", errors="replace"), p.rel) is None:
            out["errors"].append({"relpath": p.rel, "reason": "not a meeting transcript"})
        else:
            pool.append(rec)
    win = meeting_transcripts.winner(pool, held_rec, known)
    by_rel = {p.rel: p for p in group}
    losers = [r for r in pool if r != win]
    if win is not None and held_rec is not None and win.rel != held_rec.rel and held_rec.rel not in by_rel:
        losers.append(held_rec)
    out["files_unchanged"] += sum(1 for r in losers if r.rel in by_rel)   # recorded, no word moved
    sid_after: str | None = None
    gone_after: str | None = None
    if win is not None:
        p = by_rel.get(win.rel)
        if held is not None and win.rel == held_rel:
            sid_after = held_sid
            if p is not None and fm.get("content_sha") != p.sha:
                take(p)
            elif p is not None:
                out["files_unchanged"] += 1
        elif p is not None:
            if held is not None and held_deleted and fm.get("content_sha") == p.sha:
                deleted_sids.append(held_sid)    # the rename path (`episode_staging`): same bytes, a new name
                draft = take(p)
            else:
                draft = take(p, replaces=held_sid if held is not None else None)
                if held is not None and draft is not None:
                    out["files_new"] -= 1
                    out["files_changed"] += 1
            sid_after = draft.source_id if draft is not None else None
    elif held is not None:
        if known:
            sid_after, gone_after = held_sid, str(fm.get(episode_staging.HELD_GONE_KEY) or episode_ids.utc_now_iso())
        else:
            deleted_sids.append(held_sid)       # no copy of this meeting is left anywhere: a deletion, as before
    if sid_after is not None:
        kept = meeting_transcripts.record(known, losers, win)
        records.append((sid_after, [r.as_dict() for r in kept], gone_after))


def _write_records(episodes_dir: Path, records: list, staged) -> None:
    """The copies each meeting episode remembers, written after the stager (frontmatter only; `set_file_record`)."""
    if not records:
        return
    index, _ = episode_staging.scan(episodes_dir)
    for sid, replaced, gone_at in records:
        entry = index.get(sid)
        if entry is not None and episode_staging.set_file_record(entry.path, replaced=replaced, held_gone_at=gone_at):
            rel = f"{episodes_dir.name}/{entry.path.name}"
            if rel not in staged.paths:
                staged.paths.append(rel)


def _resend(episodes_dir: Path, folder_id: str) -> list[str]:
    """For each meeting whose held file was deleted while another copy remains, the one path to ask the app to post
    again — the newest copy by its recorded time. Every real sync names them until one is posted, so a pass the app
    lost between the deletion and its answer is still answered by the next sync."""
    index, _ = episode_staging.scan(episodes_dir)
    out: list[str] = []
    for sid in sorted(index):
        fm = index[sid].fm
        if fm.get("folder_id") != folder_id or fm.get("source_deleted_at") or not fm.get(episode_staging.HELD_GONE_KEY):
            continue
        copies = (meeting_transcripts.FileRec.from_dict(x) for x in fm.get(episode_staging.REPLACED_KEY) or [])
        pick = meeting_transcripts.newest(r for r in copies if r is not None)
        if pick is not None and pick.rel not in out:
            out.append(pick.rel)
    return out


# --- The project anchor (R-LS13) --------------------------------------------


def ensure_project(memory_path: Path, name: str, *, path: str, device: str) -> tuple[str, bool]:
    """``(project entity id, created)`` for the name the person gave the folder.
    Zero-LLM match against ``project`` pages (Stage 2's direct matcher only);
    otherwise a new ``project`` page, because the person typed the name. Either
    way the page learns ``paths: [{path, device}]``."""
    from api.services import entity_resolver

    memory_path = Path(memory_path)
    name = " ".join((name or "").split())
    if not name:
        return "", False
    projects = [{"id": f.stem, "frontmatter": f.frontmatter} for f in bank_index.files(memory_path, "entities")
                if (f.frontmatter or {}).get("type") == "project"]
    match = entity_resolver._find_direct_candidate_match(
        {"name": name}, entity_resolver.existing_by_name(projects), {})
    entry = {"path": path, "device": device}
    if match is not None:
        eid = match["candidate"]["id"]
        page = memory_path / "entities" / f"{eid}.md"
        parsed = markdown_parser.parse(page)
        fm = dict(parsed.frontmatter)
        paths = [p for p in (fm.get("paths") or []) if isinstance(p, dict)]
        if entry not in paths:
            fm["paths"] = paths + [entry]
            markdown_parser.write(page, fm, parsed.body)
        return eid, False
    eid = sanitize_id(name)
    page = memory_path / "entities" / f"{eid}.md"
    if page.exists():
        eid = f"{eid}-{hashlib.sha1(name.encode()).hexdigest()[:4]}"
        page = memory_path / "entities" / f"{eid}.md"
    today = date.today().isoformat()
    fm = {
        "name": name, "type": "project", "status": "active", "confidence": 0.8,
        "created": today, "last_referenced": today,
        **decay_policy.frontmatter_fields(decay_policy.default_class_for("project")),
        "source_episodes": [], "tags": ["folder"], "related": [], "version": 1,
        "paths": [entry],
        # Ruling 36 D4: the person typed the name, so the project is born from their own words.
        "born": project_birth.folder_birth(today),
    }
    page.parent.mkdir(parents=True, exist_ok=True)
    markdown_parser.write(page, fm, f"## Summary\n{name}: a folder of notes Cicada keeps in memory.")
    return eid, True


# --- Commits (R-LS30, F2-back R-B5) -----------------------------------------

#: The commits git refused, kept in the bank's own git dir — never in the tree,
#: where the ledger would be swept into the next `git add -A` commit (G136 R2).
PENDING_COMMITS_FILENAME = "cicada-pending-commits.json"
#: What a folder, paper or Wispr card says while its save waits (R-B5). Plain
#: words; the Sources card shows the first clause.
COMMIT_FAILED_MESSAGE = ("Couldn't save the latest changes to your memory's history. "
                         "Cicada will try again on the next sync.")
MAX_PENDING_PATHS = 5000
#: How many refused commits a kept path may be part of before it is let go
#: (final review F2). A path git refuses for a lasting reason would otherwise
#: be re-added to every later run of its writer — and to Sleep's flush — and
#: fail each one, so that writer never committed again.
MAX_PATH_ATTEMPTS = 3
_PENDING_LOCK = threading.Lock()


def _pending_file(memory_path: Path) -> Path | None:
    from api.services import bank_registry

    git_dir = bank_registry.git_dir(Path(memory_path))
    return None if git_dir is None else git_dir / PENDING_COMMITS_FILENAME


def pending_commits(memory_path: Path) -> dict[str, dict]:
    """``{writer key: {paths, since, subject, trigger, author, channel, attempts}}``
    — the commits still waiting. ``{}`` for a bank without git, or when none wait."""
    path = _pending_file(memory_path)
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _update_pending(memory_path: Path, key: str, *, add=(), drop=(), failed=(),
                    meta: dict | None = None) -> list[str]:
    """Edit one writer's entry BY PATH (R-B5): ``drop`` what just landed (or
    whose file is gone), ``add`` what must still land. Never a whole-entry
    set or clear: the watcher's batch and a manual Sync of one folder are two
    runs of one writer, and a run that lands must not erase the paths the
    other has just written ahead. An entry with no paths left is removed, and
    the file with the last entry.

    ``failed`` counts one more refused commit against each path (final review
    F2); a path that reaches :data:`MAX_PATH_ATTEMPTS` is let go, and returned
    so the caller can say so."""
    path = _pending_file(memory_path)
    if path is None:
        return []
    with _PENDING_LOCK:
        data = pending_commits(memory_path)
        entry = dict(data.get(key) or {})
        gone = set(drop)
        attempts = {p: int(n) for p, n in (entry.get("attempts") or {}).items()
                    if isinstance(n, int) and p not in gone}
        for p in failed:
            attempts[p] = attempts.get(p, 0) + 1
        given_up = sorted(p for p, n in attempts.items() if n >= MAX_PATH_ATTEMPTS)
        gone |= set(given_up)
        paths = sorted({*(p for p in entry.get("paths") or [] if p not in gone),
                        *(p for p in add if p not in gone)})[:MAX_PENDING_PATHS]
        attempts = {p: n for p, n in attempts.items() if p in paths}
        if paths:
            data[key] = {**entry, **(meta or {}), "paths": paths,
                         "since": entry.get("since") or episode_ids.utc_now_iso()}
            if attempts:
                data[key]["attempts"] = attempts
            else:
                data[key].pop("attempts", None)
        elif key in data:
            data.pop(key)
        else:
            return given_up
        if not data:
            path.unlink(missing_ok=True)
            return given_up
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(path)
        return given_up


_IGNORED_HEADER = "are ignored by one of your .gitignore files:"
_UNMATCHED_RE = re.compile(r"pathspec '([^']+)' did not match any files")


def _refused_by_git(stderr: str, rels) -> set[str]:
    """The paths git itself names as never committable by path (final review
    F2): ignored by the bank's ``.gitignore`` (git lists them, or a directory
    holding them) or matching no file. Retrying them can only fail again."""
    named = set(_UNMATCHED_RE.findall(stderr))
    if _IGNORED_HEADER in stderr:
        for line in stderr.split(_IGNORED_HEADER, 1)[1].splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith(("hint:", "fatal:", "error:")):
                break
            named.add(line)
    out = set()
    for rel in rels:
        for n in named:
            n = n.rstrip("/")
            if n and (rel == n or rel.startswith(n + "/")):
                out.add(rel)
    return out


def _commit_message(subject: str, trigger: str, author: str, rels: list[str], session: str | None = None) -> str:
    from api.services import git_service

    lines = [f"{p}: updated (trigger: {trigger})" for p in rels[:200]]
    if len(rels) > 200:
        lines.append(f"… and {len(rels) - 200} more (trigger: {trigger})")
    return git_service.build_commit_message(subject, lines, authors=[author],
                                            sessions=[session] if session else None)


async def _try_commit(memory_path: Path, subject: str, trigger: str, author: str,
                      rels: list[str], session: str | None = None) -> Exception | None:
    from api.services import git_service

    try:
        await git_service.commit_paths(memory_path, _commit_message(subject, trigger, author, rels, session), rels)
    except Exception as e:  # noqa: BLE001 - kept and said, never raised into a sync
        return e
    return None


async def commit_paths_for(memory_path: Path, paths: list[str], *, subject: str, trigger: str,
                           author: str = "user", channel: str | None = None,
                           land_siblings: bool = True, session: str | None = None) -> bool:
    """A commit scoped to exactly ``paths`` — never ``git add -A`` (R-LS30) — plus
    whatever this same writer could not commit last time (F2-back R-B5).

    ``True`` when nothing is left to commit for this writer: it landed, nothing
    moved, or the bank has no ``.git`` of its own (most unit tests — and ``git``
    would climb into an enclosing repo, the ``agent_commits`` refusal).
    ``False`` when git still refused after R-B2's retries. Then the paths stay
    in the ledger under this writer's key, and ``channel`` (when given) records
    :data:`COMMIT_FAILED_MESSAGE`, so the failure surfaces instead of the pages
    riding the next ``git add -A`` writer's commit under its author — the
    paper-details incident of the owner's 2026-09-23 review.

    One kept path git refuses for a lasting reason must not block the writer
    for good (final review F2): a refusal that is not the index lock drops the
    paths git names as ignored or unmatched, retries once without the kept
    paths so this run's work still lands, and counts the refusal against each
    kept path, letting one go after :data:`MAX_PATH_ATTEMPTS`.

    After a success, ``land_siblings`` lands every other writer kept on the
    same ``channel`` under its own subject, trigger and author (final review
    F3): the channel carries one failure line, so it is cleared only once no
    writer on it is waiting.

    ``session`` (G244): the conversation an agent's commit names as ``Cicada-Session``; kept with the writer's entry, so a
    commit that had to wait lands under it too."""
    from api.services import git_service, sync_state

    memory_path = Path(memory_path)
    if _pending_file(memory_path) is None:
        return True
    key = f"{trigger}|{author}|{channel or ''}"
    kept = [p for p in (pending_commits(memory_path).get(key) or {}).get("paths") or [] if p]
    # A kept path whose file is gone is dropped: `git add` of an untracked
    # missing path fails, and it would fail every later run too.
    gone = [p for p in kept if not (memory_path / p).exists()]
    rels = sorted({p for p in [*paths, *kept] if p and p not in gone})
    fresh = sorted({p for p in paths if p and p not in gone})
    if not rels:
        _update_pending(memory_path, key, drop=gone)
        return True
    meta = {"subject": subject, "trigger": trigger, "author": author, "channel": channel}
    if session:
        meta["session"] = session
    # Written ahead of the commit (the `.decay_watermarked.pending` shape): a
    # crash mid-commit still leaves the next run a list to finish.
    _update_pending(memory_path, key, add=rels, drop=gone, meta=meta)
    err = await _try_commit(memory_path, subject, trigger, author, rels, session)
    if err is None:
        _update_pending(memory_path, key, drop=rels)
    else:
        logger.warning(f"{trigger} commit refused: {len(rels)} path(s) kept for its next run: "
                       f"{type(err).__name__}: {err}")
        # Again, not only ahead: an overlapping run of this writer that landed
        # meanwhile dropped the paths it committed, and these must stay kept.
        _update_pending(memory_path, key, add=rels, meta=meta)
        if not git_service._index_lock_busy(str(err)):
            await _settle_lasting_refusal(memory_path, key, str(err), rels, fresh, subject=subject,
                                          trigger=trigger, author=author, session=session)
    if key in pending_commits(memory_path):
        if channel:
            sync_state.record_error(memory_path, channel, COMMIT_FAILED_MESSAGE)
        return False
    if channel:
        if land_siblings:
            for other, entry in pending_commits(memory_path).items():
                if other == key or entry.get("channel") != channel:
                    continue
                await commit_paths_for(
                    memory_path, [], subject=str(entry.get("subject") or "Saved changes"),
                    trigger=str(entry.get("trigger") or other.split("|", 1)[0]),
                    author=str(entry.get("author") or "cicada"), channel=channel, land_siblings=False,
                    session=entry.get("session") or None)
        if not any(e.get("channel") == channel for e in pending_commits(memory_path).values()):
            sync_state.clear_error(memory_path, channel, COMMIT_FAILED_MESSAGE)
    return True


async def _settle_lasting_refusal(memory_path: Path, key: str, stderr: str, rels: list[str],
                                  fresh: list[str], *, subject: str, trigger: str, author: str,
                                  session: str | None = None) -> None:
    """A refusal that is not the index lock (final review F2): let go of what git
    named as never committable, land what can still land in one retry, and
    count the refusal against every path still kept."""
    refused = _refused_by_git(stderr, rels)
    if refused:
        logger.warning(f"{trigger}: {len(refused)} kept path(s) let go: git will not commit them by path "
                       f"(ignored or no such file)")
        _update_pending(memory_path, key, drop=refused)
    # Retry without what git named; with nothing named, retry this run's own
    # work alone, so one bad kept path cannot hold it back.
    retry = sorted(set(rels) - refused) if refused else fresh
    left = [p for p in rels if p not in refused]
    if retry and retry != rels:
        if await _try_commit(memory_path, subject, trigger, author, retry, session) is None:
            _update_pending(memory_path, key, drop=retry)
            left = [p for p in left if p not in retry]
    given_up = _update_pending(memory_path, key, failed=left)
    if given_up:
        logger.warning(f"{trigger}: {len(given_up)} kept path(s) let go after {MAX_PATH_ATTEMPTS} "
                       f"refused commits; they will ride the next full commit")


async def flush_pending_commits(memory_path: Path) -> int:
    """Commit every kept writer's paths under that writer's own subject, trigger
    and author (R-B5). ``sleep_cycle.run`` calls it before any stage writes, so
    ``_finalize``'s ``git add -A`` never sweeps them under the cycle's model.
    Returns how many writers landed. Never raises."""
    landed = 0
    for key, entry in pending_commits(memory_path).items():
        try:
            ok = await commit_paths_for(
                memory_path, [], subject=str(entry.get("subject") or "Saved changes"),
                trigger=str(entry.get("trigger") or key.split("|", 1)[0]),
                author=str(entry.get("author") or "cicada"), channel=entry.get("channel") or None,
                # This loop reaches every writer itself; a sibling landed from
                # inside one call would be counted again by the next.
                land_siblings=False, session=entry.get("session") or None)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"kept commit not landed: {type(e).__name__}")
            continue
        landed += int(ok)
    return landed

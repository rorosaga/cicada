"""Emptying Recently Deleted: the hard delete (ruling 98 (2), owner 2026-12-04).

"it can remove from everywhere even history". An entry leaves Recently Deleted on the person's Delete Now, on Delete
All, or by itself 30 days after the deletion (:func:`empty_expired`, outside Sleep's window). Emptying removes what the
deletion removed from everywhere Cicada itself keeps a copy:

1. **The bank's history** (``history_purge``): every older version of the deleted conversations becomes the stub the
   tip holds; every page the forget removed leaves every commit; every other older version is passed through the same
   forget rules, the tombstone's mask (the conversations this deletion masked) and a line scrub of the removed pages'
   names that the memory no longer holds anywhere; commit messages lose those names too. The memory as it is now is
   the same tree, byte for byte. Then ``reflog expire`` and ``gc --prune=now``: the old objects are gone, and checked.
2. **Cicada's own stores outside the bank**: the word and meaning indexes (rebuilt, vacuumed); the logs and the
   telemetry ledger (lines naming a removed id or name dropped in place); the page-read counter (rows dropped,
   vacuumed); Sleep's per-commit change cache (dropped: commit ids changed); the derived stores, the continuity index,
   the site lookup cache, logos and previews of removed pages; every other store naming commits by id is brought to
   the new ids.
3. **Every copy**: the home's published log starts again from the rewritten history and its purge counter goes up; a
   replica that sees the counter go up throws its copy away, old objects and all, and copies the home again
   (``replica``). The phone keeps no copy.

The tombstone stays, as keyed hashes only (ruling 98 (A)); the entry, with its plan, goes.

**Resumable.** A journal (``$CICADA_HOME/recently_deleted/<bank key>.purge.json``) holds the entries and the step
reached; a stop at any step is taken up again by the next emptying or at the backend's next start. The rewrite itself
is all or nothing (``history_purge``).

**What Cicada cannot reach** is said in the docs and in the app: the original source (the export, the chat app), Time
Machine or any backup the person made themselves, a page kept on a phone out of reach (until it next connects, or 30
days: ruling 117), and anything already sent to a model provider. Cicada's own backup
on another of the person's computers (``backup``) is reached: the emptying keeps its commit map for it.

The caller holds nothing; :func:`empty` takes the bank's write admission, its page lock and its git writer lock for
the whole run. Counts and step names only reach a log.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import threading
from datetime import date, datetime, timezone
from pathlib import Path

from loguru import logger

from api.services import private_store
from api.services import history_purge

STEPS = ("rewrite", "prune", "outside", "publish", "done")
_BINARY = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".pdf", ".db", ".sqlite", ".zip", ".gz", ".mp3", ".m4a",
           ".mp4", ".mov", ".ico", ".icns")
MIN_NAME = 4
_LOCK = threading.Lock()
_STATE: dict[str, dict] = {}


class EmptyRefused(Exception):
    """Nothing was emptied; the sentence says why."""


# --------------------------------------------------------------------------- the journal


def _dir() -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / "recently_deleted"


def _key(memory_path: Path) -> str:
    from api.services import sleep_local

    return sleep_local.bank_key(Path(memory_path))


def _journal(memory_path: Path) -> Path:
    return _dir() / f"{_key(memory_path)}.purge.json"


def _workdir(memory_path: Path) -> Path:
    return _dir() / f"{_key(memory_path)}.purge"


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def pending(memory_path: Path) -> dict | None:
    try:
        data = json.loads(_journal(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("step") in STEPS else None


def state(memory_path: Path) -> dict | None:
    """What the app shows while an emptying runs: its step, never its contents."""
    with _LOCK:
        live = dict(_STATE.get(_key(memory_path)) or {})
    if live:
        return live
    journal = pending(memory_path)
    return {"step": journal["step"], "entries": len(journal.get("entries") or []), "running": False} if journal else None


# --------------------------------------------------------------------------- what to remove


def _plans(entries: list[dict]):
    from api.services import episode_forget

    return [episode_forget.Plan.from_dict(e["plan"]) for e in entries if isinstance(e.get("plan"), dict)]


def _names(entries: list[dict]) -> list[str]:
    out: dict[str, None] = {}
    for plan in _plans(entries):
        for page, names in plan.pages.items():
            for n in (page, *names):
                n = str(n or "").strip()
                if len(n) >= MIN_NAME:
                    out[n] = None
    return list(out)


def _held_at_tip(memory_path: Path, name: str) -> bool:
    import subprocess

    proc = subprocess.run(["git", "grep", "-q", "-i", "-w", "-F", "-e", name, "HEAD", "--", "."],
                          cwd=str(memory_path), capture_output=True, timeout=600)
    return proc.returncode == 0


def _pattern(names: list[str]) -> re.Pattern | None:
    if not names:
        return None
    return re.compile(r"(?<![\w])(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
                      + r")(?![\w])", re.IGNORECASE)


def _waiting(memory_path: Path) -> set[str]:
    from api.services import recently_deleted

    return {e["id"] for e in recently_deleted.load(memory_path) if e.get("state") == "requested" and e.get("id")}


def _spec(memory_path: Path, entries: list[dict]) -> tuple[history_purge.Spec, dict]:
    from api.services import delete_tombstone, episode_forget

    tip = history_purge.tip_blobs(memory_path)
    plans = _plans(entries)
    episodes = sorted({e for entry in entries for e in entry.get("episodes") or []})
    spec = history_purge.Spec()
    for eid in episodes:
        rel = private_store.rel(eid)
        if rel in tip:
            spec.stub[rel] = tip[rel]
        else:
            spec.drop.add(rel)
    from api.services import claims_ledger

    for plan in plans:
        for page in plan.pages:
            for rel in (f"entities/{page}.md", f"entities/{page}{claims_ledger.SUFFIX}"):
                if rel not in tip:
                    spec.drop.add(rel)
    masked = {rel for entry in entries for rel in entry.get("masked") or []}
    # Every conversation's older versions are checked against the tombstone of what the person confirmed, by its
    # hashes: a session recaptured since, whose turns about it have left the capture window, is masked there too.
    idx = delete_tombstone.settled_index(memory_path, _waiting(memory_path))
    gone = [n for n in _names(entries) if not _held_at_tip(memory_path, n)]
    scrub = _pattern(gone)
    needles = {*(e.lower() for e in episodes)}
    for plan in plans:
        needles.update(p.lower() for p in plan.pages)
        needles.update(c.lower() for c in plan.claims)
    needles.update(n.lower() for n in gone)
    spec.needles = tuple(n.encode("utf-8") for n in needles if n)
    spec.always = {"graph_edges.yaml", *masked}

    def rewrite(rel: str, data: bytes) -> bytes | None:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return data
        if private_store.is_rel(rel) and idx is not None:
            text = delete_tombstone.mask_document(text, idx) or text
        for plan in plans:
            new, _counts = episode_forget.transform(rel, text, plan)
            if new is None:
                return None
            text = new
        if scrub is not None and scrub.search(text):
            text = "".join(line for line in text.splitlines(keepends=True) if not scrub.search(line))
        return text.encode("utf-8")

    def message(data: bytes) -> bytes:
        if scrub is None:
            return data
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return data
        return scrub.sub("[deleted]", text).encode("utf-8")

    def skip(rel: str) -> bool:
        return rel.lower().endswith(_BINARY)   # pictures and indexes are not text

    def match(rel: str, data: bytes) -> bool:
        return private_store.is_rel(rel) and idx is not None and idx.names(data.decode("utf-8", "replace"))

    spec.rewrite = rewrite
    spec.skip = skip
    spec.match = match
    spec.message = message if scrub is not None else None
    return spec, {"episodes": episodes, "pages": sorted({p for plan in plans for p in plan.pages}), "names": gone}


# --------------------------------------------------------------------------- the run


def _set(memory_path: Path, **fields) -> None:
    with _LOCK:
        _STATE.setdefault(_key(memory_path), {}).update(fields)


def _clear(memory_path: Path) -> None:
    with _LOCK:
        _STATE.pop(_key(memory_path), None)


def _busy():
    return EmptyRefused("Sleep is reading the memory; Recently Deleted empties when it is done.")


def _older_versions_name(memory_path: Path) -> bool:
    """Does an older version of a conversation still name something the person deleted (the tombstone's hashes; no
    clear text)? Read only: each version is read once, the memory as it is now never."""
    from api.services import delete_tombstone

    idx = delete_tombstone.settled_index(memory_path, _waiting(memory_path))
    if idx is None:
        return False
    tip = set(history_purge.tip_blobs(memory_path).values())
    log = history_purge._git(memory_path, "log", "--all", "--format=", "--raw", "--no-abbrev",  # noqa: SLF001
                             "--no-renames", "--", private_store.folder(memory_path).name)
    shas = {parts[3] for parts in (line.split() for line in log.splitlines())
            if len(parts) > 4 and parts[3].strip("0") and parts[3] not in tip}
    if not shas:
        return False
    import subprocess

    proc = subprocess.Popen(["git", "cat-file", "--batch"], cwd=str(memory_path), stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE)
    try:
        for sha in sorted(shas):
            proc.stdin.write(f"{sha}\n".encode())
            proc.stdin.flush()
            head = proc.stdout.readline().split()
            if len(head) < 3:
                continue
            data = proc.stdout.read(int(head[2]))
            proc.stdout.read(1)
            if idx.names(data.decode("utf-8", "replace")):
                return True
        return False
    finally:
        proc.kill()
        proc.wait()


def empty(memory_path: Path, entry_ids: list[str] | None = None, *, expired: bool = False) -> dict:
    """Empty these entries (all of them when ``entry_ids`` is None; only the expired ones when ``expired``), or take
    up an emptying a stop interrupted. The person's Delete All with nothing listed still masks any older version of a
    conversation that names something they deleted (one an emptying before 2026-12-04 let through), and is a no-op
    when there is none. Raises :class:`EmptyRefused` (nothing done) or ``history_purge.PurgeFailed`` (every ref put
    back; the entries stay)."""
    from api.services import git_service, page_lock, recently_deleted, replica_guard, write_admission

    memory_path = Path(memory_path)
    if replica_guard.blocks():
        raise EmptyRefused("This computer keeps a copy; Recently Deleted empties on the computer that holds the memory.")
    versions_only = (entry_ids is None and not expired and pending(memory_path) is None
                     and not any(e.get("state") == "deleted" for e in recently_deleted.load(memory_path))
                     and _older_versions_name(memory_path))   # read before the locks: it writes nothing
    with write_admission.shared(memory_path), page_lock.page_lock(memory_path), git_service.write_lock(memory_path):
        if write_admission.holding():
            raise _busy()
        journal = pending(memory_path)
        if journal is None:
            chosen = []
            for e in recently_deleted.load(memory_path):
                if e.get("state") != "deleted":
                    continue
                if expired and recently_deleted.days_left(e) > 0:
                    continue
                if entry_ids is not None and e.get("id") not in entry_ids:
                    continue
                chosen.append(e)
            if not chosen and not versions_only:
                return {"emptied": 0}
            journal = {"v": 1, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "step": "rewrite",
                       "entries": chosen, "refs": history_purge.refs(memory_path)}
            _write(_journal(memory_path), journal)
        try:
            _set(memory_path, running=True, step=journal["step"], entries=len(journal["entries"]))
            return _run(memory_path, journal)
        finally:
            _clear(memory_path)


def _run(memory_path: Path, journal: dict) -> dict:
    from api.services import recently_deleted

    entries = journal["entries"]
    work = _workdir(memory_path)
    out = dict(journal.get("counts") or {})

    def advance(step: str, **extra) -> None:
        journal.update(step=step, **extra)
        journal["counts"] = out
        _write(_journal(memory_path), journal)
        _set(memory_path, step=step)

    if journal["step"] == "rewrite":
        mapping = _resumed_mapping(memory_path, journal, work)
        if mapping is None:
            spec, about = _spec(memory_path, entries)
            res = history_purge.rewrite(memory_path, spec, workdir=work)
            mapping, replaced = res.mapping, res.replaced
            out.update(res.counts())
            out["namesScrubbed"] = len(about["names"])
        else:
            replaced = []
        (work / "map.json").write_text(json.dumps({"mapping": mapping, "replaced": replaced}))
        advance("prune")
    saved = json.loads((work / "map.json").read_text()) if (work / "map.json").is_file() else {}
    mapping, replaced = saved.get("mapping") or {}, saved.get("replaced") or []
    if journal["step"] == "prune":
        history_purge.prune(memory_path)
        out["objectsLeft"] = len(history_purge.absent(memory_path, replaced))
        from api.services import git_service, markdown_parser

        # The per-page history reads lean on the commit-graph's changed-path filters: written again for the new ids.
        git_service.write_commit_graph_sync(memory_path)
        markdown_parser.invalidate_pages(memory_path)
        advance("outside")
    if journal["step"] == "outside":
        out.update(outside(memory_path, entries, mapping))
        advance("publish")
    if journal["step"] == "publish":
        # G282: the map goes first, under the generation about to be published, so the backup computer finds it
        # once it sees the counter (a stop between the two writes the same file again).
        from api.services import backup

        backup.record_purge(memory_path, generation(memory_path) + 1, mapping, replaced)
        out["generation"] = publish(memory_path)
        advance("done")
    ids = {e["id"] for e in entries}
    with recently_deleted._LOCK:  # noqa: SLF001 - the one writer of the list
        recently_deleted._save(memory_path, [e for e in recently_deleted.load(memory_path)  # noqa: SLF001
                                             if e.get("id") not in ids])
    _journal(memory_path).unlink(missing_ok=True)
    shutil.rmtree(work, ignore_errors=True)
    logger.info(f"Recently Deleted emptied {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}: "
                f"{out.get('commitsRewritten', 0)} commits rewritten, {out.get('blobsReplaced', 0)} versions replaced, "
                f"{out.get('objectsLeft', 0)} objects left")
    return {"emptied": len(entries), **out}


def _resumed_mapping(memory_path: Path, journal: dict, work: Path) -> dict | None:
    """A rewrite a stop cut short after git moved the refs: the map comes from both sides' marks."""
    if history_purge.refs(memory_path) == journal.get("refs"):
        return None
    olds = history_purge._marks(work / "old.marks")  # noqa: SLF001
    news = history_purge._marks(work / "new.marks")  # noqa: SLF001
    if not olds or not news:
        return None
    return {olds[m]: news[m] for m in olds if m in news and olds[m] != news[m]}


# --------------------------------------------------------------------------- outside the bank


def _needle(entries: list[dict], names: list[str]) -> re.Pattern | None:
    ids = {e for entry in entries for e in entry.get("episodes") or []}
    for plan in _plans(entries):
        ids.update(plan.pages)
    words = [re.escape(i) for i in sorted(ids, key=len, reverse=True) if i]
    words += [re.escape(n) for n in sorted(names, key=len, reverse=True)]
    if not words:
        return None
    return re.compile(r"(?<![\w-])(?:" + "|".join(words) + r")(?![\w-])", re.IGNORECASE)


def _filter_lines(path: Path, needle: re.Pattern) -> int:
    """Drop the lines naming a removed thing, in place (the same file, so a process appending to it keeps going)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return 0
    text = raw.decode("utf-8", "surrogateescape")
    if not needle.search(text):
        return 0
    lines = text.splitlines(keepends=True)
    kept = [line for line in lines if not needle.search(line)]
    data = "".join(kept).encode("utf-8", "surrogateescape")
    with open(path, "r+b") as fh:
        fh.write(data)
        fh.truncate()
    return len(lines) - len(kept)


def _drop_keys(path: Path, keys: set[str]) -> int:
    """A JSON cache keyed by page id or episode path: those keys go, at any depth."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0

    def walk(value):
        if isinstance(value, dict):
            gone = [k for k in value if k in keys or Path(str(k)).stem in keys]
            n = len(gone)
            for k in gone:
                del value[k]
            for v in value.values():
                n += walk(v)
            return n
        if isinstance(value, list):
            return sum(walk(v) for v in value)
        return 0

    n = walk(data)
    if n:
        _write(path, data)
    return n


def outside(memory_path: Path, entries: list[dict], mapping: dict[str, str]) -> dict:
    """Every store of Cicada's own outside the bank (and the derived indexes inside it), cleaned. Never raises: a store
    that cannot be cleaned is counted, and the run goes on."""
    from api.services import (continuity, continuity_sessions, derived_store, diagnostics, org_sites, page_reads,
                              search_index, sleep_local, sync_publish, training_record, vector_index)
    from api.services.auth import cicada_home

    memory_path = Path(memory_path)
    home = cicada_home()
    plans = _plans(entries)
    pages = {p for plan in plans for p in plan.pages}
    episodes = {e for entry in entries for e in entry.get("episodes") or []}
    names = [n for n in _names(entries) if not _held_at_tip(memory_path, n)]
    needle = _needle(entries, names)
    out = {"logLines": 0, "telemetryLines": 0, "pageReads": 0, "cacheKeys": 0, "cacheFiles": 0, "remapped": 0,
           "failed": 0}

    def attempt(label: str, fn) -> None:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - one store never stops the rest
            out["failed"] += 1
            logger.warning(f"Emptying: {label} could not be cleaned ({type(exc).__name__})")

    def indexes() -> None:
        vector_index.forget_passages(memory_path, tuple(names), tuple(sorted(episodes)))
        for db in (memory_path / vector_index.INDEX_DB_FILE,):
            if db.is_file():
                with sqlite3.connect(str(db), timeout=30) as conn:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    conn.execute("VACUUM")
        search_index._discard_files(search_index.db_path(memory_path))  # noqa: SLF001 - rebuilt from the tree
        search_index.rebuild_fresh(memory_path)

    def logs() -> None:
        repo = Path(__file__).resolve().parents[2]
        for d in diagnostics.log_dirs(home, repo):
            for f in sorted(d.glob("*.log*")) if d.is_dir() else []:
                if f.is_file() and not f.name.endswith((".gz", ".zip")):
                    out["logLines"] += _filter_lines(f, needle)

    def telemetry() -> None:
        for f in sorted((home / "telemetry").glob("*.jsonl")):
            out["telemetryLines"] += _filter_lines(f, needle)

    def reads() -> None:
        out["pageReads"] += page_reads.forget_pages(memory_path, pages)
        from api.services import lazy_articles

        out["pageReads"] += lazy_articles.forget_pages(memory_path, pages)
        from api.services import judge_log
        from api.services.id_utils import sanitize_id

        judge_log.forget_pages(memory_path, pages | {sanitize_id(n) for n in names})
        from api.services import working_rules

        working_rules.forget(memory_path, episodes)

    def asked() -> None:
        # G283: the person's Delete already took these; this takes a call made since that named them.
        training_record.forget(episodes=episodes, pages=pages, names=names)
        training_record.finish_forgets()

    def caches() -> None:
        # Sleep's per-commit answers are keyed by commit ids that no longer exist: derived, so they go whole.
        shutil.rmtree(sleep_local.bank_dir(memory_path, create=False) / "changes", ignore_errors=True)
        derived_store.forget(memory_path)
        # The page headers kept across a restart hold the removed pages' frontmatter: a cache, so it goes whole.
        from api.services import header_snapshot

        header_snapshot.forget(memory_path)
        # The continuity index is derived from the captured conversations: it goes, and is built again on use.
        (home / "continuity" / f"{continuity_sessions.bank_file_id(memory_path)}{continuity.INDEX_SUFFIX}").unlink(
            missing_ok=True)
        keys = pages | episodes | {private_store.rel(e) for e in episodes}
        for f in (org_sites._cache_path(memory_path),  # noqa: SLF001 - its one path
                  sync_publish.bank_dir(memory_path, create=False) / "captured.json"):
            if f is not None and Path(f).is_file():
                out["cacheKeys"] += _drop_keys(Path(f), keys)
        for folder in (home / "logos", home / "previews", memory_path / "assets" / "pictures"):
            if not folder.is_dir():
                continue
            for f in folder.rglob("*"):
                if f.is_file() and f.stem in pages:
                    f.unlink(missing_ok=True)
                    out["cacheFiles"] += 1

    def ids() -> None:
        stores = [recently_deleted_file(memory_path)]
        for folder in (sleep_local.bank_dir(memory_path, create=False), sync_publish.bank_dir(memory_path, create=False)):
            if folder.is_dir():
                stores += [f for f in folder.iterdir() if f.is_file() and f.suffix in (".json", ".jsonl")]
        for f in stores:
            if f.is_file() and history_purge.remap_file(f, mapping):
                out["remapped"] += 1
        # The bank's own files that name a commit (an undo pointer): brought to the new ids in one commit of their own.
        out["remapped"] += _remap_tip(memory_path, mapping)

    attempt("indexes", indexes)
    if needle is not None:
        attempt("logs", logs)
        attempt("telemetry", telemetry)
    attempt("page reads", reads)
    attempt("training record", asked)
    attempt("caches", caches)
    attempt("commit ids", ids)
    return out


def recently_deleted_file(memory_path: Path) -> Path:
    return _dir() / f"{_key(memory_path)}.json"


def _remap_tip(memory_path: Path, mapping: dict[str, str]) -> int:
    import subprocess

    from api.services import git_service

    if not mapping:
        return 0
    proc = subprocess.run(["git", "grep", "-l", "-z", "-E", "[0-9a-f]{40}", "HEAD", "--", "."], cwd=str(memory_path),
                          capture_output=True, timeout=600)
    rels = [p.split(":", 1)[1] for p in proc.stdout.decode("utf-8", "replace").split("\0") if ":" in p]
    changed = [rel for rel in rels if history_purge.remap_file(memory_path / rel, mapping)]
    if changed:
        git_service.commit_touched_sync(memory_path, git_service.build_commit_message(
            f"Commit ids updated after Recently Deleted was emptied {date.today().isoformat()}",
            [f"{r}: updated (trigger: recently-deleted/emptied)" for r in changed], authors=["cicada"]), changed)
    return len(changed)


# --------------------------------------------------------------------------- copies


def _purged_file(memory_path: Path) -> Path:
    from api.services import sync_publish

    return sync_publish.bank_dir(memory_path, create=True) / "purged.json"


def generation(memory_path: Path) -> int:
    """How many times this memory's history was rewritten by an emptying: a copy behind it copies the home again."""
    from api.services import sync_publish

    try:
        path = sync_publish.bank_dir(memory_path, create=False) / "purged.json"
        return int(json.loads(path.read_text()).get("generation") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def publish(memory_path: Path) -> int:
    """The rewritten history is the one every copy follows from now on (the person's Delete is the consent ruling
    51e3's "publish from here" asks for), and the purge counter goes up."""
    from api.services import sync_log

    gen = generation(memory_path) + 1
    _write(_purged_file(memory_path), {"generation": gen, "at": datetime.now(timezone.utc).isoformat()})
    try:
        sync_log.publish_from_here(memory_path)
    except Exception as exc:  # noqa: BLE001 - a log not published yet rebuilds on its next read
        logger.warning(f"Emptying: the log could not be published again ({type(exc).__name__})")
    return gen


# --------------------------------------------------------------------------- the schedule


def empty_expired(memory_path: Path) -> dict:
    """The daily pass: an emptying a stop interrupted first, then whatever is past its 30 days. Quiet when Sleep is
    reading (it runs again on the next pass)."""
    from api.services import recently_deleted, write_admission

    if write_admission.probe():
        return {"emptied": 0, "waiting": True}
    due = pending(memory_path) is not None or any(
        e.get("state") == "deleted" and recently_deleted.days_left(e) <= 0 for e in recently_deleted.load(memory_path))
    if not due:
        return {"emptied": 0}
    try:
        return empty(memory_path, expired=True)
    except EmptyRefused:
        return {"emptied": 0, "waiting": True}


# --------------------------------------------------------------------------- one run at a time, off the request


_RUNNER = threading.Lock()


def _empty_banks(root: Path | None, entry_ids: list[str] | None, expired: bool) -> None:
    """The trashed banks go on the same schedule and the same buttons (``bank_trash``). Nothing on a computer that
    only keeps a copy."""
    from api.services import bank_trash, replica_guard

    if root is None or replica_guard.blocks():
        return
    bank_trash.purge(Path(root), None if entry_ids is None else set(entry_ids), expired=expired)


def start(memory_path: Path, entry_ids: list[str] | None, *, expired: bool = False, root: Path | None = None) -> bool:
    """Start an emptying in the background (the person's Delete Now or Delete All, the daily pass). ``False`` when one
    is already running. Its step shows in :func:`state`; a refusal or failure leaves a sentence there. ``root`` is the
    memory root whose `.trash/` holds deleted banks: they are emptied by the same call."""
    memory_path = Path(memory_path)
    if not _RUNNER.acquire(blocking=False):
        return False

    def run() -> None:
        try:
            _empty_banks(root, entry_ids, expired)
            empty(memory_path, entry_ids, expired=expired)
            _last(memory_path, None)
        except EmptyRefused as exc:
            _last(memory_path, str(exc))
        except history_purge.PurgeFailed as exc:
            _last(memory_path, f"{exc} Everything is as it was; it will be tried again.")
        except Exception as exc:  # noqa: BLE001 - the daily pass tries again
            logger.warning(f"Emptying Recently Deleted failed ({type(exc).__name__})")
            _last(memory_path, "Emptying stopped part way; it carries on by itself.")
        finally:
            _RUNNER.release()

    threading.Thread(target=run, name="recently-deleted-empty", daemon=True).start()
    return True


_LAST: dict[str, str | None] = {}


def _last(memory_path: Path, sentence: str | None) -> None:
    with _LOCK:
        _LAST[_key(memory_path)] = sentence


def last_problem(memory_path: Path) -> str | None:
    with _LOCK:
        return _LAST.get(_key(memory_path))


def running() -> bool:
    return _RUNNER.locked()


#: The daily pass: first a few minutes after the backend starts (an emptying a stop cut short is taken up), then
#: every few hours, so nothing waits much past its 30 days.
FIRST_PASS_S = 300
EVERY_S = 6 * 3600


async def schedule(get_memory_path, get_root=None) -> None:
    import asyncio

    await asyncio.sleep(FIRST_PASS_S)
    while True:
        try:
            mp = Path(get_memory_path())
            from api.services import recently_deleted, replica_guard

            root = Path(get_root()) if get_root else None
            from api.services import bank_trash

            due = pending(mp) is not None or any(
                e.get("state") == "deleted" and recently_deleted.days_left(e) <= 0 for e in recently_deleted.load(mp))
            banks_due = root is not None and bank_trash.due(root)
            if (due or banks_due) and not replica_guard.blocks():
                from api.services import write_admission

                if not write_admission.probe():
                    start(mp, None, expired=True, root=root)
        except Exception as exc:  # noqa: BLE001 - never stops the loop
            logger.warning(f"Recently Deleted's daily pass skipped ({type(exc).__name__})")
        await asyncio.sleep(EVERY_S)

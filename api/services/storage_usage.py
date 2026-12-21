"""How much room Cicada takes on this computer, and where (Settings → Storage, owner 2026-12-05).

The owner: "a storage page or part in settings where we can see how much storage cicada is taking and a breakdown,
snappy". One snapshot, measured off the event loop, kept in memory and in ``$CICADA_HOME/storage_usage.json`` so the
page opens on the last numbers at once (a fresh backend included) and the next ones replace them in place.

The rails this keeps:

* **Only Cicada's own folders are measured**: the memory root (every bank, its history, its indexes, the put-aside
  banks) and ``$CICADA_HOME``, plus the fixed log folders ``diagnostics.log_dirs`` names. The walk never follows a link,
  never reads a file (``stat`` only), and never enters ``~/Library``: the app measures its own folders there and posts
  the totals (:func:`set_app`).
* **Categories, never names**: a row is an id and a plain label; no file name, page, conversation or path leaves here.
  A bank is named by its bank name, which the person gave it and the Privacy page already shows.
* **Clear only what is disposable** (rails, "Derived indexes are disposable"): the word index, logos, previews and the
  working caches. Each is rebuilt when next needed. Nothing else here deletes; Recently Deleted's Empty is ruling 98's
  hard delete on its own page.
* **The server's own token only** (``auth.MASTER_ONLY_PREFIXES``): a paired device and the remote connector never
  see it; no MCP tool reads it.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

from api.services import osfiles, private_store

STATE_FILE = "storage_usage.json"
APP_FILE = "storage_app.json"
FORMAT = 1
#: A snapshot younger than this is served without a new measure being started.
FRESH_SECONDS = 60.0

# --------------------------------------------------------------------------- the categories

#: The bar's segments, in order. Every row belongs to one.
GROUPS: tuple[tuple[str, str], ...] = (
    ("memory", "Pages and conversations"),
    ("history", "History"),
    ("indexes", "Search indexes"),
    ("caches", "Caches"),
    ("media", "Media and pictures"),
    ("model", "Search model"),
    ("system", "Logs and other files"),
    ("app", "The app"),
)


@dataclass(frozen=True)
class Kind:
    id: str
    group: str
    label: str
    clearable: bool = False
    #: The one line under the row: what it is, or what Clear does.
    note: str = ""


#: Rows inside each bank.
BANK_KINDS: tuple[Kind, ...] = (
    Kind("pages", "memory", "Pages"),
    Kind("conversations", "memory", "Conversations"),
    Kind("claims", "memory", "Fact ledgers"),
    Kind("bank_other", "memory", "Questions and bookkeeping"),
    Kind("bank_files", "media", "Pictures and site captures"),
    Kind("git", "history", "History"),
)

#: Rows that add up across banks or live outside every bank, in the order the page lists them.
KINDS: tuple[Kind, ...] = (
    Kind("word_index", "indexes", "Word index", True, "Rebuilt from your memory, in about a minute."),
    Kind("meaning_index", "indexes", "Meaning index"),
    Kind("picture_index", "indexes", "Picture index"),
    Kind("logos", "caches", "Logos", True, "Fetched again when a page shows one."),
    Kind("previews", "caches", "Link previews", True, "Fetched again when a link shows one."),
    Kind("working", "caches", "Working caches", True, "Rebuilt as Cicada needs them."),
    Kind("book_covers", "media", "Book covers"),
    Kind("media", "media", "Media and recordings"),
    Kind("chat_pictures", "media", "Chat pictures"),
    Kind("people_pictures", "media", "People's photos"),
    Kind("faces", "media", "Contacts faces"),
    Kind("video_queue", "caches", "Video queue"),
    Kind("search_model", "model", "Search model download"),
    Kind("traces", "system", "Activity traces", note="Sealed. Only the size is shown."),
    Kind("training_record", "system", "Training record", note="Sealed. Only the size is shown."),
    Kind("logs", "system", "Logs"),
    Kind("usage", "system", "Usage counts"),
    Kind("backups", "system", "Put-aside banks and skills"),
    Kind("agent_browser", "system", "Agent browser"),
    Kind("engines", "system", "Reading engines' files"),
    Kind("other", "system", "Everything else"),
    Kind("app_caches", "app", "App caches", True, "Cleared by the app."),
    Kind("app_support", "app", "App settings and data"),
)
_BY_ID = {k.id: k for k in (*BANK_KINDS, *KINDS)}
CLEARABLE = frozenset(k.id for k in KINDS if k.clearable and not k.id.startswith("app_"))

# Top-level names under $CICADA_HOME that a row claims; everything else there is "other".
_HOME_ROWS: dict[str, str] = {
    "logos": "logos",
    "previews": "previews",
    "image-cache": "previews",
    "cache": "working",
    "derived": "working",
    "books": "book_covers",
    "files": "media",
    "chat-media": "chat_pictures",
    "people": "people_pictures",
    "video_queue": "video_queue",
    "models": "search_model",
    "traces": "traces",
    "training-record": "training_record",
    "logs": "logs",
    "telemetry": "usage",
    "skills-archive": "backups",
    "agent-chrome": "agent_browser",
    "codex": "engines",
    "engine-scratch": "engines",
}
#: A bank's own files that are not its memory: its indexes (counted under their own rows) and the folders below.
_BANK_SKIP = {".git", "banks", ".trash", "banks.yaml"}
_PAGE_DIRS = ("entities", "hubs", "backlog", "design", "_procedures")
_SQLITE_SUFFIXES = ("", "-wal", "-shm", "-journal")


# --------------------------------------------------------------------------- measuring


def _library() -> Path:
    return Path.home() / "Library"


@private_store.raw("a size, never what a file says")
def _size(path: Path, *, skip: frozenset[str] = frozenset(), library: Path | None = None) -> int:
    """Bytes on disk under ``path`` (allocated blocks, as ``du`` counts): ``stat`` only, never a link, never ``~/Library``."""
    library = library or _library()
    try:
        st = path.lstat()
    except OSError:
        return 0
    if not os.path.isdir(path) or path.is_symlink():
        return osfiles.disk_bytes(st) if not path.is_symlink() else 0
    total = 0
    stack = [str(path)]
    lib = str(library)
    first = True
    while stack:
        current = stack.pop()
        if current == lib or current.startswith(lib + os.sep):
            continue
        try:
            entries = os.scandir(current)
        except OSError:
            continue
        with entries:
            for entry in entries:
                if first and entry.name in skip:
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                    elif not entry.is_symlink():
                        total += osfiles.disk_bytes(entry.stat(follow_symlinks=False))
                except OSError:
                    continue
        first = False
    return total


def _sqlite_size(db: Path) -> int:
    return sum(_size(Path(f"{db}{s}")) for s in _SQLITE_SUFFIXES)


def _picture_bytes(db: Path) -> int:
    """The picture index's share of the meaning index's file (one SQLite file holds both): its tables' pages, read
    through ``dbstat`` on a read-only connection. 0 when ``dbstat`` is missing or the file is busy."""
    if not db.is_file():
        return 0
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return 0
    try:
        row = conn.execute("SELECT COALESCE(SUM(pgsize), 0) FROM dbstat WHERE name LIKE '%images%' "
                           "OR name = 'look_vectors'").fetchone()
        return int(row[0] or 0)
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def _bank_rows(path: Path, *, legacy: bool) -> tuple[dict[str, int], dict[str, int]]:
    """One bank's own rows, and its shares of the shared rows (indexes, captures)."""
    from api.services import bank_registry, search_index, vector_index

    rows = {k.id: 0 for k in BANK_KINDS}
    shared = {"word_index": 0, "meaning_index": 0, "picture_index": 0}
    word_db = search_index.db_path(path)
    meaning_db = path / vector_index.INDEX_DB_FILE
    index_names = {Path(f"{db}{s}").name for db in (word_db, meaning_db) for s in _SQLITE_SUFFIXES}
    shared["word_index"] = _sqlite_size(word_db)
    meaning = _sqlite_size(meaning_db)
    pictures = min(_picture_bytes(meaning_db), meaning)
    shared["meaning_index"] = meaning - pictures
    shared["picture_index"] = pictures
    git = bank_registry.git_dir(path)
    rows["git"] = _size(git) if git is not None else 0
    try:
        top = list(os.scandir(path))
    except OSError:
        top = []
    for entry in top:
        name = entry.name
        if name in index_names or name == ".git" or (legacy and name in _BANK_SKIP):
            continue
        p = Path(entry.path)
        if name == "entities":
            claims = 0
            whole = 0
            try:
                with os.scandir(p) as it:
                    for f in it:
                        try:
                            if f.is_dir(follow_symlinks=False):
                                whole += _size(Path(f.path))
                            elif not f.is_symlink():
                                size = osfiles.disk_bytes(f.stat(follow_symlinks=False))
                                whole += size
                                if f.name.endswith(".claims.jsonl"):
                                    claims += size
                        except OSError:
                            continue
            except OSError:
                pass
            rows["claims"] += claims
            rows["pages"] += whole - claims
        elif name in _PAGE_DIRS:
            rows["pages"] += _size(p)
        elif name == "episodes":
            rows["conversations"] += _size(p)
        elif name == "assets":
            rows["bank_files"] += _size(p)
        else:
            rows["bank_other"] += _size(p)
    return rows, shared


def _recently_deleted(path: Path, home: Path) -> dict:
    """How many entries wait in the bank's Recently Deleted, and the bytes of its own record. What emptying frees in the
    history is not known before the rewrite, so it is not guessed."""
    from api.services import hard_delete

    f = hard_delete.recently_deleted_file(path)
    count = 0
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        count = sum(1 for e in data.get("entries") or [] if isinstance(e, dict) and e.get("state") == "deleted")
    except (OSError, ValueError, AttributeError):
        pass
    size = _size(f) + _size(f.with_suffix(".purge.json")) + _size(f.with_suffix(".purge"))
    return {"count": count, "bytes": size}


def _banks(root: Path) -> list[tuple[str, Path, bool, bool]]:
    from api.services import bank_registry

    try:
        listed = bank_registry.list_banks(root)["banks"]
    except Exception:  # noqa: BLE001 - an unreadable registry still measures the root
        listed = [{"name": "default", "active": True, "legacy": True, "demo": False}]
    out = []
    for b in listed:
        path = bank_registry.bank_dir(root, b["name"])
        out.append((b["name"], path, bool(b.get("active")), bool(b.get("legacy")) or path == root))
    return out


def _app_rows(home: Path) -> dict[str, int] | None:
    try:
        data = json.loads((home / APP_FILE).read_text(encoding="utf-8"))
        return {"app_caches": max(0, int(data.get("caches", 0))), "app_support": max(0, int(data.get("support", 0)))}
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def measure(root: Path, home: Path, repo: Path | None = None) -> dict:
    """The whole snapshot. Blocking (seconds on a large home): run it off the event loop."""
    from api.services import diagnostics

    started = time.monotonic()
    root, home = Path(root), Path(home)
    totals = {k.id: 0 for k in KINDS}
    banks = []
    bank_paths: set[str] = set()
    for name, path, active, legacy in _banks(root):
        rows, shared = _bank_rows(path, legacy=legacy)
        for key, value in shared.items():
            totals[key] += value
        rd = _recently_deleted(path, home)
        bank_paths.add(str(path))
        banks.append({"name": name, "active": active, "bytes": sum(rows.values()),
                      "rows": [_row(k.id, rows[k.id]) for k in BANK_KINDS], "recentlyDeleted": rd})
    # Put-aside banks (a bank's Delete moves it to <root>/.trash/).
    totals["backups"] += _size(root / ".trash")
    # $CICADA_HOME, top level by top level.
    try:
        top = list(os.scandir(home))
    except OSError:
        top = []
    pictures = home / "pictures"
    for entry in top:
        p = Path(entry.path)
        if entry.name == "pictures":
            continue
        if entry.name in ("recently_deleted",):
            continue  # counted on each bank's Recently Deleted
        totals[_HOME_ROWS.get(entry.name, "other")] += _size(p)
    # Pictures: Contacts faces per bank, the rest (chat and people pictures Cicada keeps) beside them.
    if pictures.is_dir():
        for bank in (d for d in pictures.iterdir() if d.is_dir() and not d.is_symlink()):
            faces = _size(bank / "contacts")
            totals["faces"] += faces
            totals["people_pictures"] += _size(bank) - faces
        totals["other"] += sum(_size(f) for f in pictures.iterdir() if f.is_file())
    rd_dir = home / "recently_deleted"
    counted_rd = sum(b["recentlyDeleted"]["bytes"] for b in banks)
    totals["other"] += max(0, _size(rd_dir) - counted_rd)
    # Logs outside the home (launchd's folder, a developer checkout's logs/).
    for d in diagnostics.log_dirs(home, repo):
        if d != home / "logs" and d.is_dir() and str(d) not in bank_paths:
            totals["logs"] += _size(d)
    app = _app_rows(home)
    if app:
        totals.update(app)
    rows = [_row(k.id, totals[k.id]) for k in KINDS if not k.id.startswith("app_") or app is not None]
    groups = {g: 0 for g, _ in GROUPS}
    for b in banks:
        for r in b["rows"]:
            groups[r["group"]] += r["bytes"]
    for r in rows:
        groups[r["group"]] += r["bytes"]
    total = sum(groups.values())
    elapsed = round(time.monotonic() - started, 2)
    logger.debug(f"Storage measured in {elapsed}s")
    return {
        "format": FORMAT,
        "measuredAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "totalBytes": total,
        "groups": [{"id": g, "label": label, "bytes": groups[g]} for g, label in GROUPS],
        "banks": banks,
        "rows": rows,
        "appReported": app is not None,
    }


def _row(kind_id: str, size: int) -> dict:
    k = _BY_ID[kind_id]
    return {"id": k.id, "group": k.group, "label": k.label, "bytes": int(size), "clearable": k.clearable,
            "note": k.note}


# --------------------------------------------------------------------------- the cached snapshot


class _Cache:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.snapshot: dict | None = None
        self.at: float = float("-inf")
        self.worker: threading.Thread | None = None
        self.error: bool = False


_CACHE = _Cache()


def _home() -> Path:
    from api.services.auth import cicada_home

    return cicada_home()


def _repo() -> Path:
    return Path(__file__).resolve().parents[2]


def _load(home: Path) -> dict | None:
    try:
        data = json.loads((home / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("format") == FORMAT else None


def _save(home: Path, snapshot: dict) -> None:
    try:
        home.mkdir(parents=True, exist_ok=True)
        tmp = home / f".{STATE_FILE}.tmp"
        tmp.write_text(json.dumps(snapshot, separators=(",", ":")), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(home / STATE_FILE)
    except OSError as exc:
        logger.warning(f"Storage: the snapshot could not be kept ({type(exc).__name__})")


def _run(root: Path, home: Path) -> None:
    try:
        snapshot = measure(root, home, _repo())
    except Exception as exc:  # noqa: BLE001 - the last numbers stay; the next read tries again
        logger.warning(f"Storage: measuring failed ({type(exc).__name__})")
        with _CACHE.lock:
            _CACHE.error = True
            _CACHE.worker = None
        return
    _save(home, snapshot)
    with _CACHE.lock:
        _CACHE.snapshot = snapshot
        _CACHE.at = time.monotonic()
        _CACHE.error = False
        _CACHE.worker = None


def refresh(root: Path, *, home: Path | None = None) -> bool:
    """Start one measure in the background unless one is running. True when one was started."""
    home = home or _home()
    with _CACHE.lock:
        if _CACHE.worker is not None and _CACHE.worker.is_alive():
            return False
        worker = threading.Thread(target=_run, args=(Path(root), home), name="storage-usage", daemon=True)
        _CACHE.worker = worker
    worker.start()
    return True


def measuring() -> bool:
    with _CACHE.lock:
        return _CACHE.worker is not None and _CACHE.worker.is_alive()


def snapshot(root: Path, *, home: Path | None = None, fresh_seconds: float = FRESH_SECONDS) -> dict:
    """The last numbers at once, never waiting on a measure: in memory, else the kept file, else an empty shape with
    ``measuring`` true. A snapshot older than ``fresh_seconds`` starts a new measure in the background."""
    home = home or _home()
    with _CACHE.lock:
        held, at = _CACHE.snapshot, _CACHE.at
    if held is None:
        held = _load(home)
        if held is not None:
            with _CACHE.lock:
                if _CACHE.snapshot is None:
                    _CACHE.snapshot = held
    if held is None or time.monotonic() - at > fresh_seconds:
        refresh(root, home=home)
    body = dict(held) if held is not None else _empty()
    body["measuring"] = measuring()
    return body


def _empty() -> dict:
    return {"format": FORMAT, "measuredAt": None, "totalBytes": 0,
            "groups": [{"id": g, "label": label, "bytes": 0} for g, label in GROUPS],
            "banks": [], "rows": [], "appReported": False}


def etag(body: dict) -> str:
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return '"' + hashlib.sha1(raw).hexdigest()[:20] + '"'


def forget_cache() -> None:
    """Tests: drop what this process holds."""
    with _CACHE.lock:
        _CACHE.snapshot = None
        _CACHE.at = float("-inf")
        _CACHE.worker = None


# --------------------------------------------------------------------------- the app's own folders


def set_app(caches: int, support: int, *, home: Path | None = None) -> None:
    """The app's own totals (its caches and its settings and data in ``~/Library``), measured by the app: the backend
    never stats ``~/Library``."""
    home = home or _home()
    home.mkdir(parents=True, exist_ok=True)
    tmp = home / f".{APP_FILE}.tmp"
    tmp.write_text(json.dumps({"caches": int(max(0, caches)), "support": int(max(0, support)),
                               "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(home / APP_FILE)
    with _CACHE.lock:
        held = _CACHE.snapshot
    if held is not None:
        updated = _with_app(held, {"app_caches": int(max(0, caches)), "app_support": int(max(0, support))})
        with _CACHE.lock:
            _CACHE.snapshot = updated
        _save(home, updated)


def _with_app(held: dict, app: dict[str, int]) -> dict:
    rows = [r for r in held.get("rows") or [] if not str(r.get("id", "")).startswith("app_")]
    rows += [_row(k, v) for k, v in app.items()]
    groups = [dict(g) for g in held.get("groups") or []]
    for g in groups:
        if g["id"] == "app":
            g["bytes"] = sum(app.values())
    total = sum(g["bytes"] for g in groups)
    return {**held, "rows": rows, "groups": groups, "totalBytes": total, "appReported": True}


# --------------------------------------------------------------------------- Clear


class ClearRefused(Exception):
    pass


def _empty_folder(folder: Path, *, keep: tuple[str, ...] = (".lock", ".rule")) -> int:
    """Remove the files a cache folder holds, at any depth, keeping its folders' lock and rule markers (a writer that
    holds a lock keeps the same lock file). Never follows a link. Returns the bytes removed."""
    if not folder.is_dir() or folder.is_symlink():
        return 0
    freed = 0
    for current, dirs, files in os.walk(folder, topdown=False, followlinks=False):
        for name in files:
            if name.endswith(keep):
                continue
            p = Path(current) / name
            try:
                size = osfiles.disk_bytes(p.lstat())
                p.unlink()
                freed += size
            except OSError:
                continue
        for name in dirs:
            try:
                (Path(current) / name).rmdir()  # only when nothing was kept in it
            except OSError:
                continue
    return freed


def clear(kind: str, root: Path, active_path: Path, *, home: Path | None = None) -> int:
    """Clear one disposable row. Returns the bytes freed. Refuses anything that is not listed as clearable."""
    from api.services import search_index

    if kind not in CLEARABLE:
        raise ClearRefused("Only caches and the word index can be cleared here.")
    home = home or _home()
    freed = 0
    if kind == "word_index":
        # Each bank's file goes under that bank's own index lock (a build or Sleep's refresh holds it while it writes),
        # with its in-process stamps, so the next search builds anew; the bank in use is rebuilt now, in the background.
        for _name, path, _active, _legacy in _banks(Path(root)):
            db = search_index.db_path(path)
            size = _sqlite_size(db)
            if not size:
                continue
            state = search_index._state(path)  # noqa: SLF001 - its own per-bank state and lock
            with state.lock:
                search_index._discard_files(db)  # noqa: SLF001 - its own discard (the db and its WAL together)
                state.stamps = None
                state.generation = None
            freed += size
        threading.Thread(target=_rebuild_words, args=(Path(active_path),), name="storage-word-index",
                         daemon=True).start()
    elif kind == "logos":
        freed += _empty_folder(home / "logos")
    elif kind == "previews":
        freed += _empty_folder(home / "previews") + _empty_folder(home / "image-cache")
    elif kind == "working":
        freed += _empty_folder(home / "cache") + _empty_folder(home / "derived")
    refresh(Path(root), home=home)
    return freed


def _rebuild_words(active_path: Path) -> None:
    from api.services import search_index

    try:
        search_index.rebuild_fresh(active_path)
    except Exception as exc:  # noqa: BLE001 - derived: the next search builds it
        logger.warning(f"Storage: the word index rebuild stopped ({type(exc).__name__})")

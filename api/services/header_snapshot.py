"""The page headers a backend had parsed, kept across a restart (speed 2026-12-04).

Every read model starts from :mod:`bank_index`'s cache of each file's frontmatter, and that cache lived in memory only:
a restart parsed every header again, about 21,000 YAML blocks and 17 s of CPU on the owner's memory, before the first
`/projects`, `/graph` or `/inbox` could answer (25 to 55 s with the start-up warm-ups beside it). A backend that its
watchdog restarts (`loop_watchdog`) paid it again each time.

So the cache is written out every :data:`SAVE_EVERY_S` while it changes, and at shutdown, to
``$CICADA_HOME/cache/headers/<hash of the bank's path>.pickle`` (0700 folder, 0600 file; outside every bank, so never in
git), and a cold folder takes an entry from it instead of parsing **only when the file's (mtime_ns, size) is the one
the snapshot recorded**: the same stamp rule the in-memory cache keeps, so the answer is the one a parse would give.
An entry is handed out once, then the snapshot's copy is dropped. A missing, old-format or unreadable snapshot is simply
not used. The unpickler accepts builtins and the ``datetime`` types YAML makes, nothing else.

A deleted file's header leaves the snapshot at the next save (within :data:`SAVE_EVERY_S`), and deleting a bank
deletes its snapshot (:func:`forget`). Off under pytest unless ``CICADA_HEADER_SNAPSHOT`` is set: a test's banks never
write into a real home.
"""
from __future__ import annotations

import functools
import hashlib
import io
import os
import pickle
import sys
import threading
import time
from pathlib import Path

from loguru import logger

FORMAT = 3
SAVE_EVERY_S = 120.0
DIRNAME = "headers"

#: bank (as bank_index keys it) -> subdir -> name -> (mtime_ns, size, frontmatter, has_turns). Loaded once per bank.
_LOADED: dict[str, dict[str, dict[str, tuple]]] = {}
#: bank -> the bank_index generations the last save wrote (nothing moved since: nothing to write).
_SAVED: dict[str, tuple] = {}
#: name -> (dump(bank) -> data, seed(bank, data)): another per-file cache kept in the same file (`keep`).
_KEPT: dict[str, tuple] = {}
#: bank -> name -> data loaded for a cache whose module has not registered yet.
_WAITING: dict[str, dict[str, object]] = {}
_lock = threading.Lock()
_saver: threading.Thread | None = None
_stop = threading.Event()

_ALLOWED = {("datetime", n) for n in ("date", "datetime", "time", "timedelta", "timezone")}


class _Unpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) in _ALLOWED:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"not a header value: {module}.{name}")


def code_mark(*modules) -> str:
    """A hash of the source files that made a cached value: an upgrade that changes them drops what they made."""
    h = hashlib.sha256()
    for module in modules:
        try:
            h.update(Path(module.__file__).read_bytes())
        except Exception:  # noqa: BLE001 - no file to read: never trusted across a restart
            h.update(os.urandom(16))
    return h.hexdigest()[:24]


@functools.lru_cache(maxsize=1)
def _headers_mark() -> str:
    from api.services import bank_index, markdown_parser

    return code_mark(markdown_parser, bank_index)


def enabled(environ=os.environ) -> bool:
    raw = environ.get("CICADA_HEADER_SNAPSHOT")
    if raw is None:
        return "pytest" not in sys.modules
    return raw.strip().lower() not in ("0", "off", "false", "no")


def path_for(memory_path: Path) -> Path:
    from api.services.auth import cicada_home

    digest = hashlib.sha256(os.path.realpath(os.fspath(memory_path)).encode("utf-8")).hexdigest()[:24]
    return cicada_home() / "cache" / DIRNAME / f"{digest}.pickle"


def keep(name: str, dump, seed, mark: str) -> None:
    """Keep another per-file cache in the snapshot. ``dump(bank) -> data`` (picklable, builtins only) gives the bank's
    part at a save; ``seed(bank, data)`` puts it back at the load, only when ``mark`` (:func:`code_mark` of the modules
    that compute it) is the one it was saved under. The cache itself must check each entry's file stamp on use, as
    ``project_timeline``'s turn times do, so a seeded entry for a file that moved is simply missed."""
    with _lock:
        _KEPT[name] = (dump, seed, mark)
        waiting = [(bank, extras.pop(name)) for bank, extras in _WAITING.items() if name in extras]
    for bank, (saved_mark, data) in waiting:
        if saved_mark == mark:
            _seed(seed, bank, data)


def _seed(seed, bank: str, data) -> None:
    try:
        seed(bank, data)
    except Exception as exc:  # noqa: BLE001
        logger.info(f"header snapshot: a kept cache not restored ({type(exc).__name__})")


def _load(memory_path: Path) -> tuple[dict[str, dict[str, tuple]], dict[str, object]]:
    target = path_for(memory_path)
    try:
        with target.open("rb") as fh:
            data = _Unpickler(io.BufferedReader(fh)).load()
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            return {}, {}
        if data.get("headers_mark") != _headers_mark():
            data["entries"] = {}   # the parser changed: its headers are not this code's
        entries, extras = data.get("entries"), data.get("extras")
        return (entries if isinstance(entries, dict) else {}), (extras if isinstance(extras, dict) else {})
    except FileNotFoundError:
        return {}, {}
    except Exception as exc:  # noqa: BLE001 - a broken snapshot is a cold start, never an error
        logger.info(f"header snapshot: not used ({type(exc).__name__})")
        return {}, {}


def take(memory_path: Path, subdir: str, name: str, mtime_ns: int, size: int) -> tuple[dict, bool] | None:
    """``(frontmatter, has_turns)`` the last snapshot holds for this file at exactly this stamp, else ``None``."""
    if not enabled():
        return None
    bank = str(memory_path)
    seeds = []
    with _lock:
        held = _LOADED.get(bank)
        if held is None:
            started = time.perf_counter()
            held, extras = _load(Path(memory_path))
            _LOADED[bank] = held
            if held:
                logger.info(f"header snapshot: {sum(map(len, held.values()))} headers loaded in "
                            f"{time.perf_counter() - started:.2f} s")
            for kept_name, saved in extras.items():
                if not (isinstance(saved, tuple) and len(saved) == 2):
                    continue
                if kept_name in _KEPT:
                    if saved[0] == _KEPT[kept_name][2]:
                        seeds.append((_KEPT[kept_name][1], saved[1]))
                else:
                    _WAITING.setdefault(bank, {})[kept_name] = saved
        entry = held.get(subdir, {}).pop(name, None)
    for seed, data in seeds:
        _seed(seed, bank, data)
    if entry is None or entry[0] != mtime_ns or entry[1] != size or not isinstance(entry[2], dict):
        return None
    return entry[2], bool(entry[3])


def save(memory_path: Path, *, force: bool = False) -> bool:
    """Write the bank's cached headers when they changed since the last save. True when a file was written."""
    from api.services import bank_index

    if not enabled():
        return False
    bank = str(memory_path)
    gens, entries = bank_index.snapshot(memory_path)
    if not entries or (not force and _SAVED.get(bank) == gens):
        return False
    target = path_for(memory_path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(target.parent, 0o700)
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            pickle.dump({"format": FORMAT, "headers_mark": _headers_mark(), "entries": entries,
                         "extras": _extras(bank)}, fh,
                        protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, target)
    except Exception as exc:  # noqa: BLE001 - a snapshot is a speed-up, never a reason for anything to fail
        logger.info(f"header snapshot: not saved ({type(exc).__name__})")
        return False
    _SAVED[bank] = gens
    return True


def _extras(bank: str) -> dict[str, object]:
    with _lock:
        kept = list(_KEPT.items())
    out: dict[str, object] = {}
    for name, (dump, _seed_fn, mark) in kept:
        try:
            out[name] = (mark, dump(bank))
        except Exception as exc:  # noqa: BLE001
            logger.info(f"header snapshot: a kept cache not saved ({type(exc).__name__})")
    return out


def save_all(*, force: bool = False) -> None:
    """Every bank this process has read. ``force`` at shutdown: the kept caches fill after the headers settle, so a
    bank whose files stood still since the last save would otherwise leave them behind."""
    from api.services import bank_index

    for bank in bank_index.banks():
        save(Path(bank), force=force)


def start_saver() -> bool:
    """Save every :data:`SAVE_EVERY_S` while the process runs. Never raises."""
    global _saver
    if not enabled() or (_saver is not None and _saver.is_alive()):
        return False
    _stop.clear()

    def run() -> None:
        while not _stop.wait(SAVE_EVERY_S):
            try:
                save_all()
            except Exception as exc:  # noqa: BLE001
                logger.info(f"header snapshot: save skipped ({type(exc).__name__})")

    _saver = threading.Thread(target=run, name="cicada-header-snapshot", daemon=True)
    _saver.start()
    return True


def stop_saver() -> None:
    _stop.set()


def forget(memory_path: Path) -> None:
    """A deleted bank's snapshot goes with it, and so does what a save that was stopped part way left beside it (a whole
    copy of every header, 2026-12-21). Never raises."""
    with _lock:
        _LOADED.pop(str(memory_path), None)
        _SAVED.pop(str(memory_path), None)
        _WAITING.pop(str(memory_path), None)
    target = path_for(memory_path)
    try:
        for path in (target, *target.parent.glob(f".{target.name}.*.tmp")):
            path.unlink(missing_ok=True)
    except OSError:
        pass


def reset() -> None:
    """Forget what this process loaded and saved (tests)."""
    with _lock:
        _LOADED.clear()
        _SAVED.clear()
        _WAITING.clear()

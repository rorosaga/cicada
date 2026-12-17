"""The one door to a memory's conversations (G281 stage 2, slice 1), and to what ``$CICADA_HOME`` holds that can hold
words (slice 2: ``home_areas``, :func:`home`).

Stage 2 seals a memory's conversations. A reader that opened the folder itself would then see noise, or worse, an empty
folder, and a writer would put a new conversation beside them in plain (``encrypt-stage2`` design, section 3: today's
code on a sealed layout lists 0 conversations and writes a new one in plain). So every read, listing and write of a
conversation goes through this module, and nothing else opens the folder. **Nothing is sealed yet**: each call here does
exactly what the code it replaced did, on the same paths, byte for byte. A later slice changes what happens behind it.

Three parts:

* **The calls.** A conversation is still named by its path, ``<memory>/episodes/<id>.md``: that is its identity (ids,
  citations by position, sync by hash, revisions), whatever its bytes look like on disk. Every call takes any path; one
  outside a private folder is done as it always was, so a shared reader (``markdown_parser``, ``bank_index``) passes
  its paths through without asking which kind they are.
* **The format check.** A memory may say which format it is in (``_format.json``); one this Cicada does not know, or a
  ``episodes`` that is not a folder (the sealed layout), is refused in words by every call here, never read as empty.
  :func:`refusal` is what the backend asks at start.
* **The tripwire.** An audit hook sees every open, listing, rename and removal in the process. One inside a private
  folder that did not come through here is a direct access: in tests it raises (``conftest``), in the app it is noted
  once per place in the log, by file and line only. Files not moved to the door yet are on
  ``private_direct.STILL_DIRECT``; that list only shrinks, and the lint (``test_private_store_lint``) holds both ways.
  The hook cannot see git or SQLite: those go through one function each, held by the lint.
"""
from __future__ import annotations

import contextlib
import errno
import fnmatch
import json
import logging
import os
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Iterator

from api.services import home_areas
from api.services.private_direct import STILL_DIRECT
from api.services.private_direct_home import HOME_STILL_DIRECT

logger = logging.getLogger(__name__)

#: A memory's private folders, by name under the memory's root. Only conversations in this slice.
FOLDERS = ("episodes",)
#: The file a memory names its format in. None means format 1: plain files, as every memory made so far.
FORMAT_FILE = "_format.json"
#: The formats this Cicada reads and writes. A memory in any other is refused, in words.
KNOWN_FORMATS = frozenset({1})

#: How long a format check holds before it looks at the disk again: a format can change under a running process only
#: by a sync bringing a newer memory in, never between two reads of one request.
_CHECK_TTL_S = 5.0


class UnknownFormat(RuntimeError):
    """This memory was written in a format this Cicada does not know. Never read as empty, never written over."""

    code = "memory_format"


class PrivateAccessError(RuntimeError):
    """A private folder was opened directly instead of through this module (the tripwire, in tests). Not an
    ``OSError``: ``pathlib``'s glob and many readers take a ``PermissionError`` for an empty folder."""


# ---------------------------------------------------------------------------------------------------------------------
# Paths


def is_private(path) -> bool:
    """``path`` is a private folder of a memory, or a file inside one."""
    p = Path(path)
    return p.name in FOLDERS or p.parent.name in FOLDERS


def folder(memory_path) -> Path:
    """A memory's conversations folder: where a conversation is named, whatever is stored there."""
    return Path(memory_path) / "episodes"


def path(memory_path, stem: str) -> Path:
    """The path that names conversation ``stem`` (``ep_2026-12-11_001``) in this memory."""
    return folder(memory_path) / f"{stem}.md"


REL_PREFIX = f"{FOLDERS[0]}/"


def is_rel(rel_path: str, stem_prefix: str = "") -> bool:
    """``rel_path`` is a git path naming one conversation file (``episodes/<stem>.md``), its stem starting with
    ``stem_prefix``: what a writer's commit lines are tested with, never by a hand-built ``episodes/`` string."""
    return (rel_path.startswith(REL_PREFIX + stem_prefix) and rel_path.endswith(".md")
            and "/" not in rel_path[len(REL_PREFIX):])


def rel(stem: str) -> str:
    """The name a conversation has in the memory's git and in a commit's lines (``episodes/<stem>.md``): what a writer
    hands ``git_service`` and the log, never built by hand, so a later slice can name what is stored there."""
    return f"episodes/{stem}.md"


def home(*parts: str) -> Path:
    """A path in ``$CICADA_HOME`` (``~/.cicada``), as ``auth.cicada_home()`` names it, without making anything (slice 2).
    The first part is a top-level name ``home_areas`` knows; a private one's files are read and written through the
    calls here, whatever is stored there later."""
    raw = os.environ.get("CICADA_HOME") or str(Path.home() / ".cicada")
    return Path(raw).expanduser().joinpath(*parts)


def is_home_private(p) -> bool:
    """``p`` is in a top-level folder or file of ``$CICADA_HOME`` that can hold words (``home_areas.PRIVATE``)."""
    s = os.fspath(p)
    return _home_area(s if isinstance(s, str) else s.decode("utf-8", "surrogateescape")) is not None


def _memory_of(path) -> Path:
    p = Path(path)
    return p.parent if p.name in FOLDERS else p.parent.parent


# ---------------------------------------------------------------------------------------------------------------------
# The format check

_checked: dict[str, tuple[float, str | None]] = {}
_checked_lock = threading.Lock()


def _read_refusal(memory: Path) -> str | None:
    conversations = memory / "episodes"
    if conversations.exists() and not conversations.is_dir():
        return ("This memory's conversations are stored in a way this version of Cicada can't read. "
                "Update Cicada to open it; nothing in it was changed.")
    try:
        raw = (memory / FORMAT_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"This memory's format file can't be read ({exc.strerror or 'error'}). Nothing in it was changed."
    try:
        fmt = json.loads(raw).get("format")
    except (ValueError, AttributeError):
        fmt = None
    if fmt in KNOWN_FORMATS:
        return None
    return ("This memory was written by a newer Cicada, in a format this version can't read. "
            "Update Cicada to open it; nothing in it was changed.")


def refusal(memory_path) -> str | None:
    """Why this memory can't be opened by this Cicada, in words, or None when it can. Looked at again every few
    seconds, so a newer format brought in by a sync is refused from then on."""
    key = os.fspath(memory_path)
    now = time.monotonic()
    with _checked_lock:
        hit = _checked.get(key)
    if hit is not None and now - hit[0] < _CHECK_TTL_S:
        return hit[1]
    with _door():
        words = _read_refusal(Path(memory_path))
    with _checked_lock:
        _checked[key] = (now, words)
    return words


def check(memory_path) -> None:
    """Raise :class:`UnknownFormat` when this Cicada can't open the memory."""
    words = refusal(memory_path)
    if words:
        raise UnknownFormat(words)


def forget_checks() -> None:
    """Look at every memory's format afresh at its next use (a test, or a memory just switched)."""
    with _checked_lock:
        _checked.clear()


def _checked_path(p) -> None:
    if is_private(p):
        check(_memory_of(p))


# ---------------------------------------------------------------------------------------------------------------------
# The calls. Each takes any path; a private one is checked and done inside the door.

_state = threading.local()


@contextlib.contextmanager
def _door() -> Iterator[None]:
    depth = getattr(_state, "depth", 0)
    _state.depth = depth + 1
    try:
        yield
    finally:
        _state.depth = depth


@contextlib.contextmanager
def raw(_why: str) -> Iterator[None]:
    """For code that moves a memory's files without reading what they say (a size, a mode, a copy of the whole folder,
    git): it may walk a private folder as bytes. ``_why`` is for the reader of the call."""
    with _door():
        yield


def exists(p) -> bool:
    """The conversation (or the folder) is there."""
    _checked_path(p)
    return Path(p).exists()


def unlink(p, *, missing_ok: bool = False) -> None:
    """``Path.unlink``: remove one conversation's file."""
    _checked_path(p)
    with _door():
        Path(p).unlink(missing_ok=missing_ok)


def read_text(p, *, errors: str | None = None) -> str:
    _checked_path(p)
    with _door():
        return Path(p).read_text(encoding="utf-8", errors=errors)


def read_bytes(p) -> bytes:
    _checked_path(p)
    with _door():
        return Path(p).read_bytes()


@contextlib.contextmanager
def open_bytes(p) -> Iterator:
    """A binary stream over the file, for a reader that stops early (the first bytes of a head)."""
    _checked_path(p)
    with _door():
        fh = open(p, "rb")
    try:
        with _door():
            yield fh
    finally:
        fh.close()


@contextlib.contextmanager
def open_text(p, errors: str | None = None) -> Iterator:
    """A text stream over the file, for a reader that stops early (a header, the first lines)."""
    _checked_path(p)
    with _door():
        fh = open(p, encoding="utf-8", errors=errors)
    try:
        with _door():
            yield fh
    finally:
        fh.close()


def listing(directory, suffixes: tuple[str, ...] = (".md",)) -> dict[str, tuple[int, int]]:
    """``{name: (mtime_ns, size)}`` of the folder's files with these endings (``folder_list.listed``)."""
    from api.services import folder_list

    _checked_path(directory)
    with _door():
        return folder_list.listed(os.fspath(directory), suffixes)


def names(directory, pattern: str = "*.md") -> list[str]:
    """The folder's file names matching ``pattern``, sorted; a folder that isn't there has none."""
    _checked_path(directory)
    try:
        with _door():
            found = os.listdir(directory)
    except (FileNotFoundError, NotADirectoryError):
        return []
    return sorted(n for n in found if fnmatch.fnmatchcase(n, pattern))


def paths(directory, pattern: str = "*.md") -> list[Path]:
    """:func:`names` as paths (what ``Path.glob`` gave, sorted)."""
    d = Path(directory)
    return [d / n for n in names(d, pattern)]


def scandir(directory) -> list[os.DirEntry]:
    """The folder's entries (``os.scandir``), read in full here; a folder that isn't there has none."""
    _checked_path(directory)
    try:
        with _door(), os.scandir(directory) as it:
            return list(it)
    except (FileNotFoundError, NotADirectoryError):
        return []


def stage(target, data: bytes) -> str:
    """The whole document in a hidden sibling temp file, fsynced, mode 0600 (``markdown_parser``'s write rule).
    ``.<name>.<random>.tmp`` never matches a ``*.md`` scan. A failed write removes it and re-raises."""
    target = Path(target)
    _checked_path(target)
    tmp = str(target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp"))
    with _door():
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
        except BaseException:
            unlink_quietly(tmp)
            raise
    return tmp


def replace(src, dst) -> None:
    """``os.replace``: a staged file over its target."""
    _checked_path(dst)
    with _door():
        os.replace(src, dst)


def link_new(src, dst, data: bytes) -> None:
    """Make ``dst`` from the staged ``src`` without ever replacing a file: a hard link, which refuses a taken name
    atomically; on a file system without links an ``O_EXCL`` create of ``data``. Raises ``FileExistsError``."""
    _checked_path(dst)
    with _door():
        try:
            os.link(src, dst)
        except FileExistsError:
            raise
        except OSError as exc:
            if exc.errno not in (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV, errno.EMLINK):
                raise
            fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)


def unlink_quietly(p) -> None:
    with _door():
        try:
            os.unlink(p)
        except OSError:
            pass


def remove(p) -> None:
    """Remove the file; raises what ``os.unlink`` raises."""
    _checked_path(p)
    with _door():
        os.unlink(p)


def rename(src, dst) -> None:
    _checked_path(src)
    _checked_path(dst)
    with _door():
        os.replace(src, dst)


def write_bytes(p, data: bytes) -> None:
    """The whole file, atomically: staged beside it (0600, fsynced), then moved over it. What a JSON or state writer
    in ``$CICADA_HOME`` does with tmp + ``os.replace``."""
    tmp = stage(p, data)
    try:
        replace(tmp, p)
    except BaseException:
        unlink_quietly(tmp)
        raise


def write_text(p, text: str) -> None:
    """:func:`write_bytes` of ``text`` in UTF-8."""
    write_bytes(p, text.encode("utf-8"))


def touch(p, *, mode: int = 0o600) -> None:
    """Make the file empty, ``mode``, if it isn't there; one that is stays as it is (``os.open`` with ``O_CREAT``)."""
    _checked_path(p)
    with _door():
        os.close(os.open(p, os.O_WRONLY | os.O_CREAT, mode))


def append_text(p, text: str, *, mode: int = 0o600) -> None:
    """Add ``text`` at the end of the file (a JSON-lines log), made ``mode`` when new."""
    _checked_path(p)
    with _door():
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, mode)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(text)


@contextlib.contextmanager
def open_append(p, *, mode: int = 0o600) -> Iterator:
    """A text stream that adds at the end of the file, for a writer of many lines."""
    _checked_path(p)
    with _door():
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, mode)
        fh = os.fdopen(fd, "a", encoding="utf-8")
    try:
        with _door():
            yield fh
    finally:
        with _door():
            fh.close()


def open_write(p, *, mode: int = 0o600, exclusive: bool = False, truncate: bool = True):
    """A binary stream that writes the file from empty, for bytes that arrive in pieces (a download, a spill, an
    archive). ``exclusive`` refuses a file that is there (``FileExistsError``); ``truncate=False`` keeps what is there,
    for parts written at their own offsets (``seek``)."""
    _checked_path(p)
    flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_BINARY", 0) | (os.O_EXCL if exclusive else os.O_TRUNC if truncate else 0)
    with _door():
        return os.fdopen(os.open(p, flags, mode), "wb")


def connect(p, **kwargs):
    """``sqlite3.connect`` of a database in ``$CICADA_HOME``: the one place such a database is opened, so slice 4 can
    open it sealed (SQLCipher) behind the same call. The audit hook can't see what SQLite reads; the lint holds it."""
    import sqlite3

    with _door():
        return sqlite3.connect(p, **kwargs)


# ---------------------------------------------------------------------------------------------------------------------
# The tripwire

#: Audit events that touch a file's bytes or a folder's listing, and which of their arguments are paths.
_EVENTS: dict[str, tuple[int, ...]] = {
    "open": (0,), "os.listdir": (0,), "os.scandir": (0,), "os.rename": (0, 1), "os.remove": (0,), "os.link": (0, 1),
    "os.truncate": (0,), "os.utime": (0,), "shutil.copyfile": (0, 1), "shutil.copytree": (0, 1),
    "shutil.move": (0, 1), "shutil.rmtree": (0,), "glob.glob": (0,), "glob.glob/2": (0,), "sqlite3.connect": (0,),
}
#: Events that read a folder itself (a listing); an open of the folder itself is a lock or a sync, not its contents.
_LISTS = frozenset({"os.listdir", "os.scandir", "shutil.copytree", "shutil.rmtree", "glob.glob", "glob.glob/2"})
_SEP = os.sep
_MARKS = tuple(f"{_SEP}{name}{_SEP}" for name in FOLDERS)
_ENDS = tuple(f"{_SEP}{name}" for name in FOLDERS)
_DEFAULT_HOME = os.path.expanduser("~/.cicada")
_home_cache: tuple[str, str] = ("", "")
_home_kinds: dict[str, bool] = {}
_NO_WORDS = (".lock", ".sock")


def _home_area(s: str) -> str | None:
    """The private top-level name of ``$CICADA_HOME`` that ``s`` is in (or is), None when it is in none."""
    global _home_cache
    raw = os.environ.get("CICADA_HOME") or _DEFAULT_HOME
    if _home_cache[0] != raw:
        _home_cache = (raw, os.path.expanduser(raw).rstrip(_SEP) + _SEP)
    prefix = _home_cache[1]
    if not s.startswith(prefix) or s.endswith(_NO_WORDS):   # a lock or a socket holds no words, wherever it is
        return None
    top = s[len(prefix):].split(_SEP, 1)[0]
    private = _home_kinds.get(top)
    if private is None:
        private = _home_kinds[top] = home_areas.kind(top) == "private"
    return top if private else None

_ROOT = str(Path(__file__).resolve().parents[2]) + _SEP
_CODE = (_ROOT + "api" + _SEP, _ROOT + "mcp" + _SEP)
_NOT_CODE = (_ROOT + "api" + _SEP + "tests" + _SEP, _ROOT + "api" + _SEP + ".venv" + _SEP)

#: Cicada's own wrappers a call passes through on its way down (``winmode`` wraps ``open`` on Windows; ``folder_list``
#: lists a folder for whoever asks, with ``os.scandir`` where the system has no bulk call): the caller is below them.
_PASS_THROUGH = frozenset({"api/services/winmode.py", "api/services/folder_list.py"})

_mode: str | None = None          # None (off), "note" (the app) or "raise" (tests)
_installed = False
_hits: list[tuple[str, str]] = []
_noted: set[str] = set()
_hits_lock = threading.Lock()


def _touches(event: str, args: tuple) -> str | None:
    """``"memory"`` when the call reaches a memory's conversations, ``"home"`` when it reaches a private name in
    ``$CICADA_HOME``, None when neither."""
    for i in _EVENTS[event]:
        if i >= len(args):
            continue
        p = args[i]
        if p is None or isinstance(p, int):
            continue
        try:
            s = os.fspath(p)
        except TypeError:
            continue
        if isinstance(s, bytes):
            s = s.decode("utf-8", "surrogateescape")
        if any(m in s for m in _MARKS):
            return "memory"
        if event in _LISTS and s.rstrip(_SEP).endswith(_ENDS):
            return "memory"
        if _home_area(s) is not None:
            return "home"
    return None


def _site(where: str = "memory") -> str | None:
    """The first frame in Cicada's own code that made the call, as ``api/x.py:123``; None when it is a test's, a
    file still allowed to go direct (to conversations, or to ``$CICADA_HOME``: ``where``), or no code of Cicada's."""
    allowed = STILL_DIRECT if where == "memory" else HOME_STILL_DIRECT
    f = sys._getframe(2)
    while f is not None:
        name = f.f_code.co_filename
        if name.startswith(_CODE):
            if name.startswith(_NOT_CODE):
                return None
            rel = name[len(_ROOT):].replace(_SEP, "/")
            if rel in _PASS_THROUGH:
                f = f.f_back
                continue
            if rel in allowed:
                return None
            return f"{rel}:{f.f_lineno}"
        f = f.f_back
    return None


def _hook(event: str, args: tuple) -> None:
    if event not in _EVENTS or _mode is None or getattr(_state, "depth", 0):
        return
    try:
        where = _touches(event, args)
        if where is None:
            return
        site = _site(where)
    except Exception:   # a tripwire never breaks the call it watches
        return
    if site is None:
        return
    with _hits_lock:
        _hits.append((event, site))
        first = site not in _noted
        _noted.add(site)
    what = "This conversation is sealed" if where == "memory" else "This file in Cicada's folder is sealed"
    if _mode == "raise":
        raise PrivateAccessError(f"{what}. Read it through private_store ({event} at {site}).")
    if first:
        logger.warning("private_store: %s was reached directly (%s at %s)",
                       "a conversation" if where == "memory" else "a private file in Cicada's folder", event, site)


def install(mode: str) -> None:
    """Arm the tripwire for this process: ``"raise"`` (tests) or ``"note"`` (the app). An audit hook can't be taken
    out again; ``mode`` can be changed by calling this again, and :func:`disarm` turns it off."""
    global _mode, _installed
    if mode not in ("raise", "note"):
        raise ValueError(mode)
    _mode = mode
    if not _installed:
        sys.addaudithook(_hook)
        _installed = True


def armed() -> bool:
    return _mode is not None


def disarm() -> None:
    global _mode
    _mode = None


def take_hits() -> list[tuple[str, str]]:
    """The direct accesses seen since the last call, as ``(event, site)``, and clear them."""
    with _hits_lock:
        out = list(_hits)
        _hits.clear()
    return out

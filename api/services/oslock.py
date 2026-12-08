"""File locks that mean the same on macOS, Linux and Windows (G187).

Every cross-process lock in Cicada is a BSD ``flock``: advisory, held by one open file, released when that file is
closed or its process dies. Windows has no ``fcntl`` module, so nothing that imported it could even load there. This
module is the one place that knows the difference; ``test_oslock.py`` holds the lint that no other module imports
``fcntl``.

* :func:`flock` and the four ``LOCK_*`` flags: ``fcntl.flock`` itself on POSIX. On Windows, ``LockFileEx`` on ONE
  byte far past the end of any real file. Windows locks are mandatory over the bytes they cover, so locking real
  bytes would stop another handle reading the holder's pid; a byte nobody reads or writes makes the lock advisory, as
  ``flock`` is. Like ``flock``, a second call on a descriptor that already holds converts its lock (released, then
  taken: not atomic on either system), and two descriptors on one file exclude each other even in one process.
* :func:`open_dir`: a descriptor to lock a FOLDER by. POSIX opens the folder itself. Windows cannot open a folder for
  this, so a file stands in for it — one per folder, under the person's local app data, named by the folder's real
  path. It is outside every bank on purpose: a lock is never a file in the memory.
* :func:`pread` and :func:`pwrite`: read or write at an offset without moving the descriptor's position.
"""
from __future__ import annotations

import errno
import hashlib
import os
import sys
import threading
import time
from pathlib import Path

WINDOWS = sys.platform == "win32"

#: Where :func:`open_dir`'s stand-in files live on Windows, under ``%LOCALAPPDATA%``. Not under ``CICADA_HOME``: two
#: processes that disagree about ``CICADA_HOME`` must still meet on one lock.
WINDOWS_LOCK_DIR = ("Cicada", "locks")

if not WINDOWS:
    import fcntl as _fcntl

    LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = _fcntl.LOCK_SH, _fcntl.LOCK_EX, _fcntl.LOCK_NB, _fcntl.LOCK_UN
    flock = _fcntl.flock
    pread = os.pread
    pwrite = os.pwrite

    def open_dir(path) -> int:
        """A read-only descriptor on the folder ``path``, to ``flock``. The caller closes it."""
        return os.open(path, os.O_RDONLY)

else:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8

    _LOCKFILE_FAIL_IMMEDIATELY, _LOCKFILE_EXCLUSIVE_LOCK = 0x1, 0x2
    _ERROR_LOCK_VIOLATION, _ERROR_IO_PENDING = 33, 997
    #: The one byte every lock covers: offset 2**63 - 2**16, past the end of any file.
    _OFFSET_LOW, _OFFSET_HIGH = 0xFFFF0000, 0x7FFFFFFF
    #: A blocking lock polls (2 ms, doubling to this), so Ctrl-C and a test's timeout can still interrupt the wait.
    _POLL_MAX_S = 0.05

    class _Overlapped(ctypes.Structure):
        _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p), ("Offset", wintypes.DWORD),
                    ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.LockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                     ctypes.POINTER(_Overlapped)]
    _kernel32.LockFileEx.restype = wintypes.BOOL
    _kernel32.UnlockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                       ctypes.POINTER(_Overlapped)]
    _kernel32.UnlockFileEx.restype = wintypes.BOOL

    def _region() -> "_Overlapped":
        region = _Overlapped()
        region.Offset, region.OffsetHigh = _OFFSET_LOW, _OFFSET_HIGH
        return region

    def flock(fd, operation: int) -> None:
        """``fcntl.flock`` on Windows. ``LOCK_NB`` raises :class:`BlockingIOError` when another handle holds it."""
        if hasattr(fd, "fileno"):
            fd = fd.fileno()
        handle = msvcrt.get_osfhandle(fd)
        # Whatever this handle holds goes first: a conversion on Windows is a release and a take, and without the
        # release a second LOCK_EX on the same handle would wait on itself for ever.
        _kernel32.UnlockFileEx(handle, 0, 1, 0, ctypes.byref(_region()))
        if operation & LOCK_UN:
            return
        flags = (_LOCKFILE_EXCLUSIVE_LOCK if operation & LOCK_EX else 0) | _LOCKFILE_FAIL_IMMEDIATELY
        delay = 0.002
        while True:
            if _kernel32.LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(_region())):
                return
            error = ctypes.get_last_error()
            if error not in (_ERROR_LOCK_VIOLATION, _ERROR_IO_PENDING):
                raise ctypes.WinError(error)
            if operation & LOCK_NB:
                raise BlockingIOError(errno.EAGAIN, "the lock is held by another open file")
            time.sleep(delay)
            delay = min(delay * 2, _POLL_MAX_S)

    def _lock_root() -> Path:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return Path(base).joinpath(*WINDOWS_LOCK_DIR)

    def open_dir(path) -> int:
        """A descriptor to lock the folder ``path`` by: on the file that stands in for it. The caller closes it."""
        if not os.path.isdir(path):
            raise FileNotFoundError(errno.ENOENT, "not a folder", str(path))
        real = os.path.normcase(os.path.realpath(path))
        root = _lock_root()
        root.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(real.encode("utf-8", "surrogatepass")).hexdigest()[:40] + ".lock"
        return os.open(root / name, os.O_RDWR | os.O_CREAT, 0o600)

    _POSITION = threading.Lock()

    def pread(fd: int, length: int, offset: int) -> bytes:
        """``os.pread``: the position is moved and put back, under one lock for this process's threads."""
        with _POSITION:
            was = os.lseek(fd, 0, os.SEEK_CUR)
            try:
                os.lseek(fd, offset, os.SEEK_SET)
                return os.read(fd, length)
            finally:
                os.lseek(fd, was, os.SEEK_SET)

    def pwrite(fd: int, data: bytes, offset: int) -> int:
        """``os.pwrite``: the position is moved and put back, under one lock for this process's threads."""
        with _POSITION:
            was = os.lseek(fd, 0, os.SEEK_CUR)
            try:
                os.lseek(fd, offset, os.SEEK_SET)
                return os.write(fd, data)
            finally:
                os.lseek(fd, was, os.SEEK_SET)


def open_lock(path) -> int:
    """A descriptor to lock ``path`` by, whether it is a folder (:func:`open_dir`) or a file (opened read-only)."""
    if os.path.isdir(path):
        return open_dir(path)
    return os.open(path, os.O_RDONLY)

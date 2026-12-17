"""One folder's files with their times and sizes, asked of the system in bulk (lookup_speed, 2026-12-11).

A walk of a folder with ``os.scandir`` and a ``stat`` per file gives the interpreter lock up around every one of those
calls. Alone that costs nothing. Beside a thread that is computing, each file then waits for the lock to come back (the
switch interval, 1 ms in the backend), so one listing of 16,280 conversations took 58 ms alone and 22.8 s beside a
single busy thread. Five recalls at once, or anything at all while Sleep computed, waited on that.

:func:`listed` answers what that walk answers (same names, same nanosecond times, same sizes) with a handful of lock
hand-offs for the whole folder:

- **macOS**: ``getattrlistbulk`` returns a few thousand entries a call, name, kind, time and size together.
- **Linux**: ``getdents64`` returns the names in bulk, and each file's ``statx`` is made without giving the lock up (a
  microsecond or two each). A busy neighbour still gets its turn between two files, after the switch interval.
- **anywhere else, or on any doubt** (a system or a volume without the call, an error, an answer that does not parse):
  the ``os.scandir`` walk, from the start. A bulk listing is whole or it is not used.

A symlink is followed and a folder is skipped, as ``DirEntry.is_file`` and ``DirEntry.stat`` do. A file removed while the
folder is read is left out, never the end of the listing.
"""
from __future__ import annotations

import ctypes
import os
import stat
import struct
import sys
from typing import Callable, Iterable

#: name -> (mtime_ns, size)
Listing = dict[str, tuple[int, int]]


def listed(directory: str, suffixes: tuple[str, ...]) -> Listing:
    """Every regular file (or link to one) in ``directory`` whose name ends with one of ``suffixes``. Raises ``OSError``
    when the folder cannot be opened (missing, not a folder, unreadable)."""
    if _BULK is not None:
        try:
            return _BULK(directory, suffixes)
        except _Unsure:
            pass
    return walked(directory, suffixes)


def walked(directory: str, suffixes: tuple[str, ...]) -> Listing:
    """The plain walk: one ``stat`` a file."""
    out: Listing = {}
    with os.scandir(directory) as it:
        for entry in it:
            if not entry.name.endswith(suffixes):
                continue
            try:
                if entry.is_file():
                    st = entry.stat()
                    out[entry.name] = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue   # gone since the folder named it: it alone is left out
    return out


class _Unsure(Exception):
    """The bulk call did not answer for certain: walk the folder instead."""


def _followed(fd: int, name: bytes, out: Listing) -> None:
    """One file through ``os.stat``, its link followed: what the bulk answer cannot say by itself."""
    try:
        st = os.stat(name, dir_fd=fd)
    except OSError:
        return
    if stat.S_ISREG(st.st_mode):
        out[os.fsdecode(name)] = (st.st_mtime_ns, st.st_size)


def _open(directory: str) -> int:
    return os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)


def _entries(buf, filled: int, count: int | None, length_at: int, length_format: str, least: int) -> Iterable[int]:
    """The offsets of the variable-length entries packed in ``buf``; :class:`_Unsure` when they do not add up."""
    at = seen = 0
    while (seen < count) if count is not None else (at < filled):
        if at + least > filled:
            raise _Unsure
        length, = struct.unpack_from(length_format, buf, at + length_at)
        if length < least or at + length > filled:
            raise _Unsure
        yield at
        at += length
        seen += 1


# ---- macOS -----------------------------------------------------------------------------------------------------------

class _AttrList(ctypes.Structure):
    """``struct attrlist`` (``sys/attr.h``)."""
    _fields_ = [("bitmapcount", ctypes.c_ushort), ("reserved", ctypes.c_uint16), ("commonattr", ctypes.c_uint32),
                ("volattr", ctypes.c_uint32), ("dirattr", ctypes.c_uint32), ("fileattr", ctypes.c_uint32),
                ("forkattr", ctypes.c_uint32)]


_ATTR_BIT_MAP_COUNT = 5
_CMN_NAME, _CMN_OBJTYPE, _CMN_MODTIME, _CMN_FLAGS = 0x1, 0x8, 0x400, 0x40000
_CMN_ERROR, _CMN_RETURNED_ATTRS = 0x20000000, 0x80000000
_FILE_DATALENGTH = 0x200
_CMN_WANTED = _CMN_NAME | _CMN_OBJTYPE | _CMN_MODTIME | _CMN_FLAGS
_VREG, _VLNK = 1, 5
#: A file the system stores compressed, or keeps elsewhere until it is read: its size is ``stat``'s to say.
_UF_COMPRESSED, _SF_DATALESS = 0x20, 0x40000000
#: length, returned attributes (five words), name (offset, length), kind, modified (seconds, nanoseconds), flags
_DARWIN_HEAD = struct.Struct("<I5I iI I qq I")
_DARWIN_NAME_REF = 24
_DARWIN_BUFFER = 1 << 20


def _darwin() -> Callable[[str, tuple[str, ...]], Listing] | None:
    libc = ctypes.CDLL(None, use_errno=True)
    call = getattr(libc, "getattrlistbulk", None)
    if call is None or sys.byteorder != "little":
        return None
    call.argtypes = [ctypes.c_int, ctypes.POINTER(_AttrList), ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint64]
    call.restype = ctypes.c_int
    wanted = _AttrList(_ATTR_BIT_MAP_COUNT, 0, _CMN_RETURNED_ATTRS | _CMN_ERROR | _CMN_WANTED, 0, 0, _FILE_DATALENGTH, 0)

    def bulk(directory: str, suffixes: tuple[str, ...]) -> Listing:
        ends = tuple(os.fsencode(s) for s in suffixes)
        out: Listing = {}
        fd = _open(directory)
        try:
            buf = ctypes.create_string_buffer(_DARWIN_BUFFER)
            view = memoryview(buf).cast("B")
            while True:
                count = call(fd, ctypes.byref(wanted), buf, _DARWIN_BUFFER, 0)
                if count == 0:
                    return out
                if count < 0:
                    raise _Unsure
                for at in _entries(view, _DARWIN_BUFFER, count, 0, "<I", _DARWIN_HEAD.size):
                    (length, common, _vol, _dir, file_, _fork, name_at, name_len, kind, sec, nsec,
                     flags) = _DARWIN_HEAD.unpack_from(view, at)
                    # An entry the system could not describe carries an error and fewer fields.
                    if common & _CMN_ERROR or common & _CMN_WANTED != _CMN_WANTED:
                        raise _Unsure
                    start = at + _DARWIN_NAME_REF + name_at
                    if name_len < 2 or start < at or start + name_len > at + length:
                        raise _Unsure
                    name = bytes(view[start:start + name_len - 1])
                    if not name.endswith(ends):
                        continue
                    if kind == _VLNK or (kind == _VREG and flags & (_UF_COMPRESSED | _SF_DATALESS)):
                        _followed(fd, name, out)
                    elif kind == _VREG:
                        if not file_ & _FILE_DATALENGTH:
                            raise _Unsure
                        size, = struct.unpack_from("<q", view, at + _DARWIN_HEAD.size)
                        out[os.fsdecode(name)] = (sec * 1_000_000_000 + nsec, size)
        finally:
            os.close(fd)

    return bulk


# ---- Linux -----------------------------------------------------------------------------------------------------------

_DT_UNKNOWN, _DT_REG, _DT_LNK = 0, 8, 10
_STATX_TYPE, _STATX_MTIME, _STATX_SIZE = 0x1, 0x40, 0x200
_STATX_WANTED = _STATX_TYPE | _STATX_MTIME | _STATX_SIZE
_STATX_LEN = 256
_LINUX_BUFFER = 1 << 18
_ENOENT = 2


def _linux() -> Callable[[str, tuple[str, ...]], Listing] | None:
    # `PyDLL` keeps the interpreter lock through the call, `CDLL` gives it up: names are read in bulk, so giving it up is
    # cheap; a `statx` a file is where the lock must stay.
    names_call = getattr(ctypes.CDLL(None, use_errno=True), "getdents64", None)
    statx = getattr(ctypes.PyDLL(None, use_errno=True), "statx", None)
    if names_call is None or statx is None:
        return None
    names_call.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
    names_call.restype = ctypes.c_ssize_t
    statx.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p]
    statx.restype = ctypes.c_int

    def bulk(directory: str, suffixes: tuple[str, ...]) -> Listing:
        ends = tuple(os.fsencode(s) for s in suffixes)
        out: Listing = {}
        fd = _open(directory)
        try:
            buf, one = ctypes.create_string_buffer(_LINUX_BUFFER), ctypes.create_string_buffer(_STATX_LEN)
            while True:
                filled = names_call(fd, buf, _LINUX_BUFFER)
                if filled == 0:
                    return out
                if filled < 0:
                    raise _Unsure
                raw = buf.raw[:filled]
                # struct linux_dirent64: inode 8, offset 8, length 2, kind 1, the name and its NUL
                for at in _entries(raw, filled, None, 16, "=H", 20):
                    length, kind = struct.unpack_from("=HB", raw, at + 16)
                    name = raw[at + 19:at + length].split(b"\0", 1)[0]
                    if not name.endswith(ends):
                        continue
                    if kind in (_DT_LNK, _DT_UNKNOWN):
                        _followed(fd, name, out)
                    elif kind == _DT_REG:
                        if statx(fd, name, 0, _STATX_WANTED, one) != 0:
                            if ctypes.get_errno() == _ENOENT:
                                continue   # gone since the folder named it
                            raise _Unsure
                        mask, = struct.unpack_from("=I", one, 0)
                        if mask & _STATX_WANTED != _STATX_WANTED:
                            raise _Unsure
                        size, = struct.unpack_from("=Q", one, 40)
                        sec, nsec = struct.unpack_from("=qI", one, 112)
                        out[os.fsdecode(name)] = (sec * 1_000_000_000 + nsec, size)
        finally:
            os.close(fd)

    return bulk


def _system_call():
    try:
        return _darwin() if sys.platform == "darwin" else _linux() if sys.platform.startswith("linux") else None
    except Exception:  # noqa: BLE001 - a system this was not written for walks as before
        return None


_BULK = _system_call()

"""Three file calls macOS and Linux have and Windows lacks, each with its Windows form (G187). Stdlib only.

* :func:`open_nofollow`: open a path and never through a symlink at its last component. POSIX asks the kernel
  (``O_NOFOLLOW``, plus ``O_NONBLOCK`` so a planted FIFO cannot hang the open). Windows has neither flag: the path is
  checked first and a symlink or junction is refused. That check and the open are two steps, so it is weaker than
  the kernel's; making a link on Windows needs an administrator or developer mode, which is what bounds it.
* :func:`make_private`: ``fchmod(fd, 0600)``. Windows keeps no such mode bits; a file under the person's profile is
  already readable by that account only, so there is nothing to set.
* :func:`disk_bytes`: what a file takes on disk, from ``st_blocks``. Windows reports no block count: its length.
"""
from __future__ import annotations

import errno
import os
import stat

NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def is_link(path) -> bool:
    """True for a symlink, and on Windows for any reparse point (a junction is one). False when nothing is there."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & _REPARSE_POINT)


def open_nofollow(path, flags: int, mode: int = 0o777) -> int:
    """``os.open(path, flags)`` that refuses a symlink at ``path`` (``OSError``, ``ELOOP``) and never blocks."""
    if not NOFOLLOW and is_link(path):
        raise OSError(errno.ELOOP, "a link is not followed", str(path))
    return os.open(path, flags | NOFOLLOW | NONBLOCK, mode)


def make_private(fd: int) -> None:
    """The open file is the person's alone: mode 0600 where the system has modes."""
    if hasattr(os, "fchmod"):
        os.fchmod(fd, 0o600)


def disk_bytes(st: os.stat_result) -> int:
    """The bytes ``st``'s file takes on disk: its blocks, or its length where no block count is reported."""
    blocks = getattr(st, "st_blocks", None)
    return st.st_size if blocks is None else blocks * 512

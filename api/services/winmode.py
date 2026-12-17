"""What a Cicada process sets for itself on Windows, so a file it writes holds the same bytes as on macOS or Linux (G187).

Files are the truth, a claim's evidence is a span of its source, and a memory moves between machines: a page written on
Windows must not differ from the same page written on a Mac. Out of the box it would, three ways. :func:`install`
removes each for the whole process, once, on Windows only; on macOS and Linux it does nothing.

* **Line ends.** A text-mode write turns every ``\\n`` into ``\\r\\n``. Here a file opened for writing in text mode with
  no ``newline`` named gets ``newline="\\n"``: what is written is what was passed, as on POSIX. A caller that names a
  ``newline`` keeps it. (A file opened to read AND write, ``r+`` or ``w+``, then also reads without translation.)
* **Encoding.** Text is read and written as the system's code page (cp1252 for most) unless Python runs in UTF-8
  mode. Here a text-mode ``open`` with no ``encoding`` named (or ``"locale"``, which is what ``pathlib`` passes on
  for a caller that named none) gets UTF-8, the standard streams are set to UTF-8, and
  ``PYTHONUTF8=1`` is set for every child. A pipe to a child still needs its encoding named; ``test_winmode.py``
  lints that.
* **Descriptors.** ``os.open`` gives a text-mode descriptor, on which ``os.write`` itself turns ``\\n`` into
  ``\\r\\n``. Here ``os.open`` is binary unless ``O_TEXT`` is asked for.

``open``, ``io.open`` (so ``pathlib``, ``os.fdopen`` and ``tempfile``) and ``os.open`` are wrapped. That reaches
libraries in the same process too, which is the point: no code path in a Cicada process can write a CRLF it was not
handed. The backend, the CLI and the MCP server get it from ``api/__init__.py``; a hook, which loads no backend
package, from its sibling ``hook_os.py``.

Stdlib only, and importable by path: ``hook_os.py`` loads this file without the ``api`` package.
"""
from __future__ import annotations

import builtins
import io
import os
import sys

WINDOWS = sys.platform == "win32"

#: The mode letters that make a text-mode ``open`` a write.
_WRITES = frozenset("wax+")

_installed = False


def text_defaults(mode, encoding, newline, utf8_mode: bool):
    """``(encoding, newline)`` for an ``open`` call on Windows. Pure, so every system tests it."""
    if not isinstance(mode, str) or "b" in mode:
        return encoding, newline
    if (encoding is None or encoding == "locale") and not utf8_mode:
        encoding = "utf-8"   # "locale" is what pathlib passes when its caller named none
    if newline is None and _WRITES & set(mode):
        newline = "\n"
    return encoding, newline


def binary_flags(flags: int, o_binary: int, o_text: int) -> int:
    """``os.open``'s flags on Windows: binary, unless the caller asked for text. Pure."""
    return flags if flags & o_text else flags | o_binary


def child_environment(environ) -> None:
    """Every child Python starts in UTF-8 mode. Idempotent; a value the person set is kept."""
    environ.setdefault("PYTHONUTF8", "1")


def install() -> bool:
    """Set this process up as the module says. Windows only, once; True when it did something."""
    global _installed
    if not WINDOWS or _installed:
        return False
    _installed = True
    utf8_mode = bool(sys.flags.utf8_mode)
    real_open = io.open

    def open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None,  # noqa: A001 — it IS open
             closefd=True, opener=None):
        encoding, newline = text_defaults(mode, encoding, newline, utf8_mode)
        return real_open(file, mode, buffering, encoding, errors, newline, closefd, opener)

    open.__doc__ = real_open.__doc__
    builtins.open = open
    io.open = open

    real_os_open = os.open
    o_binary, o_text = os.O_BINARY, os.O_TEXT

    def os_open(path, flags, mode=0o777, *, dir_fd=None):
        return real_os_open(path, binary_flags(flags, o_binary, o_text), mode, dir_fd=dir_fd)

    os_open.__doc__ = real_os_open.__doc__
    os.open = os_open

    child_environment(os.environ)
    if not utf8_mode:
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8")
            except (AttributeError, ValueError, OSError):   # replaced by a test or a host, or already closed
                pass
    return True

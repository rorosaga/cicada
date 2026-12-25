"""The password-protected export (ruling 111d, stage 1): the plain export's zip inside an ``age`` file.

**The format is age's, not ours** (https://age-encryption.org/v1): free tools open it on every computer, with no
Cicada: ``age -d -o memory.zip <file>.zip.age``, then the password. The password goes through scrypt; the rest is
ChaCha20-Poly1305. ``pyrage`` (the binding of ``rage``, the Rust ``age``) does all of it.

**The password** reaches this process in one request from this computer and a child process by its standard input: it is
never in an argument, the environment, a file or a log line, and nothing keeps it. Nobody can open the file without it.

**The plain zip is never on disk.** It goes to the child as it is made, by the same standard input, so there is nothing
to delete: a crash, a full disk, or a program holding a file open on Windows can't leave one behind.

**The file is opened again before it is handed over** and what it holds compared with what was sent, so a file that
cannot be opened, or that misses its end, is an error here, never a surprise on the day it is needed.

The work runs in a child process because the library works in memory: the memory goes back when the child ends.
Measured 2026-12-11 on a Mac: 2.1 GB for a 317 MB zip (the size of a large memory, 6 s), 3.4 GB for 1 GB (10 s); scrypt
alone takes 1 GB. A zip over :data:`MAX_BYTES` is refused in words.

This file is also the child's program (``python -I sealed_export.py <out>``), so it imports only the standard
library at the top.
"""
from __future__ import annotations

import contextlib
import hashlib
import os
import re
import subprocess
import sys
import threading
import unicodedata
from collections.abc import Callable
from pathlib import Path

#: A short password is guessed whatever the hash costs.
MIN_PASSWORD = 12
MAX_PASSWORD = 1024
MAX_BYTES = 1024 ** 3
#: scrypt's cost, as a power of two. The library times this computer to aim at a second a guess, and a busy moment can
#: make it aim low, so a file under this floor is made again.
MIN_LOG_N = 17
ATTEMPTS = 6
SUFFIX = ".age"
TIMEOUT_S = 900
_STANZA = re.compile(rb"\n-> scrypt [A-Za-z0-9+/]+ (\d{1,2})\n")

TOO_SHORT = f"Use a password of at least {MIN_PASSWORD} characters."
NOT_ONE_LINE = "Use a password on one line, with no tabs."
TOO_LONG = "That password is too long."
TOO_BIG = "This memory is too large for a password-protected file. Export it as a plain zip instead."
MISSING = "This Cicada can't make a password-protected file yet. Update it, then try again."
FAILED = "The protected file couldn't be made, so nothing was exported. Try again."

#: The child's exit code when this install has no age library.
_MISSING = 4


class SealError(Exception):
    """Why there is no file, in words for the person. Never carries the password."""


def clean_password(raw: object) -> str:
    """The password as every tool will read it: one line, composed accents (what a keyboard types elsewhere)."""
    if not isinstance(raw, str) or not raw:
        raise SealError(TOO_SHORT)
    text = unicodedata.normalize("NFC", raw)
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in text):
        raise SealError(NOT_ONE_LINE)
    if len(text) < MIN_PASSWORD:
        raise SealError(TOO_SHORT)
    if len(text) > MAX_PASSWORD:
        raise SealError(TOO_LONG)
    return text


class _Gone(Exception):
    """The child stopped reading."""


class _Pipe:
    """The child's standard input as a file the zip is written to: counted, and remembered by its sha256."""

    def __init__(self, raw, most: int | None):
        self.raw, self.most, self.size, self.hash = raw, most, 0, hashlib.sha256()

    def write(self, data) -> int:
        self.size += len(data)
        if self.most is not None and self.size > self.most:
            raise SealError(TOO_BIG)
        self.hash.update(data)
        self.send(data)
        return len(data)

    def send(self, data, last: bool = False) -> None:
        try:
            self.raw.write(data)
            if last:
                self.raw.close()
        except (OSError, ValueError):
            raise _Gone from None

    def flush(self) -> None:
        pass


def seal(write: Callable[[_Pipe], None], out: Path, password: str, *, program: tuple[str, ...] | None = None) -> Path:
    """``out``: what ``write`` writes, protected and checked. :class:`SealError` in words, and then there is no file.
    ``program``: another sealing program and its arguments (`sealed_memory`), which works as it goes, so no size is
    refused."""
    from api.services import osproc, private_store

    secret = clean_password(password)
    child = None
    try:
        try:
            child = subprocess.Popen([sys.executable, "-I", *(program or (str(Path(__file__).resolve()), str(out)))],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     **osproc.group())
        except OSError:
            raise SealError(FAILED) from None
        late = threading.Timer(TIMEOUT_S, child.kill)
        late.daemon = True
        late.start()
        try:
            pipe = _Pipe(child.stdin, None if program else MAX_BYTES)
            try:
                pipe.send(secret.encode("utf-8") + b"\n")
                write(pipe)
                pipe.send(b"", last=True)
            except _Gone:                             # its exit code says why
                with contextlib.suppress(subprocess.TimeoutExpired):
                    child.wait(5)
                raise SealError(MISSING if child.poll() == _MISSING else FAILED) from None
            except OSError:                           # a page that can't be read: never a file without it
                raise SealError(FAILED) from None
            opened = child.stdout.read(200)
            code = child.wait()
        finally:
            late.cancel()
        if code != 0 or opened.strip() != pipe.hash.hexdigest().encode():
            raise SealError(MISSING if code == _MISSING else FAILED)
        return out
    except BaseException:
        if child is not None:
            child.kill()
            child.wait()
        with contextlib.suppress(OSError):   # it is sealed: the next export sweeps one that can't go now
            private_store.unlink(out, missing_ok=True)
        raise
    finally:
        if child is not None:
            for end in (child.stdin, child.stdout):
                with contextlib.suppress(OSError):
                    end.close()


def work_factor(sealed: bytes) -> int | None:
    """The scrypt cost an age file's header names, or None when it has no password stanza."""
    found = _STANZA.search(sealed[:1024])
    return int(found.group(1)) if found else None


def _child(target: str) -> int:
    """The password's line, then the zip, on standard input; the sha256 of what the finished file holds, on standard
    output. The parent compares it with what it sent, so a zip cut short is never taken for a whole one."""
    try:
        from pyrage import passphrase
    except ImportError:
        return _MISSING
    secret = sys.stdin.buffer.readline()[:-1].decode("utf-8")
    plain = sys.stdin.buffer.read()
    for _ in range(ATTEMPTS):
        sealed = passphrase.encrypt(plain, secret)
        if (work_factor(sealed) or 0) >= MIN_LOG_N:
            break
    else:
        return 1
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as fh:
        fh.write(sealed)
        fh.flush()
        os.fsync(fh.fileno())
    del sealed, plain
    opened = passphrase.decrypt(Path(target).read_bytes(), secret)
    sys.stdout.write(hashlib.sha256(opened).hexdigest())
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(_child(sys.argv[1]))

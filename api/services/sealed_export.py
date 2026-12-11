"""The password-protected export (ruling 111d, stage 1): the plain export's zip inside an ``age`` file.

**The format is age's, not ours** (https://age-encryption.org/v1): free tools open it on every computer, with no
Cicada: ``age -d -o memory.zip <file>.zip.age``, then the password. The password goes through scrypt; the rest is
ChaCha20-Poly1305. ``pyrage`` (the binding of ``rage``, the Rust ``age``) does all of it.

**The password** reaches this process in one request from this computer and a child process by its standard input: it is
never in an argument, the environment, a file or a log line, and nothing keeps it. Nobody can open the file without it.

**The file is opened again before it is handed over** and compared with the zip, so a file that cannot be opened is an
error here, never a surprise on the day it is needed. The plain zip is deleted whatever happens.

The work runs in a child process because the library works in memory: the memory goes back when the child ends.
Measured 2026-12-11 on a Mac: 2.1 GB for a 317 MB zip (the size of a large memory, 6 s), 3.4 GB for 1 GB (10 s); scrypt
alone takes 1 GB. A zip over :data:`MAX_BYTES` is refused in words.

This file is also the child's program (``python -I sealed_export.py <zip> <out>``), so it imports only the standard
library at the top.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import unicodedata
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

#: The child's exit codes.
_BIG, _MISSING = 3, 4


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


def seal(plain: Path, password: str) -> Path:
    """``<plain>.age`` beside it, checked; ``plain`` is gone afterwards, made or not. :class:`SealError` in words."""
    out = plain.with_name(plain.name + SUFFIX)
    try:
        secret = clean_password(password)
        if plain.stat().st_size > MAX_BYTES:
            raise SealError(TOO_BIG)
        try:
            done = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), str(plain), str(out)],
                                  input=secret.encode("utf-8"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=TIMEOUT_S, check=False)
            code = done.returncode
        except (OSError, subprocess.SubprocessError):
            code = -1
        if code != 0:
            raise SealError({_BIG: TOO_BIG, _MISSING: MISSING}.get(code, FAILED))
        return out
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    finally:
        plain.unlink(missing_ok=True)


def work_factor(sealed: bytes) -> int | None:
    """The scrypt cost an age file's header names, or None when it has no password stanza."""
    found = _STANZA.search(sealed[:1024])
    return int(found.group(1)) if found else None


def _child(source: str, target: str) -> int:
    try:
        from pyrage import passphrase
    except ImportError:
        return _MISSING
    secret = sys.stdin.buffer.read().decode("utf-8")
    plain = Path(source).read_bytes()
    if len(plain) > MAX_BYTES:
        return _BIG
    digest = hashlib.sha256(plain).digest()
    for _ in range(ATTEMPTS):
        sealed = passphrase.encrypt(plain, secret)
        if (work_factor(sealed) or 0) >= MIN_LOG_N:
            break
    else:
        return 1
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
        fh.write(sealed)
        fh.flush()
        os.fsync(fh.fileno())
    del sealed, plain
    opened = passphrase.decrypt(Path(target).read_bytes(), secret)
    return 0 if hashlib.sha256(opened).digest() == digest else 1


if __name__ == "__main__":
    sys.exit(_child(sys.argv[1], sys.argv[2]))

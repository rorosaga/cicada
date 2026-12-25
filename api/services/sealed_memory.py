"""The program that seals a memory for another Mac and opens it there (G279): `memory_file` runs it as a child.

A ``.cicada`` file is an ordinary zip, its parts stored as they are:

- ``cicada.json``: the format's number, what the file is for, the Cicada that made it and the day. Readable without the
  password, so a file from a newer Cicada is refused before anyone types one. It says nothing about the memory.
- ``key.age``: an ``age`` key made for this file alone, sealed with the password.
- ``memory.age``: the memory (`memory_file` says what is in it), sealed to that key.

That is how ``age`` itself keeps a key behind a password, so free tools open the file with no Cicada:
``unzip <file>``, then ``age -d -i key.age memory.age > memory.zip``. A key in between, because the library seals to a
password only in memory and to a key as it goes. Measured 2026-12-25: 400 MB in a second each way, in 20 MB of memory
beside what the password itself costs.

``python -I sealed_memory.py seal <out> <header>`` reads the password's line, then the memory, from standard input.
``… open <file> <out> <most bytes>`` reads the password's line. Neither password nor key is ever in an argument, the
environment or a file in the clear. Only the standard library is imported at the top: this is run by itself.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import zipfile

FORMAT = 1
HEADER, KEY, MEMORY = "cicada.json", "key.age", "memory.age"
#: The exit codes the parent reads. Anything else: the file couldn't be made, or is damaged.
MISSING, WRONG_PASSWORD, TOO_MUCH = 4, 5, 6
#: scrypt's cost as a power of two: under the floor a password is guessed too cheaply, so the key is sealed again; over
#: the ceiling (4 GB of memory) no Cicada made it.
MIN_LOG_N, MAX_LOG_N = 17, 22
ATTEMPTS = 6
AGE = b"age-encryption.org/v1"
_STANZA = re.compile(rb"\n-> scrypt [A-Za-z0-9+/]+ (\d{1,2})\n")
_SMALL = 64 * 1024


class _Hashed:
    """A file that remembers the sha256 of what went through it, and stops at ``most`` bytes."""

    def __init__(self, raw=None, most: int | None = None):
        self.raw, self.most, self.size, self.hash = raw, most, 0, hashlib.sha256()

    def write(self, data) -> int:
        self.size += len(data)
        if self.most is not None and self.size > self.most:
            raise OverflowError
        self.hash.update(data)
        if self.raw is not None:
            self.raw.write(data)
        return len(data)

    def flush(self) -> None:
        pass


def _new(path: str):
    return os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "w+b")


def cost(sealed: bytes) -> int | None:
    found = _STANZA.search(sealed[:1024])
    return int(found.group(1)) if found else None


def _password() -> str:
    return sys.stdin.buffer.readline()[:-1].decode("utf-8")


def _open(path: str, password: str, out) -> None:
    from pyrage import decrypt_io, passphrase, x25519

    with zipfile.ZipFile(path) as zf:
        with zf.open(KEY) as fh:
            sealed = fh.read(_SMALL)
        if (cost(sealed) or MAX_LOG_N + 1) > MAX_LOG_N:
            raise ValueError("key")
        try:
            key = passphrase.decrypt(sealed, password)
        except Exception:
            raise PermissionError from None
        with zf.open(MEMORY) as fh:
            decrypt_io(fh, out, [x25519.Identity.from_str(key.decode("ascii").strip())])


def _seal(target: str, header: str) -> int:
    from pyrage import encrypt_io, passphrase, x25519

    password = _password()
    key = x25519.Identity.generate()
    for _ in range(ATTEMPTS):
        sealed = passphrase.encrypt(str(key).encode("ascii"), password)
        if MIN_LOG_N <= (cost(sealed) or 0) <= MAX_LOG_N:
            break
    else:
        return 1
    with _new(target) as raw:
        with zipfile.ZipFile(raw, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr(HEADER, json.dumps(json.loads(header)))
            zf.writestr(KEY, sealed)
            with zf.open(zipfile.ZipInfo(MEMORY), "w", force_zip64=True) as fh:
                encrypt_io(sys.stdin.buffer, fh, [key.to_public()])
        raw.flush()
        os.fsync(raw.fileno())
    # Opened again before it is handed over: the parent compares this with what it sent.
    seen = _Hashed()
    _open(target, password, seen)
    sys.stdout.write(seen.hash.hexdigest())
    sys.stdout.flush()
    return 0


def _unseal(path: str, target: str, most: int) -> int:
    from pyrage import passphrase

    password = _password()
    try:
        with _new(target) as raw:
            out = _Hashed(raw, most)
            with open(path, "rb") as fh:
                whole = fh.read(len(AGE)) == AGE
            if not whole:
                _open(path, password, out)
                return 0
            # A password-protected export from before this file existed: age around one zip (`sealed_export`).
            with open(path, "rb") as fh:
                if (cost(fh.read(1024)) or MAX_LOG_N + 1) > MAX_LOG_N:
                    return 1
                fh.seek(0)
                sealed = fh.read()
            try:
                plain = passphrase.decrypt(sealed, password)
            except Exception:
                return WRONG_PASSWORD
            out.write(plain)
            return 0
    except PermissionError:
        return WRONG_PASSWORD
    except OverflowError:
        return TOO_MUCH


def main(argv: list[str]) -> int:
    try:
        import pyrage  # noqa: F401
    except ImportError:
        return MISSING
    try:
        if argv[0] == "seal":
            return _seal(argv[1], argv[2])
        return _unseal(argv[1], argv[2], int(argv[3]))
    except Exception:  # noqa: BLE001 - the parent says it in words; a traceback could quote what it held
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

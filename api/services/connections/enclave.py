"""One small secret behind this Mac's Secure Enclave (G281, ruling 111d): the door to ``cicada-enclave``.

The helper (``enclave/main.swift``) is Apple's CryptoKit and nothing else: a P-256 key made inside the chip, and HPKE
(RFC 9180) to lock the secret to it. What :func:`lock` returns is useless on any other computer. It is **not** a
barrier to another program in this account on this Mac, which can use the same bytes the same way (measured
2026-12-11). No keychain, no prompt. The secret goes by pipe, never as an argument.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from api.services import osproc, runtime_layout

BIN_NAME = "cicada-enclave"
BIN_ENV = "CICADA_ENCLAVE_BIN"
TIMEOUT_S = 15


class EnclaveError(RuntimeError):
    """The Enclave did not lock or open it. ``code`` is the helper's exit code, ``None`` when it did not answer."""

    def __init__(self, what: str, code: int | None = None):
        super().__init__(what)
        self.code = code


def binary(environ=os.environ) -> str | None:
    """``CICADA_ENCLAVE_BIN``; else the release app's ``bin/``; else ``~/.cicada/bin``; else this checkout's build
    (``make enclave``). ``None`` off a Mac: no other system Cicada runs on has an Enclave."""
    named = (environ.get(BIN_ENV) or "").strip()
    if named:
        return named if os.access(named, os.X_OK) else None
    if sys.platform != "darwin":
        return None
    candidates = [runtime_layout.bin_dir(environ) / BIN_NAME,
                  Path(__file__).resolve().parents[3] / "enclave" / "bin" / BIN_NAME]
    backend_dir = (environ.get("CICADA_BACKEND_DIR") or "").strip()
    if backend_dir:
        candidates.insert(0, Path(backend_dir) / "bin" / BIN_NAME)
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    return shutil.which(BIN_NAME)


def _run(command: str, data: bytes = b"") -> bytes:
    exe = binary()
    if exe is None:
        raise EnclaveError("no helper")
    try:
        # An empty environment: the backend's holds every key it has opened, and the helper needs none of them.
        done = subprocess.run([exe, command], input=data, capture_output=True, timeout=TIMEOUT_S,
                              env={"PATH": "/usr/bin:/bin"}, **osproc.group())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise EnclaveError(type(exc).__name__) from None
    if done.returncode != 0:
        raise EnclaveError(command, done.returncode)
    return done.stdout


_available: dict[str, bool] = {}


def available() -> bool:
    """This computer can lock a secret to its own chip. Asked once per helper: a chip does not come and go."""
    exe = binary()
    if exe is None:
        return False
    if exe not in _available:
        try:
            _run("available")
            _available[exe] = True
        except EnclaveError as exc:
            if exc.code is None:
                return False       # it did not answer: asked again next time
            _available[exe] = False
    return _available[exe]


def lock(secret: bytes) -> dict:
    """``secret`` locked by a new key in this chip, as the JSON object :func:`unlock` takes."""
    out = _run("make", secret)
    try:
        locked = json.loads(out)
    except ValueError:
        raise EnclaveError("make") from None
    return locked


def unlock(locked: dict) -> bytes:
    return _run("open", json.dumps(locked).encode("ascii"))

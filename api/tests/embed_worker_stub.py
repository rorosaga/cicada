"""The embedder ``embed_worker``'s child builds in the tests (``embed_worker.FACTORY`` points here).

The same deterministic vectors as ``test_embeddinggemma2``'s in-process fake (salted per model family), so a table
written partly here and partly in-process reads the same either way. ``EMBED_STUB_PIDFILE`` records the process
that embedded; ``EMBED_STUB_GATE`` names a folder with two pipes, and each call then holds the GIL, as Core ML's
predict does (a ``PyDLL`` call never releases it), until the other end lets it go (:func:`hold_gil_until_released`);
a text ``"fail:missing"`` raises the error Core ML raises for a model it cannot load.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import select

import numpy as np

#: How long a gated call waits to be let go: only a failing run waits this out.
GATE_S = 30.0

def vectors(texts, dim, salt=""):
    rows = []
    for t in texts:
        h = int(hashlib.sha256((salt + t).encode()).hexdigest()[:8], 16)
        v = np.random.default_rng(h).standard_normal(dim).astype(np.float32)
        rows.append(v / np.linalg.norm(v))
    return np.vstack(rows) if rows else np.zeros((0, dim), np.float32)


class _PollFd(ctypes.Structure):
    _fields_ = [("fd", ctypes.c_int), ("events", ctypes.c_short), ("revents", ctypes.c_short)]


def hold_gil_until_released(ready_fd: int, release_fd: int, timeout_s: float) -> bool:
    """Say "holding" on ``ready_fd``, then keep this process's GIL until a byte arrives on ``release_fd``. False when
    none came within ``timeout_s``, which is what happens when whoever should send it needs this same GIL."""
    libc = ctypes.PyDLL(None)
    waiting = _PollFd(release_fd, select.POLLIN, 0)
    libc.write(ready_fd, b"h", 1)
    released = libc.poll(ctypes.byref(waiting), 1, int(timeout_s * 1000)) == 1
    if released:
        os.read(release_fd, 1)          # spent: the next hold waits for its own
    return released


def make(model_id: str):
    salt, dim = ("e5", 384) if "e5" in model_id.lower() else ("g", 768)

    def embed(texts, *, is_query=False):
        pidfile = os.environ.get("EMBED_STUB_PIDFILE")
        if pidfile:
            with open(pidfile, "a", encoding="utf-8") as fh:
                fh.write(f"{os.getpid()} {len(texts)}\n")
        if "fail:missing" in texts:
            from api.services.coreml_embedder import EmbedderUnavailable

            raise EmbedderUnavailable("Core ML could not load embed_32: RuntimeError")
        gate = os.environ.get("EMBED_STUB_GATE")
        if gate:
            ready, release = (os.open(os.path.join(gate, name), os.O_RDWR) for name in ("ready", "release"))
            if not hold_gil_until_released(ready, release, GATE_S):
                raise RuntimeError("held the GIL and was never released")
        return vectors(texts, dim, salt)

    return embed


def picture_vector(data: bytes, dim: int = 768) -> np.ndarray:
    """A picture's stand-in vector: its bytes hashed to a direction (``vectors`` with the picture salt)."""
    return vectors([bytes(data).decode("latin-1")], dim, "pic")[0]


def make_vision(model_id: str):
    """The picture child's stand-in (``embed_worker.VISION_FACTORY`` points here in the tests): ``b"bad..."`` fails
    as a picture that cannot be decoded; every call records its pid in ``EMBED_STUB_PIDFILE``."""
    from api.services import embed_worker

    def one(data: bytes) -> np.ndarray:
        if data.startswith(b"bad"):
            raise ValueError("not a picture")
        return picture_vector(data)

    rows = embed_worker.picture_rows(one)

    def embed(blobs):
        pidfile = os.environ.get("EMBED_STUB_PIDFILE")
        if pidfile:
            with open(pidfile, "a", encoding="utf-8") as fh:
                fh.write(f"{os.getpid()} {len(blobs)}\n")
        return rows(blobs)

    return embed

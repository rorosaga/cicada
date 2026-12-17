"""A test that may open no connection (G187)."""
from __future__ import annotations

import socket
import sys


def refuse_connect(monkeypatch, what: str) -> None:
    """Every ``socket.connect`` fails: one to another host is a failed test (``what`` opened it), one to this machine
    answers as nothing listening. ``socket.socketpair`` still works: Windows builds it from a loopback connect, and
    asyncio's event loop makes one to wake itself."""
    real = socket.socket.connect

    def refuse(self, address):
        if sys._getframe(1).f_code.co_name in ("socketpair", "_fallback_socketpair"):
            return real(self, address)
        if isinstance(address, tuple) and address and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"{what} opened a network connection to {address!r}")
        raise OSError("no network in this test")

    monkeypatch.setattr(socket.socket, "connect", refuse)

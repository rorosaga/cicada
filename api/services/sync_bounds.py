"""How long a sync network wait may be silent (G132).

A connection can die without saying so: a wifi drop, a closed laptop lid, a computer carried to another network. No
close arrives, so a wait with only a long total timeout sits there for all of it. Every wait of a copy is therefore
bounded by **silence**, never by one total for the whole transfer: a first copy of a big memory may take many minutes
and be healthy the whole time.

* **Connecting**: :data:`CONNECT_S`. Nothing was sent, so the caller moves on to its next route.
* **A quiet wait** (the home has the request and has not answered: a pack is being built, a write is being done):
  TCP keepalive finds a computer that is gone in about 30 s whatever the wait is for, and the home's door also says
  "still working" every :data:`WORK_PING_S`, so a quiet door for :data:`STALL_S` is a dead one. The caller's timeout
  stays the longest it waits in all.
* **An answer on its way, or bytes going out**: :data:`STALL_S` without a byte.

30 s: longer than a wifi roam or a path change on the tailnet (a few seconds) and than the 20 s a request over the
relay is given, short enough that a copy says "offline" and tries again within a minute. A pack that stalled is asked
for again from the copy's own head, so nothing is applied twice and nothing is skipped.
"""
from __future__ import annotations

import contextlib
import http.client
import socket
import urllib.request

CONNECT_S = 10.0
STALL_S = 30.0
WORK_PING_S = 5.0
#: Quiet for this long, then a probe each :data:`KEEPALIVE_EVERY_S`; this many unanswered end the connection (30 s).
KEEPALIVE_IDLE_S = 10
KEEPALIVE_EVERY_S = 5
KEEPALIVE_PROBES = 4


def keepalive(sock) -> None:
    """Have the OS notice that the other computer is gone. Best effort: a socket that takes no TCP option (the tailnet
    node's local one) keeps its other bounds."""
    with contextlib.suppress(OSError, AttributeError):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for name, value in (("TCP_KEEPIDLE", KEEPALIVE_IDLE_S), ("TCP_KEEPALIVE", KEEPALIVE_IDLE_S),  # Linux | macOS
                            ("TCP_KEEPINTVL", KEEPALIVE_EVERY_S), ("TCP_KEEPCNT", KEEPALIVE_PROBES)):
            option = getattr(socket, name, None)
            if option is not None:
                sock.setsockopt(socket.IPPROTO_TCP, option, value)


class _Connection(http.client.HTTPConnection):
    """``self.timeout`` (the caller's) bounds the wait for the status line; connecting and a body have their own."""

    def connect(self):
        wait = self.timeout
        self.timeout = min(wait, CONNECT_S)
        try:
            super().connect()
        except TimeoutError as exc:
            raise ConnectionError("connect timed out") from exc      # nothing was sent: not a "timeout"
        finally:
            self.timeout = wait
        self.sock.settimeout(wait)
        keepalive(self.sock)

    def getresponse(self):
        sock = self.sock          # ``Connection: close`` drops ``self.sock``; the answer still reads through it
        answer = super().getresponse()
        sock.settimeout(min(sock.gettimeout(), STALL_S))
        return answer


class _TLSConnection(_Connection, http.client.HTTPSConnection):
    pass


class _Handler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_Connection, req)


class _TLSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_TLSConnection, req, context=self._context)


def handlers() -> tuple:
    """For ``runtime_layout.opener``: an opener whose connections are bounded by silence."""
    return _Handler(), _TLSHandler()

"""A job's only way out: an HTTPS ``CONNECT`` proxy that reaches package registries and nothing else (G252 slice 3).

A test needs its dependencies, so it may reach the public registries in :data:`REGISTRIES` on port 443, and nothing
else: never github.com (with or without credentials), never a private or loopback address (``net_guard``'s rule on
every address the name resolves to), never plain HTTP. Each connection is one line in the trace (the host, the bytes,
allowed or refused); never a byte of what passed.

The proxy is one per job, started and stopped with it, in its own thread and event loop. On a Mac it listens on a
loopback port the sandbox lets the job reach; on Linux on a Unix socket bound into the job's own network namespace, where
:data:`FORWARDER` (run inside the sandbox) turns a loopback port into that socket.
"""
from __future__ import annotations

import asyncio
import socket
import threading
from pathlib import Path

from loguru import logger

#: Public package registries a test may download from (exact host names).
REGISTRIES = frozenset({
    "pypi.org", "files.pythonhosted.org",
    "registry.npmjs.org", "registry.yarnpkg.com",
    "crates.io", "index.crates.io", "static.crates.io", "static.rust-lang.org",
    "proxy.golang.org", "sum.golang.org",
    "rubygems.org", "index.rubygems.org",
    "repo.maven.apache.org", "repo1.maven.org",
})
PORT = 443
IDLE_SECONDS = 120

#: Run inside a Linux job: listen on 127.0.0.1:<port> in the job's own namespace, forward each connection to the proxy's
#: Unix socket. Python's standard library only.
FORWARDER = r'''
import socket, sys, threading
port, path = int(sys.argv[1]), sys.argv[2]
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(("127.0.0.1", port)); srv.listen(64)
def pipe(a, b):
    try:
        while True:
            d = a.recv(65536)
            if not d: break
            b.sendall(d)
    except OSError: pass
    finally:
        for s in (a, b):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
while True:
    c, _ = srv.accept()
    u = socket.socket(socket.AF_UNIX); u.connect(path)
    threading.Thread(target=pipe, args=(c, u), daemon=True).start()
    threading.Thread(target=pipe, args=(u, c), daemon=True).start()
'''


#: What a ``read`` job's own Claude Code session reaches (machine_sync's design §3): the model's API and the plan sign-in's
#: refresh, nothing else. Its non-essential traffic is turned off in its environment.
ANTHROPIC = frozenset({"api.anthropic.com", "console.anthropic.com", "platform.claude.com", "claude.ai"})


def host_allowed(host: str, port: int, hosts: frozenset[str] = REGISTRIES) -> str:
    """'' when the job may reach ``host:port``, else the reason (for the trace). ``hosts``: the kind's allowed hosts."""
    host = (host or "").lower().rstrip(".")
    if port != PORT:
        return "port"
    if host not in hosts:
        return "not a package registry" if hosts is REGISTRIES else "not an allowed host"
    return ""


def _public(host: str) -> str | None:
    """The one address the job connects to: every address the name resolves to must be public (``net_guard``), and the
    connection goes to the address checked, never to a second lookup."""
    from api.services import net_guard

    try:
        addresses = [info[4][0] for info in socket.getaddrinfo(host, PORT, type=socket.SOCK_STREAM)]
    except OSError:
        return None
    if not addresses or not all(net_guard.is_public_ip(a) for a in addresses):
        return None
    return addresses[0]


class Proxy:
    """One job's proxy. ``trace(op, host, nbytes, outcome, reason)`` records each connection."""

    def __init__(self, trace, *, unix_path: Path | None = None, hosts: frozenset[str] = REGISTRIES):
        self._trace = trace
        self.hosts = hosts
        self.unix_path = unix_path
        self.port: int | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="device-job-proxy", daemon=True)

    def start(self) -> "Proxy":
        self._thread.start()
        if not self._ready.wait(5):
            raise RuntimeError("proxy did not start")
        return self

    def stop(self) -> None:
        loop = self._loop
        if loop is not None and loop.is_running():
            async def shut() -> None:
                self._server.close()
                tasks = [t for t in asyncio.all_tasks(loop) if t is not asyncio.current_task()]
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                loop.stop()

            asyncio.run_coroutine_threadsafe(shut(), loop)
        self._thread.join(timeout=5)
        if self.unix_path is not None:
            self.unix_path.unlink(missing_ok=True)

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        if self.unix_path is not None:
            self._server = loop.run_until_complete(asyncio.start_unix_server(self._handle, path=str(self.unix_path)))
        else:
            self._server = loop.run_until_complete(asyncio.start_server(self._handle, "127.0.0.1", 0))
            self.port = self._server.sockets[0].getsockname()[1]
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            loop.close()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        host, port = "", 0
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
            parts = head.split(b"\r\n", 1)[0].decode("latin-1").split()
            if len(parts) != 3 or parts[0].upper() != "CONNECT":
                self._trace("connect", parts[1][:200] if len(parts) > 1 else "", 0, "refused", "not CONNECT")
                writer.write(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
                return
            target = parts[1]
            host, _, raw_port = target.rpartition(":")
            port = int(raw_port) if raw_port.isdigit() else 0
            why = host_allowed(host, port, self.hosts)
            address = None if why else await asyncio.to_thread(_public, host)
            if not why and address is None:
                why = "not a public address"
            if why:
                self._trace("connect", host, 0, "refused", why)
                writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                return
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(address, port), 10)
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
            # Traced when it opens (a job that ends mid-download still leaves its line), and its bytes when it closes.
            self._trace("connect", host, 0, "allowed", "")
            sent = await asyncio.gather(self._pipe(reader, up_writer), self._pipe(up_reader, writer))
            self._trace("closed", host, sum(sent), "allowed", "")
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, OSError, ValueError) as exc:
            if host:
                self._trace("connect", host, 0, "refused", type(exc).__name__)
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> int:
        total = 0
        try:
            while True:
                data = await asyncio.wait_for(reader.read(65536), IDLE_SECONDS)
                if not data:
                    break
                total += len(data)
                writer.write(data)
                await writer.drain()
        except (asyncio.TimeoutError, ConnectionError, OSError):
            pass
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                logger.debug("proxy pipe close")
        return total

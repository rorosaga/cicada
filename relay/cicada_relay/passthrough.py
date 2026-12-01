"""The remote connector's public address at the relay, blind (G132 phase 4; owner 2026-12-01: build the relay as the
fallback for people without Tailscale, tested locally, not deployed).

claude.ai and ChatGPT call ``https://<name>.<domain>/mcp`` from their own servers. That address resolves to the relay;
each device that wants one keeps an outbound websocket to the relay; and the relay passes the still-encrypted TLS bytes
down to it. The relay reads only the ClientHello's server name (``sni.py``) and never terminates TLS: the certificate,
its key and every decrypted byte live on the device (network.md, "The remote connector through the relay").

The name is the device's own: ``<label>.<domain>``, the label derived from the device's Ed25519 tunnel key, so the relay
keeps no account, issues nothing and stores nothing; a device proves the name by signing the relay's challenge. Let's
Encrypt's TLS-ALPN-01 check reaches the device the same way, so the device gets its certificate without the relay ever
holding one.

Protocol (websocket paths beside ``/v1``):

    /v1/tunnel          relay  -> {"t":"challenge","nonce":b64}
                        device -> {"t":"tunnel","key":b64,"sig":b64}       sig over b"cicada-tunnel-v1|" + nonce
                        relay  -> {"t":"tunnel_ok","host":"<label>.<domain>"} | {"t":"error","code":c}
                        relay  -> {"t":"open","sid":b64}                   one per public connection
    /v1/tunnel/stream   device -> {"t":"accept","sid":b64}                 then binary both ways, raw TLS bytes

A newer tunnel for the same key replaces the older one. Logs carry hashed labels, counts and timings only: never a
name, an address or a byte of a stream.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import secrets

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey
from websockets.exceptions import ConnectionClosed

from . import sni, wire

log = logging.getLogger("cicada_relay.passthrough")

TUNNEL_PATH = "/v1/tunnel"
STREAM_PATH = "/v1/tunnel/stream"
AUTH_PREFIX = b"cicada-tunnel-v1|"
CHUNK = 64 * 1024


def label_for(key: bytes) -> str:
    """The device's name under the relay's domain: 24 base32 characters of its key's hash (a valid DNS label)."""
    return base64.b32encode(hashlib.sha256(key).digest()[:15]).decode().lower()


def _tag(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:8]


class _Tunnel:
    def __init__(self, ws, label: str):
        self.ws = ws
        self.label = label
        self.streams = 0
        self.send_lock = asyncio.Lock()


class Passthrough:
    """The public TLS listener plus the device tunnels. Off unless the relay is configured with a domain and a port."""

    def __init__(self, config):
        self.config = config
        self.domain = config.passthrough_domain.lower().strip(".")
        self.tunnels: dict[str, _Tunnel] = {}
        self.pending: dict[str, asyncio.Future] = {}
        self.public_open = 0
        self.unauthenticated = 0
        self._server: asyncio.base_events.Server | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.domain)

    async def start(self):
        cfg = self.config
        self._server = await asyncio.start_server(self._public, cfg.passthrough_host, cfg.passthrough_port)
        return self

    @property
    def port(self) -> int:
        return self._server.sockets[0].getsockname()[1]

    async def stop(self):
        if self._server:
            self._server.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._server.wait_closed(), 2)
        for fut in self.pending.values():
            if not fut.done():
                fut.cancel()

    # -- the device side ----------------------------------------------------------------------------------------
    async def handle_ws(self, ws, path: str):
        """A socket that has not yet proved anything is counted and capped, like the relay's own door."""
        if self.unauthenticated >= self.config.max_unauthenticated:
            await _close(ws, "busy", 1013)
            return
        self.unauthenticated += 1
        released = [False]

        def release():
            if not released[0]:
                released[0] = True
                self.unauthenticated -= 1
        try:
            if path == STREAM_PATH:
                await self._accept_stream(ws, release)
            else:
                await self._tunnel(ws, release)
        finally:
            release()

    async def _tunnel(self, ws, release):
        cfg = self.config
        nonce = secrets.token_bytes(32)
        await ws.send(json.dumps({"t": "challenge", "nonce": wire.b64e(nonce)}))
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), cfg.handshake_timeout_s))
            key = wire.b64d(msg["key"]) if isinstance(msg, dict) and msg.get("t") == "tunnel" else b""
            sig = wire.b64d(msg.get("sig", "")) if key else b""
            if len(key) != 32 or len(sig) != 64:
                raise ValueError("bad_tunnel")
            VerifyKey(key).verify(AUTH_PREFIX + nonce, sig)
        except (asyncio.TimeoutError, ValueError, TypeError, KeyError, wire.WireError, BadSignatureError):
            await _close(ws, "bad_tunnel", 4401)
            return
        release()
        label = label_for(key)
        if label not in self.tunnels and len(self.tunnels) >= cfg.max_tunnels:
            await _close(ws, "relay_full", 1013)
            return
        old = self.tunnels.get(label)
        tunnel = _Tunnel(ws, label)
        self.tunnels[label] = tunnel
        if old is not None:
            with contextlib.suppress(Exception):
                await old.ws.close(4409, "replaced")
        log.info("tunnel up label=%s", _tag(label))
        try:
            await ws.send(json.dumps({"t": "tunnel_ok", "host": f"{label}.{self.domain}"}))
            async for _ in ws:      # the device says nothing more on this socket; keepalive is the library's ping
                pass
        except ConnectionClosed:
            pass
        finally:
            if self.tunnels.get(label) is tunnel:
                del self.tunnels[label]
                log.info("tunnel down label=%s", _tag(label))

    async def _accept_stream(self, ws, release):
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), self.config.handshake_timeout_s))
            sid = msg.get("sid") if isinstance(msg, dict) and msg.get("t") == "accept" else None
        except (asyncio.TimeoutError, ValueError, TypeError, ConnectionClosed):
            sid = None
        fut = self.pending.pop(sid, None) if isinstance(sid, str) else None
        if fut is None or fut.done():
            await _close(ws, "unknown_stream", 4404)
            return
        release()
        done = asyncio.get_running_loop().create_future()
        fut.set_result((ws, done))
        with contextlib.suppress(Exception):
            await done          # the public side pipes; this handler only keeps the socket open until it ends

    # -- the public side ----------------------------------------------------------------------------------------
    async def _public(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        cfg = self.config
        if self.public_open >= cfg.max_public_connections:
            writer.close()
            return
        self.public_open += 1
        try:
            hello = await self._read_hello(reader)
            if hello is None:
                return
            data, parsed = hello
            name = parsed.server_name or ""
            label = name[: -len(self.domain) - 1] if name.endswith("." + self.domain) else ""
            tunnel = self.tunnels.get(label) if label and "." not in label else None
            if tunnel is None or tunnel.streams >= cfg.max_streams_per_tunnel:
                return      # nobody by that name here (or too busy): close, never answer for a name
            tunnel.streams += 1
            try:
                await self._route(tunnel, data, reader, writer)
            finally:
                tunnel.streams -= 1
        finally:
            self.public_open -= 1
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _read_hello(self, reader) -> tuple[bytes, sni.Hello] | None:
        buf = b""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.config.hello_timeout_s
        while len(buf) < sni.MAX_HELLO + 5 * 4:
            left = deadline - loop.time()
            if left <= 0:
                return None
            try:
                chunk = await asyncio.wait_for(reader.read(4096), left)
            except asyncio.TimeoutError:
                return None
            if not chunk:
                return None
            buf += chunk
            joined = sni.record_payload(buf)
            if joined is None:
                return None
            if joined[1]:
                parsed = sni.parse(buf)
                return (buf, parsed) if parsed is not None else None
        return None

    async def _route(self, tunnel: _Tunnel, first: bytes, reader, writer):
        cfg = self.config
        sid = wire.b64e(secrets.token_bytes(16))
        fut = asyncio.get_running_loop().create_future()
        self.pending[sid] = fut
        try:
            async with tunnel.send_lock:
                await tunnel.ws.send(json.dumps({"t": "open", "sid": sid}))
            ws, done = await asyncio.wait_for(fut, cfg.accept_timeout_s)
        except (asyncio.TimeoutError, ConnectionClosed, asyncio.CancelledError):
            self.pending.pop(sid, None)
            return
        try:
            await ws.send(first)
            await _pipe(reader, writer, ws, cfg.stream_idle_s)
        finally:
            with contextlib.suppress(Exception):
                await ws.close()
            if not done.done():
                done.set_result(None)


async def _pipe(reader, writer, ws, idle_s: float):
    """Bytes both ways until either side ends, or nothing has moved either way for ``idle_s`` (a long server-sent
    answer keeps the stream alive while the client is quiet)."""
    loop = asyncio.get_running_loop()
    last = [loop.time()]

    async def up():
        while True:
            chunk = await reader.read(CHUNK)
            if not chunk:
                return
            last[0] = loop.time()
            await ws.send(chunk)

    async def down():
        while True:
            msg = await ws.recv()
            if isinstance(msg, str):
                return
            last[0] = loop.time()
            writer.write(msg)
            await writer.drain()

    async def idle():
        while True:
            await asyncio.sleep(min(idle_s, 5.0))
            if loop.time() - last[0] >= idle_s:
                return

    tasks = [asyncio.create_task(up()), asyncio.create_task(down()), asyncio.create_task(idle())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(BaseException):
                await t


async def _close(ws, code: str, close_code: int):
    with contextlib.suppress(ConnectionClosed):
        await ws.send(json.dumps({"t": "error", "code": code}))
        await ws.close(close_code, code)

"""The device's end of the relay's TLS passthrough (G132 phase 4): the remote connector reachable at a relay-issued name,
with no Tailscale and no open port on this machine.

The device dials out to the relay (``/v1/tunnel``), proves its tunnel key, and is told its public name
(``<label>.<domain>``). For each public connection the relay asks for, the device dials a second websocket
(``/v1/tunnel/stream``) and the relay passes the client's raw TLS bytes down it. TLS ends HERE, on a loopback-only TLS
server holding this device's certificate, which then hands the plaintext to the G135 listener — so the relay never sees
a decrypted byte, and the listener's own rules (tokens, scopes, the OAuth server) are unchanged.

Off unless started with a relay URL and a certificate (the certificate's ACME issuance through the same tunnel is
``relay_acme``). Nothing imports this at startup. The key is this device's own, 0600, outside every bank; it names the
device to the relay and nothing else.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import ssl
from dataclasses import dataclass
from pathlib import Path

from nacl.signing import SigningKey

log = logging.getLogger("cicada.remote.relay_tunnel")

AUTH_PREFIX = b"cicada-tunnel-v1|"
CHUNK = 64 * 1024
RETRY_S = (1, 2, 5, 10, 30, 60)


def load_key(path: Path) -> SigningKey:
    """This device's tunnel key, made on first use (0600). Losing it only changes the device's public name."""
    if path.exists():
        return SigningKey(path.read_bytes()[:32])
    path.parent.mkdir(parents=True, exist_ok=True)
    key = SigningKey.generate()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(bytes(key))
    return key


def _b64e(raw: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    import base64
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass
class TunnelState:
    host: str | None = None
    connected: bool = False
    streams: int = 0
    error: str | None = None


class Tunnel:
    """One outbound tunnel to the relay, re-dialled with backoff until stopped."""

    def __init__(self, relay_url: str, key: SigningKey, *, listener_port: int,
                 tls: ssl.SSLContext | None = None, ssl_for_relay: ssl.SSLContext | None = None):
        self.relay_url = relay_url.rstrip("/")
        self.key = key
        self.listener_port = listener_port
        self.tls = tls
        self.ssl_for_relay = ssl_for_relay
        self.state = TunnelState()
        self._task: asyncio.Task | None = None
        self._local: asyncio.base_events.Server | None = None
        self._stop = asyncio.Event()
        self._ready = asyncio.Event()
        #: While a certificate is being issued: the context that answers the CA's ``acme-tls/1`` check (RFC 8737).
        self.challenge: ssl.SSLContext | None = None

    # -- lifecycle ----------------------------------------------------------------------------------------------
    async def start(self) -> "Tunnel":
        if self.tls is not None:
            await self._start_local()
        self._task = asyncio.create_task(self._run())
        return self

    async def wait_ready(self, timeout: float = 10.0) -> str:
        await asyncio.wait_for(self._ready.wait(), timeout)
        return self.state.host or ""

    async def stop(self):
        self._stop.set()
        if self._task:
            self._task.cancel()
            with contextlib.suppress(BaseException):
                await self._task
        if self._local:
            self._local.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._local.wait_closed(), 2)

    def set_tls(self, tls: ssl.SSLContext):
        """A new certificate (a renewal): new connections use it; open ones finish on the old."""
        self.tls = tls

    def serve_challenge(self, ctx: ssl.SSLContext | None):
        """`relay_acme.Acme`'s hook: answer ``acme-tls/1`` with this context until it is set back to None."""
        self.challenge = ctx

    async def _start_local(self):
        """A TLS server on loopback only: where the relay's raw bytes are decrypted, then handed to the listener."""
        async def terminate(reader, writer):
            try:
                up_r, up_w = await asyncio.open_connection("127.0.0.1", self.listener_port)
            except OSError:
                writer.close()
                return
            await _pipe_tcp(reader, writer, up_r, up_w)

        def sni(sslobj, _name, _ctx):
            sslobj.context = self.tls      # a renewal takes effect on the next connection

        ctx = self.tls
        ctx.sni_callback = sni
        self._local = await asyncio.start_server(terminate, "127.0.0.1", 0, ssl=ctx)

    @property
    def local_port(self) -> int:
        return self._local.sockets[0].getsockname()[1]

    # -- the tunnel ---------------------------------------------------------------------------------------------
    async def _run(self):
        from websockets.asyncio.client import connect

        attempt = 0
        while not self._stop.is_set():
            try:
                async with connect(f"{self.relay_url}/v1/tunnel", ssl=self.ssl_for_relay, max_size=None,
                                   open_timeout=10) as ws:
                    challenge = json.loads(await ws.recv())
                    nonce = _b64d(challenge["nonce"])
                    sig = self.key.sign(AUTH_PREFIX + nonce).signature
                    await ws.send(json.dumps({"t": "tunnel", "key": _b64e(bytes(self.key.verify_key)),
                                              "sig": _b64e(sig)}))
                    ok = json.loads(await ws.recv())
                    if ok.get("t") != "tunnel_ok":
                        self.state.error = str(ok.get("code") or "refused")
                        raise ConnectionError(self.state.error)
                    self.state.host, self.state.connected, self.state.error = ok["host"], True, None
                    self._ready.set()
                    attempt = 0
                    log.info("relay tunnel up")
                    async for raw in ws:
                        msg = json.loads(raw) if isinstance(raw, str) else {}
                        if msg.get("t") == "open" and isinstance(msg.get("sid"), str):
                            asyncio.create_task(self._stream(msg["sid"]))
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — any failure is a reconnect; its class, never its message, is logged
                self.state.error = self.state.error or type(exc).__name__
            self.state.connected = False
            if self._stop.is_set():
                return
            await asyncio.sleep(RETRY_S[min(attempt, len(RETRY_S) - 1)])
            attempt += 1

    async def _stream(self, sid: str):
        from websockets.asyncio.client import connect

        from api.remote import client_hello

        if self.tls is None and self.challenge is None:
            return
        self.state.streams += 1
        challenge_server = None
        try:
            async with connect(f"{self.relay_url}/v1/tunnel/stream", ssl=self.ssl_for_relay, max_size=None,
                               open_timeout=10) as ws:
                await ws.send(json.dumps({"t": "accept", "sid": sid}))
                first = await asyncio.wait_for(ws.recv(), 10)
                if isinstance(first, str):
                    return
                hello = client_hello.parse(first)
                if hello is not None and "acme-tls/1" in hello.alpn:
                    if self.challenge is None:
                        return      # no issuance under way: nothing answers acme-tls/1
                    challenge_server = await asyncio.start_server(_answer_challenge, "127.0.0.1", 0,
                                                                  ssl=self.challenge)
                    port = challenge_server.sockets[0].getsockname()[1]
                elif self.tls is not None:
                    if self._local is None:
                        await self._start_local()
                    port = self.local_port
                else:
                    return
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                writer.write(first)
                await writer.drain()
                await _pipe_ws(ws, reader, writer)
        except Exception:  # noqa: BLE001 — one stream failing is that client's retry, not the tunnel's
            pass
        finally:
            self.state.streams -= 1
            if challenge_server is not None:
                challenge_server.close()


async def _answer_challenge(reader, writer):
    """The CA only completes the handshake and reads the certificate; nothing is said after it."""
    with contextlib.suppress(Exception):
        await asyncio.wait_for(reader.read(1), 10)
    writer.close()


async def _pipe_ws(ws, reader, writer):
    async def down():          # relay -> local TLS server
        async for msg in ws:
            if isinstance(msg, str):
                return
            writer.write(msg)
            await writer.drain()

    async def up():            # local TLS server -> relay
        while chunk := await reader.read(CHUNK):
            await ws.send(chunk)

    await _race(down(), up())
    writer.close()


async def _pipe_tcp(a_r, a_w, b_r, b_w):
    """Either side ending ends both: TLS has no half-close to pass on, and HTTP never needs one here."""
    async def copy(r, w):
        while chunk := await r.read(CHUNK):
            w.write(chunk)
            await w.drain()

    await _race(copy(a_r, b_w), copy(b_r, a_w))
    for w in (a_w, b_w):
        w.close()


async def _race(*coros):
    tasks = [asyncio.create_task(c) for c in coros]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(BaseException):
                await t


def server_context(cert_file: str | Path, key_file: str | Path) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(cert_file), str(key_file))
    ctx.set_alpn_protocols(["http/1.1"])
    return ctx

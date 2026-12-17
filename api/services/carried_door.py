"""The sealed door, carried inside ordinary HTTPS posts (ruling 111d stage 1, G279): the phone's link to its own home.

A phone reaches its home at an HTTPS address. TLS proves the *name* of that address, not that the computer behind it
is the one the person paired with. So the pairing QR also carries the **home's key** (:func:`fingerprint`), and a phone
paired with it talks to the home through the same door computers use (``sync_door``: its handshake, its keys, its
frames, its request limits; no second protocol), carried by three posts to the address it already has:

* ``POST /door/keys {"home": <fingerprint>}`` answers the two public keys that fingerprint is of, or 404. Only someone
  who holds the fingerprint (it is in the QR and nowhere else) learns them; the phone hashes them again itself.
* ``POST /door/hello`` takes the door's hello (:data:`sync_door.HELLO_LEN` bytes, sealed to the home's key) and answers
  a session id and the door's reply, signed by the home's key.
* ``POST /door/frames/<session>`` takes one request's frames and streams the answer's. A session's counters only go
  up, so one request at a time, and anything replayed, cut or reordered ends the session.

**Pairing over it.** The hello proves the phone holds the code from the QR (:func:`pair_secret`), and the code itself is
sent only inside the session, sealed to the key from the QR: another computer answering at that address never sees it.
The phone gets its device id and **no token**: its key is its identity (``sync_door``), so it has nothing to fall back
to a plain request with.

**Before a caller is known.** Every refusal is the same 404 (or a 429) with nothing about the memory, the devices or why:
less than ``/healthz`` says. A hello is read to its fixed length within :data:`sync_door.HELLO_TIMEOUT_S`, at most
:data:`sync_door.MAX_PENDING` at once; each source spends ``sync_door``'s bucket, where a failed handshake costs three
and a good one nothing, and all sources together a minute's ceiling; a guessed code spends the same ten a minute ``POST /pair`` allows. Frames for a session that is
not open are refused before a byte of them is read, and in an open one nothing is kept that its key did not open.

**It is open whenever the backend is**, unlike the listening door: it adds no port, and reaches only what the phone's
own address already reaches. Each request runs as that device through ``auth`` (ruling 111b's Face ID included). In
memory only: a restart ends every session, and the phone shakes hands again.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import ipaddress
import json
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path

from loguru import logger

from api.remote.oauth import Bucket
from api.services import sync_door as door

FINGERPRINT_DOMAIN = b"cicada-home-key-v1\x00"
CODE_DOMAIN = b"cicada-door-code-v1"
SID_LEN = 16
MAX_PER_DEVICE = 8
MAX_AGE_S = 3600.0
#: Sealed frames waiting for a slow reader, and how long the reader may take none of them.
OUT_HIGH = 4 * 1024 * 1024
OUT_WAIT_S = 60.0


#: Failed handshakes from everywhere together. Each costs this computer well under a millisecond and can guess nothing (a
#: pairing code has its own ten a minute), so this is a flood's ceiling, not a guesser's.
FAILED_PER_MINUTE = 3000
FAILED_BURST = 300


class Refused(Exception):
    """Not served; the caller learns a status and nothing else."""

    def __init__(self, status: int = 404):
        self.status = status
        super().__init__(status)


def own_keys() -> tuple[bytes, dict] | None:
    """This home's two public keys: the door's X25519 key and the device key that signs for it."""
    from api.services import device_key

    state = door.door_state()
    jwk = device_key.public_jwk(create=True)
    return (door._b64d(state["pub"]), jwk) if state and jwk else None      # noqa: SLF001


def fingerprint(door_pub: bytes, sign_jwk: dict) -> str:
    """43 letters that name both keys: what the QR carries as ``home``."""
    return door._b64e(hashlib.sha256(FINGERPRINT_DOMAIN + door_pub + door._jwk_xy(sign_jwk)).digest())   # noqa: SLF001


def home_fingerprint() -> str | None:
    keys = own_keys()
    return fingerprint(*keys) if keys else None


def pair_secret(code: str) -> bytes:
    """What the hello proves instead of sending the code (which then goes only inside the session)."""
    from api.services.device_tokens import normalize_code

    return door._hkdf(normalize_code(code).encode(), b"", CODE_DOMAIN)     # noqa: SLF001


def source(request) -> str:
    """Whose bucket a post spends. Behind ``tailscale serve`` every caller is loopback, so it is the last address that
    proxy wrote. Cicada's own node passes bytes and writes none, so there a caller could name any source: the
    buckets keep one clumsy device from shutting the others out, and :data:`FAILED_PER_MINUTE` bounds them all."""
    peer = request.client.host if request.client else ""
    with contextlib.suppress(ValueError):
        if ipaddress.ip_address(peer).is_loopback:
            last = (request.headers.get("x-forwarded-for") or "").split(",")[-1].strip()
            if last:
                return door.bucket_key(str(ipaddress.ip_address(last)))
    return door.bucket_key(peer)


class _Body:
    """The little of ``asyncio.StreamReader`` the door's reader uses, over a post's body as it arrives."""

    def __init__(self, stream):
        self.stream = stream.__aiter__()
        self.buf = bytearray()

    async def readexactly(self, n: int) -> bytes:
        while len(self.buf) < n:
            try:
                self.buf += await self.stream.__anext__()
            except StopAsyncIteration:
                raise asyncio.IncompleteReadError(bytes(self.buf), n) from None
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out


class _Out:
    """The little of ``asyncio.StreamWriter`` the door's writer uses, read by the post's answer."""

    def __init__(self):
        self.q: asyncio.Queue = asyncio.Queue()
        self.waiting = 0
        self.room = asyncio.Event()

    def write(self, data: bytes) -> None:
        self.waiting += len(data)
        self.q.put_nowait(data)

    async def drain(self) -> None:
        while self.waiting > OUT_HIGH:
            self.room.clear()
            await asyncio.wait_for(self.room.wait(), OUT_WAIT_S)

    async def chunks(self):
        while (data := await self.q.get()) is not None:
            self.waiting -= len(data)
            self.room.set()
            yield data


@dataclass
class _Session:
    device: door.Peer
    out: door.Sealer
    inn: door.Sealer
    born: float = field(default_factory=time.monotonic)
    at: float = field(default_factory=time.monotonic)
    busy: bool = False


class Carried:
    def __init__(self, app, memory_path: Path, wrong_codes):
        #: The door's own engine, never bound to a port: its registry lookup, its pairing and its way of serving.
        self.engine = door.Server(app, memory_path, port=0)
        self.memory_path = Path(memory_path)
        self.sessions: dict[str, _Session] = {}
        self.pending = 0
        self.wrong_codes = wrong_codes
        self.failed = Bucket(FAILED_PER_MINUTE, FAILED_BURST)
        self.tasks: set[asyncio.Task] = set()

    # -- pairing ---------------------------------------------------------------------------------------------------------
    def expect(self, pairing_id: str, code: str) -> None:
        """A code the person's screen shows now may be proven here for its ten minutes."""
        now = time.monotonic()
        self.engine.pairings = {k: v for k, v in self.engine.pairings.items() if now - v[1] <= door.PAIR_TTL_S}
        self.engine.pairings[pairing_id] = (pair_secret(code), now)

    def _pairing_peer(self, matches, jwk):
        if not self.wrong_codes.ready():
            return None
        found = self.engine._pairing_peer(matches, jwk)        # noqa: SLF001
        if found is None:
            self.wrong_codes.take()
        return found

    # -- who -------------------------------------------------------------------------------------------------------------
    def _lookup(self, jwk: dict):
        """A device of this home by its key; else the row the person removed, so that phone, and only a holder of its
        key, hears that it was (``auth.REMOVED_HEADERS``). Nothing it sends is run."""
        from api.services import device_key, device_tokens

        found = self.engine.lookup(jwk)
        if found is not None:
            return found if found.local else None
        thumb = device_key.thumbprint(jwk)
        for row in device_tokens.store().export() if thumb else ():
            if row.get("revoked_at") and row.get("key_thumbprint") == thumb:
                return door.Peer(str(row["id"]), "removed", True)
        return None

    # -- the limits before a caller is known ---------------------------------------------------------------------------
    def admit(self, who: str) -> None:
        if self.pending >= door.MAX_PENDING or not self.failed.ready() or not self.engine.buckets.take(who):
            raise Refused(429)

    def settle(self, who: str, good: bool) -> None:
        """A good one costs nothing; a failed one costs three, and counts in the whole door's minute."""
        if not good:
            self.failed.take()
        self.engine.buckets.charge(who, -1 if good else door.FAILED_COST - 1)

    # -- the three posts -----------------------------------------------------------------------------------------------
    async def hello(self, body, who: str, how: str) -> bytes:
        from api.services import device_key

        self.admit(who)
        self.pending += 1
        opened = None
        try:
            reader = _Body(body)
            with contextlib.suppress(asyncio.TimeoutError, asyncio.IncompleteReadError):
                raw = await asyncio.wait_for(reader.readexactly(door.HELLO_LEN), door.HELLO_TIMEOUT_S)
                if not reader.buf:
                    opened = door.server_open(raw, self.engine.priv, self.engine.pub, self._lookup, device_key.sign,
                                              self.engine.replays, pairing=self._pairing_peer)
        finally:
            self.pending -= 1
        self.settle(who, opened is not None)
        if opened is None:
            raise Refused()
        device, keys, reply = opened
        self._room_for(device.device_id)
        sid = secrets.token_hex(SID_LEN)
        self.sessions[sid] = _Session(device, door.Sealer(keys.send), door.Sealer(keys.recv))
        if device.kind not in ("pairing", "removed"):
            self.engine.how_of[device.device_id] = how
        return bytes.fromhex(sid) + reply

    def _room_for(self, device_id: str) -> None:
        now = time.monotonic()
        for sid, s in list(self.sessions.items()):
            if not s.busy and (now - s.at > door.IDLE_S or now - s.born > MAX_AGE_S):
                del self.sessions[sid]
        mine = [sid for sid, s in self.sessions.items() if s.device.device_id == device_id]
        for sid in mine[:max(0, len(mine) - MAX_PER_DEVICE + 1)]:
            del self.sessions[sid]
        while len(self.sessions) >= door.MAX_SESSIONS:
            del self.sessions[next(iter(self.sessions))]

    def open_session(self, sid: str) -> _Session:
        s = self.sessions.get(sid)
        now = time.monotonic()
        if s is None or s.busy:
            raise Refused(409 if s is not None else 404)
        if now - s.at > door.IDLE_S or now - s.born > MAX_AGE_S:
            del self.sessions[sid]
            raise Refused()
        return s

    async def frames(self, sid: str, body):
        """One request in, its answer's frames out (an async iterator)."""
        s = self.open_session(sid)
        s.busy = True
        try:
            reader = _Body(body)
            kind, head = await self.engine._read(reader, s.inn, 30.0)              # noqa: SLF001
            if kind != b"Q" or len(head) > door.MAX_HEAD:
                raise ValueError("unexpected")
            req, data = await self.engine._request(reader, s.inn, head)            # noqa: SLF001
        except BaseException as exc:
            self.sessions.pop(sid, None)                      # its counters can't be trusted any more
            if isinstance(exc, Exception):                    # a frame that did not open, a cut or slow post
                raise Refused() from None
            raise
        out = _Out()
        task = asyncio.create_task(self._answer(sid, s, out, req, data))
        self.tasks.add(task)                                  # a phone that hangs up does not undo what it asked for
        task.add_done_callback(self.tasks.discard)
        return out.chunks()

    async def _answer(self, sid: str, s: _Session, out: _Out, req: dict, data: bytes) -> None:
        pairing = s.device.kind == "pairing"
        try:
            if s.device.kind == "removed":                    # nothing runs for it: this one answer, sealed
                from api.services.auth import REMOVED_HEADERS

                head = {"s": 401, "h": {"content-type": "application/json", **{
                    k.lower(): v for k, v in REMOVED_HEADERS.items()}}}
                out.write(s.out.seal(b"S", json.dumps(head).encode()))
                out.write(s.out.seal(b"B", b'{"detail":"missing or invalid bearer token"}'))
                out.write(s.out.seal(b"E", b""))
            elif pairing:
                await self.engine._pair(out, s.out, s.device, req, data)           # noqa: SLF001
            else:
                await self.engine._serve(out, s.out, s.device, req, data)          # noqa: SLF001
        except Exception as exc:  # noqa: BLE001 — one request never stops the door
            self.sessions.pop(sid, None)
            logger.info(f"door: a carried answer ended ({type(exc).__name__})")
        finally:
            if pairing:
                self.sessions.pop(sid, None)
            s.busy, s.at = False, time.monotonic()
            out.q.put_nowait(None)

    def forget(self, device_id: str) -> None:
        """A removed device's sessions end now (each request is checked again anyway)."""
        self.engine.lookup.forget()
        self.sessions = {k: s for k, s in self.sessions.items() if s.device.device_id != device_id}


CARRIED: Carried | None = None


def get(app, memory_path) -> Carried:
    """This backend's carried door, made on first use (and again for another memory's registry, its sessions dropped)."""
    global CARRIED
    if CARRIED is None or CARRIED.memory_path != Path(memory_path) or CARRIED.engine.app is not app:
        from api.routers.devices import _wrong_codes

        old = CARRIED
        CARRIED = Carried(app, memory_path, _wrong_codes())
        if old is not None:                                   # a code on the screen outlives a switch of memory
            CARRIED.engine.pairings = old.engine.pairings
            CARRIED.engine.buckets, CARRIED.engine.replays = old.engine.buckets, old.engine.replays
            CARRIED.failed = old.failed
    return CARRIED


def keys_for(named: str) -> dict | None:
    keys = own_keys()
    if keys is None or not isinstance(named, str) or not named.isascii() or not secrets.compare_digest(
            named, fingerprint(*keys)):
        return None
    return {"v": 1, "key": door._b64e(keys[0]), "sign": {k: keys[1][k] for k in ("kty", "crv", "x", "y")}}   # noqa: SLF001


def parse_keys_ask(raw: bytes) -> str:
    try:
        ask = json.loads(raw)
    except ValueError:
        return ""
    return str(ask.get("home") or "") if isinstance(ask, dict) else ""

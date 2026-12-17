"""G279, ruling 111d stage 1: the home's key in the pairing QR, and the sealed door carried inside HTTPS posts.

A phone-shaped client (``Phone``) that does what the app must: reads the QR, checks the home's keys against it, pairs
without showing its code to anyone else, and sends everything sealed. Shown: both version mixes, a false home, what a
stranger learns (nothing), every limit, the person's Face ID, a removed phone, and a capture sent twice kept once.
Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import asyncio
import hashlib
import json
import struct
import time

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from test_capture_queue import _auth, _pair
from test_capture_queue import server as plain_server  # noqa: F401 (fixture)

from _phone_like import PhoneKey
from api.services import auth, carried_door, device_proof, device_tokens, sync_door


class HomeIsAnother(Exception):
    pass


class Phone:
    def __init__(self, client, qr: dict, key: PhoneKey | None = None, headers=None):
        self.http, self.qr, self.key, self.headers = client, qr, key or PhoneKey(), headers or {}
        self.identity = sync_door.Identity("", self.key.jwk, self.key.sign)
        self.session = None
        self.device = None

    def learn(self) -> None:
        got = self.http.post("/door/keys", json={"home": self.qr["home"]}, headers=self.headers)
        if got.status_code != 200:
            raise HomeIsAnother(got.status_code)
        self.keys = got.json()
        self.pub = sync_door._b64d(self.keys["key"])
        named = carried_door.fingerprint(self.pub, self.keys["sign"])
        if named != self.qr["home"]:
            raise HomeIsAnother("keys")

    def shake(self, secret: bytes | None = None):
        hello, state = sync_door.client_hello(self.identity, self.pub, pair_secret=secret)
        got = self.http.post("/door/hello", content=hello, headers=self.headers)
        if got.status_code != 200:
            self.session = None
            return got
        keys = sync_door.client_finish(state, got.content[16:], self.keys["sign"])
        self.session = (got.content[:16].hex(), sync_door.Sealer(keys.send), sync_door.Sealer(keys.recv))
        return got

    def seal(self, method, path, body=b"", headers=None) -> bytes:
        out = self.session[1]
        sent = out.seal(b"Q", json.dumps({"m": method, "p": path, "q": "", "h": headers or {}}).encode())
        for i in range(0, len(body), sync_door.CHUNK):
            sent += out.seal(b"B", body[i:i + sync_door.CHUNK])
        return sent + out.seal(b"E", b"")

    def open(self, raw: bytes):
        inn, at, head, body = self.session[2], 0, None, b""
        while at < len(raw):
            n = struct.unpack(">I", raw[at:at + 4])[0]
            kind, data = inn.open_(raw[at + 4:at + 4 + n])
            at += 4 + n
            if kind == b"S":
                head = json.loads(data)
            elif kind == b"B":
                body += data
            else:
                assert kind == b"E"
        return head["s"], head["h"], body

    def post(self, raw: bytes):
        return self.http.post(f"/door/frames/{self.session[0]}", content=raw)

    def send(self, method, path, body=b"", headers=None):
        for _try in range(2):
            if self.session is None:
                self.shake()
            got = self.post(self.seal(method, path, body, headers))
            if got.status_code == 200:
                return self.open(got.content)
            self.session = None
        raise AssertionError(got.status_code)

    def note(self, text, key):
        return self.send("POST", "/capture/note", json.dumps({"text": text}).encode(),
                         {"Content-Type": "application/json", "Idempotency-Key": key})

    def pair(self, name="Example phone"):
        self.learn()
        got = self.shake(carried_door.pair_secret(self.qr["code"]))
        if got.status_code != 200:
            return got.status_code, None
        status, _h, body = self.send("POST", "/pair", json.dumps({"code": self.qr["code"], "name": name}).encode())
        self.session = None
        self.device = json.loads(body).get("device")
        return status, json.loads(body)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    from api.routers import devices

    monkeypatch.setattr(carried_door, "CARRIED", None)
    monkeypatch.setattr(devices, "_WRONG_CODES", None)


@pytest.fixture
def server(plain_server):
    """As a phone meets it: every post comes from this computer's own proxy, which says who it is for."""
    plain_server[0]._transport.client = ("127.0.0.1", 50000)
    return plain_server


def _qr(client, master):
    return client.post("/devices/pairing", json={}, headers=_auth(master)).json()["qr"]


def _notes(memory, text):
    return sum(text in p.read_text() for p in (memory / "episodes").glob("ep_*.md"))


@pytest.fixture
def phone(server):
    client, master, _ = server
    p = Phone(client, _qr(client, master))
    assert p.pair()[0] == 201
    return p


def test_a_new_phone_checks_the_home_pairs_sealed_and_captures_land_once(server):
    client, master, memory = server
    qr = _qr(client, master)
    assert set(qr) == {"v", "url", "code", "home"} and qr["v"] == 1 and len(qr["home"]) == 43
    phone = Phone(client, qr)
    status, body = phone.pair()
    assert status == 201 and body["device"]["kind"] == "capture" and body["device"]["keyBound"] is True
    assert "token" not in json.dumps(body).lower(), "nothing to fall back to a plain request with"
    assert phone.note("Placeholder note, sealed", "k-1")[0] == 200
    # The answer was lost: the phone sends it again over a new handshake, and the home holds it once.
    phone.session = None
    assert phone.note("Placeholder note, sealed", "k-1")[0] == 200
    assert _notes(memory, "Placeholder note, sealed") == 1
    assert phone.send("GET", "/capture/mine")[0] == 200
    assert phone.send("GET", "/sync/log")[0] == 403, "a phone reaches its own list of routes, as ever"
    assert phone.send("POST", "/pair")[0] == 403 and phone.send("POST", "/door/hello")[0] == 403
    again = Phone(client, qr)
    assert again.pair()[0] != 201, "the code worked once"


def test_todays_phone_app_pairs_with_this_home_as_before_and_keeps_working(server):
    """Build 20261211.405 reads ``v``, ``url`` and ``code`` and posts the code to ``/pair``."""
    client, master, memory = server
    qr = {k: v for k, v in _qr(client, master).items() if k in ("v", "url", "code")}
    got = client.post("/pair", json={"code": qr["code"], "name": "Phone A", "kind": "capture"})
    assert got.status_code == 201 and got.json()["token"]
    token = got.json()["token"]
    sent = client.post("/capture/note", headers=_auth(token), json={"text": "Placeholder from an older app"})
    assert sent.status_code == 200 and _notes(memory, "Placeholder from an older app") == 1
    told = client.post("/devices/me/report", headers=_auth(token), json={})
    assert told.json()["homeKey"] is True, "how a newer app knows pairing again would make the link stronger"


def test_a_new_app_meets_an_older_home(server, monkeypatch):
    """A home that can't name its key answers the QR of before: no ``home``, so the phone pairs as today."""
    client, master, _ = server
    monkeypatch.setattr(carried_door, "home_fingerprint", lambda: 1 / 0)
    assert set(_qr(client, master)) == {"v", "url", "code"}


def test_another_computer_at_the_address_never_sees_the_code(server):
    client, master, _ = server
    qr = _qr(client, master)
    other = sync_door._x25519_new()
    theirs = sync_door._x_pub(other)
    forged = carried_door.fingerprint(theirs, PhoneKey().jwk)
    assert forged != qr["home"]
    # It can't name keys the QR's fingerprint is of, and a hello sealed to the real key says nothing to it.
    phone = Phone(client, {**qr, "home": forged})
    with pytest.raises(HomeIsAnother):
        phone.learn()
    real = Phone(client, qr)
    real.learn()
    hello, state = sync_door.client_hello(real.identity, real.pub, pair_secret=carried_door.pair_secret(qr["code"]))
    assert qr["code"].encode() not in hello
    assert sync_door.server_open(hello, other, theirs, lambda jwk: None, real.key.sign, sync_door.Replays()) is None
    # One that stole the home's door key but not its signing key is not the home either.
    opened = sync_door.server_open(hello, sync_door._x_load(sync_door._b64d(sync_door.door_state()["key"])), real.pub,
                                   lambda jwk: sync_door.Peer("x", "capture", True), PhoneKey().sign, sync_door.Replays())
    with pytest.raises(sync_door.Unreachable):
        sync_door.client_finish(state, opened[2], real.keys["sign"])


def test_a_stranger_learns_less_than_healthz_says(server, phone):
    client, _, _ = server
    said = client.get("/healthz").json()
    hello, _ = sync_door.client_hello(sync_door.Identity("", PhoneKey().jwk, PhoneKey().sign), phone.pub)
    answers = [client.post("/door/hello", content=b"\0" * sync_door.HELLO_LEN), client.post("/door/hello", content=hello),
               client.post("/door/keys", json={"home": "x" * 43}), client.post("/door/keys", content=b"[not json"),
               client.post("/door/frames/" + "0" * 32, content=b"x")]
    assert {a.status_code for a in answers} == {404}
    assert {a.text for a in answers} == {'{"detail":"Not found"}'}, "one answer, whatever the reason"
    for a in answers:
        assert not any(v in a.text + str(a.headers) for v in said.values() if isinstance(v, str) and len(v) > 3)
        assert not {"cicada-device", "x-cicada-bank-id"} & set(a.headers)


def test_failed_handshakes_run_out_and_good_ones_never_do(server, phone):
    client, _, _ = server
    for _ in range(40):
        assert phone.shake().status_code == 200
    bad = [client.post("/door/hello", content=b"\1" * sync_door.HELLO_LEN, headers={"X-Forwarded-For": "100.64.0.9"})
           for _ in range(8)]
    codes = [b.status_code for b in bad]
    assert codes[:3] == [404] * 3 and codes[-1] == 429 and codes.count(404) <= 5
    assert client.post("/door/keys", json={"home": phone.qr["home"]},
                       headers={"X-Forwarded-For": "100.64.0.9"}).status_code == 429
    assert phone.shake().status_code == 200, "another source's tries never lock this phone out"


def test_failures_that_name_a_new_source_each_time_still_run_out(server, phone, monkeypatch):
    client, _, _ = server
    from api.remote.oauth import Bucket

    monkeypatch.setattr(carried_door.CARRIED, "failed", Bucket(0, 20))
    codes = [client.post("/door/hello", content=b"\1" * sync_door.HELLO_LEN,
                         headers={"X-Forwarded-For": f"100.64.7.{i}"}).status_code for i in range(25)]
    assert codes == [404] * 20 + [429] * 5


def test_only_this_computers_own_proxy_says_who_a_post_is_for():
    from types import SimpleNamespace as N

    def who(peer, forwarded):
        return carried_door.source(N(client=N(host=peer), headers={"x-forwarded-for": forwarded}))

    assert who("127.0.0.1", "6.6.6.6, 100.64.0.9") == "100.64.0.9", "what the proxy wrote, never what came before it"
    assert who("100.64.0.7", "100.64.0.9") == "100.64.0.7"
    assert who("127.0.0.1", "nonsense") == "127.0.0.1" == who("127.0.0.1", "")


def test_guessing_codes_spends_the_same_ten_a_minute(server):
    client, master, _ = server
    qr = _qr(client, master)
    tries = []
    for i in range(14):
        p = Phone(client, {**qr, "code": f"AAAA-AA{i:02d}"}, headers={"X-Forwarded-For": f"100.64.1.{i}"})
        tries.append(p.pair()[0])
    assert set(tries) == {404}
    late = Phone(client, qr, headers={"X-Forwarded-For": "100.64.2.1"})
    assert late.pair()[0] == 404, "the guesses used the minute up, even from many places"
    assert client.post("/pair", json={"code": "BBBB-BBBB", "name": "x"}).status_code == 429


def test_size_and_time_limits_before_and_after_the_handshake(server, phone, monkeypatch):
    client, _, _ = server
    from_ = {"X-Forwarded-For": "100.64.3.1"}
    assert client.post("/door/hello", content=b"\0" * (sync_door.HELLO_LEN - 1), headers=from_).status_code == 404
    assert client.post("/door/hello", content=b"\0" * (sync_door.HELLO_LEN + 1), headers=from_).status_code == 404
    carried = carried_door.CARRIED
    monkeypatch.setattr(sync_door, "HELLO_TIMEOUT_S", 0.05)

    async def slow():
        yield b"\0"
        await asyncio.sleep(30)

    async def never_read():
        raise AssertionError("a body was read for a session that is not open")
        yield b""

    started = time.monotonic()
    with pytest.raises(carried_door.Refused):
        asyncio.run(carried.hello(slow(), "100.64.3.2", "lan"))
    assert time.monotonic() - started < 5 and carried.pending == 0
    carried.pending = sync_door.MAX_PENDING
    with pytest.raises(carried_door.Refused) as full:
        asyncio.run(carried.hello(never_read(), "100.64.3.3", "lan"))
    assert full.value.status == 429
    carried.pending = 0
    with pytest.raises(carried_door.Refused):
        asyncio.run(carried.frames("f" * 32, never_read()))
    # Inside a session: a body over the door's limit, a frame header that announces too much, one request at a time.
    monkeypatch.setattr(sync_door, "MAX_REQUEST_BODY", 1000)
    phone.shake()
    assert phone.post(phone.seal("POST", "/capture/note", b"x" * 1001)).status_code == 404
    phone.shake()
    assert phone.post(struct.pack(">I", sync_door.MAX_FRAME * 2) + b"x").status_code == 404
    assert phone.session[0] not in carried.sessions
    phone.shake()
    carried.sessions[phone.session[0]].busy = True
    assert phone.post(b"").status_code == 409
    carried.sessions[phone.session[0]].busy = False
    carried.sessions[phone.session[0]].at -= sync_door.IDLE_S + 1
    assert phone.post(phone.seal("GET", "/capture/mine")).status_code == 404


def test_one_device_holds_only_so_many_sessions(phone):
    for _ in range(carried_door.MAX_PER_DEVICE * 2):
        phone.shake()
    assert len(carried_door.CARRIED.sessions) == carried_door.MAX_PER_DEVICE


def test_a_replayed_cut_or_changed_post_ends_the_session_and_does_nothing(server, phone):
    _, _, memory = server
    body, headers = json.dumps({"text": "Placeholder said once"}).encode(), {"Content-Type": "application/json"}
    phone.shake()
    raw = phone.seal("POST", "/capture/note", body, headers)
    assert phone.post(raw).status_code == 200
    assert phone.post(raw).status_code == 404 and phone.post(raw).status_code == 404
    phone.shake()
    raw = phone.seal("POST", "/capture/note", b'{"text": "Placeholder never said"}', headers)
    assert phone.post(raw[:-5]).status_code == 404
    phone.shake()
    raw = bytearray(phone.seal("POST", "/capture/note", b'{"text": "Placeholder never said"}', headers))
    raw[40] ^= 1
    assert phone.post(bytes(raw)).status_code == 404
    assert _notes(memory, "Placeholder said once") == 1 and _notes(memory, "Placeholder never said") == 0


def test_a_restart_of_the_home_costs_a_handshake_and_nothing_else(server, phone, monkeypatch):
    _, _, memory = server
    phone.shake()
    monkeypatch.setattr(carried_door, "CARRIED", None)
    assert phone.note("Placeholder after a restart", "k-9")[0] == 200
    assert _notes(memory, "Placeholder after a restart") == 1


def test_a_big_file_goes_through_whole(server, phone):
    _, _, memory = server
    data = b"A placeholder line.\n" * 400_000              # 8 MB: many frames
    edge = "synthetic-edge"
    body = (f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="placeholder.txt"\r\n'
            f"Content-Type: text/plain\r\n\r\n").encode() + data + f"\r\n--{edge}--\r\n".encode()
    status, _h, answer = phone.send("POST", "/capture/file", body, {
        "Content-Type": f"multipart/form-data; boundary={edge}", "Idempotency-Key": "file-1"})
    assert status == 200, (status, answer)


def test_the_home_still_asks_for_the_persons_face_id(server, phone):
    face = ec.generate_private_key(ec.SECP256R1())
    body, kind = b'{"engine": "nope"}', {"Content-Type": "application/json"}
    assert phone.send("POST", "/devices/me/presence-key", json.dumps({"jwk": device_proof.public_jwk(face)}).encode(),
                      kind)[0] == 200
    status, headers, _ = phone.send("PUT", "/sleep/engine", body, kind)
    assert (status, headers["cicada-presence-error"]) == (403, "missing")
    yes = device_proof.make_proof(face, "PUT", "https://home.example/sleep/engine", body=body)
    status, headers, _ = phone.send("PUT", "/sleep/engine", body, {**kind, device_proof.PRESENCE_HEADER: yes})
    assert status != 403 and "cicada-presence-error" not in headers


def test_a_removed_phone_is_told_so_and_nobody_else_is(server, phone):
    """What lets a phone delete what it keeps: the home it paired with says the person removed it."""
    client, master, _ = server
    plain, token = _pair(client, master, "Phone B")
    phone.shake()
    for device in (phone.device["id"], plain["id"]):
        assert client.delete(f"/devices/{device}", headers=_auth(master)).status_code < 300
    assert not carried_door.CARRIED.sessions, "its open session ended at once"
    phone.session = None
    for path in ("/capture/mine", "/sync/peer", "/healthz"):
        status, headers, body = phone.send("GET", path)
        assert status == 401 and headers["cicada-device"] == "removed" and b"bearer" in body, path
    got = client.get("/capture/mine", headers=_auth(token))
    assert got.status_code == 401 and got.headers["cicada-device"] == "removed"
    for other in (token[:-4] + "AAAA", "cic_dev_nope", "x", ""):
        got = client.get("/capture/mine", headers=_auth(other))
        assert got.status_code == 401 and "cicada-device" not in got.headers, other
    # Sixty days unused is not a removal: the phone keeps everything and pairs again.
    _, tired = _pair(client, master, "Phone C")
    with device_tokens.store()._db() as db:
        db.execute("UPDATE devices SET created_at='2026-01-01T00:00:00Z', last_used_at='2026-01-02T00:00:00Z' "
                   "WHERE name='Phone C'")
    got = client.get("/capture/mine", headers=_auth(tired))
    assert got.status_code == 401 and "cicada-device" not in got.headers


def test_a_phone_pairs_again_in_place(server):
    """What the told-once line offers: the phone keeps its key and what waits on it, and stays one device here."""
    client, master, _ = server
    key = PhoneKey()
    made = client.post("/pair", json={"code": _qr(client, master)["code"], "name": "Phone A", "kind": "capture"},
                       headers={"DPoP": key.proof("POST", "http://testserver/pair")})
    assert made.status_code == 201
    first, token = made.json()["device"], made.json()["token"]
    rows = lambda: [d for d in client.get("/devices", headers=_auth(master)).json()["devices"] if d["kind"] == "capture"]  # noqa: E731
    for _ in range(2):                           # from a token, then from a sealed pairing
        phone = Phone(client, _qr(client, master), key)
        status, body = phone.pair("Phone A again")
        assert status == 201 and body["device"]["id"] == first["id"] and body["device"]["name"] == "Phone A again"
        assert phone.note("Placeholder after pairing again", "again")[0] == 200
        assert len(rows()) == 1, "one phone, one row"
    # It never heard the answer (it crashed): what it held still opens the door it opened before.
    assert device_tokens.store().verify(token) is not None
    # Removed once, it is out by every way; paired again after that, it is a new device.
    assert client.delete(f"/devices/{first['id']}", headers=_auth(master)).status_code < 300
    phone.session = None
    assert phone.send("GET", "/capture/mine")[0] == 401 and device_tokens.store().verify(token) is None
    back = Phone(client, _qr(client, master), key)
    assert back.pair()[1]["device"]["id"] != first["id"] and back.note("Placeholder, back", "back")[0] == 200


def test_the_fingerprint_names_both_keys_and_stays(server):
    client, master, _ = server
    qr = _qr(client, master)
    pub, sign = carried_door.own_keys()
    xy = sync_door._b64d(sign["x"]) + sync_door._b64d(sign["y"])
    assert qr["home"] == sync_door._b64e(hashlib.sha256(b"cicada-home-key-v1\0" + pub + xy).digest())
    assert _qr(client, master)["home"] == qr["home"]
    assert "/door/hello" in auth._OPEN_PATHS and "/door/other" not in auth._OPEN_PATHS

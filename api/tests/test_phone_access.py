"""Ruling 111b (owner 2026-12-10): what a paired phone's access needs. A token not tied to the phone's key only sends;
letting an app in, starting a source's sign-in and changing the engine need the phone's Face ID key over that very
request; a phone unused for 60 days pairs again. Synthetic bank, keys made here in software, no network."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from test_capture_queue import _auth, _pair, server  # noqa: F401 (fixtures)

from api.services import auth, device_proof, device_tokens

BASE = "http://testserver"


def _key():
    return ec.generate_private_key(ec.SECP256R1())


def _enrol(client, token, key, status=200):
    got = client.post("/devices/me/presence-key", headers=_auth(token), json={"jwk": device_proof.public_jwk(key)})
    assert got.status_code == status, got.text
    return got.json()


def _put_engine(client, token, body=b'{"engine": "nope"}', *, key=None, said=None, path="/sleep/engine", **kw):
    headers = {**_auth(token), "Content-Type": "application/json"}
    if key is not None:
        headers[device_proof.PRESENCE_HEADER] = device_proof.make_proof(
            key, "PUT", f"{BASE}{path}", token=kw.pop("signed_for", token), body=said if said is not None else body, **kw)
    return client.put("/sleep/engine", headers=headers, content=body)


def _refused(got, reason):
    assert got.status_code == 403 and got.json()["detail"] == auth.PRESENCE_REFUSED, got.text
    assert got.headers["cicada-presence-error"] == reason


def test_a_token_not_tied_to_the_phones_key_only_sends_until_it_is(server):  # noqa: F811
    client, master, _ = server
    _, token = _pair(client, master, "Old phone")
    key = client.keys.pop(token)          # what an older phone holds: the token alone
    with device_tokens.store()._db() as db:
        db.execute("UPDATE devices SET key_thumbprint=NULL, key_bound_at=NULL")
    assert client.post("/capture/note", headers=_auth(token), json={"text": "A synthetic note."}).status_code < 300
    assert client.get("/capture/mine", headers=_auth(token)).status_code == 200
    for method, path in sorted(auth.CAPTURE_ROUTES - auth.UNBOUND_PHONE_ROUTES) + [
            ("GET", "/capture/pages/alpha-project"), ("POST", "/inbox/inbox-001/resolve"),
            ("POST", "/sources/connectors/notion-api/authorize")]:
        got = client.request(method, path, headers=_auth(token), json={})
        # the words every phone app already reads as "this Cicada can't do that yet"
        assert (got.status_code, got.json()["detail"]) == (403, "this device may only send captures"), (method, path)
    # It can't add a Face ID key either, and the app's own upgrade still works: then it has the whole list.
    assert client.post("/devices/me/presence-key", headers=_auth(token),
                       json={"jwk": device_proof.public_jwk(_key())}).status_code == 409
    client.keys[token] = key
    assert client.post("/devices/me/key", headers=_auth(token), json={}).json()["changed"] is True
    assert client.get("/capture/queue", headers=_auth(token)).status_code == 200


def test_the_guarded_routes_are_the_three_the_owner_named(server):  # noqa: F811
    guarded = {(m, p) for m, p in auth.CAPTURE_ROUTES if auth.presence_route(m, p)}
    assert guarded == auth.PRESENCE_ROUTES <= auth.CAPTURE_ROUTES
    assert auth.presence_route("POST", "/sources/connectors/notion-api/authorize")
    for method, path in (("POST", "/sources/connectors/notion-api/finish"), ("GET", "/sleep/engine"),
                         ("POST", "/sources/connectors/nope/authorize"), ("POST", "/capture/note")):
        assert not auth.presence_route(method, path)


def test_once_the_phone_has_a_face_id_key_the_home_checks_it_over_that_very_request(server):  # noqa: F811
    client, master, _ = server
    device, token = _pair(client, master, "Phone A")
    key, other = _key(), _key()
    before = _put_engine(client, token)
    assert before.status_code != 403       # an app from before the key: as it was, the route's own answer
    assert _enrol(client, token, key)["device"]["faceIdChecked"] is True
    _refused(_put_engine(client, token), "missing")
    _refused(_put_engine(client, token, key=other), "wrong_key")
    _refused(_put_engine(client, token, key=client.keys[token]), "wrong_key")   # the phone's everyday key is not a yes
    _refused(_put_engine(client, token, key=key, said=b'{"engine": "another"}'), "wrong_body")
    _refused(_put_engine(client, token, key=key, path="/sleep/schedule"), "wrong_request")
    _refused(_put_engine(client, token, key=key, signed_for="cic_dev_other"), "wrong_token")
    _refused(_put_engine(client, token, key=key, now=datetime.now().timestamp() - 3600), "stale")
    passed = _put_engine(client, token, key=key, jti="one-yes-once")
    assert passed.status_code == before.status_code and "cicada-presence-error" not in passed.headers
    _refused(_put_engine(client, token, key=key, jti="one-yes-once"), "replayed")
    # Every guarded route, and nothing else: reading the engine asks for no proof, nor does the Mac itself.
    for method, path in [*sorted(auth.PRESENCE_ROUTES), ("POST", "/sources/connectors/notion-api/authorize")]:
        _refused(client.request(method, path, headers=_auth(token), json={}), "missing")
    assert client.get("/sleep/engine", headers=_auth(token)).status_code == 200
    assert "cicada-presence-error" not in _put_engine(client, master).headers


def test_the_face_id_key_is_set_once_by_the_phone_itself(server):  # noqa: F811
    client, master, _ = server
    _, token = _pair(client, master, "Phone A")
    key = _key()
    assert _enrol(client, token, key)["changed"] is True
    assert _enrol(client, token, key)["changed"] is False
    _enrol(client, token, _key(), status=409)
    for jwk in ({}, {"kty": "EC", "crv": "P-256", "x": "AA", "y": "AA"}, {"kty": "RSA"},
                {**device_proof.public_jwk(_key()), "d": "AA"}, device_proof.public_jwk(client.keys[token])):
        assert client.post("/devices/me/presence-key", headers=_auth(token), json={"jwk": jwk}).status_code == 400, jwk
    assert client.post("/devices/me/presence-key", headers=_auth(master),
                       json={"jwk": device_proof.public_jwk(key)}).status_code == 400
    _, full = device_tokens.store().create("Laptop")
    assert client.post("/devices/me/presence-key", headers=_auth(full),
                       json={"jwk": device_proof.public_jwk(key)}).status_code == 409
    listed = json.dumps(client.get("/devices", headers=_auth(master)).json())
    assert device_proof.public_thumbprint(device_proof.public_jwk(key)) not in listed


@pytest.mark.parametrize("kind, days, used, status", [
    ("capture", 59, True, 200), ("capture", 61, True, 401), ("capture", 61, False, 401), ("full", 400, True, 200)])
def test_a_phone_unused_for_60_days_pairs_again_and_a_computer_never(server, kind, days, used, status):  # noqa: F811
    client, master, _ = server
    if kind == "capture":
        device, token = _pair(client, master, "Phone A")
    else:
        made, token = device_tokens.store().create("Laptop")
        device = {"id": made.id}
    then = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
    with device_tokens.store()._db() as db:
        db.execute("UPDATE devices SET created_at=?, last_used_at=? WHERE id=?",
                   (then, then if used else None, device["id"]))
    row = next(d for d in client.get("/devices", headers=_auth(master)).json()["devices"] if d["id"] == device["id"])
    assert row["lapsed"] is (status == 401)
    for _ in range(2):   # a refused try is not a use
        got = client.get("/capture/queue", headers=_auth(token))
        assert got.status_code == status
        if status == 401:
            assert got.json()["detail"] == auth.LAPSED_TEXT and re.search("60 days.*paired again", auth.LAPSED_TEXT)


#: Every way a phone's request reaches a route: its token over HTTPS, a relay frame, the sealed door's session.
WAYS = ("token", "relay", "door")


def _send(way, client, token, device_id, method, path, body, headers):
    """``(status, presence error, body)``; the two carriers run the request exactly as they do for a real frame."""
    import asyncio

    from api import main
    from api.services import sync_inprocess

    headers = {"Content-Type": "application/json", **headers}
    if way == "token":
        got = client.request(method, path, headers={**_auth(token), **headers}, content=body)
        return got.status_code, got.headers.get("cicada-presence-error"), got.text
    who = {"sender": "a-relay-key"} if way == "relay" else {"sender": None, "door_device": device_id}
    status, answered, raw, _file = asyncio.run(sync_inprocess.run_in_process(
        main.app, device_id=device_id, method=method, path=path, query="", headers=headers, body=body, **who))
    return status, answered.get("cicada-presence-error"), raw.decode()


@pytest.mark.parametrize("way", WAYS)
def test_no_way_in_skips_the_phones_face_id(server, way):  # noqa: F811
    """Found 2026-12-11: a request the relay or the door carried was never asked for the person's yes."""
    from api.services import sync_inprocess

    client, master, _ = server
    device, token = _pair(client, master, "Phone A")
    face, body = _key(), b'{"engine": "nope"}'
    guarded = sorted(auth.PRESENCE_ROUTES) + [("POST", "/sources/connectors/notion-api/authorize")]
    before = _send(way, client, token, device["id"], "PUT", "/sleep/engine", body, {})
    assert before[1] is None, "a phone with no Face ID key yet stays as it was"
    _enrol(client, token, face)

    def proof(method, path, **kw):
        kw.setdefault("token", token if way == "token" else None)
        kw.setdefault("body", body)
        return {device_proof.PRESENCE_HEADER: device_proof.make_proof(face, method, f"{BASE}{path}", **kw)}

    for method, path in guarded:
        if way != "token" and sync_inprocess.denied(path):
            assert _send(way, client, token, device["id"], method, path, body, {})[0] == 403, path
            continue
        status, why, text = _send(way, client, token, device["id"], method, path, body, {})
        assert (status, why) == (403, "missing") and auth.PRESENCE_REFUSED in text, (way, method, path)
    for why, headers in (("wrong_body", proof("PUT", "/sleep/engine", body=b'{"engine": "other"}')),
                         ("wrong_request", proof("POST", "/sources/github/connect")),
                         ("wrong_key", {device_proof.PRESENCE_HEADER: device_proof.make_proof(
                             client.keys[token], "PUT", f"{BASE}/sleep/engine", token=token, body=body)})):
        assert _send(way, client, token, device["id"], "PUT", "/sleep/engine", body, headers)[:2] == (403, why)
    yes = proof("PUT", "/sleep/engine")
    passed = _send(way, client, token, device["id"], "PUT", "/sleep/engine", body, yes)
    assert passed[:2] == before[:2], "with the person's yes the route answers as it did"
    assert _send(way, client, token, device["id"], "PUT", "/sleep/engine", body, yes)[:2] == (403, "replayed")


def test_every_way_in_that_names_a_device_checks_for_the_person():
    """A new carrier must come through the same check: each place that puts a device on the request asks first."""
    import inspect

    source = inspect.getsource(auth)
    binds = [m.start() for m in re.finditer(r"request\.state\.device = device\b", source)]
    assert len(binds) == 2
    for at in binds:
        assert "await check_presence(device," in source[at - 200:at]

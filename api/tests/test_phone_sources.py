"""Phone parity slice 7 (ruling 104, DECISION 5, amending rulings 95 and 32 for sources): Settings → Sources from a
paired phone. The phone lists the sources, starts a sign-in, and hands back the `code` and `state` its own loopback
caught; this backend exchanges them with the verifier (and, for Google, the client secret) it never sent anywhere. A
state the phone started is that phone's alone: the GET callback refuses it, `finish` takes it once, only from that
phone, inside its time, and refuses every state the Mac started. GitHub connects by its device code. Every other
sources route stays the Mac's (a walk of both routers holds it). Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import asyncio
import os
from urllib.parse import parse_qs, urlparse

import pytest
from loguru import logger

from test_capture_queue import _auth, _pair, server  # noqa: F401 (fixtures)
from test_gmail import CLIENT_JSON, FakeGoogle
from test_granola import FakeAuth

from api.routers import connectors as connectors_router
from api.routers import github_repos as github_router
from api.services import auth, device_tokens, sync_state
from api.services.connectors import google_auth, granola_mcp

#: Exactly what the phone reaches on the two sources routers (ruling 104). `{connector_id}` stands for a registry id.
PHONE = {("GET", "/sources/connectors"),
         ("POST", "/sources/connectors/{connector_id}/authorize"), ("POST", "/sources/connectors/{connector_id}/finish"),
         ("GET", "/sources/connectors/{connector_id}/containers"), ("PUT", "/sources/connectors/{connector_id}/scope"),
         ("GET", "/sources/github/connect"), ("POST", "/sources/github/connect"), ("DELETE", "/sources/github/connect"),
         ("POST", "/sources/github/connect/poll"), ("POST", "/sources/github/connect/installation")}
#: Open to anyone (no bearer): the browser's return on the Mac, nonce-gated. A phone's state is refused there (below).
OPEN = {("GET", "/sources/connectors/{connector_id}/callback")}
GRANOLA, GMAIL = "granola-api", "gmail-api"


@pytest.fixture
def phone(server, monkeypatch):
    client, master, memory = server
    for name in (*granola_mcp.SECRET_NAMES, *google_auth.SECRET_NAMES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(connectors_router, "_pending_states", {})
    monkeypatch.setattr(connectors_router, "_phone_states", {})
    monkeypatch.setattr(connectors_router, "_phone_authorizes", {})
    monkeypatch.setattr(connectors_router, "_read_now", lambda adapter, memory_path: None)   # no first read here
    monkeypatch.setattr(granola_mcp, "TRANSPORT", FakeAuth())
    device, token = _pair(client, master, "Phone A")
    yield client, master, memory, device, token
    for name in (*granola_mcp.SECRET_NAMES, *google_auth.SECRET_NAMES):
        os.environ.pop(name, None)


def _routes():
    for router in (connectors_router.router, github_router.router):
        for route in router.routes:
            if not (route.path.startswith("/sources/connectors") or route.path.startswith("/sources/github")):
                continue
            for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
                yield method, route.path


def _concrete(path: str, cid: str = GRANOLA) -> str:
    return path.replace("{connector_id}", cid)


def _start(client, token, cid=GRANOLA):
    got = client.post(f"/sources/connectors/{cid}/authorize", headers=_auth(token))
    assert got.status_code == 200, got.text
    return got.json()


def test_the_phone_reaches_exactly_its_sources_routes_and_no_other():
    seen = set(_routes())
    assert PHONE | OPEN <= seen, (PHONE | OPEN) - seen
    for method, path in seen:
        assert auth.capture_route(method, _concrete(path)) == ((method, path) in PHONE), (method, path)
    # Exact ids only: an id outside the registry, a longer path, another action or a prefix never matches.
    for method, path in (("POST", "/sources/connectors/nope/authorize"), ("POST", "/sources/connectors/granola-api/x"),
                         ("POST", "/sources/connectors/granola-api/authorize/x"), ("POST", "/sources/connectors//finish"),
                         ("GET", "/sources/connectors/granola-api/authorize"), ("GET", "/sources/connectors/granola-api/scope"),
                         ("DELETE", "/sources/connectors/granola-api/credentials"),
                         ("POST", "/sources/connectors/granola-api/sync"), ("GET", "/sources/github/repos")):
        assert not auth.capture_route(method, path), (method, path)


def test_over_http_the_phone_is_refused_every_other_sources_route(phone):
    client, _, _, _, token = phone
    for method, path in set(_routes()) - PHONE - OPEN:
        got = client.request(method, _concrete(path), headers=_auth(token), json={})
        assert got.status_code == 403, (method, path, got.status_code)
    rows = client.get("/sources/connectors", headers=_auth(token))
    assert rows.status_code == 200 and {r["id"] for r in rows.json()["connectors"]} >= {GRANOLA, GMAIL}


def test_a_hosted_source_connects_from_the_phone_through_finish_and_is_stamped_as_the_phones(phone):
    client, _, memory, device, token = phone
    started = _start(client, token)
    redirect = started["redirect"]
    assert urlparse(redirect).hostname == "127.0.0.1" and redirect.endswith("/sources/connectors/granola-api/callback")
    q = {k: v[0] for k, v in parse_qs(urlparse(started["authorizeUrl"]).query).items()}
    assert q["redirect_uri"] == redirect and q["state"] == started["state"]   # the vendor sees the Mac's own address
    got = client.post("/sources/connectors/granola-api/finish", headers=_auth(token),
                      json={"state": started["state"], "code": "code-from-the-phone"})
    assert got.status_code == 200 and got.json()["connected"] is True
    entry = sync_state.read_sync_state(memory)[GRANOLA]
    assert entry["connected_via"] == "phone" and entry["connected_device"] == device["id"]
    # Single use: the same state again is refused, in the same words as any unknown state.
    again = client.post("/sources/connectors/granola-api/finish", headers=_auth(token),
                        json={"state": started["state"], "code": "code-from-the-phone"})
    assert again.status_code == 400 and again.json()["detail"] == "Invalid or expired sign-in state"


def test_a_google_source_needs_its_client_file_on_the_mac_then_connects_from_the_phone(phone, monkeypatch):
    client, master, memory, _, token = phone
    fake = FakeGoogle()
    monkeypatch.setattr(google_auth, "TRANSPORT", fake)
    refused = client.post(f"/sources/connectors/{GMAIL}/authorize", headers=_auth(token))
    assert refused.status_code == 409 and refused.json()["detail"] == "Set up Gmail on the Mac first."
    # The client file is a Mac act (secrets.env): the phone is refused it.
    assert client.post(f"/sources/connectors/{GMAIL}/client", headers=_auth(token), content=CLIENT_JSON).status_code == 403
    assert client.post(f"/sources/connectors/{GMAIL}/client", headers=_auth(master), content=CLIENT_JSON).status_code == 200
    started = _start(client, token, GMAIL)
    q = {k: v[0] for k, v in parse_qs(urlparse(started["authorizeUrl"]).query).items()}
    assert q["redirect_uri"] == started["redirect"] and q["code_challenge_method"] == "S256"
    got = client.post(f"/sources/connectors/{GMAIL}/finish", headers=_auth(token),
                      json={"state": started["state"], "code": "google-code"})
    assert got.status_code == 200 and got.json()["connected"] is True
    exchange = next(c for c in fake.calls if c[1] == google_auth.TOKEN_URL)
    assert exchange[2]["code"] == "google-code" and exchange[2]["code_verifier"]          # the Mac's own verifier
    assert exchange[2]["redirect_uri"] == started["redirect"]
    assert "google-code" not in got.text and "GOCSPX" not in got.text
    assert sync_state.read_sync_state(memory)[GMAIL]["connected_via"] == "phone"


def test_a_phones_state_is_refused_by_the_macs_callback_and_by_any_other_device(phone):
    client, master, _, _, token = phone
    started = _start(client, token)
    state = started["state"]
    # The Mac's loopback (open, nonce-gated) never finishes a phone's sign-in, and does not spend its state.
    cb = client.get(f"/sources/connectors/{GRANOLA}/callback", params={"state": state, "code": "c"})
    assert cb.status_code == 400
    # Another phone, a full device and the master token are each refused, and none spends it either.
    _, other = _pair(client, master, "Phone B")
    _, full = device_tokens.store().create("Laptop")
    assert client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(other),
                       json={"state": state, "code": "c"}).status_code == 400
    assert client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(full),
                       json={"state": state, "code": "c"}).status_code == 400
    assert client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(master),
                       json={"state": state, "code": "c"}).status_code == 400
    # A state is the connector's own: the same state on another connector is unknown.
    assert client.post(f"/sources/connectors/notion-api/finish", headers=_auth(token),
                       json={"state": state, "code": "c"}).status_code == 400
    ok = client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(token), json={"state": state, "code": "c"})
    assert ok.status_code == 200


def test_a_state_the_mac_started_is_refused_by_finish_and_still_finishes_on_the_mac(phone):
    client, master, memory, _, token = phone
    started = client.post(f"/sources/connectors/{GRANOLA}/authorize", headers=_auth(master)).json()
    got = client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(token),
                      json={"state": started["state"], "code": "c"})
    assert got.status_code == 400
    cb = client.get(f"/sources/connectors/{GRANOLA}/callback", params={"state": started["state"], "code": "c"})
    assert cb.status_code == 200 and "connected" in cb.text
    assert "connected_via" not in sync_state.read_sync_state(memory)[GRANOLA]


def test_an_expired_state_and_a_cancelled_sign_in_are_refused_in_words(phone, monkeypatch):
    client, _, _, _, token = phone
    started = _start(client, token)
    key = (GRANOLA, started["state"])
    connectors_router._pending_states[key] = 1.0                       # long past
    got = client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(token),
                      json={"state": started["state"], "code": "c"})
    assert got.status_code == 400 and got.json()["detail"] == "Invalid or expired sign-in state"
    second = _start(client, token)
    denied = client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(token),
                         json={"state": second["state"], "error": "access_denied"})
    assert denied.status_code == 400 and denied.json()["detail"] == "Granola did not finish the sign-in. Try again."
    # The state was spent by the refusal: it cannot be finished afterwards.
    assert client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(token),
                       json={"state": second["state"], "code": "c"}).status_code == 400


def test_a_refusal_never_echoes_the_code_and_the_code_is_never_logged(phone):
    client, _, _, _, token = phone
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(str(m)), level="DEBUG")
    try:
        secret = "CODE-0123456789-PLACEHOLDER"
        for body in ({"state": "nope", "code": secret}, {"state": 5, "code": secret}, {"code": secret},
                     [secret], {"state": "x" * 500, "code": secret}):
            got = client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(token), json=body)
            assert got.status_code in (400, 422) and secret not in got.text, body
        bad = client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(token), content=b"{" + secret.encode())
        assert bad.status_code == 422 and secret not in bad.text
        started = _start(client, token)
        assert client.post(f"/sources/connectors/{GRANOLA}/finish", headers=_auth(token),
                           json={"state": started["state"], "code": secret}).status_code == 200
    finally:
        logger.remove(sink)
    assert not any(secret in line for line in lines)


def test_a_phone_may_start_only_a_few_sign_ins_a_minute(phone):
    client, _, _, _, token = phone
    for _ in range(connectors_router._PHONE_AUTHORIZE_PER_MINUTE):
        _start(client, token)
    got = client.post(f"/sources/connectors/{GRANOLA}/authorize", headers=_auth(token))
    assert got.status_code == 429
    # The Mac is not limited by the phone's count.
    assert client.post(f"/sources/connectors/{GRANOLA}/authorize", headers=_auth(phone[1])).status_code == 200


def test_a_source_that_needs_the_mac_first_says_so_to_the_phone(phone):
    client, _, _, _, token = phone
    for cid, label in (("pinterest", "Pinterest"), ("reddit", "Reddit"), ("x", "X (Twitter)")):
        got = client.post(f"/sources/connectors/{cid}/authorize", headers=_auth(token))
        assert got.status_code == 409 and got.json()["detail"] == f"Set up {label} on the Mac first.", cid


def test_github_connects_from_the_phone_by_its_code_and_is_stamped(phone, monkeypatch):
    client, _, memory, device, token = phone
    from api.services.connectors import github_auth

    async def start():
        return {"user_code": "ABCD-1234", "verification_uri": "https://github.com/login/device",
                "expires_at": 1, "interval": 5}

    async def poll():
        return {"state": "connected"}

    async def no_check():
        return None

    monkeypatch.setattr(github_auth, "start", start)
    monkeypatch.setattr(github_auth, "poll", poll)
    monkeypatch.setattr(github_router, "_check_installation", no_check)
    monkeypatch.setattr(github_router, "start_first_sync", lambda memory_path: False)
    got = client.post("/sources/github/connect", headers=_auth(token))
    assert got.status_code == 200 and got.json()["userCode"] == "ABCD-1234"
    assert "device_code" not in got.text and "deviceCode" not in got.text
    polled = client.post("/sources/github/connect/poll", headers=_auth(token))
    assert polled.status_code == 200 and polled.json()["state"] == "connected"
    entry = sync_state.read_sync_state(memory)["github"]
    assert entry["connected_via"] == "phone" and entry["connected_device"] == device["id"]
    assert client.delete("/sources/github/connect", headers=_auth(token)).status_code == 200

"""Phone parity slice 6 (ruling 103, amending ruling 32, on ruling 102's list): Settings → Devices → Connected apps
from a paired phone. The phone reads the connector state and the list, approves a sign-in by the code the person typed,
denies the one it matched and removes a connected app; every other `/remote` route stays the Mac's (a walk of the
router holds it), and a full device is held to the master-only line as before. A whole sign-in runs in process: an app
registers (DCR) and starts PKCE on the listener, the phone approves the code its page shows, the app collects its code,
trades it for a token and calls `/mcp`. Wrong codes are limited per phone, and a spent phone is not answered about a
code at all. Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import re
import secrets
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

from test_capture_queue import _auth, _pair, server  # noqa: F401 (fixtures)

from api.remote import app as remote_app
from api.remote import oauth, store
from api.remote.runtime import RemoteRuntime
from api.routers import remote as remote_router
from api.services import auth, device_tokens

BASE = "https://cicada.example.ts.net"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
               "Mcp-Protocol-Version": "2025-11-25"}
FORM = {"Content-Type": "application/x-www-form-urlencoded"}

#: Exactly what the phone reaches under `/remote` (ruling 103). `{id}` and `{ref}` stand for a real id and ref.
PHONE = {("GET", "/remote/status"), ("GET", "/remote/connectors"), ("POST", "/remote/oauth/match"),
         ("POST", "/remote/oauth/approve"), ("DELETE", "/remote/connectors/{connector_id}"),
         ("POST", "/remote/oauth/requests/{ref}/deny")}
SAMPLE = {"{connector_id}": "abcd1234", "{ref}": "rq_0123456789abcdef"}


@pytest.fixture
def phone(server, monkeypatch):
    client, master, memory = server
    monkeypatch.setattr(remote_router, "_PHONE_WRONG_CODES", {})
    monkeypatch.setattr(remote_router, "_WRONG_CODES", oauth.Bucket(10, 10))
    device, token = _pair(client, master, "Phone A")
    return client, master, device, token


def _routes():
    for route in remote_router.router.routes:
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            yield method, route.path


def _concrete(path: str) -> str:
    for k, v in SAMPLE.items():
        path = path.replace(k, v)
    return path


def test_the_phone_reaches_exactly_its_remote_routes_and_no_other():
    seen = set(_routes())
    assert PHONE <= seen, PHONE - seen   # the router still has every route the phone's list names
    for method, path in seen:
        concrete = _concrete(path)
        assert auth.capture_route(method, concrete) == ((method, path) in PHONE), (method, path)
        writes = auth.phone_remote_write(method, concrete)
        assert writes == ((method, path) in PHONE and method == "POST"), (method, path)
    # Patterns are anchored: a longer path, another id shape or a deny-all never matches.
    for method, path in (("DELETE", "/remote/connectors/abcd1234/x"), ("DELETE", "/remote/connectors/ABCD1234"),
                         ("POST", "/remote/oauth/requests/deny-all"), ("POST", "/remote/oauth/requests/rq_x/deny"),
                         ("POST", "/remote/connectors/abcd1234/rotate"), ("POST", "/remote/connectors"),
                         ("PATCH", "/remote/connectors/abcd1234"), ("POST", "/remote/funnel"), ("PUT", "/remote/settings"), ("GET", "/remote/oauth/requests")):
        assert not auth.capture_route(method, path), (method, path)


def test_over_http_the_phone_is_refused_every_other_remote_route_and_a_full_device_still_cannot_approve(phone):
    client, _, _, token = phone
    for method, path in set(_routes()) - PHONE:
        got = client.request(method, _concrete(path), headers=_auth(token), json={})
        assert got.status_code == 403, (method, path, got.status_code)
    _, full = device_tokens.store().create("Laptop")
    for path in ("/remote/oauth/match", "/remote/oauth/approve", "/remote/oauth/requests/rq_0123456789abcdef/deny"):
        got = client.post(path, headers=_auth(full), json={"userCode": "ABCD-EFGH", "scopes": ["search"]})
        assert got.status_code == 403 and "own token" in got.json()["detail"], path
    assert client.get("/remote/status", headers=_auth(token)).status_code == 200
    assert client.get("/remote/connectors", headers=_auth(token)).json() == []
    assert client.get("/remote/status").status_code == 401


def _listener():
    db = store.ConnectorStore()
    server = oauth.OAuthServer(db.path, connectors=db)
    runtime = RemoteRuntime(post=lambda p, d: {"status": "resolved"}, sleep_running=lambda: False)
    return TestClient(remote_app.build_app(db, runtime=runtime, oauth=server), base_url=BASE, follow_redirects=False)


def _start(app):
    """What the app does before the person sees a code: register, then send their browser to authorize."""
    reg = app.post("/register", json={"redirect_uris": [CALLBACK], "token_endpoint_auth_method": "none",
                                      "client_name": "Claude", "grant_types": ["authorization_code", "refresh_token"]})
    assert reg.status_code == 201, reg.text
    client_id = reg.json()["client_id"]
    verifier = secrets.token_urlsafe(48)
    page = app.get("/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": CALLBACK,
        "code_challenge": oauth.pkce_challenge(verifier), "code_challenge_method": "S256", "state": "st-1",
        "resource": f"{BASE}/mcp", "scope": "search read record offline_access"})
    assert page.status_code == 200
    code = re.search(r'<div class="code">([A-Z0-9]{4}-[A-Z0-9]{4})</div>', page.text).group(1)
    handle = re.search(r"url=/authorize/wait\?r=([A-Za-z0-9_-]+)", page.text).group(1)
    return client_id, verifier, code, handle


def test_a_sign_in_approved_on_the_phone_reaches_mcp_and_says_it_was_the_phone(phone):
    client, master, device, token = phone
    with _listener() as app:
        client_id, verifier, code, handle = _start(app)
        # The person types the code (as they would, with a space and lower case); the phone shows the match first.
        matched = client.post("/remote/oauth/match", headers=_auth(token), json={"userCode": code.lower().replace("-", " ")})
        assert matched.status_code == 200, matched.text
        assert matched.json()["redirectHost"] == "claude.ai" and "userCode" not in matched.json()
        made = client.post("/remote/oauth/approve", headers=_auth(token),
                           json={"userCode": code, "scopes": ["search", "read"], "expiresInDays": 7})
        assert made.status_code == 200, made.text
        connector = made.json()
        assert connector["approvedVia"] == "phone" and connector["approvedDevice"] == device["id"]
        back = app.get("/authorize/wait", params={"r": handle})
        assert back.status_code == 302
        got = parse_qs(urlparse(back.headers["location"]).query)
        tokens = app.post("/token", headers=FORM, data={
            "grant_type": "authorization_code", "code": got["code"][0], "redirect_uri": CALLBACK,
            "client_id": client_id, "code_verifier": verifier, "resource": f"{BASE}/mcp"}).json()
        listed = app.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                          headers={**MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"})
        assert listed.status_code == 200 and listed.json()["result"]["tools"]
        # The Mac sees the same row, saying the phone approved it.
        rows = client.get("/remote/connectors", headers=_auth(master)).json()
        assert [(r["id"], r["approvedVia"], r["approvedDevice"]) for r in rows] == [
            (connector["id"], "phone", device["id"])]

        # Remove from the phone: the app's token stops at once.
        gone = client.delete(f"/remote/connectors/{connector['id']}", headers=_auth(token))
        assert gone.status_code == 200 and gone.json()["state"] == "revoked"
        again = app.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                         headers={**MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"})
        assert again.status_code == 401


def test_the_macs_own_approval_names_no_phone(phone):
    client, master, _, _ = phone
    with _listener() as app:
        _, _, code, _ = _start(app)
        made = client.post("/remote/oauth/approve", headers=_auth(master), json={"userCode": code, "scopes": ["search"]})
    assert made.status_code == 200 and made.json()["approvedVia"] is None and made.json()["approvedDevice"] is None


def test_a_denial_from_the_phone_goes_back_to_the_app_as_access_denied(phone):
    client, _, _, token = phone
    with _listener() as app:
        _, _, code, handle = _start(app)
        ref = client.post("/remote/oauth/match", headers=_auth(token), json={"userCode": code}).json()["ref"]
        assert client.post(f"/remote/oauth/requests/{ref}/deny", headers=_auth(token)).json() == {"status": "denied"}
        back = app.get("/authorize/wait", params={"r": handle})
        assert back.status_code == 302 and "error=access_denied" in back.headers["location"]
        assert client.post("/remote/oauth/approve", headers=_auth(token),
                           json={"userCode": code, "scopes": ["search"]}).status_code == 404


def test_wrong_codes_are_limited_per_phone_and_a_spent_phone_learns_nothing_about_the_right_one(phone):
    client, master, _, token = phone
    with _listener() as app:
        _, _, code, _ = _start(app)
        for _ in range(10):
            assert client.post("/remote/oauth/match", headers=_auth(token),
                               json={"userCode": "ZZZZ-ZZZZ"}).status_code == 404
        assert client.post("/remote/oauth/match", headers=_auth(token), json={"userCode": "ZZZZ-ZZZZ"}).status_code == 429
        # Spent: the right code is not even looked at, and approving is refused the same way.
        assert client.post("/remote/oauth/match", headers=_auth(token), json={"userCode": code}).status_code == 429
        assert client.post("/remote/oauth/approve", headers=_auth(token),
                           json={"userCode": code, "scopes": ["search"]}).status_code == 429
        # The Mac's own typing is not locked out by the phone's guesses.
        assert client.post("/remote/oauth/match", headers=_auth(master), json={"userCode": code}).status_code == 200


def test_a_phone_cannot_remove_an_agent_token_it_was_never_shown(phone):
    client, master, _, token = phone
    agent, _ = store.ConnectorStore().create(app="other", label="Build agent", scopes=["search"], expires_in_days=30,
                                             auth="api")
    assert client.delete(f"/remote/connectors/{agent.id}", headers=_auth(token)).status_code == 404
    assert store.ConnectorStore().get(agent.id).state() == "active"
    assert client.delete(f"/remote/connectors/{agent.id}", headers=_auth(master)).status_code == 200


def test_a_store_from_before_gains_the_column_and_its_rows_name_no_phone(tmp_path):
    import sqlite3

    path = tmp_path / "connectors.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE connectors (id TEXT PRIMARY KEY, label TEXT NOT NULL, app TEXT NOT NULL, "
                   "scopes TEXT NOT NULL, token_hash TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT, "
                   "revoked_at TEXT, last_used_at TEXT, last_client TEXT, use_count INTEGER NOT NULL DEFAULT 0, "
                   "auth TEXT NOT NULL DEFAULT 'link')")
        db.execute("INSERT INTO connectors (id, label, app, scopes, token_hash, created_at, auth) VALUES "
                   "('old00001', 'Claude', 'claude', 'search', 'oauth:x', '2026-11-01T00:00:00+00:00', 'oauth')")
    rows = store.ConnectorStore(path).list()
    assert [(r.id, r.approved_device) for r in rows] == [("old00001", None)]


def _approved(app, client, bearer, label):
    """An app signed in and approved with ``bearer``: its connector's id and the access token it holds."""
    client_id, verifier, code, handle = _start(app)
    made = client.post("/remote/oauth/approve", headers=_auth(bearer),
                       json={"userCode": code, "scopes": ["search"], "label": label})
    assert made.status_code == 200, made.text
    back = app.get("/authorize/wait", params={"r": handle}).headers["location"]
    grant = app.post("/token", data={
        "grant_type": "authorization_code", "code": re.search(r"[?&]code=([^&]+)", back).group(1),
        "redirect_uri": CALLBACK, "client_id": client_id, "code_verifier": verifier, "resource": f"{BASE}/mcp"})
    assert grant.status_code == 200, grant.text
    return made.json(), grant.json()["access_token"]


def _opens(app, access):
    return app.post("/mcp", headers={**_auth(access), "Accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 200


def test_removing_a_phone_ends_the_apps_it_approved_and_no_other(phone):
    """Found 2026-12-10: a lost phone was removed and the app it had let in kept reading the memory."""
    client, master, device, token = phone
    _, other_token = _pair(client, master, "Phone B")
    with _listener() as app:
        lost, lost_access = _approved(app, client, token, "From the phone")
        kept = [_approved(app, client, bearer, "Kept") for bearer in (master, other_token)]
        assert _opens(app, lost_access)
        gone = client.delete(f"/devices/{device['id']}", headers=_auth(master))
        assert gone.status_code == 200
        assert gone.json()["endedApps"] == [lost["label"]] and lost["label"] in gone.json()["text"]
        assert not _opens(app, lost_access)
        assert all(_opens(app, access) for _, access in kept)
        assert store.ConnectorStore().get(lost["id"]).state() == "revoked"
        # Asked again it finds nothing left to end.
        assert client.delete(f"/devices/{device['id']}", headers=_auth(master)).json()["endedApps"] == []

"""Muse (Meta's agent app, owner 2026-12-09) on the remote connector's own door: a Muse-shaped client (streamable HTTP,
OAuth 2.1 by dynamic registration and PKCE, a bearer on every call) signs in, the person names it Muse when they type its
code, and it gets the scopes they chose: read-only by default, its saves marked ``muse`` and never the person's words.
Muse publishes no redirect URI and no identity, so the callback below is made up; the registration is never trusted."""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

from api.remote import catalog, oauth
from api.services import markdown_parser
from test_remote_oauth import (BASE, FORM, H, _authorize, _code, _handle, _pkce, _tools,  # noqa: F401
                               world)

MUSE_CB = "https://muse-callback.example/connectors/oauth/callback"
READ_ONLY = ["search", "read", "ask"]


def _muse_sign_in(world, c, *, scopes, app="muse"):
    """Register as a client that claims nothing, sign in, the person approves by the code, collect the tokens."""
    _, server, _, _, _ = world
    reg = c.post("/register", json={"redirect_uris": [MUSE_CB], "token_endpoint_auth_method": "none",
                                    "client_name": "Muse", "grant_types": ["authorization_code", "refresh_token"]})
    assert reg.status_code == 201, reg.text
    client = reg.json()
    verifier, challenge = _pkce()
    page = _authorize(c, client["client_id"], challenge, redirect=MUSE_CB, state="muse-1", scope="search read ask")
    assert page.status_code == 200
    connector = server.approve(_code(page), scopes=scopes, expires_in_days=30, app=app)
    back = c.get("/authorize/wait", params={"r": _handle(page)})
    query = parse_qs(urlparse(back.headers["location"]).query)
    assert back.headers["location"].startswith(MUSE_CB) and query["state"] == ["muse-1"]
    tokens = c.post("/token", headers=FORM, data={
        "grant_type": "authorization_code", "code": query["code"][0], "redirect_uri": MUSE_CB,
        "client_id": client["client_id"], "code_verifier": verifier, "resource": f"{BASE}/mcp"}).json()
    return connector, tokens


def _rpc(c, token, method, params=None, id_=1):
    return c.post("/mcp", json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}},
                  headers={**H, "Authorization": f"Bearer {token}"})


def test_discovery_gives_a_muse_shaped_client_everything_it_needs(world):
    with TestClient(__import__("api.remote.app", fromlist=["build_app"]).build_app(
            world[0], runtime=world[2], oauth=world[1]), base_url=BASE, follow_redirects=False) as c:
        challenged = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, headers=H)
        assert challenged.status_code == 401 and "resource_metadata" in challenged.headers["www-authenticate"]
        prm = c.get("/.well-known/oauth-protected-resource").json()
        meta = c.get("/.well-known/oauth-authorization-server").json()
    assert prm["authorization_servers"] == [BASE] and prm["bearer_methods_supported"] == ["header"]
    assert meta["registration_endpoint"] == f"{BASE}/register"
    assert meta["code_challenge_methods_supported"] == ["S256"] and "none" in meta["token_endpoint_auth_methods_supported"]


def test_muse_signs_in_read_only_and_the_person_names_it(world):
    db, _, _, _, _ = world
    from api.tests.test_remote_oauth import _client
    with _client(world) as c:
        connector, tokens = _muse_sign_in(world, c, scopes=READ_ONLY)
        init = _rpc(c, tokens["access_token"], "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                                                 "clientInfo": {"name": "muse", "version": "1"}})
        names = [t["name"] for t in _rpc(c, tokens["access_token"], "tools/list").json()["result"]["tools"]]
        save = _rpc(c, tokens["access_token"], "tools/call",
                    {"name": "cicada_save_episode", "arguments": {"content": "Muse says hello"}}, id_=3)
    assert init.status_code == 200 and sorted(tokens["scope"].split()) == sorted(READ_ONLY)
    row = db.get(connector.id)
    assert (row.app, row.label, row.auth, row.harness) == ("muse", "Muse", "oauth", "muse")
    assert "cicada_recall" in names and "cicada_ask" in names and "cicada_recall_detail" in names
    # Read-only: nothing that writes is offered, and a call to one is refused.
    assert not {n for n in names if n in catalog.tool_names_for({"record"}) - catalog.tool_names_for(READ_ONLY)}
    assert save.json()["result"]["isError"] is True


def test_a_muse_save_is_marked_muse_never_the_persons_own_words(world, tmp_path):
    db, _, _, _, _ = world
    from api.tests.test_remote_oauth import _client
    with _client(world) as c:
        connector, tokens = _muse_sign_in(world, c, scopes=["search", "read", "record"])
        auth = tokens["access_token"]
        hand = _rpc(c, auth, "tools/call", {"name": "cicada_handshake", "arguments": {}}, id_=2).json()
        handle = re.search(r"`(rc_[a-z0-9]{8}_\d{4}-\d{2}-\d{2}_[0-9a-f]{8})`", json.dumps(hand)).group(1)
        saved = _rpc(c, auth, "tools/call", {"name": "cicada_save_episode", "arguments": {
            "content": "Muse booked the dentist for Tuesday", "title": "dentist", "conversation": handle}}, id_=3)
    text = saved.json()["result"]["content"][0]["text"]
    assert "Episode saved as " in text
    ep = text.split("Episode saved as ", 1)[1].split()[0].rstrip(".")
    from api import config
    fm = markdown_parser.parse(config.get_settings().memory_path / "episodes" / f"{ep}.md").frontmatter
    assert (fm["source"], fm["harness"], fm["connector"]) == ("mcp-remote", "muse", connector.id)


def test_a_muse_name_is_the_persons_to_give_and_only_to_an_unverified_client(world):
    _, server, _, _, docs = world
    from api.tests.test_remote_oauth import _client
    with _client(world) as c:
        reg = c.post("/register", json={"redirect_uris": [MUSE_CB], "token_endpoint_auth_method": "none"}).json()
        _, challenge = _pkce()
        page = _authorize(c, reg["client_id"], challenge, redirect=MUSE_CB)
        # Left unnamed, a registered client is still "Unverified app", never Muse by its own say-so.
        plain = server.approve(_code(page), scopes=["search"], expires_in_days=7)
    assert (plain.app, plain.label) == ("other", "Unverified app")
    with pytest.raises(ValueError):
        with _client(world) as c:
            reg = c.post("/register", json={"redirect_uris": [MUSE_CB], "token_endpoint_auth_method": "none"}).json()
            page = _authorize(c, reg["client_id"], _pkce()[1], redirect=MUSE_CB)
            server.approve(_code(page), scopes=["search"], expires_in_days=7, app="muse-fake")


def test_the_link_connector_works_for_a_muse_that_cannot_sign_in(world):
    db, _, _, _, _ = world
    from api.tests.test_remote_oauth import _client
    connector, token = db.create(app="muse", label="Muse", scopes=READ_ONLY, expires_in_days=30)
    assert (connector.harness, connector.auth) == ("muse", "link")
    with _client(world) as c:
        listed = c.post(f"/c/{token}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, headers=H)
        bearer = _tools(c, token)
    assert listed.status_code == 200 and bearer.status_code == 200
    assert "cicada_ask" in [t["name"] for t in listed.json()["result"]["tools"]]


def test_muse_given_reminders_reads_todays_list_and_nothing_more_is_added(world, monkeypatch):
    """G272 (ruling 108): Muse's read-only start includes today's reminders, the person's own asks, beside its own memory."""
    from datetime import UTC, datetime, timedelta

    from api import config
    from api.services import handshake, reminders
    from api.tests.test_remote_oauth import _client

    now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)   # pinned: a due time 5 min out must not cross a day boundary
    monkeypatch.setattr(handshake, "local_timezone", lambda: "UTC")
    monkeypatch.setattr(reminders, "_now", lambda at=None: (at or now).astimezone(UTC))
    memory = config.get_settings().memory_path
    reminders.add(memory, what="call the bank", quote="remind me in an hour to call the bank",
                  due=now + timedelta(minutes=5), tz="UTC", made_by="claude-code", harness="claude-code")
    with _client(world) as c:
        connector, tokens = _muse_sign_in(world, c, scopes=[*READ_ONLY, "reminders"])
        auth = tokens["access_token"]
        names = [t["name"] for t in _rpc(c, auth, "tools/list").json()["result"]["tools"]]
        listed = _rpc(c, auth, "tools/call", {"name": "cicada_reminders", "arguments": {"you": "Muse"}}, id_=2).json()
        remind = _rpc(c, auth, "tools/call", {"name": "cicada_remind", "arguments": {
            "what": "x", "quote": "remind me", "when": "2026-12-11T15:00"}}, id_=3).json()
    assert "reminders" in tokens["scope"].split()
    assert "cicada_reminders" in names and "cicada_remind" not in names   # read-only: no write rides the new scope
    text = listed["result"]["content"][0]["text"]
    assert listed["result"].get("isError") is not True and "R1 ·" in text and "call the bank" in text
    assert "Cicada's phone app alerts" in text
    assert remind["result"]["isError"] is True and reminders.list_items(memory)[0].id == "R1"
    assert len(reminders.list_items(memory)) == 1

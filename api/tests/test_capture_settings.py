"""Phone parity slice 5 (6 Dec, DECISION 2: the phone may write a listed set): Settings from a paired phone. The phone
token reaches exactly the routes the slice lists, and is refused every neighbour (`/connections`, `/devices/{id}`,
`/storage`, `/settings/editors`, the agent folders, the connection steps of Sleep's engine). A phone's engine choice
may only be one already connected; extra usage and any key stay the Mac's; a write says it came from the phone.
Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import subprocess

import pytest

from test_capture_queue import _auth, _pair, server  # noqa: F401 (fixtures)

from api.services import auth

ROUTES = (("GET", "/settings/owner"), ("PUT", "/settings/owner"), ("GET", "/sleep/schedule"),
          ("PUT", "/sleep/schedule"), ("GET", "/sleep/run-options"), ("PUT", "/sleep/run-options"),
          ("GET", "/sleep/engine"), ("PUT", "/sleep/engine"), ("GET", "/providers"), ("GET", "/capture/privacy"))
NEIGHBOURS = (("GET", "/connections"), ("PUT", "/connections/anthropic"), ("GET", "/devices/abc"),
              ("DELETE", "/devices/abc"), ("GET", "/storage"), ("GET", "/storage/usage"),
              ("GET", "/settings/editors"), ("PUT", "/settings/editors"), ("GET", "/settings/agent-folders"),
              ("GET", "/settings/training-record"), ("PUT", "/settings/training-record"),
              ("POST", "/sleep/engine/models/refresh"), ("GET", "/status"),
              ("GET", "/sleep/status"), ("POST", "/capture/privacy"), ("PUT", "/capture/privacy"),
              ("PUT", "/providers"), ("GET", "/settings/owner/x"), ("POST", "/settings/owner"))


@pytest.fixture
def phone(server):
    client, master, memory = server
    device, token = _pair(client, master, "Phone A")
    return client, master, memory, device, token


def test_the_routes_are_exact_in_the_phones_list():
    for method, path in ROUTES:
        assert (method, path) in auth.CAPTURE_ROUTES, (method, path)
        assert auth.capture_route(method, path)
    for method, path in NEIGHBOURS:
        assert not auth.capture_route(method, path), (method, path)


def test_the_phone_reaches_its_routes_and_is_refused_each_neighbour(phone):
    client, _, _, _, token = phone
    for method, path in ((m, p) for m, p in ROUTES if m == "GET"):
        assert client.get(path, headers=_auth(token)).status_code == 200, path
    for method, path in NEIGHBOURS:
        got = client.request(method, path, headers=_auth(token), json={})
        assert got.status_code in (403, 404, 405), (method, path, got.status_code)
        if got.status_code == 403:
            assert "captures" in got.json()["detail"] or "own token" in got.json()["detail"]
    assert client.get("/settings/owner").status_code == 401


def test_the_owner_is_written_from_the_phone_and_the_commit_says_so(phone):
    client, master, memory, device, token = phone
    put = client.put("/settings/owner", headers=_auth(token), json={"name": "Sam Example", "email": "sam@example.com"})
    assert put.status_code == 200, put.text
    assert client.get("/settings/owner", headers=_auth(master)).json()["name"] == "Sam Example"
    log = subprocess.run(["git", "-C", str(memory), "log", "-1", "--format=%B"], capture_output=True, text=True).stdout
    assert f"via: phone {device['id']}" in log
    # The Mac's own write carries no such line.
    assert client.put("/settings/owner", headers=_auth(master), json={"name": "Sam Example Two"}).status_code == 200
    log = subprocess.run(["git", "-C", str(memory), "log", "-1", "--format=%B"], capture_output=True, text=True).stdout
    assert "via: phone" not in log


def test_the_schedule_and_the_run_options_are_written_from_the_phone(phone):
    client, master, _, _, token = phone
    sched = client.put("/sleep/schedule", headers=_auth(token), json={"mode": "daily", "hour": 4, "minute": 30})
    assert sched.status_code == 200 and sched.json()["mode"] == "daily"
    got = client.get("/sleep/schedule", headers=_auth(master)).json()
    assert (got["mode"], got["hour"], got["minute"]) == ("daily", 4, 30)
    opts = client.put("/sleep/run-options", headers=_auth(token), json={"lightOldSaves": False})
    assert opts.status_code == 200 and opts.json()["lightOldSaves"] is False
    assert client.get("/sleep/run-options", headers=_auth(master)).json()["lightOldSaves"] is False
    assert client.put("/sleep/run-options", headers=_auth(token), json={"batchSize": 7}).status_code == 422
    # G237: the phone has no screen saying what half price costs, so it may turn the switch off and never on.
    assert client.put("/sleep/run-options", headers=_auth(token), json={"batchApi": True}).status_code == 403
    assert client.put("/sleep/run-options", headers=_auth(token), json={"batchApi": False}).status_code == 200


def test_the_engine_may_be_auto_but_not_one_that_is_not_connected_nor_extra_usage(phone, monkeypatch):
    client, master, _, _, token = phone
    from api.services import sleep_engine_prefs

    ok = client.put("/sleep/engine", headers=_auth(token), json={"mode": "auto"})
    assert ok.status_code == 200 and ok.json()["mode"] == "auto"
    assert client.get("/sleep/engine", headers=_auth(master)).json()["mode"] == "auto"
    # A plan that is not signed in on the Mac is refused to the phone, and nothing is stored.
    body = client.get("/sleep/engine", headers=_auth(token)).json()
    off = next(c for c in body["candidates"] if c["kind"] == "plan" and not c["connected"])
    refused = client.put("/sleep/engine", headers=_auth(token), json={"mode": off["id"]})
    assert refused.status_code == 403 and "connected" in refused.json()["detail"]
    assert client.get("/sleep/engine", headers=_auth(master)).json()["mode"] == "auto"
    # No API key on this bank: the key engine is not connected either.
    assert client.put("/sleep/engine", headers=_auth(token), json={"mode": "byok"}).status_code == 403
    # Extra usage spends: the Mac's switch.
    assert client.put("/sleep/engine", headers=_auth(token), json={"mode": "auto", "allowOverage": True}).status_code == 403
    assert client.put("/sleep/engine", headers=_auth(master), json={"mode": "auto", "allowOverage": True}).status_code == 200


def test_a_connected_plan_is_chosen_from_the_phone(phone, monkeypatch):
    client, master, _, _, token = phone
    from api.services import sleep_engine_prefs

    real = sleep_engine_prefs.build_response

    async def connected(settings, reg):
        out = await real(settings, reg)
        for c in out.candidates:
            if c.id == "agent":
                c.available = c.connected = True
        return out

    monkeypatch.setattr(sleep_engine_prefs, "build_response", connected)
    got = client.put("/sleep/engine", headers=_auth(token), json={"mode": "agent"})
    assert got.status_code == 200 and got.json()["mode"] == "agent"


def test_privacy_is_the_gates_and_the_ledger_only(phone):
    client, _, _, _, token = phone
    got = client.get("/capture/privacy", headers=_auth(token))
    assert got.status_code == 200
    body = got.json()
    assert set(body) == {"connectorFetch", "feedFetch", "logoFetch", "telemetry"}
    assert all(isinstance(v, bool) for v in body.values())


def test_providers_answers_the_phone_the_same_table(phone):
    client, master, _, _, token = phone
    assert client.get("/providers", headers=_auth(token)).json() == client.get("/providers", headers=_auth(master)).json()

"""2026-11-30 — a machine's link in real time: connected, reconnecting, offline, or idle for a phone (owner: "like
herdr's sidebar"). Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import device_live

NOW = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)


def _ago(seconds):
    return NOW - timedelta(seconds=seconds) if seconds is not None else None


@pytest.fixture(autouse=True)
def _forget():
    device_live.reset()
    yield
    device_live.reset()


# --- the one rule ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind, keeps, heard, last, state", [
    ("full", True, 5, 5, "connected"),             # asked a moment ago
    ("full", True, 60, 60, "reconnecting"),        # heard by this process, then stopped asking
    ("full", True, 300, 300, "offline"),           # past two minutes
    ("full", True, None, 60, "connected"),         # restarted: only the durable sighting, and it says it was here
    ("full", True, None, 600, "offline"),
    ("full", True, None, None, "offline"),         # never seen
    ("full", False, 300, 300, "connected"),        # keeps no copy, so has no poll: the older ten-minute rule
    ("full", False, None, 900, "offline"),
    ("capture", False, None, 60, "connected"),     # a phone that just sent
    ("capture", False, None, 7200, "idle"),        # a phone between sends: never "offline"
    ("capture", False, None, None, "idle"),
])
def test_link_state(kind, keeps, heard, last, state):
    assert device_live.link_state(active=True, kind=kind, keeps_copy=keeps, heard=_ago(heard), last=_ago(last),
                                  now=NOW) == state


def test_a_removed_device_is_offline_whatever_it_did_last():
    assert device_live.link_state(active=False, kind="full", keeps_copy=True, heard=_ago(1), last=_ago(1),
                                  now=NOW) == "offline"


def test_the_signature_changes_only_when_a_bucket_does(monkeypatch):
    t0 = time.time()
    monkeypatch.setattr(device_live, "relay_state", lambda: None)
    assert device_live.signature(t0) == "|relay:None"
    monkeypatch.setattr(device_live.time, "time", lambda: t0)
    device_live.heard("dev1")
    live = device_live.signature(t0 + 1)
    assert live == device_live.signature(t0 + 20)          # still live: nothing to push
    quiet = device_live.signature(t0 + 30)
    assert quiet != live and "dev1:quiet" in quiet         # reconnecting: pushed
    assert "dev1:gone" in device_live.signature(t0 + 200)  # offline: pushed
    monkeypatch.setattr(device_live, "relay_state", lambda: "reconnecting")
    assert "relay:reconnecting" in device_live.signature(t0 + 200)


# --- through the server ----------------------------------------------------------------------------------------------

@pytest.fixture
def server(tmp_path, monkeypatch):
    from api import config
    from api.main import app

    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("missing", None))
    from api.routers import devices as devices_router

    monkeypatch.setattr(devices_router, "_WRONG_CODES", None)   # the pairing door's ten a minute, per test
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(client, master, kind=None, name="server-example"):
    body = {"kind": kind} if kind else {}
    made = client.post("/devices/pairing", json=body, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
    return paired["device"], paired["token"]


def _row(client, master, device_id):
    rows = client.get("/devices/status", headers=_auth(master)).json()["devices"]
    return next(r for r in rows if r["id"] == device_id)


def test_any_request_with_a_device_token_is_heard_and_reads_connected(server):
    client, master = server
    device, token = _pair(client, master, kind="full")
    device_id = device["id"]
    client.get("/devices/status", headers=_auth(token))
    assert device_live.heard_at(device_id) is not None
    assert _row(client, master, device_id)["linkState"] == "connected"


def test_the_relay_link_is_read_from_what_it_handed_over():
    import asyncio as _a

    class _Link:
        def __init__(self, up):
            self.connected = _a.Event()
            if up:
                self.connected.set()

        def running(self):
            return True

    try:
        assert device_live.relay_state() is None
        device_live.relay_link(_Link(True))
        assert device_live.relay_state() == "connected"
        device_live.relay_link(_Link(False))
        assert device_live.relay_state() == "reconnecting"
    finally:
        device_live.relay_link(None)


def test_the_server_row_is_connected_and_names_its_relay_link(server, monkeypatch):
    client, master = server
    rows = client.get("/devices/status", headers=_auth(master)).json()["devices"]
    me = rows[0]
    assert me["role"] == "server" and me["linkState"] == "connected" and me["relay"] is None
    monkeypatch.setattr(device_live, "relay_state", lambda: "reconnecting")
    assert client.get("/devices/status", headers=_auth(master)).json()["devices"][0]["relay"] == "reconnecting"


def test_a_relay_carried_request_is_heard(server):
    from api.services import auth, device_tokens

    client, master = server
    device, _token = _pair(client, master, kind="full")

    class _Req:
        method, scope = "GET", {}

        class url:
            path = "/sync/log"

        class state:
            pass

    from api.services import device_context

    assert device_tokens.store().get(device["id"]) is not None
    try:
        auth._admit_relay_device(_Req(), device["id"])
    finally:
        device_context.bind(None)   # the admission binds the device for its request; never leak it into later tests
    assert device_live.heard_at(device["id"]) is not None


def test_the_event_stream_pushes_devices_when_a_link_changes(server, monkeypatch):
    from api.routers import sync as sync_router

    monkeypatch.setattr(sync_router, "POLL_SECONDS", 0.01)
    states = iter(["a", "a", "b"])
    monkeypatch.setattr(device_live, "signature", lambda: next(states, "b"))

    async def first_events():
        from api.config import get_settings

        response = await sync_router.events(get_settings())
        names = []
        async for chunk in response.body_iterator:
            if chunk.startswith("event: devices"):
                names.append(chunk)
                break
        return names

    got = asyncio.run(asyncio.wait_for(first_events(), 10))
    assert got and '"changed": true' in got[0]

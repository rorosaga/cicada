"""2026-11-30 — API keys per computer, managed from the main machine: the same key or another, handed over once from
memory when the computer asks, checked there before it is saved, never shown back. Synthetic bank, placeholder keys,
no network (the provider check is replaced)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import device_keys

MAIN_KEY = "sk-example-main-0000000000001111"
OTHER_KEY = "sk-example-other-000000000002222"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    device_keys.forget_offers()
    device_keys._refused[0] = []   # noqa: SLF001
    for p in device_keys.providers().values():
        monkeypatch.delenv(p.env, raising=False)
    yield
    device_keys.forget_offers()


@pytest.fixture
def server(tmp_path, monkeypatch):
    from api import config
    from api.main import app
    from api.routers import devices as devices_router
    from api.services import home_move

    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("missing", None))
    monkeypatch.setattr(devices_router, "_WRONG_CODES", None)
    monkeypatch.setattr(home_move, "role", lambda *a, **k: "home")
    monkeypatch.setenv("ANTHROPIC_API_KEY", MAIN_KEY)
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master, tmp_path
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(client, master, kind="full", name="server-example"):
    made = client.post("/devices/pairing", json={"kind": kind}, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
    return paired["device"]["id"], paired["token"]


def _row(client, master, device_id):
    return next(r for r in client.get("/devices/status", headers=_auth(master)).json()["devices"]
                if r["id"] == device_id)


def _announce(client, token, items, managed=True):
    return client.post("/sync/devices/me", json={"keys": {"managed": managed, "items": items, "refused": []}},
                       headers=_auth(token)).json()


def _said(provider, key):
    return {"provider": provider, "hint": f"…{key[-4:]}", "fingerprint": device_keys.fingerprint(key),
            "verifiedAt": None}


def test_a_computer_with_the_same_key_reads_same_as_main_and_no_key_is_ever_served(server):
    client, master, _ = server
    device_id, token = _pair(client, master)
    _announce(client, token, [_said("anthropic", MAIN_KEY), _said("openai", OTHER_KEY)])
    keys = _row(client, master, device_id)["keys"]
    by = {k["provider"]: k for k in keys["items"]}
    assert by["anthropic"]["sameAsMain"] is True and by["anthropic"]["hint"] == "…1111"
    assert by["openai"]["sameAsMain"] is False and by["openai"]["label"] == "OpenAI"
    body = json.dumps(client.get("/devices/status", headers=_auth(master)).json())
    assert MAIN_KEY not in body and OTHER_KEY not in body
    assert "fingerprint" not in body
    server_row = client.get("/devices/status", headers=_auth(master)).json()["devices"][0]
    assert server_row["keys"]["items"][0]["hint"] == "…1111"


def test_main_hands_its_key_over_once_from_memory(server):
    client, master, tmp_path = server
    device_id, token = _pair(client, master)
    pressed = client.put(f"/devices/{device_id}/keys/anthropic", json={"from": "main"}, headers=_auth(master))
    assert pressed.status_code == 202 and pressed.json()["requestedAt"]
    assert _row(client, master, device_id)["keys"]["items"][0]["waiting"] == "set"
    # Never on disk on the home.
    for f in (tmp_path / "home").rglob("*"):
        if f.is_file():
            assert MAIN_KEY.encode() not in f.read_bytes(), f
    answer = _announce(client, token, [])
    assert answer["keys"] == {"waiting": 1}
    took = client.post("/sync/devices/me/keys", json={}, headers=_auth(token)).json()
    assert took == {"changes": [{"provider": "anthropic", "action": "set", "key": MAIN_KEY}]}
    assert client.post("/sync/devices/me/keys", json={}, headers=_auth(token)).json() == {"changes": []}
    assert "keys" not in _announce(client, token, [_said("anthropic", MAIN_KEY)])


def test_a_pasted_key_and_a_removal(server):
    client, master, _ = server
    device_id, token = _pair(client, master)
    assert client.put(f"/devices/{device_id}/keys/openai", json={"key": f" {OTHER_KEY} "},
                      headers=_auth(master)).status_code == 202
    assert client.delete(f"/devices/{device_id}/keys/gemini", headers=_auth(master)).status_code == 202
    took = client.post("/sync/devices/me/keys", json={}, headers=_auth(token)).json()["changes"]
    assert took == [{"provider": "gemini", "action": "remove"},
                    {"provider": "openai", "action": "set", "key": OTHER_KEY}]
    assert client.put(f"/devices/{device_id}/keys/openai", json={"key": "two\nlines"},
                      headers=_auth(master)).status_code == 422


def test_the_refusals(server):
    client, master, _ = server
    device_id, token = _pair(client, master)
    phone_id, _t = _pair(client, master, kind="capture", name="Example Phone")
    assert client.put(f"/devices/{device_id}/keys/nosuch", json={"from": "main"},
                      headers=_auth(master)).status_code == 404
    assert client.put("/devices/nosuch/keys/openai", json={"from": "main"}, headers=_auth(master)).status_code == 404
    phone = client.put(f"/devices/{phone_id}/keys/openai", json={"from": "main"}, headers=_auth(master))
    assert phone.status_code == 409 and phone.json()["code"] == "key_change_not_possible"
    none_here = client.put(f"/devices/{device_id}/keys/openai", json={"from": "main"}, headers=_auth(master))
    assert none_here.status_code == 409
    _announce(client, token, [], managed=False)          # that computer turned "main may manage my keys" off
    own = client.put(f"/devices/{device_id}/keys/anthropic", json={"from": "main"}, headers=_auth(master))
    assert own.status_code == 409 and "manages its own keys" in own.json()["detail"]
    # Only the main machine's own token may press; a phone may not take keys.
    assert client.put(f"/devices/{device_id}/keys/anthropic", json={"from": "main"},
                      headers=_auth(token)).status_code == 403


def test_the_computer_checks_a_key_before_it_saves_it(tmp_path, monkeypatch):
    from api.config import get_settings
    from api.services.connections import key_check

    monkeypatch.setenv("CICADA_HOME", str(tmp_path))
    get_settings.cache_clear()
    results = {"sk-example-good-00000000000aaaa": "ok", "sk-example-bad-000000000000bbbb": "refused"}

    async def fake_check(provider, key):
        return type("R", (), {"result": results[key]})()

    monkeypatch.setattr(key_check, "check", fake_check)
    done = asyncio.run(device_keys.apply([
        {"provider": "openai", "action": "set", "key": "sk-example-good-00000000000aaaa"},
        {"provider": "gemini", "action": "set", "key": "sk-example-bad-000000000000bbbb"},
        {"provider": "nosuch", "action": "set", "key": "x"},
    ], get_settings()))
    assert done == {"set": 1, "removed": 0, "refused": 1, "skipped": 1}
    secrets_file = Path(tmp_path) / "secrets.env"
    text = secrets_file.read_text()
    assert "OPENAI_API_KEY=sk-example-good" in text and "GEMINI" not in text
    assert oct(secrets_file.stat().st_mode & 0o777) == "0o600"
    part = device_keys.announce_part()
    assert part["refused"] == ["gemini"] and part["items"][0]["hint"] == "…aaaa"
    assert "sk-example-good" not in json.dumps(part)
    done = asyncio.run(device_keys.apply([{"provider": "openai", "action": "remove"}], get_settings()))
    assert done["removed"] == 1 and "OPENAI_API_KEY" not in secrets_file.read_text()
    get_settings.cache_clear()


def test_a_computer_that_manages_its_own_keys_takes_nothing(tmp_path, monkeypatch):
    from api.config import get_settings

    monkeypatch.setenv("CICADA_HOME", str(tmp_path))
    assert device_keys.managed() is True
    device_keys.set_managed(False)
    assert device_keys.managed() is False
    done = asyncio.run(device_keys.apply([{"provider": "openai", "action": "remove"}], get_settings()))
    assert done["skipped"] == 1
    device_keys.set_managed(True)
    assert device_keys.managed() is True


def test_hints_and_fingerprints_are_kept_in_their_shape_only():
    kept = device_keys.clean({"managed": True, "items": [
        {"provider": "openai", "hint": "…abcd", "fingerprint": "0123456789abcdef", "key": "sk-leak"},
        {"provider": "openai", "hint": "sk-whole-key-here", "fingerprint": "not-hex"},
        {"provider": "nosuch", "hint": "…x"}], "refused": ["gemini", "nosuch"]})
    assert kept["items"][0] == {"provider": "openai", "hint": "…abcd", "fingerprint": "0123456789abcdef",
                                "verifiedAt": None}
    assert kept["items"][1]["hint"] is None and kept["items"][1]["fingerprint"] is None
    assert len(kept["items"]) == 2 and kept["refused"] == ["gemini"]
    assert "sk-leak" not in json.dumps(kept)


def test_the_switch_is_this_computers_own(server):
    client, master, _ = server
    _device_id, token = _pair(client, master)
    assert client.get("/sync/keys-managed", headers=_auth(master)).json() == {"on": True}
    assert client.put("/sync/keys-managed", json={"on": False}, headers=_auth(master)).json() == {"on": False}
    assert client.put("/sync/keys-managed", json={"on": True}, headers=_auth(token)).status_code == 403
    assert device_keys.managed() is False

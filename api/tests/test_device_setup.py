"""2026-11-30 — each computer says what is set up on it (plan sign-ins, agents, GitHub), each item with its state and a
fix; the main machine keeps the latest and can ask a computer to check again. Synthetic bank, placeholder names, no
network, no CLI run (the probes are replaced)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.models.schemas import ConnectionKind, ConnectionStatus, LoginHint
from api.remote import reach
from api.services import device_setup


@pytest.fixture(autouse=True)
def _forget():
    device_setup.forget()
    device_setup._handled[0] = None   # noqa: SLF001
    yield
    device_setup.forget()


def _status(id_, kind, *, available=True, connected=False, login=None, next_command=None, account=None):
    return ConnectionStatus(id=id_, label={"claude-plan": "Claude plan", "chatgpt-plan": "ChatGPT plan",
                                           "anthropic": "Claude key", "cursor": "Cursor"}.get(id_, id_),
                            kind=ConnectionKind(kind), available=available, connected=connected, login=login,
                            next_command=next_command, account=account)


# --- what a computer lists -------------------------------------------------------------------------------------------

def test_engines_list_the_plan_sign_ins_and_only_a_key_that_is_there():
    items = device_setup._engine_items([   # noqa: SLF001
        _status("claude-plan", "subscription", connected=True, account="someone@example.com"),
        _status("chatgpt-plan", "subscription", login=LoginHint(mode="device-code", command="codex login --device-auth")),
        _status("cursor", "subscription", available=False),
        _status("anthropic", "usage", connected=False),
    ])
    by_id = {i["id"]: i for i in items}
    assert by_id["engine:claude-plan"]["state"] == "ok" and by_id["engine:claude-plan"]["fix"] is None
    assert by_id["engine:chatgpt-plan"] == {"id": "engine:chatgpt-plan", "kind": "engine", "label": "ChatGPT plan",
                                            "state": "not_connected",
                                            "fix": {"kind": "command", "command": "codex login --device-auth"}}
    assert "engine:cursor" not in by_id and "engine:anthropic" not in by_id
    assert "someone@example.com" not in repr(items)          # never an account


def test_a_missing_claude_is_listed_with_its_install_line():
    items = device_setup._engine_items([   # noqa: SLF001
        _status("claude-plan", "subscription", available=False, next_command="npm install -g example-cli")])
    assert items[0]["state"] == "missing" and items[0]["fix"]["command"] == "npm install -g example-cli"


@pytest.mark.parametrize("row, state", [
    ({"id": "claude-code", "installed": True, "recall": "on", "autosave": "on"}, "ok"),
    ({"id": "codex", "installed": True, "recall": "on", "autosave": "stale"}, "needs_fix"),
    ({"id": "codex", "installed": True, "recall": "off", "autosave": "off"}, "not_connected"),
    ({"id": "codex", "installed": True, "recall": "unknown", "autosave": "n/a"}, None),   # a timed-out probe
    ({"id": "codex", "installed": False}, None),                                          # not on this computer
])
def test_agents_are_listed_only_when_installed(row, state):
    items = device_setup._agent_items([row])   # noqa: SLF001
    if state is None:
        assert items == []
    else:
        assert items[0]["state"] == state
        assert items[0]["fix"] == (None if state == "ok" else {"kind": "command", "command": "cicada setup"})


def test_github_on_another_computer_is_through_main():
    assert device_setup._github_item(False)["state"] == "through_main"   # noqa: SLF001


def test_only_the_known_shape_is_kept():
    kept = device_setup.clean([
        {"id": "engine:claude-plan", "kind": "engine", "label": "Claude plan", "state": "ok", "fix": None,
         "account": "someone@example.com"},
        {"id": "x", "kind": "engine", "label": "X", "state": "great"},                       # unknown state
        {"id": "y", "kind": "files", "label": "Y", "state": "ok"},                           # unknown kind
        {"id": "agent:codex", "kind": "agent", "label": "Codex", "state": "not_connected",
         "fix": {"kind": "run", "argv": ["rm", "-rf", "/"]}},                                # unknown fix: dropped
    ])
    assert [k["id"] for k in kept] == ["engine:claude-plan", "agent:codex"]
    assert "account" not in kept[0] and kept[1]["fix"] is None
    assert device_setup.clean("not a list") is None


# --- through the server ----------------------------------------------------------------------------------------------

SAGA_ITEMS = [{"id": "engine:claude-plan", "kind": "engine", "label": "Claude plan", "state": "not_connected",
               "fix": {"kind": "command", "command": "claude"}},
              {"id": "integration:github", "kind": "integration", "label": "GitHub", "state": "through_main",
               "fix": None}]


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
    probes = {"n": 0}

    async def fake_collect(settings, *, is_main):
        probes["n"] += 1
        return [{"id": "engine:claude-plan", "kind": "engine", "label": "Claude plan", "state": "ok", "fix": None}]

    monkeypatch.setattr(device_setup, "collect", fake_collect)
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master, probes
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(client, master, kind="full", name="server-example"):
    made = client.post("/devices/pairing", json={"kind": kind}, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
    return paired["device"]["id"], paired["token"]


def _rows(client, master):
    return client.get("/devices/status", headers=_auth(master)).json()["devices"]


def test_this_server_checks_again_at_once(server):
    client, master, probes = server
    answer = client.post("/devices/setup/check", json={"device": None}, headers=_auth(master))
    assert answer.status_code == 200
    assert answer.json()["setup"]["items"][0]["state"] == "ok" and probes["n"] == 1
    assert _rows(client, master)[0]["setup"]["items"][0]["id"] == "engine:claude-plan"


def test_a_computer_says_its_list_and_the_press_reaches_it(server, monkeypatch):
    from api.services import home_move

    client, master, _probes = server
    monkeypatch.setattr(home_move, "role", lambda *a, **k: "home")          # this memory is shared, as a home
    device_id, token = _pair(client, master)
    told = client.post("/sync/devices/me", json={"setup": {"items": SAGA_ITEMS, "checkedAt": 1000.0}},
                       headers=_auth(token))
    assert told.status_code == 200 and "setupCheck" not in told.json()
    row = next(r for r in _rows(client, master) if r["id"] == device_id)
    assert [i["state"] for i in row["setup"]["items"]] == ["not_connected", "through_main"]
    assert row["setup"]["checkRequestedAt"] is None

    pressed = client.post("/devices/setup/check", json={"device": device_id}, headers=_auth(master))
    assert pressed.status_code == 202 and pressed.json()["requestedAt"]
    answer = client.post("/sync/devices/me", json={}, headers=_auth(token)).json()
    asked = answer["setupCheck"]["requestedAt"]
    # A list probed before the press does not end it; one probed after does.
    client.post("/sync/devices/me", json={"setup": {"items": SAGA_ITEMS, "checkedAt": asked - 5}}, headers=_auth(token))
    assert "setupCheck" in client.post("/sync/devices/me", json={}, headers=_auth(token)).json()
    done = [{**SAGA_ITEMS[0], "state": "ok", "fix": None}, SAGA_ITEMS[1]]
    client.post("/sync/devices/me", json={"setup": {"items": done, "checkedAt": asked + 1}}, headers=_auth(token))
    assert "setupCheck" not in client.post("/sync/devices/me", json={}, headers=_auth(token)).json()
    row = next(r for r in _rows(client, master) if r["id"] == device_id)
    assert row["setup"]["items"][0]["state"] == "ok"


def test_a_phone_has_no_list_and_no_check(server):
    client, master, _probes = server
    device_id, token = _pair(client, master, kind="capture", name="Example Phone")
    pressed = client.post("/devices/setup/check", json={"device": device_id}, headers=_auth(master))
    assert pressed.status_code == 409 and pressed.json()["code"] == "setup_check_not_possible"
    assert client.post("/devices/setup/check", json={"device": "nosuch"}, headers=_auth(master)).status_code == 404
    assert next(r for r in _rows(client, master) if r["id"] == device_id)["setup"] is None


def test_only_the_main_machines_own_token_may_press(server):
    client, master, _probes = server
    _device_id, token = _pair(client, master)
    assert client.post("/devices/setup/check", json={"device": None}, headers=_auth(token)).status_code == 403


def test_the_device_carries_out_a_press_once(monkeypatch):
    calls = []
    monkeypatch.setattr(device_setup, "_refresh_quiet", lambda settings: calls.append(1))
    assert device_setup.carry_out_check({"setupCheck": {"requestedAt": 5.0}}, None)
    assert not device_setup.carry_out_check({"setupCheck": {"requestedAt": 5.0}}, None)
    assert not device_setup.carry_out_check({"ok": True}, None)
    assert device_setup.carry_out_check({"setupCheck": {"requestedAt": 9.0}}, None)
    assert calls == [1, 1]

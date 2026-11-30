"""2026-11-30 — the Sleep page's Devices row: every machine says what Cicada it runs, and the main machine says which
are behind it. A phone's capture token may report too; nothing but versions, ids, times and counts is kept. Synthetic
bank, placeholder names, no network."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import build_info, device_builds

MAIN = {"version": "0.8.2", "commit": "a" * 40, "committedAt": "2026-11-27T20:43:05Z"}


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
    monkeypatch.setattr(build_info, "report", lambda **kw: dict(MAIN))
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master, tmp_path
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(client, master, kind=None, name="Example Phone"):
    body = {"kind": kind} if kind else {}
    made = client.post("/devices/pairing", json=body, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
    return paired["device"], paired["token"]


# --- the one rule ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("device, state", [
    (None, "unknown"),
    ({**MAIN}, "current"),
    ({**MAIN, "version": "0.8.1"}, "behind"),
    ({**MAIN, "version": "0.9.0"}, "ahead"),
    ({**MAIN, "commit": "b" * 40, "committedAt": "2026-11-25T10:00:00Z"}, "behind"),
    ({**MAIN, "commit": "b" * 40, "committedAt": "2026-11-30T10:00:00Z"}, "ahead"),
    ({**MAIN, "commit": "b" * 40, "committedAt": None}, "unknown"),
    ({"version": "0.8.2", "commit": None, "committedAt": None}, "current"),   # a release bundle: version alone
])
def test_compare_is_by_version_then_by_commit_time(device, state):
    assert device_builds.compare(device, MAIN) == state


def test_a_copy_that_does_not_hold_the_main_build_says_unknown_never_guesses():
    assert device_builds.compare({**MAIN}, None) == "unknown"


def test_only_versions_ids_and_times_are_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path))
    assert not device_builds.record("dev1", {"version": "not a version"})
    assert not device_builds.record("dev1", "0.8.2")
    assert device_builds.record("dev1", {"version": "0.8.2", "commit": "/home/someone/secret", "committedAt": "soon",
                                         "updater": {"checkedAt": "2026-11-30T14:00:00Z", "path": "/x"},
                                         "hostname": "example-host"})
    kept = json.loads((tmp_path / "sync" / device_builds.FILE).read_text())["dev1"]
    assert kept["commit"] is None and kept["committedAt"] is None and "hostname" not in kept
    assert kept["updater"] == {"updatedAt": None, "checkedAt": "2026-11-30T14:00:00Z"}
    assert oct((tmp_path / "sync" / device_builds.FILE).stat().st_mode & 0o777) == "0o600"


# --- the routes and the row --------------------------------------------------------------------------------------------

def test_a_phone_reports_what_it_runs_and_holds_and_its_row_says_it(server):
    client, master, _ = server
    device, token = _pair(client, master)                     # capture-only by default
    answer = client.post("/devices/me/report", headers=_auth(token),
                         json={"build": {"version": "0.1.0"}, "unsent": {"waiting": 2, "held": 0, "rejected": 0}})
    assert answer.status_code == 200 and answer.json()["kept"] == {"build": True, "unsent": True}
    rows = {r["name"]: r for r in client.get("/devices/status", headers=_auth(master)).json()["devices"]}
    phone = rows["Example Phone"]
    # the phone app is its own product line: its version is shown, never compared with the main machine's Cicada
    assert phone["build"]["version"] == "0.1.0" and phone["update"] == "unknown"
    assert phone["unsent"] == 2 and phone["kind"] == "capture" and phone["syncedAt"] is None
    server_row = next(r for r in rows.values() if r["role"] == "server")
    assert server_row["home"] and server_row["update"] == "current"
    assert server_row["build"] == {"version": "0.8.2", "commit": "a" * 12, "committedAt": MAIN["committedAt"]}


def test_a_computer_is_compared_and_one_that_never_reported_is_unknown(server):
    client, master, _ = server
    _pair(client, master, kind="full", name="laptop")
    _, token = _pair(client, master, kind="full", name="desktop")
    client.post("/devices/me/report", headers=_auth(token), json={"build": {"version": "0.8.1"}})
    rows = {r["name"]: r for r in client.get("/devices/status", headers=_auth(master)).json()["devices"]}
    assert rows["laptop"]["build"] is None and rows["laptop"]["update"] == "unknown"
    assert rows["desktop"]["update"] == "behind"
    assert client.post("/devices/me/report", headers=_auth(master), json={}).status_code == 400


def test_a_copy_s_announcement_carries_its_build(monkeypatch, tmp_path):
    from api.services import home_move

    monkeypatch.setenv("CICADA_HOME", str(tmp_path))
    monkeypatch.setattr(build_info, "report", lambda **kw: dict(MAIN))
    assert home_move.announce_body(_bank(tmp_path), 3)["build"] == MAIN


def test_this_checkout_reads_its_own_commit():
    build_info.reset_cache()
    own = build_info.own()
    assert own["version"] and (own["commit"] is None or len(own["commit"]) == 40)

"""Owner 2026-12-04 (after Rex's Edit Host sheet): each machine has a name and a picture the person picks in Settings >
Devices, saved on the server so the Mac, the Sleep page and the phone show the same. Synthetic bank, placeholder
names, no network."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import device_status, device_tokens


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
    monkeypatch.setattr(device_status, "_NAME", "computer-example")
    monkeypatch.setattr(device_status, "_MODEL", "laptop")
    monkeypatch.setattr(device_status.sys, "platform", "darwin")
    from api.routers import devices as devices_router

    monkeypatch.setattr(devices_router, "_WRONG_CODES", None)
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(client, master, kind, name):
    made = client.post("/devices/pairing", json={"kind": kind}, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
    return paired["device"], paired["token"]


def _rows(client, token):
    return client.get("/devices/status", headers=_auth(token)).json()["devices"]


def test_every_row_carries_a_picture_from_the_list_with_sensible_defaults(server):
    client, master = server
    phone, _ = _pair(client, master, "capture", "phone-example")
    laptop, _ = _pair(client, master, "full", "studio-example")
    rows = {r["id"]: r for r in _rows(client, master)}
    assert rows[None]["icon"] == "macbook"            # this machine, read from its model
    assert rows[phone["id"]]["icon"] == "iphone"      # a capture token is a phone
    assert rows[laptop["id"]]["icon"] == "macstudio"  # a computer, from the words of its name
    assert all(r["icon"] in device_tokens.ICONS for r in rows.values())


def test_the_edit_sheet_renames_and_repictures_a_device_and_the_phone_reads_the_same(server):
    client, master = server
    device, token = _pair(client, master, "capture", "phone-example")
    answer = client.patch(f"/devices/{device['id']}", json={"name": "Desk phone", "icon": "ipad"}, headers=_auth(master))
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"name": "Desk phone", "icon": "ipad"}
    row = next(r for r in _rows(client, master) if r["id"] == device["id"])
    assert (row["name"], row["icon"]) == ("Desk phone", "ipad")
    # The phone's own Devices screen reads the same name and picture.
    phone_rows = client.get("/capture/devices", headers=_auth(token)).json()["devices"]
    mine = next(r for r in phone_rows if r["id"] == device["id"])
    assert (mine["name"], mine["icon"]) == ("Desk phone", "ipad")
    # A field left out is kept; icon null goes back to the default.
    client.patch(f"/devices/{device['id']}", json={"icon": None}, headers=_auth(master))
    row = next(r for r in _rows(client, master) if r["id"] == device["id"])
    assert (row["name"], row["icon"]) == ("Desk phone", "iphone")


def test_this_machine_has_its_own_name_and_picture(server):
    client, master = server
    answer = client.patch("/devices/this", json={"name": "Studio", "icon": "macstudio"}, headers=_auth(master))
    assert answer.status_code == 200, answer.text
    server_row = next(r for r in _rows(client, master) if r["role"] == "server")
    assert (server_row["name"], server_row["icon"]) == ("Studio", "macstudio")
    assert device_status.machine_name() == "Studio"
    client.patch("/devices/this", json={"icon": None}, headers=_auth(master))
    assert next(r for r in _rows(client, master) if r["role"] == "server")["icon"] == "macbook"


@pytest.mark.parametrize("body", [{"icon": "car.fill"}, {"name": "   "}])
def test_a_picture_off_the_list_or_an_empty_name_is_refused(server, body):
    client, master = server
    device, _ = _pair(client, master, "full", "laptop-example")
    answer = client.patch(f"/devices/{device['id']}", json=body, headers=_auth(master))
    assert answer.status_code == 400
    row = next(r for r in _rows(client, master) if r["id"] == device["id"])
    assert row["name"] == "laptop-example"


def test_only_the_master_token_edits_and_an_unknown_device_is_404(server):
    client, master = server
    device, token = _pair(client, master, "full", "laptop-example")
    assert client.patch(f"/devices/{device['id']}", json={"name": "x"}, headers=_auth(token)).status_code == 403
    assert client.patch("/devices/this", json={"name": "x"}, headers=_auth(token)).status_code == 403
    assert client.patch("/devices/zzzzzzzz", json={"name": "x"}, headers=_auth(master)).status_code == 404
    client.delete(f"/devices/{device['id']}", headers=_auth(master))
    assert client.patch(f"/devices/{device['id']}", json={"name": "x"}, headers=_auth(master)).status_code == 404


def test_the_picture_travels_with_the_registry(tmp_path):
    home = device_tokens.DeviceStore(tmp_path / "a.db")
    device, _ = home.create("laptop-example")
    home.relabel(device.id, icon="macmini", set_icon=True)
    copy = device_tokens.DeviceStore(tmp_path / "b.db")
    copy.import_rows(home.export())
    assert copy.get(device.id).icon == "macmini"

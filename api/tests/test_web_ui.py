"""G187: the web UI served by the backend (`routers/web_ui`), and pairing a browser with it.

The page's own files are open (code, never memory) and served only from `api/web/`, under a policy that lets the page
reach this origin and nothing else. A browser pairs with a typed code (ruling 32) and gets a full device token marked
as a browser, which shares nothing through the home-network door. Synthetic bank only; nothing reaches the network.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.routers import web_ui
from api.services import device_tokens, sync_net


@pytest.fixture
def server(tmp_path, monkeypatch):
    from api import config
    from api.main import app
    from api.remote import reach

    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.setenv("CICADA_SYNC_DOOR", "off")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("missing", None))
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master, memory
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_the_page_and_its_files_are_served_without_a_token(server):
    client, _, _ = server
    page = client.get("/ui/")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert '<script type="module" src="/ui/app.js">' in page.text
    for name, kind in (("app.js", "text/javascript"), ("app.css", "text/css"), ("markdown.js", "text/javascript"),
                       ("views/chat.js", "text/javascript"), ("icon.png", "image/png")):
        got = client.get(f"/ui/{name}")
        assert got.status_code == 200, name
        assert got.headers["content-type"].startswith(kind), name
    moved = client.get("/ui", follow_redirects=False)
    assert moved.status_code == 308 and moved.headers["location"] == "/ui/"


def test_the_page_may_reach_this_origin_only(server):
    client, _, _ = server
    headers = client.get("/ui/").headers
    csp = headers["content-security-policy"]
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp and "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp and "unsafe-inline" not in csp and "http" not in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("name", ["../main.py", "..%2Fmain.py", "test/markdown.test.mjs", ".hidden", "views",
                                  "nothing.js", "views/../../main.py"])
def test_nothing_outside_the_folder_or_off_the_list_is_served(server, name):
    client, _, _ = server
    assert client.get(f"/ui/{name}").status_code == 404


def test_resolve_refuses_what_it_must():
    assert web_ui.resolve("index.html") == (web_ui.WEB_DIR / "index.html").resolve()
    for name in ("", "/", "..", "../api/main.py", "test/markdown.test.mjs", ".git/config", "views", "x\\..\\..\\main.py"):
        assert web_ui.resolve(name) is None, name


def test_the_memory_still_needs_a_token(server):
    client, _, _ = server
    assert client.get("/search", params={"q": "alpha"}).status_code == 401
    assert client.get("/ui/../search", params={"q": "alpha"}).status_code in (401, 404)


def test_a_browser_pairs_by_code_and_reads_with_its_own_token(server):
    client, master, _ = server
    made = client.post("/devices/pairing", json={"kind": "full"}, headers=_auth(master))
    assert made.status_code == 201, made.text
    code = made.json()["code"]
    paired = client.post("/pair", json={"code": f"{code[:4]}-{code[4:]}".lower(), "name": "Browser on Windows",
                                        "kind": "full", "browser": True})
    assert paired.status_code == 201, paired.text
    device, token = paired.json()["device"], paired.json()["token"]
    assert device["kind"] == "full" and device["browser"] is True and device["icon"] == "globe"
    assert client.get("/search", params={"q": "alpha"}, headers=_auth(token)).status_code == 200
    # Master-only stays master-only: a browser can't mint another device.
    assert client.post("/devices/pairing", json={"kind": "full"}, headers=_auth(token)).status_code == 403
    # Revoked: the page is sent back to the code.
    assert client.delete(f"/devices/{device['id']}", headers=_auth(master)).status_code == 200
    assert client.get("/search", params={"q": "alpha"}, headers=_auth(token)).status_code == 401


def test_a_browser_shares_nothing_through_the_door(server):
    _, _, memory = server
    store = device_tokens.store()
    _, code = store.create_pairing(kind="full")
    store.redeem(code, "Browser on Mac", kind="full", browser=True)
    assert sync_net._door_wanted(memory) is False
    _, code = store.create_pairing(kind="capture")
    store.redeem(code, "Phone")
    assert sync_net._door_wanted(memory) is True


def test_a_registry_from_before_the_browser_column_imports(tmp_path):
    store = device_tokens.DeviceStore(tmp_path / "devices.db")
    taken = store.import_rows([{"id": "abcd1234", "name": "Old laptop", "token_hash": "0" * 64,
                                "created_at": "2026-10-01T00:00:00+00:00", "kind": "full"}])
    assert taken == 1
    assert store.get("abcd1234").browser is False

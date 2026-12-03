"""2026-12-02: a paired phone's detail views. `GET /capture/mine/{episode}` is one of the asking device's OWN captures in
detail (its words, reason, state and what it taught); any other episode is a 404, so a capture-only token still reads
nothing it did not send. `GET /capture/devices` is the Devices list cut to names, dots and times. `GET /capture/pages/{page}`
is any page, read-only (ruling 95, owner 2026-12-02: the phone reads every page as the Mac does), and revoking the phone
ends it at once. Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.services import auth, bank_index, markdown_parser
from api.services.claims import Claim, write_claims


@pytest.fixture
def server(tmp_path, monkeypatch):
    from api import config
    from api.main import app
    from api.routers import devices as devices_router

    monkeypatch.setattr(devices_router, "_WRONG_CODES", None)   # the /pair bucket is process-wide
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master, memory
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(client, master, name):
    made = client.post("/devices/pairing", json={}, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
    return paired["device"], paired["token"]


def _note(client, token, text, nid):
    r = client.post("/capture/note", json={"text": text, "id": nid}, headers=_auth(token))
    assert r.status_code == 200, r.text
    return r.json()["episodeId"]


def test_the_routes_are_a_capture_tokens_and_nothing_wider():
    assert ("GET", "/capture/devices") in auth.CAPTURE_ROUTES
    assert ("GET", "/capture/last-night") in auth.CAPTURE_ROUTES
    assert not auth.capture_route("GET", "/sleep/history")
    assert not auth.capture_route("GET", "/sleep/runs/abc/items")
    assert auth.capture_route("GET", "/capture/mine/ep_2026-12-02_001")
    assert not auth.capture_route("POST", "/capture/mine/ep_2026-12-02_001")
    assert not auth.capture_route("GET", "/capture/mine/ep_x/../../entities")
    assert not auth.capture_route("GET", "/capture/mine/anything")
    assert not auth.capture_route("GET", "/devices/status")
    assert not auth.capture_route("GET", "/entities/alpha")
    assert auth.capture_route("GET", "/capture/pages/alpha-project")
    assert not auth.capture_route("POST", "/capture/pages/alpha-project")
    assert not auth.capture_route("GET", "/capture/pages/../entities")
    assert not auth.capture_route("GET", "/capture/pages/a/b")
    assert not auth.capture_route("GET", "/capture/pages/.hidden")


def test_own_capture_in_detail(server):
    client, master, memory = server
    phone, token = _pair(client, master, "Phone A")
    ep = _note(client, token, "Remember the alpha-project kickoff notes.", "n-1")
    got = client.get(f"/capture/mine/{ep}", headers=_auth(token))
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["id"] == ep
    assert body["state"] == "waiting"
    assert body["deviceName"] == "Phone A"
    assert "alpha-project kickoff" in body["text"]
    assert body["pages"] == [] and body["claims"] == []


def test_a_read_capture_names_the_pages_it_taught(server):
    client, master, memory = server
    phone, token = _pair(client, master, "Phone A")
    ep = _note(client, token, "Alpha-project kickoff is on Monday.", "n-2")
    path = memory / "episodes" / f"{ep}.md"
    doc = markdown_parser.parse(path, ledger=False)
    markdown_parser.write(path, {**doc.frontmatter, "processed": True}, doc.body)
    markdown_parser.write(memory / "entities" / "alpha-project.md",
                          {"name": "Alpha Project", "type": "project", "status": "active", "source_episodes": [ep]},
                          write_claims("# Alpha Project\n", [
                              Claim(id="clm_alpha_1", text="The kickoff is on Monday.", subject="alpha-project",
                                    source_episodes=[ep])]))
    bank_index.invalidate()
    body = client.get(f"/capture/mine/{ep}", headers=_auth(token)).json()
    assert body["state"] == "consolidated"
    assert {"id": "alpha-project", "name": "Alpha Project", "type": "project"} in body["pages"]
    assert any(c["text"] == "The kickoff is on Monday." and c["pageName"] == "Alpha Project" for c in body["claims"])


def test_another_devices_or_sources_capture_is_a_404(server):
    client, master, memory = server
    _, token_a = _pair(client, master, "Phone A")
    _, token_b = _pair(client, master, "Phone B")
    theirs = _note(client, token_b, "BETA-SECRET words from phone B.", "n-3")
    got = client.get(f"/capture/mine/{theirs}", headers=_auth(token_a))
    assert got.status_code == 404
    assert "BETA-SECRET" not in got.text
    # An episode with no device (a chat) is nobody's capture.
    chat = next((memory / "episodes").glob("ep_*.md")).stem
    assert client.get(f"/capture/mine/{chat}", headers=_auth(token_a)).status_code == 404
    assert client.get("/capture/mine/ep_missing_001", headers=_auth(token_a)).status_code == 404


def test_devices_list_is_cut_to_names_dots_and_times(server):
    client, master, memory = server
    _pair(client, master, "Phone A")
    phone_b, token_b = _pair(client, master, "Phone B")
    got = client.get("/capture/devices", headers=_auth(token_b))
    assert got.status_code == 200, got.text
    rows = got.json()["devices"]
    assert rows[0]["role"] == "server" and rows[0]["connected"] is True
    names = {r["name"] for r in rows}
    assert {"Phone A", "Phone B"} <= names
    me = next(r for r in rows if r["current"])
    assert me["id"] == phone_b["id"] and me["kind"] == "capture"
    for row in rows:
        assert set(row) == set(__import__("api.routers.capture", fromlist=["x"]).CAPTURE_DEVICE_FIELDS)
        assert "keys" not in row and "setup" not in row and "catchUp" not in row
    # The full status stays a full device's.
    assert client.get("/devices/status", headers=_auth(token_b)).status_code == 403


def _alpha_page(memory, ep="ep_2026-12-02_900"):
    markdown_parser.write(memory / "entities" / "beta-team.md",
                          {"name": "Beta Team", "type": "organization", "status": "active"}, "# Beta Team\n")
    markdown_parser.write(memory / "entities" / "alpha-project.md",
                          {"name": "Alpha Project", "type": "project", "status": "active", "related": ["beta-team", "gone-page"],
                           "sources": [{"ref": "https://example.com/alpha", "kind": "url"}]},
                          write_claims("# Alpha Project\n\nA made-up project for tests.\n", [
                              Claim(id="clm_alpha_9", text="The kickoff is on Monday.", subject="alpha-project",
                                    source_episodes=[ep])]))
    bank_index.invalidate()


def test_a_phone_reads_any_page_read_only(server):
    client, master, memory = server
    _, token = _pair(client, master, "Phone A")
    _alpha_page(memory)
    got = client.get("/capture/pages/alpha-project", headers=_auth(token))
    assert got.status_code == 200, got.text
    page = got.json()
    assert page["name"] == "Alpha Project" and page["type"] == "project"
    assert page["prose"] == "A made-up project for tests."   # its own "# Name" heading is the title, not prose
    assert [c["text"] for c in page["claims"]] == ["The kickoff is on Monday."]
    assert any(w["ref"] == "https://example.com/alpha" for w in page["whereToCheck"])
    assert page["related"] == [{"id": "beta-team", "name": "Beta Team", "type": "organization"}]
    assert client.get("/capture/pages/no-such-page", headers=_auth(token)).status_code == 404
    # Read-only: the page routes the Mac writes through stay closed to the phone.
    assert client.get("/entities/alpha-project", headers=_auth(token)).status_code == 403
    assert client.post("/capture/pages/alpha-project", headers=_auth(token)).status_code in (403, 405)


def test_revoking_the_phone_ends_its_reading_at_once(server):
    client, master, memory = server
    phone, token = _pair(client, master, "Phone A")
    _alpha_page(memory)
    assert client.get("/capture/pages/alpha-project", headers=_auth(token)).status_code == 200
    assert client.delete(f"/devices/{phone['id']}", headers=_auth(master)).status_code in (200, 204)
    gone = client.get("/capture/pages/alpha-project", headers=_auth(token))
    assert gone.status_code == 401
    assert "Alpha Project" not in gone.text
    assert client.get("/capture/devices", headers=_auth(token)).status_code == 401


def test_last_night_is_readable_by_a_phone(server):
    """D1 (owner 2026-12-03): the phone's Tonight tab asks for the newest read: when, the counts and the pages it
    changed by id and name. The route answers the phone's own token; the Sleep routes still refuse it."""
    client, master, _memory = server
    _, token = _pair(client, master, "Phone A")
    r = client.get("/capture/last-night", headers=_auth(token))
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    if run is not None:   # the synthetic bank may or may not carry a Sleep commit
        assert set(run) == {"ranAt", "conversations", "created", "updated", "pages"}
        assert len(run["pages"]) <= 8
        for page in run["pages"]:
            assert set(page) == {"id", "name", "change"} and page["change"] in {"new", "updated"}
    assert client.get("/sleep/history", headers=_auth(token)).status_code == 403

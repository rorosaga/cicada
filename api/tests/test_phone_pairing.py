"""G212 (owner 2026-10-22): a phone pairs as a capture-only device, the QR carries this machine's tailnet serve of the
backend when the person's own `tailscale serve` gives one, a phone's thought is the person's own words, and a resend
with the same `Idempotency-Key` writes nothing twice. Synthetic bank, placeholder names, no network, and never the
real tailscale CLI."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import device_tokens, markdown_parser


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
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, master, memory
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _pair(client, master, kind=None, name="Example Phone"):
    body = {"kind": kind} if kind else {}
    made = client.post("/devices/pairing", json=body, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": name}).json()
    return made, paired["device"], paired["token"]


def _episodes(memory):
    return {p.stem: markdown_parser.parse(p).frontmatter for p in (memory / "episodes").glob("ep_*.md")}


# --- the capture-only kind --------------------------------------------------------------------------------------------

def test_a_phone_pairs_as_capture_only_by_default_and_reaches_only_its_routes(server):
    client, master, _ = server
    made, device, token = _pair(client, master)
    assert made["kind"] == "capture" and device["kind"] == "capture"
    assert set(made["qr"]) == {"v", "url", "code", "home"}          # what the phone app decodes; `home` is G279's
    for method, path in (("GET", "/graph"), ("GET", "/devices"), ("GET", "/devices/status"), ("GET", "/status"),
                         ("POST", "/tools/call"), ("POST", "/ask"), ("GET", "/agent-api/tokens")):
        assert client.request(method, path, headers=_auth(token), json={}).status_code == 403, path
    assert client.get("/capture/mine", headers=_auth(token)).status_code == 200
    health = client.get("/healthz", headers=_auth(token)).json()
    assert health["status"] == "ok" and health.get("memoryPath") is None   # the open answer, never the path


def test_a_computer_paired_as_full_and_a_device_added_by_hand_keep_every_route(server):
    client, master, _ = server
    _, device, token = _pair(client, master, kind="full", name="laptop")
    assert device["kind"] == "full" and client.get("/graph", headers=_auth(token)).status_code == 200
    added = client.post("/devices", json={"name": "server-b"}, headers=_auth(master)).json()
    assert added["device"]["kind"] == "full"
    assert client.post("/devices/pairing", json={"kind": "root"}, headers=_auth(master)).status_code == 422


def test_an_old_store_reads_every_device_and_code_as_full(tmp_path):
    import sqlite3

    path = tmp_path / "devices.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE devices (id TEXT PRIMARY KEY, name TEXT NOT NULL, token_hash TEXT NOT NULL, "
               "created_at TEXT NOT NULL, revoked_at TEXT, last_used_at TEXT, use_count INTEGER NOT NULL DEFAULT 0)")
    db.execute("INSERT INTO devices VALUES ('abcd1234', 'laptop', 'x', '2026-10-01T00:00:00+00:00', NULL, NULL, 0)")
    db.execute("CREATE TABLE pairings (id TEXT PRIMARY KEY, code_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, "
               "expires_at TEXT NOT NULL, used_at TEXT, cancelled_at TEXT, device_id TEXT)")
    db.commit()
    db.close()
    store = device_tokens.DeviceStore(path)
    assert store.get("abcd1234").kind == "full"
    pairing, code = store.create_pairing(kind="capture")
    assert store.redeem(code, "Phone")[0].kind == "capture"


# --- the tailnet address in the QR -------------------------------------------------------------------------------------

SERVED = {"TCP": {"8443": {"HTTPS": True}},
          "Web": {"mac.example.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8000"}}},
                  "mac.example.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}},
          "AllowFunnel": {"mac.example.ts.net:443": True}}


def test_a_tailnet_serve_of_the_backend_port_is_the_url_and_a_funnelled_one_never_is():
    assert reach.serve_url_for_port(SERVED, 8000) == ("https://mac.example.ts.net:8443", False)
    assert reach.serve_url_for_port(SERVED, 8765) == (None, True)          # the listener's funnel: not the backend
    funnelled = json.loads(json.dumps(SERVED))
    funnelled["AllowFunnel"]["mac.example.ts.net:8443"] = True
    assert reach.serve_url_for_port(funnelled, 8000) == (None, True)
    assert reach.serve_url_for_port({"Web": "nope"}, 8000) == (None, False)


def test_tailnet_backend_reads_the_serve_config_once_bounded_and_read_only():
    seen = []

    def run(argv, **kw):
        seen.append((argv, kw.get("timeout")))
        return type("Done", (), {"returncode": 0, "stdout": json.dumps(SERVED)})()

    found = reach.tailnet_backend(8000, which=lambda n: "/usr/bin/tailscale" if n == "tailscale" else None,
                                  run=run, exists=lambda p: False)
    assert found == reach.TailnetBackend("running", "https://mac.example.ts.net:8443", False)
    assert seen == [(["/usr/bin/tailscale", "funnel", "status", "--json"], 2.0)]
    assert reach.tailnet_backend(8000, which=lambda n: None, exists=lambda p: False).tailscale == "missing"


def test_the_pairing_fills_the_url_from_the_serve_and_says_what_to_run_without_one(server, monkeypatch):
    client, master, _ = server
    monkeypatch.setattr(reach, "tailnet_backend",
                        lambda port, **kw: reach.TailnetBackend("running", "https://mac.example.ts.net:8443"))
    monkeypatch.setattr(reach, "self_check", lambda url, **kw: {"ok": True, "failed": None, "ms": 9})
    made = client.post("/devices/pairing", json={}, headers=_auth(master)).json()
    assert made["qr"]["url"] == "https://mac.example.ts.net:8443" and made["reach"]["serveCommand"] is None
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("running", None, True))
    made = client.post("/devices/pairing", json={}, headers=_auth(master)).json()
    assert made["qr"]["url"] is None and made["reach"]["public"] is True
    assert made["reach"]["serveCommand"].startswith("tailscale serve --bg --https=8443 ")
    given = client.post("/devices/pairing", json={"url": "https://other.example.ts.net"}, headers=_auth(master)).json()
    assert given["qr"]["url"] == "https://other.example.ts.net" and given["reach"] is None


# --- a thought in the person's own words, and Idempotency-Key ---------------------------------------------------------

def test_a_phone_s_thought_is_the_person_s_own_words_with_its_device(server):
    client, master, memory = server
    _, device, token = _pair(client, master)
    sent = client.post("/capture/note", json={"text": "Try the alpha-project idea on Friday.", "title": "Idea"},
                       headers={**_auth(token), "Idempotency-Key": "phone-item-1"})
    assert sent.status_code == 200 and sent.json()["status"] == "created"
    fm = _episodes(memory)[sent.json()["episodeId"]]
    assert fm["origin"] == "phone" and fm["device"] == device["id"] and fm["processed"] is False
    body = (memory / "episodes" / f"{sent.json()['episodeId']}.md").read_text()
    assert "user: Try the alpha-project idea on Friday." in body
    mine = client.get("/capture/mine", headers=_auth(token)).json()["captures"]
    assert [c["id"] for c in mine] == [sent.json()["episodeId"]] and "body" not in json.dumps(mine)


def test_a_resent_note_with_the_same_key_writes_nothing_twice(server):
    client, master, memory = server
    _, _, token = _pair(client, master)
    headers = {**_auth(token), "Idempotency-Key": "phone-item-2"}
    first = client.post("/capture/note", json={"text": "One thought."}, headers=headers).json()
    before = set(_episodes(memory))
    again = client.post("/capture/note", json={"text": "One thought."}, headers=headers).json()
    assert again == first and set(_episodes(memory)) == before
    # Without a key the words are the identity: the same words twice are one episode.
    a = client.post("/capture/note", json={"text": "Same words."}, headers=_auth(token)).json()
    b = client.post("/capture/note", json={"text": "Same words."}, headers=_auth(token)).json()
    assert a["episodeId"] == b["episodeId"]


def test_a_resent_link_with_a_note_writes_no_second_note(server, monkeypatch):
    """The measured gap: a link with a note, resent after the server saved it, wrote one extra "Note on …"."""
    from api.services import media_ingestor

    async def offline_prepare(item, memory_path, client, idx):   # no network: the title is the URL's own
        return await real_prepare(item, memory_path, None, idx)

    real_prepare = media_ingestor.prepare_one
    monkeypatch.setattr(media_ingestor, "prepare_one", offline_prepare)
    monkeypatch.setattr(media_ingestor, "fetch_metadata", None, raising=False)
    client, master, memory = server
    _, device, token = _pair(client, master)
    headers = {**_auth(token), "Idempotency-Key": "phone-item-3"}
    body = {"url": "https://example.com/alpha-notes", "note": "for alpha"}
    first = client.post("/sources/save", json=body, headers=headers)
    assert first.status_code == 200, first.text
    before = set(_episodes(memory))
    again = client.post("/sources/save", json=body, headers=headers)
    assert again.status_code == 200 and again.json() == first.json()
    assert set(_episodes(memory)) == before
    assert any(fm.get("device") == device["id"] for fm in _episodes(memory).values())


def _at_once(send, n=4):
    """``n`` copies of one request in flight together, as the phone's share sheet and its app's outbox can send one
    item at once (cicada-app sync drill, 2026-12-05). One TestClient, so one event loop, as under uvicorn."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    gate = Barrier(n)

    def one(_):
        gate.wait()
        return send()

    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(one, range(n)))


def _slow_lookups(monkeypatch):
    """Each key lookup takes a moment, so the copies are all inside the door before any has written."""
    import time

    from api.services import idempotency

    real = idempotency._lookup

    def slow(*a, **kw):
        time.sleep(0.05)
        return real(*a, **kw)

    monkeypatch.setattr(idempotency, "_lookup", slow)


def test_a_note_sent_at_once_by_the_share_sheet_and_the_app_is_one_note(server, monkeypatch):
    client, master, memory = server
    _, _, token = _pair(client, master)
    _slow_lookups(monkeypatch)
    before = set(_episodes(memory))
    headers = {**_auth(token), "Idempotency-Key": "sheet-item-1"}
    answers = _at_once(lambda: client.post("/capture/note", json={"text": "Shared twice at once.", "id": "sheet-item-1"},
                                           headers=headers))
    assert {a.status_code for a in answers} == {200}
    assert len({json.dumps(a.json(), sort_keys=True) for a in answers}) == 1
    assert len(set(_episodes(memory)) - before) == 1


def test_a_link_with_a_note_sent_at_once_twice_is_one_link_and_one_note(server, monkeypatch):
    from api.services import media_ingestor

    async def offline_prepare(item, memory_path, client, idx):   # no network: the title is the URL's own
        return await real_prepare(item, memory_path, None, idx)

    real_prepare = media_ingestor.prepare_one
    monkeypatch.setattr(media_ingestor, "prepare_one", offline_prepare)
    monkeypatch.setattr(media_ingestor, "fetch_metadata", None, raising=False)
    client, master, memory = server
    _, _, token = _pair(client, master)
    _slow_lookups(monkeypatch)
    before = set(_episodes(memory))
    headers = {**_auth(token), "Idempotency-Key": "sheet-item-2"}
    body = {"url": "https://example.com/shared-at-once", "note": "for alpha",
            "why": {"reasons": ["someday"], "at": "2026-12-01T08:00:00Z"}}
    answers = _at_once(lambda: client.post("/sources/save", json=body, headers=headers))
    assert {a.status_code for a in answers} == {200}, [a.text for a in answers]
    assert len({json.dumps(a.json(), sort_keys=True) for a in answers}) == 1
    assert len(set(_episodes(memory)) - before) == 1   # no second link and no second "Note on …"


def test_a_link_saved_from_the_phone_carries_its_reason(server, monkeypatch):
    """G91 (2026-11-30): the reason is one request with the save — the link's own `saved_why` record, marked as said
    on the phone, dated when the person saved it (an outbox may hold it for days), and never also kept as a note."""
    from datetime import datetime, timedelta, timezone

    from api.services import media_ingestor

    async def offline_prepare(item, memory_path, client, idx):
        meta = media_ingestor.MediaMeta(title="Alpha notes", description="", site="example.com", media_type="article")
        return media_ingestor.PreparedItem(item, meta)

    monkeypatch.setattr(media_ingestor, "prepare_one", offline_prepare)
    client, master, memory = server
    _, _, token = _pair(client, master)
    said = (datetime.now(timezone.utc) - timedelta(days=3)).replace(microsecond=0).isoformat()
    body = {"url": "https://example.com/alpha-reason", "note": "for alpha",
            "why": {"reasons": ["read_later"], "text": "for alpha", "at": said}}
    headers = {**_auth(token), "Idempotency-Key": "phone-item-why"}
    first = client.post("/sources/save", json=body, headers=headers)
    assert first.status_code == 200, first.text
    record = first.json()["savedWhy"]
    assert record["reasons"] == ["read_later"] and record["text"] == "for alpha" and record["via"] == "phone"
    episode = memory / "episodes" / f"{first.json()['episodeId']}.md"
    parsed = markdown_parser.parse(episode)
    assert parsed.frontmatter["saved_why"]["at"] == said and parsed.frontmatter["timestamp"] == said
    assert parsed.frontmatter["processed"] is False
    text = episode.read_text()
    assert "## User note" not in text and text.split("## Why it was saved")[1].count("for alpha") == 1
    assert f"Said {said}.\n" in text   # said as it was saved: one time, never "about a bookmark saved" the same second
    # The same item again is the first answer; the same link later, with another reason, keeps both, and no note.
    assert client.post("/sources/save", json=body, headers=headers).json() == first.json()
    before = set(_episodes(memory))
    later = client.post("/sources/save", json={"url": body["url"], "why": {"text": "also for beta"}},
                        headers={**_auth(token), "Idempotency-Key": "phone-item-why-2"})
    assert later.status_code == 200 and later.json()["message"] == "Already saved. Your reason was kept"
    assert set(_episodes(memory)) == before
    assert len(markdown_parser.parse(episode).frontmatter["saved_why_earlier"]) == 1
    # A reason of taps alone leaves a note a note (the phone sends words past the reason's cap that way).
    tapped = client.post("/sources/save", headers=_auth(token), json={
        "url": "https://example.com/alpha-long", "note": "long words", "why": {"reasons": ["design"]}})
    assert tapped.status_code == 200 and tapped.json()["savedWhy"]["text"] is None
    assert "## User note\nlong words" in (memory / "episodes" / f"{tapped.json()['episodeId']}.md").read_text()
    before = set(_episodes(memory))
    # Nothing to say and an unknown reason are refused before anything is written. A time still to come (a phone whose
    # clock runs ahead) is not: a queued save has one body forever, so it lands, dated by its arrival.
    for why in ({}, {"reasons": ["nope"]}):
        refused = client.post("/sources/save", json={"url": "https://example.com/alpha-refused", "why": why},
                              headers=_auth(token))
        assert refused.status_code == 422, refused.text
    assert set(_episodes(memory)) == before
    # The master token's save (the Mac's own paste field) is not "the phone".
    mac = client.post("/sources/save", json={"url": "https://example.com/alpha-mac", "why": {"text": "mine"}},
                      headers=_auth(master))
    assert mac.status_code == 200 and mac.json()["savedWhy"].get("via") is None


def test_keys_are_per_sender_and_live_outside_the_bank(server, tmp_path):
    client, master, memory = server
    _, _, token = _pair(client, master)
    _, _, other = _pair(client, master, name="Other Phone")
    one = client.post("/capture/note", json={"text": "A."}, headers={**_auth(token), "Idempotency-Key": "k-1"}).json()
    two = client.post("/capture/note", json={"text": "B."}, headers={**_auth(other), "Idempotency-Key": "k-1"}).json()
    assert one["episodeId"] != two["episodeId"]
    assert (tmp_path / "home" / "idempotency" / "keys.db").exists()
    assert not any("idempotency" in str(p) for p in memory.rglob("*"))


def test_a_replay_after_a_bank_switch_runs_in_the_bank_now_open(tmp_path, monkeypatch):
    """Keys are scoped by bank too: the same key after a switch never answers with the other bank's episode id."""
    from api import config
    from api.main import app
    from api.services import bank_registry

    root = tmp_path / "bank-root"
    root.mkdir()
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("missing", None))
    config.get_settings.cache_clear()
    bank_registry.scaffold_bank(root)
    bank_registry.create_bank(root, "beta", seed_owner=False)
    from api.services.auth import get_token

    master = get_token()
    try:
        with TestClient(app) as client:
            _, _, token = _pair(client, master)
            headers = {**_auth(token), "Idempotency-Key": "phone-item-9"}
            first = client.post("/capture/note", json={"text": "Before the switch."}, headers=headers).json()
            assert client.post("/banks/beta/activate", headers=_auth(master)).status_code == 200
            again = client.post("/capture/note", json={"text": "Before the switch."}, headers=headers).json()
            beta = bank_registry.bank_dir(root, "beta")
            assert again["status"] == "created"
            assert (beta / "episodes" / f"{again['episodeId']}.md").exists()
            replay = client.post("/capture/note", json={"text": "Before the switch."}, headers=headers).json()
            assert replay == again and first["episodeId"]
    finally:
        config.get_settings.cache_clear()


def test_a_door_pairing_redeems_only_its_own_code(tmp_path):
    """Ruling 51f: the one-time secret a door pairing carries lets in a redeem of that pairing's code alone."""
    store = device_tokens.DeviceStore(tmp_path / "devices.db")
    mine, my_code = store.create_pairing(kind="capture")
    other, other_code = store.create_pairing(kind="capture")
    with pytest.raises(KeyError):
        store.redeem(other_code, "Phone", pairing_id=mine.id)
    device, _token = store.redeem(my_code, "Phone", pairing_id=mine.id)
    assert device.kind == "capture"
    assert store.redeem(other_code, "Other phone")[0].kind == "capture"      # the other code still waits

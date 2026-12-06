"""2026-11-30: `GET /capture/queue` — a paired phone's read-only view of what waits for tonight's Sleep. Counts per
source (the same rows `GET /sleep/queue` gives the Mac, one shared selection), the asking device's OWN waiting items,
and the older saves' count. The line a capture-only token keeps: another device's or source's item never appears as an
id, a title, a link or a time. Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.services import auth, history_index, markdown_parser


@pytest.fixture
def server(tmp_path, monkeypatch):
    from api import config
    from api.main import app
    from api.routers import devices as devices_router

    monkeypatch.setattr(devices_router, "_WRONG_CODES", None)   # the /pair bucket is process-wide
    memory = _bank(tmp_path)
    (memory / "episodes" / "ep_2026-09-01_001.md").unlink()   # the synthetic bank's own waiting item: not this test's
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


def _episode(memory, n, title, *, origin, device=None, processed=False, url=None, day="2026-11-29", **extra):
    ep_id = f"ep_{day}_{n:03d}"
    fm = {"id": ep_id, "timestamp": f"{day}T10:{n:02d}:00Z", "title": title, "source": origin, "origin": origin,
          "processed": processed, **extra}
    if device:
        fm["device"] = device
    if url:
        fm["url"] = url
    markdown_parser.write(memory / "episodes" / f"{ep_id}.md", fm, "user: A synthetic line.\n")
    return ep_id


@pytest.fixture
def bank(server):
    client, master, memory = server
    mine, mine_token = _pair(client, master, "Phone A")
    other, other_token = _pair(client, master, "Phone B")
    ids = {
        "a_note": _episode(memory, 1, "Alpha note from phone A", origin="phone", device=mine["id"]),
        "a_link": _episode(memory, 2, "Alpha link from phone A", origin="phone", device=mine["id"],
                           url="https://example.com/alpha-a"),
        "b_note": _episode(memory, 3, "BETA-SECRET note from phone B", origin="phone", device=other["id"],
                           url="https://example.com/beta-secret"),
        "chat_1": _episode(memory, 4, "GAMMA-SECRET chat", origin="claude_code"),
        "chat_2": _episode(memory, 5, "DELTA-SECRET chat", origin="claude_code"),
        "chat_3": _episode(memory, 6, "EPSILON-SECRET chat", origin="claude_code"),
        "read": _episode(memory, 7, "ZETA-SECRET already read", origin="claude_code", processed=True),
        "pile": _episode(memory, 8, "ETA-SECRET older save", origin="x-likes", processed=True,
                         processed_by=history_index.INDEXED_BY, url="https://example.com/eta-secret"),
    }
    return client, master, memory, mine, mine_token, other_token, ids


def test_a_capture_token_is_admitted_and_the_route_is_in_the_set():
    assert ("GET", "/capture/queue") in auth.CAPTURE_ROUTES
    assert ("POST", "/capture/queue") not in auth.CAPTURE_ROUTES


def test_counts_per_source_with_its_own_marked_and_the_older_saves_counted(bank):
    client, _, _, _, token, _, ids = bank
    got = client.get("/capture/queue", headers=_auth(token))
    assert got.status_code == 200
    body = got.json()
    assert set(body) == {"total", "sources", "mine", "items", "kept", "keptPerNight"}
    assert body["total"] == 6 and body["kept"] == 1 and body["keptPerNight"] == history_index.SAVES_PER_DAY
    # Largest first; ties by key. Another source's count is a number, nothing more.
    assert body["sources"] == [{"origin": "claude_code", "count": 3, "mine": 0},
                               {"origin": "phone", "count": 3, "mine": 2}]
    assert {m["id"] for m in body["mine"]} == {ids["a_note"], ids["a_link"]}
    link = next(m for m in body["mine"] if m["id"] == ids["a_link"])
    assert link == {"id": ids["a_link"], "title": "Alpha link from phone A", "url": "https://example.com/alpha-a",
                    "timestamp": "2026-11-29T10:02:00Z", "state": "waiting", "origin": "phone",
                    "waitingSince": "2026-11-29T10:02:00+00:00"}
    assert [m["id"] for m in body["mine"]] == [ids["a_link"], ids["a_note"]]   # newest first


def test_it_never_leaks_a_link_a_preview_or_an_item_that_is_not_waiting(bank):
    client, _, _, _, token, other_token, ids = bank
    text = client.get("/capture/queue", headers=_auth(token)).text
    # Ruling 101: another device's or source's waiting TITLE is shown; its link, its words and what is not waiting are not.
    for secret in ("beta-secret", "eta-secret", "A synthetic line", ids["read"], ids["pile"], "ZETA-SECRET",
                   "ETA-SECRET older save"):
        assert secret not in text, secret
    assert text.count("https://") == 1 and "https://example.com/alpha-a" in text   # only its own link, in `mine`
    # The other phone sees its own link and not the first phone's.
    other = client.get("/capture/queue", headers=_auth(other_token))
    assert [m["id"] for m in other.json()["mine"]] == [ids["b_note"]]
    assert "alpha-a" not in other.text and "beta-secret" in other.text
    assert other.json()["sources"] == [{"origin": "claude_code", "count": 3, "mine": 0},
                                       {"origin": "phone", "count": 3, "mine": 1}]


def test_items_lists_every_waiting_item_newest_first_with_its_sender_and_marker(bank):
    client, _, memory, _, token, _, ids = bank
    items = client.get("/capture/queue", headers=_auth(token)).json()["items"]
    assert [i["id"] for i in items] == [ids["chat_3"], ids["chat_2"], ids["chat_1"], ids["b_note"], ids["a_link"],
                                         ids["a_note"]]
    by = {i["id"]: i for i in items}
    assert by[ids["a_link"]] == {"id": ids["a_link"], "title": "Alpha link from phone A", "origin": "phone",
                                 "state": "waiting", "reason": None, "attempts": 0, "change": "new",
                                 "waitingSince": "2026-11-29T10:02:00+00:00", "device": "Phone A"}
    assert by[ids["b_note"]]["device"] == "Phone B" and by[ids["b_note"]]["title"] == "BETA-SECRET note from phone B"
    assert by[ids["chat_1"]]["device"] and by[ids["chat_1"]]["device"] not in ("Phone A", "Phone B")   # this computer
    assert all(set(i) == {"id", "title", "origin", "state", "reason", "attempts", "change", "waitingSince", "device"}
               for i in items)
    assert ids["read"] not in by and ids["pile"] not in by


def test_the_change_marker_and_the_macs_queue_agree(bank):
    client, master, memory, _, token, _, ids = bank
    path = memory / "episodes" / f"{ids['chat_2']}.md"
    got = markdown_parser.parse(path)
    markdown_parser.write(path, {**got.frontmatter, "source_deleted_at": "2026-11-30T09:00:00Z"}, got.body)
    phone = {i["id"]: i for i in client.get("/capture/queue", headers=_auth(token)).json()["items"]}
    mac = {i["id"]: i for i in client.get("/sleep/episodes", params={"limit": 200}, headers=_auth(master)).json()}
    assert phone[ids["chat_2"]]["change"] == "removed"
    for ep_id, row in phone.items():
        if ep_id in mac:
            assert row["change"] == mac[ep_id]["change"], ep_id


def test_the_counts_are_the_macs_queue_for_the_same_bank(bank):
    client, master, _, _, token, _, _ = bank
    mac = client.get("/sleep/queue", params={"limit": 200}, headers=_auth(master)).json()
    phone = client.get("/capture/queue", headers=_auth(token)).json()
    assert phone["total"] == mac["total"] and phone["kept"] == mac["kept"]
    assert phone["keptPerNight"] == mac["keptPerNight"]
    by_origin: dict[str, int] = {}
    for item in mac["items"]:
        by_origin[item["origin"]] = by_origin.get(item["origin"], 0) + 1
    assert {s["origin"]: s["count"] for s in phone["sources"]} == by_origin
    states = {i["id"]: i["state"] for i in mac["items"]}
    assert all(states[m["id"]] == m["state"] for m in phone["mine"])
    assert {i["id"]: i["state"] for i in phone["items"]} == states


def test_a_running_sleeps_states_and_a_parked_item_are_the_macs(bank, monkeypatch):
    from api.services import sleep_parked

    client, master, memory, _, token, _, ids = bank
    monkeypatch.setattr(sleep_parked, "valid", lambda mp: {ids["a_note"]: {"reason": "timed_out", "attempts": 2}})
    mac = {i["id"]: i for i in client.get("/sleep/queue", headers=_auth(master)).json()["items"]}
    phone = {m["id"]: m for m in client.get("/capture/queue", headers=_auth(token)).json()["mine"]}
    assert mac[ids["a_note"]]["state"] == "parked" and phone[ids["a_note"]]["state"] == "parked"
    assert phone[ids["a_link"]]["state"] == "waiting"


def test_an_empty_bank_answers_zeroes(server):
    client, master, _ = server
    _, token = _pair(client, master, "Phone A")
    assert client.get("/capture/queue", headers=_auth(token)).json() == {
        "total": 0, "sources": [], "mine": [], "items": [], "kept": 0, "keptPerNight": history_index.SAVES_PER_DAY}


def test_the_masters_token_has_no_captures_of_its_own_and_every_other_route_stays_refused(bank):
    client, master, _, _, token, _, _ = bank
    assert client.get("/capture/queue", headers=_auth(master)).status_code == 400
    assert client.get("/capture/queue").status_code == 401
    for method, path in (("GET", "/sleep/queue"), ("GET", "/sleep/episodes"), ("GET", "/sleep/kept"),
                         ("GET", "/sleep/status"), ("POST", "/capture/queue"), ("GET", "/graph"),
                         ("GET", "/devices")):
        assert client.request(method, path, headers=_auth(token), json={}).status_code in (403, 405), path
    assert json.loads(client.get("/healthz", headers=_auth(token)).text).get("memoryPath") is None

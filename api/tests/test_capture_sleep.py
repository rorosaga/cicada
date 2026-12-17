"""Phone parity (6 Dec): `GET /capture/sleep` — Sleep's state for a paired phone's room and Queue. The phone token
reaches it and is still refused the Mac's `/sleep/status` beside it; counts and words only (no title, no error text);
the mood and sky come from `sleep_mood`. Synthetic bank, placeholder names, no network."""
from __future__ import annotations

import time

from test_capture_queue import _auth, _episode, _pair, bank, server  # noqa: F401 (fixtures)

from api.services import auth, sleep_cycle

KEYS = {"status", "stage", "paused", "cancelled", "error", "run", "lastCycleAt", "scheduleOn", "unprocessed",
        "restedPercent", "mood", "sky", "drain", "cancelling", "canContinue", "continueWaits"}


def test_the_route_is_exact_in_the_phones_list():
    assert ("GET", "/capture/sleep") in auth.CAPTURE_ROUTES
    assert auth.capture_route("GET", "/capture/sleep")
    assert not auth.capture_route("POST", "/capture/sleep")
    assert not auth.capture_route("GET", "/capture/sleep/x")


def test_idle_with_a_queue_reads_and_names_nothing(bank):
    client, master, _, _, token, _, _ = bank
    got = client.get("/capture/sleep", headers=_auth(token))
    assert got.status_code == 200
    body = got.json()
    assert set(body) == KEYS
    assert body["status"] == "idle" and body["run"] is None and body["stage"] is None
    assert body["unprocessed"] >= 6 and body["mood"] in ("reading", "hungry") and body["sky"] == "none"
    assert "SECRET" not in got.text and "Alpha" not in got.text
    # The neighbours stay the Mac's.
    for method, path in (("GET", "/sleep/status"), ("POST", "/capture/sleep"), ("GET", "/sleep/queue")):
        assert client.request(method, path, headers=_auth(token), json={}).status_code in (403, 405), path
    assert client.get("/capture/sleep").status_code == 401
    assert client.get("/capture/sleep", headers=_auth(master)).status_code == 200


def test_a_running_cycle_is_sleeping_with_mist_and_counts_per_source(bank, monkeypatch):
    client, _, _, _, token, _, _ = bank
    state = sleep_cycle.get_sleep_state()
    monkeypatch.setattr(state, "status", "running")
    monkeypatch.setattr(state, "stage", 0)
    monkeypatch.setattr(state, "error", "a failure text the phone never sees")
    monkeypatch.setattr(state, "queue_by_origin", {"phone": 2, "claude_code": 3})
    monkeypatch.setattr(state, "read_by_origin", {"claude_code": 1})
    body = client.get("/capture/sleep", headers=_auth(token)).json()
    assert body["mood"] == "sleeping" and body["sky"] == "mist" and body["stage"] == 1
    assert body["run"] == {"read": 1, "total": 5, "perSource": [{"origin": "claude_code", "read": 1, "total": 3},
                                                                 {"origin": "phone", "read": 0, "total": 2}]}
    assert body["error"] is True and "failure text" not in str(body)


def test_a_cycle_that_just_ended_cheers_and_a_cancelled_one_does_not(bank, monkeypatch):
    client, _, _, _, token, _, _ = bank
    state = sleep_cycle.get_sleep_state()
    monkeypatch.setattr(state, "status", "idle")
    monkeypatch.setattr(state, "error", None)
    monkeypatch.setattr(state, "finished_monotonic", time.monotonic() - 1)
    body = client.get("/capture/sleep", headers=_auth(token)).json()
    assert (body["mood"], body["sky"]) == ("digesting", "cheer")
    monkeypatch.setattr(sleep_cycle, "cancelled_is_visible", lambda *a, **k: True)
    body = client.get("/capture/sleep", headers=_auth(token)).json()
    assert body["sky"] == "none" and body["cancelled"] is True
    monkeypatch.setattr(state, "finished_monotonic", time.monotonic() - 7)


def test_an_empty_bank_is_happy(server):
    client, master, _ = server
    _, token = _pair(client, master, "Phone A")
    body = client.get("/capture/sleep", headers=_auth(token)).json()
    assert body["unprocessed"] == 0 and body["mood"] == "happy" and body["sky"] == "none"

"""Phone parity slice 3 (6 Dec, ruling 102): Sleep's run buttons from a paired phone. Exactly four POST routes join the
phone's list (`/sleep/trigger`, `/sleep/cancel`, `/sleep/run/end`, `/sleep/parked/retry`), the Mac's own handlers answer
them, the log says the phone pressed, and every neighbour is still the Mac's. `/capture/sleep` carries what the buttons
need (`drain`, `cancelling`, `canContinue`). Synthetic bank, a stubbed run, no engine and no network."""
from __future__ import annotations

import time

import pytest
from loguru import logger
from test_capture_queue import _auth, _episode, _pair, server  # noqa: F401 (fixtures)

from api.routers import sleep as sleep_router
from api.services import auth, sleep_cycle, sleep_drain, sleep_paused, sleep_parked

ROUTES = (("POST", "/sleep/trigger"), ("POST", "/sleep/cancel"), ("POST", "/sleep/run/end"),
          ("POST", "/sleep/parked/retry"))
#: The Mac's other Sleep writes: still 403 to a phone until the owner lists them (slice 5).
NEIGHBOURS = (("PUT", "/sleep/schedule"), ("PUT", "/sleep/run-options"), ("PUT", "/sleep/engine"),
              ("POST", "/sleep/engine/models/refresh"), ("DELETE", "/sleep/episodes/ep_2026-11-29_001"),
              ("POST", "/sleep/trigger/x"), ("GET", "/sleep/status"))


@pytest.fixture
def phone(server, monkeypatch):
    client, master, memory = server
    device, token = _pair(client, master, "Phone A")
    started = []

    async def fake_run(settings, cycle_id, **kw):   # the background task: no engine, nothing read
        started.append((cycle_id, kw))

    monkeypatch.setattr(sleep_router, "run", fake_run)
    state = sleep_cycle.get_sleep_state()
    saved = dict(state.__dict__)
    state.status, state.cancel_requested, state.drain_run, state.drain = "idle", False, False, None
    yield client, master, memory, device, token, started
    sleep_paused.clear(memory)
    state.__dict__.update(saved)


@pytest.fixture
def caplog():
    """The backend logs through loguru: this is what its log would hold."""
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(m.record["message"]), level="INFO")
    yield lines
    logger.remove(sink)


def _says_phone(lines, device, what):
    return f"Sleep: {what} from the phone (device {device['id']})" in lines


def test_the_four_routes_are_exact_and_the_neighbours_stay_refused(phone):
    client, master, _, _, token, _ = phone
    for method, path in ROUTES:
        assert (method, path) in auth.CAPTURE_ROUTES and auth.capture_route(method, path)
        assert not auth.capture_route("GET" if method == "POST" else "POST", path)
    for method, path in NEIGHBOURS:
        assert not auth.capture_route(method, path), path
        got = client.request(method, path, headers=_auth(token), json={})
        assert got.status_code in (403, 404, 405) and (got.status_code != 404 or path.endswith("/x")), (path, got.text)
        if path != "/sleep/trigger/x":
            assert got.status_code in (403, 405), path
    assert client.post("/sleep/trigger").status_code == 401   # no token, no run


def test_read_now_from_the_phone_starts_a_run_and_the_log_says_so(phone, caplog):
    client, _, _, device, token, started = phone
    got = client.post("/sleep/trigger", headers=_auth(token))
    assert got.status_code == 200 and got.json()["status"] == "started"
    assert len(started) == 1 and started[0][1]["user_triggered"] is True and started[0][1]["drain"] is True
    assert _says_phone(caplog, device, "read now")
    assert client.get("/capture/sleep", headers=_auth(token)).json()["status"] == "running"
    # A second press while it runs is the Mac's honest answer, not a second run.
    assert client.post("/sleep/trigger", headers=_auth(token)).json()["status"] == "already_running"
    assert len(started) == 1


def test_the_master_token_leaves_no_phone_stamp(phone, caplog):
    client, master, _, device, _, _ = phone
    assert client.post("/sleep/trigger", headers=_auth(master)).json()["status"] == "started"
    assert not any("from the phone" in m for m in caplog)


def test_pause_from_the_phone_is_the_macs_cooperative_cancel(phone, caplog):
    client, _, _, device, token, _ = phone
    state = sleep_cycle.get_sleep_state()
    assert client.post("/sleep/cancel", headers=_auth(token)).json()["status"] == "not_running"   # idempotent
    state.status, state.drain_run = "running", True
    body = client.get("/capture/sleep", headers=_auth(token)).json()
    assert body["drain"] is True and body["cancelling"] is False
    assert client.post("/sleep/cancel", headers=_auth(token)).json()["status"] == "cancelling"
    assert _says_phone(caplog, device, "pause or cancel")
    body = client.get("/capture/sleep", headers=_auth(token)).json()
    assert body["cancelling"] is True and body["drain"] is True
    state.drain_run = False
    assert client.get("/capture/sleep", headers=_auth(token)).json()["drain"] is False   # a plain cycle: Cancel


def _pause(memory, ids, **stop):
    ds = sleep_drain.DrainState(drain_id="sleep_p", frozen_ids=ids, batch_size=25)
    sleep_paused.save(memory, sleep_paused.build(ds, phase="paused", stop=sleep_drain.DrainStop(**stop)))


def test_continue_and_end_this_run_from_the_phone(phone, caplog):
    client, _, memory, device, token, started = phone
    ids = [_episode(memory, n, f"Waiting {n}", origin="claude_code") for n in (1, 2, 3)]
    _pause(memory, ids, reason="cancelled")
    body = client.get("/capture/sleep", headers=_auth(token)).json()
    assert body["paused"] is True and body["canContinue"] is True
    got = client.post("/sleep/trigger", headers=_auth(token), json={"continue": True})
    assert got.json()["message"] == "Sleep run resumed" and started[0][1]["continue_from"]["run_id"] == "sleep_p"
    assert _says_phone(caplog, device, "continue")
    sleep_cycle.get_sleep_state().status = "idle"
    assert client.post("/sleep/run/end", headers=_auth(token)).json()["status"] == "ended"
    assert _says_phone(caplog, device, "end this run")
    assert sleep_paused.get_paused(memory) is None
    assert client.get("/capture/sleep", headers=_auth(token)).json()["paused"] is False
    assert client.post("/sleep/run/end", headers=_auth(token)).json()["status"] == "none"


def test_continue_waits_for_a_weekly_limits_reset(phone):
    client, _, memory, _, token, _ = phone
    ids = [_episode(memory, 1, "Waiting", origin="claude_code")]
    _pause(memory, ids, reason="plan_limit", limit="seven_day", resets_at=int(time.time()) + 3600)
    body = client.get("/capture/sleep", headers=_auth(token)).json()
    assert body["paused"] is True and body["canContinue"] is True and body["continueWaits"] is True
    sleep_paused.clear(memory)
    _pause(memory, ids, reason="plan_limit", limit="seven_day", resets_at=int(time.time()) - 5)
    assert client.get("/capture/sleep", headers=_auth(token)).json()["continueWaits"] is False


def test_retry_from_the_phone_reads_only_the_parked_ones(phone, caplog):
    client, _, memory, device, token, started = phone
    ids = [_episode(memory, n, f"Parked {n}", origin="claude_code") for n in (1, 2)]
    sleep_parked.park(memory, ids[0], "timed_out", 2)
    got = client.post("/sleep/parked/retry", headers=_auth(token), json={"ids": [ids[0]]})
    assert got.json()["status"] == "started" and started[0][1]["only_ids"] == [ids[0]]
    assert _says_phone(caplog, device, "retry")
    sleep_cycle.get_sleep_state().status = "idle"
    assert client.post("/sleep/parked/retry", headers=_auth(token)).json()["status"] == "nothing_parked"

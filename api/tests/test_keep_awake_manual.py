"""G243, the manual keep-awake (owner 2026-11-30: their own `caffeinate -dimsu`, built in, from the menu bar): its own
lease beside the Sleep hold, never outlasting the person's choice, kept across a backend restart, always let go."""
from __future__ import annotations

import subprocess
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api import main
from api.services import keep_awake, machine_power
from api.services.machine_power import AC, BATTERY, NOMINAL, Power
from api.tests._modes import has_mode

needs_caffeinate = pytest.mark.skipif(not keep_awake.available(), reason="needs macOS caffeinate")


@pytest.fixture(autouse=True)
def _clean():
    keep_awake.reset_for_tests()
    machine_power.reset_for_tests()
    keep_awake.manual_stop()
    yield
    keep_awake.manual_stop()
    keep_awake.reset_for_tests()


def _args(proc) -> str:
    return subprocess.run(["ps", "-o", "args=", "-p", str(proc.pid)], capture_output=True, text=True).stdout


def test_when_each_choice_ends():
    tz = timezone(timedelta(hours=1))
    evening = datetime(2026, 11, 30, 22, 30, tzinfo=tz)
    assert keep_awake.manual_until("until_off", evening) is None
    assert keep_awake.manual_until("1h", evening) == evening + timedelta(hours=1)
    assert keep_awake.manual_until("4h", evening) == evening + timedelta(hours=4)
    assert keep_awake.manual_until("morning", evening) == datetime(2026, 12, 1, 8, 0, tzinfo=tz)
    small_hours = datetime(2026, 12, 1, 2, 0, tzinfo=tz)
    assert keep_awake.manual_until("morning", small_hours) == datetime(2026, 12, 1, 8, 0, tzinfo=tz)
    with pytest.raises(ValueError):
        keep_awake.manual_until("forever", evening)


def test_the_choice_is_kept_outside_every_bank_and_a_spent_one_reads_as_off(monkeypatch):
    monkeypatch.setattr(keep_awake, "apply_manual", lambda: True)
    state = keep_awake.manual_start("4h", screen_on=False)
    assert keep_awake.manual_state() == state and state["screen_on"] is False and state["until"]
    path = keep_awake._manual_path()
    assert path.exists() and has_mode(path, 0o600)
    later = datetime.now().astimezone() + timedelta(hours=5)
    assert keep_awake.manual_state(now=later) is None
    keep_awake.manual_stop()
    assert keep_awake.manual_state() is None and not path.exists()
    keep_awake.manual_stop()   # twice is fine


def test_the_words():
    now = datetime.now().astimezone()
    assert keep_awake.manual_words(None) is None
    assert keep_awake.manual_words({"until": None, "screen_on": True}) == "Kept awake by you · until you turn it off"
    until = (now + timedelta(hours=3, minutes=12, seconds=30)).isoformat()
    assert keep_awake.manual_words({"until": until, "screen_on": True}, now=now) == "Kept awake by you · 3 h 12 m left"
    soon = (now + timedelta(minutes=7, seconds=10)).isoformat()
    assert keep_awake.manual_words({"until": soon, "screen_on": True}, now=now) == "Kept awake by you · 7 m left"
    battery = Power(sleeps=True, source=BATTERY, charge=60, lid_closed=False, thermal=NOMINAL)
    assert keep_awake.manual_words({"until": None, "screen_on": True}, battery).endswith(
        "on battery, plugging in is recommended")


@needs_caffeinate
def test_the_screen_choice_is_the_display_flag_and_a_change_leaves_no_gap(monkeypatch):
    monkeypatch.setattr(machine_power, "read", lambda **_: Power(sleeps=True, source=AC, lid_closed=False))
    keep_awake.manual_start("until_off", screen_on=True)
    first = keep_awake._manual_proc
    assert keep_awake.manual_holding() and " -d " in _args(first) and " -w " in _args(first)
    order = []
    real_stop = keep_awake._stop
    monkeypatch.setattr(keep_awake, "asserting", lambda pid: order.append(("look", pid)) or True)
    monkeypatch.setattr(keep_awake, "_stop", lambda p: (order.append(("stop", p.pid if p else None)), real_stop(p)))
    keep_awake.manual_start("until_off", screen_on=False)
    second = keep_awake._manual_proc
    assert second is not first and " -d " not in _args(second)
    assert order[:2] == [("look", second.pid), ("stop", first.pid)], "the new lease asserts before the old one ends"
    keep_awake.manual_stop()
    assert not keep_awake.manual_holding() and second.poll() is not None


@needs_caffeinate
def test_a_timed_lease_never_outlasts_the_choice(monkeypatch):
    monkeypatch.setattr(machine_power, "read", lambda **_: Power(sleeps=True, source=AC, lid_closed=False))
    monkeypatch.setattr(keep_awake, "manual_until", lambda choice, now=None: (now or datetime.now().astimezone())
                        + timedelta(minutes=2))
    keep_awake.manual_start("1h")
    args = _args(keep_awake._manual_proc).split()
    assert int(args[args.index("-t") + 1]) <= 120
    assert keep_awake.apply_manual(), "a lease that already reaches the end is not renewed"
    proc = keep_awake._manual_proc
    assert keep_awake.apply_manual() and keep_awake._manual_proc is proc


@needs_caffeinate
def test_it_coexists_with_the_sleep_hold(monkeypatch):
    monkeypatch.setattr(machine_power, "read", lambda **_: Power(sleeps=True, source=AC, lid_closed=False))
    assert keep_awake.apply(True, keep_awake.RUN)
    keep_awake.manual_start("1h")
    assert keep_awake.holding() and keep_awake.manual_holding() and keep_awake._proc is not keep_awake._manual_proc
    keep_awake.manual_stop()
    assert keep_awake.holding() and not keep_awake.manual_holding(), "turning yours off leaves Sleep's alone"
    keep_awake.manual_start("1h")
    keep_awake.apply(True, None)
    assert not keep_awake.holding() and keep_awake.manual_holding(), "and Sleep letting go leaves yours"


@needs_caffeinate
def test_a_restart_picks_the_choice_up_and_a_spent_one_lets_go(monkeypatch):
    monkeypatch.setattr(machine_power, "read", lambda **_: Power(sleeps=True, source=AC, lid_closed=False))
    keep_awake.manual_start("4h")
    keep_awake._drop_manual("restart")          # as if the backend restarted: the lease died with it
    assert not keep_awake.manual_holding()
    assert keep_awake.apply_manual() and keep_awake.manual_holding(), "the watch takes it again"
    later = datetime.now().astimezone() + timedelta(hours=5)
    monkeypatch.setattr(keep_awake, "manual_state", lambda now=None: None)
    assert not keep_awake.apply_manual() and not keep_awake.manual_holding()
    assert later  # spent: let go


def test_the_routes(monkeypatch):
    monkeypatch.setattr(keep_awake, "apply_manual", lambda: True)
    monkeypatch.setattr(keep_awake, "available", lambda: True)
    client = TestClient(main.app)
    assert client.post("/caffeinate/manual", json={"for": "forever"}).status_code == 422
    body = client.post("/caffeinate/manual", json={"for": "4h", "screenOn": False}).json()
    assert body["manual"]["on"] and body["manual"]["screenOn"] is False and body["manual"]["until"]
    assert body["lines"][0].startswith("Kept awake by you · ")
    assert client.get("/sleep/caffeinate").json()["manual"]["on"]
    changed = client.put("/caffeinate/manual", json={"screenOn": True}).json()
    assert changed["manual"]["screenOn"] is True and changed["manual"]["until"] == body["manual"]["until"]
    off = client.delete("/caffeinate/manual").json()
    assert off["manual"] == {"on": False, "until": None, "screenOn": False, "words": "", "onBattery": False}
    assert client.put("/caffeinate/manual", json={"screenOn": True}).status_code == 409

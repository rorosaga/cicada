"""G243, Caffeinate: the hold is taken only when the person's switch is on, decided by the machine's power, and always
let go — by the run, by the process ending, and by its own expiry."""
from __future__ import annotations

import subprocess
import time

import pytest

from api.services import keep_awake, machine_power, sleep_run_prefs
from api.services.machine_power import AC, BATTERY, CRITICAL, NOMINAL, UNKNOWN, Power


class _Reg:
    def __init__(self):
        self.p = {}

    def prefs(self):
        return self.p

    def set_pref(self, key, field, value):
        e = self.p.setdefault(key, {})
        if value is None:
            e.pop(field, None)
        else:
            e[field] = value


@pytest.fixture(autouse=True)
def _clean():
    keep_awake.reset_for_tests()
    machine_power.reset_for_tests()
    yield
    keep_awake.reset_for_tests()
    machine_power.reset_for_tests()


def _mac(**kw) -> Power:
    return Power(sleeps=True, **{"source": AC, "charge": 80, "lid_closed": False, "thermal": NOMINAL, **kw})


def test_off_by_default_and_only_an_explicit_true_turns_it_on():
    reg = _Reg()
    assert sleep_run_prefs.load(reg).keep_awake is False
    reg.p["sleep-run"] = {"keep_awake": "yes"}
    assert sleep_run_prefs.load(reg).keep_awake is False
    sleep_run_prefs.write(reg, keep_awake=True)
    assert sleep_run_prefs.load(reg).keep_awake is True
    sleep_run_prefs.write(reg, keep_awake=False)
    assert sleep_run_prefs.load(reg).keep_awake is False


def test_what_the_machines_power_decides():
    d = keep_awake.decide
    assert d(_mac(), holding=False).hold
    assert d(_mac(lid_closed=True), holding=False).hold, "lid closed on power: the hold is asked for"
    # On battery: only with the lid open, from 50% up, and let go below 25% once holding.
    assert d(_mac(source=BATTERY, charge=50), holding=False).state == keep_awake.ON_BATTERY
    assert not d(_mac(source=BATTERY, charge=49), holding=False).hold
    assert d(_mac(source=BATTERY, charge=25), holding=True).hold
    low = d(_mac(source=BATTERY, charge=24), holding=True)
    assert not low.hold and low.state == keep_awake.WAITS_POWER and "24%" in low.words
    closed = d(_mac(source=BATTERY, charge=100, lid_closed=True), holding=True)
    assert not closed.hold and closed.words == "Lid closed: needs power"
    assert not d(_mac(source=BATTERY, charge=None), holding=False).hold
    # Critical heat lets go even on power.
    assert d(_mac(thermal=CRITICAL), holding=True).state == keep_awake.COOLING
    # A source that could not be read asks only for the hold macOS honours on power.
    assert d(_mac(source=UNKNOWN), holding=False).flags == ("-s",)


def test_every_hold_expires_by_itself_and_dies_with_the_backend():
    args = keep_awake.argv(123)
    assert args[-2:] == ["-w", "123"], "tied to the backend process"
    assert args[args.index("-t") + 1] == str(keep_awake.LEASE_S), "and to a timeout nothing has to fire"
    assert "-d" not in args and "-u" not in args and "-m" not in args, "never the display, the disk or user activity"


def test_parsers_read_what_macos_prints():
    batt = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t48%; discharging; 1:41 remaining present: true"
    assert machine_power.parse_batt(batt) == (BATTERY, 48)
    assert machine_power.parse_batt("Now drawing from 'AC Power'\n") == (AC, None)   # a desktop
    assert machine_power.parse_batt("") == (UNKNOWN, None)
    assert machine_power.parse_lid('  "AppleClamshellState" = Yes\n') is True
    assert machine_power.parse_lid('  "AppleClamshellState" = No\n') is False
    assert machine_power.parse_lid("") is None
    assert [machine_power.thermal_name(n) for n in (0, 1, 2, 3, 4, None)] == [
        "nominal", "fair", "serious", "critical", "critical", "unknown"]


@pytest.mark.skipif(not keep_awake.available(), reason="needs macOS caffeinate")
def test_a_run_holds_and_its_end_lets_go(monkeypatch):
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac())
    assert keep_awake.acquire("t1") and keep_awake.holding("t1")
    pid = keep_awake._proc.pid
    out = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True).stdout
    assert " -t " in out and " -w " in out, out
    assert keep_awake.acquire("t1"), "idempotent"
    assert keep_awake._proc.pid == pid, "a fresh lease is not replaced"
    keep_awake.release("t1")
    assert not keep_awake.holding()
    keep_awake.release("t1")  # twice is fine
    assert [e["event"] for e in keep_awake.events()] == ["held", "released"]


@pytest.mark.skipif(not keep_awake.available(), reason="needs macOS caffeinate")
def test_a_closed_lid_on_battery_is_let_go_and_the_cap_ends_a_long_wait(monkeypatch):
    power = {"now": _mac()}
    monkeypatch.setattr(machine_power, "read", lambda **_: power["now"])
    assert keep_awake.apply(True, keep_awake.RUN)
    power["now"] = _mac(source=BATTERY, charge=90, lid_closed=True)
    assert not keep_awake.apply(True, keep_awake.RUN) and not keep_awake.holding()
    power["now"] = _mac()
    assert keep_awake.apply(True, keep_awake.DUE)
    monkeypatch.setattr(keep_awake, "_since", keep_awake._since - keep_awake.MAX_HOLD.total_seconds() - 1)
    assert not keep_awake.apply(True, keep_awake.DUE) and not keep_awake.holding(), "six hours is the cap on waiting"
    assert not keep_awake.apply(True, keep_awake.DUE), "and it stays let go while the same want lasts"
    assert not keep_awake.apply(True, None)
    assert keep_awake.apply(True, keep_awake.SOON), "a new want starts a new hold"
    assert not keep_awake.apply(False, keep_awake.RUN) and not keep_awake.holding(), "the switch off lets go at once"


@pytest.mark.skipif(not keep_awake.available(), reason="needs macOS caffeinate")
def test_a_reading_run_keeps_its_hold_past_the_cap(monkeypatch):
    """The 2026-12-14 night: the pre-hold and the run together passed six hours and the run lost its hold."""
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac())
    assert keep_awake.apply(True, keep_awake.SOON)
    monkeypatch.setattr(keep_awake, "_since", keep_awake._since - keep_awake.MAX_HOLD.total_seconds() - 1)
    assert keep_awake.acquire("r1") and keep_awake.holding("r1")
    assert keep_awake.apply(True, keep_awake.RUN), "the minute watch renews it, too"
    keep_awake.release("r1")
    assert not keep_awake.holding(), "the run's end still lets go"


def test_an_unavailable_tool_is_a_false_never_a_raise(monkeypatch):
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac())
    monkeypatch.setattr(keep_awake, "available", lambda: False)
    assert keep_awake.acquire("t2") is False
    assert not keep_awake.holding()


def test_the_status_says_it_in_one_state_and_plain_words(monkeypatch):
    monkeypatch.setattr(keep_awake, "available", lambda: True)
    on = {"v": False}
    monkeypatch.setattr(keep_awake, "switch_on", lambda _s: on["v"])
    monkeypatch.setattr(keep_awake, "screen_off_on", lambda _s: True)
    monkeypatch.setattr(keep_awake, "_ready_words", lambda _s: "Stays awake from 02:50 until Sleep finishes")
    power = {"now": _mac()}
    monkeypatch.setattr(machine_power, "read", lambda **_: power["now"])
    snap = lambda: keep_awake.snapshot(object())  # noqa: E731
    assert snap() == {"on": False, "state": "off", "level": "ok", "words": "Off", "until": None, "lines": [],
                      "screen_off": True, "manual": {"on": False, "until": None, "screen_on": False, "words": "",
                                                    "on_battery": False}}
    on["v"] = True
    assert (snap()["state"], snap()["level"]) == ("ready", "ok")
    power["now"] = _mac(source=BATTERY, charge=80)
    assert snap()["words"] == "On battery: plugging in is recommended" and snap()["level"] == "ok"
    power["now"] = _mac(source=BATTERY, charge=80, lid_closed=True)
    assert (snap()["state"], snap()["level"], snap()["words"]) == ("waits_power", "warn", "Lid closed: needs power")
    power["now"] = _mac(thermal=CRITICAL)
    assert (snap()["state"], snap()["level"]) == ("cooling", "warn")
    # A home that does not sleep by itself (a server): nothing to switch.
    power["now"] = Power(sleeps=False)
    assert snap()["state"] == "not_needed"


def test_a_wake_with_sleep_owed_takes_the_hold_and_one_with_nothing_owed_does_not(monkeypatch):
    took = []
    monkeypatch.setattr(keep_awake, "apply", lambda on, reason: took.append((on, reason)) or True)
    monkeypatch.setattr(keep_awake, "switch_on", lambda _s: True)
    owed = {"v": None}
    monkeypatch.setattr(keep_awake, "owed_now", lambda _s: owed["v"])
    assert keep_awake.on_wake(object()) is False and took == []
    owed["v"] = keep_awake.DUE
    assert keep_awake.on_wake(object()) is True and took == [(True, keep_awake.DUE)]
    monkeypatch.setattr(keep_awake, "switch_on", lambda _s: False)
    assert keep_awake.on_wake(object()) is False and len(took) == 1, "the switch off never holds"


def test_a_missed_daily_time_is_owed_until_a_run_or_a_fire_took_it(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from api.models.schemas import ScheduleConfig
    from api.services import sleep_catch_up, sleep_scheduler

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    bank = tmp_path / "bank"
    bank.mkdir()
    settings = SimpleNamespace(memory_path=bank)
    now = datetime.now(timezone.utc)
    due_local = (now - timedelta(hours=2)).astimezone()
    cfg = ScheduleConfig(mode="daily", enabled=True, hour=due_local.hour, minute=due_local.minute)
    sleep_scheduler.save_schedule(bank, cfg)
    sleep_catch_up.note_schedule(bank, cfg, now=now - timedelta(days=2))   # the schedule is two days old
    assert keep_awake.owed_now(settings, now=now) == keep_awake.DUE
    sleep_catch_up.note_handled(bank, now=now - timedelta(hours=1))        # a fire took that time
    assert keep_awake.owed_now(settings, now=now) is None
    sleep_scheduler.save_schedule(bank, ScheduleConfig(mode="manual", hour=3, minute=0))
    assert keep_awake.owed_now(settings, now=now) is None


def test_the_run_record_says_what_the_hold_did(monkeypatch):
    assert keep_awake.run_note(None) is None, "nothing happened: nothing on the record"
    keep_awake._note("not_held", keep_awake.WAITS_POWER, _mac(source=BATTERY, lid_closed=True))
    keep_awake._note("held", keep_awake.DUE, _mac())
    keep_awake._note("released", "run_over", None)
    assert keep_awake.run_note(None) == {"held": True, "blocked": "waits_power", "released": "run_over"}
    assert keep_awake.run_note("2999-01-01T00:00:00+00:00") is None, "only what happened during this run"


def test_a_hot_machine_cools_between_batches_only_with_the_switch_on(monkeypatch):
    import asyncio

    heat = iter(["serious", "serious", "nominal"])
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac(thermal=next(heat)))
    monkeypatch.setattr(keep_awake, "COOL_LOOK_S", 0.01)
    monkeypatch.setattr(keep_awake, "switch_on", lambda _s: False)
    assert asyncio.run(keep_awake.cool_down(object())) == 0.0
    monkeypatch.setattr(keep_awake, "switch_on", lambda _s: True)
    assert asyncio.run(keep_awake.cool_down(object())) == pytest.approx(0.02)
    assert [e["event"] for e in keep_awake.events()] == ["cooling", "cooled"]


def test_a_scheduled_run_does_not_start_in_a_wake_that_will_not_last(monkeypatch):
    import time as _time

    assert keep_awake.may_start_scheduled(), "a machine that never slept starts as before"
    monkeypatch.setattr(keep_awake, "_last_woke", _time.time() - 10)
    assert keep_awake.just_woke() and not keep_awake.may_start_scheduled()
    monkeypatch.setattr(keep_awake, "holding", lambda *a: True)
    assert keep_awake.may_start_scheduled(), "held awake: the wake lasts"
    monkeypatch.setattr(keep_awake, "holding", lambda *a: False)
    monkeypatch.setattr(keep_awake, "_last_woke", _time.time() - keep_awake.JUST_WOKE_S - 1)
    assert keep_awake.may_start_scheduled(), "awake for a while: a person is using it"


def test_a_copy_says_caffeinate_is_set_on_the_main_machine(monkeypatch):
    from api.services import runtime_layout

    monkeypatch.setattr(runtime_layout, "mode", lambda *a, **k: "replica")
    monkeypatch.setattr(keep_awake, "switch_on", lambda _s: True)
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac())
    snap = keep_awake.snapshot(object())
    assert snap["state"] == "unavailable" and snap["words"] == "Set on the main machine"


@pytest.mark.skipif(not keep_awake.available(), reason="needs macOS caffeinate")
def test_a_renewal_holds_the_new_assertion_before_the_old_one_ends(monkeypatch):
    """The lid test, 2026-11-30: a renewal ended the old caffeinate before the new one had asserted, an instant with
    nothing held, and with the lid closed macOS slept in it at once. The old one may end only once the new one is
    seen asserting (here it shows on the third look)."""
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac())
    assert keep_awake.apply(True, keep_awake.RUN)
    first = keep_awake._proc
    order, looks = [], {"n": 0}

    def asserting(pid):
        looks["n"] += 1
        order.append(("look", pid, looks["n"] >= 3))
        return looks["n"] >= 3

    real_stop = keep_awake._stop

    def stop(proc):
        order.append(("stop", proc.pid if proc else None, None))
        real_stop(proc)

    monkeypatch.setattr(keep_awake, "asserting", asserting)
    monkeypatch.setattr(keep_awake, "_stop", stop)
    monkeypatch.setattr(keep_awake, "_expires", time.time() + keep_awake.RENEW_BELOW_S - 1)
    assert keep_awake.apply(True, keep_awake.RUN)
    new = keep_awake._proc
    assert new is not first and first.poll() is not None
    assert order == [("look", new.pid, False), ("look", new.pid, False), ("look", new.pid, True),
                     ("stop", first.pid, None)], order
    keep_awake.apply(False, keep_awake.RUN)


def test_a_fresh_hold_does_not_wait(monkeypatch):
    monkeypatch.setattr(keep_awake, "asserting", lambda pid: pytest.fail("a first hold has nothing to overlap"))
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac())
    if keep_awake.available():
        assert keep_awake.apply(True, keep_awake.RUN)
        keep_awake.apply(False, keep_awake.RUN)
# --- Clamshell mode with an external display (owner 2026-11-30) ---

SP_EXTERNAL = ('{"SPDisplaysDataType": [{"spdisplays_ndrvs": [{"_name": "Color LCD", "spdisplays_connection_type": '
               '"spdisplays_internal"}, {"_name": "Monitor-A", "spdisplays_online": "spdisplays_yes"}]}]}')


def test_the_readings_clamshell_mode_rests_on():
    assert machine_power.parse_graphics("Current System Capabilities are: CPU Graphics Audio Network") is True
    assert machine_power.parse_graphics("Current System Capabilities are: CPU Network") is False
    assert machine_power.parse_graphics("") is None
    assert machine_power.parse_external_displays(SP_EXTERNAL) == 1
    assert machine_power.parse_external_displays('{"SPDisplaysDataType": [{"spdisplays_ndrvs": [{"spdisplays_connection_type": "spdisplays_internal"}]}]}') == 0
    assert machine_power.parse_external_displays("not json") is None
    assert machine_power.parse_hid_idle_s('    | |   "HIDIdleTime" = 615000000000') == 615.0
    assert machine_power.parse_hid_idle_s("") is None
    assert _mac(lid_closed=True, external_displays=1).clamshell_display
    assert not _mac(lid_closed=False, external_displays=1).clamshell_display
    assert not _mac(lid_closed=True, external_displays=0).clamshell_display


def test_the_screen_off_switch_is_on_unless_turned_off():
    reg = _Reg()
    assert sleep_run_prefs.load(reg).keep_awake_screen_off is True
    sleep_run_prefs.write(reg, keep_awake_screen_off=False)
    assert sleep_run_prefs.load(reg).keep_awake_screen_off is False
    sleep_run_prefs.write(reg, keep_awake_screen_off=True)
    assert sleep_run_prefs.load(reg).keep_awake_screen_off is True


def test_the_screen_turns_off_only_in_clamshell_mode_while_held_and_idle(monkeypatch):
    calls = []
    real_run = subprocess.run

    def run(argv, *a, **kw):
        if argv[:2] == ["pmset", "displaysleepnow"]:
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0)
        return real_run(argv, *a, **kw)

    monkeypatch.setattr(keep_awake.subprocess, "run", run)
    switch = {"on": True}
    monkeypatch.setattr(keep_awake, "screen_off_on", lambda settings: switch["on"])
    held = {"on": True}
    monkeypatch.setattr(keep_awake, "holding", lambda run_id=None: held["on"])
    clam = _mac(lid_closed=True, external_displays=1, graphics=True)

    def off(power=clam, idle=700.0):
        return keep_awake.screen_off_if_idle(None, power=power, idle_s=idle)

    assert not off(idle=599), "ten minutes without input first"
    assert not off(power=_mac(lid_closed=False, external_displays=1, graphics=True)), "the lid open: the person's screen"
    assert not off(power=_mac(lid_closed=True, external_displays=0, graphics=False)), "no display to turn off"
    assert not off(power=_mac(lid_closed=True, external_displays=1, graphics=False)), "already dark"
    assert not off(power=_mac(source=BATTERY, lid_closed=True, external_displays=1, graphics=True))
    held["on"] = False
    assert not off(), "only while Caffeinate holds"
    held["on"] = True
    switch["on"] = False
    assert not off(), "the person's switch off"
    switch["on"] = True
    assert calls == []
    assert off() and calls == [["pmset", "displaysleepnow"]]
    assert not off(idle=760), "once per stretch without input"
    assert [e["event"] for e in keep_awake.events()][-1] == "screen_off"


def test_the_status_says_clamshell_mode(monkeypatch):
    monkeypatch.setattr(keep_awake, "switch_on", lambda settings: True)
    monkeypatch.setattr(keep_awake, "screen_off_on", lambda settings: True)
    monkeypatch.setattr(keep_awake, "available", lambda: True)
    monkeypatch.setattr(keep_awake, "_ready_words", lambda settings: "Stays awake from 02:50 until Sleep finishes")
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac(lid_closed=True, external_displays=1, graphics=True))
    snap = keep_awake.snapshot(object())
    assert snap["lines"] == [keep_awake.CLAMSHELL_WORDS, keep_awake.SCREEN_AGENTS_WORDS] and snap["screen_off"] is True
    monkeypatch.setattr(machine_power, "read", lambda **_: _mac())
    snap = keep_awake.snapshot(object())
    assert snap["lines"] == [] and snap["screen_off"] is True


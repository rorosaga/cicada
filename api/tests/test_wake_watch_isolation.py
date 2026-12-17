"""The wake watch is a real thread with module state; no test may inherit a wake another test saw (conftest).

It once refused every scheduled run for two minutes after `test_sleep_offline` faked a long sleep: the watch, started by
an earlier test that booted the app, read the fake as a wake and set `_last_woke`, and `test_sleep_paused` failed 14
times ("only just woke"). These run in file order with no fixture of their own, so only conftest stands between them.
"""
import threading
import time

from api.services import keep_awake, machine_power


def test_no_test_starts_the_real_wake_watch(monkeypatch):
    monkeypatch.setattr(machine_power, "read", lambda **_: machine_power.Power(sleeps=True, source="ac"))

    class _Scheduler:
        def add_job(self, *a, **k):
            pass

    keep_awake.register(_Scheduler(), object())
    assert not any(t.name == "caffeinate-wake" and t.is_alive() for t in threading.enumerate())


def test_a_wake_seen_here_is_written_as_the_watch_writes_it():
    # The watch's own writes, with no monkeypatch to undo them.
    keep_awake._last_woke = time.time()
    keep_awake._tick_mark = object()
    assert not keep_awake.may_start_scheduled()


def test_the_next_test_begins_with_no_wake_seen():
    assert keep_awake._last_woke is None and keep_awake._tick_mark is None
    assert keep_awake.may_start_scheduled(), "a wake another test saw never refuses this one's scheduled run"

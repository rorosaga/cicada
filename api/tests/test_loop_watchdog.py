"""2026-12-04: the live backend listened for 47 minutes and answered nothing, and launchd saw it running. A stuck loop
now writes its stacks, leaves the app a restart mark and exits, so the supervisor starts it again (`loop_watchdog`)."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from api.services import git_service, loop_watchdog

ROOT = Path(__file__).resolve().parents[2]


def test_a_process_whose_loop_blocks_writes_its_stacks_and_the_mark_then_exits(tmp_path):
    script = textwrap.dedent("""
        import asyncio, time
        from api.services import loop_watchdog

        def stuck_here():
            time.sleep(60)          # a call that never comes back, on the loop

        async def main():
            assert loop_watchdog.start(1.0)
            await asyncio.sleep(1.5)  # healthy for a while: no exit
            print("healthy", flush=True)
            stuck_here()

        asyncio.run(main())
    """)
    env = {**os.environ, "CICADA_HOME": str(tmp_path), "PYTHONPATH": str(ROOT)}
    began = time.monotonic()
    done = subprocess.run([sys.executable, "-c", script], env=env, cwd=ROOT, capture_output=True, text=True,
                          timeout=50)
    took = time.monotonic() - began
    assert done.returncode == loop_watchdog.EXIT_CODE, done.stderr[-2000:]
    assert "healthy" in done.stdout, "a loop that answers is never ended"
    assert took < 30, f"took {took:.0f} s to notice a 1 s stall"
    assert "the event loop has not answered" in done.stderr
    assert "stuck_here" in done.stderr, "the stacks name where the loop is stuck"
    mark = json.loads((tmp_path / loop_watchdog.MARK_NAME).read_text())
    assert set(mark) == {"at", "silent_s"} and mark["silent_s"] >= 1


def test_a_loop_that_answers_is_left_alone():
    stalls: list[float] = []

    async def main():
        assert loop_watchdog.start(0.5, on_stall=stalls.append)
        try:
            for _ in range(30):   # 1.5 s of short, ordinary work
                await asyncio.sleep(0.05)
                time.sleep(0.01)
        finally:
            loop_watchdog.stop()

    asyncio.run(main())
    assert stalls == []


def test_a_closed_loop_counts_as_answering():
    loop = asyncio.new_event_loop()
    loop.close()
    assert loop_watchdog.answers(loop, 0.1)


def test_off_under_pytest_unless_set_and_zero_turns_it_off():
    assert loop_watchdog.stall_seconds({}) == 0.0
    assert loop_watchdog.stall_seconds({"CICADA_LOOP_WATCHDOG_S": "45"}) == 45.0
    assert loop_watchdog.stall_seconds({"CICADA_LOOP_WATCHDOG_S": "0"}) == 0.0
    assert loop_watchdog.stall_seconds({"CICADA_LOOP_WATCHDOG_S": "soon"}) == loop_watchdog.DEFAULT_STALL_S


def test_the_exit_waits_for_a_git_write_in_flight_and_gives_up_on_one_that_never_ends(tmp_path, monkeypatch):
    # Its own lock table: the exit keeps every lock it takes, and the suite's other banks must not be among them.
    monkeypatch.setattr(git_service, "_WRITE_LOCKS", {})
    lock = git_service.write_lock(tmp_path)
    holding, release = threading.Event(), threading.Event()

    def commit():
        with lock:
            holding.set()
            release.wait(5)

    t = threading.Thread(target=commit)
    t.start()
    holding.wait(5)
    threading.Timer(0.3, release.set).start()
    began = time.monotonic()
    loop_watchdog._let_git_finish(5)
    assert 0.25 <= time.monotonic() - began < 3, "waited for the commit, and no longer"
    t.join(5)
    # Now the exit itself holds the lock; another thread's write never ends: the exit gives up at the budget.
    stuck = threading.Event()
    other = threading.Thread(target=lambda: (lock.acquire(), stuck.set()), daemon=True)
    lock.release()
    other.start()
    stuck.wait(5)
    began = time.monotonic()
    loop_watchdog._let_git_finish(0.3)
    assert time.monotonic() - began < 2


@pytest.mark.parametrize("silent", [91.4])
def test_the_mark_is_a_time_and_a_number(tmp_path, silent):
    loop_watchdog.write_mark(silent, home=tmp_path)
    mark = json.loads((tmp_path / loop_watchdog.MARK_NAME).read_text())
    assert mark["silent_s"] == 91 and mark["at"].endswith("+00:00")

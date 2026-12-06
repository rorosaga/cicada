"""The app polls these routes every few seconds; none may do blocking work on the event loop (event_loop, 2026-12-06).

On 6 Dec a copy of the owner's bank and home, polled the way the app polls it, lost 17 s a minute to a stalled event
loop: `/healthz` p99 394 ms, 178 stalls over 100 ms in three minutes, with almost every poll a 304. Every request waits
behind a stall: the agent hook's 300 ms recall, MCP over HTTP, the phone, captures. Each route had been moved off the
loop one at a time, after it hurt; the rest still read files, listed folders or ran git on it.

So this runs every polled route in-process on a synthetic bank, and records each blocking call made on the loop's own
thread: a file opened, a folder listed, a process started, a sleep. A worker thread (`asyncio.to_thread`,
`run_in_threadpool`) has no running loop, so the same calls there are fine. A new poll joins :data:`POLLED`.

Not caught here: CPU work on the loop with no I/O (a big response validated and encoded on it). `api.md` ("The app's
polls do no blocking work on the loop") says how that was measured; keep big bodies built in the worker thread too.
"""
from __future__ import annotations

import asyncio
import builtins
import io
import os
import subprocess
import sys
import time
import traceback

import httpx
import pytest

from _synthetic_bank import _bank

#: The app's polls (the live backend's access log, 6 Dec: the Mac app's refreshes, every few seconds while it is open)
#: and its stream. A route the app starts polling joins this list.
POLLED = [
    "/healthz",
    "/status",
    "/sleep/status",
    "/sleep/caffeinate",
    "/inbox",
    "/decisions?days=14",
    "/contributors",
    "/origins",
    "/sources?sort=relevance",
    "/sources/overview",
    "/sources/channels",
    "/sources/chat-follow",
    "/sources/feeds",
    "/sources/calendars",
    "/reading/settings",
    "/agents/harness",
    "/consumption/summary?range=month",
    "/consumption/stats?range=month",
    "/consumption/feedback?range=month",
    "/consumption/connections?range=month",
    "/consumption/calendar?weeks=53",
    "/consumption/harness",
    "/sync/version",
]


def _on_the_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class _Guard:
    """Wraps the blocking calls; each call made on the loop's thread is kept with the code that made it."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.armed = False

    def where(self) -> str:
        frames = [f for f in traceback.extract_stack()[:-2] if f"{os.sep}api{os.sep}" in f.filename
                  and f"{os.sep}tests{os.sep}" not in f.filename]
        return " <- ".join(f"{f.filename.split(os.sep + 'api' + os.sep)[-1]}:{f.lineno} {f.name}" for f in frames[-6:][::-1])

    def wrap(self, what: str, real):
        guard = self

        def blocking(*args, **kwargs):
            if guard.armed and _on_the_loop():
                guard.calls.append(f"{what}: {guard.where()}")
            return real(*args, **kwargs)

        return blocking


@pytest.fixture
def guarded_app(tmp_path, monkeypatch):
    from api import config
    from api.main import app

    from api.services import telemetry

    bank = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    config.get_settings.cache_clear()
    # A ledger to read, so the consumption routes take the path they take on a real install.
    telemetry.record(telemetry.UsageEvent(kind="llm_call", stage="extract", model="haiku", input_tokens=10))
    telemetry.record(telemetry.UsageEvent(kind="sleep_run"))
    guard = _Guard()
    for owner, name in ((builtins, "open"), (io, "open"), (os, "scandir"), (os, "listdir"), (os, "walk"),
                        (subprocess.Popen, "__init__"), (time, "sleep")):
        monkeypatch.setattr(owner, name, guard.wrap(f"{getattr(owner, '__name__', owner)}.{name}",
                                                    getattr(owner, name)))
    # `Popen.__init__` catches `asyncio.create_subprocess_exec` too: asyncio forks the child on the loop's own thread.
    yield app, guard
    config.get_settings.cache_clear()


def _poll(app, guard: _Guard, path: str) -> tuple[int, list[str]]:
    async def go() -> int:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://cicada.test") as client:
            await client.get(path)          # cold: the first read fills the caches
            guard.calls.clear()
            guard.armed = True
            try:
                return (await client.get(path)).status_code   # warm: what every poll after the first costs
            finally:
                guard.armed = False

    status = asyncio.run(go())
    return status, sorted(set(guard.calls))


@pytest.mark.parametrize("path", POLLED)
def test_a_polled_route_does_no_blocking_work_on_the_loop(guarded_app, path):
    app, guard = guarded_app
    status, calls = _poll(app, guard, path)
    assert status < 500, path
    assert calls == [], (
        f"{path} blocked the event loop (run this work in `asyncio.to_thread` / `run_in_threadpool`):\n  "
        + "\n  ".join(calls))


def test_the_guard_sees_a_read_on_the_loop_and_not_on_a_worker_thread(tmp_path, guarded_app):
    _, guard = guarded_app
    target = tmp_path / "x.txt"
    target.write_text("x", encoding="utf-8")

    async def go() -> None:
        guard.armed = True
        target.read_text(encoding="utf-8")                      # on the loop: caught
        await asyncio.to_thread(target.read_text, encoding="utf-8")   # on a worker thread: fine
        guard.armed = False

    asyncio.run(go())
    assert len(guard.calls) == 1 and "open" in guard.calls[0]

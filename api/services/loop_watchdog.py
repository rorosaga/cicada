"""A backend whose event loop stops answering ends itself, so its supervisor starts it again (2026-12-04).

On 2026-12-04 the live backend listened on its port for 47 minutes and answered nothing: one thread at 95 % CPU, no
log line, and launchd still saw a running process, so nothing restarted it until it was killed by hand, and no stack
was taken. Every request the app, the hooks and the agents made in that time hung or was refused.

So a thread outside the loop (:func:`_watch`) asks it every few seconds to run one tiny callback. A loop that does not
run it within ``CICADA_LOOP_WATCHDOG_S`` seconds (default 90, ``0`` turns it off), and then does not run a fresh one
within :data:`CONFIRM_S` either, is stuck: the thread writes every thread's Python stack to the error log
(``stack_dump.stacks``, read under the interpreter lock: the safe dump, never faulthandler's), leaves a restart mark for
the app (:data:`MARK_NAME` in ``CICADA_HOME``: a time and a number, never a path or a word of the bank), lets a git write
in flight finish, and exits. launchd's ``KeepAlive`` and the systemd unit's ``Restart=always`` start it again within
seconds. The second ping is for sleep: a timed wait can end at once when the Mac wakes, before the loop has run, and a
healthy loop answers the fresh one in milliseconds.

What it cannot see: one C call that holds the interpreter lock for the whole stall stops this thread too. A Python
spin, a blocking call on the loop and a deadlock all leave the lock free, and those are what a hang has been so far.

Off under pytest (a ``TestClient`` runs this lifespan), unless a test sets the variable itself.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

#: The default stall, in seconds. Nothing on the loop is meant to take more than a fraction of one; a route at the
#: owner's scale under heavy load answers in tens of seconds from the thread pool, never from the loop.
DEFAULT_STALL_S = 90.0
#: How often the thread asks, and how long the second, confirming ask may take.
CHECK_S = 5.0
CONFIRM_S = 10.0
#: How long the exit waits, in all, for git writes in flight (a commit cut in half leaves `.git/index.lock`, which
#: nothing in Cicada deletes).
GIT_GRACE_S = 20.0
#: The supervisor tells this exit from a crash only by its log line; any non-zero code restarts it.
EXIT_CODE = 75
#: Read by the app's `BackendWatch` to say the backend is starting again instead of spinning.
MARK_NAME = "backend-restart.json"

_thread: threading.Thread | None = None
_stop = threading.Event()


def stall_seconds(environ=os.environ) -> float:
    """The configured stall; 0 means off. Off under pytest unless the variable is set."""
    raw = environ.get("CICADA_LOOP_WATCHDOG_S")
    if raw is None:
        return 0.0 if "pytest" in sys.modules else DEFAULT_STALL_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        return DEFAULT_STALL_S


def start(stall_s: float | None = None, *, on_stall=None) -> bool:
    """Watch the running loop from a thread. True when it is watching."""
    global _thread
    stall = stall_seconds() if stall_s is None else stall_s
    if stall <= 0 or (_thread is not None and _thread.is_alive()):
        return False
    _stop.clear()
    loop = asyncio.get_running_loop()
    _thread = threading.Thread(target=_watch, args=(loop, stall, on_stall or _end), name="cicada-loop-watchdog",
                               daemon=True)
    _thread.start()
    return True


def stop() -> None:
    _stop.set()


def answers(loop: asyncio.AbstractEventLoop, within: float) -> bool:
    """Whether ``loop`` runs one callback within ``within`` seconds. A closed loop (shutting down) counts as answering."""
    done = threading.Event()
    try:
        loop.call_soon_threadsafe(done.set)
    except RuntimeError:
        return True
    return done.wait(within)


def _watch(loop: asyncio.AbstractEventLoop, stall: float, on_stall) -> None:
    while not _stop.wait(min(CHECK_S, stall)):
        began = time.monotonic()
        if answers(loop, stall) or _stop.is_set():
            continue
        if answers(loop, min(CONFIRM_S, stall)) or _stop.is_set():
            continue
        on_stall(time.monotonic() - began)
        return


def _end(silent: float) -> None:
    """The stall's answer: stacks to the log, the mark for the app, git writes let finish, exit."""
    from api.services import stack_dump

    head = f"loop watchdog: the event loop has not answered for {silent:.0f} s; writing stacks and restarting\n"
    try:
        os.write(sys.stderr.fileno(), (head + stack_dump.stacks()).encode("utf-8", errors="replace"))
    except Exception:  # noqa: BLE001 - the exit matters more than the dump
        pass
    write_mark(silent)
    _let_git_finish(GIT_GRACE_S)
    os._exit(EXIT_CODE)


def write_mark(silent: float, home: Path | None = None) -> None:
    """``{"at": <UTC time>, "silent_s": <seconds>}`` in ``CICADA_HOME``: when, and how long it was stuck. Never raises."""
    from api.services import runtime_layout

    try:
        target = (home or runtime_layout.cicada_home()) / MARK_NAME
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                   "silent_s": round(silent)}))
        os.replace(tmp, target)
    except Exception:  # noqa: BLE001
        pass


def _let_git_finish(budget: float) -> None:
    """Take every bank's git writer lock, so no commit starts and the one running ends, within ``budget`` in all. A lock
    held by the stuck thread itself is waited on until the budget runs out, then left."""
    from api.services import git_service

    deadline = time.monotonic() + budget
    with git_service._WRITE_LOCKS_GUARD:
        locks = list(git_service._WRITE_LOCKS.values())
    for lock in locks:
        left = deadline - time.monotonic()
        if left <= 0 or not lock.acquire(timeout=left):
            logger.warning("loop watchdog: a git write was still running at the exit")
            return

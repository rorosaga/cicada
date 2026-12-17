"""One run of an expensive read at a time, shared by every caller that a run can answer (speed 2026-12-04).

The live backend fell over on 2026-12-04 under ten agents' hooks, the app and a second device at once: every request
listed and stat'ed the whole bank itself (10,000 pages, 11,000 conversations), and several rebuilt the inbox and the
state cursor side by side, so twenty worker threads fought for the interpreter and ``GET /projects`` took 28 s, then
153 s. Each of those reads is exact for whoever started it; running it twenty times at once only made all of them late.

The rule that keeps it exact: **a caller is answered by a run that started no earlier than the caller arrived.** Such
a run saw every change made before the caller asked, including the caller's own write, so sharing it is never staler
than running it alone. A caller that finds an older run in flight waits for it and then joins (or starts) the next, so
one key never has more than one run going and at most one queued behind it.

"Earlier" is counted, never timed: Windows' monotonic clock moves in 15.6 ms steps (Python 3.12), so a run that began
before a caller's write read as no older than the caller, and a stager skipped the file it had just changed.

Not a cache: only the last finished run per key is kept, to answer callers that arrived while it ran.
"""
from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass, field
from typing import Callable, Generic, Hashable, TypeVar

T = TypeVar("T")


@dataclass
class _Run:
    started: int
    owner: int
    done: threading.Event = field(default_factory=threading.Event)
    ok: bool = False
    value: object = None
    #: Callers parked behind this run, waiting for it to end.
    parked: int = 0


class FreshFlight(Generic[T]):
    """Share runs of ``fn`` per key under the arrived-before-it-started rule (module docstring)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: dict[Hashable, _Run] = {}
        self._last: dict[Hashable, _Run] = {}
        #: Orders every arrival and every run start; no two are ever equal.
        self._order = itertools.count()
        #: Real runs started, for tests and probes.
        self.runs = 0

    def run(self, key: Hashable, fn: Callable[[], T]) -> tuple[T, bool]:
        """``(value, shared)``: ``shared`` is True when another caller's run answered. An exception in a run reaches
        only the caller that ran it; the callers waiting on it try again."""
        arrived = next(self._order)
        me = threading.get_ident()
        while True:
            with self._lock:
                last = self._last.get(key)
                if last is not None and last.started > arrived:
                    return last.value, True   # type: ignore[return-value]
                current = self._running.get(key)
                if current is None or current.owner == me:
                    # Nothing in flight, or this thread is inside its own run of the key (a re-entrant read): run now.
                    mine = _Run(started=next(self._order), owner=me)
                    if current is None:
                        self._running[key] = mine
                    self.runs += 1
                    break
                current.parked += 1
            current.done.wait()
        try:
            mine.value = fn()
            mine.ok = True
            return mine.value, False   # type: ignore[return-value]
        finally:
            with self._lock:
                if self._running.get(key) is mine:
                    del self._running[key]
                if mine.ok:
                    held = self._last.get(key)
                    if held is None or held.started <= mine.started:
                        self._last[key] = mine
            mine.done.set()

    def parked(self, key: Hashable) -> int:
        """Callers waiting behind the run of ``key`` in flight (0 when none runs). Tests and probes."""
        with self._lock:
            current = self._running.get(key)
            return current.parked if current is not None else 0

    def forget(self, key: Hashable | None = None) -> None:
        """Drop the kept results (all of them, or one key's): the next caller runs. Tests and bank switches."""
        with self._lock:
            if key is None:
                self._last.clear()
            else:
                self._last.pop(key, None)

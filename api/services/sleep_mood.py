"""The bookworm's mood on the Sleep page, worked out on the server for a paired phone (phone parity slice 1, 6 Dec).

A port of the Mac's ``deriveSleepPageMood`` (``Views/Sleep/SleepMood.swift``) and of the sky overlay in
``Scenery.resolve`` (``Theme/Scenery.swift``), so the phone shows the Mac's room without deriving Sleep's state
itself. One rule the Mac has is left out on purpose: its "upload in flight" hint (``intakeInFlight``) is the Mac's own
overlay, which no server knows about. ``api/tests/test_sleep_mood.py`` pins the order with rows that mirror
``SleepMoodTests.swift``; a change to the Swift function changes both.

Order (highest wins): sleeping > paused (reading) > error > digesting > happy > hungry > reading. Pure: no I/O.
"""
from __future__ import annotations

#: The Mac's window for the chew after a cycle (``SleepMood.swift``: ``now.timeIntervalSince(f) < 6``).
DIGEST_WINDOW_S = 6.0
#: "Large debt": rested at a fifth or less.
HUNGRY_RESTED_PCT = 20
#: "Long gap": Sleep has not run for more than two days.
HUNGRY_GAP_HOURS = 48.0

MOODS = ("awake", "sleeping", "digesting", "happy", "hungry", "reading", "error")
SKIES = ("mist", "cheer", "none")


def active_stage(completed: int) -> int:
    """``activeStage(completed:)``: the stage a running cycle is on, 1 to 5."""
    return max(1, min(5, int(completed or 0) + 1))


def derive(*, status: str, paused: bool = False, error: str | None = None, cancelled: bool = False,
           run_stopped: bool = False, finished_ago_s: float | None = None, unprocessed: int | None = None,
           rested_pct: int | None = None, hours_since_last_cycle: float | None = None) -> str:
    """The mood word for the room. ``finished_ago_s`` is how long ago the last cycle ended (None: not in this
    process's life); ``run_stopped`` is a person-started run that stopped before the end (``drain.stop``);
    ``unprocessed`` None is "no debt reading yet"."""
    if status == "running":
        return "sleeping"
    if paused:
        return "reading"   # a paused run: the worm at its desk with the pile still there, never a failure
    if error:
        return "error"
    if not cancelled and not run_stopped and finished_ago_s is not None and finished_ago_s < DIGEST_WINDOW_S:
        return "digesting"
    if unprocessed is None:
        return "awake"
    if unprocessed == 0:
        return "happy"
    large_debt = (100 if rested_pct is None else rested_pct) <= HUNGRY_RESTED_PCT
    long_gap = (hours_since_last_cycle or 0) > HUNGRY_GAP_HOURS
    if large_debt or long_gap:
        return "hungry"
    return "reading"


def sky(mood: str) -> str:
    """The window's overlay: ``mist`` while a cycle runs, ``cheer`` (the rainbow by day, a shooting star at night;
    the phone picks by its own clock) for a cycle that just finished, else ``none``."""
    if mood == "sleeping":
        return "mist"
    if mood == "digesting":
        return "cheer"
    return "none"

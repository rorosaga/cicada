"""Phone parity (6 Dec): `sleep_mood.derive` is the Mac's `deriveSleepPageMood` (SleepMood.swift) on the server, so a
paired phone shows the Mac's room. Each row mirrors a test in `SleepMoodTests.swift` (named in the row); the Mac's
upload-in-flight rows have no server twin (that hint is the Mac's own overlay)."""
from __future__ import annotations

import pytest

from api.services import sleep_mood

IDLE = dict(status="idle")
ROWS = [
    # (SleepMoodTests name, inputs, mood)
    ("test_mood_isSleeping_wheneverACycleIsRunning_regardlessOfDebt",
     dict(status="running", unprocessed=40, rested_pct=5, hours_since_last_cycle=99, error="x"), "sleeping"),
    ("test_mood_isDigesting_within6sOfJustFinished", dict(IDLE, finished_ago_s=2, unprocessed=3), "digesting"),
    ("test_mood_isNotDigesting_afterACancelledCycle",
     dict(IDLE, finished_ago_s=2, cancelled=True, unprocessed=0), "happy"),
    ("(G163) a run that stopped at the plan's limit never chews",
     dict(IDLE, finished_ago_s=2, run_stopped=True, unprocessed=0), "happy"),
    ("test_mood_digestingWindowExpiresAt6Seconds", dict(IDLE, finished_ago_s=6, unprocessed=0), "happy"),
    ("test_mood_isHappy_whenQueueIsEmpty", dict(IDLE, unprocessed=0, rested_pct=100), "happy"),
    ("test_mood_isHungry_whenRestedPctAtOrBelow20", dict(IDLE, unprocessed=9, rested_pct=20), "hungry"),
    ("test_mood_isNotHungry_atRestedPct21", dict(IDLE, unprocessed=9, rested_pct=21), "reading"),
    ("test_mood_isHungry_whenGapExceeds48HoursEvenWithHighRestedPct",
     dict(IDLE, unprocessed=2, rested_pct=90, hours_since_last_cycle=48.5), "hungry"),
    ("test_mood_isNotHungry_atExactly48Hours",
     dict(IDLE, unprocessed=2, rested_pct=90, hours_since_last_cycle=48), "reading"),
    ("test_mood_isReading_withModerateDebt_notCurious", dict(IDLE, unprocessed=5, rested_pct=60), "reading"),
    ("test_mood_isStillHungry_whenOverdue_notReading",
     dict(IDLE, unprocessed=30, rested_pct=10, hours_since_last_cycle=72), "hungry"),
    ("test_mood_isAwake_whenIdleWithNoDebtReadingYet", dict(IDLE), "awake"),
    ("test_mood_errorWhenLastCycleFailedAndIdle", dict(IDLE, error="boom", finished_ago_s=1, unprocessed=0), "error"),
    ("(Sleep page v5) a paused run is reading, never a failure or a chew",
     dict(IDLE, paused=True, error="engine stopped", finished_ago_s=1, unprocessed=0), "reading"),
]


@pytest.mark.parametrize("name,inputs,mood", ROWS, ids=[r[0] for r in ROWS])
def test_mood_mirrors_the_mac(name, inputs, mood):
    assert sleep_mood.derive(**inputs) == mood


@pytest.mark.parametrize("completed,stage", [(-1, 1), (0, 1), (2, 3), (4, 5), (5, 5), (9, 5)])
def test_sleepingStageIsClampedTo1To5(completed, stage):
    assert sleep_mood.active_stage(completed) == stage


@pytest.mark.parametrize("mood,sky", [("sleeping", "mist"), ("digesting", "cheer"), ("happy", "none"),
                                      ("error", "none"), ("reading", "none"), ("hungry", "none"), ("awake", "none")])
def test_sky_is_the_macs_overlay(mood, sky):
    assert sleep_mood.sky(mood) == sky

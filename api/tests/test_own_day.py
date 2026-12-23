"""Every count or "today" a person reads is in their own day (ruling 34's zone), never the UTC one. Owner's evening of
2026-12-22: after 20:00 in Caracas Home said "Nothing captured yet today". Checked at 21:00 there and at 01:00 in Madrid,
the two sides of the UTC midnight."""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

import pytest

from api.services import (channel_items, consumption_stats, episode_ids, hook_recall, phone_memory, save_dates,
                          source_overview, telemetry)

#: zone, the moment (UTC), the person's today, the UTC day at that moment
EVENING = ("America/Caracas", datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc), date(2026, 12, 22), "2026-12-23")
NIGHT = ("Europe/Madrid", datetime(2026, 7, 14, 23, 0, tzinfo=timezone.utc), date(2026, 7, 15), "2026-07-14")


@pytest.fixture(params=[EVENING, NIGHT], ids=["caracas-21h", "madrid-01h"])
def at(request, monkeypatch, tmp_path):
    zone, now, today, utc_day = request.param
    monkeypatch.setenv("TZ", zone)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    time.tzset()
    yield now, today, utc_day
    monkeypatch.undo()
    time.tzset()


def _bank(tmp_path, stamps):
    memory = tmp_path / "memory"
    (memory / "episodes").mkdir(parents=True)
    (memory / "entities").mkdir()
    for n, stamp in enumerate(stamps, 1):
        name = f"ep_2026-12-01_{n:03d}"
        (memory / "episodes" / f"{name}.md").write_text(
            f"---\nid: {name}\ntimestamp: '{stamp.isoformat()}'\ntitle: Alpha\norigin: telegram\nprocessed: true\n---\n\nbody\n")
    return memory


def _ledger(rows):
    for stamp in rows:
        path = telemetry.ledger_file(f"{stamp:%Y-%m}")
        path.parent.mkdir(parents=True, exist_ok=True)
        event = telemetry.UsageEvent(kind="llm_call", stage="ask", model="m", input_tokens=10, invocations=1,
                                     ts=stamp.isoformat())
        with open(path, "a") as fh:
            fh.write(event.to_json() + "\n")


def test_today_and_the_zone(at):
    now, today, utc_day = at
    assert episode_ids.own_today(now) == today
    assert today.isoformat() != utc_day
    assert episode_ids.zone_tag(now) in ("-0400", "+0200")


def test_sources_count_by_the_persons_day_and_an_old_app_keeps_utc(at, tmp_path):
    now, today, utc_day = at
    memory = _bank(tmp_path, [now, now - timedelta(minutes=10)])
    (row,) = source_overview.build_overview(memory, channels=[], now=now)
    assert row["activity_days"] == {today.isoformat(): 2}
    assert row["activity"] == {utc_day: 2}, "an app from before the field looks up the UTC day"


def test_usage_counts_by_the_persons_day_and_hour(at, tmp_path):
    now, today, _ = at
    _ledger([now, now - timedelta(days=1)])
    stats = consumption_stats._stats("30d", today)
    yesterday = today - timedelta(days=1)
    assert [r["date"] for r in stats["series"]] == [yesterday.isoformat(), today.isoformat()]
    assert stats["hour_histogram"][now.astimezone().hour] == 2
    assert stats["first_event"] == yesterday.isoformat()
    summary = consumption_stats._summary({}, "1d", today)
    assert (summary["tokens"], summary["streak_current"]) == (10, 1)
    cells = {r["date"]: r["events"] for r in consumption_stats._calendar({}, 1, today)}
    assert max(cells) == today.isoformat() and cells[today.isoformat()] == cells[yesterday.isoformat()] == 1


def test_a_row_of_the_first_of_the_month_is_found_in_the_other_months_file(monkeypatch, tmp_path):
    monkeypatch.setenv("TZ", "America/Caracas")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    time.tzset()
    try:
        _ledger([datetime(2027, 1, 1, 1, 0, tzinfo=timezone.utc)])   # 21:00 on December 31st
        assert [d for d, _ in telemetry.read_own_days(date(2026, 12, 1), date(2026, 12, 31))] == ["2026-12-31"]
    finally:
        monkeypatch.undo()
        time.tzset()


def test_an_items_day_and_the_newest_one(at, monkeypatch):
    now, today, _ = at
    assert channel_items._day(now.isoformat()) == save_dates._own_day(now.isoformat()) == today.isoformat()
    assert channel_items._day("2026-12-05") == save_dates._own_day("2026-12-05") == "2026-12-05"
    monkeypatch.setattr(episode_ids, "own_today", lambda now=None: today)
    ahead = (today + timedelta(days=1)).isoformat()
    assert channel_items._latest([{"day": today.isoformat()}, {"day": ahead}]) == today.isoformat()


def test_the_phones_conversation_day_and_the_status_count(at, tmp_path):
    now, today, _ = at
    memory = _bank(tmp_path, [now])
    rows, _ = phone_memory._conversations(memory, {"citations": [{"source_episodes": ["ep_2026-12-01_001"]}]})
    assert rows[0]["day"] == today.isoformat()
    path = telemetry.ledger_file(f"{now:%Y-%m}", kind=telemetry.HOOK_RECALL_KIND)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(telemetry.UsageEvent(kind=telemetry.HOOK_RECALL_KIND, ts=now.isoformat(),
                                         refs={"event": "session_start", "harness": "codex", "reason": "primer",
                                               "tokens": ">400"}).to_json() + "\n")
    assert hook_recall.session_starts(1, today=today)["codex"]["starts"] == 1

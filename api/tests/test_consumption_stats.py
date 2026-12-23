from __future__ import annotations

import asyncio
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from api.services import consumption_stats as cs
from api.services import telemetry as tm

TODAY = date(2026, 8, 28)


@pytest.fixture
def zone(monkeypatch):
    def set_zone(name):
        monkeypatch.setenv("TZ", name)
        time.tzset()
    yield set_zone
    monkeypatch.undo()
    time.tzset()


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def env(tmp_path, monkeypatch, zone):
    zone("UTC")   # the stamps below are UTC, and every day here is the person's own
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    repo = tmp_path / "memory"
    (repo / "entities").mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    # two attributed commits on 2026-08-27, one legacy commit on 2026-08-20
    for day, msg in [("2026-08-20T03:00:00", "legacy\n"),
                     ("2026-08-27T03:00:00", "Sleep cycle 2026-08-27\n\nx\n\nCicada-Author: gpt-5.4-mini\n"),
                     ("2026-08-27T04:00:00", "Inbox resolution\n\nx\n\nCicada-Author: user\n")]:
        (repo / "entities" / f"{day[:10]}-{len(msg)}.md").write_text(msg)
        _git(repo, "add", "-A")
        subprocess.run(["git", "commit", "-q", "-m", msg], cwd=repo, check=True,
                       env={**__import__("os").environ, "GIT_AUTHOR_DATE": day, "GIT_COMMITTER_DATE": day})
    # ledger
    tm.record(tm.UsageEvent(ts="2026-08-27T03:10:00.000Z", kind="llm_call", stage="extraction", model="gpt-5.4-mini",
                            connection="byok-openai", input_tokens=1000, output_tokens=100, cost_usd=0.01, equiv_cost_usd=0.01))
    tm.record(tm.UsageEvent(ts="2026-08-27T03:11:00.000Z", kind="llm_call", stage="disambiguation", model="gpt-5.4-nano",
                            connection="byok-openai", input_tokens=500, output_tokens=50, cost_usd=0.002, equiv_cost_usd=0.002))
    tm.record(tm.UsageEvent(ts="2026-08-28T02:00:00.000Z", kind="llm_call", stage="driver", model="claude-sonnet-5",
                            connection="claude-plan", billing="subscription", engine="claude-cli",
                            input_tokens=20000, output_tokens=2000, cost_usd=None, equiv_cost_usd=0.4))
    tm.record(tm.UsageEvent(ts="2026-08-28T02:30:00.000Z", kind="sleep_run", stage="structural", model="claude-sonnet-5",
                            connection="claude-plan", billing="subscription", invocations=0, duration_ms=90000,
                            refs={"cycle_id": "sleep_x", "episodes_processed": 4}))
    tm.record(tm.UsageEvent(ts="2026-08-28T09:00:00.000Z", kind="agentic_write", stage="driver", connection="session",
                            engine="mcp-client", billing="subscription", refs={"entity_id": "a"}))
    tm.record(tm.UsageEvent(ts="2026-06-01T09:00:00.000Z", kind="llm_call", stage="ask", model="gpt-5.4-mini",
                            connection="byok-openai", input_tokens=10, output_tokens=10, cost_usd=0.5, equiv_cost_usd=0.5))
    return repo


def test_resolve_range():
    assert cs.resolve_range("30d", TODAY) == TODAY - timedelta(days=29)
    assert cs.resolve_range("month", TODAY) == date(2026, 8, 1)
    assert cs.resolve_range("all", TODAY) is None
    assert cs.resolve_range("7d", TODAY) == TODAY - timedelta(days=6)


def test_memory_write_days_counts_attributed_commits_only(env):
    days = asyncio.run(cs.memory_write_days(env))
    assert days == {"2026-08-27": 2}


def test_memory_write_days_buckets_by_the_persons_day_not_the_authors_offset(tmp_path, monkeypatch, zone):
    zone("UTC")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    repo = tmp_path / "memory"
    (repo / "entities").mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    day, msg = "2026-08-27T23:30:00-0700", "Sleep cycle\n\nx\n\nCicada-Author: gpt-5.4-mini\n"
    (repo / "entities" / "late.md").write_text(msg)
    _git(repo, "add", "-A")
    subprocess.run(["git", "commit", "-q", "-m", msg], cwd=repo, check=True,
                   env={**__import__("os").environ, "GIT_AUTHOR_DATE": day, "GIT_COMMITTER_DATE": day})
    assert asyncio.run(cs.memory_write_days(repo)) == {"2026-08-28": 1}
    zone("America/Caracas")   # 02:30 there on the 28th; the kept walk is not reused across zones
    assert asyncio.run(cs.memory_write_days(repo)) == {"2026-08-28": 1}
    zone("Pacific/Honolulu")
    assert asyncio.run(cs.memory_write_days(repo)) == {"2026-08-27": 1}


def test_streaks():
    active = {"2026-08-28", "2026-08-27", "2026-08-25", "2026-08-24", "2026-08-23"}
    assert cs.streaks(active, TODAY) == (2, 3)
    assert cs.streaks({"2026-08-27"}, TODAY) == (1, 1)  # yesterday keeps the streak alive
    assert cs.streaks(set(), TODAY) == (0, 0)


def test_summary_month(env):
    s = asyncio.run(cs.summary(env, range_="month", today=TODAY))
    assert s["cost_usd"] == pytest.approx(0.012)
    assert s["equiv_cost_usd"] == pytest.approx(0.412)
    assert s["invocations"] == 3 and s["tokens"] == 23650
    assert s["memory_writes"] == 2 and s["sleep_runs"] == 1 and s["agentic_writes"] == 1
    assert (s["streak_current"], s["streak_best"]) == (2, 2)


def test_calendar_levels_and_merge(env):
    cal = asyncio.run(cs.calendar(env, weeks=2, today=TODAY))
    assert len(cal) == 14 and cal[-1]["date"] == "2026-08-28" and cal[0]["date"] == "2026-08-15"
    d27 = next(d for d in cal if d["date"] == "2026-08-27")
    d28 = next(d for d in cal if d["date"] == "2026-08-28")
    assert d27["memory_writes"] == 2 and d27["events"] == 2 and d27["cost_usd"] == pytest.approx(0.012)
    assert d28["memory_writes"] == 0 and d28["events"] == 3 and d28["tokens"] == 22000
    assert d28["level"] == 4 and d27["level"] >= 1
    assert all(d["level"] == 0 for d in cal if d["date"] not in ("2026-08-27", "2026-08-28"))


def test_a_day_of_only_unpriced_calls_reads_unknown_never_zero(tmp_path, monkeypatch):
    """A model litellm's bundled table does not price records no figure; a bucket of only such calls is unknown."""
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    repo = tmp_path / "memory"
    repo.mkdir()
    tm.record(tm.UsageEvent(ts="2026-08-28T03:10:00.000Z", kind="llm_call", stage="extraction",
                            model="openrouter/example-lab/not-a-listed-model", connection="byok-openrouter",
                            input_tokens=1000, output_tokens=100, cost_usd=None, equiv_cost_usd=None))
    s = asyncio.run(cs.summary(repo, range_="7d", today=TODAY))
    assert s["invocations"] == 1 and s["cost_usd"] is None and s["equiv_cost_usd"] is None
    cal = asyncio.run(cs.calendar(repo, weeks=1, today=TODAY))
    assert all(d["cost_usd"] is None and d["equiv_cost_usd"] is None for d in cal)
    series = asyncio.run(cs.stats(repo, range_="7d", today=TODAY))["series"]
    assert series[0]["events"] == 1 and series[0]["cost_usd"] is None


def test_stats_breakdowns(env):
    st = asyncio.run(cs.stats(env, range_="all", today=TODAY))
    models = {m["model"]: m for m in st["by_model"]}
    assert models["claude-sonnet-5"]["tokens"] == 22000 and models["claude-sonnet-5"]["cost_usd"] is None
    assert models["gpt-5.4-mini"]["cost_usd"] == pytest.approx(0.51)
    assert {s["stage"] for s in st["by_stage"]} >= {"extraction", "disambiguation", "driver", "ask"}
    assert st["favorite_model"] == "claude-sonnet-5" and st["lifetime_tokens"] == 23670
    assert st["hour_histogram"][2] == 2 and st["hour_histogram"][3] == 2 and len(st["hour_histogram"]) == 24
    assert st["peak_day"]["date"] == "2026-08-28"
    assert st["longest_sleep_run"]["duration_ms"] == 90000 and st["longest_sleep_run"]["cycle_id"] == "sleep_x"
    assert st["first_event"] == "2026-06-01"
    assert st["series"][-1]["date"] == "2026-08-28"


def test_per_connection_pricing(env):
    events = tm.read_events()
    statuses = [
        {"id": "claude-plan", "label": "Claude plan", "billing": "subscription", "priceUsdMonth": 200.0, "connected": True},
        {"id": "byok-openai", "label": "OpenAI API key", "billing": "usage", "priceUsdMonth": None, "connected": True},
    ]
    rows = {r["id"]: r for r in cs.per_connection(events, statuses)}
    assert rows["claude-plan"]["price_usd_month"] == 200.0 and rows["claude-plan"]["cost_usd"] is None
    assert rows["claude-plan"]["equiv_cost_usd"] == pytest.approx(0.4)
    assert rows["byok-openai"]["cost_usd"] == pytest.approx(0.512)
    assert {m["model"] for m in rows["byok-openai"]["by_model"]} == {"gpt-5.4-mini", "gpt-5.4-nano"}


def test_capture_rows_are_not_activity(env):
    """G105 final review F1: a Stop hook fires after every reply of every
    session. Its `capture` ledger row must not inflate any Usage view — no
    `by_stage` row, no per-bank invocations, no hour-histogram bar, no daily
    series point, no calendar event — else the page charts the person's chat
    cadence instead of Cicada's work."""
    before = asyncio.run(cs.stats(env, range_="all", today=TODAY))
    cal_before = asyncio.run(cs.calendar(env, weeks=2, today=TODAY))
    for i in range(5):
        tm.record(tm.UsageEvent(ts=f"2026-08-26T1{i}:00:00.000Z", kind="capture", stage="capture", bank="test-bank",
                                billing="free", invocations=0, refs={"harness": "claude-code", "status": "created"}))
    after = asyncio.run(cs.stats(env, range_="all", today=TODAY))
    assert "capture" not in {s["stage"] for s in after["by_stage"]}
    assert "claude-code" not in {s["stage"] for s in after["by_stage"]}
    assert "test-bank" not in {b["bank"] for b in after["by_bank"]}
    assert after["hour_histogram"] == before["hour_histogram"]
    assert after["series"] == before["series"]
    assert after["by_stage"] == before["by_stage"] and after["by_bank"] == before["by_bank"]
    assert after["first_event"] == before["first_event"]
    cal_after = asyncio.run(cs.calendar(env, weeks=2, today=TODAY))
    assert cal_after == cal_before


def test_hook_recall_rows_are_not_activity(env):
    """G149 R-H9: the recall hook fires on every prompt of every session, the
    same cadence as a Stop-hook `capture` row (G105 final review F1), and
    `read_events` reads the sibling file it is filed in. Its row must not
    reach any Usage view either: no `by_stage` row, no per-bank count, no
    hour-histogram bar, no daily series point, no calendar event."""
    before = asyncio.run(cs.stats(env, range_="all", today=TODAY))
    cal_before = asyncio.run(cs.calendar(env, weeks=2, today=TODAY))
    for i in range(5):
        tm.record(tm.UsageEvent(ts=f"2026-08-26T1{i}:00:00.000Z", kind=tm.HOOK_RECALL_KIND, stage="hook_recall",
                                bank="test-bank", billing="free", invocations=0,
                                refs={"harness": "claude-code", "event": "user_prompt_submit", "reason": "no_match"}))
    assert len([e for e in tm.read_events() if e.kind == tm.HOOK_RECALL_KIND]) == 5, "the rows were written"
    after = asyncio.run(cs.stats(env, range_="all", today=TODAY))
    assert "hook_recall" not in {s["stage"] for s in after["by_stage"]}
    assert "test-bank" not in {b["bank"] for b in after["by_bank"]}
    assert after["hour_histogram"] == before["hour_histogram"] and after["series"] == before["series"]
    assert after["first_event"] == before["first_event"]
    assert asyncio.run(cs.calendar(env, weeks=2, today=TODAY)) == cal_before

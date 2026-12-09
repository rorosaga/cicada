"""The Writer shadow (`lazy_articles`): which pages a "write the article only when read" rule would skip, the reads of
those pages within a week, and the readout. Measurement only. Synthetic banks, invented names; ``CICADA_TELEMETRY=on``
because, like the read counter, it is a no-op with recording off (conftest forces it off)."""
from __future__ import annotations

import sqlite3
import subprocess
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest

from api.scripts import lazy_articles_readout
from api.services import bank_registry, lazy_articles, markdown_parser, page_reads
from api.tests._modes import has_mode

NIGHT = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    for var in ("CICADA_CAPTURE", "CICADA_RECALL"):
        monkeypatch.delenv(var, raising=False)
    page_reads.reset()
    lazy_articles.reset()
    yield
    page_reads.reset()
    lazy_articles.reset()


@pytest.fixture
def bank(tmp_path):
    b = tmp_path / "bank"
    for sub in ("entities", "inbox", "episodes"):
        (b / sub).mkdir(parents=True)
    markdown_parser.write(b / "_state.md", {"type": "state"}, "")
    subprocess.run(["git", "init", "-q"], cwd=b, check=True)
    bank_registry.ensure_bank_ids(b)
    return b


def job(pid: str, *, create=False, article=True, no_rewrite=False) -> dict:
    return {"change": {"id": pid, "action": "create" if create else "update"},
            "article": {"prompt": "x"} if article else None, "no_rewrite": no_rewrite}


def rows(bank, table: str) -> list[tuple]:
    path = lazy_articles.path_for(page_reads.bank_key(bank))
    if not path.is_file():
        return []
    with closing(sqlite3.connect(str(path))) as conn:   # closed, not only committed: Windows cannot delete an open file
        return conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3").fetchall()


def test_logs_only_writer_calls_with_the_rules_that_would_skip_them(bank):
    page_reads.count(bank, "read-yesterday", "app", today=NIGHT - timedelta(days=1))
    page_reads.count(bank, "read-long-ago", "app", today=NIGHT - timedelta(days=45))
    page_reads.count(bank, "shown-once", "mcp-recall", today=NIGHT - timedelta(days=3))
    jobs = [job("never-read", create=True), job("read-yesterday"), job("read-long-ago"), job("shown-once"),
            job("stub", article=False, no_rewrite=True),     # the deterministic merge: no Writer call
            job("synth", article=False, no_rewrite=False)]   # a synthesis call: counted
    assert lazy_articles.log_night(bank, jobs, night=NIGHT, run_id="run-1") == 5
    got = {r[2]: (r[3], r[4]) for r in rows(bank, "nights")}
    assert "stub" not in got
    assert got["never-read"] == ("create", "never_read,unread_30d,faint")
    assert got["synth"] == ("update", "never_read,unread_30d,faint")
    assert got["read-yesterday"] == ("update", "")
    assert got["read-long-ago"] == ("update", "unread_30d,faint")
    assert got["shown-once"] == ("update", "faint")
    assert {r[1] for r in rows(bank, "nights")} == {"run-1"}


def test_nothing_outside_a_run_with_recording_off_or_in_a_spawn(bank, monkeypatch):
    assert lazy_articles.log_night(bank, [job("a")], night=NIGHT) == 0   # no run id: a test, a benchmark
    monkeypatch.setenv("CICADA_TELEMETRY", "off")
    assert lazy_articles.log_night(bank, [job("a")], night=NIGHT, run_id="r") == 0
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    monkeypatch.setenv("CICADA_CAPTURE", "off")
    assert lazy_articles.log_night(bank, [job("a")], night=NIGHT, run_id="r") == 0
    assert not lazy_articles.path_for(page_reads.bank_key(bank)).exists()


def test_stops_after_seven_nights(bank):
    for k in range(lazy_articles.MAX_NIGHTS):
        assert lazy_articles.log_night(bank, [job(f"p{k}")], night=NIGHT + timedelta(days=k), run_id=f"r{k}") == 1
    # A later batch of the last night still logs; an eighth night does not.
    last = NIGHT + timedelta(days=lazy_articles.MAX_NIGHTS - 1)
    assert lazy_articles.log_night(bank, [job("late-batch")], night=last, run_id="r6") == 1
    assert lazy_articles.log_night(bank, [job("p8")], night=last + timedelta(days=1), run_id="r8") == 0


def test_reads_of_logged_pages_are_kept_by_day_and_how_within_the_window(bank):
    lazy_articles.log_night(bank, [job("alpha"), job("beta")], night=NIGHT, run_id="r")
    page_reads.count(bank, "alpha", "mcp-recall", today=NIGHT + timedelta(days=2))   # shown
    page_reads.count(bank, "alpha", "app", today=NIGHT + timedelta(days=2))          # then opened, same day
    page_reads.count(bank, "gamma", "app", today=NIGHT + timedelta(days=2))          # never logged
    page_reads.count(bank, "beta", "ask", today=NIGHT + timedelta(days=9))           # past the window
    lazy_articles.note_hook(bank, ["beta"], today=NIGHT + timedelta(days=1))
    assert rows(bank, "reads") == [("alpha", (NIGHT + timedelta(days=2)).isoformat(), "opened"),
                                   ("alpha", (NIGHT + timedelta(days=2)).isoformat(), "shown"),
                                   ("beta", (NIGHT + timedelta(days=1)).isoformat(), "hook")]


def test_readout_gives_the_miss_rate_per_rule_on_closed_nights(bank, capsys):
    jobs = [job("opened-later"), job("shown-later"), job("hook-only"), job("never-again"), job("read-before")]
    page_reads.count(bank, "read-before", "app", today=NIGHT - timedelta(days=2))
    lazy_articles.log_night(bank, jobs, night=NIGHT, run_id="r")
    page_reads.count(bank, "opened-later", "app", today=NIGHT + timedelta(days=3))
    page_reads.count(bank, "shown-later", "ask", today=NIGHT + timedelta(days=6))
    lazy_articles.note_hook(bank, ["hook-only"], today=NIGHT + timedelta(days=1))
    lazy_articles.log_night(bank, [job("open-night")], night=NIGHT + timedelta(days=5), run_id="r2")

    out = lazy_articles.readout(bank, today=NIGHT + timedelta(days=8))
    assert out["nights_closed"] == [NIGHT.isoformat()]
    assert out["nights_open"] == [(NIGHT + timedelta(days=5)).isoformat()]
    assert out["writer_calls"] == 5
    never = out["rules"]["never_read"]
    assert never["skipped"] == 4 and never["share_of_calls"] == 0.8
    assert (never["read_opened"], never["read_real"], never["read_with_hook"]) == (1, 2, 3)
    assert never["miss_rate"] == 0.5 and never["miss_rate_with_hook"] == 0.75
    assert out["rules"]["faint"]["skipped"] == 4   # the page opened two days before is not faint

    assert lazy_articles_readout.main(["--bank", str(bank)]) == 0
    printed = capsys.readouterr().out
    assert "never_read" in printed and "opened-later" not in printed   # counts only, never an id


def test_forgotten_with_the_bank_and_on_a_hard_delete(bank):
    lazy_articles.log_night(bank, [job("alpha"), job("beta")], night=NIGHT, run_id="r")
    page_reads.count(bank, "alpha", "app", today=NIGHT + timedelta(days=1))
    assert lazy_articles.forget_pages(bank, ["alpha"]) == 2
    assert {r[2] for r in rows(bank, "nights")} == {"beta"} and rows(bank, "reads") == []
    key = page_reads.bank_key(bank)
    lazy_articles.forget_bank(key)
    assert not lazy_articles.path_for(key).exists()


def test_store_is_outside_the_bank_and_holds_no_words(bank):
    lazy_articles.log_night(bank, [job("alpha")], night=NIGHT, run_id="r")
    path = lazy_articles.path_for(page_reads.bank_key(bank))
    assert Path(bank) not in path.parents
    assert has_mode(path, 0o600)


def test_the_writer_stage_logs_its_calls_and_writes_the_same(tmp_path, monkeypatch):
    """A real Stage 3 over a synthetic bank inside a Sleep run's scope: the shadow logs one row per page the Writer
    called a model for, and the stage's changes are byte-identical with the shadow on and off."""
    import asyncio
    import json
    import shutil

    from api.services import agent_engine
    from api.services import conflict_resolver as cr
    from api.tests import test_conflict_resolver_concurrency as tc

    template = tmp_path / "template"
    tc._build_bank(template)

    def run(work: Path) -> str:
        shutil.copytree(template, work)
        subprocess.run(["git", "init", "-q"], cwd=work, check=True)
        bank_registry.ensure_bank_ids(work)
        monkeypatch.setenv("CICADA_MEMORY_PATH", str(work))
        monkeypatch.setattr(cr.litellm, "acompletion", tc._Engine(3))
        settings = tc._settings(True, 1)

        async def stage():
            with agent_engine.use_scope("sleep:cyc-test"):
                return await cr.resolve_and_prune(tc._batch(), tc._load_existing(work), settings, now=tc.NOW, tuning={})

        return json.dumps(asyncio.run(stage()), sort_keys=True, default=str)

    on = run(tmp_path / "on")
    logged = rows(tmp_path / "on", "nights")
    assert logged and {r[1] for r in logged} == {"cyc-test"} and {r[0] for r in logged} == {tc.NOW.date().isoformat()}
    assert all(r[4] == "never_read,unread_30d,faint" for r in logged)   # nothing in this bank was ever read
    monkeypatch.setenv("CICADA_TELEMETRY", "off")
    off = run(tmp_path / "off")
    assert rows(tmp_path / "off", "nights") == []
    assert on.replace(str(tmp_path / "on"), "B") == off.replace(str(tmp_path / "off"), "B")

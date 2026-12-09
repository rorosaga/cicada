"""An article waits for a read (G256 step 3, ruling 70 amended 2026-12-09): with articles on, a page no one has read lately gets the
deterministic merge and the `prose_owed` stamp instead of a writer call; a read brings it back, and the next Sleep
writes it once. Synthetic bank, invented names; ``CICADA_TELEMETRY=on`` because the read counter is a no-op with
recording off (conftest forces it off), and with the counter off nothing waits."""
from __future__ import annotations

import asyncio
import subprocess
from datetime import datetime, timedelta

import pytest

from api.config import Settings
from api.services import bank_registry, conflict_resolver as cr, entity_article, entity_body as body
from api.services import lazy_articles, page_reads, prose_owed
from api.tests.test_prose_owed import SAID, _bank, _existing, _page, _update

NOW = datetime(2026, 12, 1, 3, 0)
NIGHT = NOW.date()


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
def engine(tmp_path, monkeypatch):
    e = _bank(tmp_path, monkeypatch)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    bank_registry.ensure_bank_ids(tmp_path)
    return e


def _stage(tmp_path, changes, prose="all", **over) -> list[dict]:
    settings = Settings(_env_file=None, page_articles_enabled=True, sleep_writer_light_tier=False,
                        CICADA_MEMORY_PATH=str(tmp_path), **over)
    out = asyncio.run(cr.resolve_and_prune(changes, _existing(tmp_path), settings, decay=False, prose=prose, now=NOW))
    cr.apply_changes(out, tmp_path)
    return out


def _opened(tmp_path, day):
    page_reads.count(tmp_path, "alpha-project", "app", today=day)


def test_an_unread_page_is_merged_and_stamped_with_no_call(tmp_path, engine):
    out = _stage(tmp_path, [_update("ep_2026-11-30_001", "2026-11-30", summary=SAID, key_facts=["Has 40 users."])])
    assert engine.articles == 0
    page = _page(tmp_path)
    facts = body._bullet_lines(body.parse_sections(page.body)["Key Facts"])
    assert {"Has 40 users.", SAID} <= set(facts)          # everything the update said is on the page now
    assert page.frontmatter[prose_owed.KEY]["days"] == ["2026-11-30"]
    # Not owed to this run's finishing pass: it waits for a read, not for the end of the run.
    assert [c[prose_owed.KEY].get("waits") for c in out if c.get(prose_owed.KEY)] == [True]


def test_a_read_brings_it_back_and_the_next_sleep_writes_it_once(tmp_path, engine):
    _stage(tmp_path, [_update("ep_2026-11-30_001", "2026-11-30", summary=SAID, key_facts=["Has 40 users."])])
    _stage(tmp_path, [])                                   # still unread: no call, still owed
    assert engine.articles == 0 and prose_owed.owed(_page(tmp_path).frontmatter)
    _opened(tmp_path, NIGHT)                               # opened the same day, before tonight's Sleep
    out = _stage(tmp_path, [])
    assert engine.articles == 1 and [c["action"] for c in out] == ["prose"]
    page = _page(tmp_path)
    assert prose_owed.KEY not in page.frontmatter
    assert entity_article.stamped(page.frontmatter, body.parse_sections(page.body))
    _stage(tmp_path, [])
    assert engine.articles == 1                            # written once


def test_a_page_read_lately_is_written_in_its_own_cycle(tmp_path, engine):
    _opened(tmp_path, NIGHT - timedelta(days=3))
    _stage(tmp_path, [_update("ep_2026-11-30_001", "2026-11-30", key_facts=["Has 40 users."])])
    assert engine.articles == 1
    assert prose_owed.KEY not in _page(tmp_path).frontmatter


def test_a_page_read_once_long_ago_waits(tmp_path, engine):
    _opened(tmp_path, NIGHT - timedelta(days=60))
    _stage(tmp_path, [_update("ep_2026-11-30_001", "2026-11-30", key_facts=["Has 40 users."])])
    assert engine.articles == 0 and prose_owed.owed(_page(tmp_path).frontmatter)


@pytest.mark.parametrize("why", ["lazy off", "counter off"])
def test_every_page_is_written_as_before_when_nothing_can_wait(tmp_path, engine, monkeypatch, why):
    over = {}
    if why == "lazy off":
        over["page_articles_lazy"] = False
    else:
        monkeypatch.setenv("CICADA_TELEMETRY", "off")
    _stage(tmp_path, [_update("ep_2026-11-30_001", "2026-11-30", key_facts=["Has 40 users."])], **over)
    assert engine.articles == 1


def test_a_drain_batch_still_defers_to_the_finishing_pass_which_leaves_an_unread_page_waiting(tmp_path, engine):
    out = _stage(tmp_path, [_update("ep_2026-11-30_001", "2026-11-30", key_facts=["Has 40 users."])], "defer")
    assert [c[prose_owed.KEY].get("waits") for c in out if c.get(prose_owed.KEY)] == [None]   # lever 1's own
    _stage(tmp_path, [])                                   # the finishing pass
    assert engine.articles == 0 and prose_owed.owed(_page(tmp_path).frontmatter)


def test_the_shadow_still_logs_the_pages_that_wait(tmp_path, engine, monkeypatch):
    monkeypatch.setattr(lazy_articles, "_run_id", lambda: "sleep_test")
    _stage(tmp_path, [_update("ep_2026-11-30_001", "2026-11-30", key_facts=["Has 40 users."])])
    _stage(tmp_path, [])
    import sqlite3

    with sqlite3.connect(str(lazy_articles.path_for(page_reads.bank_key(tmp_path)))) as conn:
        pages = conn.execute("SELECT page, rules FROM nights").fetchall()
    assert pages == [("alpha-project", "never_read,unread_30d,faint")]

"""Brief start_latency (2026-12-15): the reading sentence's counts are kept, never walked inside a note.

On a 15,000-page bank with every page parsed, the derived part of the reading-queue count took ~600 ms and the tracked
sources due ~70 ms, on every request: every session start ran to its 800 ms budget and most prompts past their 300 ms.
A bounded caller now reads what the background run kept; the recall process's warm-up readies a start first."""
from __future__ import annotations

import threading
import time

import pytest

from _reading_fixtures import enable, put_page
from _synthetic_bank import _bank
from api import hook_server
from api.services import (bank_index, hook_recall, media_ingestor, reading_asks, reading_queue, reading_walls,
                          source_refresh)

ART = "https://articles.paperfold.io/post/{}"


@pytest.fixture
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    reading_walls.reset_memo()
    bank_index.invalidate()
    hook_recall.reset()
    m = _bank(tmp_path)
    (m / "sources").mkdir(exist_ok=True)
    yield m
    hook_recall.reset()


def _join_warm():
    for t in [t for t in threading.enumerate() if t.name == "reading-warm"]:
        t.join(10)


def _no_walk(monkeypatch):
    def walked(*a, **k):
        raise AssertionError("a bounded count walked the pages")

    monkeypatch.setattr(reading_queue, "site_entries", walked)
    monkeypatch.setattr(reading_walls, "scan", walked)
    monkeypatch.setattr(bank_index, "is_warm", walked)


def test_a_kept_count_is_read_and_the_pages_are_never_walked_for_it(memory, monkeypatch):
    put_page(memory, "a", ART.format(1), fetch_status="blocked")
    put_page(memory, "b", ART.format(2), fetch_status="blocked")
    enable(sites=("paperfold.io",))
    reading_queue.keep_counted(memory)
    assert reading_queue.kept_derived(memory) == 2
    _no_walk(monkeypatch)
    assert reading_queue.counts(memory, warm_only=True, deadline=time.monotonic() - 1) == (0, 2), \
        "past its deadline a bounded caller still has the kept count"


def test_an_old_count_is_served_and_counted_again_in_the_background(memory, monkeypatch):
    put_page(memory, "a", ART.format(1), fetch_status="blocked")
    enable(sites=("paperfold.io",))
    reading_queue.keep_counted(memory)
    put_page(memory, "b", ART.format(2), fetch_status="blocked")   # saved since
    bank_index.invalidate(memory)
    monkeypatch.setattr(reading_queue, "DERIVED_KEEP_S", 0.0)
    assert reading_queue.counts(memory, warm_only=True)[1] == 1, "the kept count answers at once"
    _join_warm()
    assert reading_queue.kept_derived(memory) == 2, "the background run counted the new page"
    assert reading_queue.counts(memory, warm_only=True)[1] == 2


def test_a_read_recorded_since_is_counted_again_in_the_background(memory):
    url = ART.format(1)
    put_page(memory, "a", url, fetch_status="blocked")
    put_page(memory, "b", ART.format(2), fetch_status="blocked")
    enable(sites=("paperfold.io",))
    reading_queue.keep_counted(memory)
    reading_asks.ask(memory, media_ingestor.url_hash(url), host="articles.paperfold.io", host_class="public")
    reading_asks.record_outcome(memory, media_ingestor.url_hash(url), "blocked")
    reading_queue.counts(memory, warm_only=True)
    _join_warm()
    assert reading_queue.kept_derived(memory) == 1, "an agent's read changed the rows: counted again, not left a minute"


def test_a_change_of_the_persons_sites_is_counted_at_once(memory):
    put_page(memory, "a", ART.format(1), fetch_status="blocked")
    put_page(memory, "l", "https://www.linkedin.com/in/alpha")
    enable(sites=("paperfold.io",))
    reading_queue.keep_counted(memory)
    enable(sites=("paperfold.io", "linkedin"))
    assert reading_queue.counts(memory, warm_only=True, deadline=time.monotonic() + 5)[1] == 2


def test_the_hook_reads_the_kept_sources_due_count(memory, monkeypatch):
    calls = []
    monkeypatch.setattr(source_refresh, "agent_due", lambda mp, **k: calls.append(1) or [object()] * 3)
    assert hook_recall.refresh_line_for(memory) == hook_recall.recall_text.refresh_line(3)
    assert hook_recall.refresh_line_for(memory) == hook_recall.recall_text.refresh_line(3)
    assert calls == [1], "the second start read the kept count"
    monkeypatch.setattr(hook_recall, "REFRESH_KEEP_S", 0.0)
    monkeypatch.setattr(hook_recall, "KEPT_COUNT_AFTER_S", 0.0)
    hook_recall.refresh_line_for(memory)
    deadline = time.monotonic() + 5
    while len(calls) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(calls) == 2, "an old count is counted again after the answer"


def test_a_change_of_the_switches_counts_the_sources_at_once(memory, monkeypatch):
    calls = []
    monkeypatch.setattr(source_refresh, "agent_due", lambda mp, **k: calls.append(1) or [])
    hook_recall.refresh_line_for(memory)
    enable(sites=("paperfold.io",))
    hook_recall.refresh_line_for(memory)
    assert calls == [1, 1]


def test_the_warm_up_readies_a_start_before_it_walks_the_index(tmp_path, monkeypatch):
    order = []
    monkeypatch.setattr(hook_recall, "keep_start_ready", lambda *a, **k: order.append("start"))
    from api.services import search_index

    monkeypatch.setattr(search_index, "ensure_fresh", lambda *a, **k: order.append("index"))
    monkeypatch.setattr(search_index, "warm_reads", lambda *a, **k: None)
    monkeypatch.setattr(hook_recall, "prompt_context", lambda *a, **k: None)
    from api.services import bank_registry, question_meaning

    monkeypatch.setattr(question_meaning, "warm", lambda *a, **k: None)
    monkeypatch.setattr(bank_registry, "capture_bank", lambda root: type("T", (), {"path": tmp_path})())
    hook_server.warm_up(tmp_path)
    assert order == ["start", "index"]


def test_the_link_index_is_parsed_once_until_its_file_changes(memory, monkeypatch):
    url = "https://blog.elsewhere.io/asked"
    put_page(memory, "asked", url)
    enable(sites=("paperfold.io",))
    reading_asks.ask(memory, media_ingestor.url_hash(url), host="blog.elsewhere.io", host_class="public")
    loads = []
    real = media_ingestor.load_url_index
    monkeypatch.setattr(media_ingestor, "load_url_index", lambda mp: loads.append(1) or real(mp))
    assert reading_queue.counts(memory, warm_only=True)[0] == 1
    assert reading_queue.counts(memory, warm_only=True)[0] == 1
    assert loads == [1]
    put_page(memory, "other", "https://blog.elsewhere.io/other")   # the index is written again
    loads.clear()
    reading_queue.counts(memory, warm_only=True)
    assert loads == [1], "a changed file is read again"


def test_starts_that_arrive_together_share_the_walk(memory, monkeypatch):
    from api.services import continuity, continuity_sessions

    walks = []

    def slow(*a, **k):
        walks.append(1)
        time.sleep(0.2)
        return continuity.Snapshot({}, complete=True)

    monkeypatch.setattr(continuity, "refresh_index", slow)
    paths = continuity_sessions.bank_paths_for(memory)
    got = []
    threads = [threading.Thread(target=lambda: got.append(continuity.pointer(
        memory, bank_paths=paths, session_id=None, cwd="/tmp/x", deadline=time.monotonic() + 2))) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == 6 and all(g is not None and g.complete for g in got)
    assert len(walks) <= 2, "six starts at once walked the sessions once (or twice: one began before some arrived)"

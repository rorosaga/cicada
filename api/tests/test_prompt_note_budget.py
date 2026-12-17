"""Ruling 86 (a), 2026-12-01: the prompt's note arrives. The note's 300 ms budget timed out on 200 of 203 prompts on the
owner's bank: whole-table scans (`count(*)` on an FTS5 table, the unread and saved scans) and the bank's stat-walk ran
on every message. These pin what moved off the prompt path. Invented values only."""
from __future__ import annotations

import pytest

from api.services import bank_index, markdown_parser, saved_lookup, search_index


@pytest.fixture(autouse=True)
def _fresh_state():
    bank_index.invalidate()
    search_index.reset()
    yield
    search_index.reset()
    bank_index.invalidate()


def _bank(tmp_path):
    memory = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (memory / sub).mkdir(parents=True)
    markdown_parser.write(memory / "entities" / "alpha-project.md",
                          {"name": "Alpha Project", "type": "project", "status": "active", "confidence": 0.5,
                           "tags": [], "aliases": []}, "## Summary\nA synthetic fixture.\n")
    search_index.rebuild(memory)
    return memory


def _episode(memory, eid, *, unread: bool):
    markdown_parser.write(memory / "episodes" / f"{eid}.md",
                          {"id": eid, "title": "A chat", "timestamp": "2026-12-01T09:00:00+00:00",
                           "harness": "claude-code", "session_id": f"ses-{eid}", "processed": not unread},
                          "user: planning the lantern build for alpha-project\n\nassistant: noted\n")


def test_a_row_count_is_reused_and_served_as_is_on_the_prompt_path(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    clock = [1000.0]
    with search_index.Reader(memory) as reader:
        first = search_index.row_count(reader.conn, "ent", clock=lambda: clock[0])
        clock[0] += search_index.ROW_COUNT_TTL_S + 1
        with search_index.serving_as_is():
            assert search_index.row_count(reader.conn, "ent", clock=lambda: clock[0]) == first
        assert search_index.row_count(reader.conn, "ent", clock=lambda: clock[0]) == first   # counted again
    with pytest.raises(ValueError):
        search_index.row_count(None, "docs")


def test_serving_as_is_never_walks_the_bank_inline(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    import threading

    walked = []
    real = search_index._diff
    monkeypatch.setattr(search_index, "_diff", lambda *a: walked.append(threading.current_thread().name) or real(*a))
    with search_index.serving_as_is():
        assert search_index.ensure_fresh(memory, max_age_s=0) == "stale"
    assert search_index.wait_idle(memory, timeout=10)
    assert walked and set(walked) == {"cicada-search-index"}   # only the background worker walked the bank


def test_the_unread_conversations_follow_the_index_generation(tmp_path):
    memory = _bank(tmp_path)
    _episode(memory, "ep_2026-12-01_001", unread=True)
    search_index.ensure_fresh(memory, wait=True, max_age_s=0)
    with search_index.Reader(memory) as reader:
        assert list(reader.unread_episodes().values()) == ["ep_2026-12-01_001"]
    _episode(memory, "ep_2026-12-01_002", unread=True)
    search_index.ensure_fresh(memory, wait=True, max_age_s=0)
    with search_index.Reader(memory) as reader:
        assert sorted(reader.unread_episodes().values()) == ["ep_2026-12-01_001", "ep_2026-12-01_002"]
        assert saved_lookup._saved_no_page(reader.conn) == {}


def test_the_background_worker_warms_what_the_note_reads(tmp_path):
    memory = _bank(tmp_path)
    search_index.warm_reads(memory)
    assert any(table == "pas" for (_path, table) in search_index._ROW_COUNTS)
    assert search_index._UNREAD

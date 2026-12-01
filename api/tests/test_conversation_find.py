"""G110 slice 4 (owner 2026-12-01): `cicada_continue(query=…)` finds a captured agent session by topic, so an app with
no folder (claude.ai, its desktop and phone apps, ChatGPT) can pick it up; the remote door reads it by id or topic
under `sources`. Synthetic banks only."""
from __future__ import annotations

import pytest

from _continuity_fixtures import sid, write_session
from api.services import continuity, conversation_find, mcp_tools

TOPIC = [("user", "should I apply to alpha-company or do a master's first?"), ("assistant", "Let's weigh both."),
         ("user", "draft the note to bob-example about the contract"), ("assistant", "Here is a draft.")]
OTHER = [("user", "fix the flaky fixture loader"), ("assistant", "Done.")]


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    m = tmp_path / "memory"
    (m / "episodes").mkdir(parents=True)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(m))
    continuity.reset()
    write_session(m, 1, OTHER, cwd="/home/example/code", start=0)
    write_session(m, 2, TOPIC, cwd="/home/example/elsewhere", start=60)
    # A note an agent saved inside session 2: it carries that session's id, and it is what names the topic.
    (m / "episodes" / "ep_2026-09-03_009.md").write_text(
        f"---\nid: ep_2026-09-03_009\nsource: mcp\nsession_id: {sid(2)}\nharness: claude-code\nprocessed: true\n"
        "title: Career plan\n---\nThinking about the master's decision.\n")
    return m


def _search(hits):
    return lambda _q, _k: list(hits)


def test_a_note_saved_in_a_session_finds_that_session(bank):
    found, complete = conversation_find.find(bank, bank_paths=(bank,), query="masters decision",
                                             search=_search(["ep_2026-09-03_009"]))
    assert complete and [row["id"] for _, row in found] == ["ep_2026-09-03_002"]
    text = conversation_find.list_text(bank, found, query="masters decision", complete=complete)
    assert 'cicada_continue(session="ep_2026-09-03_002")' in text
    assert "First request: \"should I apply" in text and "Latest request: \"draft the note" in text
    assert "not yet read by Sleep" in text


def test_hits_on_one_session_list_it_once_best_first(bank):
    found, _ = conversation_find.find(bank, bank_paths=(bank,), query="x",
                                      search=_search(["ep_2026-09-03_001", "ep_2026-09-03_009", "ep_2026-09-03_002"]))
    assert [row["id"] for _, row in found] == ["ep_2026-09-03_001", "ep_2026-09-03_002"]


def test_no_query_lists_the_newest_and_no_match_says_so(bank):
    found, _ = conversation_find.find(bank, bank_paths=(bank,), query="", search=_search([]))
    assert [row["id"] for _, row in found] == ["ep_2026-09-03_002", "ep_2026-09-03_001"]
    assert "No captured agent conversation matches" in conversation_find.list_text(bank, [], query="z", complete=True)


def test_read_text_by_topic_then_by_id(bank, monkeypatch):
    monkeypatch.setattr(mcp_tools, "unread_matches", lambda _m, _q, _k: ["ep_2026-09-03_009"])
    listed = conversation_find.read_text(bank, root=bank, session=None, before=None, query="masters")
    assert listed.data["episode_ids"] == ["ep_2026-09-03_002"]
    read = conversation_find.read_text(bank, root=bank, session="ep_2026-09-03_002", before=None, query=None)
    assert read.data["episode_id"] == "ep_2026-09-03_002" and "draft the note to bob-example" in str(read)

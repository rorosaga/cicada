"""Ruling 106 (owner 2026-12-08): Cicada names the agent a conversation or a write came from — Claude Code, Codex,
ChatGPT, Gemini — with its model when the record holds one, and says "an unknown agent" when it does not; never "an
agent". One helper (`agent_name`) feeds every surface, so none phrases it its own way."""
from __future__ import annotations

import pytest

from api.services import (agent_name, episode_actor, fact_sources, question_origin, state_dictionary,
                          write_trace)


@pytest.mark.parametrize("harness, model, said", [
    ("claude-code", "claude-opus-5-5", "Claude Code (Opus)"),
    ("claude-code", None, "Claude Code"),
    ("codex", "gpt-5.5-codex", "Codex (GPT-5.5)"),
    ("chatgpt", None, "ChatGPT"),
    ("gemini-web", "gemini-2.5-pro", "Gemini (2.5 Pro)"),
    ("cursor", None, "Cursor"),
    ("claude-web", None, "Claude"),
    ("claude", None, "Claude"),                      # a remote connector's app id
    (None, "claude-opus-5-5", "an unknown agent"),   # a model alone does not say where it ran
    ("unknown", None, "an unknown agent"),
    ("agent", None, "an unknown agent"),
    ("", None, "an unknown agent"),
    ("sleep", None, "Cicada"),                       # Cicada's own agent stays Cicada
    ("gpt-5.4-mini", None, "Cicada"),                # a Sleep model's stamp: Cicada's work, never named by its model
])
def test_the_one_helper_names_the_agent_or_says_it_is_unknown(harness, model, said):
    assert agent_name.name(harness, model) == said


def test_sentence_starts_and_possessives():
    assert agent_name.cap(agent_name.UNKNOWN) == "An unknown agent"
    assert agent_name.cap("claude.ai") == "claude.ai"
    assert agent_name.possessive("Codex") == "Codex's"
    assert agent_name.possessive("Claude Code (Opus)") == "Claude Code (Opus)'s"


def test_an_episode_is_named_by_its_harness_and_last_models_turn():
    fm = {"harness": "claude-code", "session_id": "s1",
          "turns": [{"offset": 0, "speaker": "user"}, {"offset": 9, "speaker": "assistant", "model": "claude-sonnet-5-5"}]}
    assert agent_name.of_episode(fm) == "Claude Code (Sonnet)"
    assert agent_name.of_episode({"origin": "chatgpt-export"}) == "ChatGPT"
    assert agent_name.of_episode({"source": "mcp", "origin": "mcp"}) == agent_name.UNKNOWN


def test_ask_and_recall_name_a_saved_note_by_its_agent():
    note = {"source": "mcp", "origin": "mcp", "session_id": "s1", "harness": "codex"}
    assert episode_actor.actor(note, ids=False) == "Codex's saved note"
    assert episode_actor.actor({"source": "mcp", "origin": "mcp"}) == "an unknown agent's saved note"
    assert "an agent" not in str(episode_actor.actor({"harness": "codex", "session_id": "s2"}, ids=False))


def test_the_handshake_marks_an_agents_note_by_its_name():
    assert state_dictionary.agent_note_mark({"agent": "Claude Code"}) == "Claude Code's note"
    assert state_dictionary.agent_note_mark({}) == "an unknown agent's note"   # a row written before ruling 106


def test_a_question_card_says_which_agent_asked():
    asked = question_origin.of({"kind": "page_edit", "proposed_by": "codex", "trigger": "mcp/codex"})
    assert (asked.how, asked.agent, asked.by) == ("agent", "codex", "Codex")
    line = question_origin.line({"kind": "page_edit", "proposed_by": "codex", "created_date": "2026-11-23"},
                                "2026-11-24")
    assert line == "Asked yesterday by Codex (proposed through Cicada's tools)."


def test_sources_say_who_added_a_source():
    ref = "https://example.com/team"
    for by, said in (("codex", f"Codex added {ref} as where to check this"),
                     ("agent", f"An unknown agent found {ref} as where to check this")):
        assert fact_sources.hint_from([{"ref": ref, "kind": "url", "predicate": "works-at", "added_by": by}],
                                      "works-at") == said


def test_a_write_trace_names_who_began_the_turn():
    assert write_trace.asker_words("peer", "claude-code") == "another Claude Code session"
    assert write_trace.asker_words("headless", "claude-code") == "a script"
    assert write_trace.asker_words("peer", None) == agent_name.UNKNOWN

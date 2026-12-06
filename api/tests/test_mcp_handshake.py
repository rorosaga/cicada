"""G75 on the MCP surface: `initialize` returns `instructions`, the
`cicada_handshake` tool returns the same text, recall's hints carry the
now-view once per process, and `cicada_check_nudges` accepts `entity_ids`
(R12). Loads mcp/server.py the way test_mcp_inbox_questions.py does."""
from __future__ import annotations

import importlib.util
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from _synthetic_bank import _bank, _ok_repo, _settings

from api.services import markdown_parser, state_dictionary

REPO_ROOT = Path(__file__).resolve().parents[2]
TODAY = date(2026, 9, 3)
NOW = datetime(2026, 9, 3, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def server():
    spec = importlib.util.spec_from_file_location("cicada_mcp_server_g75", REPO_ROOT / "mcp" / "server.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["cicada_mcp_server_g75"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def bank(tmp_path, monkeypatch, server):
    memory = _bank(tmp_path)
    state_dictionary.refresh(memory, _settings(memory), force=True, today=TODAY, now=NOW, repo_resolver=_ok_repo)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_TELEMETRY", "off")
    monkeypatch.setattr(server, "get_memory_path", lambda: memory)
    monkeypatch.setattr(server, "_STATE_HINT_SENT", False)
    server.CLIENT_INFO.clear()
    return memory


def test_initialize_returns_instructions_and_captures_client_info(server, bank):
    result = server.initialize_result({"clientInfo": {"name": "claude-code", "version": "2.1"}})
    assert result["protocolVersion"] == "2024-11-05"
    assert result["serverInfo"]["name"] == "cicada-bookworm"
    assert server.CLIENT_INFO == {"name": "claude-code", "version": "2.1"}
    text = result["instructions"]
    assert text.startswith("# Cicada") and "## Claude Code" in text
    assert "`alpha-project`" in text and 'cicada_check_nudges(mode="ask", ' in text
    assert len(text) // 4 <= 1800


def test_initialize_without_client_info_is_generic(server, bank):
    result = server.initialize_result({})
    assert "## Your harness" in result["instructions"]


def test_initialize_with_no_state_file_still_answers(server, bank):
    (bank / "_state.md").unlink()
    result = server.initialize_result({"clientInfo": {"name": "codex-cli"}})
    assert "## Contract" in result["instructions"] and "has no now-view yet" in result["instructions"]


def test_handshake_tool_returns_the_same_text(server, bank):
    server.initialize_result({"clientInfo": {"name": "codex-cli"}})
    via_init = server.initialize_result({"clientInfo": {"name": "codex-cli"}})["instructions"]
    assert server.handle_tool("cicada_handshake", {}) == via_init
    tools = {t["name"]: t for t in server.TOOLS}
    assert "cicada_handshake" in tools and "instructions" in tools["cicada_handshake"]["description"]


def test_recall_hints_carry_the_state_once_per_process(server, bank, monkeypatch):
    monkeypatch.setattr(server.mcp_tools, "_vector_search_entities", lambda *a, **k: [])
    monkeypatch.setattr(server.mcp_tools, "_vector_search_episodes", lambda *a, **k: [])
    first = server.handle_recall("alpha project")
    assert "`" * 3 + "cicada-hints" in first
    assert '"state"' in first and '"alpha-project"' in first and '"pending_as_of":1' in first
    second = server.handle_recall("alpha project")
    assert '"state"' not in second, "the cursor rides once per conversation"


def test_recall_with_nothing_to_suggest_emits_no_hints_block(server, bank, monkeypatch):
    monkeypatch.setattr(server.mcp_tools, "_vector_search_entities", lambda *a, **k: [])
    monkeypatch.setattr(server.mcp_tools, "_vector_search_episodes", lambda *a, **k: [])
    out = server.handle_recall("zzzz-nothing-matches-this")
    assert "`" * 3 + "cicada-hints" not in out
    assert server._STATE_HINT_SENT is False, "an unsent cursor is not consumed"


def test_check_nudges_accepts_entity_ids(server, bank):
    markdown_parser.write(bank / "inbox" / "inbox-003.md",
                          {"kind": "decay", "status": "pending", "entity_id": "bob-example",
                           "entity_name": "Bob Example", "title": "Still in touch with Bob?", "created_date": "2026-08-01"}, "c")
    out = server.handle_tool("cicada_check_nudges", {"entity_ids": ["bob-example"]})
    assert "inbox-003" in out and "inbox-001" not in out
    schema = {t["name"]: t for t in server.TOOLS}["cicada_check_nudges"]["inputSchema"]
    assert schema["properties"]["entity_ids"]["type"] == "array"
    both = server.handle_tool("cicada_check_nudges", {})
    assert "inbox-001" in both and "inbox-003" in both


def test_check_nudges_never_returns_normalization_items(server, bank):
    """Contract item 2 says `normalization` items are app-only — so the ask
    path must actually filter them (final review)."""
    markdown_parser.write(bank / "inbox" / "inbox-004.md",
                          {"kind": "normalization", "status": "pending", "entity_id": "alpha-project",
                           "entity_name": "Alpha Project", "title": "Folded works-at into employed-by",
                           "question": "Keep the fold?", "created_date": "2026-08-01"}, "audit")
    out = server.handle_tool("cicada_check_nudges", {})
    assert "inbox-004" not in out and "inbox-001" in out
    assert "inbox-004" not in server.handle_tool("cicada_check_nudges", {"entity_ids": ["alpha-project"]})


def test_resolve_inbox_skip_writes_nothing_and_is_not_reasked(server, bank, monkeypatch):
    """`skip=true` is in the schema and is an in-process no-op: the backend is
    never called, and the id leaves this session's `cicada_check_nudges`."""
    def boom(path, payload):
        raise AssertionError(f"skip must not POST — got {path} {payload}")

    monkeypatch.setattr(server, "_backend_post", boom)
    monkeypatch.setattr(server, "_SKIPPED_INBOX_IDS", set())
    schema = {t["name"]: t for t in server.TOOLS}["cicada_resolve_inbox"]["inputSchema"]
    assert schema["properties"]["skip"]["type"] == "boolean"
    assert "inbox-001" in server.handle_tool("cicada_check_nudges", {})
    before = (bank / "inbox" / "inbox-001.md").read_text()
    out = server.handle_tool("cicada_resolve_inbox", {"id": "inbox-001", "skip": True})
    assert "Skipped inbox-001" in out and "nothing written" in out
    assert (bank / "inbox" / "inbox-001.md").read_text() == before
    assert "inbox-001" not in server.handle_tool("cicada_check_nudges", {})
    # the primer names exactly this call
    assert "`skip=true`" in server.handle_tool("cicada_handshake", {})


def test_claude_code_gets_the_contract_short_enough_for_its_cut(server, bank):
    """R-H8: Claude Code keeps 4,096 characters of `instructions` (2,048 before v2.1.296). Its contract is the short
    form, every rule in it, so the whole contract lands inside even the old cut; `cicada_handshake` stays whole."""
    from api.services import handshake

    text = server.initialize_result({"clientInfo": {"name": "claude-code", "version": "2.1"}})["instructions"]
    assert handshake.short_contract() in text and handshake._CONTRACT not in text
    assert text.index("## Now") <= 2048 + len("\n9. Reading pages for the person") + 200
    assert len(text) < len(server.handle_tool("cicada_handshake", {}))
    assert handshake._CONTRACT in server.handle_tool("cicada_handshake", {})
    for n in range(1, 9):
        assert f"\n{n}. " in handshake.short_contract()
    other = server.initialize_result({"clientInfo": {"name": "codex-cli"}})["instructions"]
    assert handshake._CONTRACT in other   # a client that keeps them whole gets the whole contract


def test_the_short_contract_names_only_tools_the_reader_holds(server):
    import re

    from api.services import handshake

    held = {t["name"] for t in server.TOOLS}
    for text in (handshake.short_contract(), handshake.short_contract(reading=True)):
        named = set(re.findall(r"`(cicada_[a-z_]+)", text))
        assert named and named <= held, named - held

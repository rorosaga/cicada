"""G118 slice 3 — trigger traces: which turn made an agent write (`write_trace`).

The harness names each tool call (Claude Code: `_meta["claudecode/toolUseId"]`); the door holds it for the call and
every write stamps it (a claim's `call`, a commit's `Cicada-Call:`, a saved episode's `call`). The Stop hook's capture
maps it to the person turn that began the agent's turn (`agent_calls`), and the read joins the two into a span.
Synthetic transcripts and banks only: real key names, placeholder words."""
from __future__ import annotations

import json
import subprocess

import pytest

from _synthetic_bank import _bank
from api.services import (
    git_service,
    markdown_parser,
    mcp_tools,
    transcript_capture as tc,
    transcript_extract as tx,
    turn_authorship,
    write_trace,
)
from api.services.claims import Claim, parse_claims
from api.services.transclusion_resolver import claim_to_model

SID = "11111111-2222-4333-8444-555555555555"
CWD = "/home/example/alpha-project"
CALL = "toolu_01AAAAAAAAAAAAAAAAAAAAAA"
CALL2 = "toolu_01BBBBBBBBBBBBBBBBBBBBBB"
ASK = "Please remember that alpha-project uses sqlite-vec."


def _line(typ, content, ts, **top):
    return json.dumps({"type": typ, "uuid": "u", "timestamp": ts, "sessionId": SID, "cwd": CWD,
                       "message": {"role": typ, "content": content}, **top})


def _user(text, ts="2026-12-07T10:00:00.000Z", **top):
    return _line("user", text, ts, **top)


def _tool(call, name="mcp__cicada__cicada_write_claim", ts="2026-12-07T10:00:02.000Z"):
    return _line("assistant", [{"type": "tool_use", "id": call, "name": name, "input": {"subject": "alpha-project"}}],
                 ts)


def _result(call, ts="2026-12-07T10:00:03.000Z"):
    return _line("user", [{"type": "tool_result", "tool_use_id": call, "content": "ok"}], ts)


def _reply(text="Noted.", ts="2026-12-07T10:00:04.000Z"):
    return _line("assistant", [{"type": "text", "text": text}], ts)


# --- the extractor ---------------------------------------------------------------------------------------------------


def test_a_cicada_call_is_tied_to_the_prompt_that_began_its_turn():
    conv = tx.extract_claude_code([_user("hello"), _reply("hi"), _user(ASK), _tool(CALL), _result(CALL), _reply()])
    [c] = conv.calls
    assert (c.call, c.tool, c.by) == (CALL, "cicada_write_claim", "typed")
    assert c.turn is conv.turns[2] and c.turn.text == ASK


def test_any_spelling_of_a_cicada_tool_counts_and_other_tools_do_not():
    assert tx.cicada_tool("mcp__plugin_cicada_cicada__cicada_edit_page") == "cicada_edit_page"
    assert tx.cicada_tool("cicada_save_url") == "cicada_save_url"
    assert tx.cicada_tool("Bash") is None and tx.cicada_tool("mcp__other__notcicada_x") is None
    conv = tx.extract_claude_code([_user(ASK), _tool("toolu_01CCCCCCCCCCCC", name="Bash"), _reply()])
    assert conv.calls == []


def test_a_turn_a_background_task_began_is_nobodys_ask():
    notice = "<task-notification>a background job finished</task-notification>"
    conv = tx.extract_claude_code([_user(ASK), _reply(), _user(notice), _tool(CALL), _result(CALL), _reply()])
    assert [(c.by, c.turn) for c in conv.calls] == [("none", None)]


def test_a_slash_command_is_the_person_asking_without_a_kept_line_and_a_reminder_changes_nothing():
    command = "<command-name>/remember</command-name><command-args>alpha-project</command-args>"
    reminder = "<system-reminder>a harness note</system-reminder>"
    conv = tx.extract_claude_code([_user(ASK), _reply(), _user(command), _tool(CALL), _result(CALL), _reply(),
                                   _user("next"), _user(reminder), _tool(CALL2), _result(CALL2), _reply()])
    first, second = conv.calls
    assert (first.by, first.turn) == ("command", None)
    assert (second.by, second.turn.text) == ("typed", "next")


def test_a_headless_prompt_is_a_script_asking():
    conv = tx.extract_claude_code([_user(ASK, entrypoint="sdk-cli"), _tool(CALL), _result(CALL), _reply()])
    assert conv.calls[0].by == "headless"


def test_a_malformed_id_is_not_kept():
    conv = tx.extract_claude_code([_user(ASK), _tool("bad id!"), _reply()])
    assert conv.calls == []


# --- the capture -----------------------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(tc, "_episode_cache", {})


@pytest.fixture
def roots(tmp_path, monkeypatch):
    claude = tmp_path / "claude-projects" / "-home-example-alpha-project"
    claude.mkdir(parents=True)
    monkeypatch.setattr(tc, "harness_root", lambda h: claude.parent)
    return claude


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_tools, "_now_ts", lambda: "2026-12-07T10:00:02Z")
    return _bank(tmp_path)


def _capture(roots, memory, lines):
    path = roots / f"{SID}.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tc.capture_transcript(memory, harness="claude-code", session_id=SID, transcript_path=str(path), cwd=CWD,
                                 keep_assistant=True)


def test_the_capture_records_the_offset_of_the_asking_turn_and_no_words(roots, bank):
    r = _capture(roots, bank, [_user("hello"), _reply("hi"), _user(ASK), _tool(CALL), _result(CALL), _reply()])
    doc = markdown_parser.parse(bank / "episodes" / f"{r.episode_id}.md", ledger=False)
    [entry] = doc.frontmatter["agent_calls"]
    assert set(entry) == {"call", "tool", "by", "at"}
    assert doc.body[entry["at"]:].startswith(f"user: {ASK}")
    assert list(doc.frontmatter)[-1] == "turns"          # the sidecar stays the last key (R-PB4)
    assert ASK not in json.dumps(doc.frontmatter)


def test_no_cicada_call_writes_no_key(roots, bank):
    r = _capture(roots, bank, [_user(ASK), _reply()])
    assert "agent_calls" not in markdown_parser.parse(bank / "episodes" / f"{r.episode_id}.md").frontmatter


# --- the seam --------------------------------------------------------------------------------------------------------


def _ctx(bank, **kw):
    return mcp_tools.ToolContext(memory_path=lambda: bank, session_id=SID, harness="claude-code", **kw)


def _claim(bank, obj, stem="alpha-project") -> Claim:
    return next(c for c in parse_claims(markdown_parser.parse(bank / "entities" / f"{stem}.md").body)
                if c.object == obj)


def test_the_call_id_is_read_from_meta_only_when_well_formed():
    assert write_trace.call_id_from_meta({"claudecode/toolUseId": CALL, "progressToken": 2}) == CALL
    assert write_trace.call_id_from_meta({"claudecode/toolUseId": "x y"}) is None
    assert write_trace.call_id_from_meta(None) is None and write_trace.call_id_from_meta({}) is None


def test_a_claim_written_inside_a_call_carries_it_and_outside_carries_none(bank):
    with write_trace.calling(CALL):
        mcp_tools.write_claim(_ctx(bank), "alpha-project", "uses", "sqlite-vec", "agent", 0.8, None, None)
    mcp_tools.write_claim(_ctx(bank), "alpha-project", "uses", "duckdb", "agent", 0.8, None, None)
    assert _claim(bank, "sqlite-vec").call == CALL
    assert _claim(bank, "duckdb").call is None
    assert "call:" not in (bank / "entities" / "alpha-project.md").read_text().split("duckdb", 1)[1].split("- id:")[0]


def test_the_commit_names_the_call(bank):
    with write_trace.calling(CALL):
        mcp_tools.write_claim(_ctx(bank), "alpha-project", "uses", "sqlite-vec", "agent", 0.8, None, None)
    body = subprocess.run(["git", "-C", str(bank), "log", "-1", "--format=%B"], capture_output=True, text=True).stdout
    assert f"{git_service.CALL_TRAILER}: {CALL}" in body and f"Cicada-Session: {SID}" in body


def test_a_saved_note_names_the_call(bank):
    with write_trace.calling(CALL):
        fm = _ctx(bank).session_frontmatter()
    assert fm["call"] == CALL
    assert "call" not in _ctx(bank).session_frontmatter()


def test_the_stdio_door_holds_the_meta_id_for_the_call(monkeypatch):
    from _stdio_server import stdio_server

    server = stdio_server()
    seen = []
    monkeypatch.setattr(server, "call_tool", lambda name, args: seen.append(write_trace.current()) or {"content": []})
    monkeypatch.setattr(server, "respond", lambda *a, **k: None)
    monkeypatch.setattr(server, "_offer_what_was_named", lambda *a, **k: None)
    monkeypatch.setattr(server, "in_engine_spawn", lambda: False)
    req = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
           "params": {"name": "cicada_recall", "arguments": {"query": "x"}, "_meta": {"claudecode/toolUseId": CALL}}}
    monkeypatch.setattr(server.sys, "stdin", [json.dumps(req) + "\n"])
    server.main()
    assert seen == [CALL] and write_trace.current() is None


# --- the join --------------------------------------------------------------------------------------------------------


def _model(bank, claim):
    return claim_to_model(claim, turns=turn_authorship.TurnAuthorship(bank)).trace


def test_a_claim_traces_to_the_persons_words(roots, bank):
    with write_trace.calling(CALL):
        mcp_tools.write_claim(_ctx(bank), "alpha-project", "uses", "sqlite-vec", "agent", 0.8, None, None)
    claim = _claim(bank, "sqlite-vec")
    assert _model(bank, claim).status == "pending"          # the Stop that captures the turn comes after the call
    r = _capture(roots, bank, [_user("hello"), _reply("hi"), _user(ASK), _tool(CALL), _result(CALL), _reply()])
    trace = _model(bank, claim)
    assert (trace.status, trace.by, trace.tool, trace.episode) == ("asked", "typed", "cicada_write_claim", r.episode_id)
    body = markdown_parser.parse(bank / "episodes" / f"{r.episode_id}.md").body
    assert body[trace.start:trace.end] == ASK


def test_a_write_nobody_asked_for_says_so(roots, bank):
    with write_trace.calling(CALL):
        mcp_tools.write_claim(_ctx(bank), "alpha-project", "uses", "sqlite-vec", "agent", 0.8, None, None)
    notice = "<task-notification>a background job finished</task-notification>"
    _capture(roots, bank, [_user(ASK), _reply(), _user(notice), _tool(CALL), _result(CALL), _reply()])
    trace = _model(bank, _claim(bank, "sqlite-vec"))
    assert (trace.status, trace.start) == ("unasked", None)


def test_an_untraced_claim_serves_null(bank):
    mcp_tools.write_claim(_ctx(bank), "alpha-project", "uses", "duckdb", "agent", 0.8, None, None)
    assert _model(bank, _claim(bank, "duckdb")) is None


def test_a_moved_body_never_highlights_the_wrong_line():
    body = "user: hello\nassistant: hi\nuser: remember this"
    assert write_trace.span_at(body, body.index("user: remember")) == (body.index("remember"), len(body))
    assert write_trace.span_at(body, body.index("assistant")) is None
    assert write_trace.span_at(body, 3) is None and write_trace.span_at(body, None) is None


def test_a_page_edit_traces_through_its_commit(roots, bank):
    import asyncio

    with write_trace.calling(CALL):
        mcp_tools.write_claim(_ctx(bank), "alpha-project", "uses", "sqlite-vec", "agent", 0.8, None, None)
    _capture(roots, bank, [_user(ASK), _tool(CALL), _result(CALL), _reply()])
    rows, _ = asyncio.run(git_service.entity_history("alpha-project", bank))
    traced = [r.trace for r in rows if r.trace is not None]
    assert [(t.status, t.call) for t in traced] == [("asked", CALL)]


def test_the_history_tabs_summary_rows_carry_the_trace_too(roots, bank):
    """The app's History tab reads `?summary=true` (`page_history.page`), not `entity_history`: its rows trace too."""
    import asyncio

    from api.services import page_history

    with write_trace.calling(CALL):
        mcp_tools.write_claim(_ctx(bank), "alpha-project", "uses", "sqlite-vec", "agent", 0.8, None, None)
    rows, _ = asyncio.run(page_history.page("alpha-project", bank))
    assert [r.trace.status for r in rows if r.trace is not None] == ["pending"]
    _capture(roots, bank, [_user(ASK), _tool(CALL), _result(CALL), _reply()])
    rows, _ = asyncio.run(page_history.page("alpha-project", bank))
    [t] = [r.trace for r in rows if r.trace is not None]
    assert (t.status, t.call, t.by) == ("asked", CALL, "typed") and t.end > t.start

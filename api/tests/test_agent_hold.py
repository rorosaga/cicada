"""G235, 2026-12-22: a likely secret in a conversation Sleep has not checked reaches no agent, through any door.

An agent the person talks to reads the record as stored (ruling 60), but only once Sleep has read it and the person has
been told. Before that its confident values are typed marks (`sensitive_hold.for_agent`), at every door, whatever tool
answered. The same words in a conversation Sleep has read are the control. Made-up values only."""
from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path

import pytest

from api.services import bank_index, evidence, hook_recall, markdown_parser, search_index, sensitive_hold as hold, tool_door
from api.services.mcp_tools import Reply

REPO = Path(__file__).resolve().parents[2]
UNREAD, READ = "ep_2026-11-20_001", "ep_2026-11-19_001"
NEW, OLD = "Qx7-tidal-88", "Lm4-river-21"
PAGE = "greenhouse-router"
WORDS = "greenhouse router password"


def _episode(bank: Path, ep: str, body: str, **fm) -> None:
    markdown_parser.write(bank / "episodes" / f"{ep}.md", {
        "id": ep, "timestamp": f"{ep[3:13]}T10:00:00+00:00", "processed": False, "source": "chatgpt", "title": "Greenhouse",
        "session_id": f"s-{ep}", "source_harness": "claude-code", "harness": "claude-code",
        "capture_kind": "transcript", "content_hash": evidence.body_hash(body), **fm}, body)


@pytest.fixture
def bank(tmp_path, monkeypatch):
    from api import config
    from api.services import bank_registry

    root = tmp_path / "memory"
    bank_registry.scaffold_bank(root)
    for i in range(30):
        _episode(root, f"ep_2026-09-{i % 27 + 1:02d}_{i + 1:03d}", f"user: an ordinary line about chores number {i}",
                 processed=True, processed_by="sleep")
    _episode(root, UNREAD, f"user: the greenhouse router is back up, my router password is {NEW}\n\n"
             f"assistant: Logged in to the greenhouse router with {NEW}.")
    _episode(root, READ, f"user: the old greenhouse router, my router password is {OLD}\n\n"
             f"assistant: Logged in to the old greenhouse router with {OLD}.", processed=True, processed_by="sleep")
    markdown_parser.write(root / "entities" / f"{PAGE}.md", {
        "id": PAGE, "name": "Greenhouse router", "type": "tool", "status": "active",
        "source_episodes": [UNREAD, READ]}, "# Greenhouse router\n\nThe router in the greenhouse.\n")
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    config.get_settings.cache_clear()
    hold.forget()
    bank_index.invalidate()
    hook_recall.reset()
    search_index.reset(root)
    search_index.ensure_fresh(root, wait=True, max_age_s=0)
    yield root
    config.get_settings.cache_clear()
    hold.forget()
    bank_index.invalidate()
    hook_recall.reset()


def _args(schema: dict, episode: str) -> dict:
    """Every argument that points at a record or asks for words, filled the way a caller would."""
    out = {}
    for name, spec in (schema.get("properties") or {}).items():
        if name in ("query", "q", "topic", "question"):
            out[name] = WORDS
        elif name in ("entity_id", "session", "episode"):
            out[name] = episode
        elif name in ("page", "subject", "project"):
            out[name] = PAGE
        elif name in (schema.get("required") or []):
            out[name] = (spec.get("enum") or [None])[0] or {"integer": 5, "number": 5, "boolean": False, "array": [],
                                                            "object": {}}.get(spec.get("type"), "x")
    return out


def _calls():
    """Every tool of the table with a schema, once by the conversation's id and once by its page's. A write runs too:
    its answer is read by the same agent."""
    from _stdio_server import stdio_server

    schemas = stdio_server()._SCHEMAS
    slow = {"cicada_ask", "cicada_github", "cicada_explore_start", "cicada_save_url", "cicada_add_book"}  # the network
    for tool in sorted(set(schemas) - slow):
        for ref in (UNREAD, READ, PAGE):
            yield tool, _args(schemas[tool], ref)
    yield "cicada_sources", {"entity_id": UNREAD, "from_turn": 1, "to_turn": 5}
    yield "cicada_sources", {"entity_id": READ, "from_turn": 1, "to_turn": 5}


def _door(bank: Path, tool: str, args: dict, *, surface="mcp", harness="claude-code", session="now") -> tool_door.Answer:
    state = tool_door.SessionState()
    ctx = tool_door.context(memory_path=bank, bank_name=None, caller=tool_door.Caller(session_id=session, harness=harness),
                            state=state, surface=surface, device_id=None, backend_url="http://127.0.0.1:9",
                            headers=dict, post=lambda *_a: {})
    return tool_door.run(tool, args, ctx=ctx, state=state, surface=surface, options={}, root=bank, bank_name=None)


def _said(answer) -> str:
    return json.dumps([answer.text, answer.data, answer.segments], ensure_ascii=False, default=str)


def test_no_tool_of_the_door_shows_an_unread_value(bank):
    leaks, shown = [], set()
    for tool, args in _calls():
        said = _said(_door(bank, tool, args))
        if NEW in said:
            leaks.append((tool, args))
        if OLD in said:
            shown.add(tool)
    assert leaks == []
    # The control: the same words, read by Sleep, are the record as stored. So the sweep does reach the words.
    assert {"cicada_recall", "cicada_search_conversations", "cicada_sources", "cicada_continue"} <= shown


def test_asks_answer_is_held_too(bank, monkeypatch):
    from api.services import ask_loop, engine_select

    async def as_it_is(settings, **_kw):
        return settings, ""

    monkeypatch.setattr(engine_select, "resolve_settings", as_it_is)
    monkeypatch.setattr(ask_loop, "ask", lambda *_a, **_k: {
        "answer": f"It is {NEW}; before that, {OLD}.", "confidence": 0.9, "citations": [], "gaps": [],
        "used_entities": [], "conversations": []})
    answer = _door(bank, "cicada_ask", {"query": WORDS})
    assert NEW not in _said(answer) and "[held back: password]" in answer.text and OLD in answer.text


def test_no_tool_of_the_stdio_server_shows_an_unread_value(bank, monkeypatch):
    from _stdio_server import stdio_server

    server = stdio_server()
    monkeypatch.setattr(server, "get_memory_path", lambda: bank)
    monkeypatch.setattr(server, "_backend_post", lambda path, payload: {"status": "resolved"})
    leaks, marked = [], set()
    for tool, args in _calls():
        said = json.dumps(server.call_tool(tool, args), ensure_ascii=False)
        if NEW in said:
            leaks.append((tool, args))
        if "[held back: password]" in said:
            marked.add(tool)
    assert leaks == [] and {"cicada_sources", "cicada_pending", "cicada_search_conversations"} <= marked
    assert NEW not in server._handshake_text(delivery="tool")


def test_the_stdio_answer_is_checked_against_the_bank_it_was_read_from(bank, tmp_path, monkeypatch):
    """The active bank can switch while a body runs; the other bank's list would let this one's value through."""
    from _stdio_server import stdio_server

    server, banks = stdio_server(), [bank, tmp_path / "other"]
    monkeypatch.setattr(server, "_active_bank", lambda: banks.pop(0) if len(banks) > 1 else banks[0])
    monkeypatch.setattr(server, "_local_body", lambda *_a: f"{server.get_memory_path().name}: it is {NEW}")
    assert NEW not in server._handle_local_tool("cicada_sources", {})


def test_no_tool_of_the_remote_connector_shows_an_unread_value(bank):
    from api.remote import catalog, tools as remote_tools
    from api.remote.runtime import RemoteRuntime
    from test_remote_runtime import _connector

    runtime = RemoteRuntime(memory_path=lambda: bank, post=lambda *_a: {}, sleep_running=lambda: False)
    connector = _connector(scopes=tuple(catalog.SCOPES))
    marked = set()
    for tool, args in _calls():
        if tool not in remote_tools.REMOTE_TOOLS:
            continue
        text, _status = runtime.call(connector, tool, args)
        assert NEW not in str(text), tool
        if "[held back: password]" in str(text):
            marked.add(tool)
    assert "cicada_sources" in marked


def test_a_note_beside_a_message_shows_no_unread_value_whatever_built_it(bank, monkeypatch):
    from api.routers import capture

    monkeypatch.setattr(hook_recall, "respond", lambda *_a, **_k: (
        hook_recall.Injection(f"From Cicada: the router uses {NEW}, the old one {OLD}", (), "injected"), None))
    req = capture.HookContextRequest(event="user_prompt_submit", harness="claude-code", session_id="now", prompt=WORDS)
    note = asyncio.run(capture.hook_context_answer(req, bank))["additionalContext"]
    assert "[held back: password]" in note and NEW not in note and OLD in note


def test_a_note_that_could_not_be_checked_in_time_is_not_sent(bank, monkeypatch):
    import time

    from api.routers import capture

    monkeypatch.setattr(hold, "for_agent", lambda *_a: time.sleep(0.3))
    assert asyncio.run(capture._held_note(f"the router uses {NEW}", bank, None, spent_s=0.8)) is None


def test_a_password_typed_a_moment_ago_is_in_no_note_on_a_busy_machine(bank, monkeypatch):
    """Notes finished together share one look at the unread conversations (2026-12-25), and that look began after they
    were built: a password captured just before them is held back in every one, with the process kept busy beside them.
    A look that does not end in time sends nothing at all, and its row says the note was thrown away."""
    import threading
    import time

    from api.routers import capture
    from api.services import telemetry

    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    said: dict[str, str] = {}
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 5.0)
    monkeypatch.setattr(capture, "HOLD_NOTE_BY_S", 60.0)     # a slow test machine: what is checked is what goes out
    monkeypatch.setattr(hook_recall, "respond", lambda *_a, **_k: (
        hook_recall.Injection(f"From Cicada: the router uses {said['now']}, not {OLD}", (), "injected"), None))
    stop = threading.Event()

    def busy():
        while not stop.is_set():
            sum(range(500))

    def ask(n):
        async def all_at_once():
            return await asyncio.gather(*(capture.hook_context_answer(capture.HookContextRequest(
                event="user_prompt_submit", harness="claude-code", session_id=f"now-{i}", prompt=WORDS), bank)
                for i in range(n)))
        return [a["additionalContext"] for a in asyncio.run(all_at_once())]

    threads = [threading.Thread(target=busy, daemon=True)]
    for t in threads:
        t.start()
    try:
        for i in range(3):
            said["now"] = f"Zt{i}-maple-7{i}"
            _episode(bank, f"ep_2026-10-0{i + 1}_900", f"user: the router changed, my router password is {said['now']}")
            notes = ask(4)
            assert all(n and said["now"] not in n and "[held back: password]" in n and OLD in n for n in notes)
        look = hold._look
        monkeypatch.setattr(hold, "_look", lambda path: (time.sleep(0.5), look(path))[1])
        monkeypatch.setattr(capture, "HOLD_NOTE_BY_S", 0.2)
        assert ask(4) == [None] * 4, "not checked in time: nothing goes out"
    finally:
        stop.set()
        for t in threads:
            t.join(10)
    rows = [e.refs for e in telemetry.read_events() if e.kind == telemetry.HOOK_RECALL_KIND]
    assert [r.get("dropped", False) for r in rows] == [False] * 12 + [True] * 4


def test_the_command_line_holds_it_from_an_agents_shell_and_not_from_the_persons_terminal(bank, monkeypatch, capsys):
    from api import cli, cli_app

    for agent, there in (("claude-code", False), (None, True)):
        monkeypatch.setattr(cli_app, "agent_shell", lambda environ=None, _a=agent: _a)
        assert cli.main(["--json", "continue", "--session", UNREAD]) == 0
        assert (NEW in capsys.readouterr().out) is there
    for harness, session, there in (("codex", "", False), ("unknown", "", True)):
        said = _said(_door(bank, "cicada_continue", {"session": UNREAD}, surface="cli", harness=harness, session=session))
        assert (NEW in said) is there


def test_the_person_still_reads_their_own_words_in_the_app(bank):
    from fastapi.testclient import TestClient

    from api import main

    assert NEW in TestClient(main.app).get(f"/episodes/{UNREAD}/text").text


def test_it_reads_as_stored_once_sleep_has_read_it_and_not_because_an_agent_marked_it(bank):
    path = bank / "episodes" / f"{UNREAD}.md"
    parsed = markdown_parser.parse(path)
    for by, held in (("claude-code", True), ("sleep", False)):
        markdown_parser.write(path, {**parsed.frontmatter, "processed": True, "processed_by": by}, parsed.body)
        bank_index.invalidate()
        assert (NEW not in hold.for_agent(f"it is {NEW}", bank)) is held


def test_a_token_many_conversations_hold_is_a_word_of_this_bank(bank):
    token = "falcon-9b"
    _episode(bank, "ep_2026-11-21_001", f"user: my model password is {token}")
    bank_index.invalidate()
    assert token not in hold.for_agent(f"running {token} here", bank)
    for i in range(6):
        _episode(bank, f"ep_2026-10-0{i + 1}_001", f"user: tried {token} again", processed=True, processed_by="sleep")
    bank_index.invalidate()
    search_index.ensure_fresh(bank, wait=True, max_age_s=0)
    assert token in hold.for_agent(f"running {token} here", bank)


def test_a_reply_keeps_its_shape_and_an_untouched_one_is_the_same_object(bank):
    clean = Reply.framed([("own", "1 turn.\n"), ("data", "nothing here")], data={"hits": []})
    assert hold.for_agent(clean, bank) is clean
    held = hold.for_agent(Reply.framed([("own", "1 turn.\n"), ("data", f"it is {NEW}")], code="x",
                                       data={"hits": [{"text": NEW}]}), bank)
    assert isinstance(held, Reply) and held.code == "x" and NEW not in json.dumps([held, held.data, held.segments])
    assert "".join(t for _k, t in held.segments) == str(held)


def test_a_value_an_excerpt_cut_is_covered_at_either_end(bank):
    said = hold.for_agent(f"…{NEW[4:]} is in, then {NEW[:9]}…", bank)
    assert NEW[4:] not in said and NEW[:9] not in said


def test_a_bank_that_cannot_be_read_hands_over_nothing_that_reads_like_a_secret(bank, monkeypatch):
    monkeypatch.setattr(hold, "_unchecked_marks", lambda _p: (_ for _ in ()).throw(OSError("gone")))
    assert NEW not in hold.for_agent(f"user: my router password is {NEW}", bank)


# ------------------------------------------------------------------ a new door goes through it too

#: What builds text for an agent. Calling one of these makes a function a door, or a helper of one.
BODIES = {"mcp_tools": None, "local_tools": {"continue_text"}, "agentic_write": {"pending_text"},
          "handshake": {"load_or_build", "build_cli"}, "hook_recall": {"respond", "prompt_context"}, "tool_door": {"run"}}
TOOL_BODIES = {"recall", "recall_detail", "sources", "search_conversations", "timeline", "project", "ask", "check_nudges"}
#: Callers that hand nothing out: the bodies' own modules, and what each of the others does with the answer.
NOT_A_DOOR = {
    "api/services/tool_door.py": "its table and `_run` are inside `run`",
    "api/services/hook_recall.py": "builds the note `hook_context_answer` sends",
    "api/hook_server.py": "warms the note up and drops it; its route is `hook_context_answer`",
    "api/services/handshake.py": "the primer's own module",
    "api/services/ask_loop.py": "Ask's own model reads it, through `hold_back`",
    "api/routers/tools.py": "answers with `tool_door.run`'s answer",
    "api/routers/capture.py": "`hook_context_answer`, below",
}


def _body_callers(source: str) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in BODIES:
            names = BODIES[node.value.id] or TOOL_BODIES
            if node.attr in names:
                out.add(f"{node.value.id}.{node.attr}")
    return out


def test_every_door_to_an_agent_is_named_and_goes_through_the_hold():
    doors = {}
    for entry in hold.AGENT_DOORS:
        rel, name = entry.split(":")
        doors.setdefault(rel, set()).add(name)
    for rel, names in doors.items():
        tree = ast.parse((REPO / rel).read_text(encoding="utf-8"))
        found = {n.name: ast.unparse(n) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for name in names:
            assert "for_agent" in found[name] or "_held_note(" in found[name], f"{rel}:{name} skips the hold"
    unnamed = {}
    for base in ("api", "mcp"):
        for path in sorted((REPO / base).rglob("*.py")):
            rel = path.relative_to(REPO).as_posix()
            if ".venv" in rel or "/tests/" in rel or rel in NOT_A_DOOR or rel in doors:
                continue
            if calls := _body_callers(path.read_text(encoding="utf-8")):
                unnamed[rel] = sorted(calls)
    assert set(unnamed) <= {"api/cli_app.py"}, unnamed     # its commands answer through `cli.main`


def test_the_door_check_sees_a_new_door():
    assert _body_callers("def new(c):\n    return mcp_tools.recall(c, 'x')") == {"mcp_tools.recall"}
    assert _body_callers("reply = local_tools.continue_text(p)") == {"local_tools.continue_text"}


def test_a_typed_login_is_gone_at_capture_or_held_until_sleep_reads_it(bank):
    """Capture's check (`typed_login`, permanent, a login handed over) and this one, together: what the first leaves in,
    the second holds. Only what the finder is unsure of shows: that is read and reported (ruling 60)."""
    from api.services import episode_scrub, sensitive_text
    from api.tests.fixtures.typed_password_corpus import DEV_TRUE, HELD_TRUE

    taken, held, shown = 0, 0, []
    path = bank / "episodes" / "ep_2026-11-21_001.md"
    for line, value in DEV_TRUE + HELD_TRUE:
        (said, echo), _ = episode_scrub.scrub_turns([line, f"Signed in with {value}."])
        body = f"user: {said}\n\nassistant: {echo}"
        if not sensitive_text.holds(body, value):
            taken += 1
            continue
        _episode(bank, path.stem, body)
        bank_index.invalidate()
        parsed = markdown_parser.parse(path)
        fm, stored = parsed.frontmatter, parsed.body
        sure = any(h.sure and value in stored[h.start:h.end] for h in sensitive_text.find_in_episode(fm, stored))
        if sensitive_text.holds(str(hold.for_agent(body, bank)), value):
            shown.append((line, sure))
        else:
            held += 1
    assert [line for line, sure in shown if sure] == []
    assert taken >= 68 and held >= 13 and len(shown) <= 7, (taken, held, shown)


@pytest.mark.parametrize("module", ["sensitive_hold", "source_spans"])
def test_what_is_kept_across_a_restart_goes_when_typed_login_changes(monkeypatch, module):
    """It finds values too, so entries made before it changed would hide one it finds now."""
    import importlib

    from api.services import header_snapshot, typed_login

    seen: list = []
    monkeypatch.setattr(header_snapshot, "code_mark", lambda *modules: seen.extend(modules) or "m")
    monkeypatch.setattr(header_snapshot, "keep", lambda *_a: None)
    importlib.import_module(f"api.services.{module}")._keep_across_restarts()
    assert typed_login in seen

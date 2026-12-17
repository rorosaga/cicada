"""The retrieval benchmark's new arms (G257 rec #1 and the owner's 2026-12-04 small-model arms), offline: the loop's
door and its stdio shim, the loop's answer and stream parsing, the picker's checks and the gate's arithmetic. No plan
call, no model: what runs on the plan is the benchmark itself."""
import json
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from benchmarks.public import agent_loop, retrieval_arms, search_gate
from benchmarks.system.runner import REPO

unix_door = pytest.mark.skipif(not hasattr(socket, "AF_UNIX"),
                               reason="the benchmark door is a unix socket; Windows' Python has none")


class FakeServer:
    TOOLS = [{"name": n, "description": n, "inputSchema": {"type": "object"}}
             for n in ("cicada_search_conversations", "cicada_sources", "cicada_recall", "cicada_recall_detail",
                       "cicada_ask", "cicada_write_claim")]

    def __init__(self):
        self.seen = []

    def call_tool(self, name, arguments):
        self.seen.append((name, arguments))
        return {"content": [{"type": "text", "text": f"{name} says hello"}]}


def _rpc(proc, request: dict) -> dict:
    proc.stdin.write(json.dumps(request) + "\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())


@unix_door
def test_the_door_offers_only_its_paths_tools_and_stops_at_the_cap():
    server = FakeServer()
    door = agent_loop.Door(REPO, server=server)
    try:
        door.open_visit("q1|loop-raw", "loop-raw", cap=2)
        proc = subprocess.Popen([sys.executable, "-I", "-S", str(REPO / "benchmarks" / "public" / "mcp_shim.py"),
                                 str(door.sock_path), "q1|loop-raw"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True)
        init = _rpc(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "x"}})
        assert init["result"]["capabilities"] == {"tools": {}} and "instructions" not in init["result"]
        listed = _rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert [t["name"] for t in listed["result"]["tools"]] == ["cicada_search_conversations", "cicada_sources"]
        # A tool of another path, even one the server has, is refused and never run.
        other = _rpc(proc, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                            "params": {"name": "cicada_recall", "arguments": {"query": "x"}}})
        assert other["result"]["isError"] and server.seen == []
        for i in range(2):
            ok = _rpc(proc, {"jsonrpc": "2.0", "id": 4 + i, "method": "tools/call",
                             "params": {"name": "cicada_search_conversations", "arguments": {"query": f"q{i}"}}})
            assert ok["result"]["content"][0]["text"] == "cicada_search_conversations says hello"
        capped = _rpc(proc, {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                             "params": {"name": "cicada_sources", "arguments": {"entity_id": "ep_x"}}})
        assert capped["result"]["isError"] and "limit of 2" in capped["result"]["content"][0]["text"]
        assert len(server.seen) == 2
        proc.stdin.close()
        proc.wait(timeout=10)
        visit = door.visits["q1|loop-raw"]
        assert visit.spent == 2 and [c.get("refused_cap") for c in visit.calls] == [None, None, True]
    finally:
        door.close()
    assert not door.sock_path.exists()


def test_every_loop_tool_is_one_the_mcp_server_offers():
    names = {t["name"] for t in agent_loop.load_server(REPO).TOOLS}
    for tools in agent_loop.TOOLSETS.values():
        assert set(tools) <= names
    assert set(agent_loop.TOOLSETS["loop-both"]) == set(agent_loop.TOOLSETS["loop-raw"]) | set(
        agent_loop.TOOLSETS["loop-pages"])


def test_the_loop_call_is_closed_to_everything_but_the_door():
    argv = agent_loop.argv("haiku", "loop-pages", cap=7, effort="medium", mcp_config="{}")
    joined = " ".join(argv)
    for flag in ("--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
        assert flag in argv
    assert argv[argv.index("--tools") + 1] == "" and argv[argv.index("--setting-sources") + 1] == ""
    assert "--safe-mode" not in argv   # it would switch the door off too
    assert argv[argv.index("--allowedTools") + 1] == ",".join(
        f"mcp__cicada__{n}" for n in agent_loop.TOOLSETS["loop-pages"])
    assert "at most 7 tool calls" in joined and argv[argv.index("--effort") + 1] == "medium"


def test_the_loop_answer_is_its_last_json_line_else_its_words():
    assert agent_loop.final_answer('Looked it up.\n{"answer": "Paris"}') == "Paris"
    assert agent_loop.final_answer('{"answer": "first"}\nthen\n{"answer": "second"}') == "second"
    assert agent_loop.final_answer("She went to Rome in May.") == "She went to Rome in May."
    assert agent_loop.final_answer("") == ""


def test_the_stream_gives_the_envelope_and_the_tools_called():
    lines = [{"type": "system"},
             {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__cicada__cicada_recall"}]}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": '{"answer": "x"}'}]}},
             {"type": "result", "subtype": "success", "result": '{"answer": "x"}', "num_turns": 2}]
    parsed = agent_loop.parse_stream("\n".join(json.dumps(x) for x in lines) + "\nnot json")
    assert parsed["envelope"]["num_turns"] == 2 and parsed["tool_uses"] == ["mcp__cicada__cicada_recall"]


def test_the_picker_counts_only_verbatim_quotes_from_the_hit_it_names():
    hits = [{"id": "ep_a", "turn": 3, "date": "2023-05-08", "speaker": "person", "text": "I went to the support group yesterday"},
            {"id": "ep_b", "turn": 1, "date": "2023-05-09", "speaker": "other", "text": "Lovely painting!"}]
    got = retrieval_arms.check_picks({"answer": "7 May", "evidence": [
        {"id": "ep_a", "turn": 3, "quote": "support group yesterday"},     # verbatim
        {"id": "ep_b", "turn": 1, "quote": "support group yesterday"},     # wrong hit
        {"id": "ep_a", "turn": "x", "quote": "I went"}]}, hits)            # a turn that is no number
    assert got == {"picks": 3, "picks_exact": 1, "abstained": False}
    assert retrieval_arms.check_picks({"answer": None, "evidence": []}, hits)["abstained"]
    assert "ep_a · turn 3 · 2023-05-08 · person: I went" in retrieval_arms.render(hits)


def test_the_local_picker_talks_to_loopback_only():
    try:
        retrieval_arms.local_chat("s", "u", model="m", base_url="https://example.com/v1")
    except RuntimeError as exc:
        assert "loopback" in str(exc)
    else:
        raise AssertionError("a remote picker URL was accepted")


def test_the_gate_reads_its_operating_point_on_the_memory_turns():
    scores = [0.9, 0.8, 0.7, 0.6, 0.1, 0.2, 0.65, 0.05]
    labels = [1, 1, 1, 1, 0, 0, 0, 0]
    point = search_gate.skip_at_recall(scores, labels, 1.0)
    assert point["threshold"] == 0.6 and point["memory_kept"] == 1.0 and point["other_skipped"] == 0.75
    assert search_gate.at_threshold(scores, labels, 0.75) == {"memory_kept": 0.5, "other_skipped": 1.0,
                                                               "n_memory": 4, "n_other": 4}
    assert search_gate.FIRST_PERSON.search("what did I say") and not search_gate.FIRST_PERSON.search("Write a regex")


@unix_door
def test_an_arena_door_offers_only_the_other_systems_read_tools():
    from benchmarks.public import arena

    class OtherSystem:
        TOOLS = [{"name": n, "description": n, "inputSchema": {"type": "object"}}
                 for n in ("session_search", "memory")]

        def __init__(self):
            self.seen = []

        def call_tool(self, name, arguments):
            self.seen.append(name)
            return {"content": [{"type": "text", "text": "found"}]}

    server = OtherSystem()
    door = agent_loop.Door(REPO, server=server, toolsets={"arena-hermes": arena.READ_TOOLS["arena-hermes"]})
    try:
        door.open_visit("q|arena-hermes", "arena-hermes", cap=3)
        visit = door.visits["q|arena-hermes"]
        assert door.handle(visit, {"id": 1, "method": "tools/list"})["result"]["tools"] == [server.TOOLS[0]]
        # Its write tool is never offered: one question's loop must not change what the next one reads.
        assert door.call(visit, "memory", {"action": "add"})["isError"] and server.seen == []
        assert door.call(visit, "session_search", {"query": "x"})["content"][0]["text"] == "found"
    finally:
        door.close()
    argv = agent_loop.argv("sonnet", "arena-hermes", cap=3, effort=None, mcp_config="{}",
                           tools=arena.READ_TOOLS["arena-hermes"], system="S")
    assert argv[argv.index("--allowedTools") + 1] == "mcp__cicada__session_search" and argv[-1] == "--system-prompt=S"


def test_arena_sessions_keep_roles_speakers_and_dates():
    from benchmarks.public import arena

    unit = {"owner": {"name": "Ana"}, "other": {"name": "Bo", "kind": "person"},
            "sessions": [{"source_id": "s1", "date": "2023-05-08T13:56:00+00:00", "turns": [
                {"speaker": "user", "text": "hi"}, {"speaker": "other", "text": "hello"}]}]}
    sessions, people = arena.sessions_for(unit, prefix_names=True)
    assert people == ["Ana", "Bo"] and sessions[0]["date"] == "2023-05-08T13:56:00+00:00"
    assert [(t["role"], t["speaker"], t["text"]) for t in sessions[0]["turns"]] == [
        ("user", "Ana", "Ana: hi"), ("assistant", "Bo", "Bo: hello")]
    lme = {"owner": None, "other": None, "sessions": [{"source_id": "c", "date": "2023-07-17T00:00:00+00:00",
                                                       "turns": [{"speaker": "assistant", "text": "sure"}]}]}
    sessions, people = arena.sessions_for(lme, prefix_names=True)
    assert people == [] and sessions[0]["turns"] == [{"role": "assistant", "speaker": None, "text": "sure"}]
    assert "Today is" not in arena.system_prompt("arena-mem0", 10, "") and arena.system_prompt(
        "arena-hermes", 10, "CTX").endswith("\n\nCTX")


def test_optmem_arm_reads_only_and_keeps_notes_one_line_within_its_byte_cap():
    import importlib.util

    from benchmarks.public import arena

    assert arena.READ_TOOLS["arena-optmem"] == ("memo_recall", "memo_zoom")   # no note or nap from an answer loop
    spec = importlib.util.spec_from_file_location("optmem_backend", arena.HERE / "optmem_backend.py")
    backend = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backend)   # importing starts nothing: the store and memo load in main()
    assert backend.parse_notes('- one\n2. ~/.optmem/memo note "two"\n\n```\nthree') == ["one", "two", "three"]
    long = backend._fit("é" * 300)
    assert len(long.encode()) <= 280 and long == long.encode().decode()
    assert {t["name"] for t in backend.TOOLS} == set(arena.READ_TOOLS["arena-optmem"])
    with pytest.raises(RuntimeError, match="--arena-optmem"):
        arena.start("arena-optmem", {"sessions": [], "questions": []}, {"sleep_model": "haiku"},
                    Path(tempfile.mkdtemp()), {})

"""Ruling 119: a long turn is told by a time at most every two minutes, and nothing of what a tool did is ever read."""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from api.hooks import at_work

SID = "11111111-2222-4333-8444-555555555555"
HOOK = Path(at_work.__file__).with_name("recall.py")
CLAUDE = {"session_id": SID, "transcript_path": "/home/example/t.jsonl", "cwd": "/home/example/alpha-project",
          "hook_event_name": "PostToolBatch", "tool_calls": [{"tool_name": "Read", "tool_response": "secret words"}]}
CODEX = {"session_id": SID, "turn_id": "t1", "cwd": "/home/example", "hook_event_name": "PostToolUse", "model": "m",
         "tool_name": "Bash", "tool_input": {"command": "secret"}, "tool_response": "secret words"}


@pytest.mark.parametrize("payload, said", [
    (CLAUDE, SID), (CODEX, SID), ({**CLAUDE, "agent_id": None}, SID),
    ({"agent_id": "a1", **CODEX}, ""),
    ({**CLAUDE, "session_id": "../../etc"}, ""),
    ({"session_id": SID, "hook_event_name": "UserPromptSubmit", "prompt": 'the "tool_calls": and "hook_event_name":"PostToolUse"'}, None),
    ({"session_id": SID, "hook_event_name": "PreToolUse", "tool_name": "Bash"}, None)])
def test_only_what_stands_before_the_tools_is_looked_at(payload, said):
    assert at_work.session(json.dumps(payload).encode()[:at_work.HEAD_BYTES]) == said


def test_a_session_is_told_once_in_two_minutes_each_on_its_own(tmp_path):
    def due(sid, now):
        return at_work.due(str(tmp_path), "codex", sid, now)
    assert [due(SID, 1e9), due(SID, 1e9 + 119), due(SID, 1e9 + 120), due("other-session", 1e9 + 121)] == [True, False, True, True]
    assert due(SID, 1e9 + 200_000) and [p.name for p in (tmp_path / "state" / "at-work").iterdir()] == [f"codex-{SID}"], \
        "yesterday's marks are gone"
    (tmp_path / "file").write_text("")
    assert at_work.due(str(tmp_path / "file"), "codex", SID, 1e9) is False, "nowhere to remember it: silence, not a request a tool"


@pytest.fixture
def backend():
    got = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_port, got
    srv.shutdown()


def _run(tmp_path, port, payload, **env):
    home = tmp_path / "cicada"
    home.mkdir(exist_ok=True)
    (home / "api_token").write_text("made-up")
    base = {k: v for k, v in os.environ.items() if not k.startswith("CICADA_")}
    done = subprocess.run([sys.executable, str(HOOK), "--harness", "claude-code"], input=json.dumps(payload).encode(),
                          capture_output=True, timeout=30, env={**base, "CICADA_HOME": str(home), "CICADA_PORT": str(port), **env})
    log = home / "logs" / "recall.log"
    return done, log.read_text() if log.exists() else ""


def test_the_hook_run_as_the_harness_runs_it(tmp_path, backend):
    port, got = backend
    big = {**CLAUDE, "tool_calls": [{"tool_name": "Read", "tool_response": "secret words " * 200_000}]}
    for _ in range(3):
        done, log = _run(tmp_path, port, big)
        assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    assert got == [{"event": "at_work", "harness": "claude-code", "session_id": SID}], "three rounds, one word"
    assert "secret" not in log and "/home/example" not in log
    done, _ = _run(tmp_path, port, {"session_id": SID, "hook_event_name": "UserPromptSubmit", "prompt": "é " * 9000})
    assert done.returncode == 0 and got[-1]["event"] == "user_prompt_submit" and got[-1]["prompt"].startswith("é é"), \
        "every other event still arrives whole"
    before = len(got)
    _run(tmp_path, port, {**CLAUDE, "session_id": "another-session"}, CICADA_RECALL="off")
    assert len(got) == before


def test_a_round_with_nothing_to_say_never_loads_the_rest(tmp_path):
    """The cost of a tool round, in what it loads rather than in milliseconds a busy machine would change."""
    at_work.due(str(tmp_path), "claude-code", SID, time.time())
    code = ("import atexit, runpy, sys; sys.argv = ['recall.py', '--harness', 'claude-code']; "
            "atexit.register(lambda: print([m for m in ('urllib.request', 'json', 'workspace_identity') if m in sys.modules])); "
            f"runpy.run_path({str(HOOK)!r}, run_name='__main__')")
    done = subprocess.run([sys.executable, "-c", code], input=json.dumps(CLAUDE).encode(), capture_output=True, timeout=30,
                          env={**os.environ, "CICADA_HOME": str(tmp_path)})
    assert done.stdout.strip() == b"[]", done.stdout + done.stderr

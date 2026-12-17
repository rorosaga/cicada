"""No text Cicada sends to an agent CLI can run one of the tool's own commands.

Claude Code reads a prompt that starts with ``/`` (``/context``, ``/init``) as a command and runs it, with no model call and
no environment switch to stop it. The text Cicada sends is often someone else's (a saved page, a message), so every
``claude -p`` child gets ``--disable-slash-commands`` (``connections.base.guard_claude_print``, at the one place the
children are made), and a text that starts with a slash gets a newline first (``base.plain_slash``): the flag alone
*refuses* such a text ("isn't available"), so the words would never be read. The tools with a prompt of their own
(Cursor, OpenCode, Grok, Antigravity) lead with Cicada's instructions, so no text of someone else's is ever first; Codex
sends a leading slash as words (checked on 0.166). The last test runs the real Claude Code against a server on this
computer that keeps the request and answers an error: no model, no plan, no key.
"""
from __future__ import annotations

import http.server
import json
import shutil
import threading
from pathlib import Path

import pytest

from api.services import agent_engine, cli_engines, engine_errors, harness_agent
from api.services.connections import base
from api.services.connections.base import run_cli_sync as REAL_RUN   # bound before conftest's guard patches it

FLAG = "--disable-slash-commands"
WORDS = "zebrine-quokka-417"


# --------------------------------------------------------------------------- the guard


def test_a_text_that_starts_with_a_slash_gets_a_newline_and_no_other_text_changes():
    for text in ("/context", "/init now", "  /help", "\n/clear"):
        assert base.plain_slash(text) == "\n" + text
    for text in ("", "hello", "see /context", "a\n/init", "\\/context", "\u2060/x"):
        assert base.plain_slash(text) == text


@pytest.mark.parametrize("argv", [["claude", "-p"], ["/opt/x/claude", "--print", "--model", "haiku"], ["claude", "-p", FLAG]])
def test_every_claude_print_child_gets_the_flag_once_and_a_plain_stdin(argv):
    out, stdin = base.guard_claude_print(argv, "/context please")
    assert out.count(FLAG) == 1 and out[0] == argv[0]
    assert stdin == "\n/context please"
    assert base.guard_claude_print(argv, None)[1] is None


def test_a_stream_json_stdin_is_left_to_its_builder_and_other_programs_are_untouched():
    argv = ["claude", "-p", "--input-format", "stream-json"]
    assert base.guard_claude_print(argv, '{"a":"/x"}') == ([argv[0], FLAG, *argv[1:]], '{"a":"/x"}')
    for other in (["claude", "auth", "status", "--json"], ["codex", "exec", "-"], ["agy", "-p", "/x"], []):
        assert base.guard_claude_print(other, "/x") == (other, "/x")


def test_the_pinned_calls_carry_the_flag_themselves():
    assert FLAG in agent_engine.PINNED_FLAGS
    argv = harness_agent.build_argv(model="haiku", system_prompt="s", policy=harness_agent.Policy())
    assert FLAG in argv


def test_a_real_claude_call_leaves_with_the_flag_and_the_words_after_a_newline(fake_cli, claude_stream):
    read_seen = fake_cli("claude", claude_stream("success"))
    agent_engine.complete(messages=[{"role": "user", "content": "/init " + WORDS}], model="haiku")
    [seen] = read_seen()
    assert FLAG in seen["argv"] and seen["stdin"] == "\n/init " + WORDS


def test_a_picture_call_guards_its_words_too(fake_cli, claude_stream):
    read_seen = fake_cli("claude", claude_stream("success"))
    pixel = {"type": "image_url", "image_url": {"url": _PIXEL}}
    agent_engine.complete(messages=[{"role": "user", "content": [pixel, {"type": "text", "text": "/context " + WORDS}]}],
                          model="haiku")
    [seen] = read_seen()
    [message] = [json.loads(line) for line in seen["stdin"].splitlines() if line.strip()]
    assert FLAG in seen["argv"] and json.dumps(message).count("\\n/context " + WORDS) == 1


def test_a_research_session_writes_its_question_after_a_newline(monkeypatch, tmp_path):
    written: list[str] = []

    class Pipe:
        def write(self, text):
            written.append(text)

        def close(self):
            pass

    class Proc:
        pid = 1
        stdin, stdout = Pipe(), iter(())

        def wait(self, *a, **k):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr(harness_agent.subprocess, "Popen", lambda *a, **k: Proc())
    monkeypatch.setattr(harness_agent, "_register", lambda pid: None)
    harness_agent.run(["claude", "-p"], "/context " + WORDS, cwd=str(tmp_path), env={})
    assert written == ["\n/context " + WORDS]


@pytest.mark.parametrize("mode", cli_engines.MODES)
def test_no_other_tool_leads_with_the_text_it_is_sent(mode):
    prompt = cli_engines.full_prompt([{"role": "user", "content": "/context " + WORDS}], want_json=False)
    assert not prompt.lstrip().startswith("/")


# --------------------------------------------------------------------------- the real tool


_PIXEL = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5E"
          "rkJggg==")


@pytest.fixture
def kept_requests():
    """A server on this computer that keeps what it is sent and answers 400: ``(base url, the bodies)``."""
    bodies: list[str] = []

    class Keep(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            bodies.append(self.rfile.read(int(self.headers.get("content-length") or 0)).decode("utf-8", "replace"))
            reply = b'{"type":"error","error":{"type":"invalid_request_error","message":"test server"}}'
            self.send_response(400)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Keep)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", bodies
    server.shutdown()
    server.server_close()


def _claude_runner(url: str, tmp_path: Path):
    def run(argv, *, env_overrides=None, **kw):
        return REAL_RUN(argv, **kw, env_overrides={
            **(env_overrides or {}), "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"), "ANTHROPIC_BASE_URL": url,
            "ANTHROPIC_AUTH_TOKEN": "made-up", "CLAUDE_CODE_MAX_RETRIES": "0",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
    return run


@pytest.mark.parametrize("command", ["/context", "/init", "/clear"])
def test_the_real_claude_sends_a_text_that_starts_with_a_command_as_words(command, kept_requests, tmp_path):
    """Without the guard the CLI answers ``/context`` itself (no request is made at all) and runs ``/init``'s prompt;
    with it the words reach the server, which answers an error, so the call raises."""
    url, bodies = kept_requests
    binary = shutil.which("claude")
    if binary is None:
        pytest.skip("claude is not installed here")
    with pytest.raises(engine_errors.EngineError):
        agent_engine.complete(messages=[{"role": "user", "content": f"{command} {WORDS}"}], model="haiku", binary=binary,
                              runner=_claude_runner(url, tmp_path), timeout=90)
    assert any(f"{command} {WORDS}" in b for b in bodies)

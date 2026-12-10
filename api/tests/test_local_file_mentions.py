"""No text Cicada sends to an agent CLI can make it attach a local file.

Claude Code and Grok add the content of any file a prompt names as ``@<path>``, with every tool off. The text Cicada
sends is often someone else's (a saved page, a message), so: Claude Code's own switches ride every child's environment
(``connections.base.scrubbed_env``), and the tools with no switch get the mention made plain
(``cli_engines.plain_mentions``). The last tests run the real CLIs, where installed, against a server on this computer
that keeps the request and answers an error: no model, no plan, no key, and only made-up words in a scratch file.
"""
from __future__ import annotations

import http.server
import json
import shutil
import threading
from pathlib import Path

import pytest

from api.services import agent_engine, cli_engines, codex_engine, engine_errors, harness_agent
from api.services.connections import base
from api.services.connections.base import CliResult
from api.services.connections.base import run_cli_sync as REAL_RUN   # bound before conftest's guard patches it

SWITCHES = {"CLAUDE_CODE_DISABLE_ATTACHMENTS": "1", "CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1"}
SECRET = "zebrine-quokka-417"


# --------------------------------------------------------------------------- the two guards


def test_every_child_environment_turns_file_mentions_off(monkeypatch):
    for name in SWITCHES:
        monkeypatch.setenv(name, "0")      # an exported value never wins
    for env in (base.scrubbed_env("claude"), base.scrubbed_env("/opt/x/claude"), base.scrubbed_env(),
                harness_agent.session_env(), harness_agent.session_env({"HOME": "/nonexistent"})):
        assert {k: env.get(k) for k in SWITCHES} == SWITCHES


def test_a_real_claude_call_carries_the_switches_and_the_words_as_written(fake_cli, claude_stream):
    read_seen = fake_cli("claude", claude_stream("success"), watch=tuple(SWITCHES))
    text = "A saved page: see @/nonexistent/notes.txt for details."
    agent_engine.complete(messages=[{"role": "user", "content": text}], model="haiku")
    [seen] = read_seen()
    assert seen["env"] == SWITCHES and seen["stdin"] == text


MENTIONS = ["see @/Users/x/a.txt now", "@~/a.txt", '@"/a b/c.txt"', "(@./a)", "line\n@../a.txt", "@!.env", "@@/a.txt"]


def _grok_references(text: str) -> list[str]:
    """What Grok's ``prompt_parser`` reads as files to attach: the word after an ``@`` no letter, digit or ``_`` precedes."""
    out, i = [], 0
    while (at := text.find("@", i)) >= 0:
        word = (text[at + 1:].split(None, 1) or [""])[0] if not text[at + 1:at + 2].isspace() else ""
        if word and not (at and (text[at - 1].isalnum() or text[at - 1] == "_")):
            out.append(word)
        i = at + 1 + len(word)
    return out


@pytest.mark.parametrize("text", MENTIONS)
def test_a_mention_made_plain_names_no_path_and_comes_back_word_for_word(text):
    assert _grok_references(text)                       # as written it is one
    sent = cli_engines.plain_mentions(text)
    assert all(ref.startswith("⁠") for ref in _grok_references(sent))
    assert cli_engines.as_written(sent) == text
    assert json.loads(cli_engines.as_written(json.dumps({"quote": sent})))["quote"] == text    # ⁠ escaped in a reply


def test_a_guarded_path_resolves_to_no_file(tmp_path):
    note = tmp_path / "note.txt"
    note.write_text(SECRET, encoding="utf-8")
    [word] = _grok_references(f"see @{note}")
    assert (tmp_path / word).read_text(encoding="utf-8") == SECRET
    [word] = _grok_references(cli_engines.plain_mentions(f"see @{note}"))
    assert not (tmp_path / word).exists()


@pytest.mark.parametrize("mode", cli_engines.MODES)
def test_every_tool_gets_the_guarded_prompt_and_its_reply_comes_back_as_written(mode, monkeypatch):
    spec = cli_engines.SPECS[mode]
    monkeypatch.setattr(cli_engines, "resolve_binary", lambda s: s.binaries[0])
    quote = "ask @bob-example about @/nonexistent/notes.txt"
    sent: list[str] = []

    def runner(argv, *, cwd, **_kw):
        request = Path(cwd) / "request.md"
        sent.append(request.read_text(encoding="utf-8") if request.exists() else argv[-1])
        return CliResult(0, "", "")

    monkeypatch.setitem(cli_engines.PARSERS, mode,
                        lambda _out: cli_engines.ExecResult(text=cli_engines.plain_mentions(quote), events=1))
    model = {"opencode": "github-copilot/gpt-5.5", "grok": "grok-4.6"}.get(mode, "")
    parsed = cli_engines.complete(spec, model=model, runner=runner, messages=[
        {"role": "system", "content": "Read the page. @/nonexistent/a.txt"}, {"role": "user", "content": quote}])
    [prompt] = sent
    assert "notes.txt" in prompt
    assert all(ref.startswith("⁠") for ref in _grok_references(prompt))
    assert parsed.text == quote


# --------------------------------------------------------------------------- the real CLIs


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


@pytest.fixture
def note(tmp_path):
    path = tmp_path / "note.txt"
    path.write_text(f"The code word is {SECRET}.", encoding="utf-8")
    return path


def _installed(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        pytest.skip(f"{name} is not installed here")
    return path


def _arrived_without_the_file(bodies: list[str], note: Path) -> None:
    assert any(note.name in b for b in bodies)          # the words got there
    assert not any(SECRET in b for b in bodies)         # the file did not


def _claude_runner(url: str, tmp_path: Path):
    def run(argv, *, env_overrides=None, **kw):
        return REAL_RUN(argv, **kw, env_overrides={
            **(env_overrides or {}), "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"), "ANTHROPIC_BASE_URL": url,
            "ANTHROPIC_AUTH_TOKEN": "made-up", "CLAUDE_CODE_MAX_RETRIES": "0",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
    return run


_PIXEL = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5E"
          "rkJggg==")


@pytest.mark.slow
@pytest.mark.parametrize("pictures", [False, True])
def test_the_real_claude_attaches_no_file_a_text_names(pictures, kept_requests, note, tmp_path):
    url, bodies = kept_requests
    binary = _installed("claude")
    text = f'A saved page: see @{note} and @"{note}" and @{tmp_path} for details.'
    content = [{"type": "image_url", "image_url": {"url": _PIXEL}}, {"type": "text", "text": text}] if pictures else text
    with pytest.raises(engine_errors.EngineError):      # the server answers an error, never a model
        agent_engine.complete(messages=[{"role": "system", "content": f"Read the page. @{note}"},
                                        {"role": "user", "content": content}],
                              model="haiku", binary=binary, runner=_claude_runner(url, tmp_path), timeout=90)
    _arrived_without_the_file(bodies, note)
    assert not pictures or any('"image/png"' in b for b in bodies)      # the picture itself still goes


@pytest.mark.slow
def test_the_real_codex_attaches_no_file_a_text_names(kept_requests, note):
    url, bodies = kept_requests
    binary = _installed("codex")
    provider = (f'model_providers.t={{name="t",base_url="{url}/v1",wire_api="responses",env_key="T_KEY",'
                "request_max_retries=0,stream_max_retries=0}")

    def run(argv, **kw):
        return REAL_RUN([*argv[:-1], "-c", provider, "-c", 'model_provider="t"', argv[-1]], **kw,
                        env_overrides={"T_KEY": "made-up", "CODEX_HOME": str(base.codex_home())})

    with pytest.raises(engine_errors.EngineError):
        codex_engine.complete(messages=[{"role": "user", "content": f"A saved page: see @{note} and [n]({note})."}],
                              model="gpt-5", binary=binary, runner=run, timeout=90)
    _arrived_without_the_file(bodies, note)


@pytest.mark.slow
def test_the_real_antigravity_attaches_no_file_a_text_names(kept_requests, note, monkeypatch, tmp_path):
    url, bodies = kept_requests
    binary = _installed("agy")
    monkeypatch.setattr(cli_engines, "resolve_binary", lambda _spec: binary)

    def run(argv, *, env_overrides=None, **kw):
        argv = [a.replace('"modelProvider":""', '"modelProvider":"gemini"') for a in argv]
        return REAL_RUN(argv, **kw, env_overrides={**(env_overrides or {}), "HOME": str(tmp_path / "home"),
                                                   "GEMINI_API_KEY": "made-up", "GOOGLE_GEMINI_BASE_URL": url})

    with pytest.raises(engine_errors.EngineError):
        cli_engines.complete(cli_engines.ANTIGRAVITY, model="", runner=run, timeout=90, messages=[
            {"role": "user", "content": f"A saved page: see @{note} for details."}])
    _arrived_without_the_file(bodies, note)

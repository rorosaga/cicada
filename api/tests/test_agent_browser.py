"""ROR-162 — the browser kept only for agents: one folder, one loopback port, a launcher an agent or the app runs, a
backend that only asks whether it answers, a SessionStart hook that points Claude Code sessions at it, and Cicada's own
agent's signed-in reads through it. No real browser is started here."""
from __future__ import annotations

import ast
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.harness_tools import read_browser
from api.hooks import agent_browser as launcher
from api.hooks import recall as hook
from api.services import agent_browser, harness_questions, reading_settings
from api.tests._modes import has_mode

API = Path(__file__).resolve().parents[1]
SID = "11111111-2222-4333-8444-555555555555"
START = {"session_id": SID, "hook_event_name": "SessionStart", "source": "startup"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "cicada-home"
    h.mkdir()
    monkeypatch.setenv("CICADA_HOME", str(h))
    for key in ("BU_CDP_URL", "BU_CDP_WS", "BU_NAME"):
        monkeypatch.delenv(key, raising=False)
    return h


def _set_up(home: Path) -> None:
    (home / launcher.FOLDER_NAME).mkdir()


# --- the launcher's constants and switch --------------------------------------------------------

def test_the_port_is_one_no_page_may_be_asked_for():
    assert launcher.PORT in read_browser.DEBUG_PORTS
    assert launcher.address() == f"http://127.0.0.1:{launcher.PORT}"
    assert launcher.harness_env() == {"BU_CDP_URL": launcher.address(), "BU_NAME": launcher.DAEMON}


def test_not_set_up_and_not_running_until_its_folder_exists(home):
    env = {"CICADA_HOME": str(home)}
    assert not launcher.set_up(env) and not launcher.answers(environ=env)
    assert not agent_browser.in_use()
    _set_up(home)
    assert launcher.set_up(env) and agent_browser.in_use()
    # Its profile is not open in a live process: not running, whatever answers the port.
    assert not launcher.answers(environ=env)


def test_the_switch_is_on_by_default_and_off_is_remembered(home):
    _set_up(home)
    assert agent_browser.for_agents()
    agent_browser.set_for_agents(False)
    assert json.loads((home / launcher.SWITCH_NAME).read_text()) == {"for_agents": False}
    assert has_mode(home / launcher.SWITCH_NAME, 0o600)
    assert not agent_browser.for_agents() and not agent_browser.in_use()
    agent_browser.set_for_agents(True)
    assert not (home / launcher.SWITCH_NAME).exists() and agent_browser.in_use()


def test_carrying_sign_ins_is_off_until_allowed_and_keeps_the_other_switch(home):
    _set_up(home)
    assert not agent_browser.carry_signins()
    agent_browser.set_carry_signins(True)
    agent_browser.set_for_agents(False)
    assert json.loads((home / launcher.SWITCH_NAME).read_text()) == {"carry_signins": True, "for_agents": False}
    assert agent_browser.carry_signins() and not agent_browser.for_agents()
    agent_browser.set_for_agents(True)
    assert json.loads((home / launcher.SWITCH_NAME).read_text()) == {"carry_signins": True}
    agent_browser.set_carry_signins(False)
    assert not (home / launcher.SWITCH_NAME).exists() and agent_browser.in_use()


def test_every_start_keeps_carried_sign_ins_readable_only_while_allowed(home, monkeypatch):
    """Chrome 158+ drops a carried (v10) cookie in a profile started without the feature off: the one flag list decides."""
    env = {"CICADA_HOME": str(home)}
    monkeypatch.setattr(launcher.sys, "platform", "darwin")
    off = f"--disable-features={launcher.CARRY_FEATURE}"
    assert off not in launcher.flags(env)
    (home / launcher.SWITCH_NAME).write_text(json.dumps({"carry_signins": True}))
    assert off in launcher.flags(env)
    (home / launcher.SWITCH_NAME).write_text("{not json")
    assert off not in launcher.flags(env)
    monkeypatch.setattr(launcher.sys, "platform", "linux")
    (home / launcher.SWITCH_NAME).write_text(json.dumps({"carry_signins": True}))
    assert off not in launcher.flags(env)


def test_the_launcher_opens_only_web_addresses_and_says_when_no_browser_is_found(home, monkeypatch):
    env = {"CICADA_HOME": str(home)}
    assert launcher.start("file:///etc/passwd", environ=env) == (False, "only an http or https address can be opened")
    monkeypatch.setattr(launcher, "answers", lambda **kw: False)
    monkeypatch.setattr(launcher, "_port_taken", lambda: False)
    monkeypatch.setattr(launcher, "find_browser", lambda environ=None: [])
    ok, why = launcher.start(environ=env)
    assert not ok and "no Chrome" in why


def test_the_launcher_starts_its_own_profile_on_its_port(home, monkeypatch):
    env = {"CICADA_HOME": str(home)}
    spawned = []
    state = {"up": False}
    monkeypatch.setattr(launcher, "answers", lambda **kw: state["up"])
    monkeypatch.setattr(launcher, "_port_taken", lambda: False)
    monkeypatch.setattr(launcher, "find_browser", lambda environ=None: ["chrome"])
    monkeypatch.setattr(launcher, "_warm_daemon", lambda: None)

    def spawn(argv):
        spawned.append(argv)
        state["up"] = True

    monkeypatch.setattr(launcher, "_spawn", spawn)
    assert launcher.start("https://example.com/", environ=env) == (True, launcher.address())
    argv = spawned[0]
    assert f"--user-data-dir={home / launcher.FOLDER_NAME}" in argv and f"--remote-debugging-port={launcher.PORT}" in argv
    assert "--remote-debugging-address=127.0.0.1" in argv and argv[-1] == "https://example.com/"
    assert has_mode(home / launcher.FOLDER_NAME, 0o700)


def _fake_devtools(monkeypatch, pages):
    asked = []

    def devtools(path, method="GET", timeout=3.0):
        asked.append((method, path))
        if path == "/json/list":
            return [{"id": p, "type": "page"} for p in pages] + [{"id": "ui", "type": "browser_ui"}]
        if path.startswith("/json/new?"):
            return {"id": "NEW1", "type": "page"}
        return None

    monkeypatch.setattr(launcher, "_devtools", devtools)
    monkeypatch.setattr(launcher, "_spawn", lambda argv: pytest.fail("a running browser is shown, never started again"))
    monkeypatch.setattr(launcher, "answers", lambda **kw: True)
    return asked


def test_open_again_brings_the_running_browser_forward(home, monkeypatch):
    """The owner's bug (2026-12-01): its window closed, Chrome kept running, and a second Open did nothing."""
    env = {"CICADA_HOME": str(home)}
    asked = _fake_devtools(monkeypatch, ["LATEST", "OLDER"])
    assert launcher.start(environ=env) == (True, launcher.address())
    assert asked == [("GET", "/json/list"), ("GET", "/json/activate/LATEST")]
    asked = _fake_devtools(monkeypatch, [])
    assert launcher.start(environ=env) == (True, launcher.address())
    assert asked == [("GET", "/json/list"), ("PUT", "/json/new?chrome%3A%2F%2Fnewtab%2F"), ("GET", "/json/activate/NEW1")]


def test_a_sign_in_page_opens_in_a_new_tab_of_the_running_browser(home, monkeypatch):
    asked = _fake_devtools(monkeypatch, ["LATEST"])
    assert launcher.start("https://example.com/login?next=/a&b=1", environ={"CICADA_HOME": str(home)})[0]
    assert asked == [("PUT", "/json/new?https%3A%2F%2Fexample.com%2Flogin%3Fnext%3D%2Fa%26b%3D1"),
                     ("GET", "/json/activate/NEW1")]


def test_a_silent_endpoint_falls_back_to_handing_the_address_over(home, monkeypatch):
    spawned = []
    monkeypatch.setattr(launcher, "answers", lambda **kw: True)
    monkeypatch.setattr(launcher, "show", lambda url="": False)
    monkeypatch.setattr(launcher, "find_browser", lambda environ=None: ["chrome"])
    monkeypatch.setattr(launcher, "_spawn", spawned.append)
    assert launcher.start("https://example.com/", environ={"CICADA_HOME": str(home)})[0]
    assert spawned and spawned[0][-1] == "https://example.com/"


def test_a_port_held_by_another_program_is_refused_not_shared(home, monkeypatch):
    monkeypatch.setattr(launcher, "answers", lambda **kw: False)
    monkeypatch.setattr(launcher, "_port_taken", lambda: True)
    ok, why = launcher.start(environ={"CICADA_HOME": str(home)})
    assert not ok and "held by another program" in why


# --- the backend never starts it -----------------------------------------------------------------

def _calls(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            out.add(node.func.attr)
    return out


def test_no_backend_code_starts_the_browser():
    """CLAUDE.md: Cicada's backend never spawns a browser. Only the launcher (run by an agent's shell or the app's click)
    calls `start`, `_spawn` or `_warm_daemon`."""
    offenders = []
    for path in [*(API / "services").rglob("*.py"), *(API / "routers").rglob("*.py"), API / "main.py"]:
        text = path.read_text(encoding="utf-8")
        if "agent_browser" not in text:
            continue
        hits = _calls(path) & {"start", "_spawn", "_warm_daemon", "main"}
        if hits and ("launcher." in text or "agent_browser." in text):
            bad = [h for h in hits if f"launcher.{h}(" in text or f"agent_browser.{h}(" in text]
            if bad:
                offenders.append((path.name, bad))
    assert offenders == []
    assert "subprocess" not in (API / "services" / "agent_browser.py").read_text(encoding="utf-8")


# --- the route ------------------------------------------------------------------------------------

def test_the_route_reports_and_the_switch_changes(home, monkeypatch):
    from api import main

    monkeypatch.setattr(reading_settings, "agent_enabled", lambda: True)
    monkeypatch.setattr(reading_settings, "allowed_sites", lambda: {"reddit": "2026-11-30", "example.org": "2026-11-30"})
    monkeypatch.setattr(reading_settings, "saved_lists", lambda: {"x-likes": "2026-11-30", "linkedin": "2026-11-30"})
    monkeypatch.setattr(reading_settings, "youtube_lists", lambda: {"history": "2026-11-30"})
    monkeypatch.setattr(reading_settings, "substack_lists", lambda: {})
    monkeypatch.setattr(reading_settings, "never_explore", lambda: {"reddit": "2026-11-30"})
    client = TestClient(main.app)
    body = client.get("/agents/browser").json()
    assert body["setUp"] is False and body["running"] is False and body["forAgents"] is True
    assert body["address"] == launcher.address() and body["port"] == launcher.PORT
    assert body["launcher"].endswith("agent_browser.py") or body["launcher"].endswith("cicada-agent-browser")
    assert [s["site"] for s in body["sites"]] == ["example.org", "linkedin", "x", "youtube"]   # never-explore dropped
    assert {s["site"]: s["signInUrl"] for s in body["sites"]}["linkedin"] == "https://www.linkedin.com/login"
    assert {s["site"]: s["signInUrl"] for s in body["sites"]}["example.org"] == "https://example.org/"
    by_site = {s["site"]: s["session"] for s in body["sites"]}
    assert by_site["linkedin"] == {"domains": ["linkedin.com"], "names": ["li_at"]} and by_site["example.org"] is None
    domains = {s["site"]: s["domains"] for s in body["sites"]}
    assert domains == {"example.org": ["example.org"], "linkedin": ["linkedin.com"], "x": ["x.com", "twitter.com"],
                       "youtube": ["youtube.com"]}   # never google.com: the Google account stays out
    assert body["carrySignins"] is False
    body = client.put("/agents/browser", json={"forAgents": False}).json()
    assert body["forAgents"] is False and body["carrySignins"] is False
    body = client.put("/agents/browser", json={"carrySignins": True}).json()
    assert body["forAgents"] is False and body["carrySignins"] is True


def test_no_sites_while_an_agent_may_not_read(monkeypatch):
    monkeypatch.setattr(reading_settings, "agent_enabled", lambda: False)
    assert agent_browser.sites() == []


# --- the SessionStart hook --------------------------------------------------------------------------

def _hook(tmp_path, home: Path, *, harness="claude-code", extra_env=None, reply=None, payload=None):
    token = tmp_path / "api_token"
    token.write_text("tok-123")
    env_file = tmp_path / "claude-env.sh"
    env = {"HOME": str(tmp_path), "CICADA_HOME": str(home), "CLAUDE_ENV_FILE": str(env_file), **(extra_env or {})}
    out = io.StringIO()

    def post(url, body, tok, timeout):
        return 200, json.dumps(reply if reply is not None else {"additionalContext": "From Cicada — note", "reason": "primer"})

    hook.main(["--harness", harness], stdin=io.StringIO(json.dumps(payload or START)), stdout=out, environ=env, post=post,
              log_path=tmp_path / "recall.log", token_path=token)
    return out.getvalue(), env_file


def test_a_claude_code_session_is_pointed_at_it_once(tmp_path, home):
    _set_up(home)
    out, env_file = _hook(tmp_path, home)
    context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("From Cicada — note\n\nBrowser: ") and launcher.address() in context
    assert "already attaches" in context and "agent_browser.py" in context
    assert env_file.read_text().splitlines() == [f"export BU_CDP_URL={launcher.address()}", f"export BU_NAME={launcher.DAEMON}"]
    _hook(tmp_path, home, reply={"additionalContext": "", "reason": "none"})   # a resume: nothing written twice
    assert len(env_file.read_text().splitlines()) == 2


def test_another_harness_gets_the_variables_in_words(tmp_path, home):
    _set_up(home)
    out, env_file = _hook(tmp_path, home, harness="codex", reply={"additionalContext": "", "reason": "none"})
    context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("Browser: ") and f"BU_CDP_URL={launcher.address()} BU_NAME={launcher.DAEMON}" in context
    assert not env_file.exists()


@pytest.mark.parametrize("why", ["not set up", "switched off", "own browser"])
def test_nothing_changes_when_it_is_not_for_this_session(tmp_path, home, why):
    extra = {}
    if why != "not set up":
        _set_up(home)
    if why == "switched off":
        (home / launcher.SWITCH_NAME).write_text(json.dumps({"for_agents": False}))
    if why == "own browser":
        extra = {"BU_CDP_URL": "http://127.0.0.1:9333"}
    out, env_file = _hook(tmp_path, home, extra_env=extra)
    assert "Browser:" not in out and not env_file.exists()


def test_the_line_reaches_the_session_when_the_backend_is_down(tmp_path, home):
    _set_up(home)
    token = tmp_path / "api_token"
    token.write_text("tok-123")
    out = io.StringIO()

    def down(*a):
        raise OSError("refused")

    hook.main(["--harness", "claude-code"], stdin=io.StringIO(json.dumps(START)), stdout=out,
              environ={"HOME": str(tmp_path), "CICADA_HOME": str(home)}, post=down,
              log_path=tmp_path / "recall.log", token_path=token)
    assert json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"].startswith("Browser: ")


# --- Cicada's own agent ------------------------------------------------------------------------------

def test_cicada_s_own_agent_reads_through_it_when_it_is_in_use(home):
    assert harness_questions.default_browse().harness_env == {}
    _set_up(home)
    assert harness_questions.default_browse().harness_env == launcher.harness_env()
    agent_browser.set_for_agents(False)
    assert harness_questions.default_browse().harness_env == {}


def test_antigravity_gets_the_line_in_its_own_shape(tmp_path, home):
    _set_up(home)
    start = {"conversationId": SID, "hookEventName": "SessionStart"}       # Antigravity's own camelCase payload
    out, _ = _hook(tmp_path, home, harness="antigravity", reply={"additionalContext": "", "reason": "none"}, payload=start)
    message = json.loads(out)["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert message.startswith("Browser: ") and f"BU_CDP_URL={launcher.address()}" in message

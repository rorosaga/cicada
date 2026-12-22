"""G76 (2026-12-22) — `cicada connect`: an agent connects itself, only itself, and is told what is left for the person.
A fake backend and a fake runner; nothing real is registered."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys

import pytest

from api import cli_connect
from api.cli_types import Refusal
from api.models.schemas import AgentWiringResponse
from api.services import agent_wiring, osproc
from api.services.connections import base

MCP = ["claude", "mcp", "add", "cicada", "--", "/H/.cicada/bin/cicada-mcp"]
HOOK = ["/H/.cicada/bin/cicada-hook", "registry", "install", "--event", "Stop"]
FLUSH = [*HOOK[:-1], "SessionEnd"]
RECALL = [*HOOK[:-1], "SessionStart"]


def _step(argv, display=None):
    return {"step": "x", "display": display or osproc.join(argv), "argv": argv}


class Backend:
    """One agent's row, off until its first command ran (or for good, with ``stays_off``)."""

    def __init__(self, agent="claude-code", *, on=False, pages=1, saved=0, engine=False, stays_off=False, row=None,
                 setup=None):
        self.agent, self.on, self.pages, self.saved, self.engine = agent, on, pages, saved, engine
        self.stays_off, self.extra, self.setup, self.ran = stays_off, row or {}, setup, []

    def run(self, argv):
        self.ran.append(argv)
        self.on = not self.stays_off
        return 0

    def call(self, method, path):
        assert method == "GET", "connect writes nothing through the backend"
        if path == "/healthz":
            return {"entityCount": self.pages, "episodeCount": self.saved, "memoryPath": "/H/cicada/memory"}
        if path == "/connections":
            return {"connections": [{"id": "claude-plan", "connected": self.engine}]}
        if path.startswith("/agents/setup"):
            if self.setup is None:
                raise Refusal("not_found", "no setup")
            return self.setup
        assert path == "/agents/wiring"
        off = {"recall": "off", "autosave": "off", "connect": [_step(MCP), _step(HOOK)], "flushOn": [_step(FLUSH)],
               "autorecallOn": [_step(RECALL)]}
        state = {"recall": "on", "autosave": "on"} if self.on else {**off, **self.extra}
        return {"agents": [{"id": self.agent, "installed": True, **state},
                           {"id": "another-agent", "installed": True, "recall": "off", "connect": [_step(["no"])]}]}


def _connect(backend, tmp_path, **kw):
    kw = {"system": "Darwin", "yes": True, **kw}
    return cli_connect.run_connect(call=backend.call, agent=backend.agent, home=tmp_path, run=backend.run, **kw)


def test_it_runs_exactly_what_the_backend_lists_for_the_caller_and_nobody_else(tmp_path):
    backend = Backend()
    result = _connect(backend, tmp_path)
    assert backend.ran == [MCP, HOOK, FLUSH]
    assert result.ok and result.data["connected"] is True
    assert all(f"$ {osproc.join(argv)}" in result.text for argv in backend.ran), "it says what it did"


def test_without_the_persons_yes_it_only_shows_what_it_would_run(tmp_path):
    backend = Backend()
    result = _connect(backend, tmp_path, yes=False)
    assert backend.ran == [] and list(tmp_path.iterdir()) == []
    assert result.data["would_run"] == [osproc.join(argv) for argv in (MCP, HOOK, FLUSH)]
    assert "Nothing has changed yet" in result.text and "--yes" in result.text


def test_running_it_again_changes_nothing(tmp_path):
    backend = Backend(on=True)
    result = _connect(backend, tmp_path)
    assert backend.ran == [] and "already connected" in result.text


def test_the_startup_note_stays_the_persons_own_click(tmp_path):
    backend = Backend()
    result = _connect(backend, tmp_path)
    assert RECALL not in backend.ran and osproc.join(RECALL) not in result.text


def test_a_command_that_is_not_the_one_shown_never_runs(tmp_path):
    backend = Backend(row={"connect": [_step(MCP, display="something else")]})
    result = _connect(backend, tmp_path)
    assert backend.ran == [] and not result.ok


def test_a_failed_command_stops_there_and_is_said(tmp_path):
    backend = Backend()
    result = cli_connect.run_connect(
        call=backend.call, agent="claude-code", home=tmp_path, run=lambda argv: 7, yes=True, system="Darwin")
    assert not result.ok and "exited 7" in result.text and result.data["ran"] == []
    assert not (tmp_path / "setup.json").exists()


def test_connected_is_what_the_backend_sees_after_not_what_was_tried(tmp_path):
    result = _connect(Backend(stays_off=True), tmp_path)
    assert result.data["connected"] is False and "not fully connected" in result.text


def test_an_agent_that_writes_its_own_settings_is_handed_the_words(tmp_path):
    prompt = {"kind": "deeplink", "prompt": "Add one MCP server named cicada", "argv": []}
    backend = Backend("cursor", stays_off=True, setup=prompt, row={"connect": [_step(HOOK)]})
    result = _connect(backend, tmp_path)
    assert result.data["yours"] == prompt["prompt"] and prompt["prompt"] in result.text


def test_gemini_runs_the_commands_its_own_prompt_carries(tmp_path):
    argv = ["gemini", "mcp", "add", "cicada"]
    setup = {"kind": "prompt", "prompt": "p", "argv": [argv], "display": [osproc.join(argv)]}
    backend = Backend("gemini-cli", setup=setup, row={"connect": [], "flushOn": [], "autorecallOn": []})
    assert _connect(backend, tmp_path).data["connected"] is True
    assert backend.ran == [argv]


def test_only_a_new_memory_says_who_made_it_and_only_once(tmp_path):
    note = tmp_path / "setup.json"
    _connect(Backend(pages=40, saved=9), tmp_path)
    assert not note.exists()
    _connect(Backend(), tmp_path)
    made = json.loads(note.read_text())
    assert made["made_by"] == "claude-code" and set(made) == {"made_by", "at"}
    _connect(Backend("codex"), tmp_path)
    assert json.loads(note.read_text()) == made


@pytest.mark.parametrize("asked,shell,env,agent", [
    (None, "claude-code", {}, "claude-code"), ("claude", "claude-code", {}, "claude-code"),
    (None, None, {"GEMINI_CLI": "1"}, "gemini-cli"), (None, None, {"CURSOR_AGENT": "1"}, "cursor"),
    ("agy", None, {}, "antigravity"), ("opencode", "unnamed harness", {}, "opencode")])
def test_the_agent_is_the_one_whose_shell_it_is(asked, shell, env, agent):
    assert cli_connect.which_agent(asked, shell, env) == agent


def test_an_agent_never_connects_another_and_never_guesses():
    with pytest.raises(Refusal) as other:
        cli_connect.which_agent("codex", "claude-code", {})
    assert other.value.code == "person_only"
    with pytest.raises(Refusal) as unmarked:
        cli_connect.which_agent("codex", None, {})
    assert unmarked.value.code == "person_only"
    with pytest.raises(Refusal) as nobody:
        cli_connect.which_agent(None, None, {})
    assert nobody.value.code == "invalid_arguments"


def test_what_is_left_is_this_machines_truth():
    mac = cli_connect.left_for_person("claude-code", engines=[{"connected": True}], system="Darwin", linger=None)
    assert not any("reads your conversations" in line for line in mac) and "Open Cicada" in mac[-1]
    linux = cli_connect.left_for_person("codex", engines=[{"connected": False}], system="Linux", linger=False)
    assert "trust them" in linux[0] and "enable-linger" in linux[2] and "device pair" in linux[3]
    assert "plan you already have" in linux[1]


@pytest.mark.skipif(sys.platform == "win32", reason="the fake agents are POSIX shell scripts")
def test_a_second_agent_on_the_same_machine_stays_unconnected(tmp_path):
    """The real probe and the real hook registry, on a home where Claude Code, Codex, Cursor and Antigravity are all
    installed: Claude Code connects itself, and not one byte of the others changes (the orchestrator's condition)."""
    home, cicada = tmp_path / "home", tmp_path / "cicada"
    others = {".codex/config.toml": 'model = "x"\n', ".codex/hooks.json": "{}\n", ".codex/AGENTS.md": "Mine.\n",
              ".cursor/hooks.json": '{"version": 1, "hooks": {}}\n', ".cursor/mcp.json": "{}\n",
              ".gemini/settings.json": "{}\n", ".gemini/config/notes.txt": "x\n"}
    for rel, text in others.items():
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text(text)
    binaries = {}
    for name in ("claude", "codex", "gemini"):
        binaries[name] = tmp_path / "bin" / name
        binaries[name].parent.mkdir(exist_ok=True)
        # `mcp add` leaves the mark `mcp get` looks for, in that agent's own name
        binaries[name].write_text(f'#!/bin/sh\ncase "$2" in add) touch "{home}/{name}-added" ;; '
                                  f'get) [ -e "{home}/{name}-added" ] ;; esac\n')
        binaries[name].chmod(0o755)

    async def probe_cli(argv, *, timeout):
        return base.CliResult(subprocess.run(argv, check=False).returncode, "", "")

    def call(method, path):
        assert method == "GET"
        if path == "/healthz":
            return {"entityCount": 1, "episodeCount": 0}
        if path == "/connections":
            return {"connections": []}
        if path.startswith("/agents/setup"):
            return agent_wiring.setup(path.split("=")[1], home=home, memory_root=tmp_path / "m", python=sys.executable,
                                      resolve=resolve, cicada_home=cicada)
        data = asyncio.run(agent_wiring.probe(home=home, memory_root=tmp_path / "m", python=sys.executable,
                                              runner=probe_cli, resolve=resolve, cicada_home=cicada))
        return AgentWiringResponse(**data).model_dump(by_alias=True)

    def resolve(name):
        return str(binaries[name]) if name in binaries else None

    cicada.mkdir()
    before = {r["id"]: r for r in call("GET", "/agents/wiring")["agents"]}
    result = cli_connect.run_connect(call=call, agent="claude-code", home=cicada, yes=True, system="Darwin")
    assert result.data["connected"] is True, result.text
    after = {r["id"]: r for r in call("GET", "/agents/wiring")["agents"]}
    assert after["claude-code"]["recall"] == "on" and after["claude-code"]["autorecall"] == "off"
    assert {rel: (home / rel).read_text() for rel in others} == others
    assert not (home / "codex-added").exists() and not (home / "gemini-added").exists()
    installed = [i for i, r in before.items() if r["installed"] and i != "claude-code"]
    assert {"codex", "gemini-cli", "cursor", "antigravity"} <= set(installed)
    assert all(after[i] == before[i] and after[i]["recall"] == "off" for i in installed)

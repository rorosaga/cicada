"""Track I T3 — GET /agents/wiring is read-only and hands back the exact
commands install.sh would run (design §9.3, R-IA15). Fake HOME, fake binaries,
fake CLI runner: nothing here reads the real ~/.claude or runs a real CLI."""
from __future__ import annotations

import asyncio
import json
import re
import shlex
import time
from pathlib import Path

import pytest

from api import config
from api.hooks import registry as hook_registry
from api.services import agent_wiring
from api.services.connections import base
from api.tests import _stubs

#: These pin install.sh's and the Mac app's argv (the fixture AgentConnectPolicy shares), POSIX paths as written.
mac_shapes = pytest.mark.skipif(_stubs.WINDOWS, reason="pins the Mac app's and install.sh's argv, spelled with POSIX paths")

REPO = Path("/R/cicada")
PY = "/R/cicada/api/.venv/bin/python"
MEM = Path("/M/memory")


def _runner(rc: int):
    async def run(argv, *, timeout):
        assert timeout == agent_wiring.PROBE_TIMEOUT_S
        return base.CliResult(rc, "", "")
    return run


def _probe(home: Path, rc: int = 1, resolve=lambda name: name if name in ("claude", "codex") else None):
    return asyncio.run(agent_wiring.probe(home=home, memory_root=MEM, repo=REPO, python=PY,
                                          runner=_runner(rc), resolve=resolve))


def _row(data, agent_id):
    return next(a for a in data["agents"] if a["id"] == agent_id)


@mac_shapes
def test_an_unwired_harness_gets_install_sh_s_exact_commands(tmp_path):
    data = _probe(tmp_path)
    row = _row(data, "claude-code")
    assert (row["installed"], row["recall"], row["autosave"]) == (True, "off", "off")
    [mcp, hook] = row["connect"]
    flush = row["flush_on"]
    assert [(f["step"], f["argv"][6]) for f in flush] == [("flush", "PreCompact"), ("flush", "SessionEnd")]
    assert all(f["argv"][:6] == hook["argv"][:6] and f["argv"][7:] == hook["argv"][7:] for f in flush), \
        "the flush is the Stop hook's own registration under another event"
    assert row["autosave_flush"] == "off"
    assert mcp["argv"] == ["claude", "mcp", "add", "cicada", "--scope", "user", "--env",
                           f"CICADA_MEMORY_PATH={MEM}", "--", PY, f"{REPO}/mcp/server.py"]
    assert hook["argv"] == [PY, f"{REPO}/api/hooks/registry.py", "install", "--settings",
                            str(tmp_path / ".claude/settings.json"), "--event", "Stop", "--command",
                            f'"{PY}" "{REPO}/api/hooks/capture.py" --harness claude-code']
    assert hook["touches"] == ["~/.claude/settings.json"] and mcp["touches"] == ["~/.claude.json"]
    for step in row["connect"]:
        assert step["display"] == shlex.join(step["argv"]), "the disclosure can never show one thing and run another"
    assert data["python"] == PY and data["repo"] == str(REPO) and data["memory"] == str(MEM)


def test_a_wired_harness_reads_on_and_offers_nothing(tmp_path):
    settings = tmp_path / ".claude/settings.json"
    for event in ("Stop", *agent_wiring.FLUSH_EVENTS):
        hook_registry.install(settings, event=event, command=agent_wiring.hook_command(PY, REPO, "claude-code"))
    row = _row(_probe(tmp_path, rc=0), "claude-code")
    assert (row["recall"], row["autosave"], row["autosave_flush"], row["connect"], row["flush_on"]) == (
        "on", "on", "on", [], [])


def test_an_install_from_before_the_flush_still_reads_on(tmp_path):
    """G110 gate A: a Stop-only install (every install before the flush) is not
    broken — ``autosave`` stays ``on``; the flush is offered as its own steps."""
    settings = tmp_path / ".claude/settings.json"
    hook_registry.install(settings, event="Stop", command=agent_wiring.hook_command(PY, REPO, "claude-code"))
    row = _row(_probe(tmp_path, rc=0), "claude-code")
    assert (row["recall"], row["autosave"], row["autosave_flush"], row["connect"]) == ("on", "on", "off", [])
    assert [(s["step"], s["argv"][6]) for s in row["flush_on"]] == [("flush", "PreCompact"), ("flush", "SessionEnd")]


def test_a_half_registered_flush_is_stale(tmp_path):
    settings = tmp_path / ".claude/settings.json"
    command = agent_wiring.hook_command(PY, REPO, "claude-code")
    hook_registry.install(settings, event="Stop", command=command)
    hook_registry.install(settings, event="PreCompact", command=command)
    row = _row(_probe(tmp_path, rc=0), "claude-code")
    assert (row["autosave"], row["autosave_flush"]) == ("on", "stale")


def test_a_stale_hook_is_offered_the_update(tmp_path):
    settings = tmp_path / ".claude/settings.json"
    hook_registry.install(settings, event="Stop", command='"/old/python" "/old/api/hooks/capture.py" --harness claude-code')
    row = _row(_probe(tmp_path, rc=0), "claude-code")
    assert row["autosave"] == "stale" and [s["step"] for s in row["connect"]] == ["hook"]


def test_an_unparseable_settings_file_is_invalid_and_never_touched(tmp_path):
    settings = tmp_path / ".codex/hooks.json"
    settings.parent.mkdir(parents=True)
    settings.write_text("{not json", encoding="utf-8")
    row = _row(_probe(tmp_path), "codex")
    assert row["autosave"] == "invalid", "F8: registry.status alone would have said 'off'"
    assert [s["step"] for s in row["connect"]] == ["mcp", "agents-md"] and "valid JSON" in row["detail"]
    assert settings.read_text(encoding="utf-8") == "{not json"


def test_a_probe_that_times_out_is_unknown_never_off(tmp_path):
    row = _row(_probe(tmp_path, rc=124), "claude-code")
    assert row["recall"] == "unknown" and "mcp" not in [s["step"] for s in row["connect"]]


def test_a_missing_binary_is_not_installed(tmp_path):
    data = _probe(tmp_path, resolve=lambda name: None)
    for row in data["agents"]:
        assert (row["installed"], row["autosave"], row["connect"]) == (False, "n/a", [])


def test_gemini_cli_is_read_only(tmp_path):
    (tmp_path / ".gemini").mkdir()
    (tmp_path / ".gemini/settings.json").write_text(json.dumps({"mcpServers": {"cicada": {}}}), encoding="utf-8")
    row = _row(_probe(tmp_path, resolve=lambda name: name), "gemini-cli")
    # Capture-everywhere: the AfterAgent hook's state is reported, but nothing is
    # offered to run — the setup prompt the person's own agent runs turns it on.
    assert (row["recall"], row["autosave"], row["connect"]) == ("on", "off", [])


def test_gemini_cli_autosave_reads_its_after_agent_hook(tmp_path):
    settings = tmp_path / ".gemini/settings.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"mcpServers": {"cicada": {}}}), encoding="utf-8")
    step = agent_wiring.gemini_hook_step(home=tmp_path, repo=REPO, python=PY)
    assert step["argv"][-4:-2] == ["--event", "AfterAgent"]
    hook_registry.install(settings, event="AfterAgent", command=step["argv"][-1])
    data = json.loads(settings.read_text())
    assert data["mcpServers"] == {"cicada": {}}
    assert data["hooks"]["AfterAgent"][0]["hooks"][0]["timeout"] == 5000  # Gemini CLI counts milliseconds
    row = _row(_probe(tmp_path, resolve=lambda name: name), "gemini-cli")
    assert (row["autosave"], row["connect"]) == ("on", [])
    settings.write_text("{not json", encoding="utf-8")
    assert _row(_probe(tmp_path, resolve=lambda name: name), "gemini-cli")["autosave"] == "invalid"


def test_the_probe_never_writes(tmp_path):
    settings = tmp_path / ".claude/settings.json"
    hook_registry.install(settings, event="Stop", command="x api/hooks/capture.py")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    _probe(tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_no_author_machine_path_is_baked_in():
    source = Path(agent_wiring.__file__).read_text(encoding="utf-8")
    assert "/Users/" not in source and "/home/" not in source, "portability: no author-machine path"


@mac_shapes
def test_the_shared_argv_fixture_matches():
    """Task 8's AgentWiringCatalogTests reads the same file: the copy-paste snippets
    on the Agents page and the commands the app runs cannot drift apart."""
    fixture = json.loads((Path(__file__).parent / "fixtures/agent_wiring_argv.json").read_text())
    data = asyncio.run(agent_wiring.probe(home=Path("/nonexistent-home"), memory_root=Path(fixture["memory"]),
                                          repo=Path(fixture["root"]), python=f"{fixture['root']}/api/.venv/bin/python",
                                          runner=_runner(1), resolve=lambda name: name))
    for case in fixture["cases"]:
        steps = {s["step"]: s["argv"] for s in _row(data, case["agent"])["connect"]}
        assert steps[case["step"]] == case["argv"], case["agent"]


def test_the_route_serves_the_probe(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api import main

    async def fake_probe(*, home, memory_root):
        return {"agents": [], "python": PY, "repo": str(REPO), "memory": str(memory_root)}

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    config.get_settings.cache_clear()
    monkeypatch.setattr(agent_wiring, "probe", fake_probe)
    r = TestClient(main.app).get("/agents/wiring")
    assert r.status_code == 200 and r.json()["memory"] == str(tmp_path)
    config.get_settings.cache_clear()


RECALL_CMD = f'"{PY}" "{REPO}/api/hooks/recall.py" --harness claude-code'


def _recall_on(settings: Path, command: str = RECALL_CMD, events=("SessionStart", "UserPromptSubmit")):
    for ev in events:
        hook_registry.install(settings, event=ev, command=command)


@mac_shapes
def test_recall_is_its_own_two_steps_and_connect_is_unchanged(tmp_path):
    row = _row(_probe(tmp_path), "claude-code")
    settings = str(tmp_path / ".claude/settings.json")
    assert row["autorecall"] == "off" and row["autorecall_off"] == []
    assert [s["argv"] for s in row["autorecall_on"]] == [
        [PY, f"{REPO}/api/hooks/registry.py", "install", "--settings", settings, "--event", ev, "--command", RECALL_CMD]
        for ev in ("SessionStart", "UserPromptSubmit")]
    for step in row["autorecall_on"]:
        assert step["step"] == "autorecall" and step["display"] == shlex.join(step["argv"])
        assert step["touches"] == ["~/.claude/settings.json"]
    assert [s["step"] for s in row["connect"]] == ["mcp", "hook"], "R-H11: onboarding's Turn on runs what it ran"


@mac_shapes
def test_recall_on_offers_only_turn_off(tmp_path):
    _recall_on(tmp_path / ".claude/settings.json")
    row = _row(_probe(tmp_path), "claude-code")
    assert (row["autorecall"], row["autorecall_on"]) == ("on", [])
    assert [s["argv"] for s in row["autorecall_off"]] == [
        [PY, f"{REPO}/api/hooks/registry.py", "uninstall", "--settings", str(tmp_path / ".claude/settings.json"),
         "--hook", "recall"]]


def test_half_registered_or_moved_recall_is_stale_and_offers_both(tmp_path):
    _recall_on(tmp_path / ".claude/settings.json", events=("SessionStart",))
    row = _row(_probe(tmp_path), "claude-code")
    assert row["autorecall"] == "stale" and len(row["autorecall_on"]) == 2 and len(row["autorecall_off"]) == 1
    _recall_on(tmp_path / ".codex/hooks.json", command='"/old/python" "/old/api/hooks/recall.py" --harness codex')
    assert _row(_probe(tmp_path), "codex")["autorecall"] == "stale"


def test_an_unparseable_settings_file_offers_no_recall_step(tmp_path):
    settings = tmp_path / ".codex/hooks.json"
    settings.parent.mkdir(parents=True)
    settings.write_text("{not json", encoding="utf-8")
    row = _row(_probe(tmp_path), "codex")
    assert (row["autorecall"], row["autorecall_on"], row["autorecall_off"]) == ("invalid", [], [])


def test_a_missing_binary_carries_no_recall_fields(tmp_path):
    for row in _probe(tmp_path, resolve=lambda name: None)["agents"]:
        assert "autorecall" not in row, "the schema's default (n/a) speaks for it"


def test_install_sh_and_the_wiring_spell_the_recall_command_identically():
    text = (Path(agent_wiring.__file__).resolve().parents[2] / "install.sh").read_text(encoding="utf-8")
    fmt = re.search(r"recall_command\(\) \{ printf '([^']+)' ", text).group(1)
    assert fmt % (PY, f"{REPO}/api/hooks/recall.py", "claude-code") == RECALL_CMD
    assert 'RECALL_SCRIPT="$REPO/api/hooks/recall.py"' in text


@mac_shapes
def test_the_shared_autorecall_fixture_matches():
    """AutoRecallTests.swift reads the same file: the argv the backend serves
    and the argv the app's allowlist runs cannot drift apart."""
    fixture = json.loads((Path(__file__).parent / "fixtures/agent_autorecall_argv.json").read_text())
    root, home = Path(fixture["root"]), Path(fixture["home"])
    python = f"{fixture['root']}/api/.venv/bin/python"
    by_id = {h.id: h for h in agent_wiring.HARNESSES}
    for case in fixture["cases"]:
        argv = agent_wiring.autorecall_argv(by_id[case["agent"]], home=home, repo=root, python=python)
        assert [s["argv"] for s in argv[case["list"]]][case["index"]] == case["argv"], case


def test_the_route_serves_the_recall_fields_in_camel_case(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api import main

    step = {"step": "autorecall", "display": "x", "argv": ["x"], "touches": []}

    async def fake_probe(*, home, memory_root):
        return {"agents": [{"id": "codex", "installed": True, "autorecall": "off", "autorecall_on": [step]}],
                "python": PY, "repo": str(REPO), "memory": str(memory_root)}

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    config.get_settings.cache_clear()
    monkeypatch.setattr(agent_wiring, "probe", fake_probe)
    agent = TestClient(main.app).get("/agents/wiring").json()["agents"][0]
    config.get_settings.cache_clear()
    assert agent["autorecall"] == "off" and agent["autorecallOn"][0]["step"] == "autorecall"
    assert agent["autorecallOff"] == []


def test_the_route_serves_the_flush_fields_in_camel_case(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api import main

    step = {"step": "flush", "display": "x", "argv": ["x"], "touches": []}

    async def fake_probe(*, home, memory_root):
        return {"agents": [{"id": "codex", "installed": True, "autosave": "on", "autosave_flush": "off",
                            "flush_on": [step]}], "python": PY, "repo": str(REPO), "memory": str(memory_root)}

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    config.get_settings.cache_clear()
    monkeypatch.setattr(agent_wiring, "probe", fake_probe)
    agent = TestClient(main.app).get("/agents/wiring").json()["agents"][0]
    config.get_settings.cache_clear()
    assert agent["autosaveFlush"] == "off" and agent["flushOn"][0]["step"] == "flush"


def test_the_probes_run_side_by_side_on_a_six_second_budget(tmp_path):
    """R4B-12: the live Welcome read Claude Code as 'couldn't check in time' at
    2 s — `claude mcp get` starts the server to health-check it."""
    assert agent_wiring.PROBE_TIMEOUT_S == 6.0

    async def slow(argv, *, timeout):
        assert timeout == 6.0
        await asyncio.sleep(0.4)
        return base.CliResult(0, "", "")

    started = time.perf_counter()
    asyncio.run(agent_wiring.probe(home=tmp_path, memory_root=MEM, repo=REPO, python=PY, runner=slow,
                                   resolve=lambda name: name))
    # Two 0.4 s probes at once (~0.4 s), never 0.8 s in a row; the margin absorbs a loaded CI box.
    assert time.perf_counter() - started < 0.7


# --- Round 4 C8 (R-AG3, R-AG4): agents that register through their own config ---


def _write(home: Path, rel: str, text: str) -> None:
    path = home / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_each_config_agent_reads_only_its_own_file_and_key(tmp_path):
    _write(tmp_path, ".config/opencode/opencode.json", json.dumps({"mcp": {"cicada": {"type": "local"}}}))
    _write(tmp_path, ".hermes/config.yaml", "mcp_servers:\n  cicada:\n    command: x\n")
    _write(tmp_path, ".openclaw/openclaw.json", json.dumps({"mcp": {"servers": {"other": {}}}}))
    _write(tmp_path, ".cursor/mcp.json", json.dumps({"mcpServers": {"cicada": {}}}))
    _write(tmp_path, ".codex/config.toml", '[mcp_servers.cicada]\ncommand = "x"\n')
    assert agent_wiring.config_state("opencode", tmp_path) == "on"
    assert agent_wiring.config_state("hermes", tmp_path) == "on"
    assert agent_wiring.config_state("openclaw", tmp_path) == "off"      # the file exists, Cicada is not in it
    assert agent_wiring.config_state("cursor", tmp_path) == "on"
    assert agent_wiring.config_state("codex", tmp_path) == "on"
    assert agent_wiring.config_state("gemini-cli", tmp_path) == "off"    # no file


def test_opencode_reads_jsonc_with_comments_and_trailing_commas(tmp_path):
    _write(tmp_path, ".config/opencode/opencode.jsonc",
           '{\n  // mine\n  "mcp": {\n    /* cicada */ "cicada": {"type": "local", "url": "http://x//y"},\n  },\n}\n')
    assert agent_wiring.config_state("opencode", tmp_path) == "on"
    # OpenClaw's openclaw.json and Cursor's mcp.json are commented by hand as often as not (JSON5 / JSONC);
    # strict JSON is a subset, so every `.json` goes through the same tolerant reader.
    _write(tmp_path, ".openclaw/openclaw.json", '{\n  // gateway\n  "mcp": {"servers": {"cicada": {},},},\n}\n')
    assert agent_wiring.config_state("openclaw", tmp_path) == "on"


def test_an_unparseable_or_oversized_config_is_unknown_never_off(tmp_path):
    _write(tmp_path, ".hermes/config.yaml", "mcp_servers: [unclosed\n")
    assert agent_wiring.config_state("hermes", tmp_path) == "unknown"
    _write(tmp_path, ".cursor/mcp.json", " " * (agent_wiring.CONFIG_MAX_BYTES + 1))
    assert agent_wiring.config_state("cursor", tmp_path) == "unknown"


def test_the_three_new_agents_are_read_only_rows(tmp_path):
    _write(tmp_path, ".config/opencode/opencode.json", json.dumps({"mcp": {"cicada": {}}}))
    data = _probe(tmp_path, resolve=lambda name: f"/opt/homebrew/bin/{name}")
    for agent_id, recall in (("opencode", "on"), ("hermes", "off"), ("openclaw", "off")):
        row = _row(data, agent_id)
        assert (row["installed"], row["recall"], row["autosave"], row["connect"]) == (True, recall, "n/a", []), agent_id
        assert row.get("autorecall", "n/a") == "n/a"


def test_every_installed_agent_fits_the_response(tmp_path, monkeypatch):
    """2026-12-22: Antigravity's step was named `plugin`, which the response did not list, so with it installed and
    not yet connected the whole answer failed and the app listed no agent. Every agent installed, none wired; then with
    every row's parts reported on, so the turn-off steps are there too."""
    from api.hooks import antigravity_plugin, cursor_registry
    from api.models.schemas import AgentWiringResponse
    for folder in (".cursor", ".gemini/config", ".config/opencode"):
        (tmp_path / folder).mkdir(parents=True)

    def steps() -> set[str]:
        data = AgentWiringResponse(**_probe(tmp_path, resolve=lambda name: f"/opt/homebrew/bin/{name}"))
        assert all(row.installed for row in data.agents)
        return {step.step for row in data.agents
                for part in (row.connect, row.autorecall_on, row.autorecall_off) for step in part}

    assert {"mcp", "hook", "plugin"} <= steps()
    monkeypatch.setattr(cursor_registry, "status", lambda *a, **k: "present")
    monkeypatch.setattr(antigravity_plugin, "status", lambda **k: {"capture": "absent", "recall": "present", "mcp": "on"})
    assert {"autorecall-off", "plugin", "plugin-off"} <= steps()


def test_the_row_order_keeps_gemini_where_it_was(tmp_path):
    ids = [row["id"] for row in _probe(tmp_path)["agents"]]
    assert ids == ["claude-code", "codex", "gemini-cli", "opencode", "hermes", "openclaw", "cursor", "antigravity"]


def test_no_config_probe_reaches_library_or_anything_of_claude_code_s():
    """R-AG4: the backend reads an agent's own MCP config, never a path the app
    alone may read and never Claude Code's state file (its signal is the hook)."""
    for probe in agent_wiring.CONFIG_PROBES.values():
        for rel in probe.files:
            assert "Library" not in rel and ".claude" not in rel, rel


@pytest.mark.parametrize("state", ["present", "absent", "stale", "invalid"])
def test_every_adapters_steps_fit_the_answer_the_route_gives(tmp_path, monkeypatch, state):
    """A step the model does not name used to fail the WHOLE answer: with Antigravity connected, ``GET
    /agents/wiring`` was a 500 and the Agents page had no rows at all (2026-12-22)."""
    from api.hooks import antigravity_plugin, cursor_registry
    from api.models.schemas import AgentWiringResponse

    for folder in (".cursor", ".gemini/config"):
        (tmp_path / folder).mkdir(parents=True)
    monkeypatch.setattr(antigravity_plugin, "find_agy", lambda home: "/B/agy")
    monkeypatch.setattr(cursor_registry, "status", lambda *a, **k: state)
    # recall on with saving off, and the reverse, are the two shapes that offer a removal step
    for capture, recall in ((state, state), ("present", "absent"), ("absent", "present")):
        monkeypatch.setattr(antigravity_plugin, "status",
                            lambda _c=capture, _r=recall, **k: {"capture": _c, "recall": _r, "mcp": "on"})
        data = _probe(tmp_path)
        assert _row(data, "cursor")["installed"] and _row(data, "antigravity")["installed"]
        assert len(AgentWiringResponse(**data).agents) == len(data["agents"])


def test_codex_is_connected_when_the_persons_own_config_says_so(tmp_path):
    """The check used to run ``codex mcp get`` as a Cicada child, whose ``CODEX_HOME`` is Cicada's own folder: a Codex
    the person had connected always read as off, and Connect offered the same command again (2026-12-22)."""
    (tmp_path / ".codex").mkdir()
    assert _row(_probe(tmp_path, rc=0), "codex")["recall"] == "off"
    (tmp_path / ".codex/config.toml").write_text('[mcp_servers.cicada]\ncommand = "x"\n')
    row = _row(_probe(tmp_path, rc=1), "codex")
    assert row["recall"] == "on" and "mcp" not in [step["step"] for step in row["connect"]]

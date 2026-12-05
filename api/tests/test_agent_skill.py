"""G76 (2026-12-05): `cicada skill` — Cicada's agent skill, generated from the code, and its place in every agent.

The skill's text never drifts from the tool schema, the command table or the contract (R12): the committed SKILL.md
and the plugin's copy are what `agent_skill.guide()` renders, and the generated tool index is checked against the stdio
server's own schema, not against the table it is rendered from. Every placement runs in the suite's own agent home
(conftest), never a developer's `~/.claude`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from _stdio_server import stdio_server
from api.services import agent_skill, cli_map, handshake, skill_folders, skill_store

REPO = Path(__file__).resolve().parents[2]


# --- the text -------------------------------------------------------------------------------------------------------

def test_the_committed_skill_and_the_plugin_copy_are_what_the_code_renders():
    text = agent_skill.guide()
    for path in (REPO / "SKILL.md", REPO / "plugins" / "cicada" / "skills" / "cicada" / "SKILL.md"):
        assert path.read_text(encoding="utf-8") == text, (
            f"{path.relative_to(REPO)} drifted from the code: run "
            "`api/.venv/bin/python -c 'from api.services import agent_skill; agent_skill.write_committed()'`")


def _block(text: str, begin: str, end: str) -> str:
    return text[text.index(begin) + len(begin) + 1:text.index(end)]


def test_the_tool_index_names_every_tool_and_exactly_its_arguments():
    block = _block(agent_skill.guide(), agent_skill.TOOLS_BEGIN, agent_skill.TOOLS_END)
    rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| `(cicada_[a-z_]+)` \| ([^|]*) \|", block, re.M)}
    for tool in stdio_server().TOOLS:
        schema = tool["inputSchema"]
        assert tool["name"] in rows, tool["name"]
        named = re.findall(r"`([a-z0-9_]+)(\??)`", rows[tool["name"]])
        assert {n for n, _ in named} == set(schema.get("properties", {})), tool["name"]
        required = set(schema.get("required", []))
        for name, optional in named:
            assert (not optional) == (name in required), (tool["name"], name)
    assert set(rows) == {t["name"] for t in stdio_server().TOOLS}


def test_the_contract_block_is_the_contract_every_client_receives():
    block = _block(agent_skill.guide(), agent_skill.CONTRACT_BEGIN, agent_skill.CONTRACT_END)
    assert block == handshake.contract().split("\n", 1)[1].rstrip("\n") + "\n"


def test_the_skill_teaches_the_conversation_search():
    text = agent_skill.guide()
    assert "`cicada_search_conversations`" in text and "`cicada conversation search`" in text
    assert re.search(r"`cicada_sources` \| `entity_id`[^|]*`from_turn\?`[^|]*`to_turn\?`", text)


def test_the_skills_page_installs_the_generated_text():
    assert skill_store.own_bundle("cicada") == agent_skill.guide().encode("utf-8")


# --- where it goes --------------------------------------------------------------------------------------------------

@pytest.fixture
def home():
    base = skill_folders.home()
    base.mkdir(parents=True, exist_ok=True)
    return base


@pytest.fixture(autouse=True)
def _no_plugin(monkeypatch):
    monkeypatch.setattr(agent_skill, "_claude_plugin", lambda environ, base: False)


def _agents(home: Path, *names: str) -> None:
    for name in names:
        (home / skill_folders.BY_ID[name].home).mkdir(parents=True, exist_ok=True)


def _copies(home: Path) -> list[str]:
    return sorted(p.parent.relative_to(home).as_posix() for p in home.rglob("SKILL.md")
                  if ".cicada" not in p.parts and "removed" not in p.parts)


def _states(report: dict) -> dict[str, str]:
    return {a["id"]: a["skill"]["state"] for a in report["data"]["agents"] if a["found"]}


def test_one_copy_per_folder_and_a_second_run_changes_nothing(home):
    _agents(home, "claude-code", "codex", "opencode", "cursor")
    first = agent_skill.setup(environ={})
    assert _copies(home) == [".agents/skills/cicada", ".claude/skills/cicada"]
    assert set(_states(first).values()) == {"current"}
    marker = json.loads((home / ".agents/skills/cicada" / skill_folders.MARKER).read_text())
    assert marker["origin"] == "cicada"
    again = agent_skill.setup(environ={})
    assert again["data"]["write"] == [] and "Nothing to change." in again["text"]


def test_a_dry_run_writes_nothing(home):
    _agents(home, "codex")
    report = agent_skill.setup(dry_run=True, environ={})
    assert report["data"]["write"] == [str(home / ".agents/skills/cicada")] and _copies(home) == []
    assert "Would write ~/.agents/skills/cicada" in report["text"]


def test_with_no_agent_found_the_shared_folder_alone(home):
    agent_skill.setup(environ={})
    assert _copies(home) == [".agents/skills/cicada"]


def test_a_skill_cicada_did_not_write_is_left_alone_until_force_sets_it_aside(home):
    _agents(home, "claude-code")
    theirs = home / ".claude/skills/cicada"
    theirs.mkdir(parents=True)
    (theirs / "SKILL.md").write_text("---\nname: cicada\ndescription: someone else's\n---\nmine\n")
    report = agent_skill.setup(environ={})
    assert _states(report)["claude-code"] == "conflict" and report["data"]["conflicts"]
    assert "someone else's" in (theirs / "SKILL.md").read_text()
    agent_skill.setup(force=True, environ={})
    assert (theirs / "SKILL.md").read_text() == agent_skill.guide()
    kept = list(skill_store.removed_dir().glob("cicada-replaced-*/SKILL.md"))
    assert kept and "someone else's" in kept[0].read_text()


def test_a_copy_install_sh_made_before_markers_is_cicadas_own(home):
    _agents(home, "claude-code")
    old = home / ".claude/skills/cicada"
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text(f"---\nname: cicada\n---\n{cli_map.SKILL_BEGIN}\nold\n{cli_map.SKILL_END}\n")
    assert _states(agent_skill.status(environ={}))["claude-code"] == "outdated"
    agent_skill.setup(environ={})
    assert (old / "SKILL.md").read_text() == agent_skill.guide()


def test_an_outdated_copy_is_rewritten(home):
    _agents(home, "codex")
    agent_skill.setup(environ={})
    (home / ".agents/skills/cicada/SKILL.md").write_text("older\n")
    assert _states(agent_skill.status(environ={}))["codex"] == "outdated"
    agent_skill.setup(environ={})
    assert (home / ".agents/skills/cicada/SKILL.md").read_text() == agent_skill.guide()


def test_with_the_plugin_on_claude_code_gets_no_copy_and_loses_the_one_cicada_wrote(home, monkeypatch):
    _agents(home, "claude-code")
    agent_skill.setup(environ={})
    assert _copies(home) == [".claude/skills/cicada"]
    monkeypatch.setattr(agent_skill, "_claude_plugin", lambda environ, base: True)
    assert _states(agent_skill.status(environ={}))["claude-code"] == "duplicate"
    report = agent_skill.setup(environ={})
    assert _copies(home) == [] and _states(report)["claude-code"] == "plugin"


def test_the_config_directory_variables_move_the_agents(home, tmp_path):
    cfg, codex = tmp_path / "claude-cfg", tmp_path / "codex-home"
    cfg.mkdir()
    codex.mkdir()
    agent_skill.setup(environ={"CLAUDE_CONFIG_DIR": str(cfg), "CODEX_HOME": str(codex)})
    assert (cfg / "skills/cicada/SKILL.md").is_file()
    assert (home / ".agents/skills/cicada/SKILL.md").is_file()        # Codex reads the shared folder
    assert not (home / ".claude").exists()


def test_remove_keeps_a_folder_an_unnamed_agent_still_reads(home):
    _agents(home, "claude-code", "codex", "opencode")
    agent_skill.setup(environ={})
    agent_skill.remove(agents=["codex"], environ={})                   # OpenCode reads the shared folder too
    assert _copies(home) == [".agents/skills/cicada", ".claude/skills/cicada"]
    agent_skill.remove(agents=["codex", "opencode"], environ={})
    assert _copies(home) == [".claude/skills/cicada"]
    agent_skill.remove(environ={})
    assert _copies(home) == []


def test_remove_never_touches_a_skill_cicada_did_not_write(home):
    _agents(home, "codex")
    theirs = home / ".agents/skills/cicada"
    theirs.mkdir(parents=True)
    (theirs / "SKILL.md").write_text("---\nname: cicada\n---\ntheirs\n")
    agent_skill.remove(environ={})
    assert (theirs / "SKILL.md").read_text().endswith("theirs\n")


def test_an_unknown_agent_is_refused(home):
    with pytest.raises(ValueError, match="doesn't know an agent called nope"):
        agent_skill.setup(agents=["nope"], environ={})


def test_refresh_rewrites_only_the_copies_cicada_wrote(home):
    _agents(home, "claude-code", "codex")
    agent_skill.setup(environ={})
    (home / ".claude/skills/cicada/SKILL.md").write_text("older\n")
    theirs = home / ".hermes/skills/cicada"
    theirs.mkdir(parents=True)
    (theirs / "SKILL.md").write_text("theirs\n")
    assert agent_skill.refresh() == [home / ".claude/skills"]
    assert (home / ".claude/skills/cicada/SKILL.md").read_text() == agent_skill.guide()
    assert (theirs / "SKILL.md").read_text() == "theirs\n"
    assert agent_skill.refresh() == []


def test_refresh_never_adds_a_copy(home):
    _agents(home, "claude-code", "codex")
    assert agent_skill.refresh() == [] and _copies(home) == []


# --- the command line -----------------------------------------------------------------------------------------------

def _cli(argv, capsys):
    from api import cli

    code = cli.main([*argv, "--json"])
    return code, json.loads(capsys.readouterr().out)


def test_setup_and_remove_are_the_persons_and_a_dry_run_is_anyones(home, capsys, monkeypatch):
    from api import cli_app

    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    _agents(home, "codex")
    monkeypatch.setattr(cli_app, "agent_shell", lambda environ=None: "codex")
    for argv in (["skill", "setup"], ["skill", "remove"]):
        code, out = _cli(argv, capsys)
        assert (code, out["code"]) == (1, "person_only")
    code, out = _cli(["skill", "setup", "--dry-run"], capsys)
    assert code == 0 and out["data"]["dry_run"] and _copies(home) == []
    monkeypatch.setattr(cli_app, "agent_shell", lambda environ=None: None)
    code, out = _cli(["skill", "setup"], capsys)
    assert code == 0 and _copies(home) == [".agents/skills/cicada"]
    code, out = _cli(["skill", "status"], capsys)
    assert code == 0 and out["data"]["agents"][1]["skill"]["state"] == "current"
    code, out = _cli(["skill", "setup", "--agent", "nope"], capsys)
    assert (code, out["code"]) == (2, "usage")


def test_show_prints_the_guide_without_opening_any_memory(capsys, monkeypatch):
    from api import cli

    monkeypatch.setattr(cli, "bootstrap", lambda *a, **k: pytest.fail("skill show opened the memory"))
    assert cli.main(["skill", "show"]) == 0
    assert capsys.readouterr().out == agent_skill.guide().rstrip("\n") + "\n"

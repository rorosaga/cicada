"""G92 (owner 2026-12-05): *Let agents use your computer* and *Let agents use your browser*: off until the person
turns them on, the browser's profile is the agent browser's own switch, and each harness's card comes from the
catalog alone."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from api.services import agent_harness, skill_catalog, skill_folders, skill_store
from api.tests._modes import has_mode


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "cicada"
    h.mkdir()
    monkeypatch.setenv("CICADA_HOME", str(h))
    for key in ("CICADA_AGENT_BROWSER", "CICADA_AGENT_BROWSER_DIR"):
        monkeypatch.delenv(key, raising=False)
    return h


def _place(name: str) -> Path:
    """The harness's skill in Claude Code's own folder, as an earlier install left it."""
    folder = skill_catalog.agent_home() / ".claude" / "skills" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / skill_folders.SKILL_FILE).write_text(f"---\nname: {name}\ndescription: test\n---\nbody\n")
    return folder


def test_both_choices_are_off_on_a_new_mac(home):
    assert agent_harness.is_on("computer") is False
    assert agent_harness.is_on("browser") is False
    assert agent_harness.browser_allowed() is False


def test_with_no_click_recorded_a_harness_already_in_an_agent_reads_as_on(home):
    """An install that already gave its agents a harness keeps it: nothing the person uses stops on update."""
    _place("browser-harness")
    assert agent_harness.is_on("browser") is True
    assert agent_harness.is_on("computer") is False


def test_the_click_is_recorded_and_wins_over_what_is_placed(home, monkeypatch):
    _place("browser-harness")
    removed = []
    monkeypatch.setattr(skill_store, "remove", lambda name, base=None: removed.append(name) or [])
    assert agent_harness.set_choice("browser", False) == {"job": None}
    assert removed == ["browser-harness"]
    assert json.loads((home / agent_harness.FILE_NAME).read_text()) == {"browser": False}
    assert agent_harness.is_on("browser") is False and agent_harness.browser_allowed() is False
    assert has_mode((home / agent_harness.FILE_NAME), 0o600)


def test_turning_on_a_harness_already_placed_starts_no_install(home):
    _place("macos-harness")
    assert agent_harness.set_choice("computer", True) == {"job": None}
    assert agent_harness.is_on("computer") is True


def test_the_browser_profile_is_the_agent_browsers_own_switch(home):
    from api.services import agent_browser

    assert agent_harness.profile() == "separate"            # the default: the profile kept for agents
    agent_harness.set_profile("own")
    assert agent_browser.for_agents() is False and agent_harness.profile() == "own"
    agent_harness.set_profile("separate")
    assert agent_browser.for_agents() is True
    with pytest.raises(ValueError):
        agent_harness.set_profile("everything")
    with pytest.raises(ValueError):
        agent_harness.set_choice("phone", True)


def test_each_card_is_the_catalogs_entry(home, monkeypatch):
    import asyncio

    from api.services import skill_tools

    async def no_uv():
        return None

    monkeypatch.setattr(skill_tools, "tool_versions", no_uv)
    monkeypatch.setattr(skill_tools, "WHICH", lambda cmd: None)
    status = asyncio.run(agent_harness.status())
    computer, browser = status["computer"]["card"], status["browser"]["card"]
    assert computer["url"] == "https://github.com/browser-use/macos-harness"
    assert browser["url"] == "https://github.com/browser-use/browser-harness"
    assert computer["name"] == "macos-harness" and computer["reviewed"]["commit"] == "43d9edf"
    assert computer["installed"] is None and computer["line"]
    assert status["browser"]["profile"] == "separate"
    assert status["computer"]["on"] is False and status["browser"]["on"] is False


def test_skill_setup_reports_a_choice_that_is_off_and_writes_nothing(home):
    report = agent_harness.sync_skills(dry_run=False)
    assert [r["kind"] for r in report["rows"]] == ["computer", "browser"]
    assert all(not r["on"] and r["write"] == [] for r in report["rows"])
    assert agent_harness.sync_lines(report)[0].startswith("macos-harness: off")


def test_skill_setup_puts_an_on_harness_into_the_agents_that_lack_it(home, monkeypatch):
    from api.services import skill_tools

    (skill_catalog.agent_home() / ".claude").mkdir(parents=True, exist_ok=True)
    (skill_catalog.agent_home() / ".codex").mkdir(parents=True, exist_ok=True)
    (home / agent_harness.FILE_NAME).write_text(json.dumps({"computer": True}))
    monkeypatch.setattr(skill_tools, "WHICH", lambda cmd: "/bin/" + cmd)
    monkeypatch.setattr(agent_harness, "_skill_text", lambda tool: "---\nname: macos-harness\ndescription: d\n---\nx\n")
    dry = agent_harness.sync_skills(dry_run=True)
    computer = dry["rows"][0]
    assert computer["on"] and computer["write"] and not agent_harness.placed("computer")
    agent_harness.sync_skills()
    assert agent_harness.placed("computer")
    assert agent_harness.sync_skills(dry_run=True)["rows"][0]["write"] == []

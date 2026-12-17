"""Owner 2026-12-14: skills are pages like any other type. Every installed and archived skill gets its tagged page,
in one commit by Cicada's code, and the Skills read names the page so the app can open it. Synthetic home and bank."""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from _synthetic_bank import _bank, _entity
from api.services import markdown_parser, skill_catalog, skill_inventory, skill_pages
from api.services.skill_tag import is_agent_skill


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def world(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setattr(skill_catalog, "agent_home", lambda: home)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "cicada"))
    return home, _bank(tmp_path)


def _skill(home: Path, name: str, description: str = "Does a thing.") -> None:
    folder = home / ".claude" / "skills" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n\nSteps.\n", encoding="utf-8")


def _commits(memory: Path) -> int:
    out = subprocess.run(["git", "-C", str(memory), "rev-list", "--count", "HEAD"], capture_output=True, text=True)
    return int(out.stdout.strip())


def _entries(home, memory):
    snap = run(skill_inventory.snapshot(base=home, bank=memory, run_tools=False))
    return snap, skill_inventory.page_entries(snap, memory)


def test_every_installed_skill_gets_a_tagged_page_in_one_commit(world):
    home, memory = world
    for name in ("alpha-helper", "beta-helper", "gamma-helper"):
        _skill(home, name, f"{name} does a thing.")
    _, entries = _entries(home, memory)
    before = _commits(memory)

    result = run(skill_pages.sync(memory, entries))

    assert result.state == "ok" and sorted(result.created) == ["alpha-helper", "beta-helper", "gamma-helper"]
    assert _commits(memory) == before + 1, "one commit for all of them"
    page = markdown_parser.parse(memory / "entities" / "alpha-helper.md")
    assert page.frontmatter["type"] == "skill" and is_agent_skill(page.frontmatter)
    assert "alpha-helper does a thing." in page.body


def test_a_second_sync_writes_nothing_and_commits_nothing(world):
    home, memory = world
    _skill(home, "alpha-helper")
    _, entries = _entries(home, memory)
    run(skill_pages.sync(memory, entries))
    before = _commits(memory)
    stamp = (memory / "entities" / "alpha-helper.md").stat().st_mtime_ns

    again = run(skill_pages.sync(memory, entries))

    assert again.state == "ok" and not again.created and not again.adopted
    assert _commits(memory) == before and (memory / "entities" / "alpha-helper.md").stat().st_mtime_ns == stamp


def test_the_read_names_each_skills_page_and_an_archived_skill_keeps_its_page(world):
    home, memory = world
    _skill(home, "alpha-helper")
    snap, entries = _entries(home, memory)
    assert snap["installed"][0]["pageId"] == "alpha-helper"
    assert [e["id"] for e in entries] == ["alpha-helper"]
    run(skill_pages.sync(memory, entries))
    from api.services import skill_store
    skill_store.archive("alpha-helper")
    snap, entries = _entries(home, memory)
    assert snap["installed"] == [] and snap["archived"][0]["pageId"] == "alpha-helper"
    assert run(skill_pages.sync(memory, entries)).created == (), "its page is still there, nothing new"
    assert (memory / "entities" / "alpha-helper.md").is_file()


def test_a_skill_named_like_a_project_gets_its_own_page_and_the_project_is_untouched(world):
    home, memory = world
    _entity(memory, "cicada", type="project", human_edited=True)
    path = memory / "entities" / "cicada.md"
    original = path.read_bytes()
    _skill(home, "cicada")
    snap, entries = _entries(home, memory)
    assert snap["installed"][0]["pageId"] == "cicada-skill"

    result = run(skill_pages.sync(memory, entries))

    assert result.created == ("cicada-skill",) and path.read_bytes() == original


def test_nothing_is_written_while_sleep_holds_the_bank_or_in_a_demo_bank(world, monkeypatch):
    home, memory = world
    _skill(home, "alpha-helper")
    _, entries = _entries(home, memory)
    from api.services import demo_guard, write_admission
    monkeypatch.setattr(write_admission, "holding", lambda: True)
    assert run(skill_pages.sync(memory, entries)).state == "busy"
    assert not (memory / "entities" / "alpha-helper.md").exists()
    monkeypatch.undo()
    monkeypatch.setattr(demo_guard, "is_demo", lambda _p: True)
    assert run(skill_pages.sync(memory, entries)).state == "demo"

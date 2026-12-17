"""Managing skills (owner 2026-12-01): ordered by real use, an honest Update, linked skills managed like any other,
archive and restore, and the whole SKILL.md for the detail. Synthetic homes only (conftest): no real agent folder,
tool or network."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from api.services import (skill_actions, skill_catalog, skill_inventory, skill_sources, skill_store, skill_tools,
                          skill_usage)


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    for agent_home in (".claude", ".codex"):
        (h / agent_home).mkdir()
    monkeypatch.setattr(skill_catalog, "agent_home", lambda: h)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "cicada"))
    skill_usage._cache.clear()
    return h


def skill(folder: Path, name: str, description: str = "Does a thing.", body: str = "# Steps\n\n- one\n") -> Path:
    path = folder / name
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n\n{body}", encoding="utf-8")
    return path


def snapshot() -> dict:
    return asyncio.run(skill_inventory.snapshot(run_tools=False))


def names(snap: dict) -> list[str]:
    return [r["name"] for r in snap["installed"]]


def usage(home: Path, **uses: tuple[int, float]) -> None:
    """``name=(count, days_ago)`` into a synthetic ~/.claude.json, beside keys the reader must ignore."""
    now = time.time() * 1000
    record = {k.replace("_", "-"): {"usageCount": c, "lastUsedAt": now - d * 86_400_000} for k, (c, d) in uses.items()}
    (home / ".claude.json").write_text(json.dumps({"projects": {"/x": {"secret": 1}}, "skillUsage": record}))


# --------------------------------------------------------------------------- use


def test_the_most_used_skills_lead_and_old_ones_go_quiet(home):
    for n in ("alpha", "beta", "gamma", "delta"):
        skill(home / ".claude" / "skills", n)
    usage(home, alpha=(3, 2), beta=(40, 1), gamma=(90, 120))
    snap = snapshot()
    assert names(snap) == ["beta", "alpha", "gamma", "delta"]
    rows = {r["name"]: r for r in snap["installed"]}
    assert rows["beta"]["usage"]["inUse"] and rows["alpha"]["usage"]["inUse"]
    assert not rows["gamma"]["usage"]["inUse"] and rows["gamma"]["usage"]["lastUsedAt"]
    assert rows["delta"]["usage"] == {"lastUsedAt": None, "inUse": False}
    assert "_uses" not in rows["beta"] and "count" not in json.dumps(rows["beta"]["usage"])


def test_a_plugin_load_counts_for_the_same_skill(home):
    skill(home / ".claude" / "skills", "browser-harness")
    usage(home, **{"plug:browser-harness": (2, 3)})
    assert skill_usage.of("browser-harness", skill_usage.read(home)).count == 2


def test_no_record_is_no_usage_never_an_error(home):
    (home / ".claude.json").write_text("{not json")
    skill(home / ".claude" / "skills", "alpha")
    assert snapshot()["installed"][0]["usage"]["inUse"] is False


# --------------------------------------------------------------------------- an honest Update


def test_a_saved_update_the_installed_tool_already_meets_is_no_update():
    saved = {"state": "available", "latest": "v0.1.13.1", "changes": []}
    assert skill_inventory._settled(saved, {"version": "0.1.15"})["state"] == "current"
    assert skill_inventory._settled(saved, {"version": "0.1.13"})["state"] == "available"
    assert skill_inventory._settled(saved, None)["state"] == "available"


def test_the_check_compares_with_the_highest_version_not_the_latest_published(monkeypatch):
    async def releases(owner, repo, count=10):
        return [{"tag": "v0.1.13.1", "date": "2026-11-30", "notes": "", "url": "u1"},
                {"tag": "v0.1.15", "date": "2026-11-25", "notes": "", "url": "u2"}]

    monkeypatch.setattr(skill_sources, "releases", releases)
    assert asyncio.run(skill_sources.check_release("o/r", "0.1.15"))["state"] == "current"
    found = asyncio.run(skill_sources.check_release("o/r", "0.1.13"))
    assert found["state"] == "available" and found["latest"] == "v0.1.15"
    assert asyncio.run(skill_sources.newest_release("o", "r"))["tag"] == "v0.1.15"


def test_updating_a_tool_skill_clears_its_saved_update(home, monkeypatch):
    entry = {"id": "tooly", "tool": {"command": "tooly", "package": "tooly"}, "pin": {"repo": "o/tooly"},
             "detect": {"skillDirs": ["tooly"]}}
    monkeypatch.setattr(skill_catalog, "load", lambda: {"skills": [entry]})
    skill(home / ".claude" / "skills", "tooly")
    skill_store.save_updates({"tooly": {"state": "available", "latest": "v2"}})

    async def newest(owner, repo):
        return {"tag": "v2", "url": "", "date": ""}

    async def commit(owner, repo, ref):
        return "f" * 40

    async def install_tool(entry, agents, sha=None, base=None):
        return {"name": "tooly", "agents": agents}

    monkeypatch.setattr(skill_sources, "newest_release", newest)
    monkeypatch.setattr(skill_sources, "resolve_commit", commit)
    monkeypatch.setattr(skill_store, "install_tool", install_tool)
    asyncio.run(skill_actions.update("tooly"))
    assert "tooly" not in (skill_store.updates().get("results") or {})


# --------------------------------------------------------------------------- linked skills


def test_a_linked_skill_is_linked_for_another_agent_and_off_keeps_its_folder(home, tmp_path):
    repo = skill(tmp_path / "repo" / "skills", "hoff")
    (home / ".claude" / "skills").mkdir(parents=True)
    (home / ".claude" / "skills" / "hoff").symlink_to(repo)
    row = {r["name"]: r for r in snapshot()["installed"]}["hoff"]
    codex = next(a for a in row["agents"] if a["id"] == "codex")
    assert codex["state"] == "off" and codex["canToggle"] is True

    skill_store.turn_on("hoff", "codex")
    linked = home / ".codex" / "skills" / "hoff"
    assert linked.is_symlink() and linked.resolve() == repo.resolve()

    skill_store.turn_off("hoff", "claude-code")
    skill_store.turn_off("hoff", "codex")
    assert (repo / "SKILL.md").is_file() and not linked.exists()
    skill_store.turn_on("hoff", "claude-code")      # no agent had it: the remembered folder is linked again
    assert (home / ".claude" / "skills" / "hoff").resolve() == repo.resolve()


# --------------------------------------------------------------------------- archive and restore


def test_archive_takes_every_copy_out_and_restore_puts_each_back(home, tmp_path):
    skill(home / ".codex" / "skills", "old-one", description="Old.")
    (home / ".agents" / "skills").mkdir(parents=True)
    (home / ".agents" / "skills" / "old-one").symlink_to(Path("../../.codex/skills/old-one"))
    skill(home / ".claude" / "skills", "keep-me")

    done = skill_store.archive("old-one")
    assert names(snapshot()) == ["keep-me"]
    listed = snapshot()["archived"]
    assert [a["name"] for a in listed] == ["old-one"] and listed[0]["description"] == "Old."
    assert sorted(listed[0]["folders"]) == ["~/.agents/skills/old-one", "~/.codex/skills/old-one"]

    result = skill_store.restore(done["id"])
    assert sorted(result["restored"]) == [".agents/skills", ".codex/skills"] and result["skipped"] == []
    assert (home / ".agents" / "skills" / "old-one").is_symlink()
    assert (home / ".agents" / "skills" / "old-one" / "SKILL.md").is_file()
    assert "old-one" in names(snapshot()) and snapshot()["archived"] == []


def test_restore_never_overwrites_what_took_the_place(home):
    skill(home / ".codex" / "skills", "twin", body="first")
    done = skill_store.archive("twin")
    skill(home / ".codex" / "skills", "twin", body="second")
    result = skill_store.restore(done["id"])
    assert result["skipped"] == [".codex/skills"]
    assert "second" in (home / ".codex" / "skills" / "twin" / "SKILL.md").read_text()
    assert [a["name"] for a in snapshot()["archived"]] == ["twin"]


def test_restore_refuses_an_id_outside_the_archive(home):
    for bad in ("../x", "2026-12-01/../../etc", "nope"):
        with pytest.raises(skill_store.StoreError):
            skill_store.restore(bad)


def test_the_detail_reads_the_whole_skill_without_its_frontmatter(home):
    skill(home / ".claude" / "skills", "alpha", body="# Steps\n\n- one\n- two\n")
    body = skill_store.skill_body("alpha")
    assert body.startswith("# Steps") and "description:" not in body and "- two" in body
    with pytest.raises(skill_store.StoreError):
        skill_store.skill_body("missing")


def test_tool_versions_compare_numerically():
    assert skill_tools.newer("v0.1.15", "0.1.13.1") and not skill_tools.newer("v0.1.13.1", "0.1.15")

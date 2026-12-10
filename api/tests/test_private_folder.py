"""G276: the memory folder is the person's alone, at creation and on upgrade, and git and the owner notice nothing."""
from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from api.services import bank_registry, git_service, private_folder

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Windows keeps no such modes; the profile's ACL does this")


def _mode(path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


def _open_to_others(root: Path) -> list[str]:
    return [p.relative_to(root).as_posix() for p in (root, *root.rglob("*")) if not p.is_symlink() and _mode(p) & 0o077]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def open_umask():
    """What a Mac's login gives every program: files anyone may read."""
    old = os.umask(0o022)
    yield
    os.umask(old)


@pytest.fixture
def old_memory(tmp_path, open_umask) -> Path:
    """A memory as installs made it before this: 755 and 644, with a git history, a hook and an alias."""
    root = tmp_path / "memory"
    (root / "entities").mkdir(parents=True)
    (root / "entities" / "alpha-project.md").write_text("---\nid: alpha-project\n---\n\nBody.\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "First")
    hook = root / ".git" / "hooks" / "post-commit"
    hook.write_text("#!/bin/sh\ntouch hook-ran\n", encoding="utf-8")
    hook.chmod(0o755)
    root.chmod(0o755)
    return root


def test_a_new_memory_is_private_from_the_start(tmp_path, open_umask):
    bank = tmp_path / "bank"
    bank_registry.scaffold_bank(bank)
    assert _open_to_others(bank) == []
    assert _mode(bank) == 0o700 and _mode(bank / ".gitignore") == 0o600


def test_an_upgrade_closes_an_old_memory_and_git_sees_no_change(old_memory):
    assert "entities/alpha-project.md" in _open_to_others(old_memory)
    assert private_folder.tighten(old_memory) > 0
    assert _open_to_others(old_memory) == []
    assert private_folder.tighten(old_memory) == 0, "a second pass finds nothing"
    assert _git(old_memory, "status", "--porcelain") == ""
    assert _git(old_memory, "fsck") == ""


def test_the_persons_own_bits_are_never_changed(old_memory):
    """A read-only git object stays read-only and a hook still runs: only the others' access goes."""
    objects = [p for p in (old_memory / ".git" / "objects").rglob("*") if p.is_file()]
    private_folder.tighten(old_memory)
    assert objects and all(_mode(p) == 0o400 for p in objects)
    (old_memory / "entities" / "bob-example.md").write_text("new\n", encoding="utf-8")
    _git(old_memory, "add", "-A")
    _git(old_memory, "commit", "-qm", "Second")
    assert (old_memory / "hook-ran").exists()


def test_a_start_closes_the_top_folder_at_once(old_memory):
    """The first thing, before the walk: below a closed folder no other account reaches anything."""
    assert private_folder.close(old_memory) is True
    assert _mode(old_memory) == 0o700
    assert _mode(old_memory / "entities" / "alpha-project.md") == 0o644


def test_what_is_not_the_memorys_is_left_alone(old_memory, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("someone else's\n", encoding="utf-8")
    (old_memory / "link.md").symlink_to(outside)
    (old_memory / "twin.md").hardlink_to(outside)
    away = tmp_path / "away"
    away.mkdir()
    (old_memory / "folder").symlink_to(away)
    private_folder.tighten(old_memory)
    assert _mode(outside) == 0o644 and _mode(away) == 0o755


def test_a_home_folder_is_never_closed(tmp_path, monkeypatch, open_umask):
    home = tmp_path / "Users" / "bob-example"
    home.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    for folder in (home, home.parent, Path("/")):
        assert private_folder.close(folder) is False
        assert private_folder.tighten(folder) == 0
    assert _mode(home) == _mode(home.parent) == 0o755


def test_a_linked_memory_folder_is_closed_where_it_really_is(old_memory, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(old_memory)
    private_folder.tighten(link)
    assert _open_to_others(old_memory) == []


def test_a_mode_that_cannot_change_never_raises(old_memory, monkeypatch):
    def refuse(*_a, **_k):
        raise PermissionError("no")

    monkeypatch.setattr(private_folder.os, "chmod", refuse)
    assert private_folder.close(old_memory) is False
    assert private_folder.tighten(old_memory) == 0


def test_no_folder_and_no_home_never_stop_a_start(tmp_path, monkeypatch, old_memory):
    assert private_folder.close(tmp_path / "not-yet") is False
    assert private_folder.close(None) is False
    monkeypatch.setattr(Path, "home", lambda: (_ for _ in ()).throw(RuntimeError("no home")))
    assert private_folder.close(old_memory) is False
    assert private_folder.tighten(old_memory) == 0


def test_a_disk_that_keeps_no_modes_is_not_walked(old_memory, monkeypatch):
    monkeypatch.setattr(private_folder.os, "chmod", lambda *_a, **_k: None)
    monkeypatch.setattr(private_folder.os, "walk", lambda *_a, **_k: pytest.fail("nothing to gain from a walk"))
    assert private_folder.tighten(old_memory) == 0


def test_a_copied_memory_and_a_first_replica_copy_are_private(tmp_path, old_memory, open_umask):
    root = tmp_path / "root"
    bank_registry.create_bank(root, "alpha", seed_owner=False)
    (root / "banks" / "alpha" / "entities" / "alpha-project.md").write_text("x\n", encoding="utf-8")
    slug = bank_registry.duplicate_bank(root, "alpha", "beta")
    assert _mode(root / "banks" / slug) == 0o700

    bundle = tmp_path / "home.bundle"
    _git(old_memory, "bundle", "create", "-q", str(bundle), "HEAD")
    git_service.bootstrap_from_bundle_sync(tmp_path / "copy", bundle)
    assert _mode(tmp_path / "copy") == 0o700


def test_the_backend_upgrades_the_whole_memory_root_at_start(old_memory, monkeypatch):
    """Through the real start: every bank, the registry and the folder itself, with no one running a command."""
    from fastapi.testclient import TestClient

    from api.config import get_settings
    from api.main import app

    other = old_memory / "banks" / "beta"
    (other / "entities").mkdir(parents=True)
    (other / "entities" / "bob-example.md").write_text("---\nid: bob-example\n---\n\nBody.\n", encoding="utf-8")
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(old_memory))
    get_settings.cache_clear()
    walked: list[Path] = []

    async def now(folder, **_k):
        walked.append(Path(folder))

    monkeypatch.setattr(private_folder, "at_start", now)
    try:
        with TestClient(app):
            assert _mode(old_memory) == 0o700
    finally:
        get_settings.cache_clear()
    assert walked == [old_memory]
    private_folder.tighten(old_memory)
    assert _mode(other / "entities" / "bob-example.md") == 0o600 and _mode(other) == 0o700

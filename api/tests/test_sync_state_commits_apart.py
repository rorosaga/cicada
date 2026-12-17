"""G183: a source sync's `sync_state.json` stamp is committed alone under `cicada`, never swept into another writer's
commit; and one allocator numbers every inbox item (a decided question keeps its number)."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from api.services import git_service, inbox_generator, inbox_migration, inbox_service, role_people, sync_state


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True, text=True).stdout


@pytest.fixture
def bank(tmp_path: Path) -> Path:
    bank = tmp_path / "bank"
    (bank / "entities").mkdir(parents=True)
    _git(bank, "init", "-q")
    _git(bank, "config", "user.email", "test@example.com")
    _git(bank, "config", "user.name", "Cicada Test")
    (bank / "seed.md").write_text("seed\n", encoding="utf-8")
    _git(bank, "add", "seed.md")
    _git(bank, "commit", "-q", "-m", "seed")
    return bank


def _authors(bank: Path, rev: str) -> str:
    return _git(bank, "log", "-1", "--format=%B", rev)


def test_a_sweeping_writer_never_carries_the_stamp(bank):
    sync_state.record_sync(bank, "notes", count=3)
    (bank / "entities" / "a.md").write_text("page\n", encoding="utf-8")
    sha = git_service.commit_changes_sync(bank, git_service.build_commit_message(
        "Sleep cycle", ["entities/a.md: updated"], authors=["some-model"]))
    assert sha
    assert _git(bank, "show", "--name-only", "--format=", sha).split() == ["entities/a.md"]
    stamp = _git(bank, "log", "-2", "--format=%H").split()[1]
    assert _git(bank, "show", "--name-only", "--format=", stamp).split() == ["sync_state.json"]
    assert "Cicada-Author: cicada" in _authors(bank, stamp)
    assert "some-model" not in _authors(bank, stamp)
    assert _git(bank, "status", "--porcelain").strip() == ""


def test_the_apart_commit_is_a_no_op_when_clean_missing_or_not_git(bank, tmp_path):
    assert git_service.commit_sync_state_apart_sync(bank) is False   # no file
    sync_state.record_sync(bank, "notes", count=1)
    assert git_service.commit_sync_state_apart_sync(bank) is True
    head = _git(bank, "rev-parse", "HEAD")
    assert git_service.commit_sync_state_apart_sync(bank) is False   # clean
    assert _git(bank, "rev-parse", "HEAD") == head
    plain = tmp_path / "plain"
    plain.mkdir()
    sync_state.record_sync(plain, "notes", count=1)
    assert git_service.commit_sync_state_apart_sync(plain) is False   # no git of its own: never raises


def test_one_allocator_numbers_every_inbox_item(tmp_path):
    inbox = tmp_path / "inbox"
    (inbox / "decided").mkdir(parents=True)
    (inbox / "settled").mkdir()
    (inbox / "inbox-003.md").write_text("x", encoding="utf-8")
    (inbox / "settled" / "inbox-007.md").write_text("x", encoding="utf-8")
    (inbox / "decided" / "inbox-012.md").write_text("x", encoding="utf-8")
    assert inbox_service.next_inbox_num(inbox) == 13
    assert inbox_generator._next_inbox_num(inbox) == 13
    assert inbox_migration._next_inbox_num(inbox) == 13
    assert role_people._next_item(inbox).name == "inbox-013.md"


def test_every_kind_sleep_writes_is_a_kind_the_inbox_reads():
    from api.models.schemas import InboxKind

    for kind in ("decay", "conflict", "clarification", "merge_suggestion", "divergence", "normalization"):
        assert InboxKind(kind)


def test_a_git_call_past_its_deadline_survives_a_process_that_already_exited(tmp_path, monkeypatch):
    """page_blame's deadline kill raced a process that had just exited: `kill()` raised ProcessLookupError out of the
    handler (CI flake). The call still ends as 'unavailable'."""
    import asyncio

    from api.services import page_blame

    class Gone:
        returncode = 0

        async def communicate(self):
            await asyncio.sleep(10)

        def kill(self):
            raise ProcessLookupError

        async def wait(self):
            return 0

    async def spawn(*_a, **_k):
        return Gone()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    with pytest.raises(page_blame._Unavailable):
        asyncio.run(page_blame._git(tmp_path, "log", timeout=0.01))

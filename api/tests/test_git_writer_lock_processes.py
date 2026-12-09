"""G266: the bank's git writer lock holds across processes, not only inside one.

A one-off script committed to the live bank beside the running backend (2026-12-08); only git's index.lock stood
between them. The lock now also takes an ``flock`` on ``<gitdir>/cicada-writer.lock``: two processes committing at once
are serialized, and a holder that dies leaves the bank writable."""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from api.services import git_service, page_lock, write_admission

REPO = Path(__file__).resolve().parents[2]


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


def _child(code: str, *args: str) -> subprocess.Popen:
    """Another process that opens the same bank through ``git_service``, as a script beside the backend does."""
    prelude = f"import sys; sys.path.insert(0, {str(REPO)!r})\n"
    return subprocess.Popen([sys.executable, "-c", prelude + textwrap.dedent(code), *args],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


_HOLD = """
    import sys, time
    from pathlib import Path
    from api.services import git_service
    bank, ready = Path(sys.argv[1]), Path(sys.argv[2])
    with git_service.write_lock(bank):
        ready.write_text("held")
        time.sleep(float(sys.argv[3]))
"""


def _wait_for(path: Path, proc: subprocess.Popen, budget: float = 30) -> None:
    end = time.monotonic() + budget
    while not path.exists():
        assert proc.poll() is None, proc.communicate()
        assert time.monotonic() < end, "the child never took the lock"
        time.sleep(0.02)


def test_another_process_holding_the_lock_keeps_this_one_out_until_it_lets_go(bank, tmp_path):
    ready = tmp_path / "ready"
    child = _child(_HOLD, str(bank), str(ready), "1.5")
    try:
        _wait_for(ready, child)
        lock = git_service.write_lock(bank)
        assert lock.acquire(timeout=0.2) is False, "a second process's writer is refused while the first holds it"
        assert lock.acquire(blocking=False) is False
        assert not lock._is_owned(), "a refused acquire leaves nothing held in this process"
        began = time.monotonic()
        assert lock.acquire(timeout=30) is True
        try:
            assert time.monotonic() - began > 0.5, "it waited for the other process's hold to end"
        finally:
            lock.release()
    finally:
        child.kill()
        child.wait()


def test_a_holder_killed_mid_commit_leaves_the_bank_writable(bank, tmp_path):
    ready = tmp_path / "ready"
    child = _child(_HOLD, str(bank), str(ready), "600")
    _wait_for(ready, child)
    assert git_service.write_lock(bank).acquire(timeout=0.2) is False
    child.kill()   # SIGKILL on POSIX, TerminateProcess on Windows
    child.wait()
    (bank / "entities" / "after.md").write_text("after\n", encoding="utf-8")
    began = time.monotonic()
    git_service.commit_paths_sync(bank, git_service.build_commit_message(
        "After the kill", ["entities/after.md: created (trigger: test)"], authors=["agent:test"]), ["entities/after.md"])
    assert time.monotonic() - began < 5
    assert _git(bank, "log", "-1", "--format=%s").strip() == "After the kill"


_COMMITS = """
    import sys
    from pathlib import Path
    from api.services import git_service
    bank, tag, n = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    for i in range(n):
        rel = f"entities/{tag}-{i}.md"
        (bank / rel).write_text(f"{tag} {i}\\n", encoding="utf-8")
        msg = git_service.build_commit_message(f"{tag} {i}", [f"{rel}: created (trigger: test)"], authors=[f"agent:{tag}"])
        git_service.commit_paths_sync(bank, msg, [rel])
    print("ok")
"""


def test_two_processes_committing_at_once_all_land_under_their_own_authors(bank):
    # No retry budget to lean on: the lock alone must serialize them (git's index.lock would refuse at once).
    a = _child(_COMMITS, str(bank), "alpha", "12")
    b = _child(_COMMITS, str(bank), "bravo", "12")
    for proc in (a, b):
        out, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err[-2000:]
        assert out.strip() == "ok"
    assert _git(bank, "status", "--porcelain").strip() == "", "nothing left dirty for the next writer to sweep"
    for tag in ("alpha", "bravo"):
        for i in range(12):
            author = _git(bank, "log", "-1", "--format=%(trailers:key=Cicada-Author,valueonly)", "--",
                          f"entities/{tag}-{i}.md").strip()
            assert author == f"agent:{tag}"


def test_the_lock_file_is_inside_git_and_never_in_the_tree(bank):
    with git_service.write_lock(bank):
        assert (bank / ".git" / git_service.WRITER_LOCK).read_text() == str(os.getpid())
    assert _git(bank, "status", "--porcelain", "--ignored").strip() == ""


def test_reentrant_and_one_file_hold_per_outermost_acquire(bank):
    lock = git_service.write_lock(bank)
    with lock:
        fd = lock._fd
        with lock:
            assert lock._fd == fd
        assert lock._fd == fd and git_service.held_by_me(bank)
    assert lock._fd is None and not git_service.held_by_me(bank)
    with pytest.raises(RuntimeError):
        lock.release()


def test_a_bank_that_gets_git_while_held_takes_the_file_lock_on_its_next_hold(tmp_path):
    bank = tmp_path / "fresh"
    bank.mkdir()
    lock = git_service.write_lock(bank)
    with lock:
        assert lock._fd is None, "no git directory: nothing to hold across processes yet"
        _git(bank, "init", "-q")
        with lock:
            assert lock._fd is not None
        assert lock._fd is not None, "kept to the outermost release"
    assert lock._fd is None


def test_a_worktree_bank_locks_in_its_own_git_directory(bank, tmp_path):
    wt = tmp_path / "wt"
    _git(bank, "worktree", "add", "-q", str(wt))
    with git_service.write_lock(wt):
        gitdir = Path(_git(wt, "rev-parse", "--absolute-git-dir").strip())
        assert (gitdir / git_service.WRITER_LOCK).exists()


def test_another_thread_waits_and_a_timed_acquire_still_times_out(bank):
    lock = git_service.write_lock(bank)
    got: list[bool] = []
    with lock:
        t = threading.Thread(target=lambda: got.append(lock.acquire(timeout=0.1)))
        t.start()
        t.join(5)
    assert got == [False]


def test_asking_for_the_page_lock_or_admission_while_holding_it_is_the_order_reversed(bank):
    assert git_service.STRICT_LOCK_ORDER, "the suite runs strict (conftest)"
    with git_service.write_lock(bank):
        with pytest.raises(RuntimeError, match="the page lock"):
            with page_lock.page_lock(bank):
                pass
        with pytest.raises(RuntimeError, match="write admission"):
            with write_admission.shared(bank):
                pass
    # The documented order is fine, and so is a hold already taken before it.
    with write_admission.shared(bank), page_lock.page_lock(bank), git_service.write_lock(bank):
        with page_lock.page_lock(bank), write_admission.shared(bank):
            pass

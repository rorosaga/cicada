"""`oslock` (G187): one lock that means the same on macOS, Linux and Windows, and nothing else imports `fcntl`."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from api.services import oslock
from api.tests import _crucial, _windows_pending

ROOT = Path(__file__).resolve().parents[2]
_IMPORTS_FCNTL = re.compile(r"^\s*(?:import\s+(?:[\w.]+\s*,\s*)*fcntl\b|from\s+fcntl\s+import\b)", re.M)
#: The same, inside a script a test passes to `python -c` as a string.
_SCRIPT_IMPORTS_FCNTL = re.compile(r"""["']\s*import\s+(?:[\w.]+\s*,\s*)*fcntl\b""")


def _python_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [n for n in out.split() if (ROOT / n).is_file() and "/vendor/" not in n]


def test_only_oslock_imports_fcntl():
    """Windows has no `fcntl`: one import of it at module scope and the backend, the CLI, the MCP server or a hook
    does not start there. Every lock goes through `api.services.oslock`."""
    hits = []
    for name in _python_files():
        if name == "api/services/oslock.py":
            continue
        text = (ROOT / name).read_text(encoding="utf-8")
        if _IMPORTS_FCNTL.search(text) or _SCRIPT_IMPORTS_FCNTL.search(text):
            hits.append(name)
    assert not hits, "import api.services.oslock, not fcntl (G187):\n" + "\n".join(hits)


def _open(path: Path) -> int:
    return os.open(path, os.O_RDWR | os.O_CREAT, 0o600)


def test_two_open_files_exclude_each_other_and_closing_releases(tmp_path):
    a, b = _open(tmp_path / "l"), _open(tmp_path / "l")
    try:
        oslock.flock(a, oslock.LOCK_EX)
        with pytest.raises(BlockingIOError):
            oslock.flock(b, oslock.LOCK_EX | oslock.LOCK_NB)
        with pytest.raises(BlockingIOError):
            oslock.flock(b, oslock.LOCK_SH | oslock.LOCK_NB)
        oslock.flock(a, oslock.LOCK_UN)
        oslock.flock(b, oslock.LOCK_EX | oslock.LOCK_NB)
        os.close(b)   # no LOCK_UN: closing is a release
        b = -1
        oslock.flock(a, oslock.LOCK_EX | oslock.LOCK_NB)
    finally:
        for fd in (a, b):
            if fd >= 0:
                os.close(fd)


def test_shared_holds_coexist_and_keep_an_exclusive_one_out(tmp_path):
    a, b, c = (_open(tmp_path / "l") for _ in range(3))
    try:
        oslock.flock(a, oslock.LOCK_SH)
        oslock.flock(b, oslock.LOCK_SH | oslock.LOCK_NB)
        with pytest.raises(BlockingIOError):
            oslock.flock(c, oslock.LOCK_EX | oslock.LOCK_NB)
        oslock.flock(a, oslock.LOCK_UN)
        oslock.flock(b, oslock.LOCK_UN)
        oslock.flock(c, oslock.LOCK_EX | oslock.LOCK_NB)
    finally:
        for fd in (a, b, c):
            os.close(fd)


def test_locking_again_on_the_same_open_file_converts_and_never_waits_on_itself(tmp_path):
    a, b = _open(tmp_path / "l"), _open(tmp_path / "l")
    try:
        oslock.flock(a, oslock.LOCK_EX)
        oslock.flock(a, oslock.LOCK_EX)          # blocking, on the holder itself: returns
        oslock.flock(a, oslock.LOCK_SH)          # down to shared: another shared hold now fits
        oslock.flock(b, oslock.LOCK_SH | oslock.LOCK_NB)
        oslock.flock(b, oslock.LOCK_UN)
        oslock.flock(a, oslock.LOCK_EX | oslock.LOCK_NB)
        with pytest.raises(BlockingIOError):
            oslock.flock(b, oslock.LOCK_SH | oslock.LOCK_NB)
    finally:
        os.close(a)
        os.close(b)


def test_the_holders_note_stays_readable_while_the_lock_is_held(tmp_path):
    """The git writer lock writes its pid into the lock file for a waiter's log line. A lock over real bytes would
    make that unreadable on Windows; the lock covers a byte nobody reads."""
    a, b = _open(tmp_path / "l"), _open(tmp_path / "l")
    try:
        oslock.flock(a, oslock.LOCK_EX)
        assert oslock.pwrite(a, b"12345", 0) == 5
        assert oslock.pread(b, 32, 0) == b"12345"
    finally:
        os.close(a)
        os.close(b)


def test_positional_io_leaves_the_position_alone(tmp_path):
    fd = _open(tmp_path / "f")
    try:
        os.write(fd, b"abcdef")
        os.lseek(fd, 2, os.SEEK_SET)
        assert oslock.pread(fd, 2, 4) == b"ef"
        oslock.pwrite(fd, b"XY", 0)
        assert os.lseek(fd, 0, os.SEEK_CUR) == 2
        assert oslock.pread(fd, 6, 0) == b"XYcdef"
    finally:
        os.close(fd)


_HOLD = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[2])\n"
    "from api.services import oslock\n"
    "fd = oslock.open_lock(sys.argv[1])\n"
    "oslock.flock(fd, oslock.LOCK_EX)\n"
    "print('held', flush=True)\n"
    "sys.stdin.readline()\n"
)


def test_a_folder_is_locked_across_processes_and_freed_when_the_holder_dies(tmp_path):
    folder = tmp_path / "bank" / "episodes"
    folder.mkdir(parents=True)
    other = tmp_path / "bank" / "entities"
    other.mkdir()
    proc = subprocess.Popen([sys.executable, "-c", _HOLD, str(folder), str(ROOT)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    fd = oslock.open_dir(folder)
    try:
        assert proc.stdout.readline().strip() == "held"
        with pytest.raises(BlockingIOError):
            oslock.flock(fd, oslock.LOCK_EX | oslock.LOCK_NB)
        elsewhere = oslock.open_dir(other)       # another folder is another lock
        try:
            oslock.flock(elsewhere, oslock.LOCK_EX | oslock.LOCK_NB)
        finally:
            os.close(elsewhere)
        proc.kill()                              # no release, no close: the system frees a dead holder's lock
        proc.wait(timeout=10)
        oslock.flock(fd, oslock.LOCK_EX)
    finally:
        os.close(fd)
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.stdin.close()
    assert sorted(p.name for p in folder.iterdir()) == []   # the lock is never a file in the folder


def test_a_missing_folder_is_not_locked_into_being(tmp_path):
    with pytest.raises(OSError):
        oslock.open_dir(tmp_path / "absent")
    assert not (tmp_path / "absent").exists()


def test_every_windows_pending_line_names_a_test_file():
    listed = _windows_pending.files()
    here = Path(__file__).resolve().parent
    assert not sorted(f for f in listed if not (here / f).is_file()), "windows-pending.txt names a missing file"
    assert all(f.startswith("test_") and f.endswith(".py") for f in listed), "windows-pending.txt names a non-test"


def test_the_crucial_job_judges_only_a_file_it_runs_whole():
    """A file listed for a failure outside the crucial tier passes its crucial tests: only the whole suite's job may
    ask its line back."""
    whole = _windows_pending.whole_crucial()
    entries = _crucial.backend_entries()
    assert "test_crucial_tier.py" in whole
    partial = next(name for name, inner in entries if inner and not any(n == name and not i for n, i in entries))
    assert partial not in whole


def test_a_pending_file_with_no_failure_left_must_leave_the_list(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="api.tests.test_green" name="a"/>'
        '<testcase classname="api.tests.test_green" name="b"/>'
        '<testcase classname="api.tests.test_red" name="a"/>'
        '<testcase classname="api.tests.test_red" name="b"><failure message="x"/></testcase>'
        '<testcase classname="api.tests.test_broken" name="a"><error message="x"/></testcase>'
        '<testcase classname="api.tests.test_skipped" name="a"><skipped message="x"/></testcase>'
        '</testsuite></testsuites>', encoding="utf-8")
    listed = frozenset({"test_green.py", "test_red.py", "test_broken.py", "test_skipped.py", "test_not_run.py"})
    assert _windows_pending.passing(report, listed) == ["test_green.py"]
    assert _windows_pending.outcomes(report)["test_red.py"] == [2, 1]


def test_a_file_that_fails_only_sometimes_is_pending_but_never_asked_back(tmp_path):
    listing = tmp_path / "pending.txt"
    listing.write_text("# why\ntest_red.py   # cause\n~test_flaky.py\n", encoding="utf-8")
    assert _windows_pending.files(listing) == {"test_red.py", "test_flaky.py"}
    assert _windows_pending.sometimes(listing) == {"test_flaky.py"}

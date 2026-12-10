"""`osproc` (G187): one way to start a child that leads its own group, to stop its tree, and to ask about a pid."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from api.services import osproc

ROOT = Path(__file__).resolve().parents[2]

#: What only `osproc` may write. On Windows `os.kill(pid, 0)` ends the process it asks about, `os.killpg` and
#: `os.getuid` do not exist, and `start_new_session` is silently ignored.
ONLY_IN_OSPROC = re.compile(r"\bos\.kill\(|\bos\.killpg\(|\bos\.getuid\(|\bos\.geteuid\(|\bstart_new_session\s*=|\bsignal\.SIGKILL\b")
OSPROC = "api/services/osproc.py"


def _product_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "api/*.py", "mcp/*.py"], cwd=ROOT, capture_output=True, text=True,
                         encoding="utf-8", check=True).stdout
    return [n for n in out.split() if (ROOT / n).is_file() and "/tests/" not in n and "/vendor/" not in n and n != OSPROC]


def _code(line: str) -> str:
    return line.split("#", 1)[0]


def test_only_osproc_signals_a_process_or_asks_for_a_session():
    found = []
    for name in _product_files():
        for number, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
            if ONLY_IN_OSPROC.search(_code(line)):
                found.append(f"{name}:{number}: {line.strip()[:100]}")
    assert not found, "use api.services.osproc (hooks: `from hook_os import osproc`):\n" + "\n".join(found)


def test_no_bank_path_is_stored_in_the_systems_own_form():
    """`str(path.relative_to(bank))` has a backslash on Windows; what is stored, sent or handed to git is `.as_posix()`."""
    pattern = re.compile(r"str\((?:[^()]|\([^()]*\))*\.relative_to\((?:[^()]|\([^()]*\))*\)\)")
    found = [f"{name}:{number}" for name in _product_files()
             for number, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1)
             if pattern.search(_code(line))]
    assert not found, "write `.relative_to(...).as_posix()`:\n" + "\n".join(found)


def test_this_process_runs_and_a_pid_nobody_has_does_not():
    assert osproc.alive(os.getpid())
    assert osproc.identity(os.getpid())
    assert not osproc.alive(0) and not osproc.alive(-1) and not osproc.alive("x")   # type: ignore[arg-type]
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait(timeout=30)
    assert osproc.identity(done.pid) == "" or osproc.identity(done.pid) != osproc.identity(os.getpid())


def test_asking_whether_a_process_runs_leaves_it_running():
    """On Windows `os.kill(pid, 0)` would have ended it with exit code 0."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **osproc.group())
    try:
        first = osproc.identity(child.pid)
        assert osproc.alive(child.pid) and first
        time.sleep(0.2)
        assert child.poll() is None and osproc.identity(child.pid) == first
    finally:
        child.kill()
        child.wait(timeout=30)
    assert not osproc.alive(child.pid) or osproc.identity(child.pid) != first


_PARENT = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); print('up', flush=True); time.sleep(120)"


def test_killing_a_tree_stops_the_child_and_what_it_started(tmp_path):
    parent = subprocess.Popen([sys.executable, "-c", _PARENT], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL,
                              **osproc.group())
    try:
        assert parent.stdout is not None and parent.stdout.readline().strip() == b"up"
        osproc.kill_tree(parent.pid)
        parent.wait(timeout=30)
    finally:
        if parent.poll() is None:
            parent.kill()
    assert parent.stdout.read() == b"", "the grandchild held the pipe's other end: it is gone too once this returns"
    with pytest.raises(ProcessLookupError):
        for _ in range(100):            # the pid leaves the table a moment after the wait
            osproc.kill_tree(parent.pid)
            time.sleep(0.05)


@pytest.mark.parametrize("runs, exit_code, calls, raises", [
    (True, 0, 1, False),
    (True, 255, 1, False),      # "no running instance": one of the tree ended by itself during the kill, all are stopped
    (False, 128, 0, True),      # nothing ran under the pid
])
def test_on_windows_a_tree_this_call_stopped_is_never_reported_as_not_running(monkeypatch, runs, exit_code, calls, raises):
    state, asked = {"runs": runs}, []

    def taskkill(argv, **_):
        asked.append(argv)
        state["runs"] = False
        return subprocess.CompletedProcess(argv, exit_code)

    monkeypatch.setattr(osproc, "WINDOWS", True)
    monkeypatch.setattr(osproc, "_CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(osproc, "alive", lambda pid: state["runs"])
    monkeypatch.setattr(osproc.subprocess, "run", taskkill)
    if raises:
        with pytest.raises(ProcessLookupError):
            osproc.kill_tree(4104)
    else:
        osproc.kill_tree(4104)
    assert len(asked) == calls


def test_a_tree_nobody_leads_is_a_lookup_error_and_pid_one_is_never_signalled():
    with pytest.raises(ProcessLookupError):
        osproc.kill_tree(1)
    with pytest.raises(ProcessLookupError):
        osproc.kill_tree(0)


def test_a_program_is_found_with_the_endings_windows_tries(tmp_path):
    (tmp_path / "tool.cmd").write_text("@echo off\n", encoding="utf-8")
    (tmp_path / "plain").write_text("#!/bin/sh\n", encoding="utf-8")
    env = {"PATHEXT": ".COM;.EXE;.BAT;.CMD"}
    assert osproc.program(str(tmp_path / "tool"), windows=True, environ=env) == str(tmp_path / "tool.cmd")
    assert osproc.program(str(tmp_path / "tool.cmd"), windows=True, environ=env) == str(tmp_path / "tool.cmd")
    assert osproc.program(str(tmp_path / "plain"), windows=True, environ=env) is None, "no ending Windows runs"
    assert osproc.program(str(tmp_path / "absent"), windows=True, environ=env) is None
    assert osproc.program(str(tmp_path / "tool"), windows=False) is None


@pytest.mark.skipif(osproc.WINDOWS, reason="a file's execute bit, which Windows does not keep")
def test_off_windows_a_program_is_a_file_this_account_may_run(tmp_path):
    tool = tmp_path / "plain"
    tool.write_text("#!/bin/sh\n", encoding="utf-8")
    assert osproc.program(str(tool)) is None
    tool.chmod(0o755)
    assert osproc.program(str(tool)) == str(tool)


@pytest.mark.parametrize("argv, refused", [
    (["tool.cmd", "status"], False),
    (["tool.cmd", "--settings", '{"a":1}'], False),              # a quote alone is carried
    (["tool.cmd", "one & two"], False),                          # an & inside one quoted argument is carried
    (["tool.cmd", "line one\nline two"], True),                  # a line break ends the command
    (["tool.CMD", "100% sure"], True),                           # %NAME% is replaced
    (["tool.bat", 'say "hi" & calc'], True),                     # past a quote, & starts another program
    (["tool.exe", 'say "hi" & calc\n%PATH%'], False),            # a real program gets its arguments as written
    (["tool", "line one\nline two"], False),
])
def test_a_command_script_is_never_handed_what_cmd_would_reread(argv, refused):
    assert bool(osproc.batch_refusal(argv, windows=True)) is refused
    assert osproc.batch_refusal(argv, windows=False) == ""


def test_group_names_one_way_per_system():
    assert set(osproc.group()) == ({"creationflags"} if osproc.WINDOWS else {"start_new_session"})

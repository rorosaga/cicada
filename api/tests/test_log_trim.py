"""G273: a backend's own log file is trimmed at start once past its cap, with no hole and its tail kept beside it."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# A descriptor shared with a parent and moved to offset 0 is the POSIX case this guards (launchd, the Mac app's spawn,
# a Linux unit); a Windows backend's own output is G187's, and its console writes CRLF.
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX descriptor sharing; Windows logs are G187's")
CHILD = (
    "import sys; from api.services import log_trim; "
    "print('trimmed', log_trim.trim_own_logs([sys.argv[1]], (1,), cap=1000, keep=300), flush=True); "
    "print('after', flush=True)"
)


def _run_child(log: Path, *, append: bool) -> None:
    flags = os.O_WRONLY | (os.O_APPEND if append else 0)
    fd = os.open(log, flags)
    if not append:
        os.lseek(fd, 0, os.SEEK_END)   # the app's handle: opened for writing, then sought to the end
    try:
        subprocess.run([sys.executable, "-c", CHILD, str(log.parent)], stdout=fd, stderr=subprocess.DEVNULL, cwd=ROOT, check=True)
    finally:
        os.close(fd)


@pytest.mark.parametrize("append", [False, True])
def test_a_log_past_its_cap_keeps_its_tail_and_starts_empty(tmp_path, append):
    log = tmp_path / "backend.log"
    log.write_bytes(b"".join(f"line {i:04d}\n".encode() for i in range(400)))   # 4,000 bytes
    _run_child(log, append=append)

    assert log.read_bytes() == b"trimmed ['backend.log']\nafter\n"   # from offset 0: no hole before it
    kept = (tmp_path / "backend.log.1").read_bytes()
    assert kept.endswith(b"line 0399\n") and kept.startswith(b"line ") and len(kept) <= 300


def test_a_file_with_another_name_or_under_the_cap_is_left_alone(tmp_path):
    other = tmp_path / "notes.txt"
    other.write_bytes(b"x\n" * 2000)
    _run_child(other, append=True)
    assert other.read_bytes().startswith(b"x\n" * 2000) and not (tmp_path / "notes.txt.1").exists()

    small = tmp_path / "backend.out.log"
    small.write_bytes(b"short\n")
    _run_child(small, append=True)
    assert small.read_bytes() == b"short\ntrimmed []\nafter\n"

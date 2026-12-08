"""The capture hooks' detached children, found and ended by pid.

The spool retrier, the long-session reader and the memory-notes sweep start their own session on purpose: they outlive
the hook that started them, so no ``Popen`` handle in a test reaches them. A retrier whose server never takes the post
(stopped, or the device revoked) lives for two hours. A test finds them by the scratch ``CICADA_HOME`` or ``HOME`` in
their own environment, so a process of the person's install, or of another run, is never matched.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

_HOOKS = "/api/hooks/"
_ENV_WORD = re.compile(r" [A-Za-z_][A-Za-z0-9_]*=")


def _processes():
    """``(pid, command line, environment entries)`` of every process whose environment can be read."""
    if sys.platform == "win32":
        # G187: Windows shows no other process's environment, and the hooks' detached children are not built there
        # yet (slice W3 gives them a way to be found). Nothing is listed, so nothing is matched or ended.
        return
    proc = Path("/proc")
    if proc.is_dir():
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
                env = (entry / "environ").read_bytes().decode("utf-8", "replace").split("\0")
            except OSError:
                continue
            yield int(entry.name), command, env
        return
    listed = subprocess.run(["ps", "-axEww", "-o", "pid=,command="], capture_output=True, check=True)  # macOS
    for line in listed.stdout.decode("utf-8", "replace").splitlines():
        pid, _, rest = line.strip().partition(" ")
        starts = _ENV_WORD.search(rest)
        yield int(pid), rest[:starts.start()] if starts else rest, rest.split(" ")


def running(*roots: Path) -> dict[int, str]:
    """``{pid: command}`` of the hook processes that live in a scratch home under one of ``roots``."""
    under = [Path(r).resolve() for r in roots]
    found = {}
    for pid, command, env in _processes():
        if pid == os.getpid() or _HOOKS not in command:
            continue
        homes = [v.partition("=")[2] for v in env if v.startswith(("CICADA_HOME=", "HOME="))]
        if any(Path(h).resolve().is_relative_to(root) for h in homes if h for root in under):
            found[pid] = command
    return found


def alive(pid: int) -> bool:
    try:
        os.waitpid(pid, os.WNOHANG)  # reap it when it is this process's own child
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def stop(*roots: Path, grace: float = 0.0) -> dict[int, str]:
    """End every hook process under ``roots`` and wait until each pid is gone. ``grace`` first lets a short one finish
    by itself. Returns what had to be killed."""
    until = time.monotonic() + grace
    while time.monotonic() < until and running(*roots):
        time.sleep(0.2)
    killed: dict[int, str] = {}
    deadline = time.monotonic() + 20
    while found := {**running(*roots), **{p: c for p, c in killed.items() if alive(p)}}:
        assert time.monotonic() < deadline, f"hook processes would not stop: {found}"
        for pid, command in found.items():
            killed[pid] = command
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        time.sleep(0.05)
    return killed

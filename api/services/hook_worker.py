"""The recall process's life (G149, ruling 86 (a)): the backend starts ``api.hook_server`` beside itself, keeps it
running, and stops it when it stops.

Why a process of its own: a prompt's note costs 30-100 ms of Python, but inside the backend it shared one interpreter
lock and one event loop with everything else the backend does — the app polling about twenty routes every few seconds
(some of which held the loop for 0.2-5 s), session captures, Sleep. On the owner's machine 97% of prompts (5,047 of
5,220 over six days) hit the 300 ms budget and got no note. On a copy of the owner's bank and home, the same prompts
answered in 60 ms (p50) on an idle backend and timed out 65% of the time under app-like polling, while their own CPU
time stayed near 60 ms. In a process of its own the note keeps its budget whatever the backend is doing.

* **Where:** a unix socket, ``$CICADA_HOME/sockets/hook-recall.sock``, in a folder only the person can open (0700),
  and the backend's own token on every request. Never a TCP port. A path too long for a socket (a deep test home) runs
  no recall process: the hook uses the backend's route, as before. So does Windows, where Python has no unix socket
  (G187): the note is still made, by the backend itself.
* **Who asks it:** only the recall hook on this machine (``api/hooks/recall.py``), which falls back to
  ``POST /capture/hook-context`` on the backend when the socket is not there or refuses. A hook on another machine
  (``CICADA_API_BASE``) never sees it.
* **Its life:** started after the backend's own start; restarted with a growing pause if it exits; stopped (and its
  socket removed) when the backend stops. It also exits by itself when the backend that started it is gone, so a
  killed backend never leaves one behind. ``CICADA_HOOK_SERVER=off`` runs none (the test suite; a person's switch).
* **What it costs:** ~100-150 MB of memory. It loads no search model: it asks the backend for a prompt's vectors
  (``POST /capture/hook-embed``, the model the backend already holds, under what is left of the budget), and keeps
  its word order when the answer is late.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from loguru import logger

SOCKET_DIR = "sockets"
SOCKET_NAME = "hook-recall.sock"
#: ``sun_path`` holds 104 bytes on macOS (108 on Linux); a longer path cannot be bound.
MAX_SOCKET_PATH = 100
LOG_NAME = "hook-server.log"
LOG_MAX_BYTES = 1024 * 1024
RESTART_PAUSES_S = (2.0, 5.0, 15.0, 60.0, 300.0)
#: A recall process that ran this long before it exited starts again after the shortest pause.
STEADY_S = 600.0

_TASK: asyncio.Task | None = None
_PROC: asyncio.subprocess.Process | None = None
_STOPPING = False


def socket_path(home: Path | None = None) -> Path:
    from api.services.auth import cicada_home

    return Path(home if home is not None else cicada_home()) / SOCKET_DIR / SOCKET_NAME


def enabled(environ=os.environ) -> bool:
    return str(environ.get("CICADA_HOOK_SERVER", "on")).strip().lower() not in ("off", "0", "false", "no")


def usable(path: Path) -> bool:
    import socket

    return hasattr(socket, "AF_UNIX") and len(os.fsencode(str(path))) <= MAX_SOCKET_PATH


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _command(path: Path) -> list[str]:
    return [sys.executable, "-m", "api.hook_server", "--uds", str(path), "--parent", str(os.getpid())]


def _env() -> dict:
    env = dict(os.environ)
    root = str(_repo_root())
    held = env.get("PYTHONPATH", "")
    if root not in held.split(os.pathsep):
        env["PYTHONPATH"] = root + (os.pathsep + held if held else "")
    return env


def _log_file(home: Path):
    """The recall process's own warnings (class names and enums only, like the backend's), 0600, kept under 1 MB."""
    path = home / "logs" / LOG_NAME
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
            os.replace(path, path.with_suffix(".log.1"))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        return os.fdopen(fd, "ab")
    except OSError:
        return None


def _prepare(path: Path) -> bool:
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)
        path.unlink(missing_ok=True)   # a socket a killed process left: nobody answers on it
        return True
    except OSError as exc:
        logger.warning(f"hook server: socket folder unusable ({type(exc).__name__})")
        return False


async def _supervise(path: Path, home: Path) -> None:
    global _PROC
    import time

    failures = 0
    while not _STOPPING:
        if not _prepare(path):
            return
        log = _log_file(home)
        started = time.monotonic()
        try:
            _PROC = await asyncio.create_subprocess_exec(
                *_command(path), cwd=str(_repo_root()), env=_env(), stdin=asyncio.subprocess.DEVNULL,
                stdout=log or asyncio.subprocess.DEVNULL, stderr=log or asyncio.subprocess.DEVNULL)
        except OSError as exc:
            logger.warning(f"hook server: could not start ({type(exc).__name__})")
            _PROC = None
        finally:
            if log is not None:
                log.close()
        code = await _PROC.wait() if _PROC is not None else None
        _PROC = None
        if _STOPPING:
            return
        failures = 0 if time.monotonic() - started > STEADY_S else failures + 1
        pause = RESTART_PAUSES_S[min(max(failures - 1, 0), len(RESTART_PAUSES_S) - 1)]
        logger.warning(f"hook server: exited ({code}); starting again in {pause:.0f} s")
        await asyncio.sleep(pause)


def start() -> None:
    """Start the recall process beside the running backend (its lifespan). Never raises into boot."""
    global _TASK, _STOPPING
    try:
        if not enabled():
            return
        from api.services.auth import cicada_home

        home = cicada_home()
        path = socket_path(home)
        if not usable(path):
            logger.info("hook server: the home's path is too long for a socket; the hook uses the backend's route")
            return
        _STOPPING = False
        _TASK = asyncio.get_running_loop().create_task(_supervise(path, home))
    except Exception as exc:  # noqa: BLE001 — the hook falls back to the backend's route
        logger.warning(f"hook server: not started ({type(exc).__name__})")


async def stop() -> None:
    """Stop it with the backend and remove its socket, so no hook waits on a process that is gone."""
    global _TASK, _STOPPING
    _STOPPING = True
    proc = _PROC
    if proc is not None and proc.returncode is None:
        try:
            proc.terminate()
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except (TimeoutError, ProcessLookupError):
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"hook server: stop ({type(exc).__name__})")
    if _TASK is not None:
        _TASK.cancel()
        _TASK = None
    try:
        socket_path().unlink(missing_ok=True)
    except OSError:
        pass

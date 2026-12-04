"""Where a stuck backend is stuck (2026-11-25, after a night the event loop spun at 100% CPU for thirteen minutes).

A native sampler shows only the interpreter's own C frames, and nothing may attach a debugger to a person's backend.
So the process answers one signal itself: ``kill -USR1 <pid>`` writes every thread's Python stack (file, line and
function names; never a value, a local or a message) to the backend's own error log, with no effect on what it is
doing. ``faulthandler`` writes from the signal handler in C, so it works while the event loop is blocked, which is
exactly when it is needed. It also covers a fatal error (a crash leaves its stacks in the same log).

Nothing leaves the machine and nothing is written into a bank. Never raises: a platform without the signal, or a
stream with no file descriptor (a test runner's capture), installs nothing.

**The signal's dump is Python's, never faulthandler's (2026-12-04).** ``faulthandler.register(all_threads=True)`` walks
every thread's frames from a C signal handler without the interpreter lock, which Python documents as unsafe: on
2026-12-04 the third of three dumps sent to a backend with twenty busy worker threads freed a frame under the walk and
the backend died with a segmentation fault. The signal now runs a Python handler on the main thread, between two
bytecodes, which reads ``sys._current_frames()`` while holding the lock: a loop spinning in Python (the 2026-11-25
case) still answers at once; a main thread inside one long C call answers when that call returns. ``faulthandler`` is
kept for what it is safe for: the process is already dying (a real crash), and the stacks are its last words.
"""
from __future__ import annotations

import faulthandler
import os
import signal
import sys
import threading

from loguru import logger

#: The signal that asks for the stacks. ``None`` where the platform has none (Windows).
SIGNAL = getattr(signal, "SIGUSR1", None)
_INSTALLED = False


def install(stream=None) -> bool:
    """Register the dump once per process. True when a later ``kill -USR1`` will write the stacks."""
    global _INSTALLED
    if _INSTALLED:
        return True
    out = stream if stream is not None else sys.stderr
    try:
        out.fileno()
    except Exception:  # noqa: BLE001 - no real stream to write to from a signal handler
        return False
    try:
        faulthandler.enable(file=out, all_threads=True)
        if SIGNAL is None:
            return False
        fd = out.fileno()
        signal.signal(SIGNAL, lambda _signum, _frame: _write(fd))
    except Exception as exc:  # noqa: BLE001 - a diagnostic aid never stops the backend starting
        logger.debug(f"stack dump: not installed ({type(exc).__name__})")
        return False
    _INSTALLED = True
    return True


def stacks() -> str:
    """Every thread's Python stack in faulthandler's own layout (file, line and function names only), read under the
    interpreter lock: a frame cannot be freed while it is read."""
    names = {t.ident: t.name for t in threading.enumerate()}
    me = threading.get_ident()
    parts = []
    for ident, frame in sys._current_frames().items():
        head = "Current thread" if ident == me else "Thread"
        lines = [f"{head} 0x{ident:016x} [{names.get(ident, '?')}] (most recent call first):"]
        while frame is not None:
            code = frame.f_code
            lines.append(f'  File "{code.co_filename}", line {frame.f_lineno} in {code.co_name}')
            frame = frame.f_back
        parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n\n"


def _write(fd: int) -> None:
    """The signal's answer: straight to the descriptor, so a handler that lands mid-way through a log line never
    re-enters the stream's own buffer."""
    try:
        os.write(fd, stacks().encode("utf-8", errors="replace"))
    except Exception:  # noqa: BLE001 - a diagnostic aid never raises into whatever the main thread was doing
        pass


def uninstall() -> None:
    """For tests: leave the process as it was."""
    global _INSTALLED
    if SIGNAL is not None:
        try:
            signal.signal(SIGNAL, signal.SIG_DFL)
        except Exception:  # noqa: BLE001
            pass
    _INSTALLED = False

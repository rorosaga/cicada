"""Child processes that mean the same on macOS, Linux and Windows (G187).

Cicada starts children it must be able to stop whole (an agent session, a device job, the SVG renderer) and children
that must outlive the hook that started them (the capture hook's detached sender). On POSIX both are a new session:
the child leads a process group, and ``killpg`` stops the group. Windows has no sessions, no ``killpg`` and no
``SIGKILL``, and there ``os.kill(pid, 0)`` does not ask whether a process lives: it ENDS it, with exit code 0. This
module is the one place that knows the difference; ``test_osproc.py`` holds the lint that no other module calls
``os.kill``, ``os.killpg`` or ``os.getuid``, or passes ``start_new_session``.

* :func:`group`: the ``Popen`` arguments for a child that leads its own group. On Windows a new process group with no
  console window; a child started this way outlives its parent on both systems.
* :func:`kill_tree`: stop the child and everything it started. POSIX signals the group. Windows ends the tree by
  parent links (``taskkill /T /F``), so a grandchild whose parent already exited is missed there.
* :func:`alive` and :func:`identity`: whether a pid runs, and a string that is the same for the life of one process
  and differs for another that later gets its pid.
* :func:`mine`: whether a file's owner is this account, where the system can say.
* :func:`program`: a command's file as the system would start it. Windows adds the ``PATHEXT`` endings (``.exe``,
  ``.cmd``), so ``claude`` finds ``claude.cmd``.
* :func:`batch_refusal`: why a command line must not be started on Windows. A ``.cmd`` or ``.bat`` is run by
  ``cmd.exe``, which reads its arguments as text of its own language: a line break ends the command, ``%NAME%`` is
  replaced, and past a quote an ``&`` starts another program. Such a line is refused, never rewritten.

* :func:`for_the_person`: this thread's work is what a person is waiting on (macOS; elsewhere nothing changes).

Stdlib only: the hooks load this file by path (``hook_os``).
"""
from __future__ import annotations

import os
import shutil
import signal
import stat
import subprocess
import sys

WINDOWS = sys.platform == "win32"

if WINDOWS:
    import ctypes
    from ctypes import wintypes

    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _STILL_ACTIVE = 259
    _ERROR_ACCESS_DENIED = 5
    _CREATE_NEW_PROCESS_GROUP = 0x00000200
    _CREATE_NO_WINDOW = 0x08000000

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    _k32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD))
    _k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4


#: ``QOS_CLASS_USER_INTERACTIVE`` (``sys/qos.h``): work a person is waiting on.
_QOS_USER_INTERACTIVE = 0x21


def _raiser():
    if sys.platform != "darwin":
        return None
    import ctypes

    try:
        call = ctypes.CDLL(None).pthread_set_qos_class_self_np
    except (OSError, AttributeError):
        return None
    call.argtypes, call.restype = [ctypes.c_uint, ctypes.c_int], ctypes.c_int
    return call


_RAISE = _raiser()


def for_the_person() -> bool:
    """This thread's work is something the person is waiting on right now: on macOS the system then runs it before
    ordinary work (a build, a test run), which otherwise gets the same turn. A thread sets it for itself only, and a new
    thread never inherits it. For short work alone. Whether it was set; elsewhere nothing changes."""
    try:
        return _RAISE is not None and _RAISE(_QOS_USER_INTERACTIVE, 0) == 0
    except Exception:  # noqa: BLE001 - an ordinary turn is what every thread had
        return False


def group() -> dict:
    """``Popen`` keyword arguments: the child leads its own process group and holds no terminal of its parent's."""
    if WINDOWS:
        return {"creationflags": _CREATE_NEW_PROCESS_GROUP | _CREATE_NO_WINDOW}
    return {"start_new_session": True}


def kill_tree(pid: int, sig: int | None = None) -> None:
    """Stop the group ``pid`` leads (it was started with :func:`group`). ``sig`` is the POSIX signal, ``SIGKILL`` when
    not given; Windows has one way to stop a tree and ignores it. Raises ``ProcessLookupError`` when nothing runs
    under that pid, and ``PermissionError`` as the system does."""
    pid = int(pid)
    if pid <= 1:
        raise ProcessLookupError(pid)
    if not WINDOWS:
        os.killpg(pid, signal.SIGKILL if sig is None else sig)
        return
    # Asked before the kill, never after it: a process of the tree that ends while ``taskkill`` walks it makes
    # ``taskkill`` return an error though the tree is stopped, and the pid is gone then because of this call.
    if not alive(pid):
        raise ProcessLookupError(pid)
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                       creationflags=_CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return


def alive(pid: int) -> bool:
    """Whether a process runs under ``pid``. One that belongs to another account counts as running."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if not WINDOWS:
        try:
            os.kill(pid, 0)
        except PermissionError:
            return True
        except OSError:
            return False
        return True
    handle = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
    try:
        code = wintypes.DWORD()
        return bool(_k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == _STILL_ACTIVE
    finally:
        _k32.CloseHandle(handle)


def identity(pid: int) -> str:
    """What tells this process from a later one with the same pid; ``''`` when none runs or it cannot be read. POSIX:
    its command line (``ps``). Windows: its program's path and the moment it started."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return ""
    if not WINDOWS:
        try:
            return subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True,
                                  encoding="utf-8", timeout=5).stdout.strip()
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return ""
    if pid <= 0:
        return ""
    handle = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        code = wintypes.DWORD()
        if not _k32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != _STILL_ACTIVE:
            return ""
        size = wintypes.DWORD(32768)
        image = ctypes.create_unicode_buffer(size.value)
        if not _k32.QueryFullProcessImageNameW(handle, 0, image, ctypes.byref(size)):
            return ""
        times = [wintypes.FILETIME() for _ in range(4)]
        if not _k32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return ""
        started = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        return f"{started} {image.value}"
    finally:
        _k32.CloseHandle(handle)


def mine(st: os.stat_result) -> bool:
    """Whether the file ``st`` describes belongs to this account. Windows keeps no owner in ``st_uid`` (it is always
    0), so there the answer is yes: the file is under the person's own profile, which other accounts cannot open."""
    getuid = getattr(os, "getuid", None)
    return getuid is None or st.st_uid == getuid()


def others_can_read(st: os.stat_result) -> bool:
    """Whether the mode bits of the file ``st`` describes let another account in. Windows keeps no mode bits (every
    file reads 0o666 or 0o444), so there the answer is no: the file is under the person's own profile, whose ACL other
    accounts cannot open, as :func:`mine` says."""
    return os.name != "nt" and bool(st.st_mode & 0o077)


def uid() -> int:
    """This account's number, for a name that must differ per account; 0 on Windows, where a path under the person's
    own profile already does."""
    getuid = getattr(os, "getuid", None)
    return getuid() if getuid is not None else 0


#: Endings Windows tries, in order, for a command named without one.
_PATHEXT_DEFAULT = ".COM;.EXE;.BAT;.CMD"


def program(candidate: str, *, windows: bool | None = None, environ=None) -> str | None:
    """``candidate`` when it is a file this account may run; on Windows also ``candidate`` plus the first ``PATHEXT``
    ending that names a file. None when there is none."""
    windows = WINDOWS if windows is None else windows
    if not windows:
        return candidate if os.path.isfile(candidate) and os.access(candidate, os.X_OK) else None
    env = os.environ if environ is None else environ
    endings = [e for e in (env.get("PATHEXT") or _PATHEXT_DEFAULT).split(";") if e]
    if os.path.isfile(candidate) and os.path.splitext(candidate)[1].upper() in {e.upper() for e in endings}:
        return candidate
    for ending in endings:
        if os.path.isfile(candidate + ending.lower()):
            return candidate + ending.lower()
    return None


def batch_refusal(argv: list[str], *, windows: bool | None = None) -> str:
    """``''`` when ``argv`` can be started as written; else one sentence saying why not (Windows, a ``.cmd`` or
    ``.bat`` program, and an argument ``cmd.exe`` would not carry as written)."""
    windows = WINDOWS if windows is None else windows
    if not windows or not argv or os.path.splitext(str(argv[0]))[1].lower() not in (".cmd", ".bat"):
        return ""
    for arg in argv[1:]:
        text = str(arg)
        if any(c in text for c in "\r\n%") or ('"' in text and any(c in text for c in "&|<>^")):
            name = os.path.basename(str(argv[0]))
            return (f"{name} is a command script, and Windows cannot hand this request to a command script as it is "
                    "written (a line break, a percent sign, or a quote beside & | < > ^).")
    return ""


def quote(arg: str, *, windows: bool | None = None) -> str:
    """One argument spelled so the person's own shell reads it back unchanged, for a line shown to paste: POSIX shell
    quoting, or on Windows the C runtime's (double quotes around a space or a quote only; a backslash there is a
    path's separator, never an escape, so ``C:\\Users\\a\\x.exe`` is shown as it is)."""
    if WINDOWS if windows is None else windows:
        return subprocess.list2cmdline([str(arg)])
    import shlex
    return shlex.quote(str(arg))


def join(argv, *, windows: bool | None = None) -> str:
    """A command line to show, each argument :func:`quote`-d."""
    return " ".join(quote(a, windows=windows) for a in argv)


def rmtree(path) -> None:
    """Remove the folder ``path`` and everything in it, as ``shutil.rmtree(path, ignore_errors=True)`` does, read-only
    files included: Windows refuses to delete a read-only file (git's objects and packs are read-only), so a file that
    will not go is made writable and tried once more. What still will not go is left, as with ``ignore_errors``."""
    def _writable(func, p, exc) -> None:
        if os.name != "nt" or not isinstance(exc, PermissionError):
            return                                  # elsewhere a mode is the person's: never changed to delete
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass

    from api.services import private_store   # stdlib only; lazy, so a hook that loads this file loads no more

    with private_store.raw("removes a whole folder, never reads what a file says"):
        shutil.rmtree(path, onexc=_writable)

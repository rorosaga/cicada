"""G110 D2: hook-side, stdlib-only git identity observation. Never backend code.

Two fixed plumbing commands, one 100ms deadline, bounded output and no shell.
Hints keep only cwd hash/time; raw git paths travel once in the loopback body.

D2 amended (owner, 2026-10-29: "Yes, hashed only"): a third fixed read, ``git config --get remote.origin.url``,
inside the same deadline and bounds. The URL is normalised here (scheme, user, port, ``.git``, case, ssh vs https)
and only a hash salted per install leaves this function — the URL itself is never stored, logged, sent or shown.
A repository without an origin, or a read past the deadline, keeps the pair's observation without it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import selectors
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

if str(Path(__file__).parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).parent))
from hook_os import osfiles  # noqa: E402 — stdlib sibling: an open that follows no link, on every system (G187)

#: The whole observation's clock. Starting a program takes several times longer on Windows, so it gets more (G187).
TIMEOUT_S = 0.4 if sys.platform == "win32" else 0.1
OUTPUT_MAX = 4096
REAP_RESERVE_S = 0.02
COMMANDS = (("common_dir", "--git-common-dir"), ("repo_root", "--show-toplevel"))
REMOTE_ARGS = ("config", "--get", "remote.origin.url")
#: The per-install salt the remote's hash is keyed with: 32 random hex characters in the hook's home, 0600.
SALT_FILE = "remote-salt"
_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://(.*)$")
MAC_GIT = ("/Library/Developer/CommandLineTools/usr/bin/git",
           "/Applications/Xcode.app/Contents/Developer/usr/bin/git", "/opt/homebrew/bin/git", "/usr/local/bin/git")


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "surrogateescape")).hexdigest()[:16]


def _executable(environ) -> str | None:
    # /usr/bin/git can pop the developer-tools install dialog on macOS.
    if sys.platform == "darwin":
        bundled = environ.get("CICADA_BACKEND_DIR")
        candidates = MAC_GIT + ((os.path.join(bundled, "git/bin/git"),) if bundled and bundled.startswith("/") else ())
        return next((p for p in candidates if os.access(p, os.X_OK)), None)
    return shutil.which("git", path=environ.get("PATH", os.defpath))


def _environment(environ) -> dict:
    env = {k: environ[k] for k in ("PATH", "HOME", "TMPDIR", "SYSTEMROOT") if k in environ}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull, LC_ALL="C", LANG="C")
    return env


def _reap_later(proc) -> None:
    try:
        proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        pass


def _run(argv, cwd, env, deadline) -> bytes | None:
    """Read at most OUTPUT_MAX+1 bytes; kill/reap a failed or late child."""
    proc = None
    try:
        if time.monotonic() >= deadline - REAP_RESERVE_S:
            return None
        proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if sys.platform == "win32":
            # A pipe cannot be waited on with a selector there (G187): the whole answer, or nothing, by the same clock.
            out, _ = proc.communicate(timeout=max(0.001, deadline - REAP_RESERVE_S - time.monotonic()))
            return out if proc.returncode == 0 and len(out) <= OUTPUT_MAX else None
        chunks, size = [], 0
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while True:
                left = deadline - REAP_RESERVE_S - time.monotonic()
                if left <= 0 or not selector.select(left):
                    return None
                chunk = os.read(proc.stdout.fileno(), OUTPUT_MAX + 1 - size)
                if not chunk:
                    rc = proc.wait(timeout=max(0.001, deadline - time.monotonic()))
                    return b"".join(chunks) if rc == 0 else None
                chunks.append(chunk)
                size += len(chunk)
                if size > OUTPUT_MAX:
                    return None
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            # SIGKILL reaping stays in the reserved part of the pair's budget.
            try:
                proc.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                # Rare kernel-delayed SIGKILL: keep the hook bounded and reap when
                # the child becomes waitable. No workspace work runs on this thread.
                threading.Thread(target=_reap_later, args=(proc,), daemon=True).start()
            proc.stdout.close()


def _path(raw: bytes | None) -> str | None:
    if not isinstance(raw, bytes) or len(raw) > OUTPUT_MAX:
        return None
    try:
        value = raw.decode("utf-8").removesuffix("\n")
    except UnicodeDecodeError:
        return None
    if not os.path.isabs(value) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    # Git for Windows answers `C:/Users/...`; every other path Cicada holds there has the system's own slashes (G187).
    return os.path.normpath(value) if sys.platform == "win32" else value


def normalise_remote(raw: bytes | None) -> str | None:
    """One spelling per repository: ``git@host:Org/Repo.git``, ``ssh://git@host:22/org/repo`` and
    ``https://user@HOST/org/repo/`` all read ``host/org/repo``. ``None`` for anything that is not one URL line."""
    if not isinstance(raw, bytes) or len(raw) > OUTPUT_MAX:
        return None
    try:
        url = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        return None
    if not url or any(ord(c) < 32 or ord(c) == 127 for c in url):
        return None
    scheme = _SCHEME.match(url)
    if scheme:
        rest = scheme.group(2)
        if scheme.group(1).lower() == "file":
            host, path = "", rest
        else:
            authority, _, path = rest.partition("/")
            host = authority.rpartition("@")[2]
            host = host.partition("]")[0] + "]" if host.startswith("[") else host.partition(":")[0]
    elif not url.startswith("/") and ":" in url and "/" not in url.partition(":")[0]:
        authority, _, path = url.partition(":")   # scp-like: [user@]host:path
        host = authority.rpartition("@")[2]
    else:
        host, path = "", url                      # a local path
    path = re.sub(r"/+", "/", path).strip("/")
    path = path[:-4] if path.lower().endswith(".git") else path
    path = path.rstrip("/")
    return (host + "/" + path).lower() if path else None


def _salt(home: Path) -> str | None:
    """This install's salt, made once (0600, no symlink followed). ``None`` when it cannot be read or made: the
    remote is then left out, never hashed unsalted."""
    path = home / SALT_FILE
    for _ in range(2):
        try:
            fd = osfiles.open_nofollow(path, os.O_RDONLY)
            try:
                raw = os.read(fd, 65)
            finally:
                os.close(fd)
            value = raw.decode("ascii", "replace").strip()
            return value if re.fullmatch(r"[0-9a-f]{32}", value) else None
        except FileNotFoundError:
            try:
                home.mkdir(mode=0o700, parents=True, exist_ok=True)
                fd = osfiles.open_nofollow(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as fh:
                    fh.write(secrets.token_hex(16))
            except FileExistsError:
                continue   # another hook made it first: read theirs
            except OSError:
                return None
        except OSError:
            return None
    return None


def remote_hash(normalised: str, salt: str) -> str:
    return _hash(salt + "\0" + normalised)


def observe(cwd: str, *, home: Path, environ, run=None, clock=time.monotonic) -> dict:
    failed = {"cwd_hash": _hash(cwd), "observed_at": datetime.now(timezone.utc).isoformat()}
    executable = _executable(environ)
    if executable is None:
        return failed
    run = run or _run
    deadline = clock() + TIMEOUT_S
    values = {}
    for key, arg in COMMANDS:
        if clock() >= deadline:
            return failed
        raw = run([executable, "-c", "core.fsmonitor=false", "rev-parse", "--path-format=absolute", arg],
                  cwd, _environment(environ), deadline)
        value = _path(raw)
        if value is None or clock() > deadline:
            return failed
        values[key] = value
    scope = _hash(str(home.absolute()) + "\0" + socket.gethostname())
    observed = {**failed, **values, "scope_hash": scope}
    if clock() < deadline:
        remote = normalise_remote(run([executable, "-c", "core.fsmonitor=false", *REMOTE_ARGS],
                                      cwd, _environment(environ), deadline))
        salt = _salt(home) if remote and clock() <= deadline else None
        if salt:
            observed["remote_hash"] = remote_hash(remote, salt)
    return observed


def _hint_path(home: Path, harness: str, session_id: str) -> Path:
    return home / "continuity-hook-hints" / (_hash(harness + ":" + session_id) + ".json")


#: Whether a file can be named by its folder's open descriptor, so a folder swapped for a link mid-way changes nothing.
#: Windows cannot (G187): there the folder is checked not to be a link and its files are named by path.
_BY_DESCRIPTOR = os.open in os.supports_dir_fd and hasattr(os, "O_DIRECTORY")


def _open_in(directory, name: str, flags: int, mode: int = 0o600) -> int:
    if isinstance(directory, int):
        return os.open(name, flags | osfiles.NOFOLLOW | osfiles.NONBLOCK, mode, dir_fd=directory)
    return osfiles.open_nofollow(os.path.join(directory, name), flags, mode)


def _close_dir(directory) -> None:
    if isinstance(directory, int):
        os.close(directory)


def _hint_dir(home, environ, *, create=False) -> int | str | None:
    """No symlinked cache directory; refuse homes inside configured memory roots. The folder's descriptor, or on
    Windows its path."""
    directory = home / "continuity-hook-hints"
    real = os.path.realpath(directory)
    for key in ("CICADA_MEMORY_PATH", "CICADA_MEMORY_ROOT"):
        if environ.get(key):
            bank = os.path.realpath(environ[key])
            if real == bank or real.startswith(bank.rstrip(os.sep) + os.sep):
                return None
    try:
        if create:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if _BY_DESCRIPTOR:
            return os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK)
        return str(directory) if directory.is_dir() and not osfiles.is_link(directory) else None
    except OSError:
        return None


def _hint(home, harness, session_id, environ) -> dict:
    directory = _hint_dir(home, environ)
    if directory is None:
        return {}
    try:
        fd = _open_in(directory, _hint_path(home, harness, session_id).name, os.O_RDONLY)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return {}
            raw = os.read(fd, 1025)
        finally:
            os.close(fd)
        doc = json.loads(raw) if len(raw) <= 1024 else {}
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}
    finally:
        _close_dir(directory)


def observe_if_needed(cwd, *, home, environ, harness, session_id, startup=False) -> dict | None:
    if not isinstance(cwd, str) or not os.path.isabs(cwd) or len(cwd) > OUTPUT_MAX:
        return None
    if not startup and _hint(home, harness, session_id, environ).get("cwd_hash") == _hash(cwd):
        return None
    return observe(cwd, home=home, environ=environ)


def remember(home, harness, session_id, observation, *, environ=None) -> None:
    if not isinstance(observation, dict):
        return
    directory = _hint_dir(home, os.environ if environ is None else environ, create=True)
    if directory is None:
        return
    target = _hint_path(home, harness, session_id).name
    tmp = "." + target + "." + secrets.token_hex(4)
    try:
        fd = _open_in(directory, tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        with os.fdopen(fd, "w") as fh:
            json.dump({k: observation[k] for k in ("cwd_hash", "observed_at")}, fh)
        if isinstance(directory, int):
            os.replace(tmp, target, src_dir_fd=directory, dst_dir_fd=directory)
        else:
            os.replace(os.path.join(directory, tmp), os.path.join(directory, target))
    except (OSError, KeyError):
        pass
    finally:
        try:
            if isinstance(directory, int):
                os.unlink(tmp, dir_fd=directory)
            else:
                os.unlink(os.path.join(directory, tmp))
        except OSError:
            pass
        _close_dir(directory)

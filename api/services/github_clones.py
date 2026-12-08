"""Clones of the person's GitHub repositories, in one folder Cicada keeps (G252 slice 2).

An agent asks ``cicada_github(op="clone", repo=…)`` and gets a path it can read and work in. The clone is Cicada's, in
``$CICADA_HOME/repos/<owner>__<name>`` (outside every bank and git's reach of any bank), on the memory's home, where the
token is; on another computer the call is refused in words (the token never leaves the home, G252's constraint).

**How git is run.** ``git clone --depth 1 --single-branch --no-recurse-submodules`` over ``https://github.com/<o>/<r>.git``
only, never a shell, never a fragment from the caller (``owner/name`` and the ref are validated by ``github_access``).
The environment is the scrubbed one every Cicada spawn gets, with nothing of the person's git setup (no global or system
config, so no credential helper, no alias, no ``url.insteadOf``), no prompt, no LFS download, hooks pointed at nothing,
only the ``https`` protocol allowed, no redirect followed. **The token is never in an argument or in the clone's
``.git/config``**: it rides one environment-only config entry (``GIT_CONFIG_COUNT``, an ``http.extraHeader`` scoped to
``https://github.com/``), which ends with the process. A clone made without a connection reads a public repository
anonymously.

**Size and cleanup.** Before a byte is fetched, the repository's own record says its size; over :data:`CLONE_CAP_MB` it
is refused. After the clone, the folder is measured; over the cap it is removed and refused. Each clone keeps a
``.git/cicada-clone.json`` (so the working tree's status never shows it) (when it was made, last used, the commit); every clone call first removes the
clones not used for :data:`IDLE_DAYS` days and then the least recently used until the folder is under
:data:`TOTAL_CAP_MB`. Nothing else in the folder is touched; a folder without that marker is left alone.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

CLONE_CAP_MB = 500
TOTAL_CAP_MB = 3000
IDLE_DAYS = 14
GIT_TIMEOUT_S = 180
MARKER = ".git/cicada-clone.json"
FOLDER = "repos"
#: Where a clone is fetched from, and the one protocol git may use. Tests point both at a local repository.
CLONE_BASE = "https://github.com/"
PROTOCOLS = "https"


class CloneError(Exception):
    def __init__(self, words: str, outcome: str):
        super().__init__(words)
        self.words = words
        self.outcome = outcome


@dataclass
class Clone:
    path: Path
    commit: str
    ref: str
    fresh: bool
    size_bytes: int


def root() -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home() / FOLDER


def folder(full_name: str) -> Path:
    owner, name = full_name.split("/", 1)
    return root() / f"{owner.lower()}__{name.lower()}"


def git_env(token: str = "") -> dict[str, str]:
    """The scrubbed spawn environment, cut off from the person's git setup; the token only as an env-scoped header."""
    from api.services.connections import base

    env = base.scrubbed_env("git")
    for key in list(env):
        if key.startswith(("GIT_", "GH_", "GITHUB_")) or key in ("SSH_AUTH_SOCK", "SSH_ASKPASS"):
            env.pop(key)
    for key in ("CICADA_HOME", "CICADA_MEMORY_PATH", "MEMORY_PATH", "CICADA_API_TOKEN", "CICADA_TOKEN"):
        env.pop(key, None)
    env.update({
        "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/usr/bin/false", "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_PROTOCOL_FROM_USER": "0",
        "GIT_ALLOW_PROTOCOL": PROTOCOLS, "LC_ALL": "C",
    })
    pairs = [("core.hooksPath", os.devnull), ("http.followRedirects", "false"), ("submodule.recurse", "false")]
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        pairs.append(("http.https://github.com/.extraheader", f"AUTHORIZATION: basic {basic}"))
    env["GIT_CONFIG_COUNT"] = str(len(pairs))
    for i, (key, value) in enumerate(pairs):
        env[f"GIT_CONFIG_KEY_{i}"] = key
        env[f"GIT_CONFIG_VALUE_{i}"] = value
    return env


def _git(args: list[str], *, cwd: Path | None, token: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], cwd=cwd, env=git_env(token), capture_output=True, text=True, encoding="utf-8",
                              timeout=GIT_TIMEOUT_S, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise CloneError(f"The clone took longer than {GIT_TIMEOUT_S // 60} minutes and was stopped.", "timeout") \
            from None
    except FileNotFoundError:
        raise CloneError("git is not installed on this computer.", "failed") from None


def _refusal(proc: subprocess.CompletedProcess) -> CloneError:
    err = (proc.stderr or "").lower()
    if "not found" in err or "could not read username" in err or "authentication failed" in err or "403" in err:
        return CloneError("GitHub has no such repository that Cicada can see. A private repository is visible only when "
                          "the person connected GitHub and installed Cicada's app on it (Sources → GitHub).",
                          "not_found")
    if "remote branch" in err and "not found" in err:
        return CloneError("That ref is not a branch or tag of the repository.", "bad_request")
    return CloneError("git could not clone the repository. Try again in a moment.", "failed")


def size_of(path: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                continue
    return total


def _marker(path: Path) -> dict:
    try:
        data = json.loads((path / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_marker(path: Path, data: dict) -> None:
    (path / MARKER).write_text(json.dumps(data), encoding="utf-8")


def exists(full_name: str) -> bool:
    """Whether Cicada already keeps a clone of ``full_name`` (its marker is there)."""
    return bool(_marker(folder(full_name)))


def clones() -> list[dict]:
    """Every clone Cicada made (a folder with its marker), with its size; most recently used first."""
    base = root()
    if not base.is_dir():
        return []
    rows = []
    for child in base.iterdir():
        if child.is_symlink() or not child.is_dir():
            continue
        data = _marker(child)
        if not data.get("repo"):
            continue
        rows.append({**data, "path": str(child), "size_bytes": size_of(child)})
    rows.sort(key=lambda r: float(r.get("used") or 0), reverse=True)
    return rows


def remove(path: str | Path) -> bool:
    """Remove one clone Cicada made: a folder directly in :func:`root` that carries the marker. Anything else: False."""
    p = Path(path)
    if p.is_symlink() or p.parent != root() or not (p / MARKER).is_file():
        return False
    shutil.rmtree(p, ignore_errors=True)
    # G252 slice 3: a test's downloads are cached per repository; the cache goes with its clone.
    from api.services import device_jobs

    cache = device_jobs.jobs_root() / "cache" / p.name
    if not cache.is_symlink():
        shutil.rmtree(cache, ignore_errors=True)
    return True


def tidy(*, now: float | None = None, keep: Path | None = None) -> list[str]:
    """Remove clones idle past :data:`IDLE_DAYS`, then the least recently used until under :data:`TOTAL_CAP_MB`."""
    now = time.time() if now is None else now
    removed = []
    rows = clones()
    for r in list(rows):
        if Path(r["path"]) != keep and now - float(r.get("used") or 0) > IDLE_DAYS * 86400:
            if remove(r["path"]):
                removed.append(r["repo"])
                rows.remove(r)
    total = sum(r["size_bytes"] for r in rows)
    for r in reversed(rows):                      # least recently used first
        if total <= TOTAL_CAP_MB * 1024 * 1024:
            break
        if Path(r["path"]) != keep and remove(r["path"]):
            removed.append(r["repo"])
            total -= r["size_bytes"]
    return removed


def clone(full_name: str, *, ref: str | None, token: str, reported_kb: int | None) -> Clone:
    """Make or refresh the clone of ``full_name`` at ``ref`` (its default branch when None). Raises :class:`CloneError`."""
    if reported_kb is not None and reported_kb > CLONE_CAP_MB * 1024:
        raise CloneError(f"The repository is {reported_kb // 1024:,} MB on GitHub, over the {CLONE_CAP_MB} MB Cicada "
                         "clones.", "too_large")
    base = root()
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder(full_name)
    tidy(keep=target)
    url = f"{CLONE_BASE}{full_name}.git"
    if target.is_symlink():
        raise CloneError("A folder Cicada did not make is in the way of this clone.", "failed")
    fresh = not _marker(target)
    if fresh:
        if target.exists():
            if any(target.iterdir()):
                raise CloneError("A folder Cicada did not make is in the way of this clone.", "failed")
            target.rmdir()
        work = base / f".{target.name}.{os.getpid()}.tmp"
        shutil.rmtree(work, ignore_errors=True)
        args = ["clone", "--depth", "1", "--single-branch", "--no-recurse-submodules", "--no-tags"]
        if ref:
            args += ["--branch", ref]
        proc = _git([*args, "--", url, str(work)], cwd=base, token=token)
        if proc.returncode != 0:
            shutil.rmtree(work, ignore_errors=True)
            raise _refusal(proc)
        os.replace(work, target)
        _write_marker(target, {"repo": full_name, "made": time.time(), "used": time.time()})
    else:
        proc = _git(["fetch", "--depth", "1", "--no-tags", "--no-recurse-submodules", "origin", ref or "HEAD"],
                    cwd=target, token=token)
        if proc.returncode != 0:
            raise _refusal(proc)
        proc = _git(["checkout", "--quiet", "--force", "--detach", "FETCH_HEAD"], cwd=target, token="")
        if proc.returncode != 0:
            raise _refusal(proc)
    size = size_of(target)
    if size > CLONE_CAP_MB * 1024 * 1024:
        remove(target)
        raise CloneError(f"The clone came to {size // (1024 * 1024):,} MB, over the {CLONE_CAP_MB} MB Cicada keeps; it "
                         "was removed.", "too_large")
    head = _git(["rev-parse", "HEAD"], cwd=target, token="")
    commit = (head.stdout or "").strip()[:40]
    data = {**_marker(target), "repo": full_name, "ref": ref or "", "commit": commit, "used": time.time()}
    _write_marker(target, data)
    logger.info("github clone {} ({} bytes)", "made" if fresh else "refreshed", size)
    return Clone(target, commit, ref or "", fresh, size)

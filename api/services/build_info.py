"""What Cicada this machine runs: its version, the commit its code was started from, and when its updater last worked.

The Sleep page's Devices row compares every machine's build with the main machine's, so "update needed" is a fact
about code, never a guess from a name. Read once per process (the code a backend runs does not change under it):

* ``version`` — ``VERSION`` (``api.version``), the same string ``/healthz`` reports.
* ``commit`` / ``committedAt`` — a checkout only (a developer or ``dev`` install): ``HEAD`` of Cicada's OWN code folder
  and its commit time, read with one bounded ``git log`` on that folder, never on a bank or a repository the person
  declared. A release bundle has no ``.git``: both are None and builds compare by version alone.
* ``updater`` — a dev install's auto-updater (``scripts/dev/auto-update.sh``): ``updatedAt`` is when its installed
  stamp last moved (an update finished), ``checkedAt`` when its log last moved (it ran). Read fresh each call, from
  file times only, so an updater stuck on a fetch shows as a ``checkedAt`` that stops moving.
"""
from __future__ import annotations

import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from api.version import __version__

CODE_ROOT = Path(__file__).resolve().parent.parent.parent
GIT_TIMEOUT_S = 3.0
_SHA = re.compile(r"^[0-9a-f]{40}$")
_CACHE: list = []


def _iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _commit(root: Path = CODE_ROOT) -> tuple[str | None, str | None]:
    if not (root / ".git").exists():
        return None, None
    try:
        out = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%H %ct"], capture_output=True,
                             text=True, encoding="utf-8", timeout=GIT_TIMEOUT_S, check=False).stdout.strip()
        sha, _, ct = out.partition(" ")
        if _SHA.match(sha) and ct.isdigit():
            return sha, _iso(float(ct))
    except (OSError, subprocess.SubprocessError):
        pass
    return None, None


def own(*, root: Path = CODE_ROOT) -> dict:
    """``{version, commit, committedAt}`` of the code this process started from (cached for the process)."""
    if root != CODE_ROOT:
        sha, at = _commit(root)
        return {"version": __version__, "commit": sha, "committedAt": at}
    if not _CACHE:
        sha, at = _commit(root)
        _CACHE.append({"version": __version__, "commit": sha, "committedAt": at})
    return dict(_CACHE[0])


def updater(*, root: Path = CODE_ROOT) -> dict | None:
    """A dev install's updater: ``{updatedAt, checkedAt}`` from file times, or None when this install has none."""
    logs = root / "logs"
    stamp, log = logs / ".auto-update-installed", logs / "auto-update.log"
    times = {}
    for key, path in (("updatedAt", stamp), ("checkedAt", log)):
        try:
            times[key] = _iso(path.stat().st_mtime)
        except OSError:
            times[key] = None
    return times if any(times.values()) else None


DEV_UPDATER_LABEL = "com.cicada.dev-autoupdate"           # macOS launchd (scripts/dev/install-auto-update.sh)
DEV_UPDATER_UNIT = "cicada-dev-autoupdate.service"         # Linux systemd user unit, same script
RUN_TIMEOUT_S = 5.0


def _dev_updater_installed(root: Path = CODE_ROOT, home: Path | None = None) -> str | None:
    """``launchd`` / ``systemd`` when this checkout's own dev updater is installed, else None. File checks only."""
    if not (root / "scripts" / "dev" / "auto-update.sh").is_file():
        return None
    home = home or Path.home()
    if (home / "Library" / "LaunchAgents" / f"{DEV_UPDATER_LABEL}.plist").is_file():
        return "launchd"
    if (home / ".config" / "systemd" / "user" / DEV_UPDATER_UNIT).is_file():
        return "systemd"
    return None


def report(*, root: Path = CODE_ROOT) -> dict:
    """What a device sends its main machine about itself: its build, its updater when it has one, and ``updatable``
    — whether a request from the main machine can start that updater now (a dev or server install's own updater)."""
    out = own(root=root)
    up = updater(root=root)
    if up is not None:
        out["updater"] = up
    out["updatable"] = _dev_updater_installed(root) is not None
    return out


def run_updater(*, root: Path = CODE_ROOT) -> bool:
    """Start this install's OWN updater now, the one that already runs every few minutes unattended: a fixed argv,
    nothing from the request. ``-k`` / ``restart`` end a run that hung (a fetch that never returned) before starting
    a fresh one; the updater moves its stamp only after a finished update, so a cut run is retried, never half-kept.
    False when there is no such updater or it could not be started."""
    from api.services import osproc

    kind = _dev_updater_installed(root)
    if kind == "launchd":
        argv = ["launchctl", "kickstart", "-k", f"gui/{osproc.uid()}/{DEV_UPDATER_LABEL}"]
    elif kind == "systemd":
        argv = ["systemctl", "--user", "restart", "--no-block", DEV_UPDATER_UNIT]
    else:
        return False
    try:
        return subprocess.run(argv, capture_output=True, timeout=RUN_TIMEOUT_S, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def reset_cache() -> None:
    _CACHE.clear()

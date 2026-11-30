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
                             text=True, timeout=GIT_TIMEOUT_S, check=False).stdout.strip()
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


def report(*, root: Path = CODE_ROOT) -> dict:
    """What a device sends its main machine about itself: its build and, when it has one, its updater."""
    out = own(root=root)
    up = updater(root=root)
    if up is not None:
        out["updater"] = up
    return out


def reset_cache() -> None:
    _CACHE.clear()

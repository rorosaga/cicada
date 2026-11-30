"""What Cicada each device runs, as the device said it (2026-11-30, the Sleep page's Devices row).

A computer that keeps a copy says it in every ``POST /sync/devices/me`` (``build``, beside ``unsent``); any device —
a phone too — may say it with ``POST /devices/me/report``. The main machine keeps the last thing each device said in
``$CICADA_HOME/sync/device_builds.json`` (0600), ``{device id: {version, commit, committedAt, updater, at}}``: versions,
commit ids and times only, never a path or a name. Outside every bank and git; a device that never said anything has
no row (``GET /devices/status`` serves ``build: null`` and ``update: "unknown"``).

:func:`compare` is the ONE rule behind "update needed": a lower version is behind; the same version on two checkouts
is told apart by commit time (a ``dev`` install moves without a version bump); a release bundle (no commit) compares
by version alone. A device AHEAD of the main machine is said so too — that is the main machine's updater that stalled.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

FILE = "device_builds.json"
_LOCK = threading.Lock()
_SEMVER = re.compile(r"^(\d{1,6})\.(\d{1,6})\.(\d{1,6})(?:[-+][0-9A-Za-z.-]{1,64})?$")
_SHA = re.compile(r"^[0-9a-f]{7,40}$")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$")
#: ``current`` same code; ``behind`` older than the main machine (update needed); ``ahead`` newer than the main
#: machine; ``unknown`` the device never said, or what it said cannot be compared.
STATES = ("current", "behind", "ahead", "unknown")


def _path() -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home() / "sync" / FILE


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _iso_or_none(value) -> str | None:
    return value if isinstance(value, str) and _ISO.match(value) else None


def clean(build) -> dict | None:
    """The build's fields in their only shapes, or None when ``build`` carries no readable version."""
    if not isinstance(build, dict):
        return None
    version = build.get("version")
    if not isinstance(version, str) or not _SEMVER.match(version):
        return None
    commit = build.get("commit")
    out = {"version": version, "commit": commit if isinstance(commit, str) and _SHA.match(commit) else None,
           "committedAt": _iso_or_none(build.get("committedAt"))}
    if build.get("updatable") is True:
        out["updatable"] = True
    up = build.get("updater")
    if isinstance(up, dict):
        cleaned = {k: _iso_or_none(up.get(k)) for k in ("updatedAt", "checkedAt")}
        if any(cleaned.values()):
            out["updater"] = cleaned
    return out


def record(device_id: str, build, *, now: float | None = None) -> bool:
    """Keep what ``device_id`` says it runs. False when the shape is wrong (nothing stored); the same build writes
    nothing."""
    cleaned = clean(build)
    if cleaned is None or not device_id:
        return False
    path = _path()
    with _LOCK:
        data = _read(path)
        row = data.get(device_id)
        if isinstance(row, dict) and {k: v for k, v in row.items() if k != "at"} == cleaned:
            return True
        data[device_id] = {**cleaned, "at": now or time.time()}
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    return True


def builds() -> dict[str, dict]:
    """``{device id: build}`` for every device that has said what it runs (``at`` dropped)."""
    out = {}
    for device_id, row in _read(_path()).items():
        cleaned = clean(row)
        if cleaned is not None:
            out[device_id] = cleaned
    return out


def _semver(version: str) -> tuple[int, int, int] | None:
    m = _SEMVER.match(version or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def compare(device: dict | None, main: dict | None) -> str:
    """Where ``device``'s build stands against the main machine's (:data:`STATES`)."""
    if not device or not main:
        return "unknown"
    a, b = _semver(device.get("version", "")), _semver(main.get("version", ""))
    if a is None or b is None:
        return "unknown"
    if a != b:
        return "behind" if a < b else "ahead"
    if not device.get("commit") or not main.get("commit"):
        return "current"   # a release bundle, or a checkout beside one: the version is all there is
    if device["commit"][:12] == main["commit"][:12]:
        return "current"
    da, ma = device.get("committedAt"), main.get("committedAt")
    if not da or not ma:
        return "unknown"
    from datetime import datetime

    def _t(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00"))

    try:
        return "behind" if _t(da) < _t(ma) else "ahead" if _t(da) > _t(ma) else "unknown"
    except ValueError:
        return "unknown"


def wire(build: dict | None) -> dict | None:
    """A build as ``GET /devices/status`` serves it: the commit shortened to 12 characters."""
    if not build:
        return None
    out = {"version": build.get("version"), "commit": (build.get("commit") or "")[:12] or None,
           "committedAt": build.get("committedAt")}
    if build.get("updater"):
        out["updater"] = build["updater"]
    out["updatable"] = bool(build.get("updatable"))
    return out


# --- the one-press Update ----------------------------------------------------------------------------------------------
# The main machine never reaches into a device: the person's press is kept here as a time, the device reads it in the
# answer to its next `POST /sync/devices/me` and starts its own updater (`build_info.run_updater`). A request ends
# when the device reports the main machine's build, or after REQUEST_TTL_S.

REQUESTS_FILE = "device_update_requests.json"
REQUEST_TTL_S = 3600.0


def _requests_path() -> Path:
    return _path().with_name(REQUESTS_FILE)


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def request_update(device_id: str, *, now: float | None = None) -> float:
    """Keep the person's press for ``device_id``; returns the request's time."""
    at = now or time.time()
    path = _requests_path()
    with _LOCK:
        data = _read(path)
        data[device_id] = at
        _write(path, data)
    return at


def pending_update(device_id: str, *, now: float | None = None) -> float | None:
    """The time of ``device_id``'s open request, or None (none, or older than :data:`REQUEST_TTL_S`)."""
    at = _read(_requests_path()).get(device_id)
    if not isinstance(at, (int, float)) or (now or time.time()) - at > REQUEST_TTL_S:
        return None
    return float(at)


def end_update(device_id: str) -> None:
    path = _requests_path()
    with _LOCK:
        data = _read(path)
        if data.pop(device_id, None) is not None:
            _write(path, data)

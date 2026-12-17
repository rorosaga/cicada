"""A machine's link as it is now: connected, reconnecting or offline (G212, owner 2026-11-30: "like herdr's sidebar,
saga-01 ◐ reconnecting", in real time, not at the next check-in).

**Heard, in memory.** Every request a device makes to this server (HTTP with its token, a frame the relay carried, a
request through the home-network door) calls :func:`heard`. A copy asks its home every ``replica.POLL_S`` (10 s),
so a copy that stays quiet for :data:`LIVE_WITHIN_S` has missed two asks. The times live in this process only, never
on disk: ``agent_seen`` keeps the durable, throttled "last seen", and right after a restart, before a device is heard
again, its state comes from that.

**One rule** (:func:`link_state`), read by ``GET /devices/status`` for each row's ``linkState``:

* ``connected`` — heard within :data:`LIVE_WITHIN_S`; a machine that keeps no copy has no poll, so its older rule
  (``device_status.is_connected``) stands;
* ``reconnecting`` — a copy heard by this process, quiet for more than :data:`LIVE_WITHIN_S` but within
  ``device_status.COPY_ONLINE_WITHIN_S``: it was here and has stopped asking;
* ``offline`` — past that, or a removed device; the app adds "last seen …";
* ``idle`` — a phone (``kind == "capture"``) that is not connected: it only speaks when it sends, so it is never
  "offline".

**Pushed:** :func:`signature` is what ``/sync/events`` compares each tick; when it changes the stream sends a
``devices`` event and the app reads ``/devices/status`` again. It is built from the heard times and the relay link
alone, so a tick costs no file read.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

#: Two missed asks of a copy (``replica.POLL_S`` = 10 s), plus a little for a slow route.
LIVE_WITHIN_S = 25.0
STATES = ("connected", "reconnecting", "offline", "idle")

_lock = threading.Lock()
_heard: dict[str, float] = {}


def heard(device_id: str | None) -> None:
    """A request from ``device_id`` reached this server just now. Never raises."""
    if not device_id:
        return
    with _lock:
        _heard[str(device_id)[:64]] = time.time()


def heard_at(device_id: str | None) -> datetime | None:
    with _lock:
        t = _heard.get(str(device_id)) if device_id else None
    return datetime.fromtimestamp(t, tz=timezone.utc) if t else None


def reset() -> None:
    """Tests: forget every device heard."""
    with _lock:
        _heard.clear()


def link_state(*, active: bool, kind: str | None, keeps_copy: bool, heard: datetime | None,
               last: datetime | None, now: datetime) -> str:
    """THE rule for a device row's ``linkState`` (see the module docstring). ``heard`` is :func:`heard_at`;
    ``last`` the durable last-seen (which may already include ``heard``)."""
    from api.services.device_status import COPY_ONLINE_WITHIN_S, is_connected

    if not active:
        return "offline"
    if kind == "capture":
        return "connected" if is_connected(last, False, now) else "idle"
    if heard is not None and (now - heard).total_seconds() <= LIVE_WITHIN_S:
        return "connected"
    if not keeps_copy:
        return "connected" if is_connected(last, False, now) else "offline"
    if last is not None and (now - last).total_seconds() <= COPY_ONLINE_WITHIN_S:
        # Heard by this process and quiet since: it has stopped asking. Not heard since this process started: the
        # durable sighting is all there is, and it says it was here.
        return "reconnecting" if heard is not None else "connected"
    return "offline"


_relay: list = [None]


def relay_link(link) -> None:
    """``sync_relay_link`` hands its running link here when it starts, and ``None`` when it stops: nothing outside the
    relay side imports it (``test_sync_relay_isolation``)."""
    _relay[0] = link


def relay_state() -> str | None:
    """This server's own link to the relay: ``None`` when no relay link runs, else ``connected`` or
    ``reconnecting``."""
    link = _relay[0]
    if link is None:
        return None
    try:
        if not link.running():
            return None
        return "connected" if link.connected.is_set() else "reconnecting"
    except Exception:  # noqa: BLE001
        return None


def _bucket(age: float) -> str:
    from api.services.device_status import COPY_ONLINE_WITHIN_S

    if age <= LIVE_WITHIN_S:
        return "live"
    return "quiet" if age <= COPY_ONLINE_WITHIN_S else "gone"


def signature(now: float | None = None) -> str:
    """What changes when any row's ``linkState`` could: each heard device's bucket (live, quiet, gone) and this
    server's relay link. Cheap: memory only."""
    now = time.time() if now is None else now
    with _lock:
        items = sorted((d, _bucket(now - t)) for d, t in _heard.items())
    return "|".join(f"{d}:{b}" for d, b in items) + f"|relay:{relay_state()}"

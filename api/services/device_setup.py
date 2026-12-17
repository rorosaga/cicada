"""What is set up on each computer, for its Devices detail (G212, owner 2026-11-30: "a settings panel for each machine
showing what is connected or installed there ... each with its state and a way to fix it").

**Each computer says it of itself.** :func:`own` builds this machine's list from the probes its own Settings already
use — the engine connections (``connections.registry``: the plan sign-ins, a key's card), the agents installed here
(``agent_wiring.probe``: hooks and recall) and GitHub (``connectors.github``) — and a copy sends it with its
announcement (``POST /sync/devices/me``, ``setup``). The home keeps the latest per device
(``$CICADA_HOME/sync/device_setup.json``, 0600) and ``GET /devices/status`` serves it as each row's ``setup``.

**What an item holds — ids, enums and fixed words only:** ``{id, kind, label, state, fix}``. Never an account name,
an email, a key, a path or a plan's usage. ``label`` is the connection's or agent's own product name (the person's
own setup, shown to them). States (:data:`STATES`): ``ok``, ``not_connected``, ``missing`` (the tool is not
installed), ``needs_fix`` (set up, but broken or stale), ``through_main`` (another computer's GitHub: by design its
jobs run with no token of their own, G252). ``fix`` is one of:

* ``{"kind": "check_again"}`` — the device probes again at once (pressed on the main machine,
  ``POST /devices/setup/check``, carried out by the device on its next ask, the same shape as Update);
* ``{"kind": "command", "command": ...}`` — a fixed command to run on that computer (``cicada setup`` for an agent,
  the sign-in's own command), shown with a copy button: a sign-in is never done for the person;
* ``{"kind": "open", "target": ...}`` — on the main machine, the Settings pane that already fixes it.

**Cost:** the probes run a few CLIs (about two seconds), so :func:`own` answers from a cache at most
:data:`REFRESH_S` old and refreshes in a background thread; a press of Check again refreshes at once.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import threading
import time
from pathlib import Path

from api.services.auth import cicada_home

FILE = "device_setup.json"
REFRESH_S = 600.0
STATES = ("ok", "not_connected", "missing", "needs_fix", "through_main")
KINDS = ("engine", "agent", "integration")
FIX_KINDS = ("check_again", "command", "open")
#: How long a press of Check again waits for the device (it asks every 10 s; an hour covers a sleeping laptop).
CHECK_TTL_S = 3600.0
MAX_ITEMS = 40
_COMMAND_MAX = 120

_lock = threading.Lock()
_cache: dict = {"items": None, "at": 0.0, "wall": 0.0, "running": False}


# --- this machine ----------------------------------------------------------------------------------------------------

def _engine_items(statuses) -> list[dict]:
    """A plan sign-in is always listed (installed or not: it is what the person asked to see); a key's card only
    when a key is there (keys get their own rows, ``device_keys``)."""
    out = []
    for s in statuses:
        kind = getattr(s.kind, "value", s.kind)
        if kind == "subscription":
            if not s.available and s.id != "claude-plan":
                continue
        elif not s.connected:
            continue
        if s.connected:
            state, fix = "ok", None
        elif not s.available:
            state = "missing"
            fix = {"kind": "command", "command": s.next_command} if s.next_command else None
        else:
            state = "not_connected"
            login = s.login
            command = getattr(login, "command", None) if login else None
            fix = {"kind": "command", "command": command} if command else {"kind": "check_again"}
        out.append({"id": f"engine:{s.id}", "kind": "engine", "label": s.label, "state": state, "fix": fix})
    return out


def _agent_items(rows: list[dict]) -> list[dict]:
    """An agent installed on this computer: ``ok`` when it reaches Cicada and saves, ``needs_fix`` when its hooks are
    stale or unreadable, ``not_connected`` when it does not reach Cicada. One that is not installed is not listed."""
    from api.services import agent_catalog

    out = []
    for r in rows:
        if not r.get("installed"):
            continue
        autosave = r.get("autosave", "n/a")
        recall = r.get("recall", "off")
        if autosave in ("stale", "invalid") or r.get("autorecall") in ("stale", "invalid"):
            state = "needs_fix"
        elif recall == "on" and autosave in ("on", "n/a"):
            state = "ok"
        elif recall == "unknown":
            continue          # a probe that timed out says nothing either way
        else:
            state = "not_connected"
        way = agent_catalog.way(r["id"])
        label = getattr(way, "label", None) or r["id"]
        fix = None if state == "ok" else {"kind": "command", "command": "cicada setup"}
        out.append({"id": f"agent:{r['id']}", "kind": "agent", "label": label, "state": state, "fix": fix})
    return out


def _github_item(is_main: bool) -> dict:
    if not is_main:
        return {"id": "integration:github", "kind": "integration", "label": "GitHub", "state": "through_main",
                "fix": None}
    try:
        from api.services.connectors import github, github_auth

        if github_auth.needs_reconnect():
            state = "needs_fix"
        else:
            state = "ok" if github.is_connected() else "not_connected"
    except Exception:  # noqa: BLE001 — an unreadable connection says nothing
        state = "not_connected"
    fix = None if state == "ok" else {"kind": "open", "target": "settings.github"}
    return {"id": "integration:github", "kind": "integration", "label": "GitHub", "state": state, "fix": fix}


async def collect(settings, *, is_main: bool) -> list[dict]:
    """This computer's list, probed now. Each source that fails is left out, never guessed."""
    from api.services import agent_wiring
    from api.services.connections.registry import Registry

    items: list[dict] = []
    try:
        items += _engine_items(await Registry(settings).statuses(fresh=True))
    except Exception:  # noqa: BLE001
        pass
    try:
        wiring = await agent_wiring.probe(home=Path.home(), memory_root=settings.memory_root)
        items += _agent_items(wiring.get("agents") or [])
    except Exception:  # noqa: BLE001
        pass
    items.append(_github_item(is_main))
    return clean(items) or []


def _is_main(settings) -> bool:
    try:
        from api.services import runtime_layout

        return not runtime_layout.is_replica()
    except Exception:  # noqa: BLE001
        return True


def refresh(settings) -> list[dict]:
    """Probe now, in this thread (never on the event loop), and keep the answer."""
    items = asyncio.run(collect(settings, is_main=_is_main(settings)))
    with _lock:
        _cache.update(items=items, at=time.monotonic(), wall=time.time(), running=False)
    return items


def own(settings, *, wait: bool = False) -> list[dict] | None:
    """This computer's list from the cache; a stale or empty cache starts one refresh in the background (``wait``:
    probe here instead, for a caller already off the event loop that can afford two seconds)."""
    with _lock:
        fresh = _cache["items"] is not None and time.monotonic() - _cache["at"] < REFRESH_S
        if fresh:
            return _cache["items"]
        if wait:
            _cache["running"] = True
        elif not _cache["running"]:
            _cache["running"] = True
            threading.Thread(target=_refresh_quiet, args=(settings,), name="device-setup", daemon=True).start()
        if not wait:
            return _cache["items"]
    return _refresh_quiet(settings)


def _refresh_quiet(settings) -> list[dict] | None:
    try:
        return refresh(settings)
    except Exception:  # noqa: BLE001
        with _lock:
            _cache["running"] = False
        return None


def forget() -> None:
    """Tests, and a press of Check again: the next :func:`own` probes."""
    with _lock:
        _cache.update(items=None, at=0.0, wall=0.0, running=False)


# --- what a device sent, kept on the home ----------------------------------------------------------------------------

def clean(items) -> list[dict] | None:
    """Keep only the known shape: an unknown state, kind or fix is dropped, words are cut short."""
    if not isinstance(items, list):
        return None
    out = []
    for it in items[:MAX_ITEMS]:
        if not isinstance(it, dict):
            continue
        state, kind = it.get("state"), it.get("kind")
        ident, label = it.get("id"), it.get("label")
        if state not in STATES or kind not in KINDS or not isinstance(ident, str) or not isinstance(label, str):
            continue
        fix = it.get("fix")
        kept_fix = None
        if isinstance(fix, dict) and fix.get("kind") in FIX_KINDS:
            if fix["kind"] == "command" and isinstance(fix.get("command"), str) and fix["command"].strip():
                kept_fix = {"kind": "command", "command": fix["command"].strip()[:_COMMAND_MAX]}
            elif fix["kind"] == "open" and isinstance(fix.get("target"), str):
                kept_fix = {"kind": "open", "target": fix["target"][:40]}
            elif fix["kind"] == "check_again":
                kept_fix = {"kind": "check_again"}
        out.append({"id": ident[:64], "kind": kind, "label": label[:48], "state": state, "fix": kept_fix})
    return out


def _path(name: str = FILE) -> Path:
    return cicada_home() / "sync" / name


def _read(name: str = FILE) -> dict:
    try:
        data = json.loads(_path(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data: dict, name: str = FILE) -> None:
    target = _path(name)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=f".{name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


_store_lock = threading.Lock()


def record(device_id: str, items) -> bool:
    """Keep what ``device_id`` says is set up on it. ``False`` (nothing kept) for a body that is not a list."""
    kept = clean(items)
    if kept is None or not device_id:
        return False
    with _store_lock:
        data = _read()
        data[str(device_id)] = {"items": kept, "at": time.time()}
        _write(data)
    return True


def saved(device_id: str | None) -> dict | None:
    """``{items, checkedAt}`` as the device last said it, or ``None``."""
    if not device_id:
        return None
    row = _read().get(str(device_id))
    if not isinstance(row, dict):
        return None
    return {"items": clean(row.get("items")) or [], "checkedAt": _iso(row.get("at")),
            "checkRequestedAt": _iso(pending_check(device_id))}


def wire_own(items: list[dict] | None) -> dict | None:
    if items is None:
        return None
    with _lock:
        wall = _cache["wall"]
    return {"items": items, "checkedAt": _iso(wall), "checkRequestedAt": None}


def announce_part(settings) -> dict | None:
    """What a copy adds to its announcement: ``{items, checkedAt}`` (a Unix time), from the cache."""
    items = own(settings)
    if items is None:
        return None
    with _lock:
        wall = _cache["wall"]
    return {"items": items, "checkedAt": wall}


def _iso(t) -> str | None:
    if not isinstance(t, (int, float)) or isinstance(t, bool) or t <= 0:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


# --- Check again, pressed on the main machine ------------------------------------------------------------------------

CHECKS = "device_setup_checks.json"


def request_check(device_id: str) -> float:
    now = time.time()
    with _store_lock:
        data = _read(CHECKS)
        data[str(device_id)] = now
        _write(data, CHECKS)
    return now


def pending_check(device_id: str | None) -> float | None:
    if not device_id:
        return None
    t = _read(CHECKS).get(str(device_id))
    if not isinstance(t, (int, float)) or time.time() - t > CHECK_TTL_S:
        return None
    return float(t)


def end_check(device_id: str, before: float) -> None:
    """The device answered with a list probed after the press: the press is done."""
    with _store_lock:
        data = _read(CHECKS)
        t = data.get(str(device_id))
        if isinstance(t, (int, float)) and t <= before:
            data.pop(str(device_id), None)
            _write(data, CHECKS)


#: On the device: the press it already carried out (memory only; a restart probes anyway).
_handled: list = [None]


def carry_out_check(answer, settings) -> bool:
    """The announce's answer carries ``setupCheck: {requestedAt}`` while a press is open: probe again, once per press;
    the next announcement carries the new list."""
    req = ((answer or {}).get("setupCheck") or {}).get("requestedAt") if isinstance(answer, dict) else None
    if not isinstance(req, (int, float)) or isinstance(req, bool) or _handled[0] == req:
        return False
    _handled[0] = req
    _refresh_quiet(settings)
    return True

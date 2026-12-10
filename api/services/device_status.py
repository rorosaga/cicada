"""Devices, each by its own name, with a connected dot, how it connects and what waits for it (G212, owner D6:
"refer to the mac not as my mac but as its name").

``GET /devices/status`` is one list the Sleep page's strip and Settings → Devices both draw: this server first,
then every active device token the person issued. Ids, names, enums, times and counts only.

* **name** — this server's own name: the one the person gave it in Settings > Devices (:func:`set_this_machine`), else
  macOS's Computer Name (``scutil --get ComputerName``, what Finder and AirDrop show), else the host name without
  ``.local``. A device's name is the one the person gave its token.
* **icon** (owner 2026-12-04, Rex's host pictures) — an SF Symbols name from ``device_tokens.ICONS``: the one the
  person picked, else a default (this server: read from its model; a device: ``device_tokens.default_icon``).
* **connected** — this server always (it is answering); a device by :func:`is_connected`, the ONE rule
  ``GET /sync/home`` uses for a device's ``online`` too: its latest sign of life (token used, request seen, copy
  reported) within :data:`COPY_ONLINE_WITHIN_S` when it keeps a copy (it polls the home every few seconds), within
  :data:`CONNECTED_WITHIN_S` when it does not (a capture-only device speaks only when it has something to send).
* **how** — ``local`` for this server; for a device, how its last request arrived (``agent_seen.HOW``: ``ssh``,
  ``tailscale``, ``lan``), read from the request, never from what the device says; ``None`` before any request.
* **kind**, **keyBound**, **keyBoundAt** — a device only (2026-10-29): ``capture`` or ``full`` (``device_tokens.KINDS``), whether
  its token works only with a proof of its own key (``device_proof``), and since when.
* **queue** — conversations from that machine waiting for Sleep (an episode's ``device`` frontmatter, G181 phase 3;
  none = this server), counted from ``bank_index``'s cached headers, never a body. It is counted exactly as the Sleep
  page's Waiting tab and headline count (``history_index.waits_for_model``; parked ones included), so the rows always
  add up to that total; ``parked`` is how many of them are parked (the headline's ``readable`` = total - parked). A
  revoked or removed device whose conversations still wait keeps a row (``revoked: true``) so no machine filter loses them.
* **home**, **keepsCopy**, **behind** (2026-11-24) — which row is the bank's home (the one that runs Sleep and writes;
  with nothing shared, the server), whether the machine keeps a copy of this memory, and how many changes its copy is
  behind (``None`` when unknown or not a copy): ``home_move.group`` / ``home_move.copy_facts``, the facts
  ``GET /sync/home`` is drawn from, never computed a second way.
* **unsent** — B3: how many captures and transactions that machine says it holds and has not delivered (waiting plus
  held, ``device_unsent``), said by the machine itself the next time it reached this server; ``null`` when it never
  reported (and always for this server, which holds none).
* **linkState** (2026-11-30) — ``connected`` | ``reconnecting`` | ``offline`` | ``idle`` (a phone not sending), live
  from every request this process heard (``device_live``); this server's row adds ``relay``: its own link to the
  relay (``None`` when none runs, ``connected``, ``reconnecting``). ``/sync/events`` sends ``devices`` when one changes.
* **setup** (2026-11-30) — what is set up on that computer (``device_setup``): ``{items: [{id, kind, label, state,
  fix}], checkedAt, checkRequestedAt}``, said by the computer itself; this server's own from its cache. ``None`` for a
  phone, and before a computer has said it.
* **keys** (2026-11-30) — the API keys on that computer (``device_keys``): ``{managed, items: [{provider, label, hint,
  sameAsMain, verifiedAt, waiting}], refused}``, hints and salted fingerprints only, never a key; ``None`` for a phone
  and before a computer has said. This server's row lists its own (``sameAsMain`` null).
* **catchUp** — G229: what that machine's app is catching up on after it was closed (``reader_catch_up``): its readers
  in words, what came in while it was away and since it opened; ``None`` when it is not catching up. The same one scan
  of the headers answers it.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

#: A machine that keeps a copy polls its home every few seconds, so two minutes of silence is already "not connected".
COPY_ONLINE_WITHIN_S = 120.0
#: A machine that keeps no copy (a capture-only phone, a device that only sends) has no poll: it is heard when it has
#: something to say, so it stays connected longer.
CONNECTED_WITHIN_S = 600

_NAME: str | None = None


def machine_name() -> str:
    """What Cicada calls this machine: the person's own name for it (Settings > Devices), else its Computer Name."""
    return this_machine().get("name") or computer_name()


def computer_name() -> str:
    """This machine's Computer Name (else its host name), read once per process."""
    global _NAME
    if _NAME is None:
        name = ""
        if sys.platform == "darwin":
            try:
                name = subprocess.run(["/usr/sbin/scutil", "--get", "ComputerName"], capture_output=True,
                                      text=True, encoding="utf-8", timeout=2).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                name = ""
        if not name:
            name = socket.gethostname().removesuffix(".local")
        _NAME = name[:64] or "This computer"
    return _NAME


_MODEL: str | None = None


def _model() -> str:
    """What this Mac is, read once per process: ``laptop`` when it has an internal battery (``pmset -g batt``; a
    recent Mac's ``hw.model`` is a bare ``Mac16,8`` that says nothing), else its ``hw.model`` ("Macmini9,1"); empty
    off a Mac."""
    global _MODEL
    if _MODEL is None:
        model = ""
        if sys.platform == "darwin":
            try:
                batt = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, encoding="utf-8",
                                      timeout=2).stdout
                model = "laptop" if "InternalBattery" in batt else subprocess.run(
                    ["/usr/sbin/sysctl", "-n", "hw.model"], capture_output=True, text=True, encoding="utf-8", timeout=2).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                model = ""
        _MODEL = model
    return _MODEL


def machine_icon_default() -> str:
    """This machine's picture until the person picks one: a laptop is a MacBook; an older Mac mini says so in its
    model; any other Mac (a Studio, a Pro, a new mini: one bare ``Mac<n>,<m>`` id) a desktop; anything but a Mac a
    server."""
    if sys.platform != "darwin":
        return "server.rack"
    model = _model()
    if model == "laptop" or model.startswith("MacBook"):
        return "macbook"
    if model.startswith("Macmini"):
        return "macmini"
    return "desktopcomputer"


def _this_machine_path() -> Path:
    """Beside ``devices.db``; reading never makes the folder (``set_this_machine`` does)."""
    from api.services.auth import cicada_home

    return cicada_home() / "devices" / "this_machine.json"


def this_machine() -> dict:
    """The person's own name and picture for this machine (``{"name"?, "icon"?}``), from ``this_machine.json`` beside
    the device registry, outside every bank; ``{}`` when never set or unreadable."""
    try:
        data = json.loads(_this_machine_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def this_machine_icon() -> str:
    from api.services import device_tokens

    chosen = this_machine().get("icon")
    return chosen if chosen in device_tokens.ICONS else machine_icon_default()


def set_this_machine(*, name: str | None = None, icon: str | None = None, set_icon: bool = False) -> dict:
    """Save the Edit sheet for this machine's own row: a name (``None`` = keep; validated as a device name) and a
    picture (with ``set_icon``; ``None`` = back to the default). Written whole (0600, then renamed), so a reader never
    sees half. When this machine has a row of its own in a shared group, that row follows, so the person's other
    devices show the same name and picture. ``ValueError`` for an empty name or an unknown picture."""
    from api.services import device_tokens

    data = this_machine()
    if name is not None:
        data["name"] = device_tokens.clean_name(name)
    if set_icon:
        chosen = device_tokens.clean_icon(icon)
        if chosen is None:
            data.pop("icon", None)
        else:
            data["icon"] = chosen
    device_tokens.store_dir()
    path = _this_machine_path()
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(tmp, path)
    own = device_tokens.store().own()
    if own is not None:
        try:
            device_tokens.store().relabel(own.id, name=data.get("name"), icon=data.get("icon"), set_icon=set_icon)
        except (KeyError, ValueError):
            pass
    return {"name": machine_name(), "icon": this_machine_icon()}


def _parse(value) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if moment else None


def last_seen(*moments) -> datetime | None:
    """A machine's latest sign of life: the newest of the times given (ISO strings or datetimes, ``None`` skipped)."""
    parsed = [m if isinstance(m, datetime) else _parse(m) for m in moments if m]
    return max((m for m in parsed if m), default=None)


def is_connected(seen: datetime | None, keeps_copy: bool, now: datetime) -> bool:
    """THE liveness rule — ``GET /devices/status``'s ``connected`` and ``GET /sync/home``'s ``online`` both ask it, so
    the same machine at the same instant reads the same on both."""
    if seen is None:
        return False
    return (now - seen).total_seconds() <= (COPY_ONLINE_WITHIN_S if keeps_copy else CONNECTED_WITHIN_S)


def waiting(memory_path: Path, files=None) -> tuple[Counter, Counter]:
    """Waiting conversations per device id (``None`` = this server), and how many of them are parked. The Sleep page's
    Waiting tab, its headline (``sleep_debt``) and these counts all go through ``history_index.waits_for_model``."""
    from api.services import bank_index, history_index, sleep_parked

    parked_ids = sleep_parked.ids(memory_path)
    counts: Counter = Counter()
    parked: Counter = Counter()
    for f in (bank_index.files(memory_path, "episodes") if files is None else files):
        fm = f.frontmatter
        if not history_index.waits_for_model(fm):
            continue
        who = fm.get("device") or None
        counts[who] += 1
        if str(fm.get("id", f.stem)) in parked_ids:
            parked[who] += 1
    return counts, parked


def queues(memory_path: Path, files=None) -> Counter:
    """Waiting conversations per device id (``None`` = this server)."""
    return waiting(memory_path, files)[0]


def _awake() -> dict | None:
    """The main machine's Caffeinate state (``keep_awake.snapshot``: ``{on, state, level, words, until}``), for the
    mug on its chip; None where that module has no snapshot or it cannot be read."""
    try:
        from api.services import keep_awake
    except ImportError:
        return None
    fn = getattr(keep_awake, "snapshot", None)
    if fn is None:
        return None
    try:
        value = fn()
    except Exception:  # noqa: BLE001 — a power reading never fails the list
        return None
    return value if isinstance(value, dict) else None


def _read_state(device_id: str) -> dict | None:
    try:
        from api.services.device_jobs import remote
    except Exception:  # noqa: BLE001
        return None
    return {"allowedThere": remote.said_allows(device_id, "read"),
            "stoppedHere": device_id in remote.stopped_here("read")}


def _settings():
    from api.config import get_settings

    return get_settings()


def snapshot(memory_path: Path, *, asking_device: str | None = None, now: datetime | None = None) -> dict:
    from api.services import (agent_seen, bank_index, build_info, device_builds, device_keys, device_live,
                              device_setup, device_tokens, device_unsent, home_move, reader_catch_up, replica)

    now = now or datetime.now(timezone.utc)
    files = bank_index.files(memory_path, "episodes")
    counts, parked = waiting(memory_path, files)
    catching = reader_catch_up.views(memory_path, files=files, now=now)
    seen = agent_seen.devices()
    unsent = device_unsent.unsent()   # B3: what each machine says it holds and has not sent
    try:
        group = home_move.group(memory_path, now)
    except Exception:  # noqa: BLE001 - a half-written share never fails the list; read as nothing shared
        group = {"shared": False}
    shared = bool(group.get("shared"))
    registry = {r.get("id"): r for r in group.get("rows") or [] if isinstance(r, dict)} if shared else {}
    pin, home_seq = group.get("pin"), group.get("home_seq")
    store = device_tokens.store()
    own = store.own()
    server_behind = None
    if shared and group.get("role") == "replica":
        server_behind = replica.state().get("behind")
    server_waiting = counts.get(None, 0) + (counts.get(own.id, 0) if own is not None else 0)
    server_parked = parked.get(None, 0) + (parked.get(own.id, 0) if own is not None else 0)
    server_home = (not shared) or group.get("home_id") == group.get("me")
    # 2026-11-30: what each machine runs. Compared with the main machine's build — this server's when it is the main
    # one; a copy does not hold the main machine's build, so its rows say "unknown" rather than guess.
    own_build = build_info.report()
    main_build = own_build if server_home else None
    said = device_builds.builds()
    own_keys = device_keys.own()   # hints and salted fingerprints: "same key as main" without a key moving

    def _build(device_id, kind="full"):
        # A capture device (a phone) runs its own app line with its own version: it is shown, never compared with
        # the main machine's Cicada (it would read as behind forever).
        b = said.get(device_id)
        state = device_builds.compare(b, main_build) if kind == "full" else "unknown"
        asked = device_builds.pending_update(device_id) if state == "behind" else None
        return {"build": device_builds.wire(b), "update": state, "updateRequestedAt": _iso(last_seen(
            datetime.fromtimestamp(asked, tz=timezone.utc))) if asked else None}

    rows = [{"id": None, "name": machine_name(), "icon": this_machine_icon(), "role": "server",
             "current": asking_device is None,
             "connected": True, "how": "local", "lastSeenAt": _iso(now), "queue": server_waiting,
             "parked": server_parked, "catchUp": catching.get(None),
             # With nothing shared this server holds and runs the memory; shared, whoever the record names does.
             "home": server_home, "keepsCopy": True,
             "behind": server_behind, "revoked": False, "unsent": None,
             "build": device_builds.wire(own_build), "update": "current" if server_home else "unknown",
             "updateRequestedAt": None,
             "syncedAt": _iso(last_seen(replica.state().get("appliedAt"))) if shared and not server_home else None,
             "awake": _awake() if server_home else None,
             # 2026-11-30: live. This server is answering; its own link to the relay, when one runs, is said apart.
             "linkState": "connected", "relay": device_live.relay_state(),
             # 2026-11-30: what is set up here (sign-ins, agents, GitHub), from a cache refreshed in the background.
             "setup": device_setup.wire_own(device_setup.own(_settings())),
             "keys": device_keys.wire(None, main_keys=own_keys)}]
    known = {own.id} if own is not None else set()
    removed: list[dict] = []
    for device in store.list():
        known.add(device.id)
        if not device.active and not counts.get(device.id):
            continue
        sighting = seen.get(device.id) or {}
        reg = registry.get(device.id) or {"copy_bank_id": device.copy_bank_id, "copy_seq": device.copy_seq,
                                          "copy_at": device.copy_at, "last_used_at": device.last_used_at}
        keeps, behind = home_move.copy_facts(reg, pin, home_seq)
        heard = device_live.heard_at(device.id)
        last = last_seen(reg.get("copy_at"), reg.get("last_used_at"), device.last_used_at, sighting.get("lastSeen"),
                         heard)
        row = {"id": device.id, "name": device.name, "role": "device", "current": device.id == asking_device,
               "icon": device_tokens.resolved_icon(device.icon, kind=device.kind, name=device.name),
               "connected": device.active and is_connected(last, keeps, now),
               "how": sighting.get("how"), "lastSeenAt": _iso(last), "queue": counts.get(device.id, 0),
               "parked": parked.get(device.id, 0),
               # 2026-10-29: what it may do (`capture` = send captures only) and whether its token needs its key.
               "lapsed": device.active and device.lapsed(),
               "kind": device.kind, "keyBound": device.key_bound, "keyBoundAt": device.key_bound_at,
               "catchUp": catching.get(device.id),
               "home": shared and device.id == group.get("home_id"), "keepsCopy": keeps, "behind": behind,
               "revoked": not device.active,
               # B3: what that machine says it holds and has not sent (null: it never reported).
               "unsent": unsent.get(device.id),
               # 2026-11-30: when its copy last caught up (a copy only), and what it runs against the main machine.
               "syncedAt": _iso(last_seen(reg.get("copy_at"))) if keeps else None, **_build(device.id, device.kind),
               "linkState": device_live.link_state(active=device.active, kind=device.kind, keeps_copy=keeps,
                                                   heard=heard, last=last, now=now),
               "setup": device_setup.saved(device.id) if device.kind == "full" else None,
               "keys": device_keys.wire(device.id, main_keys=own_keys if server_home else [])
               if device.kind == "full" else None,
               # Ruling 89: whether Cicada's agent may read this computer — what it said (its own switch, on by default
               # for a paired computer) and whether the main machine stopped asking it.
               "read": _read_state(device.id) if device.kind == "full" else None}
        (rows if device.active else removed).append(row)
    # A copy's own store does not hold the computers it follows: the home and its other devices live in the mirrored
    # registry (`home_move.registry`), so without them a copy would show one machine and never say which one runs Sleep.
    me_id = group.get("me")
    for r in sorted((r for r in registry.values() if isinstance(r, dict)), key=lambda r: str(r.get("id"))):
        rid = r.get("id")
        if (not rid or rid in known or rid == me_id or r.get("revoked_at")
                or r.get("kind") not in (None, "full")):
            continue
        known.add(rid)
        sighting = seen.get(rid) or {}
        keeps, behind = home_move.copy_facts(r, pin, home_seq)
        heard = device_live.heard_at(rid)
        last = last_seen(r.get("copy_at"), r.get("last_used_at"), sighting.get("lastSeen"), heard)
        is_home = rid == group.get("home_id")
        if is_home:
            # A copy hears its home through its own asks: connected while they are answered, else offline.
            live = "connected" if group.get("home_online") else "offline"
        else:
            live = device_live.link_state(active=True, kind="full", keeps_copy=keeps, heard=heard, last=last, now=now)
        rows.append({"id": rid, "name": r.get("name") or "Another computer", "role": "device", "current": False,
                     "icon": device_tokens.resolved_icon(r.get("icon"), name=r.get("name") or ""),
                     "connected": bool(group.get("home_online")) if is_home else is_connected(last, keeps, now),
                     "how": sighting.get("how"), "lastSeenAt": _iso(last), "queue": counts.get(rid, 0),
                     "parked": parked.get(rid, 0), "kind": "full", "keyBound": False, "keyBoundAt": None,
                     "catchUp": catching.get(rid), "home": is_home, "keepsCopy": keeps, "behind": behind,
                     "revoked": False, "unsent": unsent.get(rid),
                     "syncedAt": _iso(last_seen(r.get("copy_at"))) if keeps else None, **_build(rid),
                     "linkState": live, "setup": None, "keys": None})
    # Conversations stamped with a device the store no longer knows at all still wait: a row each, so they sum.
    for device_id in sorted(k for k in counts if k is not None and k not in known):
        removed.append({"id": device_id, "name": "Removed device", "icon": "macbook", "role": "device", "current": False,
                        "connected": False, "how": None, "lastSeenAt": None, "queue": counts[device_id],
                        "parked": parked.get(device_id, 0), "catchUp": catching.get(device_id), "home": False,
                        "keepsCopy": False, "behind": None, "revoked": True, "unsent": None,
                        "syncedAt": None, "build": None, "update": "unknown", "updateRequestedAt": None,
                        "linkState": "offline", "setup": None, "keys": None})
    return {"devices": rows + removed, "connectedWithinSeconds": CONNECTED_WITHIN_S,
            "copyConnectedWithinSeconds": int(COPY_ONLINE_WITHIN_S)}

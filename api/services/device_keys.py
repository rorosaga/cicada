"""API keys per computer, managed from the main machine (G212, owner 2026-11-30: "add a key from the Mac for saga-01,
either the same key the Mac uses or a different one ... never shown back in full, with a clear label of which key each
machine uses"; the coordinator's yes to both decisions, same day).

**What each computer says about its keys** — never a key: for every API-key provider of ``connections.byok`` that holds
one, ``{provider, hint, fingerprint, verifiedAt}``. ``hint`` is the last four (``secrets.hint``); ``fingerprint`` a
salted hash of the key (:func:`fingerprint`, salted with the shared memory's id, so two computers of one memory
compare and nobody else can), which is how the main machine says "Same key as main" without any key moving. A copy
sends it with its announcement (``keys: {managed, items, refused}``); the home keeps the latest per device
(``$CICADA_HOME/sync/device_keys.json``, 0600).

**Moving a key** is the person's click on the main machine (``PUT /devices/{id}/keys/{provider}`` with ``{"from":
"main"}`` or ``{"key": ...}``; ``DELETE`` to remove), master token only. The home holds the change **in memory only**
(:data:`_offers`, never on disk, gone after :data:`OFFER_TTL_S` or a restart) and answers the computer's next
announcement ``keys: {waiting: n}``; the computer then asks for it with its own token (``POST /sync/devices/me/keys``)
over its own route — the door's sealed frames, the relay's end-to-end frames, or the person's own TLS address: the
routes that already carry the whole memory — and the change is handed over once and forgotten. The computer checks a
new key with its provider (``key_check``, the same free read Settings makes), saves it through ``connections.byok``
(``secrets.env``, 0600) only when the provider did not refuse it, and announces at once.

**The computer decides:** "main may manage my keys" is on by default for a paired computer and turned off on that
computer (``PUT /sync/keys-managed``, its own server's token; the file :data:`MANAGED_FILE`). Off, it takes
nothing, and the main machine refuses a press in words. A phone has no keys.

**Never** a key in a log, an error, a status row or the telemetry ledger. Choosing a key for a computer does not make
anything use it (ruling 31): a key reads only when the person picks it as an engine.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path

from api.services import private_store

FILE = "device_keys.json"
MANAGED_FILE = "keys_managed_by_main"
OFFER_TTL_S = 3600.0
ACTIONS = ("set", "remove")

_lock = threading.Lock()
#: ``device_keys.json`` is in ``home_areas.KEYS_INSIDE``: its own file, never sealed with the memory.
_KEY_FILE = "what each computer said of its provider keys keeps its own file (home_areas.KEYS_INSIDE)"
#: device id -> provider -> {"action", "key"?, "at"}. Memory only: a key for another computer is never written here.
_offers: dict[str, dict[str, dict]] = {}


def providers() -> dict[str, object]:
    from api.services.connections import byok

    return {p.id: p for p in byok.PROVIDERS}


def _salt() -> str:
    try:
        from api.services import home_move

        pin = home_move._pin()   # noqa: SLF001 — the shared memory's id, the same on every computer of it
        return pin.id if pin is not None else ""
    except Exception:  # noqa: BLE001
        return ""


def fingerprint(key: str, salt: str | None = None) -> str:
    salt = _salt() if salt is None else salt
    return hashlib.sha256(f"cicada-key|{salt}|{key.strip()}".encode("utf-8")).hexdigest()[:16]


# --- this computer -----------------------------------------------------------------------------------------------------

def own(salt: str | None = None) -> list[dict]:
    """This computer's keys: hints and fingerprints, never a key."""
    from api.services.connections import secrets

    out = []
    for pid, p in providers().items():
        value = (os.environ.get(p.env) or "").strip()
        if not value:
            continue
        out.append({"provider": pid, "hint": secrets.hint(p.env), "fingerprint": fingerprint(value, salt),
                    "verifiedAt": secrets.verified_at(p.env)})
    return out


def managed() -> bool:
    """Whether the main machine may change this computer's keys (on unless turned off here)."""
    try:
        return private_store.read_text(private_store.home("sync", MANAGED_FILE)).strip() != "off"
    except OSError:
        return True


def set_managed(on: bool) -> None:
    target = private_store.home("sync", MANAGED_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    private_store.write_text(target, "on\n" if on else "off\n")


_refused: list = [[]]


def announce_part() -> dict:
    return {"managed": managed(), "items": own(), "refused": list(_refused[0])}


async def apply(changes, settings) -> dict:
    """On the computer: carry out what the main machine handed over. A new key is checked with its provider first and
    saved only when the provider did not refuse it. Returns counts only."""
    from datetime import datetime, timezone

    from api.services.connections import key_check
    from api.services.connections.registry import get_registry

    done = {"set": 0, "removed": 0, "refused": 0, "skipped": 0}
    if not managed():
        done["skipped"] = len(changes or [])
        return done
    known = providers()
    refused = []
    reg = get_registry(settings)
    for c in changes or []:
        if not isinstance(c, dict) or c.get("provider") not in known or c.get("action") not in ACTIONS:
            done["skipped"] += 1
            continue
        adapter = reg.get(known[c["provider"]].connection_id)
        if c["action"] == "remove":
            adapter.remove_key()
            done["removed"] += 1
            continue
        key = c.get("key")
        if not isinstance(key, str) or not key.strip() or "\n" in key or "\r" in key:
            done["skipped"] += 1
            continue
        result = await key_check.check(c["provider"], key.strip())
        if result.result == "refused":
            refused.append(c["provider"])
            done["refused"] += 1
            continue
        verified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if result.result == "ok" else None
        adapter.set_key(key.strip(), verified_at=verified)
        done["set"] += 1
    _refused[0] = refused
    reg.invalidate()
    return done


# --- on the home: what each computer said, and the presses waiting for it ----------------------------------------------

def _path() -> Path:
    return private_store.home("sync", FILE)


def _read() -> dict:
    try:
        with private_store.raw(_KEY_FILE):
            data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data: dict) -> None:
    target = _path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with private_store.raw(_KEY_FILE):
        fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=f".{FILE}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, sort_keys=True)
            os.chmod(tmp, 0o600)
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def clean(part) -> dict | None:
    if not isinstance(part, dict):
        return None
    known = providers()
    items = []
    for it in part.get("items") or []:
        if not isinstance(it, dict) or it.get("provider") not in known:
            continue
        hint, fp = it.get("hint"), it.get("fingerprint")
        items.append({"provider": it["provider"],
                      "hint": hint if isinstance(hint, str) and len(hint) <= 5 else None,
                      "fingerprint": fp if isinstance(fp, str) and len(fp) == 16
                      and all(ch in "0123456789abcdef" for ch in fp) else None,
                      "verifiedAt": it.get("verifiedAt") if isinstance(it.get("verifiedAt"), str) else None})
    refused = [p for p in (part.get("refused") or []) if p in known]
    return {"managed": part.get("managed") is not False, "items": items, "refused": refused}


def record(device_id: str, part) -> bool:
    kept = clean(part)
    if kept is None or not device_id:
        return False
    with _lock:
        data = _read()
        data[str(device_id)] = {**kept, "at": time.time()}
        _write(data)
    return True


def said(device_id: str) -> dict | None:
    row = _read().get(str(device_id))
    return row if isinstance(row, dict) else None


def offer(device_id: str, provider: str, action: str, key: str | None = None) -> float:
    now = time.time()
    entry = {"action": action, "at": now}
    if action == "set":
        entry["key"] = key.strip()
    with _lock:
        _offers.setdefault(str(device_id), {})[provider] = entry
    return now


def _live(device_id: str) -> dict[str, dict]:
    now = time.time()
    with _lock:
        mine = _offers.get(str(device_id)) or {}
        for p in [p for p, o in mine.items() if now - o["at"] > OFFER_TTL_S]:
            mine.pop(p, None)
        return dict(mine)


def waiting(device_id: str) -> int:
    return len(_live(device_id))


def take(device_id: str) -> list[dict]:
    """Hand the waiting changes to the computer they are for, once."""
    _live(device_id)
    with _lock:
        mine = _offers.pop(str(device_id), {}) or {}
    return [{"provider": p, "action": o["action"], **({"key": o["key"]} if o["action"] == "set" else {})}
            for p, o in sorted(mine.items())]


def forget_offers() -> None:
    with _lock:
        _offers.clear()


def wire(device_id: str | None, *, main_keys: list[dict]) -> dict | None:
    """A ``/devices/status`` row's ``keys``: one row per provider that has a key on that computer or a change waiting,
    each ``{provider, label, hint, sameAsMain, verifiedAt, waiting}``; ``None`` before the computer has said."""
    known = providers()
    main_fp = {k["provider"]: k["fingerprint"] for k in main_keys}
    if device_id is None:
        rows = [{"provider": k["provider"], "label": known[k["provider"]].brand, "hint": k["hint"],
                 "sameAsMain": None, "verifiedAt": k.get("verifiedAt"), "waiting": None} for k in main_keys]
        return {"managed": None, "items": rows, "refused": []}
    row = said(device_id)
    pending = _live(device_id)
    if row is None and not pending:
        return None
    items = {}
    for it in (row or {}).get("items") or []:
        p = it["provider"]
        items[p] = {"provider": p, "label": known[p].brand, "hint": it.get("hint"),
                    "sameAsMain": bool(it.get("fingerprint")) and it.get("fingerprint") == main_fp.get(p),
                    "verifiedAt": it.get("verifiedAt"), "waiting": None}
    for p, o in pending.items():
        items.setdefault(p, {"provider": p, "label": known[p].brand, "hint": None, "sameAsMain": False,
                             "verifiedAt": None, "waiting": None})["waiting"] = o["action"]
    return {"managed": (row or {}).get("managed", True), "items": [items[p] for p in known if p in items],
            "refused": (row or {}).get("refused") or []}

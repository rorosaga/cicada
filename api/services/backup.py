"""Backup to one of the person's own computers (G282, owner 2026-12-14: "maybe the backup can be a feature, and we can
have a backup sync in one of the machines as an option").

Off by default. The person picks one of their paired computers (a full device, one that runs Cicada) as the backup
place. That computer keeps dated versions of every memory this one holds (a demo or a copy of another computer's
memory excepted), apart from the copy live sync keeps, in its own store (``backup_store``).

**Who does what.** The backup computer does everything: it asks this computer for the plan, fetches what is new, keeps
versions, runs the keep rule, and reports back. This computer only answers, and only to the computer chosen: it has no
route that changes or removes a version there. So a deletion or damage here can reach the backup only as one more
version, never by overwriting an old one.

**What passes.** Over the paired computers' own route to this one (``replica.request``: the tailnet, the home network
or the person's relay), with the backup computer's device token: the plan (bank ids and names, ref names and commit
ids, purge generations), git bundles, a purge's commit map, and the backup's report (counts, stamps, sizes). Never a
public service.

**A hard delete (ruling 98) reaches the backup.** The emptying records its old-to-new commit map
(:func:`record_purge`, commit and blob ids only) before its purge counter goes up; the backup computer sees the
counter, fetches the map and the rewritten history, and moves every older version onto it (``backup_store``).

**Restore** is always a new memory beside the current one, never written over it: the person picks a version, the
backup computer opens it on its own, checks it, and sends it; this computer checks it again, makes a new memory of it,
and the person opens it when they choose. On the backup computer itself, ``cicada backup restore --to <folder>``
writes a plain memory folder, for when this computer is gone.

State lives in ``$CICADA_HOME/backup/``, outside every bank. Nothing from a file reaches a log.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from loguru import logger

from api.services import private_store

_LOCK = threading.RLock()
_SHA = re.compile(r"^[0-9a-f]{40}$")
PART_BYTES = 8 * 1024 * 1024
MAX_RESTORE_BYTES = 8 * 1024 * 1024 * 1024
#: A backup is late when no version came for this long; the page says so.
LATE_AFTER = timedelta(hours=36)


class Refused(Exception):
    def __init__(self, sentence: str, status: int = 409, code: str = "refused"):
        super().__init__(sentence)
        self.sentence, self.status, self.code = sentence, status, code


def _dir() -> Path:
    path = private_store.home("backup")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _read(path: Path) -> dict:
    try:
        data = json.loads(private_store.read_text(path))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    private_store.write_text(path, json.dumps(data, indent=1, sort_keys=True))


def _place_file() -> Path:
    return _dir() / "place.json"


def _report_file() -> Path:
    return _dir() / "report.json"


def place() -> dict:
    return _read(_place_file())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- the person's choice (this computer)

def candidates() -> list[dict]:
    """The computers that may keep the backup: paired, full (they run Cicada), not this one, not a browser."""
    from api.services import device_tokens

    out = []
    for d in device_tokens.store().list():
        if d.active and d.kind == "full" and not d.is_self and not getattr(d, "browser", False):
            out.append({"id": d.id, "name": d.name})
    return out


def set_place(device_id: str | None) -> dict:
    """Choose the backup computer, or ``None`` for off. The versions already kept there stay there."""
    with _LOCK:
        data = place()
        if not device_id:
            data.pop("device", None)
            data["off"] = _now()
            _write(_place_file(), data)
            return status_body()
        if device_id not in {c["id"] for c in candidates()}:
            raise Refused("Choose one of your own computers that runs Cicada.", 400, "not_a_computer")
        if data.get("device") != device_id:
            data.update(device=device_id, since=_now())
            data.pop("off", None)
            data.pop("now", None)
        _write(_place_file(), data)
    return status_body()


def request_now() -> dict:
    with _LOCK:
        data = place()
        if not data.get("device"):
            raise Refused("Backup is off.", 409, "backup_off")
        data["now"] = _now()
        _write(_place_file(), data)
    return status_body()


def _device_name(device_id: str | None) -> str | None:
    if not device_id:
        return None
    from api.services import device_tokens

    d = device_tokens.store().get(device_id)
    return d.name if d is not None else None


def status_body() -> dict:
    """What the Devices page and ``cicada backup status`` show on this computer."""
    from api.services import runtime_layout

    if runtime_layout.is_replica():
        return local_status()
    data = place()
    report = _read(_report_file())
    device = data.get("device")
    body: dict = {"mode": "home", "on": bool(device), "device": device, "deviceName": _device_name(device),
                  "candidates": candidates(), "keep": None, "banks": [], "lastGood": None, "problem": None,
                  "nowAsked": data.get("now"), "restores": list((data.get("restores") or {}).values())}
    if device and report.get("device") == device:
        body["keep"] = report.get("keep")
        body["banks"] = report.get("banks") or []
        body["lastGood"] = report.get("lastGood")
        body["problem"] = report.get("problem")
        body["reportedAt"] = report.get("at")
        body["freeBytes"] = report.get("freeBytes")
        body["storeBytes"] = report.get("storeBytes")
    if device and not body["problem"]:
        last = body["lastGood"] or data.get("since")
        try:
            if last and datetime.now(timezone.utc) - datetime.fromisoformat(last) > LATE_AFTER:
                body["problem"] = (f"No backup has reached {body['deviceName'] or 'that computer'} since "
                                   f"{datetime.fromisoformat(last).date().isoformat()}.")
        except ValueError:
            pass
    return body


# --------------------------------------------------------------------------- what this computer offers its backup

def _root() -> Path:
    from api.config import get_settings

    return Path(get_settings().memory_root)


def banks_offered(root: Path | None = None) -> list[dict]:
    """Every memory this computer holds with history: never a demo, never a copy of another computer's memory."""
    from api.services import bank_registry, demo_guard

    root = Path(root or _root())
    registry = bank_registry.load_registry(root)
    out = []
    for name, rec in (registry.get("banks") or {}).items():
        if not isinstance(rec, dict) or rec.get("replica") or not rec.get("id"):
            continue
        path = bank_registry.bank_dir(root, name)
        if not (path / ".git").exists() or demo_guard.is_demo(path):
            continue
        out.append({"id": str(rec["id"]), "name": name, "path": path})
    return out


def _bank(bank_id: str) -> dict:
    found = next((b for b in banks_offered() if b["id"] == bank_id), None)
    if found is None:
        raise Refused("No such memory here.", 404, "no_bank")
    return found


def _git(cwd: Path, *args: str, check: bool = True, timeout: float = 600) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise Refused("The memory's history could not be read just now.", 503, "unavailable")
    return proc.stdout.decode("utf-8", errors="replace")


def refs_of(path: Path) -> tuple[dict[str, str], str]:
    """``({ref: commit}, branch)``: the branches and kept histories a version holds."""
    raw = _git(path, "for-each-ref", "--format=%(refname) %(objectname) %(objecttype)", "refs/heads/",
               "refs/cicada/")
    refs = {r: s for r, s, t in (line.split() for line in raw.splitlines() if line.count(" ") == 2) if t == "commit"}
    branch = _git(path, "symbolic-ref", "-q", "--short", "HEAD", check=False).strip() or "main"
    return refs, branch


def check_device(device) -> None:
    """Only the computer the person chose may ask."""
    chosen = place().get("device")
    if device is None or not chosen or getattr(device, "id", None) != chosen:
        raise Refused("This computer is not the one chosen to keep the backup.", 403, "not_the_backup")


def plan(device) -> dict:
    from api.services import hard_delete

    data = place()
    you = device is not None and data.get("device") == getattr(device, "id", None)
    body: dict = {"you": you, "now": data.get("now") if you else None, "banks": [], "restores": []}
    if not you:
        return body
    for b in banks_offered():
        try:
            refs, branch = refs_of(b["path"])
        except Refused:
            continue
        body["banks"].append({"id": b["id"], "name": b["name"], "refs": refs, "branch": branch,
                              "purged": hard_delete.generation(b["path"])})
    body["restores"] = [{"id": r["id"], "bank": r["bank"], "version": r["version"]}
                        for r in (data.get("restores") or {}).values() if r.get("state") in ("asked", "sending")]
    return body


def build_pack(bank_id: str, have: list[str]) -> tuple[Path | None, Path | None]:
    """``(bundle, its folder)`` of what ``have`` lacks, or ``(None, None)`` when nothing is new. ``have`` is filtered
    to commits this memory holds, so a version from before a rewrite never stops a pack."""
    path = _bank(bank_id)["path"]
    known = []
    shas = [s for s in have if _SHA.match(s)][:200]
    if shas:
        out = subprocess.run(["git", "cat-file", "--batch-check"], cwd=str(path), capture_output=True, timeout=60,
                             input=("\n".join(f"{s}^{{commit}}" for s in shas) + "\n").encode()).stdout.decode()
        known = [s for s, line in zip(shas, out.splitlines()) if not line.endswith("missing")]
    refs, _branch = refs_of(path)
    if not refs:
        return None, None
    new = _git(path, "rev-list", "-n", "1", *refs.values(), *(f"^{s}" for s in known)).strip()
    if not new:
        return None, None
    folder = Path(tempfile.mkdtemp(prefix="cicada-backup-pack-"))
    os.chmod(folder, 0o700)
    out_path = folder / "pack.bundle"
    try:
        _git(path, "bundle", "create", "-q", str(out_path), *refs.keys(), *(f"^{s}" for s in known), timeout=1800)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return out_path, folder


# --------------------------------------------------------------------------- hard delete (ruling 98)

def _purges_dir(memory_path: Path) -> Path:
    from api.services import sync_publish

    return sync_publish.bank_dir(memory_path, create=True) / "purges"


def record_purge(memory_path: Path, generation: int, mapping: dict, replaced: list) -> None:
    """The emptying's commit map, kept for the backup computer before the purge counter goes up. Ids only."""
    _write(_purges_dir(Path(memory_path)) / f"{int(generation)}.json",
           {"generation": int(generation), "at": _now(), "mapping": dict(mapping or {}),
            "replaced": list(replaced or [])})


def purge_record(bank_id: str, generation: int) -> dict | None:
    data = _read(_purges_dir(_bank(bank_id)["path"]) / f"{int(generation)}.json")
    return data or None


# --------------------------------------------------------------------------- the backup computer's report

def take_report(device, body: dict) -> None:
    keep = body.get("keep") if isinstance(body.get("keep"), dict) else None
    banks = []
    for b in body.get("banks") or []:
        if not isinstance(b, dict):
            continue
        banks.append({"id": str(b.get("id") or ""), "name": str(b.get("name") or "")[:200],
                      "versions": [{"stamp": str(v.get("stamp")), "at": str(v.get("at")), "files": int(v.get("files")
                                    or 0), "head": str(v.get("head") or "")[:40]}
                                   for v in (b.get("versions") or [])[:200] if isinstance(v, dict)]})
    problem = body.get("problem")
    data = {"device": device.id, "at": _now(), "keep": keep, "banks": banks,
            "lastGood": body.get("lastGood") if isinstance(body.get("lastGood"), str) else None,
            "problem": problem[:400] if isinstance(problem, str) else None,
            "freeBytes": body.get("freeBytes"), "storeBytes": body.get("storeBytes")}
    with _LOCK:
        _write(_report_file(), data)
        asked = place()
        if asked.get("now") and data["lastGood"] and data["lastGood"] >= asked["now"]:
            asked.pop("now", None)
            _write(_place_file(), asked)


# --------------------------------------------------------------------------- restore, on this computer

def ask_restore(bank_id: str, version: str) -> dict:
    """The person's pick: the backup computer sends that version, and it becomes a new memory here."""
    data = place()
    if not data.get("device"):
        raise Refused("Backup is off.", 409, "backup_off")
    report = _read(_report_file())
    bank = next((b for b in report.get("banks") or [] if b.get("id") == bank_id), None)
    row = next((v for v in (bank or {}).get("versions") or [] if v.get("stamp") == version), None)
    if row is None:
        raise Refused("That version is not in the backup.", 404, "no_version")
    rid = secrets.token_hex(8)
    with _LOCK:
        data = place()
        data.setdefault("restores", {})[rid] = {"id": rid, "bank": bank_id, "bankName": bank.get("name"),
                                                "version": version, "head": row.get("head"), "state": "asked",
                                                "at": _now()}
        _write(_place_file(), data)
    return data["restores"][rid]


def _restore(rid: str) -> dict:
    r = (place().get("restores") or {}).get(rid)
    if not r:
        raise Refused("No such restore.", 404, "no_restore")
    return r


def _set_restore(rid: str, **fields) -> dict:
    with _LOCK:
        data = place()
        r = (data.get("restores") or {}).get(rid)
        if r is None:
            raise Refused("No such restore.", 404, "no_restore")
        r.update(fields)
        _write(_place_file(), data)
        return r


def _restore_dir(rid: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{16}", rid):
        raise Refused("No such restore.", 404, "no_restore")
    return _dir() / "restores" / rid


def take_part(device, rid: str, n: int, data: bytes) -> dict:
    check_device(device)
    r = _restore(rid)
    if r.get("state") not in ("asked", "sending"):
        raise Refused("This restore is not waiting for a version.", 409, "not_waiting")
    if len(data) > PART_BYTES or n < 0 or n * PART_BYTES > MAX_RESTORE_BYTES:
        raise Refused("Too large.", 413, "too_large")
    folder = _restore_dir(rid)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "version.bundle"
    with _LOCK:
        with private_store.open_write(path, truncate=False) as fh:
            fh.seek(n * PART_BYTES)
            fh.write(data)
        if r.get("state") == "asked":
            _set_restore(rid, state="sending")
    return {"ok": True}


def finish_restore(device, rid: str, sha256: str, size: int) -> dict:
    """The whole version has arrived: check it, make a new memory of it, never touch the current one."""
    from api.services import bank_registry, git_service

    check_device(device)
    r = _restore(rid)
    folder = _restore_dir(rid)
    bundle = folder / "version.bundle"
    try:
        if not bundle.is_file() or bundle.stat().st_size != int(size):
            raise Refused("The version did not arrive whole.", 422, "incomplete")
        digest = hashlib.sha256()
        with private_store.open_bytes(bundle) as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != sha256:
            raise Refused("The version did not arrive whole.", 422, "incomplete")
        root = _root()
        when = r["version"][:8]
        base = f"{r.get('bankName') or 'memory'}-restored-{when[:4]}-{when[4:6]}-{when[6:8]}"
        registry = bank_registry.load_registry(root)
        name = next(n for n in (base, *(f"{base}-{i}" for i in range(2, 100)))
                    if n not in (registry.get("banks") or {}) and not (root / bank_registry.BANKS_SUBDIR / n).exists())
        target = root / bank_registry.BANKS_SUBDIR / name
        head = git_service.bootstrap_from_bundle_sync(target, bundle)
        if r.get("head") and head != r["head"]:
            with private_store.raw("removes a memory a restore just made"):
                shutil.rmtree(target, ignore_errors=True)
            raise Refused("The version that arrived is not the one asked for.", 422, "wrong_version")
        proc = subprocess.run(["git", "fsck", "--no-dangling", "--no-progress"], cwd=str(target),
                              capture_output=True, timeout=3600)
        if proc.returncode != 0:
            with private_store.raw("removes a memory a restore just made"):
                shutil.rmtree(target, ignore_errors=True)
            raise Refused("The version did not check out whole.", 422, "damaged")
        bank_registry.ensure_derived_excluded(target)
        registry = bank_registry.load_registry(root)
        registry.setdefault("banks", {})[name] = {
            "legacy": False, "created": date.today().isoformat(),
            "description": f"Restored from the backup of {when[:4]}-{when[4:6]}-{when[6:8]}",
            "id": bank_registry.new_bank_id()}
        bank_registry.save_registry(root, registry)
    except Refused as exc:
        _set_restore(rid, state="failed", problem=exc.sentence, finished=_now())
        raise
    finally:
        with private_store.raw("removes the parts of a restore"):
            shutil.rmtree(folder, ignore_errors=True)
    logger.info("backup: a version was restored as a new memory")
    return _set_restore(rid, state="ready", memory=name, finished=_now())


def fail_restore(device, rid: str, sentence: str) -> dict:
    check_device(device)
    with private_store.raw("removes the parts of a restore"):
        shutil.rmtree(_restore_dir(rid), ignore_errors=True)
    return _set_restore(rid, state="failed", problem=str(sentence)[:300], finished=_now())


def dismiss_restore(rid: str) -> None:
    with _LOCK:
        data = place()
        (data.get("restores") or {}).pop(rid, None)
        _write(_place_file(), data)
    with private_store.raw("removes the parts of a restore"):
        shutil.rmtree(_restore_dir(rid), ignore_errors=True)


# --------------------------------------------------------------------------- on the backup computer

def _local_file() -> Path:
    return _dir() / "local.json"


def local_status() -> dict:
    """The backup computer's own view: what it keeps, and how its last run went."""
    from api.services import backup_store

    state = _read(_local_file())
    banks = []
    for bid in backup_store.bank_ids():
        m = backup_store.meta(bid)
        banks.append({"id": bid, "name": m.get("name") or bid,
                      "versions": [{"stamp": v["stamp"], "at": v.get("at"), "files": v.get("files"),
                                    "head": v.get("head")} for v in backup_store.versions(bid)]})
    return {"mode": "backup", "on": bool(state.get("you")), "keep": dict(backup_store.KEEP), "banks": banks,
            "lastGood": state.get("lastGood"), "problem": state.get("problem"), "lastRun": state.get("lastRun"),
            "storeBytes": state.get("storeBytes"), "freeBytes": state.get("freeBytes")}


def local_restore(bank_id: str, version: str, dest: str) -> dict:
    from api.services import backup_store

    try:
        return backup_store.export(bank_id, version, Path(dest))
    except backup_store.StoreError as exc:
        raise Refused(str(exc), 409, "restore_refused") from None


MIN_FREE_BYTES = 2 * 1024 * 1024 * 1024
POLL_S = float(os.environ.get("CICADA_BACKUP_POLL_S", "600") or 600)
#: The local hour after which the day's version is taken (after the home's night Sleep).
DAILY_HOUR = int(os.environ.get("CICADA_BACKUP_HOUR", "5") or 5)


def _due(bank_id: str, plan_body: dict, now: datetime) -> bool:
    """A memory's version is due when the person asked for one after its newest, or once a day after
    :data:`DAILY_HOUR` (this computer's local time)."""
    from api.services import backup_store

    rows = backup_store.versions(bank_id)
    if not rows:
        return True
    newest = rows[0].get("at") or ""
    if plan_body.get("now") and newest < plan_body["now"]:
        return True
    local = now.astimezone()
    if local.hour < DAILY_HOUR:
        return False
    try:
        return datetime.fromisoformat(newest).astimezone().date() < local.date()
    except ValueError:
        return True


def run_once(*, force: bool = False, now: datetime | None = None, request=None) -> dict:
    """One pass on the backup computer: ask the plan; apply any hard delete; take the day's version when due; run the
    keep rule; send any restore asked for; report. ``request`` is ``replica.request`` (a test's stand-in)."""
    from api.services import backup_store, replica

    request = request or replica.request
    now = now or datetime.now(timezone.utc)
    state = _read(_local_file())
    status, _h, body = request("GET", "/backup/device/plan")
    if status != 200 or not isinstance(body, dict):
        state.update(lastTry=_now())
        _write(_local_file(), state)
        return {"reached": False}
    state["you"] = bool(body.get("you"))
    if not body.get("you"):
        _write(_local_file(), state)
        return {"reached": True, "you": False}
    problems: list[str] = []
    took = False
    free = shutil.disk_usage(backup_store.root()).free
    for b in body.get("banks") or []:
        bid, refs = str(b.get("id") or ""), b.get("refs") or {}
        try:
            for gen in range(int(backup_store.meta(bid).get("purged") or 0) + 1, int(b.get("purged") or 0) + 1):
                if not backup_store.versions(bid):
                    break
                _purge(request, bid, gen)
            if backup_store.versions(bid) and int(backup_store.meta(bid).get("purged") or 0) < int(b.get("purged") or 0):
                data = backup_store.meta(bid)
                data["purged"] = int(b.get("purged") or 0)
                backup_store._save_meta(bid, data)  # noqa: SLF001 - nothing older to reach
            if not (force or _due(bid, body, now)):
                continue
            if free < MIN_FREE_BYTES:
                problems.append("The backup computer is almost out of space; no new version was kept.")
                continue
            _fetch(request, bid, refs)
            backup_store.add_version(bid, refs, branch=str(b.get("branch") or "main"), name=str(b.get("name") or ""),
                                     generation=int(b.get("purged") or 0), now=now)
            backup_store.apply_keep(bid)
            took = True
        except backup_store.PurgeHeld as exc:
            problems.append(str(exc))
        except (backup_store.StoreError, replica.HomeError, OSError) as exc:
            logger.warning(f"backup: a memory was not backed up ({type(exc).__name__})")
            problems.append("A memory could not be backed up just now; it is tried again.")
    for r in body.get("restores") or []:
        _send_restore(request, r)
    state.update(lastRun=_now(), problem=problems[0] if problems else None)
    if not problems:
        newest = [backup_store.versions(str(b.get("id")))[:1] for b in body.get("banks") or []]
        if newest and all(newest):
            state["lastGood"] = min(v[0]["at"] for v in newest)
    try:
        state["storeBytes"] = backup_store.size_bytes()
        state["freeBytes"] = shutil.disk_usage(backup_store.root()).free
    except OSError:
        pass
    _write(_local_file(), state)
    report = local_status()
    request("POST", "/backup/device/report", body=json.dumps(report).encode(),
            headers={"Content-Type": "application/json"})
    return {"reached": True, "you": True, "took": took, "problems": problems}


def _fetch(request, bank_id: str, refs: dict) -> None:
    from api.services import backup_store, replica

    for _ in range(3):
        if set(backup_store.has(bank_id, refs.values())) >= set(refs.values()):
            return
        have = ",".join(backup_store.tips(bank_id))
        folder = Path(tempfile.mkdtemp(prefix="cicada-backup-in-"))
        os.chmod(folder, 0o700)
        try:
            target = folder / "pack.bundle"
            status, _h, _b = request("GET", f"/backup/device/pack?bank={bank_id}&have={have}", to_file=target,
                                     timeout=replica.PACK_TIMEOUT_S)
            if status == 200:
                backup_store.fetch_bundle(bank_id, target)
            elif status != 204:
                raise replica.HomeError(status)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    if not set(backup_store.has(bank_id, refs.values())) >= set(refs.values()):
        raise backup_store.StoreError("the home's history did not arrive whole")


def _purge(request, bank_id: str, generation: int) -> None:
    from api.services import backup_store, replica

    status, _h, record = request("GET", f"/backup/device/purge?bank={bank_id}&gen={generation}")
    if status == 404:
        backup_store.apply_purge(bank_id, generation, None)
        return
    if status != 200 or not isinstance(record, dict):
        raise replica.HomeError(status)
    status, _h, body = request("GET", "/backup/device/plan")
    bank = next((b for b in (body or {}).get("banks") or [] if b.get("id") == bank_id), None)
    if bank is None:
        raise replica.HomeError(status)
    _fetch(request, bank_id, bank.get("refs") or {})
    wanted = set((record.get("mapping") or {}).values())
    if wanted - set(backup_store.has(bank_id, wanted)):
        # A commit the map names that the newest refs do not reach (a later rewrite moved it again): fetch it whole.
        folder = Path(tempfile.mkdtemp(prefix="cicada-backup-in-"))
        try:
            target = folder / "pack.bundle"
            status, _h, _b = request("GET", f"/backup/device/pack?bank={bank_id}&have=", to_file=target,
                                     timeout=replica.PACK_TIMEOUT_S)
            if status == 200:
                backup_store.fetch_bundle(bank_id, target)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    backup_store.apply_purge(bank_id, generation, record)


def _send_restore(request, r: dict) -> None:
    from api.services import backup_store

    rid = str(r.get("id") or "")
    try:
        bundle, opened = backup_store.version_bundle(str(r.get("bank")), str(r.get("version")))
    except backup_store.StoreError as exc:
        request("POST", f"/backup/device/restore/{rid}/failed", body=json.dumps({"problem": str(exc)}).encode(),
                headers={"Content-Type": "application/json"})
        return
    try:
        digest = hashlib.sha256()
        size = bundle.stat().st_size
        with private_store.open_bytes(bundle) as fh:
            n = 0
            while True:
                part = fh.read(PART_BYTES)
                if not part:
                    break
                digest.update(part)
                status, _h, _b = request("PUT", f"/backup/device/restore/{rid}/part/{n}", body=part,
                                         headers={"Content-Type": "application/octet-stream"}, timeout=300)
                if status != 200:
                    return
                n += 1
        request("POST", f"/backup/device/restore/{rid}/done",
                body=json.dumps({"sha256": digest.hexdigest(), "size": size}).encode(),
                headers={"Content-Type": "application/json"}, timeout=3600)
    finally:
        opened.cleanup()


_THREAD: threading.Thread | None = None
_STOP = threading.Event()   # the running schedule's own: `start` makes a new one, so an old thread never comes back to life
_WAKE = threading.Event()
FIRST_S = 30


def start() -> None:
    """The backup computer's one schedule (a copy runs no other): ask the home every :data:`POLL_S` seconds whether it
    is the backup place, and act only when it is. :func:`stop` ends it with the backend that started it."""
    global _THREAD, _STOP
    if _THREAD is not None and _THREAD.is_alive() and not _STOP.is_set():
        return
    stopped = _STOP = threading.Event()
    _WAKE.clear()

    def loop() -> None:
        stopped.wait(FIRST_S)
        while not stopped.is_set():
            try:
                run_once()
            except Exception as exc:  # noqa: BLE001 - one failed pass never stops the next
                logger.warning(f"backup: a pass failed ({type(exc).__name__})")
            if stopped.is_set():
                return
            _WAKE.wait(POLL_S)
            _WAKE.clear()

    _THREAD = threading.Thread(target=loop, name="cicada-backup", daemon=True)
    _THREAD.start()


def wake() -> None:
    _WAKE.set()


def stop(timeout: float = 2.0) -> None:
    _STOP.set()
    _WAKE.set()
    if _THREAD is not None and _THREAD is not threading.current_thread():
        _THREAD.join(timeout)

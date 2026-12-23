"""A computer keeps a replica of its home's bank (G132 phase 1, ruling 51a/d/e2).

**The mode.** ``runtime_layout.mode() == "replica"`` (``CICADA_REPLICA_OF`` or ``$CICADA_HOME/replica_of``, the same
device token as a client). This machine's own backend runs on loopback and answers reads from its copy; it never
runs Sleep, a schedule, a poll or a migration, and never commits on its own (``replica_guard``). Its writes go to the
home as transactions (``tx_outbox``): the tool door, the hand-written route table (``replica_routes``), the hooks.

**Bootstrap.** No copy yet: ask the home's ``/sync/status`` (its bank id and name — a demo is never published, so it
is never copied), fetch the whole pack (``/sync/pack``) and make a new git repository from it under
``<root>/banks/<name>`` (``git_service.bootstrap_from_bundle_sync``; the name gets ``-copy`` when this machine
already has one), register it in ``banks.yaml`` under **the home's bank id** with ``replica: true``, and make it the
active bank. Every other bank on this machine is left as it was, and inactive. The marker
``$CICADA_HOME/sync/<bank key>/replica.json`` (``{home, bankId, seq, sha, appliedAt}``) is this machine's alone —
never in a bank, never sent.

**Follow.** A reader thread holds the home's ``/sync/events`` open and notes each ``version`` whose ``git_head`` is not
the copy's (and each ``sleep`` event, the home's frame for §3a); the follower wakes on it, or every
:data:`POLL_S` seconds by itself (``/sync/log``), and on the person's write (:func:`wait_for_seq`). It asks
``/sync/pack?have=<copy's sha>``, and ``git_service.fast_forward_sync`` applies the bundle: ancestry checked here,
never a seq trusted alone; every file written atomically; then the page cache, ``bank_index`` and the words index
catch up at once, and the meaning index catches up in the background from the changed episode stems only.
Offline, it backs off (1 s doubling to :data:`BACKOFF_MAX_S`). A revoked token (401/403) stops it at once: nothing more
is fetched or sent until the token works again. A rewritten home (409 ``history_rewritten``) or a head that does not
descend from the copy stops it too and says so; only the person's "copy again" (:func:`recopy`) writes the home's
tree over the copy.

Nothing from the bundle reaches a log: only seqs, counts and timings.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from loguru import logger

from api.services import private_store

POLL_S = 10.0
BACKOFF_MAX_S = 60.0
READ_YOUR_WRITES_S = 2.0
MARKER = "replica.json"
TIMEOUT_S = 30.0
PACK_TIMEOUT_S = 600.0

#: What the follower is doing, for the Devices page and ``/sync/replica``.
STATES = ("starting", "copying", "following", "offline", "revoked", "home_rewritten", "diverged", "error", "no_token",
          "stopping")
TEXTS = {
    "starting": "Starting to follow the computer that holds your memory.",
    "copying": "Making this computer's copy of your memory.",
    "following": "This computer keeps a copy of your memory and follows its home.",
    "offline": "The computer that holds your memory is not reachable. Reading works from this copy; changes wait.",
    "revoked": "The computer that holds your memory no longer accepts this computer. Reading works from this copy; "
               "nothing more is fetched or sent.",
    "home_rewritten": "The history of your memory was rewritten on the computer that holds it. This copy stopped "
                      "following; choose \"Copy again\" once that computer publishes again.",
    "diverged": "This copy no longer matches the history of the computer that holds your memory. Choose \"Copy "
                "again\" to replace it.",
    "error": "This copy could not be updated just now; it tries again.",
    "stopping": "This computer no longer keeps a copy; its own memory opens when Cicada starts again.",
    "no_token": "This computer has no device code from the computer that holds your memory, so it does not copy or "
                "send anything. Pair it again from that computer's Devices page.",
}


#: The header :func:`request` sets when the home gave no answer: ``timeout`` (sent, may have landed) or
#: ``unreachable`` (never connected, nothing landed).
NO_ANSWER = "x-cicada-no-answer"


class HomeError(Exception):
    def __init__(self, status: int | None, body: dict | None = None):
        super().__init__(f"home answered {status}")
        self.status = status
        self.body = body or {}


@dataclass
class _State:
    status: str = "starting"
    seq: int = 0
    sha: str = ""
    home_seq: int | None = None
    bank_id: str | None = None
    applied_at: float | None = None
    last_contact: float | None = None
    last_apply: dict = field(default_factory=dict)
    home_sleep: dict | None = None
    home_frame: dict | None = None


_STATE = _State()
_COND = threading.Condition()
_WAKE = threading.Event()
_STOP = threading.Event()
_THREADS: list[threading.Thread] = []
_VECTORS_LOCK = threading.Lock()


# --- talking to the home ----------------------------------------------------------------------------------------------

def home_base(environ=os.environ) -> str:
    from api.services import runtime_layout

    return runtime_layout.replica_of(environ)


def _token(environ=os.environ) -> str:
    """The device token the home issued for this copy (``runtime_layout.replica_token``) — never
    ``CICADA_API_TOKEN`` or this computer's own master token."""
    from api.services import runtime_layout

    return runtime_layout.replica_token(environ)


class NoDeviceToken(Exception):
    """This copy holds no device token of its own: it sends nothing to the home (fail closed)."""


def request(method: str, path: str, *, body: bytes | None = None, headers: dict | None = None,
            timeout: float = TIMEOUT_S, to_file: Path | None = None, environ=os.environ,
            token: str | None = None, open_route: bool = False):
    """One request to the home with this copy's device token. ``(status, headers, body)``: body is decoded JSON (or
    the file path for ``to_file``). ``status`` None when the home was not reached. Never follows a redirect. Carried
    by ``sync_transport`` (direct first, the relay as fallback).

    ``token`` is the person's setup only (``PUT /sync/replica`` checking a token before it is saved); ``open_route``
    (the home's ``/pair``) sends no credential at all. Otherwise the token is :func:`_token` and nothing else; with
    none, nothing is sent (:class:`NoDeviceToken`)."""
    from api.services import runtime_layout

    try:
        base = home_base(environ)
    except ValueError:
        return None, {}, None
    h = {"Accept": "application/json", **(headers or {})}
    h.pop("Authorization", None)
    if not open_route:
        credential = token if token is not None else _token(environ)
        if not credential or not credential.startswith(runtime_layout.DEVICE_TOKEN_PREFIX):
            raise NoDeviceToken()
        h["Authorization"] = f"Bearer {credential}"
    # G132 phase 3b: one transport — direct to the home's address, the relay when that does not answer (and only
    # when the person set one; unset, this is the direct request exactly as before). A verified LAN address the app
    # found for the home is used first only when this backend may dial it (``sync_discovery``).
    from api.services import sync_discovery, sync_transport

    if not token and not open_route:
        base = sync_discovery.preferred_home_base(base)

    return sync_transport.request(base, method, path, body=body, headers=h, timeout=timeout, to_file=to_file)


def _json_or_raise(status, body):
    if status is None:
        raise HomeError(None)
    if not 200 <= status < 300:
        raise HomeError(status, body if isinstance(body, dict) else None)
    return body


# --- where the copy lives ---------------------------------------------------------------------------------------------

def marker_path(memory_path: Path, *, create: bool = True) -> Path:
    from api.services import sync_publish

    return sync_publish.bank_dir(memory_path, create=create) / MARKER


def read_marker(memory_path: Path) -> dict | None:
    try:
        data = json.loads(private_store.read_text(marker_path(memory_path, create=False)))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_marker(memory_path: Path, data: dict) -> None:
    private_store.write_text(marker_path(memory_path), json.dumps(data))


def _settings():
    from api.config import get_settings

    return get_settings()


def copy_path() -> Path | None:
    """The active bank when it is this machine's copy (its marker names the home's bank), else None."""
    from api.services import bank_registry

    root = Path(_settings().memory_root)
    try:
        name, path = bank_registry.current_active(root)
    except Exception:  # noqa: BLE001
        return None
    record = (bank_registry.load_registry(root).get("banks") or {}).get(name) or {}
    if not (isinstance(record, dict) and record.get("replica")):
        return None
    return path if read_marker(path) is not None else None


#: Held by "Stop keeping a copy" (removing `replica_of` and reopening the previous bank) and by the follower's first
#: copy and every apply while they write: the follower checks `replica_of` again under it, so a stop that lands
#: between its check and its write never sees the copy made active again (review of #567).
MODE_LOCK = threading.Lock()


class NoLongerACopy(Exception):
    """`replica_of` was removed while the follower was on its way to write: it writes nothing."""


def _still_a_copy() -> None:
    from api.services import runtime_layout

    if not runtime_layout.is_replica():
        _set(status="stopping")
        raise NoLongerACopy()


def stop_keeping_a_copy(root: Path) -> str | None:
    """`DELETE /sync/replica`: remove `replica_of` and reopen the previous bank, as one step under :data:`MODE_LOCK`."""
    from api.services import runtime_layout

    with MODE_LOCK:
        private_store.unlink(private_store.home(runtime_layout.REPLICA_FILE), missing_ok=True)
        return leave_copy(root)


def leave_copy(root: Path) -> str | None:
    """Outside replica mode the copy is never the active bank (review of #567): it would run Sleep and capture and
    drift from its home. When the active bank is a copy, switch back to the bank this computer had open before it kept
    one (the marker's ``previous``), else the first bank that is not a copy, else the legacy default at the root.
    The copy stays on disk, inactive, and is never written. Returns the bank switched to, or None when nothing moved."""
    from api.services import bank_registry

    root = Path(root)
    if not bank_registry.registry_path(root).exists():
        return None
    registry = bank_registry.load_registry(root)
    banks = registry.get("banks") or {}
    active = registry.get("active")
    record = banks.get(active)
    if not (isinstance(record, dict) and record.get("replica")):
        return None
    copy_dir = root / bank_registry.BANKS_SUBDIR / str(active)
    previous = (read_marker(copy_dir) or {}).get("previous") or record.get("previous")

    def usable(name) -> bool:
        rec = banks.get(name)
        return isinstance(rec, dict) and not rec.get("replica")

    target = previous if usable(previous) else next((n for n in banks if usable(n)), None)
    if target is None:
        registry["active"] = bank_registry.DEFAULT_BANK   # the root's own memory, as on a fresh install
        bank_registry.save_registry(root, registry)
        target = bank_registry.DEFAULT_BANK
    else:
        bank_registry.activate_bank(root, target)
    logger.info("replica: this computer no longer keeps a copy; its own memory is active again")
    return target


def _free_name(root: Path, wanted: str) -> str:
    from api.services import bank_registry

    banks = bank_registry.load_registry(root).get("banks") or {}
    slug = bank_registry.sanitize_id(wanted) if hasattr(bank_registry, "sanitize_id") else wanted
    for candidate in (slug, f"{slug}-copy", *(f"{slug}-copy-{i}" for i in range(2, 100))):
        if candidate not in banks and not (root / bank_registry.BANKS_SUBDIR / candidate).exists():
            return candidate
    raise RuntimeError("no free name for the copy")


def _fetch_pack(have: str | None, folder: Path) -> tuple[Path | None, dict, dict]:
    """``(bundle path or None when nothing is new, headers, timings)``."""
    target = folder / "pack.bundle"
    query = f"?have={have}" if have else ""
    t0 = time.perf_counter()
    status, headers, body = request("GET", f"/sync/pack{query}", to_file=target, timeout=PACK_TIMEOUT_S)
    total = (time.perf_counter() - t0) * 1000
    timings = {"packMs": round(total, 1)}
    build = headers.get("X-Cicada-Build-Ms") or headers.get("x-cicada-build-ms")
    if build:
        timings["bundleMs"] = float(build)
        timings["transferMs"] = round(max(0.0, total - float(build)), 1)
    if status == 204:
        return None, headers, timings
    if status != 200:
        raise HomeError(status, body if isinstance(body, dict) else None)
    timings["bytes"] = target.stat().st_size
    return target, headers, timings


def bootstrap() -> Path:
    """The first copy (see the module docstring). Returns the copy's path."""
    from api.services import bank_registry, git_service, replica_guard

    _set(status="copying")
    status, _h, frame = request("GET", "/sync/status")
    frame = _json_or_raise(status, frame)
    bank_id = frame.get("bankId")
    name = frame.get("bank") or "memory"
    if not bank_id:
        raise HomeError(status, {"code": "no_bank_id"})
    root = Path(_settings().memory_root)
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="cicada-copy-"))
    os.chmod(folder, 0o700)
    t0 = time.perf_counter()
    try:
        bundle, headers, timings = _fetch_pack(None, folder)
        if bundle is None:
            raise HomeError(204, {"code": "empty_history"})
        registry = bank_registry.load_registry(root)
        # Review of #566: a first copy cut short (registered, no marker yet) is taken up again — the same bank under the
        # same id — never a second "-copy" of it.
        slug = next((n for n, r in (registry.get("banks") or {}).items()
                     if isinstance(r, dict) and r.get("replica") and r.get("id") == bank_id), None)
        slug = slug or _free_name(root, str(name))
        target = root / bank_registry.BANKS_SUBDIR / slug
        with MODE_LOCK, replica_guard.applying():
            _still_a_copy()
            if (target / ".git").exists():
                head = git_service.fast_forward_sync(target, bundle, rewrite=True)["head"]
            else:
                shutil.rmtree(target, ignore_errors=True)
                head = git_service.bootstrap_from_bundle_sync(target, bundle)
            bank_registry.ensure_derived_excluded(target)
            registry = bank_registry.load_registry(root)
            # The bank this computer had open before it kept a copy: the one it goes back to when it stops (review
            # of #567) — never the copy, which only follows its home.
            earlier = (registry.get("banks") or {}).get(slug)
            previous = earlier.get("previous") if isinstance(earlier, dict) else registry.get("active")
            if previous == slug:
                previous = None
            registry.setdefault("banks", {})[slug] = {
                "legacy": False, "created": date.today().isoformat(),
                "description": "A copy of the memory another of your computers holds", "id": bank_id,
                "replica": True, "previous": previous,
            }
            bank_registry.save_registry(root, registry)
            bank_registry.activate_bank(root, slug)
        seq = int(headers.get("X-Cicada-Seq") or headers.get("x-cicada-seq") or 0)
        _write_marker(target, {"home": _host(), "bankId": bank_id, "seq": seq, "sha": head,
                               "appliedAt": time.time(), "previous": previous,
                               "purged": int(frame.get("purged") or 0)})
        _index_after(target, changed=None)
        timings["bootstrapMs"] = round((time.perf_counter() - t0) * 1000, 1)
        _set(status="following", seq=seq, sha=head, bank_id=bank_id, applied_at=time.time(), last_apply=timings,
             home_frame=frame)
        logger.info(f"replica: first copy at seq {seq} ({timings.get('bytes', 0)} bytes, "
                    f"{timings['bootstrapMs']:.0f} ms)")
        return target
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _host() -> str:
    from api.services import tool_client

    try:
        return tool_client.host_of(home_base())
    except ValueError:
        return ""


def _index_after(memory_path: Path, *, changed: list[str] | None) -> float:
    """The words index at once (``ensure_fresh`` inline), the meaning index in the background — the changed episode
    stems only (``changed`` None: the first copy, whose meaning index builds as it does on any start). The FTS ms."""
    from api.services import search_index

    t0 = time.perf_counter()
    try:
        search_index.ensure_fresh(memory_path, wait=True, max_age_s=0)   # never the cached "fresh a moment ago"
    except Exception:  # noqa: BLE001 — a derived index never fails an apply
        pass
    fts_ms = (time.perf_counter() - t0) * 1000
    if changed:
        stems = [Path(p).stem for p in changed if private_store.is_rel(p, "ep_")]
        pages = any(p.startswith("entities/") for p in changed)
        if stems or pages:
            threading.Thread(target=_vectors, args=(memory_path, stems, pages), name="cicada-replica-vectors",
                             daemon=True).start()
    return fts_ms


def _vectors(memory_path: Path, stems: list[str], pages: bool) -> None:
    if not _VECTORS_LOCK.acquire(blocking=False):
        return   # one at a time; the next apply catches what this one would have
    try:
        from api.services.vector_index import SqliteVecIndexer

        indexer = SqliteVecIndexer(memory_path, defer_model_switch=True)
        if stems:
            indexer.index_episode_stems(stems)
        if pages:
            from api.services import sleep_cycle

            sleep_cycle._sync_vector_indexes(memory_path)   # noqa: SLF001 — unchanged text is skipped by its hash
    except Exception as exc:  # noqa: BLE001 — the meaning index is derived; recall falls back to words
        logger.info(f"replica: meaning index catch-up skipped ({type(exc).__name__})")
    finally:
        _VECTORS_LOCK.release()


class Promoted(Exception):
    """G132 phase 2: the history names this computer the home; it is starting again as the home."""


def apply_once(*, rewrite: bool = False) -> dict:
    """One catch-up: ask for what is new since the copy's head and apply it. Returns the timings (empty when nothing
    was new). Raises :class:`HomeError` on the home's refusal or absence."""
    from api.services import git_service, replica_guard

    mp = copy_path()
    if mp is None:
        bootstrap()
        return dict(_STATE.last_apply)
    from api.services import sync_service

    marker = read_marker(mp) or {}
    # Review of #566: an apply cut short (the process killed, a restart, a git refusal) is finished before anything
    # else, and what the copy asks for is its own HEAD — never a marker that may lag it.
    with replica_guard.applying():
        git_service.finish_interrupted_apply_sync(mp)
    head = sync_service.git_head(mp) or marker.get("sha") or None
    have = None if rewrite else head
    folder = Path(tempfile.mkdtemp(prefix="cicada-ff-"))
    os.chmod(folder, 0o700)
    try:
        try:
            bundle, headers, timings = _fetch_pack(have, folder)
        except HomeError as exc:
            if exc.status == 404 and (exc.body or {}).get("code") == "unknown_base" and not rewrite:
                return _copy_again_if_purged(mp) or _reconcile(mp, folder, exc)
            raise
        seq = int(headers.get("X-Cicada-Seq") or headers.get("x-cicada-seq") or marker.get("seq") or 0)
        if bundle is None:
            if head and (marker.get("sha") != head or marker.get("seq") != seq):
                _write_marker(mp, {**marker, "seq": seq, "sha": head, "appliedAt": time.time()})
            _set(status="following", seq=seq, sha=head or "", home_seq=seq, last_contact=time.time())
            _after(mp, seq)
            return {}
        t0 = time.perf_counter()
        try:
            with MODE_LOCK, replica_guard.applying():
                _still_a_copy()
                out = git_service.fast_forward_sync(mp, bundle, expect=headers.get("X-Cicada-Head") or None,
                                                    rewrite=rewrite)
        except git_service.NotFastForward as exc:
            return _copy_again_if_purged(mp) or _reconcile(mp, folder, exc, bundle=bundle)
        except (NoLongerACopy, git_service.DirtyCopy):
            raise
        except Exception:
            _give_back(have, bundle, headers)
            raise
        timings["applyMs"] = round((time.perf_counter() - t0) * 1000, 1)
        timings["files"] = len(out["changed"]) + len(out["removed"])
        timings["ftsMs"] = round(_index_after(mp, changed=out["changed"]), 1)
        _write_marker(mp, {**marker, "seq": seq, "sha": out["head"], "appliedAt": time.time()})
        _set(status="following", seq=seq, sha=out["head"], home_seq=seq, applied_at=time.time(),
             last_contact=time.time(), last_apply=timings)
        _refresh_frame()
        _after(mp, seq)
        return timings
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _give_back(have: str | None, bundle: Path, headers: dict) -> None:
    """An apply that failed part-way tries again in a second, and the bundle it held may be the only one: a home that is
    asleep left it with the relay and sends no other until it wakes (dev CI, 21 Dec: a copy stayed behind for good after
    one error). The link keeps it for the next try. Never raises."""
    from api.services import sync_transport

    try:
        link = sync_transport._link()   # noqa: SLF001
        if link is not None and have:
            link.keep_again(have, bundle, headers)
    except Exception as exc:  # noqa: BLE001
        logger.info(f"replica: the bundle was not kept for the next try ({type(exc).__name__})")


def _where(exc: BaseException) -> str:
    """``file.py:line`` of Cicada's own innermost frame: enough to find a fault once seen, nothing of the memory."""
    at = "?"
    for frame in traceback.extract_tb(exc.__traceback__):
        if f"{os.sep}api{os.sep}" in frame.filename and "site-packages" not in frame.filename:
            at = f"{os.path.basename(frame.filename)}:{frame.lineno}"
    return at


def _after(mp: Path, seq: int) -> None:
    """G132 phase 2, after every catch-up: tell the home how far this copy is (and where it is reached, and the key it
    signs with), and read the history's hand-off record — a record naming this computer makes it the home."""
    _announce(seq)
    _refresh_frame()
    from api.services import home_move

    if home_move.after_apply(mp) == "promoted":
        raise Promoted()


_ANNOUNCED: list = [None, 0.0]
ANNOUNCE_EVERY_S = 60.0
#: The counts of what this computer holds and has not sent, as the home last heard them (B3).
_ANNOUNCED_UNSENT: list = [None]


def _unsent() -> dict:
    """What this computer still holds for the home — its transactions and the captures its hooks could not deliver —
    as ``{waiting, held, rejected}``: counts only (``device_unsent`` keeps them at the home)."""
    from api.hooks import hook_client
    from api.services import runtime_layout, tx_outbox

    tx = tx_outbox.counts()
    hooks = hook_client.spool_module().counts(runtime_layout.cicada_home())
    return {k: int(tx.get(k) or 0) + int(hooks.get(k) or 0) for k in ("waiting", "held", "rejected")}


def _announce(seq: int | None, *, force: bool = False) -> None:
    now = time.monotonic()
    try:
        unsent = _unsent()
    except Exception:  # noqa: BLE001 — a count is never worth a missed announcement
        unsent = None
    if (not force and _ANNOUNCED[0] == seq and now - _ANNOUNCED[1] < ANNOUNCE_EVERY_S
            and unsent == _ANNOUNCED_UNSENT[0]):
        return
    mp = copy_path()
    if mp is None:
        return
    from api.services import home_move

    try:
        body = home_move.announce_body(mp, seq)
        if unsent is not None:
            body["unsent"] = unsent
        status, _h, answer = request("POST", "/sync/devices/me", body=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, timeout=10)
    except (NoDeviceToken, Exception):  # noqa: BLE001 — told again on the next catch-up
        return
    if status is not None and 200 <= status < 300:
        _ANNOUNCED[0], _ANNOUNCED[1] = seq, now
        _ANNOUNCED_UNSENT[0] = unsent
        digest = (answer or {}).get("registry") if isinstance(answer, dict) else None
        if digest and digest != home_move.registry_digest(home_move.load_mirror(mp)):
            home_move._refresh_mirror(mp)   # noqa: SLF001 — a device joined, moved or registered its key
        _carry_out_update(answer)
        try:
            from api.config import get_settings
            from api.services import device_setup

            if device_setup.carry_out_check(answer, get_settings()):
                _announce(seq, force=True)    # the new list, at once rather than at the next minute
        except Exception:  # noqa: BLE001 — Check again is never worth a missed catch-up
            pass
        if _take_keys(answer):
            _announce(seq, force=True)        # the new hints, at once
        _take_jobs(answer)


def _take_jobs(answer) -> bool:
    """G252: the home asked this computer to run a job (or cancelled one). Cancels are carried out at once; waiting
    jobs are taken with this copy's own token and each runs in its own thread (its own switch, caps and sandbox
    decide, `device_jobs.remote.run_taken`), so the announce loop never waits on a test."""
    jobs = (answer or {}).get("jobs") if isinstance(answer, dict) else None
    if not isinstance(jobs, dict):
        return False
    try:
        from api.services.device_jobs import remote as job_remote

        job_remote.cancel_from_home(jobs.get("cancel"))
        if not jobs.get("waiting"):
            return False
        status, _h, body = request("POST", "/sync/devices/me/jobs", body=b"{}",
                                   headers={"Content-Type": "application/json"}, timeout=10)
        if status is None or not 200 <= status < 300 or not isinstance(body, dict):
            return False
        for spec in body.get("jobs") or []:
            if isinstance(spec, dict):
                threading.Thread(target=job_remote.run_taken, args=(spec, _fetch_job_archive, _post_job_result),
                                 name="device-job-remote", daemon=True).start()
        return True
    except Exception as exc:  # noqa: BLE001 — told again on the next announce
        logger.info(f"device jobs: not taken ({type(exc).__name__})")
        return False


def _fetch_job_archive(job_id: str, dest: Path) -> bool:
    status, _h, _body = request("GET", f"/sync/devices/me/jobs/{job_id}/archive", to_file=dest, timeout=300)
    return status is not None and 200 <= status < 300 and dest.is_file()


def _post_job_result(job_id: str, result: dict) -> None:
    import json as _json

    keep = {k: result.get(k) for k in ("state", "exit", "seconds", "command", "step", "failed", "tail",
                                       "output_bytes", "why", "words", "outcome",
                                       # machine_sync's read kind: located quotes and the answer's fields only
                                       "findings", "answer", "stopped", "calls") if result.get(k) is not None}
    for _attempt in range(3):
        status, _h, _b = request("POST", f"/sync/devices/me/jobs/{job_id}/result",
                                 body=_json.dumps(keep).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, timeout=30)
        if status is not None and (200 <= status < 300 or status == 404):
            return
        time.sleep(10)


def _take_keys(answer) -> bool:
    """2026-11-30: the person changed this computer's API keys on the main machine. Ask for the changes with this
    copy's own token (``POST /sync/devices/me/keys``) and carry them out (``device_keys.apply``: checked with the
    provider, saved only when not refused, nothing when "main may manage my keys" is off here). Never logs a key."""
    keys = (answer or {}).get("keys") if isinstance(answer, dict) else None
    if not isinstance(keys, dict) or not keys.get("waiting"):
        return False
    try:
        from api.services import device_keys

        if not device_keys.managed():
            return False
        status, _h, body = request("POST", "/sync/devices/me/keys", body=b"{}",
                                   headers={"Content-Type": "application/json"}, timeout=10)
        if status is None or not 200 <= status < 300 or not isinstance(body, dict):
            return False
        import asyncio

        from api.config import get_settings

        done = asyncio.run(device_keys.apply(body.get("changes") or [], get_settings()))
        logger.info(f"device keys: {done['set']} set, {done['removed']} removed, {done['refused']} refused")
        return True
    except Exception as exc:  # noqa: BLE001 — told again on the next press
        logger.info(f"device keys: not taken ({type(exc).__name__})")
        return False


UPDATE_HANDLED_FILE = "update_handled"


def _carry_out_update(answer) -> None:
    """2026-11-30: the person pressed Update for this computer on the main machine's Devices row. Start this install's
    own updater (``build_info.run_updater``), once per press: the press's time is kept in
    ``$CICADA_HOME/sync/update_handled`` so a restart the update itself causes does not start it again."""
    req = ((answer or {}).get("update") or {}).get("requestedAt") if isinstance(answer, dict) else None
    if not isinstance(req, (int, float)) or isinstance(req, bool):
        return
    from api.services import build_info

    path = private_store.home("sync", UPDATE_HANDLED_FILE)
    try:
        if float(private_store.read_text(path).strip()) == float(req):
            return
    except (OSError, ValueError):
        pass
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        private_store.write_text(path, repr(float(req)))
    except OSError:
        return   # unable to remember it: never risk starting the updater on every announcement
    started = build_info.run_updater()
    logger.info(f"replica: the main machine asked for an update; this computer's updater {'started' if started else 'could not start'}")


def _reconcile(mp: Path, folder: Path, exc: Exception, *, bundle: Path | None = None) -> dict:
    """The home's history does not contain this copy's head. A newer home (a take-over) whose take-over point this copy
    holds: what this copy has past that point is set aside, offered back, and the copy takes the home's history
    (``home_move.reconcile``). Anything else stays the person's "Copy again"."""
    from api.services import home_move, sync_service

    headers: dict = {}
    if bundle is None:
        bundle, headers, _t = _fetch_pack(None, folder)
        if bundle is None:
            raise exc
    with MODE_LOCK:
        _still_a_copy()
        summary = home_move.reconcile(mp, bundle)
    if summary is None:
        raise exc
    head = sync_service.git_head(mp) or ""
    seq = int(headers.get("X-Cicada-Seq") or headers.get("x-cicada-seq") or 0) or _first_parent_count(mp)
    marker = read_marker(mp) or {}
    _write_marker(mp, {**marker, "seq": seq, "sha": head, "appliedAt": time.time()})
    _index_after(mp, changed=None)
    _set(status="following", seq=seq, sha=head, home_seq=seq, applied_at=time.time(), last_contact=time.time())
    _flush_outbox()
    return {"setAside": summary}


def _copy_again_if_purged(mp: Path) -> dict | None:
    """Ruling 98 (2): the home emptied Recently Deleted and rewrote its history. This copy still holds the old one, so
    it is thrown away whole — its objects, its set-aside refs, its indexes — and the home is copied again. Never a
    reconcile: that would set the old history aside and keep it. ``None`` when the home did not purge."""
    status, _h, frame = request("GET", "/sync/status")
    if status != 200 or not isinstance(frame, dict):
        return None
    home_gen = int(frame.get("purged") or 0)
    marker = read_marker(mp) or {}
    if home_gen <= int(marker.get("purged") or 0):
        return None
    from api.services import hard_delete, replica_guard, sleep_local, training_record

    try:
        before = hard_delete.pages_in_history(mp)
    except Exception:  # noqa: BLE001 - a history that cannot be read: the copy is still made again
        before = set()
    with MODE_LOCK, replica_guard.applying():
        _still_a_copy()
        training_record.forget_bank(mp)     # this copy was never told what went: its own calls go whole (G283)
        shutil.rmtree(mp, ignore_errors=True)
        with private_store.raw("drops the last copy's Sleep change records"):
            shutil.rmtree(sleep_local.bank_dir(mp, create=False) / "changes", ignore_errors=True)
    target = bootstrap()
    _write_marker(target, {**(read_marker(target) or {}), "purged": max(home_gen, int((read_marker(target) or {})
                                                                                  .get("purged") or 0))})
    try:
        gone = before - hard_delete.pages_in_history(target) if before else set()
    except Exception:  # noqa: BLE001
        gone = set()
    hard_delete.clean_copy(target, gone)
    logger.info(f"replica: the home emptied Recently Deleted; copied again (generation {home_gen})")
    return {"copiedAgain": home_gen}


def _first_parent_count(mp: Path) -> int:
    """A commit's seq is its first-parent position from the root (``sync_log``): counted here, a read."""
    import subprocess

    try:
        out = subprocess.run(["git", "rev-list", "--first-parent", "--count", "HEAD"], cwd=str(mp),
                             capture_output=True, timeout=60).stdout.decode().strip()
        return int(out or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def recopy() -> dict:
    """The person's "copy again" after the home's history changed: the home's whole tree over the copy."""
    timings = apply_once(rewrite=True)
    return timings


#: The home's schedule, engine label and name change rarely, and its Sleep state arrives on its own `sleep` events:
#: the whole frame is asked again at most this often (asking costs the home a primer check).
FRAME_EVERY_S = 60.0
_FRAME_AT = [0.0]


def _refresh_frame(force: bool = False) -> None:
    if not force and time.monotonic() - _FRAME_AT[0] < FRAME_EVERY_S:
        return
    _FRAME_AT[0] = time.monotonic()
    try:
        status, _h, frame = request("GET", "/sync/status", timeout=10)
    except NoDeviceToken:
        return
    if status == 200 and isinstance(frame, dict):
        _set(home_frame=frame)
    # G132 phase 2: the group's registry, so this copy can verify a hand-off record, reach a new home, and — if its
    # home is lost — take over and still accept the other devices.
    mp = copy_path()
    if mp is not None:
        from api.services import home_move

        home_move._refresh_mirror(mp)   # noqa: SLF001
        home_move.pull_keys()           # so a write sent again after a take-over is applied once there too


# --- state, waking and waiting ----------------------------------------------------------------------------------------

def _set(**changes) -> None:
    with _COND:
        for k, v in changes.items():
            setattr(_STATE, k, v)
        _COND.notify_all()


def state() -> dict:
    """What the Devices page and ``GET /sync/replica`` show: words, seqs, counts — never a body."""
    with _COND:
        s = _STATE
        behind = (s.home_seq - s.seq) if isinstance(s.home_seq, int) and s.home_seq >= s.seq else None
        return {"status": s.status, "text": TEXTS.get(s.status, ""), "seq": s.seq, "homeSeq": s.home_seq,
                "behind": behind, "bankId": s.bank_id, "appliedAt": _iso(s.applied_at),
                "lastContact": _iso(s.last_contact), "lastApply": dict(s.last_apply)}


def _iso(t: float | None) -> str | None:
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def seq() -> int:
    with _COND:
        return _STATE.seq


def wake() -> None:
    _WAKE.set()


def wait_for_seq(target: int | None, timeout: float = READ_YOUR_WRITES_S) -> bool:
    """Read-your-writes: nudge the follower and wait until the copy reaches ``target`` (at most ``timeout``)."""
    if not isinstance(target, int):
        return False
    wake()
    deadline = time.monotonic() + timeout
    with _COND:
        while _STATE.seq < target:
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            _COND.wait(left)
    return True


def home_sleep() -> dict | None:
    with _COND:
        return dict(_STATE.home_sleep) if _STATE.home_sleep else (
            dict((_STATE.home_frame or {}).get("sleep") or {}) or None)


def home_frame() -> dict | None:
    with _COND:
        return dict(_STATE.home_frame) if _STATE.home_frame else None


# --- the threads ------------------------------------------------------------------------------------------------------

def _events_reader() -> None:
    """Hold the home's ``/sync/events`` open: a ``version`` whose ``git_head`` is not the copy's wakes the follower;
    a ``sleep`` event is the home's frame (§3a). Reconnects with backoff; a 401/403 waits long."""
    import urllib.error
    import urllib.request

    from api.services import runtime_layout

    delay = 1.0
    while not _STOP.is_set():
        door = _watch_door()
        if door == "watched":
            delay = 1.0
            _STOP.wait(0.5)       # never a tight loop on a door that hangs up at once
            continue
        try:
            base = home_base()
        except ValueError:
            _STOP.wait(BACKOFF_MAX_S)
            continue
        token = _token()
        if not token:
            _set(status="no_token")          # fail closed: nothing is sent without this copy's own device token
            _STOP.wait(BACKOFF_MAX_S)
            continue
        req = urllib.request.Request(f"{base}/sync/events", headers={
            "Authorization": f"Bearer {token}", "Accept": "text/event-stream"})
        try:
            with runtime_layout.opener().open(req, timeout=45) as resp:
                delay = 1.0
                event = None
                for raw in resp:
                    if _STOP.is_set():
                        return
                    line = raw.decode("utf-8", "replace").rstrip("\n")
                    if line.startswith("event: "):
                        event = line[7:].strip()
                    elif line.startswith("data: ") and event:
                        _on_event(event, line[6:])
                    elif not line:
                        event = None
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                _set(status="revoked")
                _STOP.wait(BACKOFF_MAX_S)
                continue
        except Exception:  # noqa: BLE001 — offline, a reset, a timeout: try again
            pass
        # A copy with a door route looks again soon: the follower may have moved to the door meanwhile.
        _STOP.wait(min(delay, 5.0) if door == "possible" else delay)
        delay = min(delay * 2, BACKOFF_MAX_S)


def _watch_door() -> str:
    """Ruling 51f: while the home's door is this copy's route, hold a watch on it — each commit wakes the follower at
    once, the way ``/sync/events`` does on the configured address. ``watched`` (it ran until the door hung up),
    ``possible`` (a door route is known but not the one in use), or ``none``."""
    from api.services import sync_door, sync_routes

    try:
        try:
            base = home_base()
        except ValueError:
            base = None
        routes, target = sync_routes.home_routes(base, relay=False)
        doors = [r for r in routes if r.carrier == "door"]
        if target is None or not doors:
            return "none"
        active = next((r for r in doors if r.key == sync_routes.BOOK.active), None)
        identity = sync_door.own_identity()
        if active is None or identity is None:
            return "possible"
        conn = sync_door.connect(active.host, active.port, target, identity, timeout=active.connect_s,
                                 on_routes=sync_routes.learn, dial=active.dial)
    except Exception:  # noqa: BLE001 — the door did not answer: the follower's next request moves on
        return "possible"

    def on_head(head):
        with _COND:
            _STATE.last_contact = time.time()
            known = _STATE.sha
        if head and head != known:
            _NOTIFIED[0] = time.perf_counter()
            wake()

    sync_door.watch(conn, on_head, _STOP)
    return "watched"


def _on_event(event: str, data: str) -> None:
    try:
        payload = json.loads(data)
    except ValueError:
        return
    if event == "version":
        head = ((payload or {}).get("components") or {}).get("git_head")
        with _COND:
            _STATE.last_contact = time.time()
            known = _STATE.sha
        if head and head != known:
            _NOTIFIED[0] = time.perf_counter()
            wake()
    elif event == "sleep" and isinstance(payload, dict):
        _set(home_sleep=payload, last_contact=time.time())


#: When the last ``git_head`` notice arrived (the notify leg of a fast-forward's timing).
_NOTIFIED: list[float | None] = [None]


def _follower() -> None:
    delay = 1.0
    offline_since: float | None = None
    asked_peers_at = 0.0
    while not _STOP.is_set():
        from api.services import runtime_layout

        if not runtime_layout.is_replica():
            # "Stop keeping a copy" removed `replica_of` while this backend runs: it follows nothing more (and never
            # copies the memory again) until it starts again in its own mode.
            _set(status="stopping")
            return
        try:
            notified = _NOTIFIED[0]
            timings = apply_once()
            _flush_outbox()
            _flush_hook_spool()
            _announce(seq())      # what is left (or that nothing is) is said to the home at once (B3)
            if timings and notified is not None:
                timings["sinceNoticeMs"] = round((time.perf_counter() - notified) * 1000, 1)
                _NOTIFIED[0] = None
            delay = 1.0
            wait = POLL_S
            offline_since = None
        except Promoted:
            return                      # G132 phase 2: this computer is the home now; it is starting again as one
        except NoDeviceToken:
            _set(status="no_token")
            wait = BACKOFF_MAX_S
        except NoLongerACopy:
            return                      # "Stop keeping a copy" landed mid-way: nothing written, nothing more followed
        except HomeError as exc:
            code = (exc.body or {}).get("code")
            if exc.status in (401, 403):
                _set(status="revoked")
                wait = BACKOFF_MAX_S
            elif exc.status == 409 and code == "history_rewritten":
                _set(status="home_rewritten")
                wait = BACKOFF_MAX_S
            elif exc.status == 404 and code == "unknown_base":
                _set(status="diverged")
                wait = BACKOFF_MAX_S
            elif exc.status == 404:
                # G132 phase 2: the computer it follows no longer shares this memory — it moved, or that computer
                # follows another now. Treated as away: the group is asked who holds it.
                _set(status="offline")
                wait, delay = delay, min(delay * 2, BACKOFF_MAX_S)
            elif exc.status is None:
                _set(status="offline")
                wait, delay = delay, min(delay * 2, BACKOFF_MAX_S)
            else:
                _set(status="error")
                wait, delay = delay, min(delay * 2, BACKOFF_MAX_S)
        except Exception as exc:  # noqa: BLE001 — never a crash: say so and try again
            from api.services import git_service

            status = "diverged" if isinstance(exc, (git_service.NotFastForward, git_service.DirtyCopy)) else "error"
            logger.warning(f"replica: catch-up failed ({type(exc).__name__} at {_where(exc)})")
            _set(status=status)
            wait, delay = (BACKOFF_MAX_S, delay) if status == "diverged" else (delay, min(delay * 2, BACKOFF_MAX_S))
        if _STATE.status == "offline":
            # G132 phase 2: a home that stays away may have been replaced (a take-over elsewhere): ask the group.
            from api.services import home_move

            now = time.monotonic()
            offline_since = offline_since or now
            wait_s = home_move.peer_after_offline_s()
            if now - offline_since >= wait_s and now - asked_peers_at >= min(30.0, wait_s):
                asked_peers_at = now
                mp = copy_path()
                try:
                    if mp is not None and home_move.find_home(mp):
                        delay, wait, offline_since = 1.0, 0.0, None
                except Exception as exc:  # noqa: BLE001
                    logger.info(f"replica: asking the group skipped ({type(exc).__name__})")
        if _STATE.status in ("revoked", "home_rewritten", "diverged", "no_token"):
            _STOP.wait(wait)          # stopped: only time (or the person) brings it back
            continue
        _WAKE.wait(wait)
        _WAKE.clear()


def _flush_outbox() -> None:
    """The home answered: what waits in the outbox goes now, oldest first (``tx_outbox``'s rules)."""
    from api.services import tx_outbox

    try:
        if tx_outbox.entries():
            tx_outbox.flush(send, deadline_s=20.0)
    except Exception as exc:  # noqa: BLE001 — a flush is retried on the next contact
        logger.info(f"replica: outbox flush skipped ({type(exc).__name__})")


#: The routes a copy's follower sends from the hooks' spool: a session and a per-turn post. A local capture's path
#: (``/capture/transcript``, written before this computer kept a copy) names a file the home cannot read.
HOOK_SPOOL_ROUTES = frozenset({"/capture/session", "/capture/turn"})


def _flush_hook_spool(*, base: str | None = None, banks=(), environ=None) -> None:
    """The home answered: the captures the hooks on this computer could not deliver go now (B3, 2026-11-24) — through
    this backend's own transport (direct to the home, its door or the relay, ``request``), not the hook's one direct
    request, and without waiting for another session to end here. ``hook_spool``'s rules: oldest first, a post the home
    only accepted waits for its write's confirmation, a refusal for good is counted (never silent).

    **A session follows its bank, not the address** it was captured for: an entry goes when its target is this home's
    address, or names the bank this copy follows (the home moved), and one for another bank waits for its own
    server. ``base`` / ``banks`` / ``environ`` are for the computer that has just become the home
    (``home_move.drain_own_spool``): the same entries for its own bank go to its own backend."""
    from api.hooks import hook_client
    from api.services import runtime_layout

    env = os.environ if environ is None else environ
    try:
        spool = hook_client.spool_module()
        home = runtime_layout.cicada_home(env)
        if not spool.pending(home):
            return

        def one(route: str, body: dict):
            status, _h, answer = request("POST", route, body=json.dumps(hook_client.with_unsent(home, body)).encode(
                "utf-8"), headers={"Content-Type": "application/json"}, timeout=20, environ=env)
            if status is None:
                return None, ""
            return status, json.dumps(answer) if isinstance(answer, (dict, list)) else ""

        def size_of(path, fallback: int) -> int:
            try:
                return Path(path or "").stat().st_size
            except (OSError, ValueError):
                return fallback

        # Only what was kept for THIS computer's home goes: a session kept while this machine pointed at another
        # server waits for that one (D1, G202), as it does when a hook flushes — unless it was kept for this bank.
        if base is None:
            try:
                base = runtime_layout.replica_of(env)
            except ValueError:
                base = None
            followed = _STATE.bank_id
            if not followed and (mp := copy_path()) is not None:
                followed = (read_marker(mp) or {}).get("bankId")
            banks = (followed,) if isinstance(followed, str) and followed else ()
        spool.flush(home, one, deadline=time.monotonic() + 25.0, keep=hook_client.keep, size_of=size_of, base=base,
                    only_routes=HOOK_SPOOL_ROUTES, banks=tuple(banks))
    except NoDeviceToken:
        _set(status="no_token")
    except Exception as exc:  # noqa: BLE001 — a flush is retried on the next contact
        logger.info(f"replica: capture spool flush skipped ({type(exc).__name__})")


def start() -> None:
    """Start the follower and the events reader (the backend's lifespan, replica mode only)."""
    if any(t.is_alive() for t in _THREADS):
        return
    _STOP.clear()
    if not _token():
        _set(status="no_token")
        logger.warning("replica: no device token for this copy; it follows and sends nothing until paired")
    mp = copy_path()
    if mp is not None:
        marker = read_marker(mp) or {}
        _set(seq=int(marker.get("seq") or 0), sha=str(marker.get("sha") or ""), bank_id=marker.get("bankId"),
             applied_at=marker.get("appliedAt"))
    _THREADS[:] = [threading.Thread(target=_follower, name="cicada-replica-follow", daemon=True),
                   threading.Thread(target=_events_reader, name="cicada-replica-events", daemon=True)]
    for t in _THREADS:
        t.start()


def stop(timeout: float = 2.0) -> None:
    _STOP.set()
    _WAKE.set()
    me = threading.current_thread()
    for t in _THREADS:
        if t is not me:
            t.join(timeout)
    _THREADS.clear()


# --- writes go to the home ------------------------------------------------------------------------------------------

def send(entry: dict) -> tuple[int | None, dict | None]:
    """``tx_outbox``'s sender: one transaction to the home, keyed by its id, naming the home's bank id. With no
    device token of this copy's own, nothing is sent: no answer (the entry waits), status ``no_token``."""
    try:
        return _send(entry)
    except NoDeviceToken:
        _set(status="no_token")
        return None, None


def _send(entry: dict, environ=os.environ) -> tuple[int | None, dict | None]:
    import base64

    headers = {"Idempotency-Key": entry["id"]}
    if entry.get("bankId"):
        headers["X-Cicada-Bank-Id"] = entry["bankId"]
    if entry.get("kind") == "tool":
        body = {k: entry.get(k) for k in ("tool", "arguments", "caller", "state", "surface", "options")}
        if entry.get("baseSeq") is not None:
            body["base_seq"] = entry["baseSeq"]
        from api.services import tool_client

        status, rheaders, answer = request("POST", "/tools/call", body=json.dumps(body).encode("utf-8"),
                                           headers={**headers, "Content-Type": "application/json"},
                                           timeout=tool_client.SLOW_TOOLS.get(entry.get("tool"), 60.0),
                                           environ=environ)
    else:
        path = entry["path"] + (f"?{entry['query']}" if entry.get("query") else "")
        if entry.get("contentType"):
            headers["Content-Type"] = entry["contentType"]
        status, rheaders, answer = request(entry["method"], path, body=base64.b64decode(entry.get("body") or ""),
                                           headers=headers, timeout=120, environ=environ)
        if isinstance(answer, dict):
            seq_header = {k.lower(): v for k, v in (rheaders or {}).items()}.get("x-cicada-seq")
            if seq_header and seq_header.isdigit():
                answer = {**answer, "_cicadaSeq": int(seq_header)}   # the home's head once this write committed
    if status in (401, 403):
        _set(status="revoked")       # stops at once: the follower and the outbox wait for a token that works
    elif status is not None:
        _set(last_contact=time.time())
    if status is None:
        return None, {"_noAnswer": (rheaders or {}).get(NO_ANSWER, "unreachable")}
    return status, answer if isinstance(answer, dict) else ({"raw": True} if answer else None)

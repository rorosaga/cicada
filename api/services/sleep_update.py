"""A long Sleep makes room for an update (ruling 127, G294).

An updater used to wait for the whole run, hours on a long night. Now it asks (:func:`ask`), the run stops where
everything it did is committed (before its next batch, or between two slices of the finishing pass), and it goes on by
itself: on the new version after the restart, or on this one when no update came.

**Not a pause of anybody's.** The record is the paused run's own (``sleep_paused``, reason ``update``) with one more
block, ``update``: what the run had left that a Continue does not carry. A person's Pause, a plan's limit and an engine's
failure keep their own reasons and never go on because of this module; a Pause pressed while the update goes in makes it
theirs (:func:`keep_paused`).

**Never a loop.** One version is let in once per run, at most :data:`MAX_UPDATES` a run, :data:`GAP_S` apart. No update
within :data:`HOLD_S` of the stop, however often an updater asks again: the run goes on. A start that dies before the run is reading again is tried :data:`MAX_TRIES`
times. A run that was reading again and died is an ordinary ``restart`` pause: this module never touches it.

**Between two versions.** ``FORMAT`` names what the record and the files beside it mean (:data:`CARRIED`). A version that
does not know the number starts nothing: the record stays a paused run the person can continue or end, and a scheduled
one is the next night's to read afresh. Nothing is lost by a refusal: what was read is filed, the rest still waits.

**Off, without a restart:** a file named :data:`OFF_FILE` in ``$CICADA_HOME``. No run stops for an update then, one that
already did goes on when its time comes, and updates wait for the run's end as they did before.

Together with the Continue route and ``sleep_autocontinue`` the only caller of ``run(continue_from=...)``.
"""
from __future__ import annotations

import dataclasses
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

#: Raise it when a version could misread what an older one left: a changed meaning in ``run.json``, ``finish_owed.json``
#: or the marks on the pages (``prose_owed``, ``repeats_owed``, ``repeats_checked``). A new key alone needs no new number.
FORMAT = 1
READS = frozenset({1})
#: The ``update`` block's own keys: what this run had done or left that the plain record does not say.
CARRIED = ("links_ran", "policy_ran", "prose_owed", "returned_saves", "finish_seen", "finish_failed", "spend", "options")

MAX_UPDATES = 3            # a run, so a day of many merges can't stop it again and again
GAP_S = 60 * 60            # between two of them
ASK_FRESH_S = 15 * 60      # three of the developer updater's turns: an updater that stopped asking is gone
HOLD_S = 15 * 60           # how long a stopped run waits for the update in all, however often an updater asks again
LAST_GO_S = 4 * 60         # an updater is told to go only with this much of it left, so the run never goes on under one
GO_ON_S = 60               # after a restart, before it goes on
AGAIN_S = 5 * 60           # something else was running: look again
MAX_TRIES = 3              # starts that never got to reading
MAX_AGE_S = 12 * 3600      # a Mac that slept longer than this in between: the person's to continue
JOB_ID = "sleep-update-continue"
OFF_FILE = "sleep-update-off"
HOLD_ID = "sleep-update"   # Caffeinate's hold while the run is stopped

SENTENCE = "An update is going in. Sleep goes on by itself afterwards."

_scheduler = None
_held_at = 0.0                 # when an updater was last told to go: a start under way then gives way to it
_asked: dict | None = None     # {"version", "at", "bank"}: this process's own, so a restart forgets it
_PROCESS = f"{os.getpid()}-{time.time_ns()}"


def bind(scheduler) -> None:
    global _scheduler
    _scheduler = scheduler


def _now() -> float:
    return time.time()


def off() -> bool:
    """Switched off on this computer (:data:`OFF_FILE`)."""
    from api.services.auth import cicada_home

    return (cicada_home() / OFF_FILE).exists()


# --------------------------------------------------------------------------- the updater's side


def ask(settings, version: str) -> dict:
    """``{"state", "why"}``. ``go``: nothing of Sleep is running, the updater may start. ``soon``: the run stops at its
    next step, ask again. ``wait``: not for this version now (``why``), so it waits for the run's end as it always did."""
    global _asked, _held_at
    from api.services import sleep_cycle, sleep_paused

    version = str(version or "").strip()[:80] or "unknown"
    memory_path = Path(settings.memory_path)
    state = sleep_cycle.get_sleep_state()
    if state.status != "running":
        rec = sleep_paused.get_paused(memory_path)
        if waiting(rec):
            if off():
                return {"state": "wait", "why": "off"}
            left = float(rec.get("paused_at_ts") or 0) + HOLD_S - _now()
            if left < LAST_GO_S:
                return {"state": "wait", "why": "used"}      # it has waited long enough: it goes on when its time comes
            _held_at = _now()
            block = dict(rec["update"])
            block["versions"] = list(dict.fromkeys([*(block.get("versions") or []), version]))
            rec = {**rec, "update": block}
            sleep_paused.save(memory_path, rec)
            _arm(memory_path, rec, min(left, HOLD_S))   # the updater is here: the rest of the wait is its
        return {"state": "go", "why": None}
    ds = state.drain
    if not getattr(state, "drain_run", False) or ds is None or not ds.active or ds.memory_path is None:
        return {"state": "wait", "why": "ending"}      # a run's start, its last step, or upkeep: minutes, not hours
    why = "off" if off() else refused(getattr(ds, "updates", None), version)
    if why is not None:
        return {"state": "wait", "why": why}
    _asked = {"version": version, "at": _now(), "bank": str(ds.memory_path)}
    return {"state": "soon", "why": None}


def refused(updates: dict | None, version: str, now: float | None = None) -> str | None:
    updates = updates or {}
    now = _now() if now is None else now
    if version in (updates.get("versions") or []):
        return "tried"             # it was let in once and is still not in: it does not stop this run again
    if int(updates.get("count") or 0) >= MAX_UPDATES:
        return "used"
    last = float(updates.get("last_at") or 0)
    if last and 0 <= now - last < GAP_S:
        return "too_soon"
    return None


def release(settings) -> bool:
    """The updater is done and did not restart Cicada (nothing to restart, or it failed): the run goes on now."""
    from api.services import sleep_paused

    global _asked
    _asked = None
    memory_path = Path(settings.memory_path)
    rec = sleep_paused.get_paused(memory_path)
    if not waiting(rec):
        return False
    return _arm(memory_path, rec, 1)


def asked() -> bool:
    """An updater is waiting for the run's next step (the Sleep page says so)."""
    return _asked is not None and _now() - _asked["at"] <= ASK_FRESH_S


# --------------------------------------------------------------------------- the run's side


def wanted(ds) -> bool:
    """Asked at each place a run may stop. Cheap: a file is looked for only when an updater waits."""
    return asked() and _asked["bank"] == str(ds.memory_path) and refused(ds.updates, _asked["version"]) is None \
        and not off()


def stop():
    from api.services.sleep_drain import DrainStop

    return DrainStop("update", SENTENCE)


def note_stop(ds) -> None:
    """This run stops for the update that was asked for: counted before anything else can go wrong."""
    global _asked
    version = (_asked or {}).get("version") or "unknown"
    had = ds.updates or {}
    ds.updates = {"count": int(had.get("count") or 0) + 1, "last_at": int(_now()),
                  "versions": list(dict.fromkeys([*(had.get("versions") or []), version]))}
    _asked = None


def forget() -> None:
    """A run began or ended: an ask made of another run is not this one's."""
    global _asked
    _asked = None


def block(ds) -> dict:
    """The record's ``update`` block."""
    return {
        "format": FORMAT, "by": _PROCESS, "from": _version(), **(ds.updates or {}), "tries": 0, "blocked": None,
        "links_ran": bool(ds.links_ran), "policy_ran": bool(ds.policy_ran), "prose_owed": int(ds.prose_owed or 0),
        "returned_saves": list(ds.returned_saves), "finish_seen": sorted(ds.finish_seen),
        "finish_failed": {k: sorted(v) for k, v in ds.finish_failed.items() if v},
        "spend": ds.spend.carry() if ds.spend is not None else None,
        "options": ds.options,
    }


def carried(record: dict | None) -> dict | None:
    """The block of a record this version can go on from, by whichever door (this module, or the person's Continue)."""
    got = (record or {}).get("update")
    return got if isinstance(got, dict) and got.get("format") in READS else None


def options(opts, got: dict | None):
    """The reading options the run started with: a run's options are fixed when it starts, and this is the same run."""
    kept = (got or {}).get("options")
    if not isinstance(kept, dict):
        return opts
    names = {f.name for f in dataclasses.fields(opts)}
    return dataclasses.replace(opts, **{k: v for k, v in kept.items() if k in names})


def restore(ds, got: dict) -> None:
    ds.updates = {k: got[k] for k in ("count", "last_at", "versions") if k in got}
    ds.links_ran, ds.policy_ran = bool(got.get("links_ran")), bool(got.get("policy_ran"))
    ds.prose_owed = int(got.get("prose_owed") or 0)
    ds.returned_saves = [str(i) for i in got.get("returned_saves") or []]
    ds.settled |= set(ds.returned_saves)       # the run had already left them to the pile
    ds.finish_seen = {str(i) for i in got.get("finish_seen") or []}
    ds.finish_failed = {str(k): {str(h) for h in v} for k, v in (got.get("finish_failed") or {}).items()}


# --------------------------------------------------------------------------- going on


def waiting(record: dict | None) -> bool:
    """A run stopped for an update that will go on by itself."""
    return bool(record) and record.get("phase") == "paused" and record.get("reason") == "update" \
        and isinstance(record.get("update"), dict) and not record["update"].get("blocked")


def replaceable(record: dict | None, now: float | None = None) -> bool:
    """A scheduled run that could not go on by itself, or whose promise is long past, is the next night's to read afresh."""
    now = _now() if now is None else now
    return bool(record) and record.get("reason") == "update" and (
        not waiting(record) or now - float(record.get("paused_at_ts") or 0) > MAX_AGE_S)


def stopped(memory_path: Path) -> None:
    """The run has stopped and its record is written: wait :data:`HOLD_S` for the update."""
    from api.services import sleep_paused

    try:
        rec = sleep_paused.get_paused(memory_path)
        if waiting(rec) and not _arm(memory_path, rec, HOLD_S):
            block_on(memory_path, rec, "no_scheduler")
    except Exception as e:  # noqa: BLE001 - the run's own end never fails on it; the next start takes it up
        logger.warning(f"Sleep: the wait for an update was not armed: {type(e).__name__}")


def hold_awake(settings, memory_path: Path) -> None:
    """Caffeinate, when the person's switch is on: the Mac stays awake over the wait too. Off the event loop."""
    from api.services import keep_awake, sleep_paused

    try:
        if waiting(sleep_paused.get_paused(memory_path)) and keep_awake.switch_on(settings):
            keep_awake.acquire(HOLD_ID)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"keep-awake: not held over an update: {type(e).__name__}")


def at_start(settings) -> bool:
    """At the backend's start: a run stopped for an update goes on in a minute, whatever restarted Cicada. Never raises."""
    from api.services import sleep_paused

    try:
        memory_path = Path(settings.memory_path)
        rec = sleep_paused.get_paused(memory_path)
        return waiting(rec) and _arm(memory_path, rec, GO_ON_S)
    except Exception as e:  # noqa: BLE001 - never a reason for the backend not to start
        logger.warning(f"Sleep: the run stopped for an update was not taken up: {type(e).__name__}")
        return False


def end_wait() -> None:
    """The run went on, was ended, replaced or kept paused: no job and no hold of ours is left."""
    from api.services import keep_awake

    if _scheduler is not None:
        try:
            _scheduler.remove_job(JOB_ID)
        except Exception:  # noqa: BLE001 - no such job
            pass
    keep_awake.release(HOLD_ID)


def keep_paused(memory_path: Path) -> bool:
    """The person pressed Pause while the update goes in: the run is theirs to continue, and nothing continues it."""
    from api.services import sleep_paused

    rec = sleep_paused.get_paused(memory_path)
    if not waiting(rec):
        return False
    sleep_paused.save(memory_path, {**rec, "reason": "user"})   # the block stays: their Continue is the same run
    end_wait()
    return True


def block_on(memory_path: Path, record: dict, why: str) -> None:
    from api.services import sleep_paused

    logger.info(f"Sleep: the run stopped for an update does not go on by itself: {why}")
    sleep_paused.save(memory_path, {**record, "update": {**(record.get("update") or {}), "blocked": why}})
    end_wait()


def _arm(memory_path: Path, record: dict, in_s: float) -> bool:
    from apscheduler.triggers.date import DateTrigger

    from api.services import bank_registry

    if _scheduler is None:
        return False
    # No misfire limit: a Mac that slept through the moment goes on when it wakes (`MAX_AGE_S` is the bound).
    bank_registry.run_unpinned(
        _scheduler.add_job, _go_on, DateTrigger(run_date=datetime.fromtimestamp(_now() + in_s, tz=timezone.utc)),
        id=JOB_ID, args=[str(memory_path), str(record.get("run_id"))], replace_existing=True, misfire_grace_time=None)
    return True


async def _why_not(settings, memory_path: Path, rec: dict) -> str | None:
    """What stops this run from going on by itself. ``later`` is only for now; anything else is the last word."""
    from api.services import engine_select, home_move, keep_awake, sleep_cycle

    got = rec["update"]
    if got.get("format") not in READS:
        return "format"
    if int(got.get("tries") or 0) >= MAX_TRIES:
        return "kept_failing"
    if _now() - float(rec.get("paused_at_ts") or 0) > MAX_AGE_S:
        return "too_late"
    if Path(settings.memory_path) != memory_path:
        return "bank_changed"
    if home_move.sleep_closed():
        return "moved"
    by_schedule = rec.get("started_by") == "schedule"
    if sleep_cycle.get_sleep_state().status == "running" or (by_schedule and not keep_awake.may_start_scheduled()):
        return "later"
    try:
        # Ruling 4 holds: a scheduled run resolves as one, so a plan switched off meanwhile is not used.
        resolved, _ = await engine_select.resolve_settings(settings, user_triggered=not by_schedule)
        if engine_select.engine_label(resolved) != rec.get("engine_label"):
            return "engine_changed"
    except Exception:  # noqa: BLE001
        return "engine_changed"
    return None


async def _go_on(memory_path: str, run_id: str) -> None:
    from api.config import get_settings
    from api.services import bank_registry, keep_awake, sleep_cycle, sleep_paused

    bank_registry.unpin()
    mp, settings = Path(memory_path), get_settings()
    rec = sleep_paused.get_paused(mp)
    if not waiting(rec) or str(rec.get("run_id")) != run_id:
        end_wait()
        return
    began = _now()
    why = await _why_not(settings, mp, rec)
    # That awaited: a person may have pressed something meanwhile. No await from here to the reservation.
    rec = sleep_paused.get_paused(mp)
    if not waiting(rec) or str(rec.get("run_id")) != run_id or _held_at >= began:
        return      # an updater told to go in between has set a new time
    if why is None and sleep_cycle.get_sleep_state().status == "running":
        why = "later"
    if why == "later":
        keep_awake.release(HOLD_ID)     # what it waits for now is not the update
        _arm(mp, rec, AGAIN_S)
        return
    if why is not None:
        block_on(mp, rec, why)
        return
    rec = {**rec, "update": {**rec["update"], "tries": int(rec["update"].get("tries") or 0) + 1}}
    sleep_paused.save(mp, rec)     # before the start, so a start that takes the process down is counted
    came = rec["update"].get("by") != _PROCESS
    logger.info(f"Sleep: run {run_id} goes on, " + (
        f"from {rec['update'].get('from')} to {_version()}" if came else "no update went in"))
    cycle_id = sleep_cycle.new_cycle_id()
    sleep_cycle.reserve_cycle(cycle_id, drain=True)
    try:
        await sleep_cycle.run(settings, cycle_id, user_triggered=rec.get("started_by") != "schedule", drain=True,
                              continue_from=rec)
    finally:
        now = sleep_paused.get_paused(mp)
        if not waiting(now):
            end_wait()
        elif now.get("paused_at_ts") == rec.get("paused_at_ts") and now["update"].get("tries") == rec["update"]["tries"]:
            _arm(mp, now, AGAIN_S)     # it never began (a write held the bank): again, at most `MAX_TRIES` times


def _version() -> str:
    """The commit in a checkout, the version in a release: what an updater names too."""
    from api.services import build_info

    own = build_info.own()
    return str(own.get("commit") or own.get("version") or "unknown")[:12]


def to_wire(record: dict) -> dict:
    return {"goes_on": waiting(record), "blocked": record["update"].get("blocked") if isinstance(
        record.get("update"), dict) else "format"}


def reset_for_tests() -> None:
    global _asked, _held_at
    _asked, _held_at = None, 0.0

"""Caffeinate: keep the machine that runs Sleep awake for Sleep, and only for Sleep (G243; the person's switch, off).

**What holds.** A power assertion, never a system setting: ``caffeinate -i -s -t <lease> -w <backend pid>``. No root,
nothing to put back. ``-s`` asks macOS not to sleep the system on power (it is ignored on battery); ``-i`` blocks idle
sleep on battery too, which is why the hold on battery is decided here, by charge (``decide``), and re-decided every
minute. The older rule of this module, ``-s`` alone, kept a Mac on battery asleep after its one idle minute.

**It can never leak.** Three bounds, each enough alone: ``release`` on every exit path of a run; ``-w`` ends the
assertion with this process (a crash, a kill, a restart); ``-t`` ends it by itself after ``LEASE_S`` when nothing
renewed it (a backend that hangs). A hold that is only waiting (for a schedule, a catch-up, a resume) is also capped
at ``MAX_HOLD``; a run that is reading keeps its hold for its whole run (2026-12-17: the cap let go mid-run), still
under the battery, lid and heat rules below.

**Smart, not always** (``watch``, once a minute, only while the switch is on). The hold is wanted when a run is
reading, when the next scheduled run is within ``PRE_HOLD`` (so the Mac is still awake at the scheduled time), or when
a scheduled time went by unread and the catch-up is about to run it (``sleep_catch_up``). Otherwise nothing is held.

**The real night is a Mac already asleep.** A closed Mac wakes by itself for a few seconds every few minutes, and the
event loop's timers count awake time only, so the minute watch would not fire inside such a wake. A small thread
(``_wake_watch``) notices the wake by the clock's jump and asks ``owed_now`` (file reads, no git, no loop): if Sleep is
due, the hold is taken inside that wake, the Mac stays up, and the catch-up runs the night's Sleep.

**When it will not hold** (``decide``), said in the status in plain words:

* lid closed on battery — nothing without root keeps a closed Mac awake on battery (a limited-power assertion is
  refused as not privileged on macOS 27), and a closed Mac on battery may be in a bag;
* on battery below ``BATTERY_START`` percent (it lets go below ``BATTERY_FLOOR`` once holding);
* critical heat.

Serious heat does not end the hold: the run waits between batches until the machine cools (``cool_down``, bounded).

Lid closed on power: the assertion is held; whether macOS then stays in its screen-off wake for the whole run is
unverified on this Mac (the owner's lid test, G243), so no status line promises it.

**Not a Mac:** a home that does not sleep by itself (a server) reports ``not_needed`` — the switch belongs to
whichever machine is the home, not to one laptop.

Every failure to hold is a log line and a status, never a failed run.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services import machine_power
from api.services.machine_power import AC, BATTERY, CRITICAL, Power

logger = logging.getLogger(__name__)

_CAFFEINATE = "caffeinate"
#: Every hold expires by itself after this long unless ``watch`` renews it.
LEASE_S = 20 * 60
#: ``watch`` renews a lease with less than this left (it runs every minute; a few missed minutes are covered).
RENEW_BELOW_S = 8 * 60
#: The hold starts this long before a scheduled run.
PRE_HOLD = timedelta(minutes=10)
#: On battery with the lid open: start holding only at or above this charge, let go below the floor.
BATTERY_START = 50
BATTERY_FLOOR = 25
#: A hold no run is reading under never lasts longer than this, whatever still wants it.
MAX_HOLD = timedelta(hours=6)
WATCH_SECONDS = 60
JOB_ID = "caffeinate_watch"

# States on the wire (``snapshot``). A reader treats one it does not know as READY and shows the words.
OFF, READY, HOLDING, ON_BATTERY = "off", "ready", "holding", "on_battery"
WAITS_POWER, COOLING, NOT_NEEDED, UNAVAILABLE = "waits_power", "cooling", "not_needed", "unavailable"
OK, WARN = "ok", "warn"

# Why a hold is wanted.
RUN, SOON, DUE, RESUME = "run", "soon", "due", "resume"

#: With ``-i``: holds on battery as well. Without: on power only (macOS ignores ``-s`` on battery).
FLAGS_ANY_POWER = ("-i", "-s")
FLAGS_POWER_ONLY = ("-s",)


@dataclass(frozen=True)
class Decision:
    hold: bool
    flags: tuple[str, ...] = ()
    state: str = READY          # READY (may hold, on power) | ON_BATTERY | WAITS_POWER | COOLING
    words: str = ""


def decide(power: Power, *, holding: bool) -> Decision:
    """Whether this machine may be held awake now, and what to say when it may not. Pure."""
    if power.thermal == CRITICAL:
        return Decision(False, state=COOLING, words="Too hot: paused to cool down")
    if power.source == AC:
        return Decision(True, FLAGS_ANY_POWER)
    if power.source != BATTERY:
        # The source could not be read: ask for the hold macOS itself honours on power only.
        return Decision(True, FLAGS_POWER_ONLY)
    if power.lid_closed:
        return Decision(False, state=WAITS_POWER, words="Lid closed: needs power")
    floor = BATTERY_FLOOR if holding else BATTERY_START
    if power.charge is None or power.charge < floor:
        level = "Battery low" if power.charge is None else f"Battery at {power.charge}%"
        return Decision(False, state=WAITS_POWER, words=f"{level}: waits for power")
    return Decision(True, FLAGS_ANY_POWER, state=ON_BATTERY, words="On battery: plugging in is recommended")


def argv(pid: int, flags: tuple[str, ...] = FLAGS_ANY_POWER, lease_s: int = LEASE_S) -> list[str]:
    return [shutil.which(_CAFFEINATE) or _CAFFEINATE, *flags, "-t", str(int(lease_s)), "-w", str(pid)]


def available() -> bool:
    return sys.platform == "darwin" and shutil.which(_CAFFEINATE) is not None


_lock = threading.RLock()
_proc: subprocess.Popen | None = None
_flags: tuple[str, ...] = ()
_expires: float = 0.0            # wall clock: when the lease in ``_proc`` ends by itself
_since: float | None = None      # wall clock: when the current continuous hold began
_capped = False                  # MAX_HOLD was reached for a waiting want; nothing is held until the want ends
_runs: set[str] = set()          # run ids that asked for the hold (``acquire``)
_last_state: str | None = None
#: What the hold did, newest last: (iso time, event, reason, source, charge, lid_closed, thermal). Enums and numbers.
_events: deque[tuple] = deque(maxlen=200)


def _alive() -> bool:
    return _proc is not None and _proc.poll() is None and time.time() < _expires


def _note(event: str, reason: str, power: Power | None) -> None:
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    p = power or Power(sleeps=True)
    _events.append((stamp, event, reason, p.source, p.charge, p.lid_closed, p.thermal))
    logger.info("Caffeinate: %s (%s; power=%s charge=%s lid_closed=%s heat=%s)",
                event, reason, p.source, p.charge, p.lid_closed, p.thermal)


def _stop(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=2)
    except Exception:  # noqa: BLE001 - -w and -t still end it
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass


#: How long a renewal waits for the new assertion before ending the old one anyway (the old lease still runs out).
ASSERT_WAIT_S = 3.0


def asserting(pid: int) -> bool:
    """Whether macOS lists an assertion held by ``pid`` (``pmset -g assertions``). Read-only."""
    try:
        out = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True, encoding="utf-8", timeout=3,
                             stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return f"pid {pid}(" in out


def _wait_asserting(proc: subprocess.Popen) -> bool:
    end = time.monotonic() + ASSERT_WAIT_S
    while time.monotonic() < end and proc.poll() is None:
        if asserting(proc.pid):
            return True
        time.sleep(0.05)
    return False


def _drop(reason: str, power: Power | None = None) -> None:
    """Let go now. Idempotent."""
    global _proc, _flags, _expires
    with _lock:
        was = _proc is not None and _proc.poll() is None
        _stop(_proc)
        _proc, _flags, _expires = None, (), 0.0
        if was:
            _note("released", reason, power)


def _spawn_over(old: subprocess.Popen | None, flags: tuple[str, ...], lease_s: float) -> subprocess.Popen | None:
    """Start a lease of ``lease_s`` and only then end ``old``. None when it could not start (``old`` is left alone)."""
    try:
        proc = subprocess.Popen(argv(os.getpid(), flags, int(max(1, lease_s))), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        logger.warning("Caffeinate: could not start %s (%s)", _CAFFEINATE, type(e).__name__)
        return None
    if old is not None and old.poll() is None:
        # A started process is not yet an assertion. Ending the old one first left an instant with nothing held,
        # and with the lid closed macOS slept in it at once (the lid test, 2026-11-30: "Clamshell Sleep" in the
        # same second as a renewal). Callers run off the event loop, so this short wait blocks no request.
        _wait_asserting(proc)
    _stop(old)
    return proc


def _take(flags: tuple[str, ...], reason: str, power: Power | None) -> bool:
    """Hold, or renew the lease. The new assertion starts before the old one ends, so there is no gap."""
    global _proc, _flags, _expires
    with _lock:
        fresh = not _alive()
        if not fresh and flags == _flags and _expires - time.time() > RENEW_BELOW_S:
            return True
        if not available():
            return False
        proc = _spawn_over(_proc, flags, LEASE_S)
        if proc is None:
            return False
        _proc, _flags, _expires = proc, flags, time.time() + LEASE_S
        if fresh:
            _note("held", reason, power)
        return True


def apply(on: bool, reason: str | None) -> bool:
    """Bring the hold in line with the switch, what wants it and the machine's power. True when held now."""
    global _since, _capped, _last_state
    with _lock:
        if not on or reason is None:
            _drop("switch_off" if not on else "nothing_due")
            _since, _capped, _last_state = None, False, None
            return False
        power = machine_power.read(fresh=True)
        if not power.sleeps:
            return False
        decision = decide(power, holding=_alive())
        now = time.time()
        if reason == RUN:
            _capped = False
        elif _capped or (_since is not None and now - _since > MAX_HOLD.total_seconds()):
            if not _capped:
                logger.warning("Caffeinate: held for %s without a break; letting go", MAX_HOLD)
            _capped = True
            _drop("cap", power)
            return False
        if not decision.hold:
            if _last_state != decision.state:
                _note("not_held", decision.state, power)
            _last_state = decision.state
            _drop(decision.state, power)
            _since = None
            return False
        _last_state = decision.state
        if not _take(decision.flags, reason, power):
            return False
        if _since is None:
            _since = now
        return True


def acquire(run_id: str) -> bool:
    """A run that reads asks for the hold (the caller checked the switch). True when one is held now."""
    with _lock:
        _runs.add(run_id)
        return apply(True, RUN)


def release(run_id: str) -> None:
    """The run is over, whichever way it ended. Idempotent. ``watch`` takes the hold again if something else wants it."""
    global _since, _capped, _last_state
    with _lock:
        if run_id not in _runs:
            return          # a run that never asked (the switch off, an upkeep-only run) lets nothing go
        _runs.discard(run_id)
        if not _runs:
            _drop("run_over")
            _since, _capped, _last_state = None, False, None


def holding(run_id: str | None = None) -> bool:
    with _lock:
        return _alive() and (run_id is None or run_id in _runs)


def events(since_iso: str | None = None) -> list[dict]:
    """What the hold did, oldest first, optionally only from ``since_iso`` on. Enums, numbers and times only."""
    keys = ("at", "event", "reason", "source", "charge", "lidClosed", "thermal")
    return [dict(zip(keys, e)) for e in list(_events) if since_iso is None or e[0] >= since_iso]


def run_note(since_iso: str | None) -> dict | None:
    """What the hold did during a run that started at ``since_iso``, for the run's record: was it held, the last reason
    it was not, and why it was last let go. None when nothing happened (the switch off). Enums only."""
    try:
        since = datetime.fromisoformat(since_iso) if since_iso else None
    except ValueError:
        since = None
    seen = [e for e in events() if since is None or datetime.fromisoformat(e["at"]) >= since - timedelta(minutes=15)]
    if not seen:
        return None

    def last(event: str) -> str | None:
        return next((e["reason"] for e in reversed(seen) if e["event"] == event), None)

    return {"held": any(e["event"] == "held" for e in seen), "blocked": last("not_held"), "released": last("released")}


#: Serious heat: a run waits between batches until the machine cools, at most this long, looking this often.
COOL_MAX_S = 15 * 60
COOL_LOOK_S = 30


async def cool_down(settings) -> float:
    """Between two batches: while the machine reports serious or critical heat, wait (bounded). Only with the switch on.
    Returns the seconds waited. Never raises."""
    from api.services.machine_power import SERIOUS

    waited = 0.0
    try:
        if not switch_on(settings):
            return 0.0
        while waited < COOL_MAX_S:
            power = await asyncio.to_thread(machine_power.read, fresh=True)
            if power.thermal not in (SERIOUS, CRITICAL):
                break
            if waited == 0.0:
                _note("cooling", power.thermal, power)
            await asyncio.sleep(COOL_LOOK_S)
            waited += COOL_LOOK_S
        if waited:
            _note("cooled" if waited < COOL_MAX_S else "cooling_gave_up", "heat", None)
    except Exception as e:  # noqa: BLE001
        logger.warning("Caffeinate: cool-down check failed (%s)", type(e).__name__)
    return waited


# --- The manual hold (owner 2026-11-30: "the same as what they normally run by hand, caffeinate -dimsu, built in") ---
#
# The person's own keep-awake, from the menu bar, apart from the Sleep hold: its own lease (the same 20 minutes,
# renewed by the minute watch with no gap, ended with the backend by -w), its own reason, and both listed in the
# status. Its choice is kept in ``$CICADA_HOME/keep_awake_manual.json`` (0600, outside every bank) so a backend restart
# (an update) picks it up again; nothing else is stored. On battery it holds and says plugging in is recommended.

MANUAL_FILE = "keep_awake_manual.json"
MANUAL_CHOICES = ("until_off", "1h", "4h", "morning")
MORNING_HOUR = 8
FLAGS_MANUAL_SCREEN = ("-d", "-i", "-m", "-s")   # -dims: the display too, like the person's own caffeinate -dimsu
FLAGS_MANUAL = ("-i", "-m", "-s")                # the screen may turn off; the Mac stays awake

_manual_proc: subprocess.Popen | None = None
_manual_flags: tuple[str, ...] = ()
_manual_expires: float = 0.0


def _manual_path() -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / MANUAL_FILE


def manual_until(choice: str, now: datetime | None = None) -> datetime | None:
    """When a choice ends (aware, local), or None for "until I turn it off". "morning" is 08:00 next: today's if it is
    still before 06:00, else tomorrow's."""
    now = (now or datetime.now().astimezone())
    if choice == "until_off":
        return None
    if choice == "1h":
        return now + timedelta(hours=1)
    if choice == "4h":
        return now + timedelta(hours=4)
    if choice == "morning":
        day = now if now.hour < 6 else now + timedelta(days=1)
        return day.replace(hour=MORNING_HOUR, minute=0, second=0, microsecond=0)
    raise ValueError(choice)


def manual_state(now: datetime | None = None) -> dict | None:
    """The person's manual hold, or None: ``{"until": iso | None, "screen_on": bool, "since": iso}``. One that has run
    out reads as None."""
    try:
        import json

        data = json.loads(_manual_path().read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("screen_on"), bool):
        return None
    until = data.get("until")
    if until is not None:
        try:
            if datetime.fromisoformat(until) <= (now or datetime.now().astimezone()):
                return None
        except (TypeError, ValueError):
            return None
    return {"until": until, "screen_on": data["screen_on"], "since": data.get("since")}


def manual_start(choice: str, screen_on: bool = True) -> dict:
    """Turn the manual hold on (or change it). Returns its state."""
    import json
    import tempfile

    if choice not in MANUAL_CHOICES:
        raise ValueError(choice)
    now = datetime.now().astimezone()
    until = manual_until(choice, now)
    state = {"until": until.isoformat(timespec="seconds") if until else None, "screen_on": bool(screen_on),
             "since": now.isoformat(timespec="seconds")}
    target = _manual_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".keep-awake-manual-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    _note("manual_on", choice, None)
    apply_manual()
    return state


def manual_set_screen(screen_on: bool) -> dict | None:
    """Keep the screen on, or let it turn off, for the manual hold already on; its end stays. None when it is off."""
    import json

    state = manual_state()
    if state is None:
        return None
    state = {**state, "screen_on": bool(screen_on)}
    path = _manual_path()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    apply_manual()
    return state


def manual_stop() -> None:
    """Turn the manual hold off now. Idempotent."""
    try:
        _manual_path().unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        logger.warning("Caffeinate: could not clear the manual hold (%s)", type(e).__name__)
    _drop_manual("manual_off")


def _drop_manual(reason: str) -> None:
    global _manual_proc, _manual_flags, _manual_expires
    with _lock:
        was = _manual_proc is not None and _manual_proc.poll() is None
        _stop(_manual_proc)
        _manual_proc, _manual_flags, _manual_expires = None, (), 0.0
        if was:
            _note("released", reason, None)


def manual_holding() -> bool:
    with _lock:
        return _manual_proc is not None and _manual_proc.poll() is None and time.time() < _manual_expires


def apply_manual() -> bool:
    """Bring the manual lease in line with the person's choice: take, renew below ``RENEW_BELOW_S`` with no gap, or
    let go. Its lease never outlasts the choice (``-t`` is at most what is left). True when held now. Never raises."""
    global _manual_proc, _manual_flags, _manual_expires
    try:
        state = manual_state()
        if state is None:
            if _manual_proc is not None:
                _drop_manual("manual_over")
            if _manual_path().exists():
                manual_stop()            # ran out: the file goes too
            return False
        if not available():
            return False
        flags = FLAGS_MANUAL_SCREEN if state["screen_on"] else FLAGS_MANUAL
        left = LEASE_S
        if state["until"]:
            left = min(LEASE_S, (datetime.fromisoformat(state["until"]) - datetime.now().astimezone()).total_seconds())
        with _lock:
            alive = manual_holding()
            if alive and flags == _manual_flags and _manual_expires - time.time() > min(RENEW_BELOW_S, left - 1):
                return True
            proc = _spawn_over(_manual_proc, flags, left)
            if proc is None:
                return alive
            _manual_proc, _manual_flags, _manual_expires = proc, flags, time.time() + left
            if not alive:
                _note("held", "manual", machine_power.read())
        return True
    except Exception as e:  # noqa: BLE001 - the person's hold never takes the watch down
        logger.warning("Caffeinate: manual hold failed (%s)", type(e).__name__)
        return False


def manual_words(state: dict | None, power: Power | None = None, now: datetime | None = None) -> str | None:
    """The status line for the manual hold: "Kept awake by you · 3 h 12 m left" / "· until you turn it off"."""
    if state is None:
        return None
    if state["until"] is None:
        tail = "until you turn it off"
    else:
        left = datetime.fromisoformat(state["until"]) - (now or datetime.now().astimezone())
        minutes = max(1, int(left.total_seconds() // 60))
        tail = f"{minutes // 60} h {minutes % 60} m left" if minutes >= 60 else f"{minutes} m left"
    words = f"Kept awake by you · {tail}"
    if power is not None and power.source == BATTERY:
        words += " · on battery, plugging in is recommended"
    return words


#: Clamshell mode (owner 2026-11-30): plugged in, lid closed, an external display on all night. The Mac is fully awake,
#: so the hold keeps it so; the display, which nothing needs while Sleep reads, is put to sleep after this long
#: without keyboard or mouse input (``pmset displaysleepnow``, no admin). Never a display assertion (``-d``).
SCREEN_OFF_IDLE_S = 10 * 60
CLAMSHELL_WORDS = "Lid closed, external display: fully awake"
#: The owner keeps the lock on display sleep (2026-11-30): nothing wakes the display for an agent, and this says why.
SCREEN_AGENTS_WORDS = "While the screen is off this Mac is locked: agents that use the screen don't work until you're back"
_screen_off_at: float | None = None


def screen_off_on(settings) -> bool:
    from api.services import sleep_run_prefs
    from api.services.connections.registry import get_registry

    try:
        return sleep_run_prefs.load(get_registry(settings)).keep_awake_screen_off
    except Exception:  # noqa: BLE001 - unreadable prefs: the default
        return True


def screen_off_if_idle(settings, *, power: Power | None = None, idle_s: float | None = None) -> bool:
    """While Caffeinate holds in clamshell mode with the display drawn and nobody has touched the Mac for
    ``SCREEN_OFF_IDLE_S``: put the displays to sleep, once per stretch without input. The hold stays (``-i -s``, never
    ``-d``), so the Mac stays awake. True when it turned the screen off. Never raises."""
    global _screen_off_at
    try:
        if not holding() or not screen_off_on(settings):
            return False
        power = power or machine_power.read(fresh=True)
        if power.source == BATTERY or not power.clamshell_display or not power.graphics:
            return False
        idle = machine_power.hid_idle_s() if idle_s is None else idle_s
        if idle is None or idle < SCREEN_OFF_IDLE_S:
            return False
        if _screen_off_at is not None and time.time() - _screen_off_at < idle:
            return False        # already turned off in this stretch without input; something else woke it
        subprocess.run(["pmset", "displaysleepnow"], capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
        _screen_off_at = time.time()
        _note("screen_off", "idle", power)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Caffeinate: screen-off check failed (%s)", type(e).__name__)
        return False


def switch_on(settings) -> bool:
    from api.services import sleep_run_prefs
    from api.services.connections.registry import get_registry

    try:
        return sleep_run_prefs.load(get_registry(settings)).keep_awake
    except Exception:  # noqa: BLE001 - unreadable prefs read as off
        return False


async def wanted(settings) -> str | None:
    """Why the hold is wanted right now, or None: a run is reading, a scheduled run is close, or one is owed."""
    from api.services import bank_registry, demo_guard, sleep_catch_up, sleep_cycle, sleep_scheduler

    state = sleep_cycle.get_sleep_state()
    if _runs or (state.status == "running" and not getattr(state, "tail_only", False)):
        return RUN
    bank_registry.unpin()   # G183(d): the bank active now
    memory_path = Path(settings.memory_path)
    if demo_guard.is_demo(memory_path):
        return None
    cfg = sleep_scheduler.load_schedule(memory_path)
    if cfg.mode not in ("daily", "interval"):
        return None
    nxt = sleep_scheduler.next_run_at(memory_path) if cfg.mode == "daily" else None
    if nxt and datetime.fromisoformat(nxt) - datetime.now() <= PRE_HOLD:
        return SOON
    now = sleep_catch_up._now()
    if await sleep_catch_up.missed_due(memory_path, cfg, now=now) is not None:
        return DUE
    if sleep_catch_up.retry_due(memory_path, now) is not None:
        return DUE
    return RESUME if sleep_catch_up.resume_owed(settings, memory_path) else None


async def watch(settings) -> None:
    """The once-a-minute job. Costs a file check and one prefs read while both holds are off."""
    try:
        await asyncio.to_thread(apply_manual)      # the person's own hold, whatever the Sleep switch says
        on = switch_on(settings)
        if not on and _proc is None:
            return
        reason = await wanted(settings) if on else None
        if await asyncio.to_thread(apply, on, reason):
            await asyncio.to_thread(screen_off_if_idle, settings)
    except Exception as e:  # noqa: BLE001 - the watch never takes the scheduler down
        logger.warning("Caffeinate: watch failed (%s)", type(e).__name__)


def owed_now(settings, now: datetime | None = None) -> str | None:
    """``wanted`` without the event loop or git, for the moment after a wake: file reads only, so it answers inside
    a wake that lasts a few seconds. A run is reading, the daily run is close, or its time went by with no run since
    (``sleep_catch_up``'s own stamps; the catch-up's older records are the minute watch's to weigh)."""
    from api.services import bank_registry, demo_guard, sleep_catch_up, sleep_cycle, sleep_scheduler

    state = sleep_cycle.get_sleep_state()
    if _runs or (state.status == "running" and not getattr(state, "tail_only", False)):
        return RUN
    bank_registry.unpin()
    memory_path = Path(settings.memory_path)
    if demo_guard.is_demo(memory_path):
        return None
    cfg = sleep_scheduler.load_schedule(memory_path)
    if sleep_catch_up.fingerprint(cfg) is None:
        return None
    nxt = sleep_scheduler.next_run_at(memory_path) if cfg.mode == "daily" else None
    if nxt and datetime.fromisoformat(nxt) - datetime.now() <= PRE_HOLD:
        return SOON
    now = now or sleep_catch_up._now()
    data = sleep_catch_up.load(memory_path)
    if data.get("fingerprint") != sleep_catch_up.fingerprint(cfg):
        return None
    marks = [sleep_catch_up._parse(data.get(k)) for k in ("since", "handled_at", "last_run_at")]
    if marks[0] is None:
        return None
    if sleep_catch_up.due_before(cfg, now, max(m for m in marks if m is not None)) is not None:
        return DUE
    return RESUME if sleep_catch_up.resume_owed(settings, memory_path) else None


#: The wake watch looks this often, and takes a longer silence than ``WOKE_GAP_S`` between two looks as "the machine
#: slept". A closed Mac wakes for a few seconds at a time, and the event loop's timers count awake time only (a
#: one-minute timer needs minutes of such wakes to fire), so the minute watch alone would never catch one.
WAKE_TICK_S = 2
WOKE_GAP_S = 15
_wake_thread: threading.Thread | None = None


def on_wake(settings) -> bool:
    """The machine just woke. If the switch is on and Sleep is reading, close or owed, hold it awake now."""
    try:
        if not switch_on(settings):
            return False
        reason = owed_now(settings)
        return apply(True, reason) if reason else False
    except Exception as e:  # noqa: BLE001
        logger.warning("Caffeinate: wake check failed (%s)", type(e).__name__)
        return False


_tick_mark = None                 # the machine's clocks at the wake watch's last look
_last_woke: float | None = None   # wall clock: when the wake watch last saw that the machine had slept


def _wake_watch(settings) -> None:
    """Sleep is measured by the two machine clocks (``machine_state``), so a clock step is never read as one."""
    global _tick_mark, _last_woke
    from api.services import machine_state

    _tick_mark = machine_state.mark()
    while True:
        time.sleep(WAKE_TICK_S)
        slept = machine_state.slept_s(_tick_mark)
        _tick_mark = machine_state.mark()
        if slept > WOKE_GAP_S:
            _last_woke = time.time()
            if on_wake(settings):
                logger.info("Caffeinate: woke after %ds asleep with Sleep due; holding awake", int(slept))


#: A scheduled run does not start this soon after the machine woke unless something holds it awake.
JUST_WOKE_S = 120


def just_woke(within_s: float = JUST_WOKE_S) -> bool:
    """The machine slept moments ago (the watch saw it, or it has not looked yet since the wake)."""
    from api.services import machine_state

    if _tick_mark is not None and machine_state.slept_s(_tick_mark) > WOKE_GAP_S:
        return True
    return _last_woke is not None and time.time() - _last_woke < within_s


def may_start_scheduled() -> bool:
    """False in a wake that will not last: the machine only just woke and nothing holds it awake. The schedule's own
    timer then leaves its time to the catch-up, which runs it once the machine stays awake."""
    return holding() or not just_woke()


def register(scheduler, settings) -> None:
    global _wake_thread
    scheduler.add_job(watch, "interval", seconds=WATCH_SECONDS, id=JOB_ID, args=[settings], replace_existing=True,
                      coalesce=True, misfire_grace_time=WATCH_SECONDS)
    if _wake_thread is None and machine_power.read().sleeps:
        _wake_thread = threading.Thread(target=_wake_watch, args=(settings,), name="caffeinate-wake", daemon=True)
        _wake_thread.start()


def _ready_words(settings) -> str:
    try:
        from api.services import sleep_scheduler

        cfg = sleep_scheduler.load_schedule(Path(settings.memory_path))
        if cfg.mode == "daily":
            start = datetime.now().replace(hour=cfg.hour, minute=cfg.minute) - PRE_HOLD
            return f"Stays awake from {start:%H:%M} until Sleep finishes"
    except Exception:  # noqa: BLE001
        pass
    return "Stays awake while Sleep reads"


def snapshot(settings=None) -> dict:
    """The status of this machine's Caffeinate, for the Devices row and the Sleep page.

    ``{on, state, level, words, until, lines}``: ``level`` is ``warn`` only when Sleep cannot be kept awake as things
    stand; ``until`` is when the current hold ends by itself (ISO, UTC) or None; ``lines`` are further quiet notes."""
    if settings is None:
        from api.config import get_settings

        settings = get_settings()
    on = switch_on(settings)
    power = machine_power.read()
    screen_off = screen_off_on(settings)
    mstate = manual_state()
    mwords = manual_words(mstate, power)
    manual = {"on": mstate is not None, "until": mstate and mstate["until"],
              "screen_on": bool(mstate and mstate["screen_on"]), "words": mwords or "",
              "on_battery": mstate is not None and power.source == BATTERY}

    def out(state: str, words: str, *, level: str = OK, until: str | None = None, lines: list[str] | None = None):
        lines = list(lines or [])
        if mwords:
            lines.insert(0, mwords)         # both holds are listed: the person's own first
        if power.clamshell_display and power.source != BATTERY and state not in (OFF, NOT_NEEDED, UNAVAILABLE):
            lines.insert(0, CLAMSHELL_WORDS)
            if screen_off:
                lines.insert(1, SCREEN_AGENTS_WORDS)
        return {"on": on, "state": state, "level": level, "words": words, "until": until, "lines": lines,
                "screen_off": screen_off, "manual": manual}

    try:
        from api.services import runtime_layout

        if runtime_layout.mode() == "replica":
            # Sleep runs on the main machine, so its Caffeinate is there; a copy has nothing to switch.
            return out(UNAVAILABLE, "Set on the main machine")
    except Exception:  # noqa: BLE001
        pass
    if not power.sleeps:
        return out(NOT_NEEDED, "This machine doesn't sleep")
    if not available():
        return out(UNAVAILABLE, "Can't keep this machine awake")
    if not on:
        return out(OFF, "Off")
    with _lock:
        held, expires, capped = _alive(), _expires, _capped
    decision = decide(power, holding=held)
    if not decision.hold:
        return out(decision.state, decision.words, level=WARN)
    until = datetime.fromtimestamp(expires, timezone.utc).isoformat(timespec="seconds") if held else None
    if capped:
        return out(READY, "Held for six hours: letting this Mac sleep")
    if decision.state == ON_BATTERY:
        return out(ON_BATTERY, decision.words, until=until)
    if held:
        return out(HOLDING, "Keeping awake for Sleep", until=until)
    return out(READY, _ready_words(settings))


def reset_for_tests() -> None:
    global _since, _capped, _last_state, _tick_mark, _last_woke, _screen_off_at
    _tick_mark, _last_woke, _screen_off_at = None, None, None
    with _lock:
        _drop("test")
        _drop_manual("test")
        _runs.clear()
        _events.clear()
        _since, _capped, _last_state = None, False, None

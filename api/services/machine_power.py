"""What this machine's power is doing right now: its source, charge, lid and heat (G243, Caffeinate).

Read-only and unprivileged: ``pmset -g batt`` (source and charge), ``ioreg`` (``AppleClamshellState``, the lid) and the
system's thermal pressure level (libnotify's ``com.apple.system.thermalpressurelevel``, the value behind
``ProcessInfo.thermalState``). Nothing here changes a power setting, and nothing raises: a reading that cannot be had
is ``unknown`` / ``None`` and the caller decides.

A machine that is not a Mac is taken as one that does not sleep (``sleeps=False``): a server that runs the home never
needs holding awake, so the feature is a property of whichever machine is the home, not of one laptop.
"""
from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass

AC, BATTERY, UNKNOWN = "ac", "battery", "unknown"
NOMINAL, FAIR, SERIOUS, CRITICAL = "nominal", "fair", "serious", "critical"

#: A hung powerd must not hang a caller; pmset and ioreg normally answer in tens of milliseconds.
_TIMEOUT_S = 3
#: ``read`` is asked by a status poll as well as the once-a-minute watch: one reading serves both for this long.
_CACHE_S = 10


@dataclass(frozen=True)
class Power:
    sleeps: bool                 # can this machine sleep by itself at all (a Mac); False for a server
    source: str = UNKNOWN        # AC | BATTERY | UNKNOWN
    charge: int | None = None    # percent; None on a machine with no battery, or unread
    lid_closed: bool | None = None
    thermal: str = UNKNOWN       # NOMINAL | FAIR | SERIOUS | CRITICAL | UNKNOWN


def parse_batt(text: str) -> tuple[str, int | None]:
    """``pmset -g batt``: ("ac"|"battery"|"unknown", charge or None). A desktop prints the source and no battery line."""
    source = UNKNOWN
    m = re.search(r"drawing from '([^']+)'", text or "")
    if m:
        source = AC if "AC" in m.group(1) else BATTERY if "Battery" in m.group(1) else UNKNOWN
    c = re.search(r"\b(\d{1,3})%", text or "")
    charge = int(c.group(1)) if c and 0 <= int(c.group(1)) <= 100 else None
    return source, charge


def parse_lid(text: str) -> bool | None:
    """``ioreg -r -k AppleClamshellState``: True closed, False open, None when the machine has no lid or it is unread."""
    m = re.search(r'"AppleClamshellState"\s*=\s*(Yes|No)', text or "")
    return None if m is None else m.group(1) == "Yes"


def thermal_name(level: int | None) -> str:
    """macOS's ``OSThermalPressureLevel``: 0 nominal, 1 moderate, 2 heavy, 3 trapping, 4 sleeping."""
    if level is None:
        return UNKNOWN
    return {0: NOMINAL, 1: FAIR, 2: SERIOUS}.get(level, CRITICAL if level >= 3 else UNKNOWN)


def _run(argv: list[str]) -> str:
    tool = shutil.which(argv[0])
    if tool is None:
        return ""
    try:
        return subprocess.run([tool, *argv[1:]], capture_output=True, text=True, timeout=_TIMEOUT_S,
                              stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


_thermal_token: int | None = None


def _thermal_level() -> int | None:
    global _thermal_token
    try:
        libc = ctypes.CDLL(None)
        if _thermal_token is None:
            token = ctypes.c_int(0)
            if libc.notify_register_check(b"com.apple.system.thermalpressurelevel", ctypes.byref(token)) != 0:
                return None
            _thermal_token = token.value
        state = ctypes.c_uint64(0)
        if libc.notify_get_state(ctypes.c_int(_thermal_token), ctypes.byref(state)) != 0:
            return None
        return int(state.value)
    except Exception:  # noqa: BLE001 - no libnotify, or a changed symbol: the heat is unknown, never a failure
        return None


_cached: tuple[float, Power] | None = None


def read(*, fresh: bool = False) -> Power:
    """This machine's power now. Cached for a few seconds; ``fresh`` reads again."""
    global _cached
    now = time.time()
    if not fresh and _cached is not None and now - _cached[0] < _CACHE_S:
        return _cached[1]
    if sys.platform != "darwin":
        power = Power(sleeps=False)
    else:
        source, charge = parse_batt(_run(["pmset", "-g", "batt"]))
        power = Power(sleeps=True, source=source, charge=charge,
                      lid_closed=parse_lid(_run(["ioreg", "-r", "-k", "AppleClamshellState", "-d", "1"])),
                      thermal=thermal_name(_thermal_level()))
    _cached = (now, power)
    return power


def reset_for_tests() -> None:
    global _cached
    _cached = None

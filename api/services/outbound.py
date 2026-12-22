"""What Cicada asks public services for on its own, and the person's Off for each (Settings → Privacy & data).

One file, ``$CICADA_HOME/outbound.json`` (0600, atomic, outside every bank), holds the choices the person made. Every
gate reads it through :func:`allowed` each time it is asked, so a switch is true at once in the backend, and in the MCP
server and the CLI, which are other processes. Nothing is cached past the file's own stamp. A step already asking when
a switch goes off finishes the request it is on; the next check of the gate refuses.

**The environment and the choice.** A variable that says off fixes the switch at Off (``fixed``): the choice cannot
open what the setup closed. A variable that says on is only the default, so Off in the app always holds. Feeds are the
one opt-in: their variable set to ``1`` (what the installed background service sets) makes them on by default, unset
makes them off until the person turns them on, and any other value fixes them off.

**What is not here.** What the person asks for with a click (a link they save, Sync now, Check for updates) is never
gated. An account they connected has its own Disconnect. Maps, the weather and app updates are asked by the Mac app,
which keeps those three switches itself.

A file that cannot be read counts as every switch off: an unreadable "off" is never taken for "on".
"""
from __future__ import annotations

import contextlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from api.services import oslock
from api.services.auth import cicada_home

FILENAME = "outbound.json"
LOCK_FILENAME = "outbound.lock"

LOOKUPS = "lookups"
AGENT = "agent"
FEEDS = "feeds"
LOGOS = "logos"
PEOPLE = "people"
PROFILES = "profiles"
SKILLS = "skills"
#: Asks nobody: the usage ledger stays on this computer. It is stored here so one file holds every Off of the page.
USAGE = "usage"

FEED_ENV = "CICADA_ALLOW_FEED_FETCH"
#: The variables that can close each switch. A person's photo is also closed by the logo gate's variable, and the
#: photo from a social profile by both others' (`person_photo`).
_ENV: dict[str, tuple[str, ...]] = {
    LOOKUPS: ("CICADA_ALLOW_CONNECTOR_FETCH",),
    AGENT: ("CICADA_HARNESS_AGENT",),
    FEEDS: (),
    LOGOS: ("CICADA_ALLOW_LOGO_FETCH",),
    PEOPLE: ("CICADA_ALLOW_PERSON_PHOTO_FETCH", "CICADA_ALLOW_LOGO_FETCH"),
    PROFILES: ("CICADA_ALLOW_PERSON_PHOTO_PROXY", "CICADA_ALLOW_PERSON_PHOTO_FETCH", "CICADA_ALLOW_LOGO_FETCH"),
    SKILLS: (),
    USAGE: ("CICADA_TELEMETRY",),
}
IDS: tuple[str, ...] = tuple(_ENV)
#: A switch that asks nothing while another is off: a profile's photo is a photo of a person.
_NEEDS = {PROFILES: PEOPLE}
_OFF = frozenset({"off", "0", "false", "no", "n", "f"})


class OutboundError(ValueError):
    """A switch this module does not have. The message is a sentence for the person."""


@dataclass(frozen=True)
class State:
    id: str
    on: bool
    #: A variable closed it: the app shows the switch, unavailable, and says why.
    fixed: bool = False
    #: The other switch that keeps this one off, when that is the reason.
    off_with: str | None = None


def path() -> Path:
    return cicada_home() / FILENAME


_cache: tuple[str, tuple[int, int, int], dict[str, bool] | None] | None = None


def _choices() -> dict[str, bool] | None:
    """The person's choices, ``{}`` when they made none, ``None`` when the file is there and cannot be read."""
    global _cache
    target = path()
    try:
        st = target.stat()
    except FileNotFoundError:
        return {}
    except OSError:
        return None
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    held = _cache
    if held is not None and held[0] == str(target) and held[1] == stamp:
        return held[2]
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))["switches"]
        # A value that is not a boolean is not a yes.
        found = {k: v is True for k, v in raw.items() if k in _ENV}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        found = None
    _cache = (str(target), stamp, found)
    return found


def _closed_by_env(switch: str) -> bool:
    if switch == FEEDS:
        return os.environ.get(FEED_ENV) not in (None, "1")
    return any(os.environ.get(name, "on").strip().lower() in _OFF for name in _ENV[switch])


def chosen(switch: str) -> bool:
    """The person's choice, or the default where they made none; the environment's Off is not asked here."""
    choices = _choices()
    if choices is None:
        return False
    default = os.environ.get(FEED_ENV) == "1" if switch == FEEDS else True
    return choices.get(switch, default)


def state(switch: str) -> State:
    if _closed_by_env(switch):
        return State(switch, False, fixed=True)
    needs = _NEEDS.get(switch)
    if needs is not None and not allowed(needs):
        return State(switch, False, off_with=needs)
    return State(switch, chosen(switch))


def allowed(switch: str) -> bool:
    """Whether Cicada may ask, now. The one question every gate asks."""
    return state(switch).on


def states() -> list[State]:
    return [state(switch) for switch in IDS]


def update(changes: dict[str, bool]) -> list[State]:
    """Keep the person's choices, several at once. A switch the environment fixed keeps the choice for when it is not."""
    unknown = sorted(set(changes) - set(IDS))
    if unknown:
        raise OutboundError("Cicada has no such switch.")
    with _locked():
        held = _choices()
        # Over an unreadable file every switch read Off; what was not changed stays off, never back to its default.
        base = dict.fromkeys(IDS, False) if held is None else held
        _write({**base, **{k: bool(v) for k, v in changes.items()}})
    return states()


@contextlib.contextmanager
def _locked():
    lock = path().with_name(LOCK_FILENAME)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "a+") as handle:
        oslock.flock(handle, oslock.LOCK_EX)
        try:
            yield
        finally:
            oslock.flock(handle, oslock.LOCK_UN)


def _write(switches: dict[str, bool]) -> None:
    target = path()
    fd, tmp = tempfile.mkstemp(prefix=".outbound-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"switches": switches}, indent=2, sort_keys=True) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise

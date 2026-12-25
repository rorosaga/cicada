"""``$CICADA_HOME/secrets.env`` — the only place Cicada writes API keys.

Keys entered in the companion app land here (0600), never in ``api/.env``,
never in the memory repo. On backend boot and after every write the file is
projected into ``os.environ`` (shell exports win unless ``override=True``),
which is all litellm needs — no settings reload, no restart.

**Windows (G187 W5).** Windows keeps no mode bits, so there the keys live in Credential Manager instead
(:mod:`api.services.wincred`, the keychain rail's Windows form), one generic credential per name for this home.
``secrets.env`` stays the store with ``CICADA_SECRETS_STORE=file`` (a server), and when Credential Manager cannot be
reached. A ``secrets.env`` someone wrote by hand is still read there, and its keys move into Credential Manager at
the next write.

**Sealed (G281, ruling 111d).** Where the person turned it on, the keys are in ``secrets.age`` instead, for a key this
Mac's Secure Enclave holds (:mod:`sealed_keys`, the files and what they protect). This module stays the only door: a
reader never learns which form is in use. Keys that can't be opened are **never** read as "no keys": :func:`sealed_away`
says a name is kept but out of reach, :func:`problem` says it in words, and nothing is written over them.
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from api.services import oslock, wincred
from api.services.auth import cicada_home
from api.services.connections import sealed_keys
from api.services.connections.sealed_keys import LOCKED, CantSeal, KeysLocked  # noqa: F401 — LOCKED is the cards' sentence

logger = logging.getLogger(__name__)

SECRETS_FILE_NAME = "secrets.env"
#: ``file`` keeps ``secrets.env`` as the store on Windows too.
STORE_ENV = "CICADA_SECRETS_STORE"
_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
#: Ruling 128: what the old "your own Reddit app" form kept, a site's password among it. No reader is handed one, no
#: writer keeps one again, and :func:`retire` takes them out of the store at the start.
RETIRED = ("REDDIT_PASSWORD", "REDDIT_USERNAME", "REDDIT_CLIENT_SECRET", "REDDIT_CLIENT_ID")


def secrets_path() -> Path:
    return cicada_home() / SECRETS_FILE_NAME


def _credentials() -> str | None:
    """Windows: this home's Credential Manager prefix; ``None`` where ``secrets.env`` is the store."""
    if not wincred.available() or (os.environ.get(STORE_ENV) or "").strip().lower() == "file":
        return None
    return wincred.prefix(cicada_home(), "env")


#: One change at a time: every write is read, change, write.
_changing = threading.RLock()


class _one_change:
    """Held for a read-change-write, in this process and across Cicada's others (a folder lock, ``oslock``)."""

    depth = 0       # the folder lock is one per process: a nested change is already inside it

    def __enter__(self):
        _changing.acquire()
        self.fd = None
        _one_change.depth += 1
        try:
            if _one_change.depth > 1:
                return
            home = cicada_home()
            home.mkdir(parents=True, exist_ok=True)
            self.fd = os.open(home / ".secrets.lock", os.O_RDWR | os.O_CREAT, 0o600)
            oslock.flock(self.fd, oslock.LOCK_EX)
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        _one_change.depth -= 1
        _changing.release()


def location() -> str:
    """Where a pasted key is kept, for a card's one line."""
    if _credentials() is None and sealed_keys.is_on():
        return "Cicada's sealed file on this Mac"
    return "Windows Credential Manager" if _credentials() is not None else f"{secrets_path()} (0600)"


def stored() -> dict[str, str]:
    """Every key Cicada keeps, by name (what a test or a status check reads; never logged)."""
    return _read()


def _read() -> dict[str, str]:
    out: dict[str, str] = {}
    prefix = _credentials()
    if prefix is not None:
        try:
            for name in wincred.names(prefix):
                value = wincred.read(prefix + name)
                if value is not None:
                    out[name] = value.decode("utf-8")
        except OSError as exc:
            logger.warning(f"secrets: Credential Manager could not be read ({exc.errno}); secrets.env only")
    elif sealed_keys.is_on():
        _kept_names(sealed_keys.names())
        try:
            out.update(sealed_keys.read())
        except KeysLocked:
            _said_locked()
    else:
        _kept_names(())
    out.update(_read_file())      # a file there is newer: written by hand, or while Credential Manager failed
    return out


def _read_file() -> dict[str, str]:
    path = secrets_path()
    if not path.exists():
        return {}
    return sealed_keys.parse(path.read_text(encoding="utf-8"))


_locked_said_at = 0.0
#: The names the sealed files hold, as of the last read of them. What :func:`sealed_away` answers from, so a card or a
#: route polled on the event loop reads no file (``test_polled_routes_off_loop``).
_sealed_names: frozenset[str] = frozenset()


def _kept_names(names) -> None:
    global _sealed_names
    _sealed_names = frozenset(names)


def _said_locked() -> None:
    """Once in ten minutes: every connector reads the keys, and the card already says it to the person."""
    global _locked_said_at
    if time.monotonic() - _locked_said_at > 600 or not _locked_said_at:
        _locked_said_at = time.monotonic()
        logger.warning("secrets: the sealed keys can't be opened here")


def _write(values: dict[str, str]) -> None:
    prefix = _credentials()
    if prefix is not None:
        try:
            held = set(wincred.names(prefix))
            for name, value in values.items():
                wincred.write(prefix + name, value.encode("utf-8"))
            for name in held - set(values):
                wincred.delete(prefix + name)
        except OSError as exc:
            logger.warning(f"secrets: Credential Manager refused a write ({exc.errno}); keeping secrets.env instead")
        else:
            secrets_path().unlink(missing_ok=True)      # its keys are in Credential Manager now
            return
    elif sealed_keys.is_on():
        if not secrets_path().exists():
            sealed_keys.write(values)
        elif not sealed_keys.finish_on(values, secrets_path()):      # one written by hand beside it: taken in
            raise KeysLocked
        return
    _write_file(values)


def _write_file(values: dict[str, str]) -> None:
    sealed_keys.put(secrets_path(), sealed_keys.render(values).encode("utf-8"))


def load_secrets(*, override: bool = False) -> dict[str, str]:
    values = {name: value for name, value in _read().items() if name not in RETIRED}
    for name, value in values.items():
        if override or not os.environ.get(name):
            os.environ[name] = value
    return values


def validate_secret_value(value: str) -> None:
    """Raise ``ValueError`` unless ``value`` is a single non-empty line —
    the same shape ``set_secret`` itself enforces, exposed separately so a
    caller can validate a whole BATCH of values before writing any of them
    (an all-or-nothing multi-field credential save, e.g.)."""
    if "\n" in value or "\r" in value or not value.strip():
        raise ValueError("secret value must be a single non-empty line")


def set_secret(name: str, value: str) -> None:
    if not _NAME_RE.match(name):
        raise ValueError(f"invalid secret name: {name!r}")
    if name in RETIRED:
        raise ValueError(f"Cicada no longer keeps {name}")
    validate_secret_value(value)
    with _one_change():
        if locked():
            # The old keys can't be opened. This one starts a new sealed file; the old pair waits, never written over.
            sealed_keys.start_again({name: value.strip()})
            if secrets_path().exists():
                sealed_keys.finish_on({**_read(), name: value.strip()}, secrets_path())
        else:
            values = _read()
            values[name] = value.strip()
            _write(values)
    os.environ[name] = value.strip()


def remove_secret(name: str) -> None:
    with _one_change():
        if locked():
            plain = _read_file()
            if plain.pop(name, None) is not None:
                _write_file(plain)
        else:
            values = _read()
            values.pop(name, None)
            _write(values)
        if _credentials() is None and name in sealed_keys.names():
            sealed_keys.forget(name)
            _kept_names(sealed_keys.names())
    os.environ.pop(name, None)
    mark_verified(name, None)


def retire(leave: Callable[[frozenset[str]], dict[str, str]] = lambda gone: {}) -> frozenset[str]:
    """Take every :data:`RETIRED` name out of the store, by name alone: no value is compared, returned or logged.
    Answers the names that were there. ``leave(names)`` is what the same write puts in their place (a note that they
    went), so a crash can't lose it. Sealed keys that can't be opened now are left for the next call, once they open;
    nothing reads a retired name meanwhile. Raises when the store refuses the write, with every key where it was."""
    for name in RETIRED:
        os.environ.pop(name, None)
    with _one_change():
        _retire_unfinished()
        if locked():
            plain = _read_file()
            gone = frozenset(plain).intersection(RETIRED)
            if gone:
                _write_file({n: v for n, v in plain.items() if n not in gone})
            return gone
        values = _read()
        gone = frozenset(values).intersection(RETIRED)
        if gone:
            kept = {n: v for n, v in values.items() if n not in gone}
            _write({**leave(gone), **kept})
        if _credentials() is None:
            for name in sealed_keys.names().intersection(RETIRED):      # a pair set aside: never brought back from it
                sealed_keys.forget(name)
            _kept_names(sealed_keys.names())
    for name in gone:
        mark_verified(name, None)
    return gone


def _retire_unfinished() -> None:
    """A write that was killed leaves its temporary copy of the file behind. Under the lock no write is under way, so
    any copy found is such a one."""
    for path in cicada_home().glob(".secrets-*"):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            held = sealed_keys.parse(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):      # a sealed one is not text
            continue
        if set(held).intersection(RETIRED):
            sealed_keys.put(path, sealed_keys.render({n: v for n, v in held.items() if n not in RETIRED}).encode("utf-8"))


# --- G281: sealed on this computer --------------------------------------------------------------------------------

RETRY_S = 30


def locked() -> bool:
    """The keys are sealed here and can't be opened now."""
    if _credentials() is not None or not sealed_keys.is_on():
        return False
    try:
        sealed_keys.read()
    except KeysLocked:
        return True
    return False


def keep_trying(every: float = RETRY_S, slower: float = 300, *,
                then: Callable[[], None] = lambda: None) -> threading.Thread:
    """Until the sealed keys open: every 30 s for ten minutes, then every five. Opened, they reach the environment as
    at any start, so a read due at night finds them; ``then`` is what a start does between the two."""
    def run() -> None:
        started = time.monotonic()
        while locked():
            time.sleep(every if time.monotonic() - started < 600 else slower)
        settle()
        then()
        logger.info(f"secrets: {len(load_secrets())} sealed key(s) opened")

    thread = threading.Thread(target=run, name="sealed-keys", daemon=True)
    thread.start()
    return thread


def sealed_away(name: str) -> bool:
    """``name`` is kept on this computer, sealed, and can't be opened now. Never true for a key in use. Reads no file:
    the names are those of the last read (every ``load_secrets``), and :func:`keep_trying` opens the keys once it can."""
    return name in _sealed_names and not has_key_now(name)


def kept(name: str) -> bool:
    """The person gave Cicada this key, whether or not it can be opened now. What a *choice* rests on (which embedding
    model a memory uses), so a key out of reach for a night never changes one."""
    return has_key_now(name) or sealed_away(name)


def seal_state() -> dict:
    """``{available, on, problem, names}`` for Settings. ``names`` are the keys that can't be opened, never a value."""
    if _credentials() is not None:
        return {"available": False, "on": False, "problem": None, "names": []}
    _kept_names(sealed_keys.names() if sealed_keys.is_on() or sealed_keys.names() else ())
    out_of_reach = sorted(n for n in _sealed_names if not has_key_now(n))
    stuck = locked()
    return {"available": sealed_keys.available(), "on": sealed_keys.is_on(),
            "problem": sealed_keys.LOCKED if stuck or out_of_reach else None, "names": out_of_reach}


def set_sealed(on: bool) -> dict:
    """The person's switch. Raises :class:`CantSeal` or :class:`KeysLocked` in words, with every key where it was."""
    if _credentials() is not None:
        raise CantSeal("Windows already keeps these keys in Credential Manager.")
    with _one_change():
        if on and not sealed_keys.is_on():
            sealed_keys.turn_on(_read_file(), secrets_path())
        elif not on and sealed_keys.is_on():
            sealed_keys.turn_off({**sealed_keys.read(), **_read_file()}, secrets_path())
    return seal_state()


def settle() -> None:
    """At the backend's start: finish a switch a crash cut short, take in a ``secrets.env`` written by hand beside the
    sealed file, and bring back keys that were set aside and can be opened now. Never raises into a start."""
    if _credentials() is not None or not (sealed_keys.is_on() or sealed_keys.names()):
        return
    try:
        with _one_change():
            _settle()
    except (OSError, CantSeal, KeysLocked) as exc:
        logger.warning(f"secrets: the sealed keys were left as they are ({type(exc).__name__})")


def _settle() -> None:
    plain = secrets_path()
    if sealed_keys.turning_off():
        sealed_keys.finish_off(_read_file(), plain)
        return
    if plain.exists():
        values = _read()
        if not sealed_keys.finish_on(values, plain):
            logger.warning("secrets: secrets.env is still there; its keys could not be sealed here")
            return
    for lock_path, values in sealed_keys.set_aside():
        if values is None or locked():
            continue
        now = _read()
        if set(values) - set(now):
            sealed_keys.write({**values, **now})
        sealed_keys.drop_aside(lock_path)


# --- G50/G215: what the key card may show about a key — never the key ---------------------------------------------

CHECKS_FILE_NAME = "key_checks.json"


def where(name: str) -> str | None:
    """``file`` when the key Cicada uses is the one in ``secrets.env``, ``environment`` when the backend inherited a
    different value from a shell export (which wins, ``load_secrets``), ``None`` when there is no key. Sealed (G281):
    ``sealed`` in place of ``file``, and ``unopened`` for a key that is kept but can't be opened now."""
    value = (os.environ.get(name) or "").strip()
    if not value:
        return "unopened" if sealed_away(name) else None
    if _read().get(name) != value:
        return "environment"
    return "sealed" if _credentials() is None and sealed_keys.is_on() else "file"


def hint(name: str) -> str | None:
    """The last four characters, after an ellipsis — the only part of a key any answer carries. A key of eight
    characters or fewer shows none of itself."""
    value = (os.environ.get(name) or "").strip()
    if not value:
        return None
    return f"…{value[-4:]}" if len(value) > 8 else "…"


def _checks_path() -> Path:
    return cicada_home() / CHECKS_FILE_NAME


def _read_checks() -> dict[str, str]:
    import json

    try:
        data = json.loads(_checks_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def mark_verified(name: str, when: str | None) -> None:
    """Record (or, with ``None``, forget) when the provider last accepted ``name``'s key. Names and times only."""
    import json

    checks = _read_checks()
    if when is None:
        if name not in checks:
            return
        checks.pop(name)
    else:
        checks[name] = when
    path = _checks_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".key_checks-", text=True)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(checks, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def verified_at(name: str) -> str | None:
    return _read_checks().get(name)


def has_key_now(name: str) -> bool:
    return bool((os.environ.get(name) or "").strip())


def has_secret(name: str) -> bool:
    return has_key_now(name)

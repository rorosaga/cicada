"""The saved keys and sign-ins, sealed on this computer (G281, ruling 111d): ``secrets.env``'s sealed form.

Off until the person turns it on (Settings → Privacy). On, ``$CICADA_HOME`` holds, instead of ``secrets.env``:

* ``secrets.age``: the same lines in the standard ``age`` format (``pyrage``), for one random ``age`` key;
* ``secrets.lock.json``: that key locked by this Mac's Secure Enclave (:mod:`enclave`), and the saved keys' names, so
  a computer that can't open them can still say which to paste again.

**What it stops:** files copied off this Mac. **What it doesn't:** another program in this account on this Mac.
Losing it costs no memory: every key in it can be pasted or signed in again.

**Never in between.** ``secrets.env`` goes only after a process of its own has opened the sealed files from disk and
found the same keys. While both exist the plain file wins and :func:`settle` finishes whichever move was under way.

**Can't be opened** (another Mac's copy, a wiped chip): :class:`KeysLocked`. Nothing is guessed, written over or
deleted: a newly pasted key starts a new sealed file, and the old pair is set aside (``secrets-unopened-*``) and tried
again at each start, so a chip that was only not ready yet loses nothing.

Only ``connections/secrets.py`` uses this module; every other reader goes through that one.
"""
from __future__ import annotations

import hmac
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from loguru import logger

from api.services import osproc
from api.services.auth import cicada_home
from api.services.connections import enclave

SEALED = "secrets.age"
LOCK = "secrets.lock.json"
ASIDE = "secrets-unopened-"
FORMAT = 1
CHECK_TIMEOUT_S = 60

LOCKED = "The saved keys can't be opened on this computer. Paste the key again."
CANT_SEAL = "Cicada couldn't seal the keys, so nothing changed."
NO_CHIP = "This computer has no Secure Enclave Cicada can use."


class KeysLocked(RuntimeError):
    """The keys are sealed and can't be opened here, now."""

    def __init__(self, sentence: str = LOCKED):
        super().__init__(sentence)


class CantSeal(RuntimeError):
    """Sealing or unsealing did not happen; the keys are where they were."""


_guard = threading.RLock()
#: The opened ``age`` key, by the locked copy it came from: the helper runs once per process, not once per read.
_opened: dict[str, str] = {}
#: A locked copy that did not open, and when: many readers asking at once start one helper, not one each.
_refused: dict[str, float] = {}
REFUSED_S = 10


def _path(name: str, home: Path | None = None) -> Path:
    return (home or cicada_home()) / name


def render(values: dict[str, str]) -> str:
    return "".join(f"{name}={value}\n" for name, value in values.items())


def parse(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        out[name.strip()] = value.strip()
    return out


def put(path: Path, data: bytes) -> None:
    """``data`` at ``path``, 0600, whole or not at all, and on the disk before anything else is removed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".secrets-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _meta(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def is_on() -> bool:
    """The person sealed the keys here. True also when the sealed file is missing or damaged: that is "can't be
    opened", never "no keys"."""
    return _path(LOCK).exists() or _path(SEALED).exists()


def turning_off() -> bool:
    return bool((_meta(_path(LOCK)) or {}).get("turningOff"))


def available() -> bool:
    return enclave.available()


def _pairs() -> list[Path]:
    """The locked copies set aside, oldest first."""
    return sorted(cicada_home().glob(f"{ASIDE}*.json"))


def names() -> set[str]:
    """Every key the sealed files are said to hold, whether or not they can be opened."""
    out: set[str] = set()
    for path in (_path(LOCK), *_pairs()):
        out |= {str(n) for n in (_meta(path) or {}).get("names") or []}
    return out


# --------------------------------------------------------------------------- open and write

def _identity(lock_path: Path):
    from pyrage import x25519

    meta = _meta(lock_path)
    if meta is None or meta.get("format") != FORMAT or not isinstance(meta.get("key"), dict):
        raise KeysLocked
    slot = json.dumps(meta["key"], sort_keys=True)
    with _guard:
        if slot not in _opened:
            if slot in _refused and time.monotonic() - _refused[slot] < REFUSED_S:
                raise KeysLocked
            try:
                _opened[slot] = enclave.unlock(meta["key"]).decode("ascii")
            except (enclave.EnclaveError, UnicodeDecodeError):
                _refused[slot] = time.monotonic()
                raise KeysLocked from None
        try:
            return x25519.Identity.from_str(_opened[slot])
        except Exception:  # noqa: BLE001 — the library's own error type: not a key it can use
            _opened.pop(slot, None)
            raise KeysLocked from None


def _open(sealed_path: Path, lock_path: Path) -> dict[str, str]:
    import pyrage

    identity = _identity(lock_path)
    try:
        return parse(pyrage.decrypt(sealed_path.read_bytes(), [identity]).decode("utf-8"))
    except (OSError, UnicodeDecodeError, pyrage.DecryptError):
        raise KeysLocked from None


def read() -> dict[str, str]:
    """The sealed keys. Raises :class:`KeysLocked`; never an empty answer for a file it could not open."""
    gone = set((_meta(_path(LOCK)) or {}).get("removed") or [])
    return {k: v for k, v in _open(_path(SEALED), _path(LOCK)).items() if k not in gone}


def _seal_bytes(values: dict[str, str], identity) -> bytes:
    import pyrage

    text = render(values).encode("utf-8")
    sealed = pyrage.encrypt(text, [identity.to_public()])
    if not hmac.compare_digest(pyrage.decrypt(sealed, [identity]), text):
        raise CantSeal(CANT_SEAL)
    return sealed


def _say(meta: dict, values: dict[str, str]) -> bytes:
    kept = {k: v for k, v in meta.items() if k != "removed"}      # what was removed is not in ``values`` any more
    return json.dumps({**kept, "names": sorted(values)}, indent=1).encode("utf-8")


def write(values: dict[str, str]) -> None:
    """Replace the sealed keys. Raises :class:`KeysLocked` when they can't be opened: never written blind."""
    identity, meta = _identity(_path(LOCK)), _meta(_path(LOCK)) or {}
    put(_path(SEALED), _seal_bytes(values, identity))
    put(_path(LOCK), _say(meta, values))


def _new(values: dict[str, str]) -> tuple[bytes, bytes]:
    """``(sealed file, locked key)`` under a new key, written nowhere yet."""
    from pyrage import x25519

    if not enclave.available():
        raise CantSeal(NO_CHIP)
    identity = x25519.Identity.generate()
    try:
        locked = enclave.lock(str(identity).encode("ascii"))
    except enclave.EnclaveError:
        raise CantSeal(CANT_SEAL) from None
    return _seal_bytes(values, identity), _say({"format": FORMAT, "key": locked}, values)


# --------------------------------------------------------------------------- on and off

def _checked(values: dict[str, str]) -> bool:
    """A process of its own, with nothing from this one, opens the files on disk and finds the same keys. It gets the
    expected keys by pipe and answers yes or no."""
    held = set(names()) | set(parse(render(values)))
    env = {k: v for k, v in os.environ.items() if k not in held} | {"CICADA_HOME": str(cicada_home())}
    try:
        done = subprocess.run([sys.executable, "-m", "api.services.connections.sealed_keys"],
                              input=render(values).encode("utf-8"), capture_output=True, env=env,
                              cwd=Path(__file__).resolve().parents[3], timeout=CHECK_TIMEOUT_S, **osproc.group())
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0 and done.stdout.strip() == b"same"


def turn_on(values: dict[str, str], plain: Path) -> None:
    """Seal ``values`` and, once a separate process has opened them, remove ``plain``. Raises :class:`CantSeal` with
    the plain file untouched."""
    sealed, lock = _new(values)
    put(_path(LOCK), lock)           # first: with it and the plain file, a crash here is finished at the next start
    put(_path(SEALED), sealed)
    if not _checked(values):
        _path(SEALED).unlink(missing_ok=True)
        _path(LOCK).unlink(missing_ok=True)
        raise CantSeal(CANT_SEAL)
    plain.unlink(missing_ok=True)


def finish_on(values: dict[str, str], plain: Path) -> bool:
    """Sealed keys with a plain file beside them (a crash half way, or one written by hand): the plain one's are taken
    in, checked, and it goes. ``False`` and both files kept when they can't be opened or don't check."""
    try:
        write(values)
    except (KeysLocked, CantSeal, OSError):
        return False
    if not _checked(values):
        return False
    plain.unlink(missing_ok=True)
    return True


def turn_off(values: dict[str, str], plain: Path) -> None:
    """Write ``values`` back to ``plain``, read it again, then remove the sealed files."""
    put(_path(LOCK), json.dumps({**(_meta(_path(LOCK)) or {}), "turningOff": True}, indent=1).encode("utf-8"))
    finish_off(values, plain)


def finish_off(values: dict[str, str], plain: Path) -> None:
    """The rest of :func:`turn_off`, also after a crash: ``values`` is what the plain file holds so far."""
    if _path(SEALED).exists():
        values = {**read(), **values}
        put(plain, render(values).encode("utf-8"))
        if parse(plain.read_text(encoding="utf-8")) != values:
            raise CantSeal("Cicada couldn't write the keys back, so they are still sealed.")
        _path(SEALED).unlink(missing_ok=True)
    _path(LOCK).unlink(missing_ok=True)
    _opened.clear()


# --------------------------------------------------------------------------- when they can't be opened

def start_again(values: dict[str, str]) -> None:
    """The person pasted a key while the old ones can't be opened: a new sealed file for it, the old pair set aside."""
    sealed, lock = _new(values)
    stamp = f"{ASIDE}{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(2).hex()}"
    for name, kept in ((SEALED, f"{stamp}.age"), (LOCK, f"{stamp}.json")):
        if _path(name).exists():                    # copied, not moved: a crash here leaves the old pair whole
            put(_path(kept), _path(name).read_bytes())
    put(_path(LOCK), lock)
    put(_path(SEALED), sealed)


def forget(name: str) -> None:
    """The person removed a key that can't be opened: no longer named, and not brought back if it opens later."""
    for path in (_path(LOCK), *_pairs()):
        meta = _meta(path)
        if meta is None or name not in (meta.get("names") or []):
            continue
        meta["names"] = [n for n in meta.get("names") or [] if n != name]
        meta["removed"] = sorted({*(meta.get("removed") or []), name})
        put(path, json.dumps(meta, indent=1).encode("utf-8"))


def set_aside() -> list[tuple[Path, dict[str, str] | None]]:
    """The pairs set aside, each with its keys, or ``None`` while it still can't be opened."""
    out: list[tuple[Path, dict[str, str] | None]] = []
    for lock_path in _pairs():
        try:
            gone = set((_meta(lock_path) or {}).get("removed") or [])
            out.append((lock_path, {k: v for k, v in _open(lock_path.with_suffix(".age"), lock_path).items()
                                    if k not in gone}))
        except KeysLocked:
            out.append((lock_path, None))
    return out


def drop_aside(lock_path: Path) -> None:
    lock_path.with_suffix(".age").unlink(missing_ok=True)
    lock_path.unlink(missing_ok=True)


def reset_for_tests() -> None:
    _opened.clear()
    _refused.clear()
    enclave._available.clear()


def _check_main() -> int:
    """The child of :func:`_checked`."""
    expected = sys.stdin.buffer.read()
    logger.remove()
    try:
        same = hmac.compare_digest(render(read()).encode("utf-8"), expected)
    except KeysLocked:
        same = False
    print("same" if same else "different")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(_check_main())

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
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
from pathlib import Path

from api.services import wincred
from api.services.auth import cicada_home

logger = logging.getLogger(__name__)

SECRETS_FILE_NAME = "secrets.env"
#: ``file`` keeps ``secrets.env`` as the store on Windows too.
STORE_ENV = "CICADA_SECRETS_STORE"
_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def secrets_path() -> Path:
    return cicada_home() / SECRETS_FILE_NAME


def _credentials() -> str | None:
    """Windows: this home's Credential Manager prefix; ``None`` where ``secrets.env`` is the store."""
    if not wincred.available() or (os.environ.get(STORE_ENV) or "").strip().lower() == "file":
        return None
    return wincred.prefix(cicada_home(), "env")


def location() -> str:
    """Where a pasted key is kept, for a card's one line."""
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
    out.update(_read_file())      # a file there is newer: written by hand, or while Credential Manager failed
    return out


def _read_file() -> dict[str, str]:
    path = secrets_path()
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        out[name.strip()] = value.strip()
    return out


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
    _write_file(values)


def _write_file(values: dict[str, str]) -> None:
    path = secrets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".secrets-", text=True)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for name, value in values.items():
            fh.write(f"{name}={value}\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def load_secrets(*, override: bool = False) -> dict[str, str]:
    values = _read()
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
    validate_secret_value(value)
    values = _read()
    values[name] = value.strip()
    _write(values)
    os.environ[name] = value.strip()


def remove_secret(name: str) -> None:
    values = _read()
    values.pop(name, None)
    _write(values)
    os.environ.pop(name, None)
    mark_verified(name, None)


# --- G50/G215: what the key card may show about a key — never the key ---------------------------------------------

CHECKS_FILE_NAME = "key_checks.json"


def where(name: str) -> str | None:
    """``file`` when the key Cicada uses is the one in ``secrets.env``, ``environment`` when the backend inherited a
    different value from a shell export (which wins, ``load_secrets``), ``None`` when there is no key."""
    value = (os.environ.get(name) or "").strip()
    if not value:
        return None
    return "file" if _read().get(name) == value else "environment"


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


def has_secret(name: str) -> bool:
    return bool((os.environ.get(name) or "").strip())

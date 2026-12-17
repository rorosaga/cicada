"""Which credential the Anthropic API engine uses: the person's stored key, or their own sign-in through `ant` (G237).

The owner, 2026-12-05, after a stored key began to be refused overnight: a keyless sign-in that is easier for people.
Anthropic's own CLI, ``ant``, signs in through the browser (``ant auth login``) and keeps a profile under
``~/.config/anthropic/`` (``ANTHROPIC_CONFIG_DIR``); the SDK reads that profile and refreshes its token itself.
Cicada stores no token for this path, never reads the profile's credentials file, and never prints one.

Invariants:

1. **The person chooses** (rulings 31, 36 D1, 63). ``key`` is the default and what every install had before; ``signin``
   is set only by their tap on the sign-in row's *Use* (``PUT /connections/<id>/prefs {"credential": ...}``). A stored
   key shadows the profile in the SDK's own chain, so the engine never relies on that chain: each path builds its
   client with its credential named (``anthropic_engine``). Auto never reaches either path (both are the key engine).
2. **No secret is read here.** Whether a profile exists is a stat of its two files; whether it is signed in is what
   ``ant auth status`` says (``connections.anthropic_signin``). Neither the token nor the file's contents leave the SDK.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

#: Where the choice lives: the Anthropic key's own entry in ``connections.json`` (user choices only).
PREF_CONNECTION = "byok-anthropic"
PREF_KEY = "credential"
KEY = "key"
SIGNIN = "signin"
CHOICES = (KEY, SIGNIN)
#: The connection id of the sign-in row (``GET /connections``, ``/providers``).
SIGNIN_CONNECTION = "anthropic-signin"

#: What ``ant auth status`` last said (``connections.anthropic_signin`` writes it): ``(monotonic time, signed in)``.
_last_status: tuple[float, bool] | None = None
STATUS_FRESH_S = 15 * 60.0


def _prefs_path() -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / "connections.json"   # ``registry.PREFS_FILE_NAME``, without importing the registry


def choice() -> str:
    """``signin`` only when the person chose it; ``key`` otherwise (unreadable prefs included)."""
    import json

    try:
        prefs = json.loads(_prefs_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return KEY
    value = ((prefs.get(PREF_CONNECTION) or {}) if isinstance(prefs, dict) else {}).get(PREF_KEY)
    return SIGNIN if value == SIGNIN else KEY


def uses_signin() -> bool:
    return choice() == SIGNIN


def note_status(signed_in: bool) -> None:
    global _last_status
    _last_status = (time.monotonic(), bool(signed_in))


def reset() -> None:
    global _last_status
    _last_status = None


def profile_present() -> bool:
    """The active profile's config and credentials files exist (a stat, never a read of the credentials). ``False`` if
    the SDK cannot say (a renamed private helper), so a broken check never claims a sign-in."""
    try:
        from anthropic.lib.credentials._constants import (_active_profile, _config_file_path,
                                                         _credentials_file_path)

        profile = _active_profile()
        return _config_file_path(profile).is_file() and _credentials_file_path(profile).is_file()
    except Exception:  # noqa: BLE001 — a missing or invalid profile is "not signed in"
        return False


def signed_in() -> bool:
    """Signed in as far as Cicada can tell without a call: the last ``ant auth status`` when it is recent, else the
    profile's files. An expired sign-in is said when a call is refused (``anthropic_engine``), never guessed here."""
    if _last_status is not None and time.monotonic() - _last_status[0] < STATUS_FRESH_S:
        return _last_status[1] and profile_present()
    return profile_present()


def usable() -> bool:
    """The Anthropic API engine has the credential the person chose: their key, or their sign-in."""
    if uses_signin():
        return signed_in()
    from api.services import anthropic_models

    return bool((os.environ.get(anthropic_models.KEY_ENV) or "").strip())

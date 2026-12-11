"""G212: the sentence a person reads when they pair a phone covers everything its token reaches."""
from __future__ import annotations

import re
from types import SimpleNamespace

from api import cli_app
from api.services import auth, device_tokens
from api.services.connectors import ADAPTERS

#: Reads that show the person their own phone's state or the Mac's, and change nothing: no part of the sentence.
_QUIET = {"/capture/privacy"}


def _reached() -> set[str]:
    paths = {path for _, path in auth.CAPTURE_ROUTES}
    paths |= {re.sub(r"[\[(\\].*", "", rx.pattern) for _, rx in auth.CAPTURE_ROUTE_PATTERNS}
    connector = sorted(ADAPTERS)[0]
    assert auth.capture_route("POST", f"/sources/connectors/{connector}/authorize")
    paths.add(f"/sources/connectors/{connector}/authorize")
    return paths - _QUIET


def test_every_route_a_phone_reaches_is_in_the_sentence():
    unsaid = {p for p in _reached()
              if not any(p.startswith(prefix) for _, prefixes in device_tokens.PHONE_CAN for prefix in prefixes)}
    assert not unsaid, f"device_tokens.PHONE_CAN says nothing of {sorted(unsaid)}"


def test_every_part_of_the_sentence_is_still_true():
    for words, prefixes in device_tokens.PHONE_CAN:
        for prefix in prefixes:
            assert any(p.startswith(prefix) for p in _reached()), f"a phone no longer reaches {prefix} ({words})"


def test_the_command_says_it_and_never_links_and_notes_only(monkeypatch):
    answer = {"code": "ABCD2345", "kind": "capture", "qr": {"v": 1, "url": "https://home.example", "code": "ABCD2345"},
              "pairing": {"expiresAt": "2026-12-10T12:00:00Z"}}
    monkeypatch.setattr(cli_app, "require_person", lambda what: None)
    monkeypatch.setattr(cli_app, "call", lambda *a, **k: answer)
    monkeypatch.setattr(cli_app, "_warn", lambda boot: [])
    text = cli_app.cmd_device_pair(None, SimpleNamespace()).text
    flat = " ".join(text.split())
    assert all(words in flat for words, _ in device_tokens.PHONE_CAN) and "only" not in flat
    assert device_tokens.phone_can() in cli_app.cmd_device_pair(None, SimpleNamespace(json=True)).text
    answer["kind"] = "full"
    assert "read every page" not in cli_app.cmd_device_pair(None, SimpleNamespace()).text

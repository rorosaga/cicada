"""What a person reads when they pair a device in a terminal (G212, owner 2026-12-11): `api/cli_pair.py`."""
from __future__ import annotations

import io
import json
import re
import socket
from types import SimpleNamespace

import pytest

from api import cli_app, cli_pair
from api.cli_types import Refusal

URL = "https://cicada-mac.tail1234.ts.net"


class Terminal(io.StringIO):
    def isatty(self):
        return True


def _answer(**over):
    return {"code": "ABCD-EFGH", "kind": "capture", "qr": {"v": 1, "url": URL, "code": "ABCD-EFGH"},
            "pairing": {"createdAt": "2026-12-11T01:09:00+00:00", "expiresAt": "2026-12-11T01:19:00+00:00"},
            "reach": {"url": URL, "skipped": []}, **over}


def _bare(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


@pytest.fixture(autouse=True)
def _madrid(monkeypatch):
    import time

    monkeypatch.setenv("TZ", "Europe/Madrid")
    monkeypatch.delenv("NO_COLOR", raising=False)
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_the_card_has_the_address_and_code_alone_on_their_lines_and_a_local_time():
    lines = _bare(cli_pair.card(_answer(), stream=Terminal(), columns=50)).splitlines()
    assert URL in lines and "ABCD-EFGH" in lines
    flat = " ".join(" ".join(lines).split())
    assert "good for 10 minutes, until 02:19" in flat
    assert "{" not in flat and "/pair" not in flat and "+00:00" not in flat and "—" not in flat
    assert "  • read and search every page" in lines


@pytest.mark.parametrize("columns", [50, 44, 120])
def test_nothing_but_an_address_or_a_command_is_wider_than_a_phones_terminal(columns):
    answer = _answer(reach={"url": URL, "skipped": [
        {"via": "node", "url": "https://left-out.tail1234.ts.net", "why": "Its certificate failed. Cicada tries again "
                                                                         "by itself."}]})
    for line in _bare(cli_pair.card(answer, stream=Terminal(), columns=columns)).splitlines():
        assert len(line) <= min(50, columns) or line.startswith("https://"), line


def test_the_qr_is_dark_on_light_and_carries_exactly_the_payload():
    segno = pytest.importorskip("segno")
    drawn = cli_pair.qr(_answer()["qr"], 50)
    rows = drawn.splitlines()
    assert all(r.startswith("\x1b[38;5;16;48;5;231m") and r.endswith("\x1b[0m") for r in rows)
    want = segno.make(json.dumps(_answer()["qr"], separators=(",", ":")), error="l", micro=False, boost_error=False)
    got = []
    for row in _bare(drawn).splitlines():
        got.append([c in "▀█" for c in row])
        got.append([c in "▄█" for c in row])
    matrix = [[bool(v) for v in row] for row in want.matrix_iter(border=4)]
    assert got[:len(matrix)] == matrix
    # G279: the home's key and a long address still fit a 50-column terminal.
    home = {"v": 1, "url": "https://cicada-server-2.a-rather-long-name.ts.net", "code": "ABCD-EFGH", "home": "q7X0n4bT9sVbLw2Zr8Kp1Dm5Hc6Fy3Gj0Ue-Ao_Ni7M"}
    assert max(len(r) for r in _bare(cli_pair.qr(home, 50)).splitlines()) <= 50
    assert cli_pair.qr(_answer()["qr"], 20) is None          # too narrow: the address and code still say it all


def test_no_terminal_no_qr_and_no_colours():
    text = cli_pair.card(_answer(), stream=io.StringIO(), columns=50)
    assert "\x1b" not in text and "█" not in text and "scan" not in text


def test_without_an_address_it_says_what_to_do_and_draws_no_qr():
    answer = _answer(qr={"v": 1, "url": None, "code": "ABCD-EFGH"},
                     reach={"url": None, "serveCommand": "tailscale serve --bg --https=8443 8000", "skipped": []})
    text = _bare(cli_pair.card(answer, stream=Terminal(), columns=50))
    assert "tailscale serve --bg --https=8443 8000" in text.splitlines() and "█" not in text


def test_json_is_the_machines_answer_unchanged(monkeypatch):
    monkeypatch.setattr(cli_app, "require_person", lambda what: None)
    monkeypatch.setattr(cli_app, "call", lambda *a, **k: _answer())
    monkeypatch.setattr(cli_app, "_warn", lambda boot: [])
    got = cli_app.cmd_device_pair(None, SimpleNamespace(json=True))
    assert got.data == _answer() and got.text.startswith("Pairing code: ABCD-EFGH   (good until 2026-12-11T01:19:00+00")
    assert f'QR payload: {{"v":1,"url":"{URL}","code":"ABCD-EFGH"}}' in got.text


def test_a_busy_backend_is_called_busy(monkeypatch):
    """2026-12-11: the first try during Sleep was refused as a memory that could not be confirmed."""
    silent = socket.socket()
    silent.bind(("127.0.0.1", 0))
    silent.listen(5)                                         # connects, and never answers
    monkeypatch.setattr(cli_app, "CONFIRM_TIMEOUT_S", 0.3)
    monkeypatch.setattr(cli_app, "_warn", lambda boot: ["root_unverified"])
    boot = SimpleNamespace(probe={"state": "unverified"}, backend_url=f"http://127.0.0.1:{silent.getsockname()[1]}",
                           root="/nowhere", pin=SimpleNamespace(id="b"), client=False)
    with pytest.raises(Refusal) as refused:
        cli_app._confirm_root(boot)
    silent.close()
    assert refused.value.code == "root_unverified" and "busy" in str(refused.value)


# --- the rest of what a person types (owner 2026-12-11) ---------------------------------------------------------------


@pytest.mark.parametrize("stamp, said", [
    ("2026-12-11T01:19:00+00:00", "today 02:19"),
    ("2026-12-10T20:40:00Z", "yesterday 21:40"),
    ("2026-12-04T17:05:00+00:00", "Dec 4th 18:05"),
    ("2025-12-04T17:05:00+00:00", "Dec 4th, 2025"),
    ("not a time", "not a time"),
])
def test_a_stored_time_is_said_on_this_computers_clock(stamp, said):
    from datetime import datetime, timezone

    assert cli_pair.when(stamp, now=datetime(2026, 12, 11, 1, 30, tzinfo=timezone.utc)) == said


def test_every_group_typed_alone_says_its_commands_and_never_crashes(capsys):
    """`cicada device` (and 25 others) ended in a traceback: `KeyError: 'device'`."""
    from api import cli
    from api.services import cli_map

    groups = {r.command[0] for r in cli_map.exposed() if len(r.command) == 2}
    assert groups == set(cli_map.GROUP_ABOUT)
    for group in sorted(groups - set(cli.COMMANDS)):
        assert cli.main([group]) == 2, group
        said = capsys.readouterr().err
        assert all(f"cicada {group} {r.command[1]}" in said for r in cli_map.group_verbs(group)), said


def test_a_mistyped_command_gets_the_one_meant_not_all_of_them(capsys):
    from api import cli

    assert cli.main(["devise", "list"]) == 2
    said = capsys.readouterr().err
    assert "did you mean device" in said and "recall" not in said
    assert cli.main(["pair"]) == 2 and "did you mean device pair?" in capsys.readouterr().err
    assert cli.main(["inbox", "list"]) == 2
    assert "there is: all, answer" in capsys.readouterr().err


def test_help_says_what_a_group_is_for(capsys):
    from api import cli

    assert cli.main(["--help"]) == 0
    flat = " ".join(capsys.readouterr().out.split())
    assert "Your phone and other computers: add, list, revoke, pair" in flat and "device commands" not in flat

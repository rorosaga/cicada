"""The browser page a connecting app opens (owner 2026-12-02): branded, a Copy button, a status ask that changes
nothing, the verified app's mark only, and a code the app finds however it was pasted."""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlparse

import pytest

from api.remote import oauth, signin_page
from test_remote_oauth import _authorize, _client, _code, _handle, _pkce, _register, world  # noqa: F401


def _script_nonce(page) -> str:
    return re.search(r'<script nonce="([^"]+)">', page.text).group(1)


def test_the_wait_page_runs_only_its_own_script_and_shows_the_copy_button(world):
    with _client(world) as c:
        page = _authorize(c, _register(c)["client_id"], _pkce()[1])
    csp = page.headers["content-security-policy"]
    nonce = _script_nonce(page)
    assert f"script-src 'nonce-{nonce}'" in csp and "unsafe-inline'; img" in csp  # styles inline, scripts by nonce
    assert "connect-src 'self'" in csp and "form-action 'none'" in csp and "frame-ancestors 'none'" in csp
    assert 'id="copy"' in page.text and f'data-code="{_code(page)}"' in page.text
    assert "<noscript><meta http-equiv=\"refresh\"" in page.text  # without scripts the page still moves on
    # The main button opens Cicada and says nothing about this sign-in: no code, no handle, no app in the link.
    links = re.findall(r'href="(cicada:[^"]*)"', page.text)
    assert links == ["cicada://sign-in"] and "Copy code and open Cicada" in page.text
    assert "<b>Agents</b>, <b>Enter a code</b>" in page.text  # the box's place in the Mac app since 2026-12-21
    assert "Nothing opened?" in page.text  # the page works where Cicada is not installed
    assert "—" not in page.text  # no em dash in anything the person reads
    with _client(world) as c:
        again = _authorize(c, _register(c)["client_id"], _pkce()[1])
    assert _script_nonce(again) != nonce


def test_a_registered_client_never_gets_a_brand_mark_from_its_return_address(world):
    with _client(world) as c:  # registers claude.ai's callback, which anyone may
        page = _authorize(c, _register(c)["client_id"], _pkce()[1])
    assert "data:image/svg+xml" not in page.text and 'class="glyph"' in page.text
    assert "claude.ai" in page.text  # the return host is said in words, the one thing the address bar confirms


def test_a_verified_client_shows_its_own_mark(world):
    _, _, _, _, docs = world
    url = "https://claude.ai/oauth/mcp-client-metadata"
    docs[url] = json.dumps({"client_id": url, "client_name": "Claude",
                            "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
                            "token_endpoint_auth_method": "none"}).encode()
    with _client(world) as c:
        page = _authorize(c, url, _pkce()[1])
    assert page.status_code == 200 and 'alt="Claude"' in page.text and "data:image/svg+xml;base64," in page.text


def test_status_says_approved_without_spending_the_code(world):
    _, server, _, _, _ = world
    with _client(world) as c:
        page = _authorize(c, _register(c)["client_id"], _pkce()[1])
        handle = _handle(page)
        ask = lambda: c.get("/authorize/status", params={"r": handle})  # noqa: E731
        assert ask().json() == {"state": "pending"} and ask().headers["cache-control"] == "no-store"
        server.approve(_code(page), scopes=["search"], expires_in_days=7)
        assert ask().json() == {"state": "approved"}
        assert ask().json() == {"state": "approved"}  # asking twice changes nothing
        back = c.get("/authorize/wait", params={"r": handle})
        assert back.status_code == 302 and "code" in parse_qs(urlparse(back.headers["location"]).query)
        assert ask().json() == {"state": "done"}


def test_status_tells_a_stranger_nothing_and_reports_a_denial(world):
    _, server, _, _, _ = world
    with _client(world) as c:
        page = _authorize(c, _register(c)["client_id"], _pkce()[1])
        handle = _handle(page)
        with _client(world) as stranger:  # no binding cookie
            assert stranger.get("/authorize/status", params={"r": handle}).json() == {"state": "unknown"}
        assert c.get("/authorize/status", params={"r": "nope"}).json() == {"state": "unknown"}
        server.deny(server.match(_code(page)).ref)
        assert c.get("/authorize/status", params={"r": handle}).json() == {"state": "denied"}


def test_status_is_a_browser_get_only(world):
    with _client(world) as c:
        page = _authorize(c, _register(c)["client_id"], _pkce()[1])
        ok = c.get("/authorize/status", params={"r": _handle(page)}, headers={"Origin": "https://testserver"})
        assert ok.status_code == 200
        assert c.post("/authorize/status", params={"r": _handle(page)}).status_code == 405
        assert c.post("/authorize/status", headers={"Origin": "https://evil.example"}).status_code == 403


@pytest.mark.parametrize("typed", [
    " 5yz5-5v76", "5YZ5–5V76​", " 5YZ5 5V76\n", "Code: 5YZ5-5V76.", "５ＹＺ５-5V76",
    "5YZ5‑5V76", "﻿5YZ55V76", "'5YZ5-5V76'",
])
def test_a_pasted_code_is_found_however_it_arrives(typed):
    assert oauth.OAuthServer.normalize_code(typed) == "5YZ5-5V76"


@pytest.mark.parametrize("typed", ["5YZ55V7", "5YZ5-5V761", "ABCD-EFGH and JKLM-NPQR", "IOIO-0101", ""])
def test_what_is_not_one_code_stays_none(typed):
    assert oauth.OAuthServer.normalize_code(typed) is None


def test_the_worm_is_the_menu_bar_sprite_and_its_blink():
    assert all(len(row) == 18 for row in signin_page._WORM_OPEN + signin_page._WORM_BLINK)
    changed = [y for y, (a, b) in enumerate(zip(signin_page._WORM_OPEN, signin_page._WORM_BLINK)) if a != b]
    assert changed == [6, 7, 8]  # only the eyes move
    svg = signin_page.worm_svg()
    assert svg.count("<rect") > 20 and 'class="eyes-shut"' in svg


def test_message_pages_carry_no_script():
    page = signin_page.message_page("Sign-in expired", "Start again.", status=400)
    assert "<script" not in page.body.decode() and "script-src 'none'" in page.headers["content-security-policy"]


def test_every_page_carries_cicadas_icon_inside_itself(world):
    import base64
    import struct
    import zlib

    def picture(data: str) -> tuple[int, int, bytes]:
        raw = base64.b64decode(data)
        assert raw[:8] == b"\x89PNG\r\n\x1a\n"
        size = struct.unpack(">I", raw[33:37])[0]  # IDAT follows the 8-byte signature and the 25-byte IHDR
        return (*struct.unpack(">II", raw[16:24]), zlib.decompress(raw[41:41 + size]))

    with _client(world) as c:
        wait = _authorize(c, _register(c)["client_id"], _pkce()[1]).text
        unknown = c.get("/authorize", params={"client_id": "nope"}).text  # a refusal the browser shows
    for page in (wait, unknown, signin_page.message_page("Not connected", "You said no.").body.decode()):
        icons = dict(re.findall(r'<link rel="([a-z-]+)"[^>]* href="data:image/png;base64,([^"]+)"', page))
        assert set(icons) == {"icon", "apple-touch-icon"}
        tab, home = picture(icons["icon"]), picture(icons["apple-touch-icon"])
        assert tab[:2] == (72, 72) and home[:2] == (180, 180)
        assert tab[2][4] == 0 and home[2][4] == 255  # the first pixel's alpha: clear in a tab, filled on a phone
        assert not re.search(r"(?:src|href)=\"https?:", page)  # nothing on the page asks another address


def test_muses_return_address_alone_never_earns_its_mark_or_name(world):
    """#359: whoever starts a sign-in reads the code off its redirect, so an address proves nothing about who asks."""
    _, server, _, _, _ = world
    muse = "https://agent.meta.ai/api/hatch/oauth/callback"
    with _client(world) as c:
        client = _register(c, redirect_uris=[muse], client_name="Muse")["client_id"]
        page = _authorize(c, client, _pkce()[1], redirect=muse)
    assert 'class="glyph"' in page.text and "agent.meta.ai" in page.text and 'alt="Muse"' not in page.text
    found = server.match(_code(page))
    assert found.app == "other" and found.client_name is None and found.redirect_host == "agent.meta.ai"

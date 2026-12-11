"""Ruling 51g (G132, owner 2026-12-04): Cicada's own tailnet node is the default way a device reaches this computer.

The real program (`tailnet/`, Go) is tested against Tailscale's in-memory control server in `tailnet/main_test.go`.
Here a stand-in program speaks the same control socket, so the manager, the routes and the pairing QR are tested with
no network and never the person's tailnet."""
from __future__ import annotations

import json
import os
import stat
import sys
import textwrap
import threading
import time

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import tailnet_node

#: G187: the node is asked over a unix socket, which Python has no form of on Windows, so there it is ``missing`` and
#: the person's own Tailscale (ruling 51f's fallbacks) is the way in: the last test here holds that.
posix_only = pytest.mark.skipif(os.name == "nt", reason="the node's control socket is a unix socket; Windows: missing")

# The stand-in: serves GET /status and POST /login|/logout on --socket from a JSON file beside it, records its argv
# and environment, and exits when its stdin closes (as the real one does).
FAKE = textwrap.dedent('''\
    #!{python}
    import json, os, socket, sys, threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from socketserver import ThreadingMixIn
    args = sys.argv[1:]
    sock = args[args.index("--socket") + 1]
    here = os.path.dirname(os.path.abspath(__file__))
    json.dump({{"argv": args, "env": sorted(k for k in os.environ if k.startswith("TS_"))}},
              open(os.path.join(here, "seen.json"), "w"))
    def state():
        return json.load(open(os.path.join(here, "state.json")))
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, body):
            data = json.dumps(body).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            self._send(state())
        def do_POST(self):
            s = state()
            if self.path == "/login":
                s["authUrl"] = "https://login.example.invalid/a/123"
            if self.path == "/logout":
                s = {{"state": "needs_login", "https": "off"}}
                open(os.path.join(here, "logged_out"), "w").write("1")
            json.dump(s, open(os.path.join(here, "state.json"), "w"))
            self._send(s)
        def do_CONNECT(self):
            # The real node dials a device of its own user through the tailnet; the stand-in takes any *.ts.net name
            # to this computer's loopback port, and refuses everything else as the real one does.
            host, _, port = self.path.rpartition(":")
            if not host.endswith(".ts.net"):
                self.send_error(403); return
            up = socket.create_connection(("127.0.0.1", int(port)), timeout=5)
            self.send_response(200); self.end_headers(); self.wfile.flush()
            c = self.connection
            def pump(a, b):
                try:
                    while True:
                        d = a.recv(65536)
                        if not d: break
                        b.sendall(d)
                except OSError: pass
                try: b.shutdown(socket.SHUT_WR)
                except OSError: pass
            t = threading.Thread(target=pump, args=(up, c), daemon=True); t.start()
            pump(c, up); t.join(5); up.close()
            self.close_connection = True
    class U(ThreadingMixIn, HTTPServer):
        daemon_threads = True
        address_family = socket.AF_UNIX
        def server_bind(self):
            self.socket.bind(self.server_address)
        def get_request(self):
            req, _ = self.socket.accept()
            return req, ("local", 0)
    if os.path.exists(sock): os.unlink(sock)
    srv = U(sock, H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    sys.stdin.read()
    os.unlink(sock)
''')


@pytest.fixture
def fake(tmp_path, monkeypatch):
    d = tmp_path / "bin"
    d.mkdir()
    exe = d / "cicada-tailnet"
    exe.write_text(FAKE.format(python=sys.executable))
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    (d / "state.json").write_text(json.dumps({"state": "needs_login", "https": "pending"}))
    home = tmp_path / "h"                       # short: a unix socket path has a 104-byte limit on macOS
    monkeypatch.setenv("CICADA_HOME", str(home))
    monkeypatch.setenv("CICADA_TAILNET", "on")
    monkeypatch.setenv(tailnet_node.BIN_ENV, str(exe))
    monkeypatch.setenv("TS_AUTHKEY", "tskey-from-a-shell")
    yield d
    tailnet_node.stop()


def _state(d, **values):
    (d / "state.json").write_text(json.dumps(values))


@posix_only
def test_nothing_starts_until_the_person_turns_it_on(fake):
    assert tailnet_node.start(8000) == "off"
    assert not tailnet_node.running()
    assert tailnet_node.status()["state"] == "off"
    assert tailnet_node.url() is None


@posix_only
def test_turning_it_on_starts_the_node_and_asks_for_the_sign_in_link(fake):
    got = tailnet_node.turn_on(8000)
    assert tailnet_node.running()
    assert got["state"] == "needs_login" and got["authUrl"].startswith("https://")
    seen = json.loads((fake / "seen.json").read_text())
    argv = seen["argv"]
    assert argv[argv.index("--api") + 1] == "127.0.0.1:8000"
    assert argv[argv.index("--hostname") + 1].startswith("cicada")
    assert "--control-url" not in argv
    assert seen["env"] == []                     # an auth key in the shell never reaches the node
    mode = os.stat(tailnet_node.home_dir()).st_mode & 0o777
    assert mode == 0o700
    switch_mode = os.stat(tailnet_node.home_dir() / tailnet_node.SWITCH_FILE).st_mode & 0o777
    assert switch_mode == 0o600


@posix_only
def test_a_signed_in_node_serving_https_is_the_address_and_survives_a_restart(fake):
    tailnet_node.turn_on(8000)
    _state(fake, state="running", https="pending", dnsName="cicada-mac.example.ts.net")
    assert tailnet_node.url() is None             # not until the HTTPS listener is up
    _state(fake, state="running", https="available", dnsName="cicada-mac.example.ts.net",
           url="https://cicada-mac.example.ts.net")
    assert tailnet_node.url() == "https://cicada-mac.example.ts.net"
    tailnet_node.stop()
    assert tailnet_node.url() is None
    assert tailnet_node.start(8000) is None       # the switch is remembered: the backend starts it again
    deadline = time.monotonic() + 5
    while tailnet_node.url() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert tailnet_node.url() == "https://cicada-mac.example.ts.net"


@posix_only
def test_off_keeps_the_sign_in_and_log_out_signs_out(fake):
    tailnet_node.turn_on(8000)
    assert tailnet_node.turn_off()["state"] == "off" and not tailnet_node.running()
    assert not (fake / "logged_out").exists()
    tailnet_node.turn_on(8000)
    tailnet_node.log_out()
    assert (fake / "logged_out").exists() and not tailnet_node.running()
    assert tailnet_node.start(8000) == "off"


@posix_only
def test_a_control_server_must_be_https_or_this_computer():
    assert tailnet_node.control_url_ok("https://headscale.example.com")
    assert tailnet_node.control_url_ok("http://127.0.0.1:5555")          # a scratch tailnet
    for bad in ("http://headscale.example.com", "http://192.168.1.2:80", "https://u:p@h.example.com",
                "https://h.example.com/?x=1", "h.example"):
        assert not tailnet_node.control_url_ok(bad)


@posix_only
def test_a_self_signed_certificate_only_for_a_scratch_tailnet_here(monkeypatch):
    monkeypatch.setenv(tailnet_node.SCRATCH_TLS_ENV, "1")
    assert tailnet_node.scratch_tls("http://127.0.0.1:5555")
    assert not tailnet_node.scratch_tls("https://headscale.example.com")
    assert not tailnet_node.scratch_tls("")
    monkeypatch.delenv(tailnet_node.SCRATCH_TLS_ENV)
    assert not tailnet_node.scratch_tls("http://127.0.0.1:5555")


@posix_only
def test_disabled_and_missing_are_said(fake, monkeypatch):
    monkeypatch.setenv("CICADA_TAILNET", "off")
    assert tailnet_node.turn_on(8000)["state"] == "disabled" and not tailnet_node.running()
    monkeypatch.setenv("CICADA_TAILNET", "on")
    monkeypatch.setenv(tailnet_node.BIN_ENV, str(fake / "nope"))
    assert tailnet_node.status()["state"] == "missing"


@posix_only
def test_the_node_name_is_never_the_computers_own(monkeypatch):
    monkeypatch.delenv(tailnet_node.HOSTNAME_ENV, raising=False)
    assert tailnet_node.hostname().startswith("cicada")
    monkeypatch.setenv(tailnet_node.HOSTNAME_ENV, "Bad Name!")
    assert tailnet_node.hostname().startswith("cicada")


# --- the routes and the QR --------------------------------------------------------------------------------------------


@pytest.fixture
def server(tmp_path, monkeypatch, fake):
    from api import config
    from api.main import app

    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("missing", None))
    config.get_settings.cache_clear()
    from api.services.auth import get_token

    master = get_token()
    with TestClient(app) as client:
        yield client, {"Authorization": f"Bearer {master}"}
    config.get_settings.cache_clear()


@posix_only
def test_the_pairing_qr_carries_the_nodes_address_in_the_same_shape(server, fake):
    client, auth = server
    assert client.get("/devices/tailnet", headers=auth).json()["state"] == "off"
    on = client.post("/devices/tailnet/on", json={}, headers=auth).json()
    assert on["state"] == "needs_login" and on["authUrl"]
    _state(fake, state="running", https="available", dnsName="cicada-mac.example.ts.net",
           url="https://cicada-mac.example.ts.net")
    made = client.post("/devices/pairing", json={}, headers=auth).json()
    assert set(made["qr"]) == {"v", "url", "code", "home"} and made["qr"]["v"] == 1
    assert made["qr"]["url"] == "https://cicada-mac.example.ts.net"
    assert made["reach"]["via"] == "node"
    # A paired device never turns the node on or off: `/devices` is the master token's alone.
    paired = client.post("/pair", json={"code": made["code"], "name": "Example Phone"}).json()
    device = {"Authorization": f"Bearer {paired['token']}"}
    for path in ("/devices/tailnet/on", "/devices/tailnet/off", "/devices/tailnet/logout"):
        assert client.post(path, json={}, headers=device).status_code == 403, path
    assert client.get("/devices/tailnet", headers=device).status_code == 403
    assert client.post("/devices/tailnet/off", headers=auth).json()["state"] == "off"


@posix_only
def test_without_the_node_the_person_s_own_serve_still_fills_the_qr(server, monkeypatch):
    client, auth = server
    monkeypatch.setattr(reach, "tailnet_backend",
                        lambda port, **kw: reach.TailnetBackend("serving", "https://mac.example.ts.net:8443"))
    checked = []
    answer = {"ok": True, "failed": None, "ms": 9}
    monkeypatch.setattr(reach, "self_check", lambda url, **kw: checked.append(url) or answer)
    made = client.post("/devices/pairing", json={}, headers=auth).json()
    assert made["qr"]["url"] == "https://mac.example.ts.net:8443" and made["reach"]["via"] == "serve"
    assert checked == ["https://mac.example.ts.net:8443"] and made["reach"]["skipped"] == []
    # Served, but nothing answers there: no address, and the reason.
    answer.update(ok=False, failed="backend")
    made = client.post("/devices/pairing", json={}, headers=auth).json()
    assert made["qr"]["url"] is None and made["reach"]["url"] is None and made["reach"]["via"] is None
    assert [s["via"] for s in made["reach"]["skipped"]] == ["serve"] and "did not" in made["reach"]["skipped"][0]["why"]


@posix_only
def test_a_node_whose_certificate_failed_is_left_out_for_an_address_that_answers(server, fake, monkeypatch):
    """2026-12-11: the code carried the node's address while every TLS handshake on it failed; the person's own served
    address worked all along."""
    client, auth = server
    monkeypatch.setattr(tailnet_node, "PAIR_WAIT_S", 0.0)
    client.post("/devices/tailnet/on", json={}, headers=auth)
    _state(fake, state="running", https="pending", dnsName="cicada-mac.example.ts.net",
           httpsError="acme: no TXT record found")
    made = client.post("/devices/pairing", json={}, headers=auth).json()
    assert made["qr"]["url"] is None
    left_out = made["reach"]["skipped"]
    assert left_out == [{"via": "node", "url": "https://cicada-mac.example.ts.net",
                         "why": "Its certificate failed. Cicada tries again by itself."}]
    monkeypatch.setattr(reach, "tailnet_backend",
                        lambda port, **kw: reach.TailnetBackend("serving", "https://mac.example.ts.net:8443"))
    monkeypatch.setattr(reach, "self_check", lambda url, **kw: {"ok": True, "failed": None, "ms": 9})
    made = client.post("/devices/pairing", json={}, headers=auth).json()
    assert made["qr"]["url"] == "https://mac.example.ts.net:8443" and made["reach"]["skipped"] == left_out


@posix_only
def test_a_pairing_waits_a_moment_for_an_address_nearly_ready(fake):
    tailnet_node.turn_on(8000)
    _state(fake, state="running", https="pending", dnsName="cicada-mac.example.ts.net")
    assert tailnet_node.pairing_address(0)[1]["why"].startswith("It is still getting")
    threading.Timer(0.5, _state, args=(fake,), kwargs={
        "state": "running", "https": "available", "dnsName": "cicada-mac.example.ts.net",
        "url": "https://cicada-mac.example.ts.net"}).start()
    assert tailnet_node.pairing_address(10) == ("https://cicada-mac.example.ts.net", None)


@posix_only
def test_a_plain_http_control_server_elsewhere_is_refused(server):
    client, auth = server
    assert client.post("/devices/tailnet/on", json={"controlUrl": "http://h.example"}, headers=auth).status_code == 400


@posix_only
def test_a_long_home_keeps_its_socket_short_and_private(tmp_path, monkeypatch):
    home = tmp_path / ("x" * 120)
    monkeypatch.setenv("CICADA_HOME", str(home))
    path = tailnet_node.socket_path()
    assert len(str(path)) <= tailnet_node.SOCKET_PATH_MAX
    assert os.stat(path.parent).st_mode & 0o777 == 0o700
    monkeypatch.setenv("CICADA_HOME", "/Users/example/.cicada")       # a usual home keeps it beside the node
    assert tailnet_node.socket_path() == tailnet_node.home_dir() / tailnet_node.SOCKET_FILE


# --- Owner 2026-12-05: the Tailscale card after Rex's (who signed in, the preferred hostname) ------------------------


@posix_only
def test_the_account_is_still_said_while_serving_is_off_and_forgotten_on_sign_out(fake):
    tailnet_node.turn_on(8000)
    _state(fake, state="running", https="available", dnsName="cicada-mac.example.ts.net",
           url="https://cicada-mac.example.ts.net", login="person@example.com")
    assert tailnet_node.status()["login"] == "person@example.com"
    off = tailnet_node.turn_off()
    assert off["state"] == "off" and off["login"] == "person@example.com"   # Rex's "Signed in to Tailscale", serve off
    tailnet_node.turn_on(8000)
    assert tailnet_node.log_out()["login"] is None


@posix_only
def test_signing_out_while_serving_is_off_really_signs_the_node_out(fake):
    tailnet_node.turn_on(8000)
    (tailnet_node.home_dir() / "node").mkdir(exist_ok=True)      # the fake keeps no state; the real one does
    tailnet_node.turn_off()
    assert not tailnet_node.running()
    got = tailnet_node.log_out(8000)
    assert (fake / "logged_out").exists()                        # started just to sign out
    assert got["state"] == "off" and not tailnet_node.running() and tailnet_node.start(8000) == "off"


@posix_only
def test_a_preferred_hostname_restarts_the_node_under_it(fake):
    tailnet_node.turn_on(8000)
    got = tailnet_node.set_hostname("  Studio-Mac ", 8000)
    assert got["hostname"] == "studio-mac" and tailnet_node.running()
    argv = json.loads((fake / "seen.json").read_text())["argv"]
    assert argv[argv.index("--hostname") + 1] == "studio-mac"
    assert tailnet_node.set_hostname("", 8000)["hostname"].startswith("cicada")   # blank: back to the default
    for bad in ("-studio", "studio mac", "x" * 64, "stüdio"):
        with pytest.raises(ValueError):
            tailnet_node.clean_hostname(bad)


@posix_only
def test_the_hostname_route_is_the_master_tokens_and_refuses_a_bad_name(server):
    client, auth = server
    assert client.put("/devices/tailnet/hostname", json={"hostname": "desk"}, headers=auth).json()["hostname"] == "desk"
    assert client.put("/devices/tailnet/hostname", json={"hostname": "no way"}, headers=auth).status_code == 400
    made = client.post("/devices/pairing", json={}, headers=auth).json()
    paired = client.post("/pair", json={"code": made["code"], "name": "Example Phone"}).json()
    device = {"Authorization": f"Bearer {paired['token']}"}
    assert client.put("/devices/tailnet/hostname", json={"hostname": "x"}, headers=device).status_code == 403


@posix_only
def test_two_hostname_saves_at_once_both_answer_and_the_switch_survives(fake):
    """2026-12-05: Return and then leaving the field sent the same save twice; both wrote ``on.tmp`` and one lost
    (``FileNotFoundError``, a 500, "That did not work")."""
    import concurrent.futures

    tailnet_node.turn_on(8000)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: tailnet_node.set_hostname("desk-mac", 8000), range(4)))
        polls = list(pool.map(lambda _: tailnet_node.status(), range(8)))
    assert all(g["hostname"] == "desk-mac" for g in got) and all(p["state"] for p in polls)
    assert tailnet_node.switch()["hostname"] == "desk-mac" and tailnet_node.switch()["on"] is True
    assert not list(tailnet_node.home_dir().glob("*.tmp"))


# --- a copy reaching its home through its own node (ruling 51g g2) ---------------------------------------------------


def _running(fake):
    tailnet_node._update_switch(on=True)
    assert tailnet_node.start(8000) is None
    assert tailnet_node._wait_for_socket()


@posix_only
def test_dial_opens_a_stream_through_the_node_and_takes_its_refusal_as_unreachable(fake):
    import socket

    with pytest.raises(OSError):
        tailnet_node.dial("cicada-mac.tail-scale.ts.net", 1, 1.0)        # no node running: nothing to dial through
    _running(fake)
    echo = socket.create_server(("127.0.0.1", 0))
    port = echo.getsockname()[1]

    def serve():
        c, _ = echo.accept()
        c.sendall(c.recv(5))
        c.close()

    import threading

    threading.Thread(target=serve, daemon=True).start()
    s = tailnet_node.dial("cicada-mac.tail-scale.ts.net", port, 3.0)
    s.sendall(b"hello")
    assert s.recv(5) == b"hello"
    s.close()
    echo.close()
    with pytest.raises(ConnectionRefusedError, match="403"):
        tailnet_node.dial("192.168.1.20", port, 3.0)


@posix_only
def test_the_door_name_is_given_only_while_the_node_forwards_that_door(fake):
    assert tailnet_node.door_name(50001) is None                        # not running
    _state(fake, state="running", https="available", dnsName="cicada-mac.tail-scale.ts.net", doorPort=50001)
    _running(fake)
    deadline = time.monotonic() + 5
    while tailnet_node.door_name(50001) is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert tailnet_node.door_name(50001) == "cicada-mac.tail-scale.ts.net"
    assert tailnet_node.door_name(50002) is None                        # another port: not what the node forwards
    tailnet_node.stop()
    assert tailnet_node.door_name(50001) is None


@posix_only
def test_a_copy_runs_its_own_node_and_may_switch_it(fake, monkeypatch):
    """The replica lifespan starts the node when the person turned it on here, and stops it; its switch is this
    computer's own (`replica_routes`: local), never forwarded to the home nor refused."""
    import asyncio

    from api import main
    from api.services import bank_watch, local_spool, replica, replica_routes, sync_net

    for mod, name in ((replica, "start"), (replica, "stop"), (local_spool, "start"), (local_spool, "stop"),
                      (bank_watch, "stop_all")):
        monkeypatch.setattr(mod, name, lambda *a, **k: None)

    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(sync_net, "on_start", nothing)
    monkeypatch.setattr(sync_net, "on_stop", nothing)
    monkeypatch.setattr(main, "_staged_warm", nothing)

    class App:
        state = type("S", (), {})()

    settings = type("Settings", (), {"port": 8123, "memory_path": None})()

    async def run():
        async with main._replica_lifespan(App(), settings):
            return tailnet_node.running()

    assert asyncio.run(run()) is False                                   # off until the person turns it on
    tailnet_node._update_switch(on=True)
    assert asyncio.run(run()) is True
    assert not tailnet_node.running()                                    # stopped with the copy's backend
    for route in ("POST /devices/tailnet/on", "POST /devices/tailnet/off", "POST /devices/tailnet/logout",
                  "PUT /devices/tailnet/hostname"):
        assert replica_routes.ROUTES[route] == replica_routes.LOCAL


@pytest.mark.skipif(os.name != "nt", reason="Windows'")
def test_on_windows_the_node_is_missing_and_says_so(monkeypatch):
    monkeypatch.setenv("CICADA_TAILNET", "on")
    assert tailnet_node.binary() is None
    assert tailnet_node.status()["state"] == "missing"

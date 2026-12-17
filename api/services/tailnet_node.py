"""Cicada's own Tailscale node (G132, ruling 51g, owner 2026-12-04: "i think we should go with tailscale as default").

The person's own tailnet is the default way their devices reach this computer, joined by a node Cicada embeds —
``cicada-tailnet``, a small Go program on Tailscale's ``tsnet`` (``tailnet/``) — so no Tailscale app is needed. This
module starts it, stops it and reads it; the program does the rest (``tailnet/main.go``):

- it serves the backend's HTTP API on the node's HTTPS name, forwarding bytes to ``127.0.0.1:<port>`` (the shape the
  person's own ``tailscale serve`` makes: the backend still binds loopback and still asks every caller for its token);
- it forwards the sync door's port to the loopback door;
- it admits only untagged devices of the Tailscale user who signed it in (a WhoIs on every connection);
- on a copy, it carries the copy's connection to its home's door (:func:`dial`; ruling 51g g2, the tailnet route
  first), opening a stream only to an untagged device of that same user, through the control socket (no TCP listener).

**Started only by the person** (``POST /devices/tailnet/on``, the Devices page's *Connect*): the first start asks
Tailscale for a sign-in link the person opens. Once signed in, the node starts with the backend until they turn it
off (``off`` keeps the sign-in) or sign out (``logout``). Its state (the node key) lives in ``$CICADA_HOME/tailnet/``
(0700), outside every bank; the switch is ``on.json`` there. It never funnels: the only public listener stays the
connector's, behind the person's own Tailscale app (ruling 59).

Nothing here is a requirement (ruling 51f's fallbacks stay): with the node off or missing, the person's own Tailscale
app (``reach.tailnet_backend``), the home-network door and the outbox work exactly as before.
"""
from __future__ import annotations

import http.client
import json
import os
import platform
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from loguru import logger

from api.services import osfiles, osproc

BIN_ENV = "CICADA_TAILNET_BIN"
SWITCH_ENV = "CICADA_TAILNET"          # "off": never start (the suite, a server that refuses it)
HOSTNAME_ENV = "CICADA_TAILNET_HOSTNAME"
BIN_NAME = "cicada-tailnet"
SWITCH_FILE = "on.json"
SOCKET_FILE = "ctl.sock"
STATUS_TIMEOUT_S = 2.0
LOGIN_TIMEOUT_S = 20.0
LOG_MAX = 1_000_000

_LOCK = threading.Lock()
_PROC: list = [None]                   # the running child (subprocess.Popen) or None
_NAME: dict = {"value": None, "at": -1e9, "busy": False}   # (its tailnet name, the door port it forwards)


def home_dir() -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home() / "tailnet"


def _dir() -> Path:
    d = home_dir()
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    return d


#: macOS caps a unix socket's path at 104 bytes; a longer home keeps its socket in a private folder under /tmp.
SOCKET_PATH_MAX = 100


def socket_path() -> Path:
    preferred = home_dir() / SOCKET_FILE
    if len(str(preferred)) <= SOCKET_PATH_MAX:
        return preferred
    import hashlib

    short = Path("/tmp") / f"cicada-{osproc.uid()}"
    try:
        short.mkdir(mode=0o700, exist_ok=True)
        st = os.lstat(short)
        if not (os.path.isdir(short) and not os.path.islink(short) and osproc.mine(st)):
            return preferred                       # someone else's folder: never ours to use
        os.chmod(short, 0o700)
    except OSError:
        return preferred
    return short / f"tn-{hashlib.sha256(str(home_dir()).encode()).hexdigest()[:12]}.sock"


def binary(environ=os.environ) -> str | None:
    """The program: ``CICADA_TAILNET_BIN``; else the release app's backend ``bin/``; else ``~/.cicada/bin``; else
    this checkout's build (``make tailnet``). None when none is there: the Devices page says how to get it. None on
    Windows too (G187): the node is asked over a unix socket, which Python does not have there yet."""
    if osproc.WINDOWS:
        return None
    named = (environ.get(BIN_ENV) or "").strip()
    if named:
        return named if os.access(named, os.X_OK) else None
    from api.services import runtime_layout

    candidates = [runtime_layout.bin_dir(environ) / BIN_NAME,
                  Path(__file__).resolve().parents[2] / "tailnet" / "bin" / BIN_NAME]
    backend_dir = (environ.get("CICADA_BACKEND_DIR") or "").strip()
    if backend_dir:                                # the release app's own backend (`build-backend.sh`, bin/)
        candidates.insert(0, Path(backend_dir) / "bin" / BIN_NAME)
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    return shutil.which(BIN_NAME)


def disabled(environ=os.environ) -> bool:
    return (environ.get(SWITCH_ENV) or "").strip().lower() in ("off", "0", "false")


def clean_hostname(raw: str | None) -> str | None:
    """The person's preferred name for this computer on the tailnet (owner 2026-12-05, Rex's *Preferred Hostname*):
    lower case, letters, digits and inner hyphens, at most 63. ``None`` or blank goes back to the default; anything else
    raises ValueError. Tailscale may still add a suffix when the name is taken."""
    name = (raw or "").strip().lower()
    if not name:
        return None
    if len(name) > 63 or name[0] == "-" or name[-1] == "-" or not all(ch.isalnum() and ch.isascii() or ch == "-"
                                                                       for ch in name):
        raise ValueError("Use letters, numbers and hyphens, up to 63.")
    return name


def hostname(environ=os.environ) -> str:
    """The device's name on the tailnet. Never the computer's own name: with HTTPS on, a node's name is published in
    the certificate logs, and a computer's name often carries its owner's (``network.md``, ruling 59's note)."""
    named = (environ.get(HOSTNAME_ENV) or "").strip().lower()
    if named and all(ch.isalnum() or ch == "-" for ch in named) and len(named) <= 63:
        return named
    return {"darwin": "cicada-mac", "linux": "cicada-server"}.get(platform.system().lower(), "cicada")


# --- the switch -------------------------------------------------------------------------------------------------


def switch() -> dict:
    try:
        data = json.loads((home_dir() / SWITCH_FILE).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


#: One writer of the switch at a time (a status read remembering the account, a click, a hostname save), each through
#: its own temporary file: two saves sharing one ``on.tmp`` lost the race (``FileNotFoundError``, a 500), 2026-12-05.
_SWITCH_LOCK = threading.RLock()
#: One change of the node at a time (on, off, sign-out, a new hostname): each may stop and start it.
_CHANGE_LOCK = threading.RLock()


def _write_switch(data: dict) -> None:
    import tempfile

    with _SWITCH_LOCK:
        d = _dir()
        fd, tmp = tempfile.mkstemp(prefix=".on-", suffix=".tmp", dir=d)
        try:
            osfiles.make_private(fd)
            with os.fdopen(fd, "w") as f:
                json.dump(data, f)
            os.replace(tmp, d / SWITCH_FILE)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def _update_switch(**changes) -> dict:
    """Read, change and write the switch as one step; a value of ``None`` removes its key."""
    with _SWITCH_LOCK:
        sw = switch()
        for key, value in changes.items():
            if value is None:
                sw.pop(key, None)
            else:
                sw[key] = value
        _write_switch(sw)
        return sw


SCRATCH_TLS_ENV = "CICADA_TAILNET_SCRATCH_TLS"


def _loopback_host(host: str | None) -> bool:
    import ipaddress

    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def control_url_ok(url: str) -> bool:
    """A Headscale (or other control server) address the person named under Advanced: ``https://``, or ``http://`` to
    this computer itself (a scratch tailnet, ``tailnet/cmd/scratch-control``)."""
    from urllib.parse import urlparse

    p = urlparse(url)
    if not p.hostname or p.username or p.password or p.query or p.fragment:
        return False
    return p.scheme == "https" or (p.scheme == "http" and _loopback_host(p.hostname))


def scratch_tls(control: str, environ=os.environ) -> bool:
    """A self-signed certificate for the node's name, for a scratch tailnet on this computer only (the program refuses
    it with any other control server as well)."""
    from urllib.parse import urlparse

    on = (environ.get(SCRATCH_TLS_ENV) or "").strip().lower() in ("1", "on", "true")
    return on and bool(control) and _loopback_host(urlparse(control).hostname)


# --- the child ------------------------------------------------------------------------------------------------------


def running() -> bool:
    proc = _PROC[0]
    return proc is not None and proc.poll() is None


def _door_port() -> int:
    try:
        from api.services import sync_door

        return int(sync_door.door_state().get("port") or 0)
    except Exception:  # noqa: BLE001 — no door yet: the node serves the API alone
        return 0


def start(port: int, *, environ=os.environ) -> str | None:
    """Start the node if the person turned it on. Returns a reason it did not, or None."""
    if disabled(environ):
        return "disabled"
    sw = switch()
    if not sw.get("on"):
        return "off"
    exe = binary(environ)
    if exe is None:
        return "missing"
    with _LOCK:
        if running():
            return None
        d = _dir()
        sock = socket_path()
        args = [exe, "--dir", str(d / "node"), "--socket", str(sock), "--api", f"127.0.0.1:{int(port)}",
                "--hostname", str(sw.get("hostname") or hostname(environ))]
        door = _door_port()
        if door:
            args += ["--door-port", str(door)]
        control = str(sw.get("controlUrl") or "")
        if control and control_url_ok(control):
            args += ["--control-url", control]
            if scratch_tls(control, environ):
                args.append("--scratch-tls")
        env = {k: v for k, v in environ.items() if not k.startswith("TS_")}   # never an auth key from the shell
        kept = d / "node.log"                       # what the node says of its certificate, and nothing else
        full = kept.exists() and kept.stat().st_size > LOG_MAX
        log = open(kept, "wb" if full else "ab")                               # noqa: SIM115 — the child keeps it
        try:
            _PROC[0] = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=log, stderr=log, env=env,
                                        **osproc.group())
        finally:
            log.close()
    logger.info("tailnet: Cicada's node started")
    return None


def stop() -> None:
    with _LOCK:
        proc, _PROC[0] = _PROC[0], None
    _NAME.update({"value": None, "at": -1e9})          # a node started again may have another name
    if proc is None:
        return
    try:
        if proc.stdin:
            proc.stdin.close()               # the node exits when its stdin closes
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        proc.kill()
    logger.info("tailnet: Cicada's node stopped")


def _wait_for_socket(timeout: float = 5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if socket_path().exists():
            return True
        if not running():
            return False
        time.sleep(0.05)
    return False


# --- the control socket -----------------------------------------------------------------------------------------------


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


def _call(method: str, path: str, timeout: float = STATUS_TIMEOUT_S) -> dict | None:
    sock = socket_path()
    if not sock.exists():
        return None
    conn = _UnixConnection(str(sock), timeout)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        if resp.status != 200:
            return None
        data = json.loads(resp.read() or b"{}")
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def status(environ=os.environ) -> dict:
    """What the Devices page shows. ``state``: ``missing`` (no program), ``disabled``, ``off`` (the person has not
    turned it on), ``starting``, ``needs_login`` (``authUrl`` to open), ``running``. ``https``: ``pending``,
    ``available`` (``url`` answered a real handshake), ``off`` (``httpsError``: MagicDNS or HTTPS is off for the
    tailnet). ``pending`` with an ``httpsError`` is a certificate that failed and is tried again (``node.log`` has the
    steps)."""
    sw = switch()
    # ``login``: the account the node last signed in with, kept so the page still says who while serving is off
    # (Rex's "Signed in to Tailscale" row); display only, the person's own screen, gone on sign-out.
    base = {"on": bool(sw.get("on")), "hostname": sw.get("hostname") or hostname(environ),
            "controlUrl": sw.get("controlUrl") or None, "login": sw.get("login") or None}
    if disabled(environ):
        return {**base, "state": "disabled", "https": "off"}
    if binary(environ) is None:
        return {**base, "state": "missing", "https": "off"}
    if not base["on"] or not running():
        return {**base, "state": "off" if not base["on"] else "starting", "https": "off"}
    got = _call("GET", "/status")
    if got is None:
        return {**base, "state": "starting", "https": "pending"}
    got.pop("controlUrl", None)
    login = got.get("login")
    if isinstance(login, str) and login and login != sw.get("login"):
        _update_switch(login=login)
    return {**base, **got, "login": login or base["login"]}


def url() -> str | None:
    """This computer's HTTPS address on the tailnet when the node serves the backend there, else None."""
    return pairing_address(0)[0]


#: How long a pairing waits for an address that is nearly ready (a node just started, a certificate on its way).
PAIR_WAIT_S = 6.0


def pairing_address(wait: float = PAIR_WAIT_S) -> tuple[str | None, dict | None]:
    """``(url, skipped)``: the node's address for a new device when it answers, else None and, when the node is on, why
    it was left out (``{via, url, why}``, words for the person)."""
    if not running():
        return None, None
    end = time.monotonic() + wait
    while True:
        got = _call("GET", "/status") or {}
        address = got.get("url")
        if got.get("https") == "available" and isinstance(address, str) and address.startswith("https://"):
            return address, None
        if got.get("state") == "needs_login" or got.get("httpsError") or time.monotonic() >= end:
            break
        time.sleep(0.3)
    name = got.get("dnsName")
    if got.get("state") == "needs_login":
        why = "Its Tailscale sign-in isn't finished."
    elif got.get("https") == "off":
        why = "MagicDNS and HTTPS are off for your tailnet."
    elif got.get("httpsError"):
        why = "Its certificate failed. Cicada tries again by itself."
    else:
        why = "It is still getting its certificate. Try again in a minute."
    return None, {"via": "node", "url": f"https://{name}" if name else None, "why": why}


def turn_on(port: int, *, control_url: str | None = None, environ=os.environ) -> dict:
    """The person's click: remember the switch, start the node, ask for the sign-in link when it needs one."""
    with _CHANGE_LOCK:
        return _turn_on(port, control_url=control_url, environ=environ)


def _turn_on(port: int, *, control_url: str | None, environ) -> dict:
    with _SWITCH_LOCK:
        sw = switch()
        sw["on"] = True
        if control_url is not None:
            sw["controlUrl"] = control_url or None
        _write_switch(sw)
    reason = start(port, environ=environ)
    if reason in ("disabled", "missing"):
        return status(environ)
    _wait_for_socket()
    got = _call("GET", "/status") or {}
    if got.get("state") == "needs_login" and not got.get("authUrl"):
        _call("POST", "/login", timeout=LOGIN_TIMEOUT_S)
    return status(environ)


def turn_off(*, environ=os.environ) -> dict:
    """Stops the node and keeps its sign-in for the next *Connect*."""
    with _CHANGE_LOCK:
        _update_switch(on=False)
        stop()
        return status(environ)


def log_out(port: int | None = None, *, environ=os.environ) -> dict:
    """Signs the node out of Tailscale (it leaves the person's device list as Tailscale decides), then stops it. With
    serving off but a sign-in kept (the card's *Sign Out…* while the switch is off), the node starts just long enough
    to sign out, so the next *Sign In…* really asks again."""
    with _CHANGE_LOCK:
        if not running() and port and (_dir() / "node").exists():
            _update_switch(on=True)
            if start(port, environ=environ) is None:
                _wait_for_socket()
        if running():
            _call("POST", "/logout", timeout=LOGIN_TIMEOUT_S)
        _update_switch(login=None)
        return turn_off(environ=environ)


def set_hostname(raw: str | None, port: int, *, environ=os.environ) -> dict:
    """The person's *Preferred Hostname*. A running node restarts under the new name (its sign-in stays); the address
    Tailscale assigns may differ when the name is taken."""
    name = clean_hostname(raw)
    with _CHANGE_LOCK:
        if name == switch().get("hostname"):
            return status(environ)                     # the same name again (Return, then leaving the field)
        _update_switch(hostname=name)
        if running():
            stop()
            start(port, environ=environ)
            _wait_for_socket()
        return status(environ)


# --- a copy reaching its home (ruling 51g g2) ---------------------------------------------------------------------

DIAL_HEAD_MAX = 4096
NAME_TTL_S = 30.0
#: Until the node has a name (signing in, the forwards not yet open), asked again this often.
NAME_RETRY_S = 3.0


def dial(host: str, port: int, timeout: float):
    """A stream to ``host:port`` on the tailnet, through this computer's node (``CONNECT`` on its 0600 control socket).
    The node opens it only to an untagged device of the user who signed it in; anything else, or a node that is not
    running, is an ``OSError`` (the route is then down for a minute, like a LAN address that did not answer). Returns
    the socket the door's handshake runs over."""
    if not running():
        raise ConnectionRefusedError("node not running")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)             # the node gives up on its own after 8 s (tailnet/main.go, serveDial)
        sock.connect(str(socket_path()))
        target = f"{host}:{int(port)}"
        sock.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode("ascii"))
        head = bytearray()
        while not head.endswith(b"\r\n\r\n"):
            one = sock.recv(1)               # a byte at a time: nothing past the answer's head is ours to read
            if not one or len(head) >= DIAL_HEAD_MAX:
                raise ConnectionError("node closed")
            head += one
        line = bytes(head).split(b"\r\n", 1)[0]
        if line.split(b" ")[1:2] != [b"200"]:
            raise ConnectionRefusedError(line.decode("ascii", "replace")[:80])
        return sock
    except BaseException:
        sock.close()
        raise


def dial_ready(environ=os.environ) -> bool:
    """Whether a route through this computer's node is worth listing: the node runs (it may still be signing in)."""
    return not disabled(environ) and running()


def _refresh_name() -> None:
    try:
        got = _call("GET", "/status") or {}
        name, door = got.get("dnsName"), got.get("doorPort")
        ok = got.get("state") == "running" and isinstance(name, str) and name and isinstance(door, int)
        _NAME["value"] = (name, door) if ok else None
        _NAME["at"] = time.monotonic()
    finally:
        _NAME["busy"] = False


def door_name(port: int) -> str | None:
    """The node's tailnet name when it forwards the door's ``port`` there: what this computer's door tells its devices
    (``sync_door.own_routes``'s ``node``), so a copy can reach it through its own node. Never blocks its caller (the
    door's event loop): a stale value is refreshed in the background, at most every :data:`NAME_TTL_S`."""
    if not running():
        _NAME["value"] = None
        return None
    ttl = NAME_TTL_S if _NAME["value"] else NAME_RETRY_S
    if time.monotonic() - _NAME["at"] > ttl and not _NAME["busy"]:
        _NAME["busy"] = True
        threading.Thread(target=_refresh_name, name="tailnet-name", daemon=True).start()
    got = _NAME["value"]
    return got[0] if got and got[1] == int(port) else None


def reset_for_tests() -> None:
    stop()
    _NAME.update({"value": None, "at": -1e9, "busy": False})

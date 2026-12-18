"""Where this backend runs from: a developer checkout or a release app (G182).

A release app carries its own Python, code and git under
``Cicada.app/Contents/Resources/backend``; its launchers export
``CICADA_DISTRIBUTION=release``. Agents, hooks and the background service never
name a path inside the app: they run the stable launchers the app rewrites in
``$CICADA_HOME/bin`` each time it opens, so moving or updating the app breaks
nothing. A developer checkout (the variable unset) keeps today's
``<repo>/api/.venv/bin/python <script>`` commands byte for byte.

The app holds the same table (``CicadaRuntime.swift``) and runs only argv that
match it (``AgentConnectPolicy``); ``test_runtime_layout.py`` pins both sides'
shapes.
"""
from __future__ import annotations

import os
from pathlib import Path

DISTRIBUTION_ENV = "CICADA_DISTRIBUTION"
DEFAULT_PORT = 8000
#: The launchers the app writes into ``$CICADA_HOME/bin`` (release only).
LAUNCHERS = ("cicada-backend", "cicada-mcp", "cicada-hook", "cicada-python", "cicada", "cicada-agent-browser")


def is_release(environ=os.environ) -> bool:
    return (environ.get(DISTRIBUTION_ENV) or "").strip() == "release"


def cicada_home(environ=os.environ) -> Path:
    return Path(environ.get("CICADA_HOME") or (Path.home() / ".cicada")).expanduser()


def bin_dir(environ=os.environ) -> Path:
    return cicada_home(environ) / "bin"


def launcher(name: str, environ=os.environ) -> str:
    if name not in LAUNCHERS:
        raise ValueError(f"not a Cicada launcher: {name}")
    return str(bin_dir(environ) / name)


def port(environ=os.environ) -> int:
    """``CICADA_PORT`` when it is a valid port, else 8000 — the backend, the MCP
    server and the hooks all read the same variable (the launchers export it)."""
    raw = (environ.get("CICADA_PORT") or "").strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_PORT
    return value if 0 < value < 65536 else DEFAULT_PORT


def local_backend_url(environ=os.environ) -> str:
    """This machine's own backend on loopback. What the backend uses to reach itself, whatever a client setting says."""
    return f"http://127.0.0.1:{port(environ)}"


# --- A client of a backend on another machine (G181 phase 2) -----------------------------------------------------
#
# ``CICADA_API_BASE`` names the backend this machine's hooks, stdio MCP server and `cicada` command talk to when it
# is not this machine's own: the address the person's own overlay gives the server (e.g. ``tailscale serve``'s
# https name, or an SSH tunnel's loopback port). Unset, every client keeps today's loopback behaviour byte for byte.
# Set, the machine is a CLIENT: nothing reads or writes a local bank, every call goes to that base with this device's
# own token (``CICADA_API_TOKEN``, else ``$CICADA_HOME/device_token``), which the person issued on the server
# (``cicada device add``) and copied here themselves. No host or address is ever written in code or docs.
#
# Stdlib only: the hooks import this module by path, with no venv guarantee.

API_BASE_ENV = "CICADA_API_BASE"
TOKEN_ENV = "CICADA_API_TOKEN"
DEVICE_TOKEN_FILE = "device_token"
#: G181 phase 3: the address the person chose in the app (Settings → Devices → *A server*), one line, 0600. The app
#: writes it on their click and removes it when they choose *This Mac*; ``CICADA_API_BASE`` in the environment wins.
#: Read only from the real environment or one that names its own ``CICADA_HOME`` — a bare dict a test builds never
#: reaches the person's home.
API_BASE_FILE = "api_base"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _raw_base(environ=os.environ) -> str:
    """``CICADA_API_BASE``, else the app's ``$CICADA_HOME/api_base``, else ""."""
    raw = (environ.get(API_BASE_ENV) or "").strip()
    if raw:
        return raw
    if environ is not os.environ and not (environ.get("CICADA_HOME") or "").strip():
        return ""
    try:
        # Undecodable bytes are replaced, never raised: a garbled file still means "not this machine's bank", so
        # ``api_base`` refuses it and capture spools instead of the hook dying (or a local bank being written).
        return (cicada_home(environ) / API_BASE_FILE).read_bytes().decode("utf-8", "replace").strip()
    except OSError:
        return ""


def is_client(environ=os.environ) -> bool:
    """True when ``CICADA_API_BASE`` (or the app's ``api_base`` file) is set to anything: an invalid value still means
    "not this machine's bank", so a typo fails loudly at the request (and capture spools) rather than writing into a
    local bank by accident."""
    return bool(_raw_base(environ))


def _checked_base(raw: str, name: str) -> str:
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(raw)
        host = parts.hostname
        parts.port  # noqa: B018 - raises ValueError on a malformed port
    except ValueError:
        raise ValueError(f"{name} is not a URL") from None
    if parts.scheme not in ("http", "https") or not host:
        raise ValueError(f"{name} must be an http(s) address")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError(f"{name} must carry no credentials, query or fragment")
    if parts.scheme == "http" and host not in _LOOPBACK_HOSTS:
        raise ValueError(f"{name} must use https unless it is a loopback address")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


def api_base(environ=os.environ) -> str:
    """``CICADA_API_BASE`` checked and normalised (no trailing slash). https for any host; plain http only to a
    loopback address (an SSH tunnel's local end), so a bearer token never crosses a network in clear text.
    ``ValueError`` names the rule, never echoes the value."""
    return _checked_base(_raw_base(environ), API_BASE_ENV)


# --- A replica of a home elsewhere (G132 phase 1, ruling 51e2) ---------------------------------------------------
#
# ``CICADA_REPLICA_OF`` (else ``$CICADA_HOME/replica_of``, one line, 0600, the app's "Keep a full copy here") names
# the HOME this machine keeps a read-only copy of: the same address rule as ``api_base``, the same device token. This
# machine then runs its own backend on loopback, answers reads from its copy, never runs Sleep and never commits on
# its own; its writes go to the home as transactions. Unset, nothing changes. **Both set fails closed to client**:
# a machine told to be a client and a replica is a client (the safer of the two — it writes no local bank), and
# :func:`mode_conflict` says so in words.

REPLICA_ENV = "CICADA_REPLICA_OF"
REPLICA_FILE = "replica_of"
MODE_CONFLICT_TEXT = ("This computer is set both to use a Cicada server elsewhere and to keep its own copy of a "
                      "memory. It uses the server and keeps no copy until one of the two is turned off.")


def _raw_replica(environ=os.environ) -> str:
    raw = (environ.get(REPLICA_ENV) or "").strip()
    if raw:
        return raw
    if environ is not os.environ and not (environ.get("CICADA_HOME") or "").strip():
        return ""
    from api.services import private_store

    try:
        return private_store.read_bytes(cicada_home(environ) / REPLICA_FILE).decode("utf-8", "replace").strip()
    except OSError:
        return ""


def mode(environ=os.environ) -> str:
    """``local``, ``client`` or ``replica``. Client wins over replica (fail closed)."""
    if is_client(environ):
        return "client"
    return "replica" if _raw_replica(environ) else "local"


def is_replica(environ=os.environ) -> bool:
    return mode(environ) == "replica"


def mode_conflict(environ=os.environ) -> str | None:
    """The sentence when both a server and a home are set (the machine is a client then), else None."""
    return MODE_CONFLICT_TEXT if is_client(environ) and _raw_replica(environ) else None


def replica_of(environ=os.environ) -> str:
    """The home's address, checked like ``api_base``; ``ValueError`` names the rule."""
    return _checked_base(_raw_replica(environ), REPLICA_ENV)


DEVICE_TOKEN_PREFIX = "cic_dev_"
NO_DEVICE_TOKEN_TEXT = ("This computer has no device code from the computer that holds your memory, so it does not "
                        "copy or send anything. Pair it again from that computer's Devices page.")


def replica_token(environ=os.environ) -> str:
    """The ONE credential a copy sends to its home: the device token the home issued for it, read from
    ``$CICADA_HOME/device_token`` alone — never ``CICADA_API_TOKEN`` (which also names this computer's own master
    token) and never the master token itself. "" when there is none, or when what is there is not a device token or
    is this computer's own master token: the copy then fails closed (it follows and sends nothing)."""
    try:
        token = (cicada_home(environ) / DEVICE_TOKEN_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    if not token.startswith(DEVICE_TOKEN_PREFIX):
        return ""
    try:
        master = (cicada_home(environ) / "api_token").read_text(encoding="utf-8").strip()
    except OSError:
        master = ""
    return "" if master and token == master else token


def client_token(environ=os.environ) -> str:
    """This device's token: ``CICADA_API_TOKEN``, else ``$CICADA_HOME/device_token``; "" when neither holds one.
    Never the server's master token, which never leaves the server (owner ruling 1, 2026-10-16)."""
    token = (environ.get(TOKEN_ENV) or "").strip()
    if token:
        return token
    try:
        return (cicada_home(environ) / DEVICE_TOKEN_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def opener(*handlers):
    """The opener every client of a Cicada backend sends its token through: no proxy from the environment (loopback, or
    the person's own server over their overlay) and no redirect followed — urllib re-sends a redirected request, as a
    GET and with its ``Authorization`` header, to wherever ``Location`` points (another host, plain http). The 3xx is
    the answer instead (hunt 2026-10-16). Stdlib only, like the rest of this module. ``handlers``: more of them
    (``sync_bounds.handlers``, a sync request's bounds)."""
    import urllib.request

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(), *handlers)


def redirect_text(exc) -> str | None:
    """The plain words for a 3xx a client got instead of an answer (``opener`` follows none), else None. Names only
    where it pointed (scheme, host, port — never a path or query) and what to change: a base given as ``http://`` that
    the server sends to ``https://`` is the case a person meets."""
    code = getattr(exc, "code", None)
    if not isinstance(code, int) or not 300 <= code < 400:
        return None
    from urllib.parse import urljoin, urlsplit

    where = ""
    try:
        loc = (exc.headers.get("Location") if getattr(exc, "headers", None) is not None else "") or ""
        parts = urlsplit(urljoin(getattr(exc, "url", "") or "", loc))
        if parts.scheme in ("http", "https") and parts.hostname:
            where = f" to {parts.scheme}://{parts.hostname}" + (f":{parts.port}" if parts.port else "")
    except ValueError:
        where = ""
    return (f"Cicada's server address ({API_BASE_ENV}) answered with a redirect{where} (HTTP {code}) instead of "
            f"answering. Cicada never follows a redirect with this device's token, so nothing was sent there. Set "
            f"{API_BASE_ENV} to the server's own address" + (" (the one it points to, if that is your server)"
                                                             if where else "") + ".")


def backend_url(environ=os.environ) -> str:
    """The backend this machine's clients talk to: ``CICADA_API_BASE`` when it is set (a server elsewhere), else this
    machine's own on loopback (``CICADA_PORT``, else 8000). An invalid base raises ``ValueError``."""
    if is_client(environ):
        return api_base(environ)
    return local_backend_url(environ)


# --- The commands an agent runs (the app's allowlist holds the same shapes) ---

def mcp_argv(python: str, repo: Path, environ=os.environ) -> list[str]:
    """The MCP server's command: the launcher in a release, the venv + script in a checkout."""
    if is_release(environ):
        return [launcher("cicada-mcp", environ)]
    return [python, str(repo / "mcp" / "server.py")]


def registry_argv(python: str, repo: Path, environ=os.environ) -> list[str]:
    """The prefix that runs ``api/hooks/registry.py`` (two elements in both shapes)."""
    if is_release(environ):
        return [launcher("cicada-hook", environ), "registry"]
    return [python, str(repo / "api" / "hooks" / "registry.py")]


def hook_command(kind: str, python: str, repo: Path, harness: str, environ=os.environ) -> str:
    """The string a harness settings file runs for ``capture`` (Stop) or ``recall``.
    The checkout's shape is ``install.sh``'s ``hook_command``, character for character."""
    if kind not in ("capture", "recall"):
        raise ValueError(f"not a Cicada hook: {kind}")
    if is_release(environ):
        return f'"{launcher("cicada-hook", environ)}" {kind} --harness {harness}'
    return f'"{python}" "{repo}/api/hooks/{kind}.py" --harness {harness}'

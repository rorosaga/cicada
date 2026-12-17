#!/usr/bin/env python3
"""The browser kept only for agents (ROR-162, owner 2026-11-30): one Chrome profile in one fixed folder, started with
remote debugging on one fixed loopback port, so an agent drives it without Chrome's "Allow remote debugging?" sheet.

Chrome (144 and later) asks once per new debugging connection **to the everyday profile only**; a Chrome started with
its own ``--user-data-dir`` never asks. The person signs in there, once, to the sites agents may read — and only those:
any program on this Mac can drive this browser without a prompt.

Run as a program it is **the launcher** (``~/.cicada/bin/cicada-agent-browser`` in a release; this file by path in a
checkout)::

    cicada-agent-browser            start it if it is not running, else bring it to the front; print its address
    cicada-agent-browser <url>      the same, and open <url> in a new tab there (a site's sign-in page from the app)
    cicada-agent-browser --status   print its address if it is running, else exit 1; never starts it

Who may start it: the person's click in the app, or an agent from its own shell. **Cicada's backend never runs this
program and never calls** :func:`start` (CLAUDE.md, "Reading with the person's own agent"); it imports the constants
and :func:`answers` alone (``api/services/agent_browser.py``), a test holds that.

The folder lives under ``$CICADA_HOME`` (``~/.cicada/agent-chrome``), outside every memory bank and git. Nothing here
reads a cookie, a password or a page. When the person allowed carrying their sign-ins over (the app copies them, on their
click: ``AgentBrowserCarry.swift``), every start keeps those sign-ins readable (:data:`CARRY_FEATURE`).

Stdlib only, run by path (like the hooks beside it): no ``api.*`` import.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if str(Path(__file__).parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).parent))
from hook_os import osproc  # noqa: E402 — stdlib sibling: process groups and pid checks, loaded by path (G187)

#: The one loopback port. Not 9222–9229 (the ports other tools pick first), and `read_browser.DEBUG_PORTS` holds it.
PORT = 9230
#: The one daemon name browser-harness uses against this browser, shared by every agent (PR #978: one connection) and by
#: Cicada's own agent (`harness_questions.Browse`).
DAEMON = "cicada-agents"
FOLDER_NAME = "agent-chrome"
#: The person's switches: ``for_agents`` (off is stored, on is the default once the browser is set up) and
#: ``carry_signins`` (their *Allow*: the app carries their sign-ins to the sites agents read over from their everyday
#: Chrome; off unless they allowed it).
SWITCH_NAME = "agent-browser.json"
#: Chrome 158+ on a Mac encrypts the cookies of any profile folder but its own default with a key of that folder's own
#: (``v11``), and deletes at startup a cookie it cannot decrypt. With this feature off it uses the everyday profile's
#: Keychain key (``v10``), so a sign-in the app carried over from the everyday Chrome opens here unchanged — the app
#: copies the encrypted rows, never decrypts one. Started without it, Chrome drops every carried sign-in: turning the
#: person's *Allow* off signs agents out of those sites.
CARRY_FEATURE = "KeychainKeyProviderUserDataDirProtection"

USAGE = ("usage: cicada-agent-browser [url]    start the browser kept for agents if it is not running, open url in it, print its address\n"
         "       cicada-agent-browser --status  print its address if it is running, else exit 1 (never starts it)")
_MAC_APPS = ("Google Chrome.app", "Chromium.app", "Brave Browser.app", "Microsoft Edge.app")
_LINUX_BINARIES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser", "microsoft-edge")


def home(environ=None) -> Path:
    environ = os.environ if environ is None else environ
    return Path(environ.get("CICADA_HOME") or (Path.home() / ".cicada"))


def folder(environ=None) -> Path:
    return home(environ) / FOLDER_NAME


def address() -> str:
    return f"http://127.0.0.1:{PORT}"


def set_up(environ=None) -> bool:
    """Has it ever been started on this machine (its folder exists)?"""
    return folder(environ).is_dir()


def switches(environ=None) -> dict:
    """The person's switches as stored; ``{}`` when none is (or the file is unreadable)."""
    try:
        data = json.loads((home(environ) / SWITCH_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def for_agents(environ=None) -> bool:
    """The person's switch: do agents use this browser by default? On unless they turned it off; an unreadable file is on
    (the browser is theirs and set up; the switch only stops the default)."""
    return switches(environ).get("for_agents") is not False


def carry_signins(environ=None) -> bool:
    """The person's *Allow*: are their everyday Chrome's sign-ins to the sites agents read carried over here? Off unless
    they allowed it; an unreadable file is off."""
    return switches(environ).get("carry_signins") is True


def harness_env() -> dict:
    """What browser-harness needs to attach here instead of the everyday profile."""
    return {"BU_CDP_URL": address(), "BU_NAME": DAEMON}


def _profile_pid(environ=None) -> int | None:
    """The pid of the Chrome that holds this profile, from its ``SingletonLock`` (a symlink to ``<host>-<pid>``), when that
    process is alive; else None. (Chrome writes ``DevToolsActivePort`` only for a port it picked itself, never for a fixed one.)"""
    try:
        pid = int(os.readlink(folder(environ) / "SingletonLock").rsplit("-", 1)[1])
        return pid if osproc.alive(pid) else None
    except (OSError, ValueError, IndexError):
        return None


def answers(timeout: float = 0.6, environ=None) -> bool:
    """Is this browser running: is this profile open in a live process **and** does the port answer ``/json/version``?
    Reads the profile's lock link and asks the loopback port; nothing else."""
    if _profile_pid(environ) is None:
        return False
    try:
        with urllib.request.urlopen(f"{address()}/json/version", timeout=timeout) as resp:
            return isinstance(json.loads(resp.read(65536)).get("Browser"), str)
    except (OSError, ValueError, AttributeError, urllib.error.URLError):
        return False


def _port_taken(timeout: float = 0.6) -> bool:
    try:
        urllib.request.urlopen(f"{address()}/json/version", timeout=timeout).close()
        return True
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError):
        return False


def find_browser(environ=None) -> list[str]:
    """How to start a Chromium-family browser here: ``["open", "-n", "-a", <app>, "--args"]`` on a Mac, ``[<binary>]``
    elsewhere; ``[]`` when there is none. ``CICADA_AGENT_BROWSER_APP`` (a path) is tried first."""
    environ = os.environ if environ is None else environ
    chosen = str(environ.get("CICADA_AGENT_BROWSER_APP") or "").strip()
    if sys.platform == "darwin":
        apps = [Path(chosen)] if chosen else []
        for name in _MAC_APPS:
            apps += [Path("/Applications") / name, Path.home() / "Applications" / name]
        for app in apps:
            if app.suffix == ".app" and app.is_dir():
                return ["open", "-n", "-a", str(app), "--args"]
        return []
    if chosen and os.access(chosen, os.X_OK):
        return [chosen]
    for name in _LINUX_BINARIES:
        found = shutil.which(name)
        if found:
            return [found]
    return []


def flags(environ=None) -> list[str]:
    """Every start, whoever starts it, from this one list: a start without :data:`CARRY_FEATURE` off would drop the
    sign-ins the person allowed carrying over."""
    out = [f"--user-data-dir={folder(environ)}", f"--remote-debugging-port={PORT}", "--remote-debugging-address=127.0.0.1",
           "--no-first-run", "--no-default-browser-check"]
    if sys.platform == "darwin" and carry_signins(environ):
        out.append(f"--disable-features={CARRY_FEATURE}")
    return out


def _spawn(argv: list[str]) -> None:
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, **osproc.group())


def _warm_daemon() -> None:
    """Start browser-harness's shared daemon against this browser, detached and best-effort, so Cicada's own agent (which
    only attaches to a daemon that already exists) finds one. Nothing when browser-harness is not installed."""
    harness = shutil.which("browser-harness") or next(
        (str(p) for p in (Path.home() / ".local" / "bin" / "browser-harness", Path("/opt/homebrew/bin/browser-harness"))
         if p.is_file() and os.access(p, os.X_OK)), "")
    if not harness:
        return
    env = dict(os.environ)
    env.update(harness_env())
    env.update({"BH_TELEMETRY": "0", "BH_UPDATE_CHECK": "0"})
    try:
        proc = subprocess.Popen([harness], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                env=env, close_fds=True, text=True, encoding="utf-8", **osproc.group())
        proc.stdin.write("print('ok')\n")
        proc.stdin.close()
    except OSError:
        pass


def _devtools(path: str, method: str = "GET", timeout: float = 3.0):
    request = urllib.request.Request(f"{address()}{path}", method=method)
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        body = resp.read(1 << 20)
    try:
        return json.loads(body)
    except ValueError:
        return None


def show(url: str = "") -> bool:
    """Bring the running browser to the front through its own loopback DevTools endpoint: open ``url`` in a new tab, or
    with no ``url`` show its latest tab — a new tab when every window was closed (on a Mac Chrome keeps running with
    none, which is when a second *Open* used to do nothing). DevTools activates that very process, never the person's
    everyday Chrome. False when the endpoint did not answer."""
    try:
        if url:
            target = _devtools("/json/new?" + urllib.parse.quote(url, safe=""), method="PUT")
        else:
            listed = _devtools("/json/list")
            pages = [t for t in listed if isinstance(t, dict) and t.get("type") == "page"] if isinstance(listed, list) else []
            target = pages[0] if pages else _devtools("/json/new?" + urllib.parse.quote("chrome://newtab/", safe=""),
                                                      method="PUT")
        target_id = target.get("id") if isinstance(target, dict) else None
        if not isinstance(target_id, str) or not target_id.isalnum():
            return False
        _devtools(f"/json/activate/{target_id}")
        return True
    except (OSError, ValueError, urllib.error.URLError):
        return False


def start(url: str = "", *, environ=None, wait_s: float = 20.0) -> tuple[bool, str]:
    """Start it if it is not running, else bring it to the front (:func:`show`); open ``url`` in it when given.
    ``(ok, address or why not)``. **Never called by the backend.**"""
    if url and not url.startswith(("https://", "http://")):
        return False, "only an http or https address can be opened"
    running = answers(environ=environ)
    if running and show(url):
        return True, address()
    if not running and _port_taken():
        return False, f"port {PORT} is held by another program; close it and try again"
    argv = find_browser(environ)
    if not argv:
        return False, "no Chrome, Chromium, Brave or Edge was found on this computer"
    target = folder(environ)
    target.mkdir(parents=True, exist_ok=True)
    os.chmod(target, 0o700)
    # With the browser running but its endpoint silent, this second start hands the address to it (Chrome's
    # one-process-per-profile rule), which opens a window; the flags are then ignored.
    _spawn(argv + flags(environ) + ([url] if url else []))
    if running:
        return True, address()
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if answers(environ=environ):
            _warm_daemon()
            return True, address()
        time.sleep(0.25)
    return False, "the browser did not start in time"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if argv[:1] == ["--status"]:
        if answers():
            print(address())
            return 0
        print("not running", file=sys.stderr)
        return 1
    ok, said = start(argv[0] if argv else "")
    print(said, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Cicada's door into Google Antigravity: one native Antigravity plugin, built here and installed by ``agy``.

Antigravity (its CLI ``agy``, its desktop app and its IDE) loads plugins from ``~/.gemini/config/plugins/<name>/``: a
``plugin.json``, an ``mcp_config.json`` of MCP servers, a ``hooks.json`` of lifecycle hooks, ``skills/<name>/SKILL.md``
and ``rules/*.md`` (its plugin and hook references, read from agy 1.5.18 on 2026-11-30). This script writes that folder
under Cicada's own home (``$CICADA_HOME/plugins/antigravity/cicada``) and asks ``agy plugin install`` to install it, so
the only writer of Antigravity's own folder is Antigravity: Cicada never edits ``~/.gemini/config`` (Antigravity's own
guardrails treat an agent editing its ``hooks.json`` as tampering, and its plugin is the door it documents).

What the plugin carries:

* ``mcp_config.json`` — the ``cicada`` stdio MCP server, the same command every other agent registers;
* ``hooks.json`` — unless saving is off, ``cicada-capture`` under ``Stop`` (``capture.py --harness antigravity``: the backend reads the
  conversation's own log under ``~/.gemini``) and, unless recall is off, ``cicada-recall`` under ``SessionStart`` and
  ``PreInvocation`` (``recall.py --harness antigravity``: Cicada's note as an injected system message);
* ``skills/cicada/SKILL.md`` — the Cicada skill, copied from the checkout or the app;
* ``rules/cicada.md`` — the short always-on rule Codex gets in its ``AGENTS.md`` (``registry.AGENTS_MD_BODY``).

Usage (the argv ``install.sh`` and ``/agents/setup`` build; every command is quoted for ``sh -c``, as Antigravity runs
a hook)::

    antigravity_plugin.py install [--capture CMD] [--recall CMD] --server JSON --skill PATH [--logo PNG] [--dir DIR]
                                  [--agy BIN]
    antigravity_plugin.py uninstall [--agy BIN]
    antigravity_plugin.py status [--capture CMD] [--recall CMD]

``status`` prints ``mcp=<on|off|unknown> capture=<state> recall=<state>`` with a state of ``present``, ``absent``,
``stale`` or ``invalid`` — read from the installed plugin, parse-only. Stdlib only, run by path.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from .registry import AGENTS_MD_BODY  # imported by the backend (``antigravity_integration``)
except ImportError:  # run by path, as the launcher and install.sh do
    sys.path.insert(0, str(Path(__file__).parent))
    from registry import AGENTS_MD_BODY  # stdlib sibling: the one sentence every agent gets

NAME = "cicada"
VERSION = "1.0.0"
CAPTURE_HOOK = "cicada-capture"
RECALL_HOOK = "cicada-recall"
#: Antigravity's own timeout is in seconds (default 30); capture answers in about 3 s and recall in under 1 s.
CAPTURE_TIMEOUT_S = 5
RECALL_TIMEOUT_S = 5
RULE = ("---\ntrigger: always_on\n---\n\n" + AGENTS_MD_BODY)
INSTALL_TIMEOUT_S = 60
CONFIG_MAX_BYTES = 256 * 1024


def cicada_home(environ=os.environ) -> Path:
    return Path(environ.get("CICADA_HOME") or (Path.home() / ".cicada")).expanduser()


def build_dir(environ=os.environ) -> Path:
    """Where the plugin is built: Cicada's own home, never a harness root."""
    return cicada_home(environ) / "plugins" / "antigravity" / NAME


def installed_dir(home: Path | None = None) -> Path:
    """Where ``agy plugin install`` puts it (its global customization root)."""
    return (home or Path.home()) / ".gemini" / "config" / "plugins" / NAME


def hooks(capture: str | None, recall: str | None) -> dict:
    out = {}
    if capture:
        out[CAPTURE_HOOK] = {"Stop": [{"type": "command", "command": capture, "timeout": CAPTURE_TIMEOUT_S}]}
    if recall:
        handler = {"type": "command", "command": recall, "timeout": RECALL_TIMEOUT_S}
        out[RECALL_HOOK] = {"SessionStart": [dict(handler)], "PreInvocation": [dict(handler)]}
    return out


LOGO = "assets/logo.png"


def files(*, capture: str | None, recall: str | None, server: dict, skill: str, logo: bytes | None = None) -> dict:
    """The plugin's files, by path inside it (text, or bytes for the logo)."""
    manifest = {"name": NAME, "version": VERSION,
                "description": "Cicada, this person's memory: its MCP tools, its skill, a hook that saves each "
                               "conversation and one that adds what Cicada remembers. Needs Cicada on this computer.",
                "homepage": "https://github.com/rorosaga/cicada", **({"logo": LOGO} if logo else {})}
    return {**({LOGO: logo} if logo else {}),"plugin.json": json.dumps(manifest, indent=2) + "\n",
            "mcp_config.json": json.dumps({"mcpServers": {NAME: server}}, indent=2) + "\n",
            "hooks.json": json.dumps(hooks(capture, recall), indent=2) + "\n",
            "skills/cicada/SKILL.md": skill,
            "rules/cicada.md": RULE}


def write(target: Path, contents: dict) -> None:
    """The folder, replaced whole: written beside it, then swapped in."""
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}-", dir=target.parent))
    try:
        for rel, text in contents.items():
            path = staging / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(text, bytes):
                path.write_bytes(text)
            else:
                path.write_text(text, encoding="utf-8")
        old = target.with_name(f".{target.name}-old")
        if old.exists():
            shutil.rmtree(old)
        if target.exists():
            os.replace(target, old)
        os.replace(staging, target)
        shutil.rmtree(old, ignore_errors=True)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _read_json(path: Path):
    if not path.is_file():
        return None
    if path.stat().st_size > CONFIG_MAX_BYTES:
        raise ValueError("too large")
    return json.loads(path.read_text(encoding="utf-8"))


def _handlers(node, event: str) -> list[str]:
    if not isinstance(node, dict) or node.get("enabled") is False:
        return []
    return [h.get("command") for h in node.get(event) or [] if isinstance(h, dict)]


def status(*, capture: str | None, recall: str | None, home: Path | None = None) -> dict[str, str]:
    """What the installed plugin carries, read and never written."""
    root = installed_dir(home)
    out: dict[str, str] = {}
    try:
        mcp = _read_json(root / "mcp_config.json")
        out["mcp"] = "on" if isinstance(mcp, dict) and NAME in (mcp.get("mcpServers") or {}) else "off"
    except (OSError, ValueError):
        out["mcp"] = "unknown"
    try:
        spec = _read_json(root / "hooks.json")
    except (OSError, ValueError):
        return {**out, "capture": "invalid", "recall": "invalid"}
    if not isinstance(spec, dict):
        spec = {}
    stop = _handlers(spec.get(CAPTURE_HOOK), "Stop")
    out["capture"] = "present" if capture and capture in stop else ("stale" if stop else "absent")
    rec = spec.get(RECALL_HOOK)
    both = [_handlers(rec, "SessionStart"), _handlers(rec, "PreInvocation")]
    if recall and all(recall in h for h in both):
        out["recall"] = "present"
    else:
        out["recall"] = "stale" if any(both) else "absent"
    return out


#: Where Antigravity's installer puts ``agy`` (``~/.local/bin``, observed with agy 1.5.18) and the usual package
#: folders: an app opened from the Finder and the background service run with a bare ``PATH``.
AGY_DIRS = (".local/bin", "/opt/homebrew/bin", "/usr/local/bin")


def find_agy(home: Path | None = None) -> str | None:
    """``agy`` on the ``PATH``, else in one of :data:`AGY_DIRS` (a relative one under ``home``)."""
    found = shutil.which("agy")
    if found:
        return found
    base = home or Path.home()
    for folder in AGY_DIRS:
        candidate = (base / folder if not folder.startswith("/") else Path(folder)) / "agy"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _agy(binary: str | None) -> str | None:
    return binary or find_agy()


def install(args, environ=os.environ, run=subprocess.run) -> int:
    agy = _agy(args.agy)
    if agy is None:
        print("Antigravity's command line (agy) is not on this computer; nothing installed.", file=sys.stderr)
        return 1
    try:
        server = json.loads(args.server)
        skill = Path(args.skill).read_text(encoding="utf-8")
        logo = Path(args.logo).read_bytes() if args.logo else None
    except (OSError, ValueError) as exc:
        print(f"could not read the server or the skill ({type(exc).__name__})", file=sys.stderr)
        return 1
    if not isinstance(server, dict) or not server.get("command"):
        print("the server must be a JSON object with a command", file=sys.stderr)
        return 1
    target = Path(args.dir).expanduser() if args.dir else build_dir(environ)
    write(target, files(capture=args.capture, recall=args.recall, server=server, skill=skill, logo=logo))
    try:
        result = run([agy, "plugin", "install", str(target)], capture_output=True, text=True,
                     timeout=INSTALL_TIMEOUT_S, env={**environ, "CICADA_CAPTURE": "off", "CICADA_RECALL": "off"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"agy plugin install did not finish ({type(exc).__name__})", file=sys.stderr)
        return 1
    if result.returncode != 0:
        print((result.stderr or result.stdout or "agy plugin install failed").strip()[-400:], file=sys.stderr)
        return 1
    print(f"installed: the Cicada plugin for Antigravity (built in {target})")
    return 0


def uninstall(args, environ=os.environ, run=subprocess.run) -> int:
    agy = _agy(args.agy)
    if agy is None:
        print("agy is not on this computer; nothing to remove", file=sys.stderr)
        return 0
    if not installed_dir().exists():
        print("absent: Antigravity has no Cicada plugin")
        return 0
    try:
        result = run([agy, "plugin", "uninstall", NAME], capture_output=True, text=True, timeout=INSTALL_TIMEOUT_S,
                     env={**environ, "CICADA_CAPTURE": "off", "CICADA_RECALL": "off"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"agy plugin uninstall did not finish ({type(exc).__name__})", file=sys.stderr)
        return 1
    if result.returncode != 0:
        print((result.stderr or result.stdout or "agy plugin uninstall failed").strip()[-400:], file=sys.stderr)
        return 1
    print("removed: the Cicada plugin for Antigravity")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="antigravity_plugin.py", description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("install")
    p.add_argument("--capture", help="the capture hook's command; left out, conversations are not saved")
    p.add_argument("--recall")
    p.add_argument("--server", required=True, help="the MCP server as a JSON object (command, args, env)")
    p.add_argument("--skill", required=True, help="the Cicada SKILL.md to copy")
    p.add_argument("--logo", help="Cicada's icon (a PNG), shown beside the plugin in Antigravity")
    p.add_argument("--dir")
    p.add_argument("--agy")
    u = sub.add_parser("uninstall")
    u.add_argument("--agy")
    s = sub.add_parser("status")
    s.add_argument("--capture")
    s.add_argument("--recall")
    args = parser.parse_args(argv)
    if args.cmd == "install":
        return install(args)
    if args.cmd == "uninstall":
        return uninstall(args)
    print(" ".join(f"{k}={v}" for k, v in status(capture=args.capture, recall=args.recall).items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

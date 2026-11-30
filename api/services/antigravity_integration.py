"""Google Antigravity's setup and status adapter: its MCP server, capture and recall, through one Antigravity plugin.

Antigravity (the ``agy`` CLI, the desktop app and the IDE) is its own harness, apart from Gemini CLI: its own hooks
(``SessionStart``, ``PreInvocation``, ``Stop``), its own conversation log (``~/.gemini/<surface>/brain/<id>/…``) and its
own plugin system. Everything Cicada adds rides one plugin that ``api/hooks/antigravity_plugin.py`` builds under
Cicada's home and ``agy plugin install`` installs — the plugin is the door Antigravity documents, and Antigravity is
the only writer of its own folder. ``autosave`` is the capture hook, ``autorecall`` the recall hooks, ``recall`` the
MCP server; each switch reinstalls the plugin with or without its part. Verified against agy 1.5.18 (2026-11-30).
"""
from __future__ import annotations

import json
from pathlib import Path

from api.services import runtime_layout

ID = "antigravity"
EVENTS = ("session_start", "user_prompt_submit")
CAPABILITIES = {"startup": "documented", "capture": "documented", "surface": "local-ide", "verification": "real"}
BINARY = "agy"
CONFIG_ROOT = ".gemini/config"
SURFACES = ("antigravity-cli", "antigravity", "antigravity-ide")
PLUGIN = ".gemini/config/plugins/cicada"
NOTE = ("Antigravity gets Cicada as one plugin: the memory tools, the Cicada skill, a hook that saves each conversation "
        "(what you type and each final reply, never files, tools or thinking) and one that adds what Cicada remembers. "
        "Then start a new conversation.")


def _quote(value) -> str:
    return "'" + str(value).replace("'", "'\\''") + "'"


def plugin_argv(python: str, repo: Path) -> list[str]:
    """The prefix that runs ``antigravity_plugin.py`` (two elements in both shapes)."""
    if runtime_layout.is_release():
        return [runtime_layout.launcher("cicada-hook"), "antigravity_plugin"]
    return [python, str(repo / "api" / "hooks" / "antigravity_plugin.py")]


def commands(python: str, repo: Path) -> tuple[str, str]:
    """The capture and recall commands the plugin's hooks run (Antigravity runs each with ``sh -c``)."""
    return (runtime_layout.hook_command("capture", python, repo, ID),
            runtime_layout.hook_command("recall", python, repo, ID))


def server(*, memory_root: Path, repo: Path, python: str) -> dict:
    command, *args = runtime_layout.mcp_argv(python, repo)
    return {"command": command, "args": args, "env": {"CICADA_MEMORY_PATH": str(memory_root)}}


def install_step(*, memory_root: Path, repo: Path, python: str, capture: bool = True, recall: bool = True) -> dict:
    from api.services.agent_wiring import _step
    save, remember = commands(python, repo)
    argv = [*plugin_argv(python, repo), "install"]
    if capture:
        argv += ["--capture", save]
    if recall:
        argv += ["--recall", remember]
    argv += ["--server", json.dumps(server(memory_root=memory_root, repo=repo, python=python), separators=(",", ":")),
             "--skill", str(repo / "SKILL.md")]
    logo = repo / "plugins" / "cicada" / ".claude-plugin" / "icon.png"
    if logo.is_file():
        argv += ["--logo", str(logo)]
    return _step("plugin", argv, [f"~/{PLUGIN}"])


def uninstall_step(*, repo: Path, python: str) -> dict:
    from api.services.agent_wiring import _step
    return _step("plugin-off", [*plugin_argv(python, repo), "uninstall"], [f"~/{PLUGIN}"])


def setup(*, home, repo, python, spec):
    """A prompt for the person's own agent (Antigravity's included) that runs the one install command; the same argv
    the row offers. Its MCP server is the plugin's, so no ``agy mcp add`` is run beside it (never two entries)."""
    from api.services.agent_wiring import setup_prompt
    memory_root = Path(spec["env"]["CICADA_MEMORY_PATH"])
    step = install_step(memory_root=memory_root, repo=repo, python=python)
    return {"harness": ID, "kind": "prompt", "title": "Connect Antigravity",
            "prompt": setup_prompt("Antigravity", [step]), "argv": [step["argv"]], "display": [step["display"]],
            "note": NOTE}


def _status(home: Path, python: str, repo: Path) -> dict[str, str]:
    """The installed plugin's parts, read by the builder's own ``status`` (one reader of that folder)."""
    from api.hooks import antigravity_plugin
    save, remember = commands(python, repo)
    return antigravity_plugin.status(capture=save, recall=remember, home=home)


def wiring(*, home, repo, python, memory_root: Path | None = None):
    # Installed by its own folders, as Cursor is (the backend never searches PATH for it): any Antigravity surface
    # makes ``~/.gemini/config`` or one of its data folders.
    if not any((home / rel).is_dir() for rel in (CONFIG_ROOT, *(f".gemini/{app}" for app in SURFACES))):
        return {"id": ID, "installed": False, "binary": None, "recall": "off", "autosave": "n/a",
                "connect": [], "capabilities": dict(CAPABILITIES), "detail": NOTE}
    if memory_root is None:
        from api.config import get_settings
        memory_root = get_settings().memory_root
    words = {"present": "on", "absent": "off", "stale": "stale", "invalid": "invalid"}
    state = _status(home, python, repo)
    save, remember = words[state["capture"]], words[state["recall"]]
    step = lambda **kw: install_step(memory_root=memory_root, repo=repo, python=python, **kw)  # noqa: E731
    fresh = state["mcp"] == "off"           # no plugin yet: a first switch turns on both parts
    saving, recalling = save in ("on", "stale"), remember in ("on", "stale")
    off = [uninstall_step(repo=repo, python=python)]
    from api.hooks import antigravity_plugin
    return {"id": ID, "installed": True, "binary": antigravity_plugin.find_agy(home),
            "recall": state["mcp"], "autosave": save,
            "connect": [step(recall=recalling or fresh)] if save in ("off", "stale") else [],
            "autorecall": remember,
            "autorecall_on": [step(capture=saving or fresh)] if remember in ("off", "stale") else [],
            "autorecall_off": ([step(recall=False)] if saving else off) if recalling else [],
            "autosave_off": ([step(capture=False)] if recalling else off) if saving else [],
            "capabilities": dict(CAPABILITIES),
            "detail": ("Antigravity's Cicada plugin is unreadable; reinstall it. " if "invalid" in (save, remember)
                       else "") + NOTE}

"""Read-only: is each agent CLI wired to Cicada? (Track I T3 — design §9.3)

``GET /agents/wiring`` answers two questions per harness — does it *recall* (the
MCP server is registered) and does it *auto-save* (the G105 Stop hook is in its
settings file) — and hands back the exact commands that would wire it, as argv
lists the APP runs after the person's click (spec decision 14, D-1). The backend
never runs them and never writes a harness root: a bearer-authenticated endpoint
that installed a command running on every agent turn would widen the backend's
blast radius (design §1, the rejected ``POST /agents/{id}/enable``).

Computed per request, never persisted (the ``sleep.next_at`` pattern). Each CLI
probe gets 6 s and they run side by side; a timeout is ``unknown``, never
``off``. That was 2 s until round 4 (R4B-12), when the live Welcome read Claude
Code as 'couldn't check in time': ``claude mcp get`` starts the server to
health-check it, ~1.3 s warm and longer cold. The only ``~/.claude`` read is
``settings.json`` through ``api/hooks/registry.py`` — ``~/.claude/projects`` is
never opened (CLAUDE.md, transcripts rail).

G149 adds *auto-recall*: the SessionStart + UserPromptSubmit recall hooks' state
and argv (``autorecall``, ``autorecall_on``, ``autorecall_off``), kept apart from
``connect``, which onboarding runs, so turning recall on stays its own click
(R-H11).

``setup`` (round 4 D5, C5; G76's in-app half) serves what to hand an agent
instead of running anything: a prompt that names exactly the commands this
module's step builders produce, Cursor's install link, or a config merge the app
performs. Round 4 C8 adds two more shapes. OpenCode, Hermes and OpenClaw get a
prompt with no commands (``argv: []``) that names the server and where it lives
in the agent's own settings, so the agent writes the entry itself — their CLIs'
registration flags could not be verified, and a wrong argv the app runs is worse
than a prompt an agent reads (R-AG3). 2026-10-14: Cursor's link carries a
prompt too (MCP only, ``mcp.json``), and ``other`` serves one generic prompt —
the server spec and "add it to your own MCP settings" — for any agent not in
the list; the Claude app keeps its merge alone (its chat cannot edit its own
config). Every prompt names the server through ``server_lines``, so a release
app's argument-less launcher (G182) reads right. Claude (on the web), ChatGPT and Grok get
``kind: "remote"``: the two steps before Confirm on the G135 connector, worded
here so Settings and onboarding read one source (R-AG19). No probe, no
subprocess, no harness file read.

The config reads behind ``recall`` for the agents with no verified CLI probe
(R-AG4) open ONE file each — the agent's own MCP config — parse-only, at most
256 KB, never written, and only ``on | off | unknown`` leaves the function
(those files can hold other servers' secrets). None of them is under
``~/Library`` (the app's alone) or Claude Code's ``~/.claude.json`` (its state
file, not a config Cicada owns); the ``~/.claude`` sentence above stays true.

The Claude Code plugin (owner 2026-10-19: the canonical Claude Code door) is read
from that same ``settings.json`` and its ``plugins/installed_plugins.json`` sibling
(``registry.plugin_state``: enabled, installed, and able to run a Cicada). When it
is on, the plugin carries the MCP server and every hook, so Claude Code's row reads
on with ``capabilities.via = "plugin"`` and offers no argv at all — an ``mcp add``
or a settings hook beside the plugin would list every tool twice and fire every hook
twice; ``autorecall`` is the plugin's own *Remember automatically* setting. Leftover
entries from an earlier install.sh run are named in ``detail`` (install.sh removes
them). An enabled plugin that would run nothing is not a door: the row is probed as
before and ``detail`` says why.
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import quote

import yaml

from api.hooks import registry as hook_registry
from api.services import agent_catalog, harness_integrations, osproc, runtime_layout
from api.services.connections import base

REPO_ROOT = Path(__file__).resolve().parents[2]
PROBE_TIMEOUT_S = 6.0


@dataclass(frozen=True)
class Agent:
    """One of the person's local agents, as every surface names it. ``home`` (HOME-relative) existing means the
    agent is on this Mac; ``skills`` is the user-level skills folder its own docs name (``None``: it has none, and it
    is left out of every skill list); ``reads`` are other folders it also loads skills from."""

    id: str
    label: str
    home: str
    skills: str | None
    reads: tuple[str, ...] = ()


#: **The one list of the person's local agents** (owner 2026-10-15: "one place in the code"). The Skills page, its
#: MCP tools and CLI rows, and the app (which reads it from ``GET /skills``) all derive from this tuple, so adding or
#: removing an agent is this one change. Skill folders are from each agent's docs (2026-10-15): Codex also reads
#: ``~/.agents/skills`` (openai/codex host_roots.rs), Cursor reads Claude Code's and Codex's folders and the shared one
#: (cursor.com/docs), OpenCode reads Claude Code's and the shared one (opencode.ai/docs/skills), Hermes keeps
#: ``~/.hermes/skills`` and OpenClaw ``~/.openclaw/skills`` (their docs; neither reads another's). Gemini CLI stays
#: listed (``~/.gemini/skills`` and the shared folder) but, like every agent here, shows only when it is installed.
#: The owner: "Gemini isn't a relevant provider for us right now. More relevant are Hermes and other personal agents."
#: G217: the labels and folders come from the one table (``agent_catalog``); this tuple only fixes the Skills page's
#: order, which predates the table.
_SKILL_AGENT_ORDER = agent_catalog.SKILL_AGENT_ORDER
_SKILL_LABELS = {"gemini-cli": "Gemini CLI"}   # the Skills page's name
AGENTS: tuple[Agent, ...] = tuple(
    Agent(w.id, _SKILL_LABELS.get(w.id, w.label), w.home, w.skills, w.reads)
    for w in (agent_catalog.way(i) for i in _SKILL_AGENT_ORDER))

Runner = Callable[..., Awaitable[base.CliResult]]


@dataclass(frozen=True)
class Harness:
    id: str
    binary: str
    settings: str             # relative to HOME
    probe: tuple[str, ...]    # exit 0 = registered (verified on the installed CLIs); () = read its own config file
    scope: tuple[str, ...]
    config_touch: str


HARNESSES = (
    Harness("claude-code", "claude", ".claude/settings.json", ("mcp", "get", "cicada"),
            ("--scope", "user"), "~/.claude.json"),
    # Never `codex mcp get`: every codex child runs in Cicada's own CODEX_HOME (R-E7), so it answered about that folder
    # and a connected Codex always read as off (2026-12-22).
    Harness("codex", "codex", ".codex/hooks.json", (), (), "~/.codex/config.toml"),
)


def venv_python(repo: Path = REPO_ROOT) -> str:
    """install.sh's ``VENV_PY`` (``$API_DIR/.venv/bin/python``), spelled the same
    way, so the hook command below is byte-identical to the one install.sh
    registered — a ``sys.executable`` spelled differently would make
    ``registry.status`` read every correct install as ``stale`` (R-IA15)."""
    if runtime_layout.is_release():
        # G182 — a release app has no venv; its interpreter is reached through the launcher.
        return runtime_layout.launcher("cicada-python")
    # A Windows venv keeps its interpreter in Scripts/python.exe (install.ps1's $Py, G187).
    for candidate in (repo / "api" / ".venv" / "bin" / "python", repo / "api" / ".venv" / "Scripts" / "python.exe"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def hook_command(python: str, repo: Path, harness: str) -> str:
    """``install.sh:55``'s ``hook_command``, character for character — or, in a
    release app, the stable ``$CICADA_HOME/bin/cicada-hook`` launcher (G182)."""
    return runtime_layout.hook_command("capture", python, repo, harness)


def _step(step: str, argv: list[str], touches: list[str]) -> dict:
    return {"step": step, "display": osproc.join(argv), "argv": argv, "touches": touches}


def mcp_step(h: Harness, binary: str, *, memory_root: Path, repo: Path, python: str) -> dict:
    """install.sh's MCP registration — the ONE argv `/agents/wiring` offers and
    `/agents/setup` names (C5: the two can never disagree)."""
    return _step("mcp", [binary, "mcp", "add", "cicada", *h.scope, "--env", f"CICADA_MEMORY_PATH={memory_root}",
                         "--", *runtime_layout.mcp_argv(python, repo)], [h.config_touch])


def hook_step(h: Harness, *, home: Path, repo: Path, python: str) -> dict:
    """install.sh's G105 Stop-hook registration, merged in by `registry.py`."""
    return _step("hook", [*runtime_layout.registry_argv(python, repo), "install",
                          "--settings", str(home / h.settings), "--event", "Stop",
                          "--command", hook_command(python, repo, h.id)], [f"~/{h.settings}"])


#: G110 gate A (ruling 2026-10-07): the capture hook's best-effort flushes. Stop
#: stays the trigger and alone decides ``autosave``, so an install from before
#: the flush still reads ``on``; ``autosave_flush`` reports these two apart and
#: ``flush_on`` carries their commands.
FLUSH_EVENTS = ("PreCompact", "SessionEnd")


def flush_steps(h: Harness, *, home: Path, repo: Path, python: str) -> list[dict]:
    """install.sh's flush registrations: the Stop hook's own command under each
    of :data:`FLUSH_EVENTS`. Codex caps a SessionEnd hook at 3 s and warns on
    every start when asked for more (2026-10-23), so its flush asks for 3."""
    def timeout(event: str) -> list[str]:
        if h.id == "codex" and event == "SessionEnd":
            return ["--timeout", str(hook_registry.CODEX_SESSION_END_TIMEOUT_S)]
        return []

    return [_step("flush", [*runtime_layout.registry_argv(python, repo), "install",
                            "--settings", str(home / h.settings), "--event", event,
                            "--command", hook_command(python, repo, h.id), *timeout(event)], [f"~/{h.settings}"])
            for event in FLUSH_EVENTS]


#: Codex's own instructions file, read on every session (2026-10-23). Cicada's block there is what tells Codex to use
#: Cicada at all: a live test showed Codex with the server attached and no note never calling a Cicada tool.
CODEX_AGENTS_MD = ".codex/AGENTS.md"


def agents_md_step(*, home: Path, repo: Path, python: str) -> dict:
    """Add (or refresh) Cicada's one marked block in ``~/.codex/AGENTS.md`` — ``registry.py agents-md-install``:
    idempotent, the rest of the file kept byte for byte; ``install.sh --uninstall`` removes it."""
    return _step("agents-md", [*runtime_layout.registry_argv(python, repo), "agents-md-install",
                               "--settings", str(home / CODEX_AGENTS_MD)], [f"~/{CODEX_AGENTS_MD}"])


def agents_md_state(home: Path) -> str:
    """``on`` (today's block) · ``stale`` (older words) · ``off`` · ``invalid`` (unpaired markers: never touched)."""
    try:
        state = hook_registry.agents_md_status(home / CODEX_AGENTS_MD)
    except hook_registry.RegistryError:
        return "invalid"
    return {"present": "on", "absent": "off", "stale": "stale"}[state]


GEMINI_SETTINGS = ".gemini/settings.json"


# --- Round 4 C8 (R-AG4): an agent's own MCP config, read to say whether it names Cicada ---

CONFIG_MAX_BYTES = 256 * 1024


@dataclass(frozen=True)
class ConfigProbe:
    """Where one agent keeps its MCP servers. ``files`` are HOME-relative and
    the first that exists wins; ``key`` is the dict path to Cicada's entry.
    Parse-only and bounded: a config file is never written here (the backend
    never writes a harness root, design §1) and a huge one is ``unknown``."""
    files: tuple[str, ...]
    key: tuple[str, ...]


CONFIG_PROBES: dict[str, ConfigProbe] = {
    "gemini-cli": ConfigProbe((GEMINI_SETTINGS,), ("mcpServers", "cicada")),
    "opencode": ConfigProbe((".config/opencode/opencode.json", ".config/opencode/opencode.jsonc"), ("mcp", "cicada")),
    "hermes": ConfigProbe((".hermes/config.yaml",), ("mcp_servers", "cicada")),
    "openclaw": ConfigProbe((".openclaw/openclaw.json",), ("mcp", "servers", "cicada")),
    "cursor": ConfigProbe((".cursor/mcp.json",), ("mcpServers", "cicada")),
    "codex": ConfigProbe((".codex/config.toml",), ("mcp_servers", "cicada")),
}


def _loads_jsonc(text: str):
    """OpenCode accepts JSON with comments and trailing commas (``opencode.jsonc``).
    Comments are dropped outside strings only, so ``"http://x"`` survives."""
    out: list[str] = []
    i, n, in_string = 0, len(text), False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            in_string = ch != '"'
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            out.append(ch)
            i += 1
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join(out)))


def _parse_config(path: Path):
    """One reader per format. Every ``.json``/``.jsonc`` goes through the
    comment- and trailing-comma-tolerant reader: OpenClaw's ``openclaw.json``
    is written as JSON5 and Cursor's ``mcp.json`` as JSONC by hand, and strict
    JSON is a subset, so a commented file reads ``on``/``off`` rather than a
    false ``unknown``. (Unquoted keys or single quotes still fail → ``unknown``.)"""
    text = path.read_text(encoding="utf-8")
    if path.suffix in (".yaml", ".yml"):
        return yaml.safe_load(text)
    if path.suffix == ".toml":
        return tomllib.loads(text)
    return _loads_jsonc(text)


def config_state(agent_id: str, home: Path) -> str:
    """``on`` when the agent's own config names Cicada, ``off`` when it does not
    (or there is no file), ``unknown`` when it cannot be read — never ``off``
    for a file Cicada failed to parse (R-IA15's rule for ``recall``)."""
    probe = CONFIG_PROBES[agent_id]
    path = next((home / rel for rel in probe.files if (home / rel).is_file()), None)
    if path is None:
        return "off"
    try:
        if path.stat().st_size > CONFIG_MAX_BYTES:
            return "unknown"
        node = _parse_config(path)
    except (OSError, ValueError, yaml.YAMLError):
        return "unknown"
    for part in probe.key:
        if not isinstance(node, dict) or part not in node:
            return "off"
        node = node[part]
    return "on"


def stop_hook_state(home: Path, python: str, repo: Path, harness: str = "claude-code") -> str:
    """The G105 Stop hook's state in the harness's own settings file — Claude
    Code's only config signal, because its MCP registration lives in
    ``~/.claude.json``, which Cicada never opens (R-AG4)."""
    h = next(h for h in HARNESSES if h.id == harness)
    return _autosave(home / h.settings, hook_command(python, repo, h.id))


def gemini_mcp_step(binary: str, *, memory_root: Path, repo: Path, python: str) -> dict:
    """`gemini mcp add [options] <name> <command> [args...]` with user scope, per
    the Gemini CLI docs (checked 2026-09-24, not run). Served only inside a
    prompt the person's own agent runs; `/agents/wiring`'s row stays read-only
    until the app has verified it (R-IA15, R4B-10)."""
    return _step("mcp", [binary, "mcp", "add", "-s", "user", "-e", f"CICADA_MEMORY_PATH={memory_root}",
                         "cicada", *runtime_layout.mcp_argv(python, repo)], [f"~/{GEMINI_SETTINGS}"])


#: Capture-everywhere: Gemini CLI's end-of-turn hook carries the prompt and the reply.
GEMINI_CAPTURE_EVENT = "AfterAgent"


def gemini_hook_step(*, home: Path, repo: Path, python: str) -> dict:
    """The capture hook under ``AfterAgent`` in ``~/.gemini/settings.json``, merged
    in by ``registry.py`` (same nested shape as Claude Code's; its timeout is in
    milliseconds, which ``registry.default_timeout`` picks from the event). Served,
    like the MCP step, only inside the prompt the person's own agent runs."""
    return _step("hook", [*runtime_layout.registry_argv(python, repo), "install",
                          "--settings", str(home / GEMINI_SETTINGS), "--event", GEMINI_CAPTURE_EVENT,
                          "--command", hook_command(python, repo, "gemini-cli")], [f"~/{GEMINI_SETTINGS}"])


def server_spec(*, memory_root: Path, repo: Path, python: str) -> dict:
    """The MCP server as a config object — the shape `ConnectView.swift` already
    writes for Cursor and the Claude app."""
    command, *args = runtime_layout.mcp_argv(python, repo)
    return {"command": command, "args": args, "env": {"CICADA_MEMORY_PATH": str(memory_root)}}


CURSOR_INSTALL = "cursor://anysphere.cursor-deeplink/mcp/install"
CLAUDE_DESKTOP_CONFIG = "~/Library/Application Support/Claude/claude_desktop_config.json"
#: 1,200 until 2026-10-23, when Codex's prompt gained a third command (its AGENTS.md block, C5: the prompt runs what
#: `connect` runs) — commands are never shortened (R4B-11), so the budget grew instead.
PROMPT_MAX_CHARS = 1500
_PRODUCT = {"claude-code": "Claude Code", "codex": "Codex", "gemini-cli": "Gemini CLI"}
_NEW_SESSION = "Once it's done, start a new conversation so it can see your memory."


def cursor_deeplink(spec: dict) -> str:
    """Cursor's install link: base64 of the inner server object, percent-encoded —
    the bytes the app already builds (R4B-10), so `+`/`=` survive the query."""
    raw = json.dumps(spec, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return f"{CURSOR_INSTALL}?name=cicada&config={quote(base64.b64encode(raw).decode('ascii'), safe='')}"


def setup_prompt(product: str, steps: list[dict]) -> str:
    """What a person pastes into an agent (C5): every command verbatim and
    numbered, nothing else numbered, a request to change nothing else, and what
    it does not do. ≈ 420 characters of prose, so the commands fit the 1,500 cap
    (three for Codex) for a checkout path up to about 60 characters — a command is never shortened
    (R4B-11)."""
    numbered = "\n".join(f"{i}. {s['display']}" for i, s in enumerate(steps, 1))
    why = ("The first lets you read and add to my memory; the second saves our conversations into Cicada "
           "after each reply." if len(steps) > 1 else "It lets you read and add to my memory.")
    if len(steps) > 2:
        why += " The third adds a short note about Cicada to your own instructions file."
    return (f"Please connect Cicada, the memory app on this Mac, to {product}. Run these commands exactly as "
            f"written, one at a time, and change nothing else:\n\n{numbered}\n\n{why} If one says Cicada is "
            "already set up, that's fine. This uploads nothing: my memory stays on this computer. Then tell me "
            "in one sentence whether it worked.")


def _prompt_setup(harness: str, steps: list[dict], note: str = _NEW_SESSION) -> dict:
    return {"harness": harness, "kind": "prompt", "title": f"Connect {_PRODUCT[harness]}",
            "prompt": setup_prompt(_PRODUCT[harness], steps), "argv": [s["argv"] for s in steps],
            "display": [s["display"] for s in steps], "note": note}


# Round 4 C8 (R-AG3): agents that write Cicada into their own settings.
CONFIG_SETUPS: dict[str, tuple[str, str, str, str]] = {
    # id: (product, where the entry lives, its key, what to do after)
    "opencode": ("OpenCode", "~/.config/opencode/opencode.json", "mcp.cicada",
                 "Once it's done, start a new OpenCode session so it can see your memory."),
    "hermes": ("Hermes", "~/.hermes/config.yaml", "mcp_servers.cicada",
               "Once it's done, run /reload-mcp in Hermes or start a new session."),
    "openclaw": ("OpenClaw", "~/.openclaw/openclaw.json", "mcp.servers.cicada",
                 "OpenClaw picks the change up on its own."),
}


def config_value(agent_id: str, spec: dict) -> dict:
    """The entry in the agent's own shape. OpenCode's local server is a
    ``command`` array with ``environment`` (its docs); Hermes and OpenClaw take
    the same ``command``/``args``/``env`` object Cursor and Claude do."""
    if agent_id == "opencode":
        return {"type": "local", "command": [spec["command"], *spec["args"]],
                "environment": dict(spec["env"]), "enabled": True}
    return spec


def server_lines(spec: dict) -> str:
    """The server as the lines a prompt names: its command, one ``argument:``
    line per argument — none for a release app, whose launcher takes none (G182,
    ``runtime_layout.mcp_argv``) — and its environment. Every value verbatim."""
    lines = [f"command: {spec['command']}", *(f"argument: {arg}" for arg in spec["args"]),
             *(f"environment: {name}={value}" for name, value in spec["env"].items())]
    return "\n".join(lines)


def config_prompt(product: str, where: str, key: str, spec: dict) -> str:
    """C5's promises, for an agent that edits a file instead of running a
    command: what to add, where, change nothing else, nothing is uploaded."""
    return (f"Please connect Cicada, the memory app on this Mac, to {product}. Add one MCP server named cicada "
            f"to your own settings ({where}, at {key}) and change nothing else. It runs:\n\n"
            f"{server_lines(spec)}\n\n"
            "It lets you read and add to my memory. If Cicada is already there, that's fine. This uploads nothing: "
            "my memory stays on this computer. Then tell me in one sentence whether it worked.")


#: The Agents page's "another agent" row (2026-10-14): any agent that keeps its
#: own MCP servers — Devin, Zed, GitHub Copilot, one not written yet.
GENERIC_AGENT = "other"


def generic_prompt(spec: dict) -> str:
    """C5's promises for an agent Cicada knows nothing about: the server spec, a
    request to add it to the agent's OWN MCP settings in whatever shape they
    take, change nothing else, nothing uploaded, a one-sentence answer. The
    agent is never named — the person chose it, not Cicada (provider-neutral
    copy) — and an agent that cannot change its own settings says where they
    are instead of guessing."""
    return ("Please connect Cicada, the memory app on this Mac, to yourself. Add one MCP server named cicada to "
            "your own MCP settings, in the shape they already use, and change nothing else. It is a local "
            f"stdio server that runs:\n\n{server_lines(spec)}\n\n"
            "It lets you read and add to my memory. If Cicada is already there, that's fine. If you can't change "
            "your own settings, don't guess: tell me which file they live in and what to add. This uploads "
            "nothing: my memory stays on this computer. Then tell me in one sentence whether it worked and "
            "whether I need to restart you.")


# Round 4 C8 (R-AG19): cloud agents reach this Mac only through the G135 connector.
# From anywhere is a group on Settings → Devices (G139; its own row until the Hyrum audit's B1), not a part
# of Agents — the step names the page and the group the person will actually find.
REACH_STEP = ("In Cicada's Settings, open Devices, then Claude and ChatGPT, and follow its steps. It gives this Mac a public "
              "address through Tailscale, or uses one of your own.")
REMOTE_SETUPS: dict[str, tuple[str, str, str]] = {
    # id: (title, product, the link step)
    "claude": ("Connect Claude on the web", "Claude",
               "Create a link for Claude, then paste it in claude.ai → Settings → Connectors → Add custom "
               "connector, with sign-in off. It works in the Claude app on your phone too."),
    "chatgpt": ("Connect ChatGPT", "ChatGPT",
                "Create a link for ChatGPT, then in ChatGPT on the web turn on Developer mode and add an app "
                "with the link and no authentication."),
    "grok": ("Connect Grok", "Grok",
             "Create a link for Grok, then send Grok the message Cicada shows you. Grok adds the link itself."),
}


def setup(harness: str, *, home: Path, memory_root: Path, repo: Path = REPO_ROOT, python: str | None = None,
          resolve=base.resolve_binary, cicada_home: Path | None = None) -> dict | None:
    """`GET /agents/setup` (C5). Both steps always for Claude Code and Codex —
    the prompt tells the agent a step already done is fine — so it never needs
    a probe; the binary is the absolute path when this process can resolve it,
    else the bare name the agent's own shell resolves. None = unknown harness."""
    python = python or venv_python(repo)
    spec = server_spec(memory_root=memory_root, repo=repo, python=python)
    known = {h.id: h for h in HARNESSES}
    if harness in known:
        h = known[harness]
        binary = resolve(h.binary) or h.binary
        if plugin_state(h, home, cicada_home)[0] == "on":
            # The plugin already carries the server and the hooks: a prompt that ran `mcp add` would double them.
            return {"harness": harness, "kind": "prompt", "title": f"{_PRODUCT[harness]} is connected",
                    "prompt": "Cicada is already connected to Claude Code through the Cicada plugin, so there is "
                              "nothing to run. Tell me in one sentence that it is already set up.",
                    "argv": [], "display": [],
                    "note": "Claude Code reaches Cicada through the Cicada plugin. Nothing to add."}
        steps = [mcp_step(h, binary, memory_root=memory_root, repo=repo, python=python),
                 hook_step(h, home=home, repo=repo, python=python)]
        if harness == "codex":
            # C5: the prompt runs what `connect` would — for Codex that includes the AGENTS.md block (2026-10-23).
            steps.append(agents_md_step(home=home, repo=repo, python=python))
        return _prompt_setup(harness, steps)
    if harness == "gemini-cli":
        binary = resolve("gemini") or "gemini"
        return _prompt_setup(harness, [gemini_mcp_step(binary, memory_root=memory_root, repo=repo, python=python),
                                       gemini_hook_step(home=home, repo=repo, python=python)],
                             note="Once it's done, start a new Gemini CLI session so it can see your memory. "
                                  "Saving keeps what you type and each final reply; it is built from Gemini CLI's "
                                  "hook docs and not yet checked in an installed Gemini CLI.")
    if harness in harness_integrations.LOCAL:
        return harness_integrations.LOCAL[harness].setup(home=home, repo=repo, python=python, spec=spec)
    if harness == "claude-desktop":
        # No prompt (2026-10-14): the Claude app's chat cannot edit its own config file, and handing the job
        # to some other agent would ask a stranger to hand-edit a file that holds other servers' secrets —
        # the app's own merge does it with a backup first, merging, never replacing.
        return {"harness": harness, "kind": "config-merge", "title": "Connect the Claude app",
                "config": {"path": CLAUDE_DESKTOP_CONFIG, "key": "mcpServers.cicada", "value": spec},
                "note": "Quit and reopen Claude so it picks Cicada up. It then keeps your chats in Cicada as you talk."}
    if harness in CONFIG_SETUPS:
        product, where, key, note = CONFIG_SETUPS[harness]
        value = config_value(harness, spec)
        return {"harness": harness, "kind": "prompt", "title": f"Connect {product}",
                "prompt": config_prompt(product, where, key, spec), "argv": [], "display": [],
                "config": {"path": where, "key": key, "value": value}, "note": note}
    if harness == GENERIC_AGENT:
        return {"harness": harness, "kind": "prompt", "title": "Connect another agent",
                "prompt": generic_prompt(spec), "argv": [], "display": [],
                "note": "Once it says it worked, start a new conversation with it so it can see your memory."}
    if harness in REMOTE_SETUPS:
        title, product, link_step = REMOTE_SETUPS[harness]
        return {"harness": harness, "kind": "remote", "title": title, "display": [REACH_STEP, link_step],
                "note": (f"{product} saves to your memory only when you or it asks. It has no automatic save. "
                         "It reaches this Mac while this Mac is awake and online.")}
    return None


def _autosave(path: Path, command: str) -> str:
    try:
        hook_registry.load(path)
    except hook_registry.RegistryError:
        return "invalid"
    state = hook_registry.status(path, event="Stop", command=command)
    return {"present": "on", "absent": "off", "stale": "stale"}[state]


def _autosave_flush(path: Path, command: str) -> str:
    """``on`` when both flushes are registered with the Stop hook's command,
    ``off`` when neither is, ``stale`` otherwise (half, or a moved checkout)."""
    try:
        hook_registry.load(path)
    except hook_registry.RegistryError:
        return "invalid"
    states = {hook_registry.status(path, event=event, command=command) for event in FLUSH_EVENTS}
    return "on" if states == {"present"} else "off" if states == {"absent"} else "stale"


RECALL_EVENTS = ("SessionStart", "UserPromptSubmit")


def recall_hook_command(python: str, repo: Path, harness: str) -> str:
    """install.sh's ``recall_command``, character for character (G149), for the
    same reason this module's ``hook_command`` mirrors install.sh's
    ``hook_command``: ``registry.status`` compares bytes (R-IA15). A release app's
    is the ``cicada-hook`` launcher (G182)."""
    return runtime_layout.hook_command("recall", python, repo, harness)


def autorecall_argv(h: Harness, *, home: Path, repo: Path, python: str) -> dict[str, list[dict]]:
    """Both of the recall hook's command sets for one harness, whatever its
    state. ``on`` registers SessionStart and UserPromptSubmit, then the events that
    tell a turn ended with no reply or is still going (ruling 119; the registry skips one the installed
    harness does not know, and neither decides the state below); it is idempotent
    (``install`` answers ``present`` for an event already right, and updates a
    stale one). ``off`` removes Cicada's recall entries and nothing else
    (``--hook recall``): the Stop hook stays."""
    settings = str(home / h.settings)
    registry = runtime_layout.registry_argv(python, repo)
    command = recall_hook_command(python, repo, h.id)
    touches = [f"~/{h.settings}"]
    return {
        "on": [_step("autorecall", [*registry, "install", "--settings", settings, "--event", event,
                                    "--command", command], touches)
               for event in (*RECALL_EVENTS, *hook_registry.TURN_EVENTS.get(h.id, ()))],
        "off": [_step("autorecall-off", [*registry, "uninstall", "--settings", settings, "--hook", "recall"],
                      touches)],
    }


def _autorecall(path: Path, command: str) -> str:
    try:
        hook_registry.load(path)
    except hook_registry.RegistryError:
        return "invalid"
    states = {hook_registry.status(path, event=event, command=command) for event in RECALL_EVENTS}
    return "on" if states == {"present"} else "off" if states == {"absent"} else "stale"


def autorecall_fields(h: Harness, *, home: Path, repo: Path, python: str) -> dict:
    """``GET /agents/wiring``'s G149 half for one installed harness. It is
    additive: ``connect`` (what onboarding and the C5 setup prompt run) is
    untouched, so turning recall on stays its own click (R-H11). A half
    registered or moved hook is ``stale`` and offers both lists; an unparseable
    file offers nothing."""
    state = _autorecall(home / h.settings, recall_hook_command(python, repo, h.id))
    argv = autorecall_argv(h, home=home, repo=repo, python=python)
    return {"autorecall": state,
            "autorecall_on": argv["on"] if state in ("off", "stale") else [],
            "autorecall_off": argv["off"] if state in ("on", "stale") else []}


#: Settings-file events Cicada's own entries live under, for the plugin row's leftover check.
_SETTINGS_EVENTS = ("Stop", *FLUSH_EVENTS)


def _plugin_row(h: Harness, binary: str, *, home: Path, repo: Path, python: str) -> dict:
    """Claude Code with the Cicada plugin on (enabled, installed, runnable): everything comes from the plugin, so
    nothing is offered; recall is the plugin's own setting. A Cicada entry still in the settings file (an install.sh
    run from before the plugin) would fire twice: ``detail`` says so."""
    settings = home / h.settings
    capture, recall = hook_command(python, repo, h.id), recall_hook_command(python, repo, h.id)
    left = [event for event in _SETTINGS_EVENTS
            if hook_registry.status(settings, event=event, command=capture) != "absent"]
    left += [event for event in (*RECALL_EVENTS, *hook_registry.TURN_EVENTS[h.id])
             if hook_registry.status(settings, event=event, command=recall) != "absent"]
    detail = (f"Cicada's hooks are also in ~/{h.settings} ({', '.join(left)}), so they run twice. "
              "Run ./install.sh to remove them." if left else None)
    return {"id": h.id, "installed": True, "binary": binary, "recall": "on", "autosave": "on",
            "autosave_flush": "on", "flush_on": [], "connect": [], "detail": detail,
            "autorecall": "on" if hook_registry.plugin_recall_on(settings) else "off",
            "autorecall_on": [], "autorecall_off": [], "capabilities": {"via": "plugin"}}


def plugin_state(h: Harness, home: Path, cicada_home: Path | None = None) -> tuple[str, str]:
    """``registry.plugin_state`` for Claude Code (``on`` | ``off`` | ``broken``, and why); every other harness is
    ``off``. ``cicada_home`` defaults to this process's (where the app writes its launchers)."""
    if h.id != "claude-code":
        return "off", ""
    return hook_registry.plugin_state(home / h.settings, cicada_home or runtime_layout.cicada_home())


async def _harness(h: Harness, *, home: Path, memory_root: Path, repo: Path, python: str,
                   runner: Runner, resolve, cicada_home: Path | None = None) -> dict:
    binary = resolve(h.binary)
    if binary is None:
        return {"id": h.id, "installed": False, "binary": None, "recall": "off",
                "autosave": "n/a", "connect": [], "detail": None}
    plugin, why = plugin_state(h, home, cicada_home)
    if plugin == "on":
        return _plugin_row(h, binary, home=home, repo=repo, python=python)
    if h.probe:
        result = await runner([binary, *h.probe], timeout=PROBE_TIMEOUT_S)
        recall = "on" if result.rc == 0 else ("unknown" if result.rc in (124, 127) else "off")
    else:
        recall = config_state(h.id, home)
    settings_path = home / h.settings
    command = hook_command(python, repo, h.id)
    autosave = _autosave(settings_path, command)
    connect: list[dict] = []
    flush = _autosave_flush(settings_path, command)
    if recall == "off":
        connect.append(mcp_step(h, binary, memory_root=memory_root, repo=repo, python=python))
    if autosave in ("off", "stale"):
        connect.append(hook_step(h, home=home, repo=repo, python=python))
    extra: dict = {}
    if h.id == "codex":
        # 2026-10-23: the AGENTS.md block rides in `connect` (what Connect and `cicada setup` run), never on a probe
        # that timed out — nothing is offered on a guess (R-IA15).
        extra["agents_md"] = agents_md_state(home)
        if extra["agents_md"] in ("off", "stale") and recall in ("on", "off"):
            connect.append(agents_md_step(home=home, repo=repo, python=python))
    # G110 gate A: the flush is its own list, not part of `connect` — the setup
    # prompt runs exactly `connect` (C5) and four commands do not fit it. The app
    # appends these to a Connect it is already running (`AgentWiring.turnOnSteps`),
    # so an agent already on is never shown anything new; install.sh adds them too.
    flush_on = flush_steps(h, home=home, repo=repo, python=python) if flush in ("off", "stale") else []
    detail = None
    if autosave == "invalid":
        detail = f"~/{h.settings} isn't valid JSON, so Cicada won't touch it."
    elif recall == "unknown":
        detail = "Couldn't check in time. Try again."
    elif plugin == "broken":
        detail = f"The Cicada plugin is enabled but {why}, so Claude Code uses Cicada's own entries."
    return {"id": h.id, "installed": True, "binary": binary, "recall": recall,
            "autosave": autosave, "autosave_flush": flush, "flush_on": flush_on, "connect": connect,
            "detail": detail, **extra}


CONFIG_AGENT_BINARIES = {"gemini-cli": "gemini", "opencode": "opencode", "hermes": "hermes", "openclaw": "openclaw"}


def _config_agent(agent_id: str, home: Path, resolve, *, python: str | None = None, repo: Path | None = None) -> dict:
    """Read-only until the app has verified a registration command for it
    (R-IA15, R-AG3): the row reports the agent's own config and offers nothing.
    Dict order is the row order — Gemini CLI stays where it was, the three
    round-4 agents follow it."""
    binary = resolve(CONFIG_AGENT_BINARIES[agent_id])
    if binary is None:
        return {"id": agent_id, "installed": False, "binary": None, "recall": "off",
                "autosave": "n/a", "connect": [], "detail": None}
    autosave = "n/a"
    if agent_id == "gemini-cli" and python is not None and repo is not None:
        # Capture-everywhere: read-only like recall — the hook is turned on by the
        # setup prompt the person's own agent runs, never by an argv offered here.
        try:
            hook_registry.load(home / GEMINI_SETTINGS)
            autosave = {"present": "on", "absent": "off", "stale": "stale"}[hook_registry.status(
                home / GEMINI_SETTINGS, event=GEMINI_CAPTURE_EVENT, command=hook_command(python, repo, agent_id))]
        except hook_registry.RegistryError:
            autosave = "invalid"
    return {"id": agent_id, "installed": True, "binary": binary, "recall": config_state(agent_id, home),
            "autosave": autosave, "connect": [], "detail": None}


async def probe(*, home: Path, memory_root: Path, repo: Path = REPO_ROOT, python: str | None = None,
                runner: Runner | None = None, resolve=base.resolve_binary, cicada_home: Path | None = None) -> dict:
    python = python or venv_python(repo)
    runner = runner or base.run_cli
    rows = await asyncio.gather(*(
        _harness(h, home=home, memory_root=memory_root, repo=repo, python=python, runner=runner, resolve=resolve,
                 cicada_home=cicada_home)
        for h in HARNESSES))
    # G149, additive: each installed harness row gains its recall hooks' state
    # and argv; a harness that is not installed keeps the schema's "n/a".
    by_id = {h.id: h for h in HARNESSES}
    rows = [{**row, **autorecall_fields(by_id[row["id"]], home=home, repo=repo, python=python)}
            if row["installed"] and row.get("capabilities", {}).get("via") != "plugin" else row for row in rows]
    return {"agents": [*rows, *(_config_agent(a, home, resolve, python=python, repo=repo) for a in CONFIG_AGENT_BINARIES),
                       *(adapter.wiring(home=home, repo=repo, python=python, memory_root=memory_root)
                         for adapter in harness_integrations.LOCAL.values())], "python": python,
            "repo": str(repo), "memory": str(memory_root)}

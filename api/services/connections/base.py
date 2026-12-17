"""Shared pieces for provider connection adapters.

An adapter *probes* a vendor CLI's login state and can start/stop that CLI's
own login flow. It never holds a vendor token. Every subprocess runs with an
environment built here (``scrubbed_env``): the provider keys Cicada manages
are stripped, and so is every variable that would move a ``claude`` or
``codex`` child off the person's plan (R-E1/R-E3), so a child never inherits
a credential it should not see — and ``claude auth status`` / ``codex login
status`` report the plan, not an override.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Protocol

from api.models.schemas import ConnectionKind, ConnectionStatus, LoginSession
from api.services import osproc
from api.services.auth import cicada_home

#: Provider keys Cicada itself manages (hot-loaded from ``secrets.env`` for
#: the BYOK rung). A CLI child must never inherit them: ``claude -p`` "always"
#: uses ``ANTHROPIC_API_KEY`` when present, and Codex lets an env key outrank
#: its ChatGPT sign-in — either turns a plan call into metered billing.
#: Every key Cicada stores for BYOK belongs here (R-AG11 added xAI, Groq and
#: Mistral; ``test_byok_providers`` fails for a provider missing from it).
MANAGED_KEY_ENV = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
                   "XAI_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY",
                   "FIREWORKS_API_KEY", "DEEPINFRA_API_KEY", "TOGETHERAI_API_KEY")

#: Variables Cicada never sets that would move a ``claude`` child off the
#: person's plan: each outranks the ``/login`` subscription in Claude Code's
#: auth precedence or reroutes its traffic (code.claude.com/docs/en/
#: authentication and /env-vars, fetched 2026-09-23), and ``claude auth
#: status`` cannot see any of them (it still reports ``claude.ai``). R-E1.
CLAUDE_PLAN_OVERRIDE_ENV = (
    "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "ANTHROPIC_FOUNDRY_API_KEY", "ANTHROPIC_FOUNDRY_AUTH_TOKEN", "ANTHROPIC_AWS_API_KEY",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_ANTHROPIC_AWS",
)

#: The Codex twins. An env key "takes precedence over any other auth method"
#: on the exec path (codex-rs login/auth/manager.rs, R2 §1.4), and a base-URL
#: override sends the call somewhere other than the ChatGPT plan. R-E3.
CODEX_PLAN_OVERRIDE_ENV = ("CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_BASE_URL")

#: Stripped from every child, never worth a warning: the retry watchdog
#: retries a plan 429 indefinitely (defeating the capped retries that make a
#: throttle visible, R-E1), and an inherited ``CODEX_HOME`` would point
#: Cicada back at the person's own ~/.codex (spec Decision 2) — Cicada sets
#: its own below.
_ALSO_STRIPPED = ("CLAUDE_CODE_RETRY_WATCHDOG", "CODEX_HOME")

#: G49/G50 — the plan engines that run the person's own Cursor, OpenCode and Grok sign-ins (``cli_engines``): a key in
#: the environment would move Cursor off its login (cursor.com/docs/cli/reference/authentication), and an inline
#: OpenCode config could loosen the deny-all permission Cicada sets for its own calls. (``XAI_API_KEY`` is already in
#: ``MANAGED_KEY_ENV``.) Ruling 91: a Google key never rides an Antigravity call either (``GEMINI_API_KEY`` is managed).
CLI_ENGINE_OVERRIDE_ENV = ("CURSOR_API_KEY", "OPENCODE_CONFIG_CONTENT", "OPENCODE_CONFIG", "OPENCODE_PERMISSION",
                           "GOOGLE_API_KEY")

#: Ruling 47 tier 2 and G71: the tokens of the person's ingestion connectors (``api/services/connectors``). No engine
#: child needs one, and a model with tools must never hold a key to the person's Notion, Readwise or Reddit; pinned to
#: every adapter's ``SECRET_NAMES`` by ``test_connectors_tier2``.
CONNECTOR_SECRET_ENV = ("PINTEREST_APP_ID", "PINTEREST_APP_SECRET", "PINTEREST_ACCESS_TOKEN",
                        "REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USERNAME", "REDDIT_PASSWORD",
                        "X_CLIENT_ID", "X_ACCESS_TOKEN", "X_REFRESH_TOKEN", "X_USER_ID",
                        "CICADA_READWISE_TOKEN", "CICADA_NOTION_TOKEN", "CICADA_NOTION_REFRESH_TOKEN",
                        "CICADA_NOTION_TOKEN_EXPIRES", "CICADA_NOTION_CLIENT_ID", "CICADA_NOTION_AUTH", "CICADA_GITHUB_TOKEN",
                        "CICADA_GITHUB_REFRESH_TOKEN", "CICADA_GITHUB_TOKEN_EXPIRES", "CICADA_GITHUB_AUTH",
                        "CICADA_REDDIT_TOKEN", "CICADA_REDDIT_REFRESH_TOKEN", "CICADA_REDDIT_TOKEN_EXPIRES",
                        "CICADA_REDDIT_ACCOUNT", "CICADA_REDDIT_AUTH",
                        "CICADA_LINEAR_TOKEN", "CICADA_LINEAR_REFRESH_TOKEN", "CICADA_LINEAR_TOKEN_EXPIRES",
                        "CICADA_LINEAR_CLIENT_ID", "CICADA_LINEAR_AUTH",
                        "CICADA_CLICKUP_TOKEN", "CICADA_CLICKUP_REFRESH_TOKEN", "CICADA_CLICKUP_TOKEN_EXPIRES",
                        "CICADA_CLICKUP_CLIENT_ID", "CICADA_CLICKUP_AUTH",
                        "CICADA_FIREFLIES_TOKEN", "CICADA_FIREFLIES_REFRESH_TOKEN", "CICADA_FIREFLIES_TOKEN_EXPIRES",
                        "CICADA_FIREFLIES_CLIENT_ID", "CICADA_FIREFLIES_AUTH",
                        "CICADA_OTTER_TOKEN", "CICADA_OTTER_REFRESH_TOKEN", "CICADA_OTTER_TOKEN_EXPIRES",
                        "CICADA_OTTER_CLIENT_ID", "CICADA_OTTER_AUTH",
                        "CICADA_READ_AI_TOKEN", "CICADA_READ_AI_REFRESH_TOKEN", "CICADA_READ_AI_TOKEN_EXPIRES",
                        "CICADA_READ_AI_CLIENT_ID", "CICADA_READ_AI_AUTH",
                        "CICADA_WISPR_FLOW_TOKEN", "CICADA_WISPR_FLOW_REFRESH_TOKEN", "CICADA_WISPR_FLOW_TOKEN_EXPIRES",
                        "CICADA_WISPR_FLOW_CLIENT_ID", "CICADA_WISPR_FLOW_AUTH",
                        "CICADA_CIRCLEBACK_TOKEN", "CICADA_CIRCLEBACK_REFRESH_TOKEN", "CICADA_CIRCLEBACK_TOKEN_EXPIRES",
                        "CICADA_CIRCLEBACK_CLIENT_ID", "CICADA_CIRCLEBACK_AUTH",
                        "CICADA_GRANOLA_TOKEN", "CICADA_GRANOLA_REFRESH_TOKEN", "CICADA_GRANOLA_TOKEN_EXPIRES",
                        "CICADA_GRANOLA_CLIENT_ID", "CICADA_GRANOLA_AUTH",
                        "CICADA_GOOGLE_CLIENT_ID", "CICADA_GOOGLE_CLIENT_SECRET", "CICADA_GOOGLE_TOKEN",
                        "CICADA_GOOGLE_REFRESH_TOKEN", "CICADA_GOOGLE_TOKEN_EXPIRES", "CICADA_GOOGLE_SCOPES",
                        "CICADA_GOOGLE_EMAIL", "CICADA_GOOGLE_AUTH", "CICADA_GOOGLE_SERVICES",
                        "CICADA_GOOGLE_BOOKS_KEY")

#: Cicada's own credentials: the backend's master API token (``auth``) and the Telegram bot's token and webhook
#: secret (G29). No child — an engine, the embedding worker, the PDF reader — ever needs one.
CICADA_SECRET_ENV = ("CICADA_API_TOKEN", "CICADA_TELEGRAM_BOT_TOKEN", "CICADA_TELEGRAM_WEBHOOK_SECRET")

#: R-E5: one list for every child. Stripping the union is safe for every CLI Cicada spawns.
SCRUBBED_ENV_KEYS = (MANAGED_KEY_ENV + CLAUDE_PLAN_OVERRIDE_ENV + CODEX_PLAN_OVERRIDE_ENV + CLI_ENGINE_OVERRIDE_ENV
                     + CONNECTOR_SECRET_ENV + CICADA_SECRET_ENV + _ALSO_STRIPPED)


def secretless_env() -> dict[str, str]:
    """The environment for a helper child Cicada runs on its own code (the embedding worker, the PDF page reader):
    every key, token and secret in ``SCRUBBED_ENV_KEYS`` stripped, nothing added — it never calls a model or a
    service, and a crash dump or a library's telemetry must have nothing to leak."""
    return {k: v for k, v in os.environ.items() if k not in SCRUBBED_ENV_KEYS}


#: Set on every child Cicada spawns; Cicada's own MCP server reads it and stays silent (see ``scrubbed_env``).
ENGINE_SPAWN_ENV = "CICADA_ENGINE_SPAWN"


@dataclass
class CliResult:
    rc: int
    stdout: str
    stderr: str


Runner = Callable[[list[str]], Awaitable[CliResult]]


#: Where a vendor CLI lives when the process env has no useful PATH. The
#: backend runs under launchd, whose PATH is the bare
#: ``/usr/bin:/bin:/usr/sbin:/sbin`` — so ``shutil.which("claude")`` fails for
#: a CLI installed the normal way (npm global, Homebrew, the native installer
#: into ``~/.local/bin``) even though the same user's terminal finds it. Seen
#: for real on 2026-09-02: ``claude auth status`` said logged in, the Claude
#: plan connection said "install Claude Code", and every Sleep silently fell
#: back to a paid key. The order is the order a person would install them.
_CLI_FALLBACK_DIRS: tuple[str, ...] = (
    "~/.local/bin",
    "/opt/homebrew/bin",
    "/usr/local/bin",
    "~/.npm-global/bin",
    "~/.claude/local",
    "~/.codex/bin",
    "~/.opencode/bin",   # where OpenCode's own install script puts it (its README, read 2026-11-04)
)

#: ROR-52 — where a Mac app lives. Two fixed folders, each asked only for a fixed app name below: never a path a
#: request names, never ``~/Library``, and neither needs Full Disk Access. The backend asks because the backend is what
#: spawns the tool (the same read as ``api/remote/reach.py``'s Tailscale app). On Linux they are simply not there.
APP_DIRS: tuple[str, ...] = ("/Applications", "~/Applications")

#: A vendor CLI a Mac app carries inside itself and does not put on PATH: logical name -> (app, paths inside it, first
#: that runs). OpenCode's Electron desktop carries it in ``process.resourcesPath``, ``Contents/Resources`` on a Mac
#: (its ``packages/desktop``'s ``desktop-cli.ts``, read 2026-11-05); its older build in ``Contents/MacOS``.
APP_BUNDLED_TOOLS: dict[str, tuple[str, tuple[str, ...]]] = {
    "opencode": ("OpenCode.app", ("Contents/Resources/opencode-cli", "Contents/MacOS/opencode-cli")),
}


def app_path(app: str) -> str | None:
    """Where the named app is installed, from :data:`APP_DIRS`, or ``None``."""
    for folder in APP_DIRS:
        candidate = os.path.join(os.path.expanduser(folder), app)
        if os.path.isdir(candidate):
            return candidate
    return None


def bundled_tool(name: str) -> str | None:
    """The executable an installed app carries for the logical CLI ``name``, or ``None``."""
    entry = APP_BUNDLED_TOOLS.get(name)
    where = app_path(entry[0]) if entry else None
    if not where:
        return None
    for inside in entry[1]:
        candidate = os.path.join(where, *inside.split("/"))
        found = osproc.program(candidate)
        if found:
            return found
    return None


def resolve_binary(name: str) -> str | None:
    """Absolute path of a vendor CLI, or ``None`` if it is nowhere we look.

    A ``name`` that already contains a path separator is returned as-is when
    it exists. ``CICADA_<NAME>_CLI`` (e.g. ``CICADA_CLAUDE_CLI``) overrides
    everything, for a non-standard install. Then ``PATH``, then
    :data:`_CLI_FALLBACK_DIRS`, then the copy an app carries (:func:`bundled_tool`), so a tool the person installed
    on its own outranks the one inside the app. Never raises.
    """
    if not name:
        return None
    override = os.environ.get(f"CICADA_{name.upper().replace('-', '_')}_CLI")
    if override and os.path.isfile(os.path.expanduser(override)):
        return os.path.expanduser(override)
    if os.sep in name or (os.altsep and os.altsep in name):
        return name if os.path.exists(name) else None
    found = shutil.which(name)
    if found:
        return found
    for d in _CLI_FALLBACK_DIRS:
        found = osproc.program(os.path.join(os.path.expanduser(d), name))
        if found:
            return found
    return bundled_tool(name)


def _resolve_argv(argv: list[str]) -> list[str] | None:
    """``argv`` with ``argv[0]`` replaced by its resolved path, or ``None``."""
    path = resolve_binary(argv[0])
    if path is None:
        return None
    return [path, *argv[1:]]


def codex_home() -> Path:
    """Cicada's own Codex home (``$CICADA_HOME/codex``, 0700) — spec Decision 2.

    Signing in here instead of the person's ~/.codex keeps their skills and
    ``AGENTS.md`` (7.7k–11.6k tokens of hidden context per call, measured in
    R2 §2.3) out of every Sleep call and gives Cicada its own refresh chain,
    so two processes never race one refresh token. ``CICADA_HOME`` is its only
    override (R-E7) — no knob points it back at ~/.codex.
    """
    path = cicada_home() / "codex"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def plan_overrides_present(kind: str) -> list[str]:
    """Names (never values) of the plan-override variables set in THIS
    process's environment. ``kind`` is ``"claude"`` or ``"codex"``."""
    names = CLAUDE_PLAN_OVERRIDE_ENV if kind == "claude" else CODEX_PLAN_OVERRIDE_ENV
    return [name for name in names if (os.environ.get(name) or "").strip()]


def override_note(kind: str) -> str | None:
    """R-E6: why the plan WOULD be bypassed outside Cicada, and that Cicada
    removes it for its own calls — one sentence the connection card and the
    Sleep pre-flight append, or ``None``. Names only: a base URL can carry a
    secret path, a token is a token."""
    names = plan_overrides_present(kind)
    if not names:
        return None
    tool, plan = ("Claude Code", "Claude plan") if kind == "claude" else ("Codex", "ChatGPT plan")
    them = "it" if len(names) == 1 else "them"
    return (
        f"This Mac's environment sets {', '.join(names)}, which would take {tool} off "
        f"your {plan}. Cicada removes {them} for its own calls, so Sleep stays on your plan."
    )


#: Claude Code puts a local file's content into the prompt wherever the text says ``@<path>``, tools off or not, so words
#: from a page or a chat could name a file of the person's and have it sent. Both documented switches
#: (code.claude.com/docs/en/env-vars) ride every child: the first sends a mention as plain text; the second (2.1.299 and
#: later) covers mentions alone, should the first ever narrow. The tools with no such switch: ``cli_engines.plain_mentions``.
NO_FILE_MENTIONS_ENV = {"CLAUDE_CODE_DISABLE_ATTACHMENTS": "1", "CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1"}


#: Claude Code reads a prompt that starts with ``/`` as one of its own commands (``/context``, ``/init``) and runs it with no
#: model call, and it has no environment switch for that: the flag below on every print-mode child, and a newline before
#: any text that starts with a slash (:func:`plain_slash`), for the flag alone refuses such a text instead of sending it.
NO_SLASH_COMMANDS_FLAG = "--disable-slash-commands"


def plain_slash(text: str) -> str:
    """``text`` that Claude Code will send as words: a newline first when it starts with ``/``, so a command named by
    outside text (a saved page, a message) is not run. Any other text is returned as it is."""
    return "\n" + text if text.lstrip().startswith("/") else text


def is_claude_print(argv: list[str]) -> bool:
    """True for a ``claude -p`` run: the logical name (before it resolves to a path) is ``claude``, in print mode."""
    return bool(argv) and Path(argv[0]).name == "claude" and ("-p" in argv or "--print" in argv)


def guard_claude_print(argv: list[str], stdin: str | None) -> tuple[list[str], str | None]:
    """The one place a ``claude -p`` child is made safe from a leading slash, so no caller can skip it: the flag, and a
    plain-text stdin made :func:`plain_slash` (a stream-json one is made so by its builder, before it is wrapped)."""
    if not is_claude_print(argv):
        return argv, stdin
    if NO_SLASH_COMMANDS_FLAG not in argv:
        argv = [argv[0], NO_SLASH_COMMANDS_FLAG, *argv[1:]]
    if stdin is not None and "--input-format" not in argv:
        stdin = plain_slash(stdin)
    return argv, stdin


def scrubbed_env(name: str | None = None) -> dict[str, str]:
    """The environment every CLI Cicada spawns runs under (R-E5).

    ``SCRUBBED_ENV_KEYS`` stripped, and ``CICADA_CAPTURE=off`` set: the G105
    Stop hook exits on that variable — otherwise Sleep's own prompts would be
    captured back into the bank as episodes (R8). ``CICADA_RECALL=off`` too
    (2026-10-23): capture and recall are separate switches now, and a spawn is
    silent on both — Sleep's own model calls must never get the person's memory
    injected by a SessionStart or UserPromptSubmit hook. :data:`NO_FILE_MENTIONS_ENV`
    too: no text Cicada sends can make the CLI attach a local file. ``name`` is the binary's
    logical name (``argv[0]`` before resolution); a ``codex`` child also gets
    ``CODEX_HOME`` = Cicada's own home, so no call site can forget it.
    """
    env = {k: v for k, v in os.environ.items() if k not in SCRUBBED_ENV_KEYS}
    env["CICADA_CAPTURE"] = "off"
    env["CICADA_RECALL"] = "off"
    env.update(NO_FILE_MENTIONS_ENV)
    # Review of #494: a harness Cicada spawns may still start the person's MCP servers (Cursor has no run-wide switch;
    # Grok always loads its own config.toml's). Cicada's own server, started under this marker, answers with no
    # instructions, no tools and no "agent reached Cicada" row (`mcp/server.py`).
    env[ENGINE_SPAWN_ENV] = "1"
    if name and os.path.basename(name) == "codex":
        env["CODEX_HOME"] = str(codex_home())
    return env


async def run_cli(
    argv: list[str],
    *,
    timeout: float = 15.0,
    stdin: str | None = None,
    cwd: str | None = None,
    env_overrides: dict[str, str] | None = None,
) -> CliResult:
    """Run ``argv`` with a scrubbed env. Never raises: missing binary -> rc 127,
    timeout -> rc 124, so adapters can degrade to ``available=False``.

    ``stdin`` (G74(a)): text piped to the child. ``None`` (the default, and
    what every connection adapter passes) keeps the historical
    ``stdin=DEVNULL``. ``cwd``: the child's working directory — the agent
    engine runs in a scratch dir under ``$CICADA_HOME``, never a bank and
    never the repo. ``env_overrides``: per-call variables layered on the
    scrubbed env — the Claude rung's ``CLAUDE_CODE_MAX_RETRIES`` (R-E1).
    """
    if not argv:
        return CliResult(127, "", "empty argv")
    argv, stdin = guard_claude_print(argv, stdin)
    # Built from the LOGICAL name, before argv[0] becomes a resolved path, so
    # a `codex` child always lands in Cicada's own home (R-E5/R-E7).
    env = scrubbed_env(argv[0])
    if env_overrides:
        env.update(env_overrides)
    resolved = _resolve_argv(argv)
    if resolved is None:
        return CliResult(127, "", f"{argv[0]}: not found")
    argv = resolved
    refused = osproc.batch_refusal(argv)
    if refused:
        return CliResult(126, "", refused)
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            env=env,
            cwd=cwd,
        )
    except OSError as exc:
        return CliResult(127, "", str(exc))
    payload = stdin.encode("utf-8") if stdin is not None else None
    try:
        out, err = await asyncio.wait_for(proc.communicate(payload), timeout=timeout)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(proc.wait(), timeout=5)
        return CliResult(124, "", f"{argv[0]} timed out after {timeout}s")
    return CliResult(proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))


def run_cli_sync(
    argv: list[str],
    *,
    timeout: float = 15.0,
    stdin: str | None = None,
    cwd: str | None = None,
    env_overrides: dict[str, str] | None = None,
) -> CliResult:
    """Blocking twin of :func:`run_cli`, with the identical rc contract.

    The Sleep engine needs ONE implementation callable from both a sync call
    site (``dedup_sweep``, ``source_rewrite``, ``ask_service``) and an async
    one (``entity_extractor``, ``entity_resolver``). ``asyncio.run`` cannot be
    used from inside a running loop, so the core is synchronous and the async
    seam wraps it in ``asyncio.to_thread`` instead. ``env_overrides`` as in
    :func:`run_cli`.
    """
    if not argv:
        return CliResult(127, "", "empty argv")
    argv, stdin = guard_claude_print(argv, stdin)
    env = scrubbed_env(argv[0])
    if env_overrides:
        env.update(env_overrides)
    resolved = _resolve_argv(argv)
    if resolved is None:
        return CliResult(127, "", f"{argv[0]}: not found")
    argv = resolved
    refused = osproc.batch_refusal(argv)
    if refused:
        return CliResult(126, "", refused)
    kwargs: dict = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": env,
        "cwd": cwd,
        "timeout": timeout,
    }
    if stdin is None:
        kwargs["stdin"] = subprocess.DEVNULL
    else:
        kwargs["input"] = stdin.encode("utf-8")
    try:
        proc = subprocess.run(argv, **kwargs)  # noqa: S603 - argv is built, never shell
    except subprocess.TimeoutExpired as exc:
        # R-E9: keep what the child printed before the clock ran out — a
        # `system/api_retry` line there is what distinguishes "throttled
        # while retrying" from "slow" (R1 gap B). POSIX `subprocess.run`
        # populates `exc.stdout` with the output read so far.
        partial = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else ""
        return CliResult(124, partial, f"{argv[0]} timed out after {timeout}s")
    except OSError as exc:
        return CliResult(127, "", str(exc))
    return CliResult(
        proc.returncode or 0,
        proc.stdout.decode("utf-8", "replace"),
        proc.stderr.decode("utf-8", "replace"),
    )


class ConnectionAdapter(Protocol):
    id: str
    label: str
    kind: ConnectionKind

    def available(self) -> bool: ...
    async def status(self) -> ConnectionStatus: ...
    async def begin_login(self) -> LoginSession: ...
    async def logout(self) -> None: ...

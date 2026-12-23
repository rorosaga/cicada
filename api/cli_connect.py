"""`cicada connect` (G76, owner 2026-12-22: "copy this prompt for your agent to set up Cicada"): the agent whose shell
this is connects ITSELF, and is told what is left for the person.

`cicada setup` refuses an agent's shell because it acts as the person: it makes credentials (a device's code, an agent
token) and wires every agent (#424), and the backend would record an agent's act as the person's (#266). This does
neither. The prompt a person pastes into one agent has always asked that agent to run its own connection's commands (C5,
`GET /agents/setup`); this runs the same commands, from the same routes, and nothing else:

* **Only the agent that runs it.** Its harness is read from the shell; `--agent` names one the shell does not mark, and
  never another than the one it does, nor one whose shell would have been marked (:data:`MARKED`).
* **Only after the person's yes.** Without `--yes` it shows the commands and the files they change, and runs nothing.
  `--yes` is the agent's word that the person said so; no program can check that part.
* **Only what the backend lists** in that agent's `connect` (the memory tools, and the hook that saves this agent's own
  conversations) and the same hook's flushes, never run when what is shown is not what would run. The startup note stays
  the person's own click (R-H11). No engine, no Sleep, no source, chat app, site or browser is touched, no credential
  is made, and nothing is written to the memory: every request it sends is a GET.
* An agent whose own settings only it can edit (Cursor's MCP file, OpenCode, ...) gets those words back, for it to do.
* Then it asks the backend again, so "connected" is what is there, not what was tried.

What is left for the person is said by code, from this machine's state (`left_for_person`): it never signs in, never
asks for a key, and never picks an engine. `$CICADA_HOME/setup.json` records which agent set a NEW memory up, so the
app can open that memory and say so instead of offering a first one (agreed with onboarding, 2026-12-22).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from api.cli_types import Refusal, Result
from api.services import osproc

SETUP_FILE = "setup.json"
STEP_TIMEOUT_S = 120

#: Variables only one agent sets in the commands it runs, beyond the two `cli_app.agent_shell` already reads.
SHELL_ENV = (("CLAUDECODE", "claude-code"), ("GEMINI_CLI", "gemini-cli"), ("CURSOR_AGENT", "cursor"))
#: Agents whose own shell always says so: naming one from a shell that does not is one agent speaking for another.
MARKED = frozenset({"claude-code", "codex", "gemini-cli"})
#: Names people and agents type for an id.
ALIASES = {"claude": "claude-code", "gemini": "gemini-cli", "agy": "antigravity", "cursor-agent": "cursor"}


def which_agent(asked: str | None, shell: str | None, environ=None) -> str:
    """The agent to connect: the one this shell belongs to, else the one named. Never one agent for another."""
    environ = os.environ if environ is None else environ
    here = shell if shell not in (None, "unnamed harness", "unknown") else next(
        (agent for key, agent in SHELL_ENV if (environ.get(key) or "").strip()), None)
    word = (asked or "").strip().lower()
    named = ALIASES.get(word, word) or None
    if here and named and here != named:
        raise Refusal("person_only", f"This shell belongs to {here}, and an agent connects only itself. The person "
                                     f"connects {named} from the app's Agents page, or with `cicada setup` in their own "
                                     "terminal. Nothing was changed.")
    if not here and named in MARKED:
        raise Refusal("person_only", f"This is not {named}'s shell, and an agent connects only itself. The person "
                                     f"connects {named} from the app's Agents page, or with `cicada setup` in their own "
                                     "terminal. Nothing was changed.")
    if not (here or named):
        raise Refusal("invalid_arguments", "This shell does not say which agent it belongs to. Name yourself: `cicada "
                                           "connect --agent <name>`, for example claude-code, codex, cursor, "
                                           "gemini-cli, antigravity, opencode, or other. Nothing was changed.")
    return here or named


def _row(call: Callable, agent: str) -> dict | None:
    rows = (call("GET", "/agents/wiring") or {}).get("agents") or []
    return next((r for r in rows if r.get("id") == agent), None)


def _steps(row: dict, setup: dict | None) -> list[dict]:
    """``{display, argv, touches}`` for everything this agent's own connection still lacks."""
    steps = [*(row.get("connect") or []), *(row.get("flushOn") or [])]
    if not steps and setup and setup.get("kind") == "prompt" and setup.get("argv") and not _on(row):
        # Gemini CLI: its row offers nothing (R-IA15); the prompt it is handed carries the commands.
        steps = [{"display": d, "argv": a} for d, a in zip(setup.get("display") or [], setup["argv"])]
    return steps


def _on(row: dict) -> bool:
    return row.get("recall") == "on" and row.get("autosave") in ("on", "n/a")


def left_for_person(agent: str, *, engines: list[dict] | None, system: str, linger: bool | None) -> list[str]:
    """What only the person can do, in the order to do it. No engine is named as Cicada's choice."""
    left = []
    if agent == "codex":
        left.append("Start a new Codex session, and when it asks about Cicada's hooks, choose to trust them. Until "
                    "then conversations are not saved.")
    else:
        left.append("Start a new session with this agent, so it can see the memory.")
    if engines is not None and not any(e.get("connected") for e in engines):
        left.append("Choose what reads your conversations into memory: a plan you already have, by signing in to it "
                    "on this computer, or an API key. Until then everything is saved and nothing is sorted.")
    if system == "Darwin":
        left.append("Open Cicada and finish its welcome: your other agents, and what it may read on this Mac.")
    else:
        if linger is False:
            left.append("To keep Cicada running after you log out, run this yourself: sudo loginctl enable-linger "
                        f"{_user()}")
        left.append("Optional: the app, on a Mac, can use this memory. Get it at https://cicada.rorosaga.com, then "
                    "run `cicada device pair` here.")
    return left


def _user() -> str:
    import getpass

    return getpass.getuser()


def _linger() -> bool | None:
    try:
        done = subprocess.run(["loginctl", "show-user", _user(), "--property=Linger", "--value"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
                              check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return {"yes": True, "no": False}.get(done.stdout.strip())


def record_setup(agent: str, health: dict, home: Path, now: datetime | None = None) -> bool:
    """Say which agent set this memory up: once, and only while the memory is new (no page but its owner's, nothing
    saved). A memory the person already had was not made by the agent that connects to it today."""
    from api.services import private_store

    target = home / SETUP_FILE
    pages, saved = health.get("entityCount"), health.get("episodeCount")
    if target.exists() or not isinstance(pages, int) or pages > 1 or saved != 0:
        return False
    at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        private_store.write_text(target, json.dumps({"made_by": agent, "at": at}) + "\n")
    except OSError:
        return False   # the connection stands without the note
    return True


def run_connect(*, call: Callable, agent: str, home: Path, yes: bool = False, run: Callable | None = None,
                system: str | None = None, linger: Callable = _linger) -> Result:
    import platform

    run = run or _run_argv
    system = system or platform.system()
    health = call("GET", "/healthz")
    row = _row(call, agent)
    try:
        setup = call("GET", f"/agents/setup?harness={agent if row else 'other'}")
    except Refusal:
        setup = None
    ran: list[str] = []
    if row is not None and not row.get("installed"):
        return Result(text=f"Cicada can't find {agent} on this computer, so nothing was connected. If it was installed "
                           "just now, open a new terminal and run this again.",
                      data={"agent": agent, "connected": False, "ran": ran}, code="not_found")
    steps = _steps(row, setup) if row else []
    touches = sorted({path for step in steps for path in step.get("touches") or []})
    for step in steps:
        if not step.get("argv") or osproc.join(list(step["argv"])) != step.get("display"):
            return _stopped(agent, ran, "The command shown is not the one that would run, so nothing was run: "
                                        f"{step.get('display')}")
    if steps and not yes:
        return Result(text="\n".join([
            f"Nothing has changed yet. To connect {agent}, and no other agent, these would run:", "",
            *(f"  $ {step['display']}" for step in steps), "",
            f"They give {agent} the memory tools and save its own conversations to the memory on this computer."
            + (f" They change only {', '.join(touches)}." if touches else ""),
            "Show the person this and ask. On their yes: `cicada connect --yes`."]),
            data={"agent": agent, "connected": False, "ran": ran, "would_run": [s["display"] for s in steps],
                  "touches": touches})
    for step in steps:
        code = run(list(step["argv"]))
        if code != 0:
            return _stopped(agent, ran, f"This exited {code}, and nothing after it was run: {step['display']}")
        ran.append(step["display"])
    after = (_row(call, agent) if ran else row) or {}
    connected = _on(after)
    #: The agent's own part: settings only it can write.
    alone = (setup or {}).get("kind") != "prompt" or not (setup or {}).get("argv")   # else its commands were run above
    yours = (setup or {}).get("prompt") if alone and after.get("recall") != "on" else None
    record_setup(agent, health, home)
    try:
        engines = (call("GET", "/connections") or {}).get("connections")
    except Refusal:
        engines = None
    left = left_for_person(agent, engines=engines, system=system, linger=linger() if system == "Linux" else None)
    lines = []
    if connected:
        lines.append(f"{agent} is connected to Cicada." if ran else f"{agent} was already connected to Cicada.")
    elif yours:
        lines += ["One step is yours, because only you can change your own settings:", "", yours, ""]
    else:
        lines.append(f"{agent} is not fully connected: {after.get('detail') or 'Cicada could not confirm it'}")
    if ran:
        lines += ["", "What was done:", *(f"  $ {shown}" for shown in ran)]
        lines += [f"Files changed: {', '.join(touches)}"] if touches else []
    lines += ["", "Left for the person. Tell them this:", *(f"{i}. {line}" for i, line in enumerate(left, 1))]
    return Result(text="\n".join(lines).strip(),
                  data={"agent": agent, "connected": connected, "ran": ran, "touches": touches if ran else [],
                        "yours": yours, "left": left, "memory": health.get("memoryPath")})


def _stopped(agent: str, ran: list[str], why: str) -> Result:
    done = "".join(f"\n  $ {shown}" for shown in ran)
    return Result(text=f"{agent} is not connected. {why}" + (f"\nThis had already run:{done}" if ran else ""),
                  data={"agent": agent, "connected": False, "ran": ran},
                  code="refused")


def _run_argv(argv: list[str]) -> int:
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=STEP_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"  {exc}", file=sys.stderr)
        return 127
    if done.returncode != 0:
        print((done.stderr or done.stdout or "").strip()[-600:], file=sys.stderr)
    return done.returncode

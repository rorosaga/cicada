"""Let agents use your computer, let agents use your browser (G92, owner 2026-12-05): the person's two choices.

The owner, 5 Dec: "macos and browser harness should be part of the onboarding, with all the permissioning and
everything", framed "as a way to allow the agents to computer use or browser use". So two plain choices, both **off
until the person turns them on**:

- ``computer``: the macOS harness (``macos-harness``), which needs Accessibility, Screen Recording and Automation.
- ``browser``: the browser harness (``browser-harness``), on one of two profiles (owner ruling 2026-12-05): a separate
  profile kept for agents (``separate``, the default, more secure: the ROR-162 agent browser) or full access to the
  person's own Chrome profile (``own``). The profile *is* the agent browser's ``for_agents`` switch
  (``agent_browser``): one switch, never a second copy of it.

**What a choice is.** On means the harness's skill is in the person's agents, so they know they may use it; off means
it is taken out (``skill_store.remove``: set aside, never deleted) and Cicada's own agent stops its signed-in reads
(``harness_browse.connected_sites`` asks :func:`browser_allowed`). The person's click is recorded in
``~/.cicada/agent-harness.json``; with no click recorded the choice reads as what is true on this Mac: on when the
harness's skill is already in an agent (someone installed it, so nothing they use stops), off otherwise.

**One place for the repository.** Each harness's card (its GitHub repository, the reviewed tag and commit) is the
catalog's entry (``api/data/recommended_skills.json``, the Skills page's own), and what is installed is the
inventory's view of the uv tool (``skill_inventory``); onboarding and Settings > Agents draw the same card.

The macOS permissions themselves are the app's: only the app can check them, and only on the person's click does it
ask (``MacPermissionAsker``).
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
from pathlib import Path

from api.services import agent_browser, skill_actions, skill_folders, skill_inventory, skill_tools
from api.services.auth import cicada_home

#: The two choices and the catalog entry each one is.
KINDS = {"computer": "macos-harness", "browser": "browser-harness"}
PROFILES = ("separate", "own")
FILE_NAME = "agent-harness.json"


def _path() -> Path:
    return cicada_home() / FILE_NAME


def _stored() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if k in KINDS and isinstance(v, bool)} if isinstance(data, dict) else {}


def _store(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".agent-harness.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _check(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"No choice named {kind!r}: {', '.join(KINDS)}.")
    return KINDS[kind]


def _copies(name: str, base: Path | None = None) -> list:
    return [c for c in skill_folders.scan(base) if c.name == name]


def placed(kind: str, base: Path | None = None) -> bool:
    """Is this harness's skill in any agent's folder (or the shared one) on this Mac?"""
    return bool(_copies(_check(kind), base))


def is_on(kind: str, base: Path | None = None) -> bool:
    """The person's choice; with none recorded, what is true here (the skill is in an agent)."""
    _check(kind)
    stored = _stored()
    return stored[kind] if kind in stored else placed(kind, base)


def browser_allowed() -> bool:
    """May Cicada's own agent read with the person's browser? Only while *Let agents use your browser* is on. Anything
    unreadable counts as off."""
    try:
        return is_on("browser")
    except Exception:  # noqa: BLE001 - an unreadable choice is never "on"
        return False


def profile() -> str:
    """``separate`` (the agent browser, the default) or ``own`` (the person's own Chrome)."""
    return "separate" if agent_browser.for_agents() else "own"


def set_profile(value: str) -> None:
    if value not in PROFILES:
        raise ValueError(f"No browser profile named {value!r}: {', '.join(PROFILES)}.")
    agent_browser.set_for_agents(value == "separate")


def entry(kind: str) -> dict:
    return skill_actions.catalog_entry(_check(kind))


async def card(kind: str, base: Path | None = None) -> dict:
    """The harness's card: its repository, one plain line, the reviewed tag and commit, and what is installed."""
    item = await asyncio.to_thread(entry, kind)   # the catalogue file: off the loop
    pin = item.get("pin") or {}
    repo = str(pin.get("repo") or "")
    sha = str(pin.get("sha") or "")
    tool = skill_tools.Tool.from_entry(item)
    installed = None
    if tool is not None:
        view = await skill_inventory._tool_view(item, [], {}, await skill_tools.tool_versions(),  # noqa: SLF001
                                                base or skill_folders.home())
        if view and view.get("installed"):
            installed = {"version": view.get("version"), "from": view.get("from")}
    return {"id": item["id"], "name": repo.split("/", 1)[-1] or item["id"], "repo": repo,
            "url": str(item.get("sourceUrl") or (f"https://github.com/{repo}" if repo else "")),
            "line": str(item.get("summary") or ""), "reviewed": {"ref": pin.get("ref"), "commit": sha[:7] or None},
            "installed": installed}


async def status(base: Path | None = None) -> dict:
    out = {}
    # Each choice, placement and profile is a small file read: in a worker thread, as the app polls this (event_loop).
    for kind in KINDS:
        on, skill_placed = await asyncio.to_thread(lambda kind=kind: (is_on(kind, base), placed(kind, base)))
        out[kind] = {"on": on, "skillPlaced": skill_placed, "card": await card(kind, base)}
    out["browser"]["profile"] = await asyncio.to_thread(profile)
    return out


async def _install(kind: str, base: Path | None) -> dict | None:
    """The harness installed at the reviewed pin when it is missing; when it is already here (any version the person
    chose), it is kept as it is and only its skill text goes into the agents."""
    from api.services import skill_store

    item = entry(kind)
    tool = skill_tools.Tool.from_entry(item)
    agents = skill_actions.default_agents(base)
    if tool is None or not skill_tools.WHICH(tool.command):
        return await skill_actions.install_suggested(item["id"], agents, base=base)
    text = await skill_tools.skill_text(tool)
    if not text:
        raise skill_store.StoreError(f"{tool.command} is installed but printed no skill text.")
    version = ((await skill_tools.tool_versions()) or {}).get(tool.package)
    name = str((item.get("detect") or {}).get("skillDirs", [item["id"]])[0])
    written = skill_store.write_tool_text(name, text, tool.command, version, (item.get("pin") or {}).get("repo", ""),
                                          agents, catalog_id=item["id"], base=base)
    return {"name": name, "agents": written, "version": version}


def set_choice(kind: str, on: bool, base: Path | None = None) -> dict:
    """The person's click. On: recorded, and the harness's skill goes into every agent here (a job: uv installs the
    reviewed version first when it is missing). Off: recorded, and the skill is taken out of every agent (set aside,
    restorable). Returns ``{"job": …}`` when an install started."""
    from api.services import skill_jobs, skill_store

    name = _check(kind)
    _store({**_stored(), kind: bool(on)})
    if not on:
        if placed(kind, base):
            skill_store.remove(name, base=base)
        return {"job": None}
    if placed(kind, base):
        return {"job": None}
    return {"job": skill_jobs.start("install", name, lambda job: _install(kind, base))}


# --------------------------------------------------------------------------- `cicada skill setup`


def _skill_text(tool: skill_tools.Tool) -> str | None:
    """What the installed harness prints as its skill; synchronous, for the command line."""
    try:
        done = subprocess.run([tool.command, *tool.skill_args], capture_output=True, text=True, encoding="utf-8", timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 and done.stdout.strip() else None


def sync_skills(*, agents: list[str] | None = None, dry_run: bool = False, base: Path | None = None) -> dict:
    """``cicada skill setup``'s second half: for each choice that is on and whose harness is installed, put its skill
    into the agents here that lack it. A choice that is off, or a harness not installed, is only reported (turning it
    on is the person's click in the app, which also installs it). Nothing is ever taken out here."""
    from api.services import skill_store

    present = skill_folders.present(base)
    wanted = [a for a in present if agents is None or a.id in agents]
    rows = []
    for kind, name in KINDS.items():
        row = {"kind": kind, "name": name, "on": is_on(kind, base), "write": [], "installed": False}
        tool = skill_tools.Tool.from_entry(entry(kind))
        row["installed"] = bool(tool and skill_tools.WHICH(tool.command))
        if row["on"] and row["installed"]:
            states = skill_folders.agent_states(_copies(name, base), wanted)
            row["write"] = [s.agent.id for s in states if s.state == "off"]
            if row["write"] and not dry_run:
                text = _skill_text(tool)
                if text:
                    item = entry(kind)
                    skill_store.write_tool_text(name, text, tool.command, None, (item.get("pin") or {}).get("repo", ""),
                                                row["write"], catalog_id=item["id"], base=base)
                else:
                    row["write"] = []
                    row["error"] = f"{tool.command} printed no skill text."
        rows.append(row)
    return {"rows": rows, "dry_run": dry_run}


def sync_lines(report: dict) -> list[str]:
    will = report.get("dry_run")
    lines = []
    for row in report["rows"]:
        label = {"computer": "Let agents use your computer", "browser": "Let agents use your browser"}[row["kind"]]
        if not row["on"]:
            lines.append(f"{row['name']}: off ({label} in Cicada's Settings, Agents).")
        elif not row["installed"]:
            lines.append(f"{row['name']}: on, not installed yet (turn it on again in Cicada's Settings, Agents).")
        elif row.get("error"):
            lines.append(f"{row['name']}: {row['error']}")
        elif row["write"]:
            lines.append(f"{row['name']}: {'would put' if will else 'put'} its skill in {', '.join(row['write'])}.")
        else:
            lines.append(f"{row['name']}: in every agent.")
    return lines


__all__ = ["KINDS", "PROFILES", "browser_allowed", "card", "is_on", "placed", "profile", "set_choice", "set_profile",
           "status", "sync_lines", "sync_skills"]

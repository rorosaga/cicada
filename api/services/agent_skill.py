"""`cicada skill`: Cicada's agent skill, generated from the code, and its place in every agent (G76, 2026-12-05).

The owner (2026-12-05), after Rex's `rex skill`: an agent skill for Cicada's command line, kept by Cicada itself. So:

- **The text is generated** (:func:`guide`). ``SKILL.md`` at the repo root is the template: its prose is written by
  hand, and three marked blocks are rewritten from the code on every read: the contract (``handshake.contract()``,
  the words every MCP client receives on connect), every MCP tool with what it takes and its command-line twin, and
  the command-line section (both from ``cli_map``, which ``test_cli_map`` holds to the stdio tool schema). What
  `cicada skill show` prints and what `setup` writes is that text, so updating Cicada updates the skill, and a
  stale committed copy can never reach an agent. CI keeps the committed ``SKILL.md`` and the plugin's copy equal to
  it (``test_agent_skill``), so a change to a tool or a command that forgets the skill fails (R12).
- **One copy per folder** (:func:`plan`). Every agent on this machine (``skill_folders.AGENTS``, the one list) gets
  the skill in a folder it reads: one it already reads Cicada's copy from, else the shared ``~/.agents/skills``
  when it reads that, else its own. A folder several agents read is written once. With no agent found, the shared
  folder alone, which most agents read. ``CLAUDE_CONFIG_DIR`` and ``CODEX_HOME`` move those two agents' folders
  as they move the agents.
- **Claude Code's door is the plugin** (owner 2026-10-19, install.sh's rule): when the Cicada plugin is on it
  carries the skill, so no copy is written beside it and a copy Cicada wrote earlier is taken out: never both, and
  never neither (with the plugin off, the copy goes into Claude Code's own folder).
- **What Cicada did not write is a conflict**: a skill named ``cicada`` with no Cicada marker is left alone and
  reported, unless ``--force``; even then it is set aside, never deleted (``skill_store``). A copy ``install.sh
  --skill`` made before markers existed carries the generated block and is Cicada's own.
- **Hooks are read, never written here.** A hook runs on every turn and captures; turning it on stays the
  Agents page's Connect, `cicada setup` and install.sh (each its own consent), and recall its own switch (R-H11).
  `status` says, per agent, whether Cicada's capture hook is on, and `setup` says where to turn it on.
- **Every write is ``skill_store``'s** (the one writer, its lock and its set-aside). ``setup`` and ``remove`` act
  for the person (``cli_map`` ``person``): an agent's shell is refused. :func:`refresh` is the update path: the
  backend calls it at start, so every app update rewrites the copies Cicada wrote, and only those, when their text
  is older than this version's. It never adds a copy.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from api.services import cli_map, skill_folders

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "SKILL.md"
PLUGIN_COPY = REPO_ROOT / "plugins" / "cicada" / "skills" / "cicada" / "SKILL.md"
NAME = "cicada"
SOURCE = {"origin": "cicada", "source": "SKILL.md"}

CONTRACT_BEGIN = "<!-- cicada-contract:begin (generated from api/services/handshake.py: edit the contract there) -->"
CONTRACT_END = "<!-- cicada-contract:end -->"
TOOLS_BEGIN = "<!-- cicada-tools:begin (generated from api/services/cli_map.py: edit the table, not this block) -->"
TOOLS_END = "<!-- cicada-tools:end -->"

#: Skill states, as `status` says them.
CURRENT, OUTDATED, MISSING, CONFLICT, PLUGIN, DUPLICATE = (
    "current", "outdated", "missing", "conflict", "plugin", "duplicate")
#: Hook states: Cicada's capture hook in the agent's settings.
HOOK_UNSUPPORTED = "unsupported"


# --------------------------------------------------------------------------- the text


def _contract_block() -> str:
    from api.services import handshake

    body = handshake.contract().split("\n", 1)[1]        # drop its own "## Contract" heading
    return body.rstrip("\n") + "\n"


def _takes(row: cli_map.Row) -> str:
    required = [f"`{a.prop}`" for a in row.args if a.positional]
    optional = [f"`{a.prop}?`" for a in row.args if not a.positional]
    return ", ".join(required + optional) or "nothing"


def _twin(row: cli_map.Row) -> str:
    if row.mcp_only:
        return "MCP only"
    if not row.exposed:
        return "not yet"
    return f"`cicada {row.name}`"


def tools_block() -> str:
    """Every MCP tool, what it takes (``?`` marks optional) and the command that does the same, from ``cli_map``."""
    rows = [r for r in cli_map.rows() if r.tool]
    lines = ["Every tool, what it takes (`?` marks an optional argument) and the command that does the same from a",
             "shell. The tool's own description says the rest; a tool your connection does not hold is not offered.",
             "", "| Tool | Takes | From a shell |", "|---|---|---|"]
    lines += [f"| `{r.tool}` | {_takes(r)} | {_twin(r)} |" for r in rows]
    return "\n".join(lines) + "\n"


def _fill(text: str, begin: str, end: str, body: str) -> str:
    start = text.index(begin) + len(begin) + 1
    stop = text.index(end)
    return text[:start] + body + text[stop:]


def render(template: str) -> str:
    """``template`` with its three generated blocks rewritten from the code."""
    text = _fill(template, CONTRACT_BEGIN, CONTRACT_END, _contract_block())
    text = _fill(text, TOOLS_BEGIN, TOOLS_END, tools_block())
    return _fill(text, cli_map.SKILL_BEGIN, cli_map.SKILL_END, cli_map.skill_block())


def guide() -> str:
    """The skill Cicada gives agents: what `cicada skill show` prints and `setup` writes."""
    return render(TEMPLATE.read_text(encoding="utf-8"))


def write_committed() -> list[Path]:
    """Rewrite the committed SKILL.md and the plugin's copy from the code (a developer's step; CI checks it)."""
    changed = [TEMPLATE] if cli_map.write_skill_block(TEMPLATE) else []
    text = TEMPLATE.read_bytes()
    if not PLUGIN_COPY.is_file() or PLUGIN_COPY.read_bytes() != text:
        shutil.copyfile(TEMPLATE, PLUGIN_COPY)
        changed.append(PLUGIN_COPY)
    return changed


# --------------------------------------------------------------------------- where it goes


@dataclass
class Place:
    """One folder a skill named ``cicada`` may sit in."""

    folder: Path                      # the skills folder (…/skills)
    kind: str = MISSING               # missing | ours | legacy | foreign
    text: str = ""

    @property
    def path(self) -> Path:
        return self.folder / NAME

    @property
    def mine(self) -> bool:
        return self.kind in ("ours", "legacy")


@dataclass
class Row:
    id: str
    label: str
    found: bool
    skill: str = MISSING
    path: Path | None = None          # where its copy is (or would go)
    hooks: str = HOOK_UNSUPPORTED
    hooks_path: Path | None = None
    reads: list[Path] = field(default_factory=list)


def _env(environ) -> dict:
    return dict(os.environ if environ is None else environ)


def _redirect(rel: str, base: Path, environ: dict) -> Path:
    """A HOME-relative folder, moved by ``CLAUDE_CONFIG_DIR`` / ``CODEX_HOME`` as those agents move."""
    for prefix, var in ((".claude", "CLAUDE_CONFIG_DIR"), (".codex", "CODEX_HOME")):
        value = (environ.get(var) or "").strip()
        if value and (rel == prefix or rel.startswith(prefix + "/")):
            return Path(os.path.expanduser(value)) / rel[len(prefix):].lstrip("/")
    return base / rel


def _place(folder: Path) -> Place:
    place = Place(folder)
    target = place.path
    if not (target.exists() or target.is_symlink()):
        return place
    copy = skill_folders.read_copy("", target) if not target.is_symlink() else None
    if copy is None:
        place.kind = "foreign"
        return place
    place.text = copy.text
    if copy.marker and copy.marker.get("origin") == "cicada":
        place.kind = "ours"
    elif copy.marker is None and cli_map.SKILL_BEGIN in copy.text:
        place.kind = "legacy"         # install.sh --skill, before markers
    else:
        place.kind = "foreign"
    return place


def _claude_plugin(environ: dict, base: Path) -> bool:
    from api.hooks import registry as hook_registry
    from api.services import runtime_layout

    try:
        return hook_registry.plugin_state(_redirect(".claude/settings.json", base, environ),
                                          runtime_layout.cicada_home())[0] == "on"
    except Exception:  # noqa: BLE001 - an unreadable settings file is no plugin
        return False


def _hooks(agent_id: str, base: Path, environ: dict, plugin: bool) -> tuple[str, Path | None]:
    """Whether Cicada's capture hook is in the agent's settings: ``on`` | ``off`` | ``stale`` | ``invalid`` |
    ``plugin`` | ``unsupported``. Read-only, the same reads the Agents page makes."""
    from api.hooks import registry as hook_registry
    from api.services import agent_wiring, cursor_integration

    python, repo = agent_wiring.venv_python(), agent_wiring.REPO_ROOT
    if agent_id == "claude-code" and plugin:
        return PLUGIN, None
    settings = {"claude-code": ".claude/settings.json", "codex": ".codex/hooks.json",
                "gemini-cli": agent_wiring.GEMINI_SETTINGS, "cursor": cursor_integration.SETTINGS}.get(agent_id)
    if settings is None:
        return HOOK_UNSUPPORTED, None
    path = _redirect(settings, base, environ)
    words = {"present": "on", "absent": "off", "stale": "stale", "invalid": "invalid"}
    try:
        if agent_id == "cursor":
            from api.hooks import cursor_registry

            return words[cursor_registry.status(path, command=cursor_integration.command(python, repo),
                                                hook="capture")], path
        hook_registry.load(path)
        event = agent_wiring.GEMINI_CAPTURE_EVENT if agent_id == "gemini-cli" else "Stop"
        return words[hook_registry.status(path, event=event,
                                          command=agent_wiring.hook_command(python, repo, agent_id))], path
    except Exception:  # noqa: BLE001 - a file that does not parse is reported, never touched
        return "invalid", path


@dataclass
class Plan:
    rows: list[Row]
    places: dict[Path, Place]
    write: list[Path]                 # skill folders to write Cicada's copy into (each once)
    take_out: list[Path]              # Cicada's copies to take out (a plugin carries it)
    conflicts: list[Path]
    text: str


def plan(*, agents: list[str] | None = None, force: bool = False, base: Path | None = None,
         environ=None) -> Plan:
    """What `status` shows and `setup` does, computed without writing anything."""
    environ = _env(environ)
    base = base or skill_folders.home()
    text = guide()
    known = {a.id for a in skill_folders.AGENTS}
    unknown = [a for a in (agents or []) if a not in known]
    if unknown:
        raise ValueError(f"Cicada doesn't know an agent called {unknown[0]} (it knows {', '.join(sorted(known))}).")
    places: dict[Path, Place] = {}

    def at(rel: str) -> Place:
        folder = _redirect(rel, base, environ)
        if folder not in places:
            places[folder] = _place(folder)
        return places[folder]

    plugin = _claude_plugin(environ, base)
    rows: list[Row] = []
    write: list[Path] = []
    take_out: list[Path] = []
    conflicts: list[Path] = []
    chosen = set(agents or known)
    for agent in skill_folders.AGENTS:
        home = _redirect(agent.home, base, environ)
        row = Row(agent.id, agent.label, home.is_dir())
        reads = [at(rel) for rel in (agent.own, *agent.reads)]
        row.reads = [p.folder for p in reads]
        rows.append(row)
        if not row.found:
            continue
        row.hooks, row.hooks_path = _hooks(agent.id, base, environ, plugin)
        if agent.id == "claude-code" and plugin:
            own = reads[0]
            row.skill = DUPLICATE if own.mine else PLUGIN
            row.path = own.path if own.mine else None
            if own.mine and agent.id in chosen:
                take_out.append(own.folder)
            continue
        mine = next((p for p in reads if p.mine), None)
        foreign = next((p for p in reads if p.kind == "foreign"), None)
        if mine is not None:
            row.skill, row.path = (CURRENT if mine.text == text and mine.kind == "ours" else OUTDATED), mine.path
            target = mine
        elif foreign is not None:
            row.skill, row.path = CONFLICT, foreign.path
            target = foreign if force else None
            if not force and agent.id in chosen and foreign.folder not in conflicts:
                conflicts.append(foreign.folder)
        else:
            shared = next((p for p in reads if p.folder == _redirect(skill_folders.SHARED, base, environ)), None)
            target = shared or reads[0]
            # A folder another agent here already gets this run covers this one too.
            target = next((p for p in reads if p.folder in write), target)
            row.skill, row.path = MISSING, target.path
        if target is not None and agent.id in chosen and row.skill != CURRENT and target.folder not in write:
            write.append(target.folder)
    if not any(r.found for r in rows) and not agents:
        shared = at(skill_folders.SHARED)
        if shared.kind == "foreign" and not force:
            conflicts.append(shared.folder)
        elif not (shared.kind == "ours" and shared.text == text):
            write.append(shared.folder)
    return Plan(rows, places, write, take_out, conflicts, text)


def setup(*, agents: list[str] | None = None, force: bool = False, dry_run: bool = False,
          base: Path | None = None, environ=None) -> dict:
    """Put Cicada's skill where :func:`plan` says, through ``skill_store``. Idempotent: a second run changes nothing."""
    from api.services import skill_store

    p = plan(agents=agents, force=force, base=base, environ=environ)
    if not dry_run:
        files = {skill_folders.SKILL_FILE: p.text.encode("utf-8")}
        skill_store.place_own(NAME, files, SOURCE, p.write)
        skill_store.take_out_own(NAME, p.take_out)
        p = _after(p, plan(agents=agents, force=force, base=base, environ=environ))
    report = _report(p, dry_run=dry_run, verb="setup")
    # G92 (2026-12-05): the harness skills of the choices that are on (*Let agents use your computer / browser*) go
    # into the same agents; a choice that is off is only reported.
    from api.services import agent_harness

    harness = agent_harness.sync_skills(agents=agents, dry_run=dry_run, base=base)
    report["data"]["harness"] = harness["rows"]
    report["text"] = "\n".join([report["text"], *agent_harness.sync_lines(harness)])
    return report


def _after(done: Plan, now: Plan) -> Plan:
    """The agents as they are now, with what was just done."""
    now.write, now.take_out, now.conflicts = done.write, done.take_out, done.conflicts
    return now


def remove(*, agents: list[str] | None = None, dry_run: bool = False, base: Path | None = None,
           environ=None) -> dict:
    """Take out the copies Cicada put in. A folder another agent on this machine still reads from is kept when that
    agent is not named. What Cicada did not write, and the Claude Code plugin, are never touched."""
    from api.services import skill_store

    p = plan(agents=agents, base=base, environ=environ)
    chosen = set(agents or [r.id for r in p.rows])
    found = [r for r in p.rows if r.found]
    gone = []
    for folder, place in p.places.items():
        if not place.mine:
            continue
        readers = [r for r in found if folder in r.reads]
        if all(r.id in chosen for r in readers):
            gone.append(folder)
    p.write, p.take_out, p.conflicts = [], gone, []
    if not dry_run:
        skill_store.take_out_own(NAME, gone)
        p = _after(p, plan(agents=agents, base=base, environ=environ))
    return _report(p, dry_run=dry_run, verb="remove")


def refresh(*, base: Path | None = None) -> list[Path]:
    """The update path (the backend at start): rewrite every copy Cicada wrote whose text is older than this
    version's. Never adds a copy, never touches a copy Cicada did not write, never the plugin."""
    from api.services import skill_store

    base = base or skill_folders.home()
    text = guide()
    stale = []
    for rel in dict.fromkeys([a.own for a in skill_folders.AGENTS] + [skill_folders.SHARED]):
        place = _place(base / rel)
        if place.kind == "ours" and place.text != text:
            stale.append(place.folder)
    if stale:
        skill_store.place_own(NAME, {skill_folders.SKILL_FILE: text.encode("utf-8")}, SOURCE, stale)
    return stale


def refresh_at_start() -> None:
    """:func:`refresh` for the backend's start: logged, never raised."""
    from loguru import logger

    try:
        stale = refresh()
    except Exception as exc:  # noqa: BLE001 - a folder it may not write is left as it was; the start goes on
        logger.warning(f"agent_skill: refresh skipped ({type(exc).__name__})")
        return
    if stale:
        logger.info(f"agent_skill: refreshed Cicada's skill in {len(stale)} folder(s)")


# --------------------------------------------------------------------------- words


def _tilde(path: Path | None, base: Path) -> str:
    if path is None:
        return ""
    try:
        return "~/" + path.relative_to(base).as_posix()
    except ValueError:
        return str(path)


_SKILL_WORDS = {CURRENT: "current", OUTDATED: "outdated", MISSING: "missing", CONFLICT: "conflict",
                PLUGIN: "plugin", DUPLICATE: "duplicate"}


def _report(p: Plan, *, dry_run: bool, verb: str) -> dict:
    base = skill_folders.home()
    data = {
        "agents": [{"id": r.id, "label": r.label, "found": r.found,
                    **({"skill": {"state": r.skill, "path": str(r.path) if r.path else None},
                        "hooks": {"state": r.hooks, "path": str(r.hooks_path) if r.hooks_path else None}}
                       if r.found else {})} for r in p.rows],
        "write": [str(f / NAME) for f in p.write],
        "remove": [str(f / NAME) for f in p.take_out],
        "conflicts": [str(f / NAME) for f in p.conflicts],
        "dry_run": dry_run,
    }
    lines: list[str] = []
    for r in p.rows:
        if not r.found:
            continue
        lines.append(f"{r.label}")
        skill = {PLUGIN: "the Cicada plugin carries it", DUPLICATE: "the Cicada plugin carries it; a second copy at "
                 + _tilde(r.path, base)}.get(r.skill, _tilde(r.path, base))
        lines.append(f"  skill  {_SKILL_WORDS[r.skill]:<11}{skill}")
        hooks = "Cicada plugin" if r.hooks == PLUGIN else _tilde(r.hooks_path, base)
        lines.append(f"  hooks  {r.hooks:<11}{hooks}".rstrip())
    absent = [r.label for r in p.rows if not r.found]
    if absent:
        lines.append(f"Not on this machine: {', '.join(absent)}.")
    will = "Would" if dry_run else ""
    if verb == "status":
        return {"data": data, "text": "\n".join(lines)}
    for folder in p.write:
        lines.append(f"{will + ' write' if will else 'Wrote'} {_tilde(folder / NAME, base)}")
    for folder in p.take_out:
        lines.append(f"{will + ' take out' if will else 'Took out'} {_tilde(folder / NAME, base)}")
    for folder in p.conflicts:
        lines.append(f"Left alone: {_tilde(folder / NAME, base)} is a skill named cicada that Cicada did not "
                     "install (--force sets it aside and replaces it).")
    if verb == "setup":
        if not (p.write or p.take_out or p.conflicts):
            lines.append("Nothing to change.")
        off = [r.label for r in p.rows if r.found and r.hooks in ("off", "stale")]
        if off:
            lines.append(f"Cicada's hooks are off for {', '.join(off)}: turn them on in Cicada's Settings, Agents, "
                         "or with `cicada setup`.")
    elif verb == "remove" and not p.take_out:
        lines.append("Nothing to take out.")
    return {"data": data, "text": "\n".join(lines)}


def status(*, base: Path | None = None, environ=None) -> dict:
    return _report(plan(base=base, environ=environ), dry_run=False, verb="status")


__all__ = ["guide", "plan", "refresh", "refresh_at_start", "remove", "render", "setup", "status", "tools_block", "write_committed"]

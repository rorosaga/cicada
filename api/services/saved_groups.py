"""G260 S5 — the person's groups of saves: his categories, files in the bank, one writer (this module).

A **group** is a name he gave a set of saves ("Food", "Talks", "Flash lighting"). Every save from every source sits in
at most one; **Other** always exists, and a save no line places is *not in a group yet* (Sleep sorts later, S7).

**Stored as truth in the bank** (never an entity page, never a project, never derived):

- ``groups/groups.yaml`` — the groups: ``id`` (fixed at birth; a rename never moves it), ``name``, ``named_by``
  (``person`` once he made or renamed it: Sleep never renames it), ``made``, optional ``description``, ``technique`` (an
  ingredient's key: a group made from an ingredient points at its file in ``design/techniques/``), ``was`` (his older
  names), ``split_from``; and two tombstones, ``merged_into`` and ``deleted``, so a placement that names it still
  resolves.
- ``groups/placements.jsonl`` — append-only, never a line dropped. A **placement** line puts one save in one group:
  ``{"save", "group", "by": person|sleep|look, "at", "op"}``; an **op** line records each of his actions
  (``{"op", "action", "at", "before": {group id: its record or null}, "moved": {save: its state before or null}}``)
  so it can be undone; an **undo** puts back exactly what an op changed with ``by: undo`` lines and one ``undo`` op.

**His placements always win.** The ledger is read in order: a ``person`` line sets a save's group and pins it; a
``sleep`` or ``look`` line moves only a save no ``person`` line pinned; an ``undo`` line restores the state the op
found. Placements hold ids, never names, so a rename never re-sorts; a merged group's saves follow ``merged_into``; a
deleted group's saves are not in a group again (Sleep may sort them; nothing he placed is moved into another group).

**One vocabulary with the ingredients** (looks_mechanism's technique files, G196): :func:`resolve` is the one function a
name he types anywhere goes through, across both stores, with ``design_refs.technique_key`` normalisation and the
technique files' ``aliases``. No group sits under an ingredient's name: a group he makes with one points at it.

Nothing here calls a model. Writes run inside the bank's write admission (the routes) and commit their own two files
with the person as author; reads are memoised on the files' stamps.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

from api.services import design_refs, git_service, private_store

GROUPS_DIR = "groups"
GROUPS_FILE = "groups.yaml"
LEDGER_FILE = "placements.jsonl"
GROUPS_REL = f"{GROUPS_DIR}/{GROUPS_FILE}"
LEDGER_REL = f"{GROUPS_DIR}/{LEDGER_FILE}"

#: The group that always exists: chosen on purpose ("none of my groups"), never renamed, merged away or deleted.
OTHER = "other"
#: A filter value only: the saves no line places.
NONE = "none"
BYS = ("person", "sleep", "look")
NAME_MAX = 60
DESCRIPTION_MAX = 200
#: The most saves one move or split carries.
MOVE_MAX = 2000
ACTIONS = ("create", "rename", "merge", "split", "delete", "move", "undo", "sort")
TRIGGER = "user/companion_app"

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[str, object]] = {}


class GroupError(ValueError):
    """A request the store refuses: ``status`` is the route's answer (404 unknown, 409 a clash, 422 a bad value)."""

    def __init__(self, message: str, status: int = 422, *, existing: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.existing = existing


@dataclass
class Group:
    id: str
    name: str
    named_by: str = "person"
    made: str = ""
    description: str = ""
    technique: str | None = None
    was: list[str] = field(default_factory=list)
    split_from: str | None = None
    merged_into: str | None = None
    deleted: str | None = None

    @property
    def live(self) -> bool:
        return not self.merged_into and not self.deleted

    def record(self) -> dict:
        out: dict = {"id": self.id, "name": self.name, "named_by": self.named_by, "made": self.made}
        for key in ("description", "technique", "was", "split_from", "merged_into", "deleted"):
            value = getattr(self, key)
            if value:
                out[key] = value
        return out

    @classmethod
    def of(cls, raw: dict) -> "Group | None":
        if not isinstance(raw, dict) or not str(raw.get("id") or "").strip() or not str(raw.get("name") or "").strip():
            return None
        return cls(id=str(raw["id"]), name=_clean(raw["name"], NAME_MAX),
                   named_by=str(raw.get("named_by") or "person"), made=str(raw.get("made") or ""),
                   description=_clean(raw.get("description"), DESCRIPTION_MAX),
                   technique=(str(raw["technique"]) if raw.get("technique") else None),
                   was=[_clean(w, NAME_MAX) for w in raw.get("was") or [] if _clean(w, NAME_MAX)],
                   split_from=(str(raw["split_from"]) if raw.get("split_from") else None),
                   merged_into=(str(raw["merged_into"]) if raw.get("merged_into") else None),
                   deleted=(str(raw["deleted"]) if raw.get("deleted") else None))


def _clean(text, cap: int) -> str:
    return " ".join(str(text or "").split())[:cap]


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _dir(memory_path) -> Path:
    return Path(memory_path) / GROUPS_DIR


def _file_stamp(path: Path) -> str:
    try:
        st = path.stat()
    except OSError:
        return "-"
    return f"{st.st_size}:{st.st_mtime_ns}"


def stamp(memory_path) -> str:
    """Both files' size and mtime: the saves routes' ETags ride it, so a move or a rename revalidates every view."""
    folder = _dir(memory_path)
    return f"{_file_stamp(folder / GROUPS_FILE)}|{_file_stamp(folder / LEDGER_FILE)}"


# --------------------------------------------------------------------------- reading


def _read_groups(memory_path) -> list[Group]:
    path = _dir(memory_path) / GROUPS_FILE
    try:
        raw = yaml.safe_load(private_store.read_text(path)) or {}
    except FileNotFoundError:
        return []
    except (OSError, yaml.YAMLError):
        return []   # a hand-broken file names nothing; the next write puts it right from git's copy on revert
    out, seen = [], set()
    for item in raw.get("groups") or [] if isinstance(raw, dict) else []:
        g = Group.of(item)
        if g and g.id not in seen and g.id != OTHER:
            seen.add(g.id)
            out.append(g)
    return out


def _read_ledger(memory_path) -> list[dict]:
    path = _dir(memory_path) / LEDGER_FILE
    try:
        text = private_store.read_text(path)
    except FileNotFoundError:
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue   # a torn last line from a crash: the rest stands
        if isinstance(row, dict):
            out.append(row)
    return out


def _memo(memory_path, name: str, build):
    key = f"{os.path.realpath(os.fspath(memory_path))}|{name}"
    st = stamp(memory_path)
    held = _CACHE.get(key)
    if held and held[0] == st:
        return held[1]
    value = build()
    _CACHE[key] = (st, value)
    return value


def all_groups(memory_path) -> list[Group]:
    """Every group ever made, tombstones included, in the order he made them."""
    return _memo(memory_path, "groups", lambda: _read_groups(memory_path))


def live_groups(memory_path) -> list[Group]:
    return [g for g in all_groups(memory_path) if g.live]


def _states(ledger: list[dict]) -> dict[str, dict]:
    """Each save's state after the whole ledger: ``{"group", "by"}``; a person line pins, an undo line restores."""
    state: dict[str, dict | None] = {}
    for row in ledger:
        save = row.get("save")
        if not isinstance(save, str) or not save:
            continue
        by = row.get("by")
        if by == "undo":
            restore = row.get("restore")
            state[save] = dict(restore) if isinstance(restore, dict) and restore.get("group") else None
        elif by == "person":
            state[save] = {"group": row.get("group"), "by": "person"} if row.get("group") else None
        elif by in ("sleep", "look"):
            now = state.get(save)
            if now is None or now.get("by") != "person":
                state[save] = {"group": row.get("group"), "by": by} if row.get("group") else None
    return {k: v for k, v in state.items() if v}


def _resolver(groups: list[Group]):
    by_id = {g.id: g for g in groups}

    def resolve_id(gid: str | None) -> str | None:
        seen = set()
        while gid and gid not in seen:
            seen.add(gid)
            if gid == OTHER:
                return OTHER
            g = by_id.get(gid)
            if g is None or g.deleted:
                return None
            if not g.merged_into:
                return g.id
            gid = g.merged_into
        return None

    return resolve_id


def placements(memory_path) -> dict[str, dict]:
    """Every placed save: ``{save id: {"group": a live group id or "other", "by": person|sleep|look}}``. A save in a
    deleted group, or never placed, is absent: not in a group yet."""
    def build() -> dict[str, dict]:
        resolve_id = _resolver(all_groups(memory_path))
        out = {}
        for save, st in _states(_read_ledger(memory_path)).items():
            gid = resolve_id(st.get("group"))
            if gid:
                out[save] = {"group": gid, "by": st.get("by")}
        return out

    return _memo(memory_path, "placements", build)


def group_of(memory_path, save_id: str) -> str | None:
    return (placements(memory_path).get(save_id) or {}).get("group")


def _last_op(ledger: list[dict]) -> dict | None:
    """The newest op of his that is not undone and is not itself an undo: what Undo takes back."""
    undone = {row.get("undoes") for row in ledger if row.get("action") == "undo" and row.get("op")}
    for row in reversed(ledger):
        if row.get("op") and row.get("action") in ACTIONS and "save" not in row and row.get("by", "person") == "person":
            if row.get("action") == "undo" or row["op"] in undone:
                continue
            return row
    return None


def last_op(memory_path) -> dict | None:
    """``{"op", "action", "label"}`` of what Undo would take back, or None."""
    row = _memo(memory_path, "last_op", lambda: _last_op(_read_ledger(memory_path)))
    if not row:
        return None
    return {"op": row["op"], "action": row["action"], "label": str(row.get("label") or "")}


def listing(memory_path) -> dict:
    """``GET /saved/groups``: his live groups (id, name, named_by, technique, description), Other, and the undo."""
    return {"groups": [{"id": g.id, "name": g.name, "named_by": g.named_by, "technique": g.technique,
                        "description": g.description} for g in live_groups(memory_path)],
            "other": OTHER, "undo": last_op(memory_path), "sorted": _memo(memory_path, "last_sort", lambda: last_sort(memory_path))}


# --------------------------------------------------------------------------- one vocabulary


def resolve(memory_path, name: str | None) -> dict | None:
    """The one name resolver across groups and ingredients (G260 rule 1): what a typed name already is, or None.
    ``{"kind": "group", "id", "name"}``, ``{"kind": "other", "id": "other", "name"}`` or
    ``{"kind": "technique", "key", "name", "group": <the group pointing at it, or None>}``. Normalised by
    ``design_refs.technique_key``; a technique's ``aliases`` fold into it. A group wins over a technique of the same
    key only when it points at that technique (then both answers name the group)."""
    key = design_refs.technique_key(name)
    if not key:
        return None
    if key == design_refs.technique_key("Other"):
        return {"kind": "other", "id": OTHER, "name": "Other"}
    groups = live_groups(memory_path)
    technique = _technique(memory_path, key)
    for g in groups:
        if design_refs.technique_key(g.name) == key or (technique and g.technique == technique["key"]):
            return {"kind": "group", "id": g.id, "name": g.name, "technique": g.technique}
    if technique:
        return {"kind": "technique", "key": technique["key"], "name": technique["name"], "group": None}
    return None


def _technique(memory_path, key: str) -> dict | None:
    """The technique file a key names, directly or as one of its ``aliases``: ``{"key", "name", "looks"}``."""
    folder = Path(memory_path) / design_refs.DESIGN_DIR / design_refs.TECHNIQUES_DIR
    if not folder.is_dir():
        return None
    from api.services import markdown_parser

    direct = folder / f"{key}.md"
    files = [direct] if direct.is_file() else []
    if not files:
        files = sorted(folder.glob("*.md"))
    for f in files:
        try:
            fm = dict(markdown_parser.parse(f, ledger=False).frontmatter or {})
        except Exception:  # noqa: BLE001 — a hand-broken file names nothing
            continue
        names = {f.stem} | {design_refs.technique_key(a) for a in fm.get("aliases") or []}
        if key in names:
            return {"key": f.stem, "name": _clean(fm.get("name") or f.stem.replace("-", " "), NAME_MAX),
                    "looks": [str(x) for x in fm.get("looks") or []]}
    return None


def spelling(memory_path, name: str) -> str:
    """The spelling a name already has in either store (a group's name, a technique's), else the name as typed: an
    ingredient chip never makes a second spelling of a group's name."""
    found = resolve(memory_path, name)
    return found["name"] if found and found.get("name") else name


# --------------------------------------------------------------------------- writing


def _write_groups(memory_path, groups: list[Group]) -> None:
    folder = _dir(memory_path)
    folder.mkdir(parents=True, exist_ok=True)
    body = ("# His groups of saves (G260). One writer: api/services/saved_groups.py. Placements: placements.jsonl.\n"
            + yaml.safe_dump({"groups": [g.record() for g in groups]}, sort_keys=False, allow_unicode=True))
    path = folder / GROUPS_FILE
    tmp = path.with_suffix(".yaml.tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)


def _append(memory_path, rows: list[dict]) -> None:
    folder = _dir(memory_path)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / LEDGER_FILE, "a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def carry_in(memory_path, from_bank, saves: dict[str, str | None]) -> list[str]:
    """Another home's groups of saves (a reviewed bring-in, ruling 109). A live group whose name this bank already
    uses is that group; any other comes over as it is. ``saves``: their save id -> the one here. A save gets its place
    from there only when nothing here placed it. The two files' paths, when they changed."""
    mine = [Group.of(g.record()) for g in all_groups(memory_path)]
    by_name = {design_refs.technique_key(g.name): g.id for g in mine if g.live}
    ids, group_of_theirs = {g.id for g in mine}, {}
    added = []
    for g in live_groups(from_bank):
        same = by_name.get(design_refs.technique_key(g.name))
        if same is None:
            new = Group.of(g.record())
            new.split_from = None      # it names a group of the other bank
            if new.id in ids:
                new.id = _new_id(new.name, ids)
            ids.add(new.id)
            added.append(new)
            same = new.id
        group_of_theirs[g.id] = same
    placed, at, lines = placements(memory_path), _now(), []
    for save, state in placements(from_bank).items():
        here, gid = saves.get(save, save), OTHER if state["group"] == OTHER else group_of_theirs.get(state["group"])
        if here and gid and here not in placed:
            lines.append({"save": here, "group": gid, "by": state["by"], "at": at, "op": "bring-in"})
            placed = {**placed, here: state}
    if added:
        _write_groups(memory_path, [*mine, *added])
    if lines:
        _append(memory_path, lines)
    return [*([GROUPS_REL] if added else []), *([LEDGER_REL] if lines else [])]


def _commit(memory_path, label: str, action: str, *, authors: list[str] | None = None, engine: str | None = None,
            trigger: str = TRIGGER) -> None:
    paths = [p for p in (GROUPS_REL, LEDGER_REL) if (Path(memory_path) / p).exists()]
    message = git_service.build_commit_message(
        f"Groups: {label}",
        [f"{p}: {'created' if action == 'create' and p == GROUPS_REL else 'updated'} "
         f"(source: n/a, trigger: {trigger})" for p in paths],
        authors=authors or [design_refs.USER], engine=engine)
    try:
        git_service.commit_paths_sync(memory_path, message, paths)
    except Exception:  # noqa: BLE001 — the write stands; a later writer's commit picks it up
        pass


def _new_id(name: str, taken: set[str]) -> str:
    slug = design_refs.technique_key(name)[:32] or "group"
    while True:
        gid = f"g-{slug}-{secrets.token_hex(3)}"
        if gid not in taken and gid != OTHER:
            return gid


def _name(raw) -> str:
    name = _clean(raw, NAME_MAX)
    if not design_refs.technique_key(name):
        raise GroupError("Give the group a name.")
    return name


def _saves(raw) -> list[str]:
    if not isinstance(raw, (list, tuple)):
        raise GroupError("Name the saves to move.")
    out = list(dict.fromkeys(str(s).strip() for s in raw if str(s or "").strip()))
    if not out:
        raise GroupError("Name the saves to move.")
    if len(out) > MOVE_MAX:
        raise GroupError(f"Move at most {MOVE_MAX} saves at once.")
    for s in out:
        if len(s) > 200 or any(c in s for c in "\n\r\t/\\"):
            raise GroupError("That isn't a save.")
    return out


class _Txn:
    """One action of his: the groups it changed (their records before) and the saves it moved (their state before)."""

    def __init__(self, memory_path, action: str, label: str) -> None:
        self.memory_path = memory_path
        self.op = f"op-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3)}"
        self.action = action
        self.label = label
        self.at = _now()
        # Copies: the memoised groups are never mutated by a write that may still fail.
        self.groups = [Group.of(g.record()) for g in all_groups(memory_path)]
        self.ledger = _read_ledger(memory_path)
        self.states = _states(self.ledger)
        self.before: dict[str, dict | None] = {}
        self.moved: dict[str, dict | None] = {}
        self.lines: list[dict] = []
        self.extra: dict = {}

    def group(self, gid: str) -> Group | None:
        return next((g for g in self.groups if g.id == gid), None)

    def live(self, gid: str) -> Group:
        g = self.group(gid)
        if g is None or not g.live:
            raise GroupError("No such group.", 404)
        return g

    def touch(self, gid: str) -> None:
        if gid not in self.before:
            g = self.group(gid)
            self.before[gid] = g.record() if g else None

    def place(self, save: str, gid: str | None, by: str = "person", **extra) -> None:
        if save not in self.moved:
            self.moved[save] = self.states.get(save)
        self.lines.append({"save": save, "group": gid, "by": by, "at": self.at, "op": self.op, **extra})
        if by == "person" or (self.states.get(save) or {}).get("by") != "person":
            self.states[save] = {"group": gid, "by": by} if gid else None

    def finish(self, *, by: str = "person", authors: list[str] | None = None, engine: str | None = None,
               trigger: str = TRIGGER) -> dict:
        if self.before:
            _write_groups(self.memory_path, self.groups)
        op = {"op": self.op, "action": self.action, "label": self.label, "by": by, "at": self.at,
              "before": self.before, "moved": self.moved, **self.extra}
        _append(self.memory_path, [*self.lines, op])
        _commit(self.memory_path, self.label, self.action, authors=authors, engine=engine, trigger=trigger)
        return {"op": self.op, "action": self.action}


def _check_free(txn: _Txn, name: str, *, mine: Group | None = None) -> dict | None:
    """Refuse a name another live group holds; the technique the name is, if any (the caller decides)."""
    key = design_refs.technique_key(name)
    if key == design_refs.technique_key("Other"):
        raise GroupError("Other is always there.", 409, existing=OTHER)
    for g in txn.groups:
        if g.live and g is not mine and design_refs.technique_key(g.name) == key:
            raise GroupError(f"You already have a group called {g.name}.", 409, existing=g.id)
    return _technique(txn.memory_path, key)


def create(memory_path, name: str, *, description: str = "", technique: str | None = None) -> dict:
    """A group he makes. A name that is an ingredient's (or ``technique`` given) makes the group point at that
    ingredient, under its name; its looks that are saves join it as ``sleep`` placements (his to move)."""
    with _LOCK:
        name = _name(name) if name or not technique else ""
        txn = _Txn(memory_path, "create", "")
        tech = None
        if technique:
            tech = _technique(memory_path, design_refs.technique_key(technique))
            if tech is None:
                raise GroupError("No such ingredient.", 404)
            name = name or tech["name"]
        found = _check_free(txn, name)
        if found and tech and found["key"] != tech["key"]:
            raise GroupError(f"{name} is another ingredient's name.", 409)
        tech = tech or found
        if tech:
            for g in txn.groups:
                if g.live and g.technique == tech["key"]:
                    raise GroupError(f"You already have a group for {tech['name']}.", 409, existing=g.id)
            name = tech["name"]
        gid = _new_id(name, {g.id for g in txn.groups})
        txn.touch(gid)
        group = Group(id=gid, name=name, named_by="person", made=txn.at,
                      description=_clean(description, DESCRIPTION_MAX), technique=tech["key"] if tech else None)
        txn.groups.append(group)
        seeded = 0
        if tech:
            for save in _technique_saves(memory_path, tech):
                if save not in txn.states:
                    txn.place(save, gid, "sleep", source="technique")
                    seeded += 1
        txn.label = f"made {name}"
        out = txn.finish()
        return {**out, "group": group.record(), "seeded": seeded}


def create_many(memory_path, specs: list[dict]) -> dict:
    """G260 S6 — the groups he accepted from Sleep's suggestion ("Make these mine"), in ONE action so one Undo takes them
    all back. Each spec is ``{"name", "description"}``: his words (he may have renamed it on the sheet), so the group is
    his (``named_by: person``). A name another group holds, an ingredient's name or Other is skipped and named in
    ``skipped`` (``why``: ``taken``, ``ingredient``, ``other`` or ``empty``); nothing is placed in any group here (Sleep
    sorts later, S7). Raises :class:`GroupError` when nothing could be made."""
    with _LOCK:
        txn = _Txn(memory_path, "create", "")
        made: list[Group] = []
        skipped: list[dict] = []
        for spec in specs if isinstance(specs, list) else []:
            raw = spec.get("name") if isinstance(spec, dict) else None
            try:
                name = _name(raw)
                found = _check_free(txn, name)
            except GroupError as exc:
                why = "empty" if exc.status == 422 else ("other" if exc.existing == OTHER else "taken")
                skipped.append({"name": _clean(raw, NAME_MAX), "why": why})
                continue
            if found:
                skipped.append({"name": name, "why": "ingredient"})
                continue
            gid = _new_id(name, {g.id for g in txn.groups})
            txn.touch(gid)
            group = Group(id=gid, name=name, named_by="person", made=txn.at,
                          description=_clean(spec.get("description"), DESCRIPTION_MAX))
            txn.groups.append(group)
            made.append(group)
        if not made:
            raise GroupError("None of those could be made.", 409)
        txn.label = f"made {len(made)} {'group' if len(made) == 1 else 'groups'} from Sleep's suggestion"
        return {**txn.finish(), "groups": [g.record() for g in made], "skipped": skipped}


def _pinned(ledger: list[dict]) -> set[str]:
    """The saves his own hand holds: the newest of a save's ``person`` and ``undo`` lines is a ``person`` line (taking a
    save out of every group counts), or an undo that put his placement back."""
    held: dict[str, bool] = {}
    for row in ledger:
        save = row.get("save")
        if not isinstance(save, str) or not save:
            continue
        if row.get("by") == "person":
            held[save] = True
        elif row.get("by") == "undo":
            restore = row.get("restore")
            held[save] = bool(isinstance(restore, dict) and restore.get("by") == "person")
    return {s for s, h in held.items() if h}


def pinned(memory_path) -> set[str]:
    """Every save he placed, moved or took out himself: Sleep never sorts these again."""
    return _memo(memory_path, "pinned", lambda: _pinned(_read_ledger(memory_path)))


def sort_saves(memory_path, rows: list[dict], *, authors: list[str] | None = None, engine: str | None = None,
               label: str | None = None) -> dict:
    """G260 S7 — Sleep's placements, in ONE action (``action: sort``, ``by: sleep``) so :func:`undo_sort` can take the
    night's sorting back. ``rows`` are ``{"save", "group", "by"}``: ``group`` a live group's id or ``other``; ``by`` is
    ``sleep`` (a word vote) or ``look`` (only the local vote). Inside the lock, against the ledger as it stands now:
    a save he pinned, a group that is gone and a save already there are skipped, so his move, keep or rename wins even
    when it landed while Sleep was deciding. Nothing is written when nothing is left; the commit's trailers name the
    engine. Returns ``{"op", "placed", "skipped": {why: n}}``."""
    with _LOCK:
        txn = _Txn(memory_path, "sort", "")
        live = {g.id for g in txn.groups if g.live} | {OTHER}
        held = _pinned(txn.ledger)
        skipped: dict[str, int] = {}
        placed = 0
        seen: set[str] = set()
        for row in rows:
            save, gid, by = str(row.get("save") or ""), row.get("group"), row.get("by")
            why = ("pinned" if save in held else "gone" if gid not in live else "bad" if by not in ("sleep", "look")
                   or not save or save in seen else "same" if (txn.states.get(save) or {}).get("group") == gid
                   and (txn.states.get(save) or {}).get("by") == by else None)
            if why:
                skipped[why] = skipped.get(why, 0) + 1
                continue
            seen.add(save)
            txn.place(save, gid, by)
            placed += 1
        if not placed:
            return {"op": None, "placed": 0, "skipped": skipped}
        txn.label = label or f"sorted {placed} {'save' if placed == 1 else 'saves'}"
        txn.extra["placed"] = placed
        out = txn.finish(by="sleep", authors=authors or ["cicada"], engine=engine, trigger="sleep/group-sort")
        return {**out, "placed": placed, "skipped": skipped}


def last_sort(memory_path) -> dict | None:
    """The newest sorting of Sleep's that is not taken back: ``{"op", "label", "placed", "at"}``, or None."""
    ledger = _read_ledger(memory_path)
    undone = {row.get("undoes") for row in ledger if row.get("action") == "undo" and row.get("op")}
    for row in reversed(ledger):
        if row.get("action") == "sort" and row.get("op") and "save" not in row and row["op"] not in undone:
            return {"op": row["op"], "label": str(row.get("label") or ""), "placed": int(row.get("placed") or 0),
                    "at": row.get("at")}
    return None


def undo_sort(memory_path, op: str | None = None) -> dict:
    """Takes Sleep's newest sorting back (``op``, when given, must be it): each save it placed gets the state it had,
    as ``undo`` lines, unless he has moved it since (his line stays). Nothing is dropped from the ledger."""
    with _LOCK:
        txn = _Txn(memory_path, "undo", "")
        undone = {row.get("undoes") for row in txn.ledger if row.get("action") == "undo" and row.get("op")}
        last = next((r for r in reversed(txn.ledger) if r.get("action") == "sort" and r.get("op") and "save" not in r
                     and r["op"] not in undone), None)
        if last is None:
            raise GroupError("Nothing of Sleep's to undo.", 409)
        if op and op != last["op"]:
            raise GroupError("Sleep sorted again since. Undo that first.", 409)
        mine = {r["save"]: r for r in txn.ledger if r.get("op") == last["op"] and "save" in r}
        held = _pinned(txn.ledger)
        back = 0
        for save, state in (last.get("moved") or {}).items():
            now = txn.states.get(save) or {}
            line = mine.get(save)
            if save in held or not line or now.get("group") != line.get("group") or now.get("by") != line.get("by"):
                continue   # his hand, or a later sort, got there: not Sleep's to take back
            txn.moved.setdefault(save, txn.states.get(save))
            txn.lines.append({"save": save, "by": "undo", "restore": state, "at": txn.at, "op": txn.op})
            back += 1
        txn.label = "took Sleep's sorting back"
        txn.extra["undoes"] = last["op"]
        return {**txn.finish(by="person"), "undid": last["op"], "back": back}


def make_from(memory_path, name: str, description: str, saves: list[str]) -> dict:
    """He says yes to Sleep's one new-group question (G260 S7): the group is his (``named_by: person``), and the saves
    Sleep found for it join it as ``look`` placements (his to move), in ONE action so one Undo takes both back. A save
    he pinned elsewhere stays where he put it."""
    with _LOCK:
        name = _name(name)
        txn = _Txn(memory_path, "create", "")
        if _check_free(txn, name):
            raise GroupError(f"{name} is an ingredient's name; make the group from the ingredient.", 409)
        gid = _new_id(name, {g.id for g in txn.groups})
        txn.touch(gid)
        txn.groups.append(Group(id=gid, name=name, named_by="person", made=txn.at,
                                description=_clean(description, DESCRIPTION_MAX)))
        held = _pinned(txn.ledger)
        placed = 0
        for save in list(dict.fromkeys(str(s) for s in saves or []))[:MOVE_MAX]:
            if save and save not in held and (txn.states.get(save) or {}).get("by") != "person":
                txn.place(save, gid, "look")
                placed += 1
        txn.label = f"made {name}"
        return {**txn.finish(), "group": txn.group(gid).record(), "placed": placed}


def _technique_saves(memory_path, tech: dict) -> list[str]:
    """The saves an ingredient's looks are: each look's own page (``entity:``) when it has one."""
    out = []
    for ref_id in tech.get("looks") or []:
        ref = design_refs.get_ref(memory_path, ref_id)
        if ref is not None and ref.entity:
            out.append(ref.entity)
    return list(dict.fromkeys(out))


def rename(memory_path, gid: str, name: str, *, description: str | None = None) -> dict:
    """His name for a group: pinned (``named_by: person``); the old name kept under ``was``. Never re-sorts."""
    with _LOCK:
        name = _name(name)
        txn = _Txn(memory_path, "rename", "")
        if gid == OTHER:
            raise GroupError("Other is always called Other.", 409)
        g = txn.live(gid)
        found = _check_free(txn, name, mine=g)
        if found and g.technique != found["key"]:
            raise GroupError(f"{found['name']} is an ingredient's name. Make a group from it instead.", 409)
        txn.touch(gid)
        if name != g.name:
            if g.name not in g.was:
                g.was.append(g.name)
            g.name = name
        g.named_by = "person"
        if description is not None:
            g.description = _clean(description, DESCRIPTION_MAX)
        txn.label = f"renamed to {name}"
        return {**txn.finish(), "group": g.record()}


def merge(memory_path, gid: str, into: str) -> dict:
    """``gid``'s saves join ``into`` (a live group, or Other); ``gid`` is kept as a tombstone pointing there."""
    with _LOCK:
        txn = _Txn(memory_path, "merge", "")
        if gid == OTHER:
            raise GroupError("Other can't be merged away.", 409)
        g = txn.live(gid)
        if into == gid:
            raise GroupError("Pick another group to merge into.")
        target = OTHER if into == OTHER else txn.live(into).id
        txn.touch(gid)
        g.merged_into = target
        name = "Other" if target == OTHER else txn.group(target).name
        txn.label = f"merged {g.name} into {name}"
        return txn.finish()


def split(memory_path, gid: str, name: str, saves: list[str]) -> dict:
    """A new group of his from some of ``gid``'s saves (each must sit in it now)."""
    with _LOCK:
        name = _name(name)
        picked = _saves(saves)
        txn = _Txn(memory_path, "split", "")
        source = OTHER if gid == OTHER else txn.live(gid).id
        resolve_id = _resolver(txn.groups)
        outside = [s for s in picked if resolve_id((txn.states.get(s) or {}).get("group")) != source]
        if outside:
            raise GroupError("Some of those saves aren't in that group.", 409)
        if _check_free(txn, name):
            raise GroupError(f"{name} is an ingredient's name. Make a group from it instead.", 409)
        new = _new_id(name, {g.id for g in txn.groups})
        txn.touch(new)
        txn.groups.append(Group(id=new, name=name, named_by="person", made=txn.at, split_from=source))
        for s in picked:
            txn.place(s, new)
        txn.label = f"split {name} out"
        return {**txn.finish(), "group": txn.group(new).record()}


def delete(memory_path, gid: str) -> dict:
    """The group goes (a tombstone, undoable); its saves are not in a group again."""
    with _LOCK:
        txn = _Txn(memory_path, "delete", "")
        if gid == OTHER:
            raise GroupError("Other is always there.", 409)
        g = txn.live(gid)
        txn.touch(gid)
        g.deleted = txn.at
        txn.label = f"deleted {g.name}"
        return txn.finish()


def move(memory_path, saves: list[str], gid: str | None) -> dict:
    """He puts saves in a group (a live one, or Other), or takes them out of any (``gid`` None): pinned lines."""
    with _LOCK:
        picked = _saves(saves)
        txn = _Txn(memory_path, "move", "")
        target = None if gid in (None, "", NONE) else (OTHER if gid == OTHER else txn.live(gid).id)
        for s in picked:
            txn.place(s, target)
        where = "no group" if target is None else ("Other" if target == OTHER else txn.group(target).name)
        txn.label = f"moved {len(picked)} {'save' if len(picked) == 1 else 'saves'} to {where}"
        return {**txn.finish(), "moved": len(picked), "group": target}


def undo(memory_path, op: str | None = None) -> dict:
    """Takes back his newest action (``op``, when given, must be it): the groups it changed get their records back and
    each save it moved its state back, as new lines; nothing is dropped from the ledger."""
    with _LOCK:
        txn = _Txn(memory_path, "undo", "")
        last = _last_op(txn.ledger)
        if last is None:
            raise GroupError("Nothing to undo.", 409)
        if op and op != last["op"]:
            raise GroupError("Something newer changed your groups. Undo that first.", 409)
        for gid, record in (last.get("before") or {}).items():
            txn.touch(gid)
            restored = Group.of(record) if record else None
            txn.groups = [g for g in txn.groups if g.id != gid]
            if restored:
                txn.groups.append(restored)
        order = {g.id: i for i, g in enumerate(all_groups(memory_path))}
        txn.groups.sort(key=lambda g: order.get(g.id, len(order)))
        for save, state in (last.get("moved") or {}).items():
            txn.moved.setdefault(save, txn.states.get(save))
            txn.lines.append({"save": save, "by": "undo", "restore": state, "at": txn.at, "op": txn.op})
        txn.label = f"undid {last.get('label') or last['action']}"
        # The undo op names what it took back, so the next Undo reaches the op before it.
        txn.extra["undoes"] = last["op"]
        return {**txn.finish(), "undid": last["op"]}


"""Ruling 98 (G255): a deletion reaches every file that can hold a conversation's words or ids. The tables name each one
(`forget_reach.BANK`, `HOME`); these tests fail on a file no table knows, and prove the rules on a made-up memory: every
file, every object of its git, and every store in Cicada's own folder."""
from __future__ import annotations

import ast
import base64
import json
import os
import sqlite3
import subprocess
import time
from collections import defaultdict
from pathlib import Path

import pytest

from api.services import (admitted_log, bank_index, bank_registry, chat_shelf, episode_forget, forget_reach, hard_delete,
                          header_snapshot, home_areas, markdown_parser, private_store, recently_deleted, sleep_local,
                          sync_publish)
from api.tests.test_episode_forget import GONE, OTHER, _git, bank  # noqa: F401 - the made-up memory

REPO = Path(__file__).resolve().parents[2]
SAID = "the zorblex kettle leaked again on tuesday"
SESSION = "sess-gone-0001"
NUMBER = "abcdefghij"

# --------------------------------------------------------------------------- the tables


def _code() -> dict[str, ast.Module]:
    return {p.relative_to(REPO).as_posix(): ast.parse(p.read_text(encoding="utf-8"))
            for top in ("api", "mcp") for p in (REPO / top).rglob("*.py")
            if not {"tests", ".venv"} & set(p.relative_to(REPO).parts)}


BANK_NAMES = {"memory_path", "memory", "mp", "bank", "bank_path", "bank_dir", "memory_dir", "memory_root", "_memory_root"}
#: What the scan finds that is no file of a memory: a folder of banks, a repository's own file, git's.
NOT_A_BANK_FILE = {".git", ".gitignore", ".gitattributes", "banks", "active_bank", ".trash"}
#: An index of before 2026, and the faces cache a memory held before they moved to Cicada's own folder.
NOT_WRITTEN = {"leann", "contacts"}


def _is_marker(rel: str) -> bool:
    """A one-time migration's own marker (``.watch_rows_v1``): empty, or the paths it was rewriting."""
    return rel.startswith(".") and "/" not in rel and rel != ".awake"


def _paths_made(code: dict[str, ast.Module]) -> dict[str, set[str]]:
    """``{bank-relative path: modules}`` for every ``<a memory> / "name"[ / "name"]`` in the code, a constant of any
    module resolved."""
    constants: dict[str, dict[str, str]] = defaultdict(dict)
    imported: dict[str, dict[str, tuple[str, str]]] = {}
    for rel, tree in code.items():
        for node in tree.body:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
            if len(targets) == 1 and isinstance(targets[0], ast.Name) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, str):
                constants[Path(rel).stem][targets[0].id] = node.value.value
        imported[rel] = {a.asname or a.name: ((n.module or "").split(".")[-1], a.name)
                         for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}

    def text(rel: str, node) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            module, name = imported[rel].get(node.id, (Path(rel).stem, node.id))
            return constants[module].get(name)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            return constants[imported[rel].get(node.value.id, ("", node.value.id))[1]].get(node.attr)
        return None

    def is_bank(node) -> bool:
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            return (name == "Path" and bool(node.args) and is_bank(node.args[0])) or name in ("get_memory_path", "_memory_path")
        return (isinstance(node, ast.Name) and node.id in BANK_NAMES) or (isinstance(node, ast.Attribute)
                                                                          and node.attr == "memory_path")

    out: dict[str, set[str]] = defaultdict(set)
    for rel, tree in code.items():
        divs = [n for n in ast.walk(tree) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div)]
        for node in divs:
            if is_bank(node.left) and (first := text(rel, node.right)):
                out[first].add(rel)
            elif isinstance(node.left, ast.BinOp) and isinstance(node.left.op, ast.Div) and is_bank(node.left.left) \
                    and text(rel, node.left.right) == "sources" and (second := text(rel, node.right)):
                out[f"sources/{second}"].add(rel)
    return out


def test_every_file_a_memory_holds_says_what_a_deletion_does_with_it():
    made = _paths_made(_code())
    assert {"pending_skills.jsonl", "pending_entities.jsonl", "_state.md", "sources/chat-follow.json"} <= set(made), \
        "the scan no longer sees files it should"
    for name in bank_registry.SCAFFOLD_SUBDIRS:                    # made in a loop, which the scan does not follow
        made.setdefault(name, {"api/services/bank_registry.py"})
    unknown = {rel: sorted(by) for rel, by in made.items() if rel != "sources" and rel.split("/")[0] not in NOT_A_BANK_FILE | NOT_WRITTEN
               and not _is_marker(rel) and forget_reach.bank_rule(rel) is None}
    assert not unknown, (f"{unknown}: say in forget_reach.BANK what a deletion does with each. One that can hold a "
                         "conversation's words or ids is FORGET, with a rule in episode_forget.RULES")


def test_every_file_marked_forget_has_a_rule_and_no_other_does():
    marked = {name for name, (how, _why) in forget_reach.BANK.items() if how == forget_reach.FORGET}
    assert marked == set(episode_forget.RULES)


def test_every_store_of_cicadas_own_says_what_an_emptying_does_with_it():
    stores = {*home_areas.PRIVATE, *home_areas.OUTSIDE}
    assert set(forget_reach.HOME) == stores, (
        f"no row in forget_reach.HOME: {sorted(stores - set(forget_reach.HOME))}; "
        f"no such store: {sorted(set(forget_reach.HOME) - stores)}")


def test_every_row_has_a_known_answer_and_a_reason():
    f = forget_reach
    for table, known in ((f.BANK, {f.STUB, f.FORGET, f.INDEX, f.EMPTIED, f.KEPT}),
                         (f.HOME, {f.SWEPT, f.SHARED, f.DROPPED, f.OWN, f.LEFTOVER, f.KEPT})):
        for name, (how, why) in table.items():
            assert how in known and why.strip(), name


# --------------------------------------------------------------------------- a made-up memory, every file planted


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir(mode=0o700)
    monkeypatch.setenv("CICADA_HOME", str(path))
    return path


def _put(root: Path, rel: str, data) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    data = data if isinstance(data, (str, bytes)) else json.dumps(data)
    with private_store.raw("a test plants a store"):
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


#: One file for every FORGET row the fixture does not already hold: ``rel -> (text, what must stay)``.
PLANTED = {
    "pending_skills.jsonl": ("".join(json.dumps(r) + "\n" for r in (
        {"slug": "kettle-repair", "name": "Zorblex repair", "description": "Mends one", "confidence": 0.5,
         "source_episode": GONE, "evidence_ids": ["zorblex"]},
        {"slug": "digging", "name": "Digging", "description": "Digs beds", "confidence": 0.5,
         "source_episode": OTHER, "evidence_ids": ["zorblex", "garden-beds"]})), "Digs beds"),
    "_merge_rejected.yaml": ("rejected:\n- - acme\n  - zorblex\n- - acme\n  - tea\n", "tea"),
    "_same_name_doubts.yaml": ("pairs:\n- a: acme\n  b: zorblex\n- a: acme\n  b: tea\n", "tea"),
    "_claim_watermarks.json": (json.dumps({"groups": [{"ids": [["zorblex", "status", "x"], ["tea", "status", "x"]]}]}), "tea"),
    "_decay_held.json": (json.dumps({"about": "x", "pages": {"zorblex": [1, 2], "tea": [1, 2]}}), "tea"),
    "_still_answered.yaml": ("answers:\n- page: zorblex\n  claim: c1\n- page: tea\n  claim: c2\n", "tea"),
    "_contacts_rejected.yaml": ("zorblex:\n- card-1\ntea:\n- card-2\n", "tea"),
    "project_groupings.yaml": ("dismissed:\n- zorblex\n- tea\n", "tea"),
    "sources/chat-follow.json": (json.dumps({"follows": {
        "imessage:aaaa": {"page": "zorblex", "name": "Zorblex", "episode": GONE, "state": "asked", "why": SAID},
        "imessage:bbbb": {"page": "tea", "name": "Tea", "episode": OTHER, "state": "asked", "why": "tea"}}}), "bbbb"),
    "clarifications/c1.md": (f"---\nid: c1\nsource_episode: {GONE}\n---\nWhich zorblex?\n", None),
    "nudges/n1.md": (f"---\nid: n1\nsource_episode: {GONE}\n---\nWhich zorblex?\n", None),
}


def _plant(bank: Path) -> None:
    _git(bank, "config", "user.name", "t")            # a memory has its own identity; a CI machine has none to lend
    _git(bank, "config", "user.email", "t@example.com")
    ep = private_store.path(bank, GONE)
    parsed = markdown_parser.parse(ep)
    markdown_parser.write(ep, {**parsed.frontmatter, "session_id": SESSION, "title": SAID},
                          f"{parsed.body}\n\nuser: {SAID}\n\nuser: call me on [number:{NUMBER}]")
    for rel, (text, _stays) in PLANTED.items():
        _put(bank, rel, text)
    # Another conversation raised this question; one of its answers came from the deleted one.
    markdown_parser.write(bank / "inbox" / "inbox-090.md", {
        "kind": "conflict", "entity_id": "garden-beds", "source_episode": OTHER, "options": [
            {"key": "a", "description": SAID, "source_episode": GONE},
            {"key": "b", "description": "path", "source_episode": OTHER}]}, "Which?")
    _put(bank, "a_file_nobody_declared.json", {"rows": [{"page": "zorblex", "why": SAID}, {"page": "tea"}]})
    _put(bank, "_state.md", f"---\ntype: state\nconversations:\n- id: {SESSION}\n  title: {SAID}\n---\n\n- {SAID}\n")
    chat_shelf.set_marks(bank, SESSION, title="My leaking zorblex", pinned=True)
    _put(bank, "meetings/speaker-names.yaml", f"{SESSION}:\n  Speaker 1:\n    name: Ana Zorblex\nother:\n  Speaker 1:\n    name: Bob\n")
    _put(bank, f"sources/locked_notes/{GONE}.locked", f"# {SAID}\n")
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "seed")
    _put(bank, "_state.md", "---\ntype: state\nconversations: []\n---\n\nnone\n")
    _git(bank, "commit", "-qam", "state")
    bank_index.invalidate()


def _plant_home(bank: Path, home: Path) -> None:
    snap = header_snapshot.path_for(bank).relative_to(home)
    old = time.time() - 3 * 86400
    for rel in (f"{snap.parent}/.{snap.name}.123.tmp", "engine-scratch/codex/call-ab12cd_9.md",
                "exports/cicada-bank-20261101T000000Z.zip"):
        os.utime(_put(home, rel, SAID), (old, old))
    _put(home, "engine-scratch/codex/call-zz12cd_9.md", "a call running now")
    for rel in ("pictures/bank/people/zorblex.jpg", "readmes/bank/zorblex.json", "handshake/bank.generic.json"):
        _put(home, rel, {"text": SAID})
    _put(home, "video_queue/bank.json", {"items": {"u1": {"title": "Zorblex kettles"}, "u2": {"title": "tea"}}})
    _put(home, "video_queue/other.json", {"items": {"u1": {"title": "Zorblex kettles"}}})
    _put(home, "agent_requests/bank.json", {"requests": [{"id": "r1", "reason": "to read about Zorblex"}, {"id": "r2"}]})
    (sleep_local.bank_dir(bank) / "writer-shadow.jsonl").write_text('{"page": "zorblex"}\n{"page": "tea"}\n')
    body = base64.b64encode(json.dumps({"text": SAID}).encode()).decode()
    _put(home, f"{sync_publish.bank_dir(bank, create=True).relative_to(home)}/{admitted_log.FILE}", "".join(
        json.dumps(r) + "\n" for r in ({"kind": "tool", "arguments": {"content": f"user: {SAID}"}, "at": time.time()},
                                       {"kind": "rest", "body": body, "at": time.time()},
                                       {"kind": "tool", "arguments": {"content": "tea is ready"}, "at": time.time()})))
    (home / "idempotency").mkdir()
    conn = sqlite3.connect(home / "idempotency" / "keys.db")
    conn.execute("create table keys(k, body)")
    conn.executemany("insert into keys values(?, ?)", [("a", json.dumps({"title": SAID})), ("b", json.dumps({"title": "tea"}))])
    conn.commit()
    conn.close()
    _put(home, "people/bank/numbers.json", {"v": 1, "key": base64.b64encode(b"k" * 32).decode(),
                                            "numbers": {NUMBER: {"forms": ["555-0100"]}, "bbbbbbbbbb": {"forms": ["555-0101"]}}})
    _put(home, "chat-media/messages/aaaa/1.jpg", b"x")


def _names_it(data: bytes) -> bool:
    return b"zorblex" in data.lower() or b"kettle leaked" in data.lower() or b"555-0100" in data


def _in_tree(root: Path) -> list[str]:
    with private_store.raw("a test reads every file"):
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                      if p.is_file() and ".git" not in p.relative_to(root).parts
                      and (_names_it(p.read_bytes()) or "zorblex" in p.name))


def _in_git(bank: Path) -> set[str]:
    out = set()
    for line in _git(bank, "rev-list", "--all", "--objects").splitlines():
        sha, _, rel = line.partition(" ")
        kind = _git(bank, "cat-file", "-t", sha).strip()
        if kind in ("blob", "commit") and _names_it(subprocess.run(["git", "cat-file", kind, sha], cwd=bank,
                                                                  capture_output=True).stdout):
            out.add(rel or "a commit")
    return out


def test_forget_then_empty_leaves_no_trace_in_any_file_version_or_store(bank, home):  # noqa: F811
    covered = {*(r if r in episode_forget.RULES else r.split("/")[0] for r in PLANTED)}
    assert set(episode_forget.RULES) - covered <= {"entities", "hubs", "_index.md", "graph_edges.yaml", "inbox",
                                                   "pending_entities.jsonl", "pending_facts.jsonl", "_redirects.yaml"}, \
        "a new FORGET row: plant a file for it in PLANTED"
    _plant(bank)
    _plant_home(bank, home)

    out = recently_deleted.delete(bank, [GONE], forget=True)
    assert [r for r in _in_tree(bank) if r not in ("_chats.yaml", "meetings/speaker-names.yaml")] == []   # the person's own words about it wait for the emptying: Restore keeps them
    for rel, (_text, stays) in PLANTED.items():
        if stays:
            assert stays in (bank / rel).read_text(), rel
    assert "tea" in (bank / "a_file_nobody_declared.json").read_text()
    assert out["forgotten"]["held_skills_changed"] == 2

    done = hard_delete.empty(bank, [out["entry"]])
    assert done["failed"] == 0 and done["objectsLeft"] == 0 and done["numbers"] == 1
    assert _in_tree(bank) == []
    assert "Bob" in (bank / "meetings/speaker-names.yaml").read_text()
    assert _in_git(bank) == set()
    assert _in_tree(home) == ["video_queue/other.json"]      # another memory's queue is not this one's to change
    assert (home / "engine-scratch/codex/call-zz12cd_9.md").exists()
    assert "555-0101" in (home / "people/bank/numbers.json").read_text()
    assert json.loads((home / "video_queue/bank.json").read_text())["items"] == {"u2": {"title": "tea"}}
    assert [e["arguments"]["content"] for e in admitted_log.entries(bank)] == ["tea is ready"]
    with private_store.raw("a test reads a store"), sqlite3.connect(home / "idempotency" / "keys.db") as conn:
        assert conn.execute("select k from keys").fetchall() == [("b",)]


def test_a_plain_delete_then_empty_leaves_its_title_and_words_nowhere_but_what_sleep_taught(bank, home):  # noqa: F811
    _plant(bank)
    _plant_home(bank, home)
    out = recently_deleted.delete(bank, [GONE], forget=False)
    assert "Mends one" in (bank / "pending_skills.jsonl").read_text()      # ruling 97: what Sleep taught stays
    hard_delete.empty(bank, [out["entry"]])
    assert SAID not in _git(bank, "log", "--all", "-p", "--", "_state.md", "episodes", "_chats.yaml")
    assert "My leaking" not in _git(bank, "log", "--all", "-p")
    assert chat_shelf.load(bank) == {}
    assert [e["arguments"]["content"] for e in admitted_log.entries(bank)] == ["tea is ready"]
    assert not (home / "handshake/bank.generic.json").exists()


def test_restore_brings_back_the_words_kept_from_a_note_locked_since(bank, home):  # noqa: F811
    _plant(bank)
    kept = bank / f"sources/locked_notes/{GONE}.locked"
    before = kept.read_bytes()
    out = recently_deleted.delete(bank, [GONE], forget=False)
    assert not kept.exists()
    recently_deleted.restore(bank, out["entry"])
    assert kept.read_bytes() == before


def test_a_delete_left_uncommitted_is_saved_first_or_nothing_is_emptied(bank, home, monkeypatch):  # noqa: F811
    from api.services import git_service

    _plant(bank)

    def refuse(*_a, **_k):
        raise git_service.GitError("no")

    with monkeypatch.context() as m:
        real = git_service.commit_touched_sync
        m.setattr(git_service, "commit_touched_sync",
                  lambda mp, msg, *a, **k: refuse() if msg.startswith("Deleted") else real(mp, msg, *a, **k))
        out = recently_deleted.delete(bank, [GONE], forget=False)
        assert SAID in _git(bank, "show", f"HEAD:{private_store.rel(GONE)}")      # the words are still the last commit's
        with pytest.raises(hard_delete.EmptyRefused):
            hard_delete.empty(bank, [out["entry"]])
    assert hard_delete.empty(bank, [out["entry"]])["emptied"] == 1
    assert SAID not in _git(bank, "log", "--all", "-p", "--", private_store.rel(GONE), "sources/locked_notes")


def test_a_chat_that_goes_on_keeps_what_is_about_its_other_days(bank, home):  # noqa: F811
    _git(bank, "config", "user.name", "t")
    _git(bank, "config", "user.email", "t@example.com")
    for eid in (GONE, OTHER):
        path = private_store.path(bank, eid)
        parsed = markdown_parser.parse(path)
        markdown_parser.write(path, {**parsed.frontmatter, "source": "imessage", "conversation": "chat-hash-0001",
                                     "title": "Messages with Bob Example"}, parsed.body)
    chat_shelf.set_marks(bank, "imessage:chat-hash-0001", title="Bob")
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "two days of one chat")
    bank_index.invalidate()
    queue = {"requests": [{"id": "r1", "chat": "chat-hash-0001"}, {"id": "r2", "title": "Messages with Bob Example"}]}
    _put(home, "agent_requests/bank.json", queue)
    _put(home, "chat-media/messages/chat-hash-0001/1.jpg", b"x")
    out = recently_deleted.delete(bank, [GONE], forget=False)
    hard_delete.empty(bank, [out["entry"]])
    assert json.loads((home / "agent_requests/bank.json").read_text()) == queue
    assert chat_shelf.load(bank)["imessage:chat-hash-0001"]["title"] == "Bob"
    assert not (home / "chat-media/messages/chat-hash-0001").exists()      # thumbnails: drawn again on opening


def test_a_copy_cleans_its_own_stores_by_what_left_the_history(bank, home):  # noqa: F811
    _plant(bank)
    before = hard_delete.pages_in_history(bank)
    out = recently_deleted.delete(bank, [GONE], forget=True)
    hard_delete.empty(bank, [out["entry"]])
    _plant_home(bank, home)                                  # what another computer's own folder still holds
    gone = before - hard_delete.pages_in_history(bank)
    assert gone == {"zorblex"}
    assert hard_delete.clean_copy(bank, gone)["failed"] == 0
    assert not [r for r in _in_tree(home) if r.startswith(("pictures/", "readmes/", "handshake/", "cache/", "sleep/"))]


# --------------------------------------------------------------------------- what it never touches


def _state_of(*roots: Path) -> dict[str, tuple]:
    with private_store.raw("a test compares every file"):
        return {p.as_posix(): (p.read_bytes(), p.stat().st_mtime_ns) for root in roots for p in root.rglob("*")
                if p.is_file() and not p.name.endswith(".lock")}


@pytest.mark.parametrize("waiting", [False, True])
def test_the_timed_pass_changes_nothing_while_nothing_is_due(bank, home, waiting):  # noqa: F811
    """What an update runs by itself. Every store is planted, day-old scratch too: with no deletion, or one still inside
    its 30 days, not one byte of the memory, its git or Cicada's own folder changes."""
    _plant(bank)
    _plant_home(bank, home)
    if waiting:
        recently_deleted.delete(bank, [GONE], forget=True)
    before = _state_of(bank, home)
    assert hard_delete.empty_expired(bank) == {"emptied": 0}
    assert _state_of(bank, home) == before


def test_the_sweep_takes_only_files_named_as_cicadas_own_writers_name_them(bank, home):  # noqa: F811
    from api.services import bank_registry, cli_engines, codex_engine

    codex = codex_engine.scratch_dir()
    ours = [codex_engine._write_private(codex, suffix, SAID) for suffix in (".md", ".json")]  # noqa: SLF001
    for spec in (s for s in vars(cli_engines).values() if isinstance(s, cli_engines.EngineSpec)):
        ours.append(cli_engines._empty_cwd(spec) / "request.md")  # noqa: SLF001
        ours[-1].write_text(SAID)
    ours += [_put(home, f"exports/{bank_registry.export_path(bank.parent, "default", home / 'exports', suffix=s).name}", b"z")
             for s in ("", ".age")]
    theirs = [_put(home, rel, SAID) for rel in (
        "engine-scratch/notes.md", "engine-scratch/codex/notes.md", "engine-scratch/codex/call-me.md",
        "engine-scratch/codex/call-ab12cd_9.txt", "engine-scratch/codex/cwd/draft.md", "engine-scratch/codex/cwd/call-ab12cd_9.md",
        "engine-scratch/cursor/call-ab12cd_9/thesis.md", "engine-scratch/other/call-ab12cd_9.md", "engine-scratch/.x.tmp",
        "exports/thesis.zip", "exports/cicada-notes.zip", "exports/mine/cicada-bank-20261101T000000Z.zip")]
    outside = _put(bank.parent, "elsewhere/call-ab12cd_9.md", SAID)
    (codex / "call-ln12cd_9.md").symlink_to(outside)
    (home / "exports" / "linked").symlink_to(outside.parent)
    old = time.time() - 40 * 86400
    for path in (*ours, *theirs, outside):
        os.utime(path, (old, old))
    forget_reach.sweep(bank, forget_reach.Deleted(pages={"zorblex"}, names=["Zorblex"]))
    assert [p.name for p in ours if p.exists()] == []
    assert [p.as_posix() for p in (*theirs, outside) if not p.exists()] == []
    assert (codex / "call-ln12cd_9.md").is_symlink()


# --------------------------------------------------------------------------- the generic rule


def test_the_smallest_record_naming_it_goes():
    names = {"zorblex"}.__contains__
    assert forget_reach.scrub({"a": ["zorblex", "tea"], "zorblex": 1}, names) == ({"a": ["tea"]}, 2)
    assert forget_reach.scrub({"rows": [{"page": "zorblex", "n": 1}, {"page": "tea"}]}, names) == ({"rows": [{"page": "tea"}]}, 1)
    assert forget_reach.scrub([["acme", "zorblex"], ["acme", "tea"]], names) == ([["acme", "tea"]], 1)
    assert forget_reach.scrub({"page": "zorblexes"}, names) == ({"page": "zorblexes"}, 0)


def test_a_store_is_never_lost_for_one_field_of_its_own():
    names = {"zorblex"}.__contains__
    store = {"last": "zorblex", "rows": {"a": {"page": "tea"}}}
    assert json.loads(forget_reach.ids_text("a.json", json.dumps(store), names)[0]) == {"rows": {"a": {"page": "tea"}}}
    assert forget_reach.ids_text("a.json", json.dumps({"page": "zorblex", "n": 1}), names)[0] is None


def test_a_file_keeps_its_layout_and_an_unreadable_one_is_left_alone():
    names = {"zorblex"}.__contains__
    text = '{"about": "x",\n "pages": {\n"tea": [1, 2],\n"zorblex": [1, 2]\n}}\n'
    assert forget_reach.ids_text("_decay_held.json", text, names)[0] == '{"about": "x",\n "pages": {\n"tea": [1, 2]\n}}\n'
    assert forget_reach.ids_text("a.yaml", "# why\nx:\n- zorblex\n- tea\n", names) == ("# why\nx:\n- tea\n", 1)
    assert forget_reach.ids_text("a.json", "{zorblex", names) == ("{zorblex", 0)

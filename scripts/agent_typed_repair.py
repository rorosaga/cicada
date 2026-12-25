"""One-time repair (G253, 2026-12-25): turns another agent typed that Sleep read as the person's, before `who_typed` knew
how a script types. It writes `typed_by_agent` in the metadata of those conversations and nothing else: no word, no fact.

  P=api/.venv/bin/python; S=scripts/agent_typed_repair.py
  $P $S --memory <bank> --plan plan.jsonl
      the DRY RUN: reads only, writes the plan (ids, offsets, the rule, a salted hash of each turn; never a word).
  $P $S --memory <bank> --apply plan.jsonl [--write]
      says what it would mark. With --write: copies every file it will change into a new folder of
      `~/.cicada/repairs/<memory>/` that only this user can read, reads each copy back, then marks the plan's turns in ONE
      commit by `cicada`.
  $P $S --memory <bank> --undo <that folder>
      takes back exactly the marks that run made, in a commit of its own, also when the conversations went on since.
  $P $S --memory <bank> --remove-backup <that folder>
      deletes the copies: 7 days after the run, or when the person says so.

It refuses while Sleep runs. A turn whose words are no longer those of the plan, a chat the person said is theirs and a
file with uncommitted changes are left alone and counted. A copy is named by its conversation, so emptying Recently
Deleted takes the copy of a deleted one too (`forget_reach.HOME`). Nothing else removes the folder by itself.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
for entry in (str(REPO_ROOT), str(REPO_ROOT / "scripts")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from stale_spans_repair import sleep_is_running  # noqa: E402

TRIGGER = "cicada/agent-typed-repair"
DONE = "done.json"
KEEP_DAYS = 7


class Refused(Exception):
    pass


def _write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def _store(memory: Path) -> Path:
    from api.services import private_store

    return private_store.home("repairs") / memory.name


def _backup_folder(memory: Path, given: Path) -> Path:
    """``given`` when it is one of this memory's backup folders, and nothing else."""
    folder = given.expanduser().resolve()
    if folder.parent != _store(memory).resolve() or not folder.name.startswith("agent-typed-") or not folder.is_dir():
        raise Refused(f"{folder} is not a backup this repair made of this memory")
    return folder


def _turn_hash(text: str) -> str:
    """Salted per install, so a plan says nothing about a short turn's words."""
    from api.services import chat_marks

    return hashlib.sha256(f"agent-typed\0{chat_marks._salt()}\0{text}".encode()).hexdigest()[:32]


def plan(memory: Path) -> list[dict]:
    from api.services import who_typed

    rows = []
    for path, rel, rules in who_typed.find(memory, already_read=True):
        words = {o: text for o, _at, text in who_typed._user_turns(path)}
        rows += [{"file": rel, "offset": o, "rule": rule, "turn": _turn_hash(words[o])}
                 for o, rule in rules.items() if rule != "stored" and o in words]
    return rows


def _files(memory: Path) -> dict[str, Path]:
    from api.services import bank_index, private_store

    return {private_store.rel(f.path.stem): f.path for f in bank_index.files(memory, "episodes")}


def _commit(memory: Path, title: str, rels: list[str]) -> None:
    from api.services import git_service

    git_service.commit_paths_sync(memory, git_service.build_commit_message(
        title, [f"{rel}: updated (source: n/a, trigger: {TRIGGER})" for rel in rels], authors=["cicada"]), rels)


def _rewrite(path: Path, change) -> bool:
    """``change(offsets, had the key) -> offsets, or None to drop the key`` on one file, under the episode lock."""
    from api.services import markdown_parser, who_typed

    parsed = markdown_parser.parse(path)
    fm = dict(parsed.frontmatter)
    before = set(who_typed.stored(fm))
    after = change(before)
    if after == before:
        return False
    if after is None:
        fm.pop(who_typed.KEY, None)
    elif who_typed.KEY in fm or "turns" not in fm:
        fm[who_typed.KEY] = who_typed.rows(after)
    else:   # every other field stays where it is, so the undo leaves no difference
        fm = {k: v for key, value in fm.items()
              for k, v in (((who_typed.KEY, who_typed.rows(after)), (key, value)) if key == "turns" else ((key, value),))}
    markdown_parser.write(path, fm, parsed.body)
    return True


def _held(memory: Path, sleep_running):
    from api.services import write_admission

    if sleep_running():
        raise Refused("Sleep is running; try again when it ends")
    return write_admission.admitted(memory, refuse=lambda: Refused("Sleep holds the memory; try again when it ends"))


def apply(memory: Path, rows: list[dict], write: bool, sleep_running) -> dict:
    from api.services import chat_shelf, episode_ids, git_service, markdown_parser, private_store, who_typed

    wanted, out, todo = defaultdict(list), Counter(), {}
    for row in rows:
        wanted[row["file"]].append(row)
    with _held(memory, sleep_running), episode_ids.episode_lock(private_store.folder(memory)):
        files = _files(memory)
        theirs = {cid for cid, row in chat_shelf.load(memory).items() if row.get("role") == "person"}
        dirty = git_service.dirty_paths_sync(memory, "episodes")
        for rel, turns in sorted(wanted.items()):
            path = files.get(rel)
            fm = markdown_parser.parse(path).frontmatter if path else {}
            why = ("file_gone" if path is None else "not_committed" if rel in dirty
                   else "said_theirs" if str(fm.get("session_id")) in theirs else None)
            if why:
                out[why] += len(turns)
                continue
            now, known = {o: _turn_hash(text) for o, _at, text in who_typed._user_turns(path)}, who_typed.stored(fm)
            add = []
            for row in turns:
                state = ("already_marked" if row["offset"] in known
                         else "turn_changed" if now.get(row["offset"]) != row["turn"] else "marked")
                out[state] += 1
                if state == "marked":
                    add.append(row["offset"])
            if add:
                todo[rel] = {"offsets": add, "had_key": who_typed.KEY in fm}
        out["files"] = len(todo)
        if not write or not todo:
            return {**out, "written": False}
        backup = _store(memory) / f"agent-typed-{datetime.now():%Y%m%d-%H%M%S}"
        for folder in (backup.parent.parent, backup.parent):
            folder.mkdir(mode=0o700, exist_ok=True)
        backup.mkdir(mode=0o700)     # a folder that exists is never added to
        for rel, row in todo.items():
            data = files[rel].read_bytes()
            row["sha256"] = hashlib.sha256(data).hexdigest()
            copy = backup / f"{files[rel].stem}.md"
            _write_private(copy, data)
            if hashlib.sha256(copy.read_bytes()).hexdigest() != row["sha256"]:
                raise Refused(f"{copy} does not read back; the memory was not changed")
        # Written before the first change: a run cut short is undone the same way.
        _write_private(backup / DONE, json.dumps({"memory": str(memory), "files": todo}, indent=1).encode())
        for rel, row in todo.items():
            _rewrite(files[rel], lambda have, new=row["offsets"]: have | set(new))
        _commit(memory, "Turns another agent typed are marked as the agent's: repair of what Sleep had read", list(todo))
    return {**out, "written": True, "backup": str(backup)}


def undo(memory: Path, backup: Path, sleep_running) -> dict:
    from api.services import episode_ids, private_store

    done = json.loads((backup / DONE).read_text())
    if done["memory"] != str(memory):
        raise Refused("this backup is of another memory")
    out, changed = Counter(), []
    with _held(memory, sleep_running), episode_ids.episode_lock(private_store.folder(memory)):
        files = _files(memory)
        for rel, row in done["files"].items():
            if rel not in files:
                out["file_gone"] += 1
                continue

            def back(have, row=row):
                left = have - set(row["offsets"])
                return left if left or row["had_key"] or left == have else None

            if _rewrite(files[rel], back):
                changed.append(rel)
                out["as_before"] += hashlib.sha256(files[rel].read_bytes()).hexdigest() == row["sha256"]
        _commit(memory, "The repair of turns another agent typed is undone", changed)
    return {**out, "files": len(changed)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--memory", required=True, type=Path)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--plan", type=Path)
    what.add_argument("--apply", type=Path)
    what.add_argument("--undo", type=Path)
    what.add_argument("--remove-backup", type=Path)
    ap.add_argument("--write", action="store_true", help="with --apply: make the backup, then the change")
    ap.add_argument("--backend", default="http://127.0.0.1:8000")
    ap.add_argument("--no-sleep-check", action="store_true", help="a copy: there is no Sleep to ask")
    args = ap.parse_args(argv)
    memory = args.memory.expanduser().resolve()
    running = (lambda: False) if args.no_sleep_check else (lambda: sleep_is_running(args.backend))
    try:
        if args.plan:
            rows = plan(memory)
            _write_private(args.plan, "".join(json.dumps(r) + "\n" for r in rows).encode())
            out = {"turns": len(rows), "files": len({r["file"] for r in rows}), **Counter(r["rule"] for r in rows)}
        elif args.apply:
            rows = [json.loads(line) for line in args.apply.read_text().splitlines() if line.strip()]
            out = apply(memory, rows, args.write, running)
        elif args.undo:
            out = undo(memory, _backup_folder(memory, args.undo), running)
        else:
            folder = _backup_folder(memory, args.remove_backup)
            out = {"removed": str(folder), "copies": len(list(folder.glob("*.md")))}
            shutil.rmtree(folder)
    except (Refused, OSError) as exc:
        print(f"stopped: {exc}")
        return 2
    print(json.dumps(out))
    if out.get("backup"):
        print(f"""
Backup: {out['backup']}
It holds the conversations as they were, outside the memory; only this user can read it.
Remove it on {date.today() + timedelta(days=KEEP_DAYS)} ({KEEP_DAYS} days after this run), or as soon as the person says so. Nothing does that by itself:
  api/.venv/bin/python scripts/agent_typed_repair.py --memory "{memory}" --remove-backup "{out['backup']}"
If the person deletes one of these conversations for good before then, its copy goes with it when Recently Deleted is emptied.
To take the marks back (only while the backup is there):
  api/.venv/bin/python scripts/agent_typed_repair.py --memory "{memory}" --undo "{out['backup']}"
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

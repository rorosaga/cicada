"""Sleep's step for two names of one person or thing (ruling 121, `services/two_names`): its switch, what it joined, and Undo
tried on a copy.

    api/.venv/bin/python -m api.scripts.two_names on | off | status
    api/.venv/bin/python -m api.scripts.two_names joins --memory <folder> [--day 2026-12-25]
    api/.venv/bin/python -m api.scripts.two_names undo-check --memory <folder> --item inbox-1234

``on`` and ``off`` make and remove ``$CICADA_HOME/two-names-on``: no restart, no settings file read or written, and ``off``
stops a run on its way before the next pair is written. ``joins`` reads the memory's git history and writes nothing: every
join Sleep settled that day (local time), by this step or another, with both names and the reason, the ones taken back
since included, and the pages that went away that day with no such record. ``undo-check`` copies the memory, takes the join
back in the copy with the app's own Undo, says what came back, and deletes the copy. Both print names: keep the output on
this computer.
"""
from __future__ import annotations

import argparse
import contextlib
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Iterator


#: Lines shown of what is not as it was, for each file.
DIFF_LINES = 14


def _git(memory: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(memory), "-c", "core.quotepath=off", *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    if out.returncode != 0:
        raise SystemExit(f"git could not read this memory: {out.stderr.strip()[:200]}")
    return out.stdout


def _changed(memory: Path, day: date, kind: str, folder: str) -> list[tuple[str, str]]:
    """``(commit, path)`` of what was added (``A``) or removed (``D``) under ``folder`` that local day, oldest first."""
    start = datetime.combine(day, time()).astimezone()
    end = datetime.combine(day + timedelta(days=1), time()).astimezone()
    rows, sha = [], ""
    for line in _git(memory, "log", "--reverse", "--no-renames", f"--diff-filter={kind}", "--name-only", "--format=%x1e%H",
                     f"--since={start.isoformat()}", f"--until={end.isoformat()}", "--", folder).split("\n"):
        if line.startswith("\x1e"):
            sha = line[1:]
        elif line.strip():
            rows.append((sha, line.strip()))
    return rows


def _meta(text: str) -> dict:
    import yaml

    parts = text.split("---\n", 2)
    try:
        data = yaml.safe_load(parts[1]) if len(parts) == 3 else None
    except yaml.YAMLError:
        data = None
    return data if isinstance(data, dict) else {}


def _folded(memory: Path, sha: str, ident: str, name: str) -> bool:
    """Did this commit take the asked name's page, or its held line, away? Several older rules join only sometimes, so
    what happened tells, not the rule."""
    if ident and _git(memory, "diff-tree", "-r", "--no-renames", "--diff-filter=D", "--name-only", "--no-commit-id",
                      f"{sha}^", sha, "--", f"entities/{ident}.md").strip():
        return True
    held = {"-": 0, "+": 0}
    for line in _git(memory, "diff-tree", "-p", "-U0", f"{sha}^", sha, "--", "pending_entities.jsonl").split("\n"):
        if line[:1] in held and line[1:2] == "{":
            try:
                held[line[0]] += json.loads(line[1:]).get("name") == name
            except ValueError:
                continue
    return bool(name) and held["-"] > held["+"]


def joins(memory: Path, day: date) -> tuple[list[dict], list[str]]:
    """What Sleep joined that day, and the pages that went away with no join on record."""
    from api.services import inbox_tend

    rows = []
    for sha, rel in _changed(memory, day, "A", "inbox/settled"):
        fm = _meta(_git(memory, "show", f"{sha}:{rel}"))
        rec = fm.get("settled")
        if not isinstance(rec, dict) or rec.get("group") != inbox_tend.GROUP:
            continue
        target = str(fm.get("merge_target_hint") or "")
        answer = str(rec.get("answer") or "")
        if fm.get("kind") != "merge_suggestion" or not (
                rec.get("rule") in inbox_tend.JOINS or answer.startswith("Same as ")
                or _folded(memory, sha, str(fm.get("entity_id") or ""), str(fm.get("entity_name") or ""))):
            continue
        rows.append({"item": Path(rel).stem, "commit": sha, "rule": str(rec["rule"]), "at": str(rec.get("at") or ""),
                     "name": str(fm.get("entity_name") or fm.get("entity_id") or ""), "id": str(fm.get("entity_id") or ""),
                     "into": answer.removeprefix("Same as ") or target, "into_id": target,
                     "reason": str(rec.get("reason") or ""), "why": str(rec.get("why") or ""),
                     "undone": not (memory / rel).exists()})
    told = {i for r in rows for i in (r["id"], r["into_id"])}
    gone = [Path(rel).stem for _sha, rel in _changed(memory, day, "D", "entities") if rel.endswith(".md")]
    return rows, [g for g in dict.fromkeys(gone) if g not in told and not (memory / "entities" / f"{g}.md").exists()]


def show_joins(memory: Path, day: date) -> int:
    from api.services import two_names

    rows, gone = joins(memory, day)
    ours = [r for r in rows if r["rule"] == two_names.RULE]
    print(f"{day}: {len(ours)} join(s) by two names, {len(rows) - len(ours)} by Sleep's older joins")
    for r in [*ours, *(r for r in rows if r["rule"] != two_names.RULE)]:
        print(f"\n{r['item']}  {r['name']}  ->  {r['into']}" + ("   [undone since]" if r["undone"] else ""))
        print(f"  reason: {r['reason']}")
        if r["why"]:
            print(f"  the model: {r['why']}")
        print(f"  ids: {r['id']} -> {r['into_id']}, rule {r['rule']}, {r['at']}, commit {r['commit'][:10]}")
    if gone:
        print(f"\n{len(gone)} page(s) went away that day with no join on record (another step's work): {', '.join(gone)}")
    return 0


def _copy(memory: Path, dest: Path) -> None:
    """The whole memory as bytes, through the door (`private_store`), whichever way this system copies."""
    from api.services import private_store

    private_store.check(memory)
    with private_store.raw("copies a whole memory as bytes, never reading what a file says"):
        if sys.platform == "darwin" and subprocess.run(["cp", "-cR", str(memory), str(dest)], capture_output=True).returncode == 0:
            return
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(memory, dest, symlinks=True)


@contextlib.contextmanager
def _scratch() -> Iterator[Path]:
    """A folder for the copy, deleted whole afterwards."""
    from api.services import private_store

    tmp = Path(tempfile.mkdtemp(prefix="two-names-undo-"))
    try:
        yield tmp
    finally:
        with private_store.raw("removes the copy it made"):
            shutil.rmtree(tmp, ignore_errors=True)


def undo_check(memory: Path, item: str) -> int:
    """0 when Undo put the join's files back in a copy, 1 when it refused or something is not as it was."""
    from api.services import inbox_tend, private_store

    with _scratch() as tmp:
        copy = tmp / "memory"
        _copy(memory, copy)
        if copy.is_symlink() or copy.resolve() == memory.resolve():
            raise SystemExit("The copy is not a copy; nothing was done.")
        os.environ["CICADA_HOME"] = str(tmp / "home")
        sha = _git(copy, "log", "-1", "--diff-filter=A", "--format=%H", "--", f"inbox/settled/{item}.md").strip()
        if not sha:
            raise SystemExit("No such settled question.")
        try:
            _restored, rec = inbox_tend.undo_committed(copy, item)
        except inbox_tend.NotUndoable as exc:
            print(f"{item}: Undo refused. {exc}")
            return 1
        ok = rec.get("rule") in inbox_tend.JOINS
        print(f"{item}: undone in the copy ({rec.get('rule')}).")
        for rel in inbox_tend._changed(copy, sha):  # noqa: SLF001 - the join's own files, as Undo counts them
            if rel.startswith("inbox/"):
                continue
            before, now = inbox_tend._git_bytes(copy, f"{sha}^:{rel}"), None  # noqa: SLF001
            if (copy / rel).is_file():
                now = private_store.read_bytes(copy / rel)
            same = now == before
            ok = ok and (same or now is not None)
            print(f"  {rel}: " + ("as it was before the join" if same else
                                  "MISSING" if now is None else "back, not the same in these lines (- before, + now):"))
            if not same and now is not None:
                a, b = (x.decode("utf-8", "replace").splitlines() for x in (before or b"", now))
                for line in [x for x in difflib.unified_diff(a, b, lineterm="", n=0) if x[:3] not in ("---", "+++")][:DIFF_LINES]:
                    print(f"      {line[:160]}")
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("on", "off", "status", "joins", "undo-check"))
    parser.add_argument("--memory", type=Path, help="the memory's folder (joins, undo-check)")
    parser.add_argument("--day", type=date.fromisoformat, default=None, help="local day, today if left out (joins)")
    parser.add_argument("--item", help="the settled question's id (undo-check)")
    args = parser.parse_args(argv)

    from api.services import two_names

    if args.action in ("joins", "undo-check"):
        if args.memory is None or not (args.memory / ".git").exists():
            parser.error("--memory must be a memory's folder")
        memory = args.memory.resolve()
        if args.action == "joins":
            return show_joins(memory, args.day or date.today())
        if not args.item:
            parser.error("--item is needed")
        return undo_check(memory, args.item)
    switch = two_names.switch_path()
    if args.action == "on":
        switch.touch(mode=0o600)
    elif args.action == "off":
        switch.unlink(missing_ok=True)
    print(f"two names: {'on' if two_names.on() else 'off'} ({switch})")
    return 0


if __name__ == "__main__":
    from api.config import disable_dotenv

    disable_dotenv()                     # nothing here needs the settings file, so it is not opened
    raise SystemExit(main())

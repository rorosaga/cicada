"""Recently Deleted (ruling 98 (2), owner 2026-12-04): what a Delete removed, kept 30 days, restorable, then emptied.

"like when you delete a photo it goes to a recently deleted, which automatically empties after 30 days". Every Delete
— plain (ruling 97) or "Delete and forget what it taught" (ruling 98 (1)) — goes through :func:`delete`, which leaves
one entry here. An agent never deletes: ``cicada_forget`` files a *request* (:func:`request`) the person confirms or
dismisses in the app (ruling 98 (D)).

Where it lives: one JSON file per bank outside every bank and git (``$CICADA_HOME/recently_deleted/<bank key>.json``,
0600). An entry holds ids, the deletion's own commits, the forget's :class:`episode_forget.Plan`, counts, and the
conversation's title and day so the list can say what it was; the words themselves are in the bank's git history
until the entry is emptied (the hard delete, ruling 98 (3)), which also removes the entry.

**Restore** (:func:`restore`) puts back exactly what the deletion's commits changed, file by file, as ``git revert``
would — a three-way merge of each file's current text with the change undone (``git merge-file``), so whatever was
written since stays — and commits it as the person's. If any file cannot be merged cleanly nothing is written and the
person is told why. The entry's tombstone goes with it; a turn the tombstone already masked stays masked.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import tempfile
import threading
from api.services import private_store
from api.services import episode_ids, sensitive_titles
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from loguru import logger

#: How long Recently Deleted keeps a deletion before emptying it (ruling 98 (2)).
DAYS = 30
TRIGGER_RESTORED = "recently-deleted/restored"
TRIGGER_MASKED = "recently-deleted/masked"
DELETE_TRIGGER = "chats/deleted"
_LOCK = threading.RLock()


class RestoreRefused(Exception):
    """Nothing was restored; the sentence says why."""


def _file(memory_path: Path) -> Path:
    from api.services import sleep_local
    from api.services.auth import cicada_home

    return cicada_home() / "recently_deleted" / f"{sleep_local.bank_key(Path(memory_path))}.json"


def load(memory_path: Path) -> list[dict]:
    try:
        data = json.loads(_file(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = data.get("entries") if isinstance(data, dict) else None
    return [e for e in entries or [] if isinstance(e, dict) and e.get("id")]


def _save(memory_path: Path, entries: list[dict]) -> None:
    path = _file(memory_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "entries": entries}, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def days_left(entry: dict, *, today: date | None = None) -> int:
    expires = date.fromisoformat(str(entry.get("expires"))[:10])
    return max(0, (expires - (today or _now().date())).days)


def rows(memory_path: Path) -> list[dict]:
    """The list the app draws: requests waiting for the person's OK first, then deletions newest first. No words but
    each conversation's title."""
    out = []
    for e in load(memory_path):
        row = {k: e.get(k) for k in ("id", "kind", "state", "title", "day", "at", "by", "counts")}
        row["conversations"] = len(e.get("episodes") or [])
        row["days_left"] = days_left(e) if e.get("state") == "deleted" else None
        out.append(row)
    out.sort(key=lambda r: (r["state"] != "requested", str(r.get("at") or "")), reverse=False)
    requested = [r for r in out if r["state"] == "requested"]
    deleted = sorted((r for r in out if r["state"] != "requested"), key=lambda r: str(r.get("at") or ""), reverse=True)
    return requested + deleted


def _about(memory_path: Path, episodes: list[str]) -> dict:
    """Title, day and source of the first conversation, read before its words go."""
    from api.services import markdown_parser

    for eid in episodes:
        path = private_store.path(Path(memory_path), eid)
        if private_store.exists(path):
            fm = markdown_parser.header(path)[0]
            return {"title": sensitive_titles.title_shown(str(fm.get("title") or ""), fm)[:200], "day": str(fm.get("timestamp") or eid[3:13])[:10],
                    "source": str(fm.get("source") or "")}
    return {"title": "", "day": "", "source": ""}


def _own_titles(memory_path: Path, episodes: list[str]) -> list[str]:
    """Each conversation's own title, never the words shown in place of a sensitive one: those stand for any."""
    from api.services import markdown_parser

    out = []
    for eid in episodes:
        path = private_store.path(Path(memory_path), eid)
        fm = markdown_parser.header(path)[0] if private_store.exists(path) else {}
        title = str(fm.get("title") or "")
        if title and sensitive_titles.title_shown(title, fm) == title:
            out.append(title[:200])
    return list(dict.fromkeys(out))


def _last_commit(memory_path: Path, trigger: str, rel: str) -> str | None:
    from api.services import git_service

    try:
        out = git_service._git_sync(memory_path, "log", "-n1", "--format=%H", f"--grep=trigger: {trigger}",  # noqa: SLF001
                                    "--fixed-strings", "HEAD", "--", rel).strip()
    except git_service.GitError:
        return None
    return out or None


def _commit(memory_path: Path, subject: str, rels: list[str], trigger: str) -> None:
    from api.services import git_service

    if not rels:
        return
    message = git_service.build_commit_message(subject, [f"{r}: updated (trigger: {trigger})" for r in rels],
                                               authors=["user"])
    try:
        git_service.commit_touched_sync(memory_path, message, rels)
    except Exception as exc:  # noqa: BLE001 - a mask left uncommitted is still a mask
        logger.warning(f"A mask was left uncommitted: {type(exc).__name__}")


def _tombstone_names(memory_path: Path, names_by_page: dict[str, tuple[str, ...]], episodes: list[str]) -> list[str]:
    from api.services import delete_tombstone

    out = []
    for names in names_by_page.values():
        for name in names:
            if delete_tombstone.distinctive(memory_path, name, exclude=set(episodes)):
                out.append(name)
    return out


def _mask(memory_path: Path, entry_id: str, episodes: list[str], plan) -> list[str]:
    """Tombstone what this deletion is about and mask the conversations still waiting that name it (ruling 98 (4))."""
    from api.services import delete_tombstone

    names: dict[str, tuple[str, ...]] = {}
    if plan is not None:
        names.update(plan.pages)
        # A page kept only because a waiting conversation names it is a page the request to forget would keep alive.
        for page_id, why in plan.kept.items():
            if why == "waiting_conversation":
                names[page_id] = _names(memory_path, page_id)
    delete_tombstone.add(memory_path, entry_id, names=_tombstone_names(memory_path, names, episodes),
                         ids=[*episodes, *(plan.pages if plan is not None else ())])
    rels = delete_tombstone.sweep(memory_path, exclude=episodes)
    _commit(memory_path, f"Masked for a delete {date.today().isoformat()}", rels, TRIGGER_MASKED)
    return rels


def _names(memory_path: Path, page_id: str) -> tuple[str, ...]:
    from api.services import markdown_parser, revision_cascade

    path = Path(memory_path) / "entities" / f"{page_id}.md"
    if not path.is_file():
        return ()
    return tuple(revision_cascade._names_of(markdown_parser.header(path)[0]))  # noqa: SLF001


def _words_of(memory_path: Path, episode: str) -> str:
    from api.services import markdown_parser

    parsed = markdown_parser.parse(private_store.path(memory_path, episode))
    return f"{parsed.frontmatter.get('title') or ''}\n{parsed.body}"


def delete(memory_path: Path, episodes: list[str], *, forget: bool, by: str = "person",
           entry_id: str | None = None, masked_before: list[str] = ()) -> dict:
    """The person's Delete, plain or forgetting, recorded in Recently Deleted. The caller holds write admission.
    Raises ``episode_delete.DeleteRefused`` when the older version could not be kept (nothing changed then)."""
    from api.services import delete_tombstone, episode_delete, episode_forget, training_record

    memory_path = Path(memory_path)
    eps = [e for e in dict.fromkeys(episodes) if private_store.exists(private_store.path(memory_path, e))]
    about = _about(memory_path, eps)
    entry_id = entry_id or f"rd_{secrets.token_hex(6)}"
    plan = episode_forget.plan(memory_path, eps) if forget else None
    masked = _mask(memory_path, entry_id, eps, plan)
    if forget and masked:
        plan = episode_forget.plan(memory_path, eps)   # what the masked turns kept alive no longer counts
        delete_tombstone.remove(memory_path, entry_id)
        delete_tombstone.add(memory_path, entry_id, names=_tombstone_names(memory_path, plan.pages, eps),
                             ids=[*eps, *plan.pages])
    said = [_words_of(memory_path, e) for e in eps]
    titles = _own_titles(memory_path, eps)
    out = episode_delete.delete(memory_path, eps, by=by)
    commits = [c for c in dict.fromkeys(_last_commit(memory_path, DELETE_TRIGGER, private_store.rel(e)) for e in eps) if c]
    forgot = 0
    if plan is not None:
        forgotten = episode_forget.apply(memory_path, plan)
        paths = forgotten.pop("paths", [])
        if paths:
            sha = _last_commit(memory_path, episode_forget.TRIGGER, paths[0])
            if sha:
                commits.append(sha)
                forgot = 1
        out["forgotten"] = forgotten
    out["masked"] = len(masked)
    if not out.get("deleted"):
        delete_tombstone.remove(memory_path, entry_id)
        return out
    # G283: at once, not in 30 days. Restoring the conversation does not bring these records back.
    training_record.forget(
        episodes=eps, pages=plan.pages if plan is not None else (), facts=plan.claims if plan is not None else (),
        names=[n for page in (plan.pages.values() if plan is not None else ()) for n in page],
        texts=[*said, *training_record.removed_lines(memory_path, commits[len(commits) - forgot:])])
    now = _now()
    entry = {"id": entry_id, "kind": "forget" if forget else "delete", "state": "deleted",
             "at": now.isoformat(timespec="seconds"), "expires": (now.date() + timedelta(days=DAYS)).isoformat(),
             "episodes": eps, "by": by, "commits": commits, **about,
             # Every conversation's title: the emptying looks for them in Cicada's own stores (`forget_reach`).
             "titles": titles,
             # The conversations this deletion masked: the hard delete masks their older versions too.
             "masked": sorted({*masked_before, *masked}),
             "plan": plan.to_dict() if plan is not None else None,
             "counts": {k: v for k, v in (out.get("forgotten") or {}).items() if isinstance(v, int)}}
    with _LOCK:
        entries = [e for e in load(memory_path) if e.get("id") != entry_id]
        entries.append(entry)
        _save(memory_path, entries)
    out["entry"] = entry_id
    return out


# --------------------------------------------------------------------------- an agent's request (ruling 98 (D))

#: A conversation's file name in ``episodes/`` as a request or the route names it: no separator, so never a path.
EPISODE_STEM = episode_ids.EPISODE_STEM_RE


def request(memory_path: Path, episodes: list[str], *, forget: bool, by: str) -> dict:
    """An agent asks the person to delete these conversations. Nothing is deleted; the conversations still waiting
    that name what would be forgotten are masked now (the request itself must not feed memory)."""
    from api.services import episode_delete, episode_forget, markdown_parser

    memory_path = Path(memory_path)
    eps = []
    for e in dict.fromkeys(episodes):
        if not EPISODE_STEM.fullmatch(str(e or "")):  # an agent names them: one file name in episodes/, never a path
            continue
        path = private_store.path(memory_path, e)
        if private_store.exists(path) and not episode_delete.is_deleted(markdown_parser.header(path)[0]):
            eps.append(e)
    if not eps:
        return {"requested": 0}
    with _LOCK:
        for e in load(memory_path):
            if e.get("state") == "requested" and set(e.get("episodes") or []) == set(eps):
                return {"requested": 0, "entry": e["id"], "already": True}
    entry_id = f"rd_{secrets.token_hex(6)}"
    plan = episode_forget.plan(memory_path, eps) if forget else None
    masked = _mask(memory_path, entry_id, eps, plan)
    entry = {"id": entry_id, "kind": "forget" if forget else "delete", "state": "requested",
             "at": _now().isoformat(timespec="seconds"), "episodes": eps, "by": by, **_about(memory_path, eps),
             "masked": masked,
             "counts": episode_forget.summary(memory_path, episode_forget.plan(memory_path, eps)) if forget else {}}
    entry["counts"] = {k: v for k, v in entry["counts"].items() if isinstance(v, int)}
    with _LOCK:
        entries = load(memory_path)
        entries.append(entry)
        _save(memory_path, entries)
    return {"requested": len(eps), "entry": entry_id, "masked": len(masked)}


def _take(memory_path: Path, entry_id: str, state: str) -> dict:
    for e in load(memory_path):
        if e.get("id") == entry_id and e.get("state") == state:
            return e
    raise KeyError(entry_id)


def confirm(memory_path: Path, entry_id: str) -> dict:
    """The person's OK on an agent's request: the delete it asked for, under the same entry id."""
    entry = _take(memory_path, entry_id, "requested")
    with _LOCK:
        _save(memory_path, [e for e in load(memory_path) if e.get("id") != entry_id])
    return delete(memory_path, list(entry.get("episodes") or []), forget=entry.get("kind") == "forget",
                  by="person", entry_id=entry_id, masked_before=list(entry.get("masked") or []))


def dismiss(memory_path: Path, entry_id: str) -> None:
    """The person says no to an agent's request: it goes, with its tombstone (masked turns stay masked)."""
    from api.services import delete_tombstone

    _take(memory_path, entry_id, "requested")
    with _LOCK:
        _save(memory_path, [e for e in load(memory_path) if e.get("id") != entry_id])
    delete_tombstone.remove(memory_path, entry_id)


# --------------------------------------------------------------------------- restore


def _show(memory_path: Path, spec: str) -> bytes | None:
    proc = subprocess.run(["git", "show", spec], cwd=str(memory_path), capture_output=True, timeout=60)
    return proc.stdout if proc.returncode == 0 else None


def _changed(memory_path: Path, sha: str) -> list[str]:
    proc = subprocess.run(["git", "diff-tree", "--no-commit-id", "-r", "--name-only", "-z", f"{sha}^", sha],
                          cwd=str(memory_path), capture_output=True, timeout=60)
    if proc.returncode != 0:
        raise RestoreRefused("This deletion's history could not be read, so nothing was restored.")
    return [p for p in proc.stdout.decode().split("\0") if p]


def _merge(current: bytes | None, base: bytes | None, before: bytes | None) -> bytes | None:
    """``current`` with the change ``before`` -> ``base`` undone; raises :class:`RestoreRefused` on a conflict.
    ``None`` is a file that does not exist."""
    if current == base:
        return before
    if base is None:           # the deletion created the file (none does today): it goes only if unchanged since
        raise RestoreRefused("Something was written there since, so nothing was restored.")
    if current is None:        # removed by the deletion, and still absent
        if before is None:
            return None
        if base is None:
            return before
        raise RestoreRefused("Something was removed there since, so nothing was restored.")
    with tempfile.TemporaryDirectory() as tmp:
        cur, old, new = (Path(tmp) / n for n in ("current", "base", "before"))
        cur.write_bytes(current)
        old.write_bytes(base)
        new.write_bytes(before or b"")
        proc = subprocess.run(["git", "merge-file", "-p", "-q", str(cur), str(old), str(new)], capture_output=True,
                              timeout=60)
    if proc.returncode != 0:
        raise RestoreRefused("Those pages changed since in the same places, so nothing was restored.")
    return proc.stdout


def restore(memory_path: Path, entry_id: str) -> dict:
    """Put back what one deletion removed. The caller holds write admission."""
    from api.services import (bank_index, delete_tombstone, git_service, markdown_parser, page_lock, search_index,
                              settle_guard)

    memory_path = Path(memory_path)
    try:
        entry = _take(memory_path, entry_id, "deleted")
    except KeyError as exc:
        raise RestoreRefused("It is no longer in Recently Deleted.") from exc
    if entry.get("mergedFrom"):
        # G132: deleted on another computer before its memory was brought in; its words never came here.
        raise RestoreRefused("It was deleted on the other computer before its memory came here, so it cannot be put "
                             "back here. It goes for good when its days are up.")
    with page_lock.page_lock(memory_path), git_service.write_lock(memory_path):
        files: dict[str, bytes | None] = {}
        for sha in reversed(entry.get("commits") or []):
            for rel in _changed(memory_path, sha):
                if rel not in files:
                    path = memory_path / rel
                    files[rel] = private_store.read_bytes(path) if private_store.exists(path) else None
                files[rel] = _merge(files[rel], _show(memory_path, f"{sha}:{rel}"), _show(memory_path, f"{sha}^:{rel}"))
        for rel, data in files.items():
            path = memory_path / rel
            settle_guard.writing(path)
            if data is None:
                private_store.unlink(path, missing_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                markdown_parser._replace(path, data)  # noqa: SLF001 - the atomic writer
            settle_guard.wrote(path, None)
        markdown_parser.invalidate_pages(memory_path)
        bank_index.invalidate(memory_path)
        rels = sorted(files)
        if rels:
            git_service.commit_touched_sync(memory_path, git_service.build_commit_message(
                f"Restored by the person {date.today().isoformat()}",
                [f"{r}: updated (trigger: {TRIGGER_RESTORED})" for r in rels], authors=["user"]), rels)
    with _LOCK:
        _save(memory_path, [e for e in load(memory_path) if e.get("id") != entry_id])
    delete_tombstone.remove(memory_path, entry_id)
    try:
        search_index.rebuild_fresh(memory_path)
    except Exception as exc:  # noqa: BLE001 - derived
        logger.warning(f"Search index rebuild after a restore failed: {type(exc).__name__}")
    return {"restored": len(entry.get("episodes") or []), "files": len(files)}

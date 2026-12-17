"""The backup computer's own store of dated versions (G282, owner 2026-12-14: "maybe the backup can be a feature, and we
can have a backup sync in one of the machines as an option").

**Where.** ``$CICADA_HOME/backup/store/<bank id>/``: ``history.git`` (a bare repository holding every version's
objects) and ``versions.json`` (one record per version). Outside every bank, outside the copy this computer may keep,
under this computer's own user.

**A version** is the home's refs at one moment, kept as ``refs/v/<stamp>/<the home's ref name>`` (``refs/v/
20261215T041200Z/heads/main``). Git's objects are named by their content, so a new version only adds objects: nothing
the home sends can change a version already here. Damage on the home arrives, at worst, as one more version.

**Only two things change a version, both run here:**

1. :func:`apply_keep`, the keep rule, with this computer's own counts (:data:`KEEP`: every version of the newest 24
   hours, the newest version of each of the last 7 days that have one, the last 4 weeks, the last 6 months). Counted in versions, never against the clock, so
   a home that stops sending never ages its last versions away.
2. :func:`apply_purge`, a hard delete on the home (ruling 98): the home's old-to-new commit map for that emptying
   (``history_purge``), commit ids only. Each version taken before it moves to the rewritten commits, the old objects
   are pruned, and every replaced blob is checked gone. A map that would remove more than :func:`_too_many` files from
   any version is held, nothing changed, and said: that is what damage looks like, and a backup is there to survive it.
   A version the map cannot reach (its map is missing) is dropped, never kept holding what was deleted.

Nothing from a file reaches a log: counts, stamps and ids only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from loguru import logger

from api.services import private_store

#: The keep rule's counts. This computer's own: the home never sends them, so it can never ask for fewer.
KEEP = {"daily": int(os.environ.get("CICADA_BACKUP_KEEP_DAILY", "7") or 7),
        "weekly": int(os.environ.get("CICADA_BACKUP_KEEP_WEEKLY", "4") or 4),
        "monthly": int(os.environ.get("CICADA_BACKUP_KEEP_MONTHLY", "6") or 6)}
_TIMEOUT_S = 3600
_STAMP = re.compile(r"^\d{8}T\d{6}Z$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_REF = re.compile(r"^refs/[A-Za-z0-9._/-]+$")
_LOCK = threading.RLock()


class StoreError(Exception):
    """A step did not happen; what was here before is unchanged."""


class PurgeHeld(StoreError):
    """A purge map would remove too much: held, nothing changed."""


def root() -> Path:
    path = private_store.home("backup", "store")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _clean_id(bank_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{8,64}", str(bank_id or "")):
        raise StoreError("not a bank id")
    return bank_id


def bank_dir(bank_id: str) -> Path:
    return root() / _clean_id(bank_id)


def stamp(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def stamp_time(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def _git(cwd: Path, *args: str, check: bool = True, input: bytes | None = None, timeout: float = _TIMEOUT_S) -> str:
    proc = subprocess.run(["git", "-c", "gc.auto=0", *args], cwd=str(cwd), capture_output=True, input=input,
                          timeout=timeout)
    if check and proc.returncode != 0:
        raise StoreError(f"git {args[0]} failed")
    return proc.stdout.decode("utf-8", errors="replace")


def _repo(bank_id: str, *, create: bool = True) -> Path:
    path = bank_dir(bank_id) / "history.git"
    if not path.is_dir():
        if not create:
            raise StoreError("no backup of this memory here")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _git(path.parent, "init", "-q", "--bare", path.name)
        # No reflog keeps a pruned object alive; no automatic gc runs mid-step.
        _git(path, "config", "core.logAllRefUpdates", "false")
        _git(path, "config", "gc.auto", "0")
    return path


# --------------------------------------------------------------------------- the record

def _meta_path(bank_id: str) -> Path:
    return bank_dir(bank_id) / "versions.json"


def meta(bank_id: str) -> dict:
    try:
        data = json.loads(private_store.read_text(_meta_path(bank_id)))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, StoreError):
        return {}


def _save_meta(bank_id: str, data: dict) -> None:
    path = _meta_path(bank_id)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    private_store.write_text(path, json.dumps(data, indent=1, sort_keys=True))


def versions(bank_id: str) -> list[dict]:
    """Newest first."""
    rows = [v for v in (meta(bank_id).get("versions") or []) if isinstance(v, dict) and _STAMP.match(str(v.get("stamp")))]
    return sorted(rows, key=lambda v: v["stamp"], reverse=True)


def bank_ids() -> list[str]:
    try:
        return [p.name for p in private_store.paths(root(), "*") if (p / "versions.json").is_file()]
    except OSError:
        return []


def has(bank_id: str, shas) -> list[str]:
    """Which of ``shas`` this store holds as commits."""
    shas = [s for s in shas if _SHA.match(str(s))]
    if not shas or not (bank_dir(bank_id) / "history.git").is_dir():
        return []
    out = _git(_repo(bank_id), "cat-file", "--batch-check", input=("\n".join(f"{s}^{{commit}}" for s in shas) + "\n")
               .encode(), check=False)
    found = []
    for want, line in zip(shas, out.splitlines()):
        if not line.endswith("missing"):
            found.append(want)
    return found


def tips(bank_id: str) -> list[str]:
    """The commits of the newest version: what the home need not send again."""
    rows = versions(bank_id)
    return sorted(set((rows[0].get("refs") or {}).values())) if rows else []


# --------------------------------------------------------------------------- taking a version

def fetch_bundle(bank_id: str, bundle: Path) -> None:
    """Add a bundle's objects. Its refs land under a scratch name that is removed at once: a version is made only by
    :func:`add_version`, from the home's own list."""
    repo = _repo(bank_id)
    with _LOCK:
        _git(repo, "bundle", "verify", "-q", str(bundle))
        _git(repo, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(bundle), "+refs/*:refs/incoming/*")
        _drop_namespace(repo, "refs/incoming/")


def _drop_namespace(repo: Path, prefix: str) -> int:
    names = [n for n in _git(repo, "for-each-ref", "--format=%(refname)", prefix).split() if n]
    if names:
        _git(repo, "update-ref", "--stdin", input="".join(f"delete {n}\n" for n in names).encode())
    return len(names)


def add_version(bank_id: str, refs: dict[str, str], *, branch: str = "main", name: str = "", generation: int = 0,
                now: datetime | None = None, check: bool = True) -> dict:
    """Record the home's refs as one version. Every commit must already be here (:func:`fetch_bundle`); the version
    is checked (``git fsck``) before its record is written, and on any failure its refs go again."""
    refs = {str(k): str(v) for k, v in (refs or {}).items() if _REF.match(str(k)) and _SHA.match(str(v))
            and not str(k).startswith(("refs/v/", "refs/incoming/"))}
    if not refs:
        raise StoreError("the home named no history")
    head_ref = f"refs/heads/{branch}" if f"refs/heads/{branch}" in refs else sorted(refs)[0]
    missing = sorted(set(refs.values()) - set(has(bank_id, refs.values())))
    if missing:
        raise StoreError(f"{len(missing)} commits are not here yet")
    repo = _repo(bank_id)
    when = now or datetime.now(timezone.utc)
    st = stamp(when)
    with _LOCK:
        rows = versions(bank_id)
        if any(v["stamp"] == st for v in rows):
            raise StoreError("a version with this stamp exists")
        prefix = f"refs/v/{st}/"
        _git(repo, "update-ref", "--stdin", input="".join(
            f"create {prefix}{ref[len('refs/'):]} {sha}\n" for ref, sha in refs.items()).encode())
        try:
            if check:
                fsck(bank_id)
            files = int(_git(repo, "ls-tree", "-r", "--name-only", "-z", refs[head_ref]).count("\0"))
        except Exception:
            _drop_namespace(repo, prefix)
            raise
        row = {"stamp": st, "at": when.astimezone(timezone.utc).isoformat(timespec="seconds"), "refs": refs,
               "head": refs[head_ref], "branch": head_ref[len("refs/heads/"):] if head_ref.startswith("refs/heads/")
               else "main", "files": files, "generation": int(generation), "checked": "ok" if check else "skipped"}
        data = meta(bank_id)
        data["versions"] = [row, *rows]
        data["bankId"] = bank_id
        if name:
            data["name"] = name
        data.setdefault("purged", int(generation))
        _save_meta(bank_id, data)
    return row


def fsck(bank_id: str) -> None:
    proc = subprocess.run(["git", "fsck", "--no-dangling", "--no-progress"], cwd=str(_repo(bank_id, create=False)),
                          capture_output=True, timeout=_TIMEOUT_S)
    if proc.returncode != 0:
        raise StoreError("the backup did not check out whole (git fsck)")


def import_folder(bank_id: str, source: Path, *, name: str, when: datetime, generation: int = 0) -> dict:
    """Fold a plain copy of a bank folder (a manual first copy) in as one dated version, taken under the home's purge
    ``generation`` at ``when``."""
    source = Path(source)
    if not (source / ".git").exists():
        raise StoreError("not a memory folder with history")
    repo = _repo(bank_id)
    raw = _git(source, "for-each-ref", "--format=%(refname) %(objectname) %(objecttype)")
    refs = {r: s for r, s, t in (line.split() for line in raw.splitlines() if line.count(" ") == 2)
            if t == "commit" and r.startswith(("refs/heads/", "refs/cicada/"))}
    branch = _git(source, "symbolic-ref", "-q", "--short", "HEAD", check=False).strip() or "main"
    with _LOCK:
        _git(repo, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(source.resolve()),
             *(f"+{r}:refs/incoming/{r[len('refs/'):]}" for r in refs))
        _drop_namespace(repo, "refs/incoming/")
    return add_version(bank_id, refs, branch=branch, name=name, generation=generation, now=when)


# --------------------------------------------------------------------------- the keep rule

def keep_set(stamps: list[str], keep: dict | None = None) -> set[str]:
    """Which versions the keep rule keeps: every version of the newest 24 hours, the newest of each of the last
    ``daily`` days that have a version, the last ``weekly`` ISO weeks, the last ``monthly`` months."""
    keep = keep or KEEP
    ordered = sorted((s for s in stamps if _STAMP.match(s)), reverse=True)
    kept: set[str] = set(ordered[:1])
    if ordered and keep.get("recent", True):
        # Every version of the newest 24 hours: a "Back up now" never takes the place of that morning's version.
        newest = stamp_time(ordered[0])
        kept.update(s for s in ordered if newest - stamp_time(s) < timedelta(hours=24))
    for count, key in ((keep.get("daily", 7), lambda t: t.date().isoformat()),
                       (keep.get("weekly", 4), lambda t: "%d-W%02d" % t.isocalendar()[:2]),
                       (keep.get("monthly", 6), lambda t: t.strftime("%Y-%m"))):
        seen: list[str] = []
        for s in ordered:
            k = key(stamp_time(s))
            if k in seen:
                continue
            seen.append(k)
            if len(seen) > count:
                break
            kept.add(s)
    return kept


def apply_keep(bank_id: str, keep: dict | None = None) -> int:
    """Run the keep rule here: the versions it does not keep go, with every object no kept version holds."""
    with _LOCK:
        rows = versions(bank_id)
        kept = keep_set([v["stamp"] for v in rows], keep)
        gone = [v for v in rows if v["stamp"] not in kept]
        if not gone:
            return 0
        _remove(bank_id, [v["stamp"] for v in gone])
        return len(gone)


def _remove(bank_id: str, stamps: list[str]) -> None:
    repo = _repo(bank_id, create=False)
    for st in stamps:
        _drop_namespace(repo, f"refs/v/{st}/")
    data = meta(bank_id)
    data["versions"] = [v for v in versions(bank_id) if v["stamp"] not in set(stamps)]
    _save_meta(bank_id, data)
    prune(bank_id)


def prune(bank_id: str) -> None:
    repo = _repo(bank_id, create=False)
    _git(repo, "reflog", "expire", "--expire=now", "--expire-unreachable=now", "--all", check=False)
    _git(repo, "gc", "--prune=now", "--quiet")


# --------------------------------------------------------------------------- a hard delete reaching the backup

def _too_many(files: int) -> int:
    return max(50, files // 20)


def needs_purge(bank_id: str, generation: int) -> bool:
    return int(meta(bank_id).get("purged") or 0) < int(generation)


def apply_purge(bank_id: str, generation: int, record: dict | None) -> dict:
    """Bring every version taken before purge ``generation`` to the home's rewritten history (``record``:
    ``{"mapping": {old: new}, "replaced": [blob ids]}``, the rewritten commits already fetched here). ``record``
    None (the home has no map for it): the versions it should have reached are dropped. Raises :class:`PurgeHeld`."""
    generation = int(generation)
    with _LOCK:
        rows = versions(bank_id)
        before = [v for v in rows if int(v.get("generation") or 0) < generation]
        out = {"generation": generation, "moved": 0, "dropped": 0, "objectsLeft": 0}
        if record is None:
            if before:
                _remove(bank_id, [v["stamp"] for v in before])
            out["dropped"] = len(before)
        else:
            mapping = {k: v for k, v in (record.get("mapping") or {}).items() if _SHA.match(k) and _SHA.match(v)}
            repo = _repo(bank_id, create=False)
            moves: list[tuple[str, str, str]] = []
            for v in before:
                new_refs = {}
                for ref, sha in (v.get("refs") or {}).items():
                    new = mapping.get(sha, sha)
                    if new != sha and not has(bank_id, [new]):
                        raise StoreError("the rewritten history is not here yet")
                    new_refs[ref] = new
                    if new != sha:
                        moves.append((f"refs/v/{v['stamp']}/{ref[len('refs/'):]}", new, sha))
                head = new_refs.get(f"refs/heads/{v.get('branch') or 'main'}") or v.get("head")
                if head != v.get("head"):
                    removed = _git(repo, "diff", "--name-only", "--diff-filter=D", "-z", v["head"], head).count("\0")
                    if removed > _too_many(int(v.get("files") or 0)):
                        raise PurgeHeld(f"A delete on the computer that holds this memory would remove {removed} "
                                        f"files from the backup of {v['stamp'][:8]}; it is held and nothing changed.")
                v["refs"], v["head"], v["generation"] = new_refs, head, generation
            if moves:
                _git(repo, "update-ref", "--stdin", input="".join(
                    f"update {ref} {new} {old}\n" for ref, new, old in moves).encode())
            data = meta(bank_id)
            by_stamp = {v["stamp"]: v for v in before}
            data["versions"] = [by_stamp.get(v["stamp"], v) for v in versions(bank_id)]
            _save_meta(bank_id, data)
            prune(bank_id)
            replaced = [s for s in record.get("replaced") or [] if _SHA.match(str(s))]
            if replaced:
                left = _git(repo, "cat-file", "--batch-check", input=("\n".join(replaced) + "\n").encode())
                out["objectsLeft"] = sum(1 for line in left.splitlines() if line and not line.endswith(" missing"))
            out["moved"] = len(before)
        data = meta(bank_id)
        data["purged"] = max(generation, int(data.get("purged") or 0))
        _save_meta(bank_id, data)
        logger.info(f"backup: purge {generation} reached {out['moved']} versions, dropped {out['dropped']}, "
                    f"{out['objectsLeft']} objects left")
        return out


# --------------------------------------------------------------------------- restoring

@dataclass
class Opened:
    """One version as a repository of its own: its refs under their own names, ``HEAD`` on its branch."""
    path: Path
    folder: Path
    head: str

    def cleanup(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


def _version(bank_id: str, version: str) -> dict:
    row = next((v for v in versions(bank_id) if v["stamp"] == version), None)
    if row is None:
        raise StoreError("no such version")
    return row


def open_version(bank_id: str, version: str) -> Opened:
    """A scratch repository holding exactly this version, checked (``git fsck``) on its own."""
    row = _version(bank_id, version)
    repo = _repo(bank_id, create=False)
    folder = Path(tempfile.mkdtemp(prefix="cicada-restore-"))
    os.chmod(folder, 0o700)
    try:
        path = folder / "version.git"
        _git(folder, "init", "-q", "--bare", path.name)
        _git(path, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(repo),
             f"+refs/v/{version}/*:refs/*")
        _git(path, "symbolic-ref", "HEAD", f"refs/heads/{row.get('branch') or 'main'}")
        if _git(path, "rev-parse", "HEAD").strip() != row["head"]:
            raise StoreError("the version did not open as it was kept")
        proc = subprocess.run(["git", "fsck", "--no-dangling", "--no-progress"], cwd=str(path), capture_output=True,
                              timeout=_TIMEOUT_S)
        if proc.returncode != 0:
            raise StoreError("the version did not check out whole (git fsck)")
        return Opened(path, folder, row["head"])
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def version_bundle(bank_id: str, version: str) -> tuple[Path, Opened]:
    """One version as a bundle (``HEAD`` and every ref), for the home to restore from."""
    opened = open_version(bank_id, version)
    out = opened.folder / "version.bundle"
    try:
        _git(opened.path, "bundle", "create", "-q", str(out), "--all")
    except BaseException:
        opened.cleanup()
        raise
    return out, opened


def export(bank_id: str, version: str, dest: Path) -> dict:
    """A plain memory folder of one version at ``dest`` (which must not exist): this computer's own restore, for when
    the computer that held the memory is gone."""
    dest = Path(dest).expanduser()
    if dest.exists():
        raise StoreError("that folder already exists")
    opened = open_version(bank_id, version)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        _git(dest.parent, "clone", "-q", "--no-hardlinks", str(opened.path), dest.name)
        _git(dest, "remote", "remove", "origin", check=False)
        files = int(_git(dest, "ls-files", "-z").count("\0"))
        return {"path": str(dest), "head": opened.head, "files": files}
    finally:
        opened.cleanup()


def size_bytes(bank_id: str | None = None) -> int:
    base = bank_dir(bank_id) if bank_id else root()
    total = 0
    with private_store.raw("counts the store's sizes"):
        for dirpath, _dirs, files in os.walk(base):
            for f in files:
                try:
                    total += os.lstat(os.path.join(dirpath, f)).st_size
                except OSError:
                    pass
    return total

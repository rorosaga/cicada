"""A memory as one file, for the person's other Mac (G279, stage 2): making it, and opening it there.

**What is in it.** Everything, as the person's own: every page and conversation with the whole git history; what isn't
saved in the history yet; the hidden phone numbers and Recently Deleted unless unticked; and the list that keeps
deleted things deleted. Never a sign-in, a key, a photo from Contacts, an activity trace or a search index. Always
behind a password (`sealed_memory` is the file's outside). Inside is a zip:

- ``contents.json``: the format, what it is for, the day, the memory's name and id, counts, and the size and sha256 of
  every other part. A part this Cicada doesn't know is named to the person, never dropped in silence.
- ``history.bundle``: a git bundle. Never a ``.git`` folder: its settings can name commands to run.
- ``outside.json``: what lives beside the memory (the numbers with their key, the deleted list, Recently Deleted).

**Making it only reads the memory.** What isn't committed goes into one commit of a scratch repository that borrows the
memory's objects, so no ref, index or file of the memory moves. Recently Deleted unticked means its words are gone from
the file's history too: the scratch history is rewritten by the rules that empty it (`hard_delete`). The memory is
never on disk in one piece in the clear: the bundle goes to the sealing program as git makes it.

**Opening it.** The file is data. It waits in ``$CICADA_HOME/incoming/<id>/``, private, for at most a day. A part whose
sum is wrong, a link, a nested repository, a path outside the memory or more than :data:`MOST_BYTES` is refused before
a file is written. Then, by what the open memory is (:func:`_choice`):

- it holds no conversation: the file becomes a memory of its own, and that one opens;
- it holds conversations: the bring-in's review (`bring_in`, ruling 109), undoable, with no other computer to tell;
- it holds this memory already, or is a copy of it: it can only be opened beside this one.

A memory from a file has an id of its own: the two Macs are two memories from then on, and never one that a backup or a
sync could take for the other. An export made before this file existed opens too, plain or protected.

No model, no network. Logs carry counts and codes, never a title, a name or a word.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

from loguru import logger

from api.services import private_store, sealed_export, sealed_memory

SUFFIX = ".cicada"
FOR_OWN_MAC, FOR_SOMEONE = "own_mac", "someone"
#: What a file for someone else holds when it has no password: the zip that would have been sealed.
OPEN_PART = "memory.zip"
CONTENTS, BUNDLE, OUTSIDE = "contents.json", "history.bundle", "outside.json"
_PARTS = (CONTENTS, BUNDLE, OUTSIDE)
INCOMING = "incoming"
_FILE, _OPENED, _MEMORY = "file", "opened.json", "b"
KEPT_S = 24 * 3600
MOST_BYTES = 32 * 1024 ** 3
MOST_FILES = 2_000_000
_MOST_CONTENTS = 1024 ** 2
_MOST_OUTSIDE = 256 * 1024 ** 2
#: Left free on the disk, whatever a file says it needs.
_FREE = 1024 ** 3
TIMEOUT_S = 3600
ID_RE = re.compile(r"^[0-9a-f]{16}$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
_KEPT = "refs/cicada/merged/"
#: Nothing in a file may run or follow anything here, whatever git's settings on this Mac say.
_SAFE = ("-c", "core.hooksPath=/dev/null", "-c", "core.symlinks=false", "-c", "core.fsmonitor=false",
         "-c", "gc.auto=0", "-c", "core.autocrlf=false", "-c", "commit.gpgSign=false",
         "-c", "user.name=Cicada", "-c", "user.email=cicada@localhost")
_LOCK = threading.Lock()

FAILED = "The file couldn't be made, so nothing was exported. Try again."
NOT_OURS = "That isn't a Cicada memory."
NEWER = "A newer Cicada made this file. Update Cicada first, then open it again."
DAMAGED = "This file is damaged or incomplete. Nothing was opened."
WRONG_PASSWORD = "That password doesn't open this file."
TOO_BIG = "There isn't enough space on this Mac to open this file."
GONE = "This file isn't here any more. Open it again."
FOLLOWS = "This Mac follows your other one, so its memory is already here."
SAME = "This memory is already in the one you have open."


class FileRefused(Exception):
    """Nothing was made or opened; the message says why, in words for the person."""

    def __init__(self, sentence: str, code: str, status: int = 409):
        super().__init__(sentence)
        self.code, self.status = code, status


def _git(cwd: Path, *args: str, input: bytes | None = None, env: dict | None = None, check: bool = True) -> str:
    proc = subprocess.run(["git", *_SAFE, *args], cwd=str(cwd), capture_output=True, timeout=TIMEOUT_S, input=input,
                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", **(env or {})})
    if check and proc.returncode != 0:
        raise FileRefused(DAMAGED, "git_failed", 422)
    return proc.stdout.decode("utf-8", "surrogateescape").strip("\n")


def _counts(root: Path) -> dict[str, int]:
    pages = root / "entities"
    return {"pages": sum(1 for p in pages.glob("*.md")) if pages.is_dir() else 0,
            "conversations": len(private_store.names(private_store.folder(root), "ep_*.md"))}


# --------------------------------------------------------------------------------------------------- making it

def _scratch(bank: Path, folder: Path) -> Path:
    """A repository in ``folder`` whose ``HEAD`` is the memory as it is this moment, saved or not. It borrows the
    memory's objects and writes only its own."""
    from api.services import bank_registry, git_service, home_move

    repo = folder / "repo"
    _git(folder, "init", "-q", "-b", "main", repo.name)
    if not (bank / ".git").exists():
        raise FileRefused("This memory has no history yet, so it can't go to another Mac.", "no_history")
    objects = bank_registry._git_dir(bank) / "objects"   # noqa: SLF001 - a worktree's objects are its common dir's
    (repo / ".git" / "objects" / "info").mkdir(parents=True, exist_ok=True)
    (repo / ".git" / "objects" / "info" / "alternates").write_text(f"{objects.resolve()}\n", encoding="utf-8")
    with git_service.write_lock(bank):
        head = _git(bank, "rev-parse", "HEAD")
        kept = [line.split(" ", 1) for line in _git(
            bank, "for-each-ref", "--format=%(objectname) %(refname)", _KEPT).splitlines() if " " in line]
        for sha, ref in [[head, "refs/heads/main"], *kept]:
            _git(repo, "update-ref", ref, sha)
        env = {"GIT_DIR": str(repo / ".git"), "GIT_WORK_TREE": str(bank)}
        _git(bank, "read-tree", "HEAD", env=env)
        loose = {p for p in home_move._tracked_dirty(bank) if p != home_move.CURSOR}   # noqa: SLF001
        # At the memory's top only the marks of the one-time steps it has been through (``.decay_classed``) go: without
        # them the other Mac would run every one of them again. Any other loose file there is this computer's own.
        loose |= {p for p in home_move._untracked(bank)   # noqa: SLF001
                  if "/" in p or (p.startswith(".") and p != ".DS_Store")}
        loose = {p for p in loose if not (bank / p).is_symlink()}
        if loose:
            _git(bank, "update-index", "-z", "--add", "--remove", "--stdin", env=env,
                 input=("\0".join(sorted(loose)) + "\0").encode("utf-8", "surrogateescape"))
            tree = _git(bank, "write-tree", env=env)
            if tree != _git(repo, "rev-parse", "HEAD^{tree}"):
                message = f"Not saved in the history yet when this memory was exported {date.today().isoformat()}"
                _git(repo, "update-ref", "refs/heads/main", _git(repo, "commit-tree", tree, "-p", head, "-m", message))
    return repo


def _without_deleted(bank: Path, repo: Path, folder: Path, entries: list[dict]) -> None:
    """The scratch history with every word in Recently Deleted gone from it, by the rules that empty it for good. The
    memory as it is now stays the same, byte for byte (`history_purge` checks)."""
    from api.services import hard_delete, history_purge

    try:
        spec, _about = hard_delete._spec(bank, entries)   # noqa: SLF001 - one rule for what goes
        history_purge.rewrite(repo, spec, workdir=folder / "work")
    except history_purge.PurgeFailed:
        raise FileRefused(FAILED, "rewrite_failed", 500) from None


def _numbers(bank: Path) -> dict | None:
    """The hidden numbers with the key their tokens are made by, so the ones on the pages still point at them."""
    from api.services import phone_numbers

    try:
        held = phone_numbers._read(bank.name)   # noqa: SLF001
    except phone_numbers.VaultUnavailable:
        raise FileRefused("The private file that holds your phone numbers can't be read. Untick them to export the "
                          "rest.", "numbers_unreadable") from None
    return {"key": held["key"], "numbers": held["numbers"]} if held and held["numbers"] else None


class _Part:
    """One part on its way into the zip: counted and summed as it goes."""

    def __init__(self, fh):
        self.fh, self.size, self.hash = fh, 0, hashlib.sha256()

    def write(self, data: bytes) -> None:
        self.size += len(data)
        self.hash.update(data)
        self.fh.write(data)

    def seen(self) -> dict:
        return {"size": self.size, "sha256": self.hash.hexdigest()}


def _write(repo: Path, outside: dict, contents: dict, pipe) -> None:
    kept = _git(repo, "for-each-ref", "--format=%(refname)", _KEPT).splitlines()
    with zipfile.ZipFile(pipe, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        parts = {}
        with zf.open(zipfile.ZipInfo(BUNDLE), "w", force_zip64=True) as fh:
            part = _Part(fh)
            git = subprocess.Popen(["git", *_SAFE, "bundle", "create", "-q", "-", "HEAD", *kept], cwd=str(repo),
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try:
                for block in iter(lambda: git.stdout.read(1 << 20), b""):
                    part.write(block)
                if git.wait() != 0:
                    raise sealed_export.SealError(FAILED)
            finally:
                git.kill()
                git.stdout.close()
                git.wait()
        parts[BUNDLE] = part.seen()
        with zf.open(zipfile.ZipInfo(OUTSIDE), "w") as fh:
            part = _Part(fh)
            part.write(json.dumps(outside).encode("utf-8"))
        parts[OUTSIDE] = part.seen()
        zf.writestr(CONTENTS, json.dumps({**contents, "parts": parts}))


@private_store.raw("packs a whole memory as git objects, never reading what one says")
def make(root: Path, name: str, password: str, *, numbers: bool = True, deleted: bool = True,
         now: datetime | None = None) -> Path:
    """The file, in ``$CICADA_HOME/exports/`` for the length of the response. The memory is only read."""
    from api.services import bank_registry, delete_tombstone, demo_guard, recently_deleted
    from api.version import __version__

    now = now or datetime.now(timezone.utc)
    secret = sealed_export.clean_password(password)
    exports = private_store.home("exports")
    out = bank_registry.export_path(root, name, exports, now=now, ending=SUFFIX)
    bank = Path(bank_registry.bank_dir(root, name))
    if demo_guard.is_demo(bank):
        raise FileRefused("The demo memory is on your other Mac already.", "demo")
    entries = [e for e in recently_deleted.load(bank) if e.get("state") == "deleted" and not e.get("mergedFrom")]
    folder = Path(tempfile.mkdtemp(prefix=".making-", dir=exports))
    os.chmod(folder, 0o700)
    try:
        vault = _numbers(bank) if numbers else None
        repo = _scratch(bank, folder)
        if not deleted and entries:
            _without_deleted(bank, repo, folder, entries)
        outside = {"deletedList": delete_tombstone.export_set(bank), "numbers": vault,
                   "recentlyDeleted": entries if deleted else []}
        contents = {"format": sealed_memory.FORMAT, "for": FOR_OWN_MAC, "cicada": __version__,
                    "made": now.isoformat(timespec="seconds"),
                    "memory": {"name": name, "id": bank_registry.bank_id(root, name)},
                    "head": _git(repo, "rev-parse", "HEAD"), **_counts(bank),
                    "numbers": len((vault or {}).get("numbers") or {}), "recentlyDeleted": len(outside["recentlyDeleted"])}
        header = {"cicada_memory": sealed_memory.FORMAT, "for": FOR_OWN_MAC, "cicada": __version__,
                  "made": now.date().isoformat()}
        sealed_export.seal(lambda pipe: _write(repo, outside, contents, pipe), out, secret,
                           program=(str(Path(sealed_memory.__file__).resolve()), "seal", str(out), json.dumps(header)))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    logger.info(f"memory file: made, {contents['conversations']} conversations, {contents['pages']} pages")
    return out


# --------------------------------------------------------------------------------------------------- a file arrives

def _root() -> Path:
    return private_store.home(INCOMING)


def _folder(file_id: str) -> Path:
    folder = _root() / file_id
    if not ID_RE.match(file_id or "") or not folder.is_dir():
        raise FileRefused(GONE, "gone", 404)
    return folder


@private_store.raw("removes files that waited to be opened")
def sweep(*, older_than: float = KEPT_S) -> int:
    """Whatever waited longer than a day goes: each is a whole memory. So does a scratch a stopped export left."""
    gone = 0
    for folder in [*(_root().iterdir() if _root().is_dir() else ()),
                   *(private_store.home("exports").glob(".making-*"))]:
        if folder.is_dir():
            try:
                if time.time() - folder.stat().st_mtime > older_than:
                    shutil.rmtree(folder, ignore_errors=True)
                    gone += 1
            except OSError:
                pass
    return gone


@private_store.raw("makes the private folder a file waits in")
def begin() -> tuple[str, Path]:
    """``(id, where its bytes go)`` of a file about to arrive."""
    sweep()
    file_id = secrets.token_hex(8)
    folder = _root() / file_id
    folder.mkdir(parents=True, mode=0o700)
    os.chmod(_root(), 0o700)
    return file_id, folder / _FILE


@private_store.raw("removes a file that waited to be opened")
def drop(file_id: str) -> None:
    if ID_RE.match(file_id or ""):
        shutil.rmtree(_root() / file_id, ignore_errors=True)


def room_for(size: int) -> bool:
    where = next(p for p in (_root(), *_root().parents) if p.exists())
    return size <= MOST_BYTES and shutil.disk_usage(where).free - size > _FREE


@private_store.raw("reads the outside of a file, before its password")
def look(file_id: str) -> dict:
    """What the file is, before a password: ``{id, kind, sealed, made, cicada}``. Refused, and gone, when it isn't one."""
    path = _folder(file_id) / _FILE
    try:
        return {"id": file_id, **_kind(path)}
    except FileRefused:
        drop(file_id)
        raise
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        drop(file_id)
        raise FileRefused(NOT_OURS, "not_ours", 422) from None


def _kind(path: Path) -> dict:
    with path.open("rb") as fh:
        if fh.read(len(sealed_memory.AGE)) == sealed_memory.AGE:
            return {"kind": "export", "sealed": True, "made": None, "cicada": None}
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        if sealed_memory.HEADER not in names:
            _top(zf)
            return {"kind": "export", "sealed": False, "made": None, "cicada": None}
        with zf.open(sealed_memory.HEADER) as fh:
            header = json.loads(fh.read(_MOST_CONTENTS))
        number = header.get("cicada_memory") if isinstance(header, dict) else None
        if not isinstance(number, int) or isinstance(number, bool):
            raise ValueError("header")
        if number > sealed_memory.FORMAT or header.get("for") not in (FOR_OWN_MAC, FOR_SOMEONE):
            raise FileRefused(NEWER, "newer", 409)
        if header["for"] == FOR_SOMEONE:
            sealed = sealed_memory.KEY in names and sealed_memory.MEMORY in names
            if not sealed and OPEN_PART not in names:
                raise FileRefused(DAMAGED, "damaged", 422)
            return {"kind": "pages", "sealed": sealed, "made": _day(header.get("made")),
                    "cicada": str(header.get("cicada") or "")[:40]}
        if sealed_memory.KEY not in names or sealed_memory.MEMORY not in names:
            raise FileRefused(DAMAGED, "damaged", 422)
        return {"kind": "memory", "sealed": True, "made": _day(header.get("made")),
                "cicada": str(header.get("cicada") or "")[:40]}


def _day(value) -> str | None:
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return None


# --------------------------------------------------------------------------------------------------- opening it

def _unseal(path: Path, target: Path, password: str) -> None:
    from api.services import osproc

    try:
        secret = sealed_export.clean_password(password)
    except sealed_export.SealError:
        raise FileRefused(WRONG_PASSWORD, "wrong_password", 422) from None
    most = min(MOST_BYTES, max(0, shutil.disk_usage(target.parent).free - _FREE))
    try:
        code = subprocess.run([sys.executable, "-I", str(Path(sealed_memory.__file__).resolve()), "open", str(path),
                               str(target), str(most)], input=secret.encode("utf-8") + b"\n", stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=TIMEOUT_S, **osproc.group()).returncode
    except (OSError, subprocess.SubprocessError):
        code = 1
    if code == 0:
        return
    private_store.unlink(target, missing_ok=True)
    if code == sealed_memory.WRONG_PASSWORD:
        raise FileRefused(WRONG_PASSWORD, "wrong_password", 422)
    if code == sealed_memory.TOO_MUCH:
        raise FileRefused(TOO_BIG, "too_big", 507)
    if code == sealed_memory.MISSING:
        raise FileRefused("This Cicada can't open a protected file yet. Update it, then try again.", "missing")
    raise FileRefused(DAMAGED, "damaged", 422)


def _copy(zf: zipfile.ZipFile, info: zipfile.ZipInfo, out, most: int) -> tuple[int, str]:
    """One member's bytes into ``out``, never more than ``most`` whatever its header says."""
    size, seen = 0, hashlib.sha256()
    with zf.open(info) as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            size += len(block)
            if size > most:
                raise FileRefused(DAMAGED, "damaged", 422)
            seen.update(block)
            out.write(block)
    return size, seen.hexdigest()


@private_store.raw("makes an empty memory folder for a file to be opened into")
def _new_repo(target: Path) -> None:
    from api.services import private_folder

    target.mkdir(mode=0o700)
    _git(target, "init", "-q", "-b", "main")
    private_folder.close(target)


def _check_tree(repo: Path) -> None:
    """Only plain files, and not more than a memory could be. Read from git before one of them is written."""
    total = count = 0
    for rec in _git(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", "HEAD").split("\0"):
        if not rec:
            continue
        mode, _kind_, _sha, size = rec.split("\t", 1)[0].split()
        if mode not in ("100644", "100755"):
            raise FileRefused(DAMAGED, "not_plain_files", 422)
        total += int(size)
        count += 1
    if total > MOST_BYTES or count > MOST_FILES:
        raise FileRefused(DAMAGED, "damaged", 422)
    if shutil.disk_usage(repo).free - total < _FREE:
        raise FileRefused(TOO_BIG, "too_big", 507)


def _from_ours(inner: Path, folder: Path) -> tuple[dict, dict]:
    """``(contents, outside)`` of a file of ours, its memory checked out at ``folder/b``."""
    with zipfile.ZipFile(inner) as zf:
        members = {i.filename: i for i in zf.infolist()}
        with zf.open(members[CONTENTS]) as fh:
            contents = json.loads(fh.read(_MOST_CONTENTS))
        if contents.get("format") != sealed_memory.FORMAT or contents.get("for") != FOR_OWN_MAC:
            raise FileRefused(NEWER, "newer", 409)
        parts = contents["parts"]
        bundle = folder / BUNDLE
        with bundle.open("xb") as fh:
            got = _copy(zf, members[BUNDLE], fh, MOST_BYTES)
        if got != (parts[BUNDLE]["size"], parts[BUNDLE]["sha256"]):
            raise FileRefused(DAMAGED, "damaged", 422)
        with tempfile.SpooledTemporaryFile(max_size=_MOST_OUTSIDE) as fh:
            got = _copy(zf, members[OUTSIDE], fh, _MOST_OUTSIDE)
            if got != (parts[OUTSIDE]["size"], parts[OUTSIDE]["sha256"]):
                raise FileRefused(DAMAGED, "damaged", 422)
            fh.seek(0)
            outside = json.loads(fh.read())
        unknown = sorted(str(n)[:80] for n in members if n not in _PARTS)
    inner.unlink()
    repo = folder / _MEMORY
    _new_repo(repo)
    _git(repo, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(bundle), "+HEAD:refs/heads/arrived",
         f"+{_KEPT}*:{_KEPT}*")
    bundle.unlink()
    head = str(contents.get("head") or "")
    if not _SHA_RE.match(head) or _git(repo, "rev-parse", "refs/heads/arrived") != head:
        raise FileRefused(DAMAGED, "damaged", 422)
    _git(repo, "update-ref", "refs/heads/main", head)
    _git(repo, "update-ref", "-d", "refs/heads/arrived")
    _git(repo, "fsck", "--no-dangling", "--no-progress")
    _check_tree(repo)
    _git(repo, "reset", "-q", "--hard", "HEAD")
    if not isinstance(outside, dict):
        raise ValueError("outside")
    return {**contents, "unknown": unknown[:20]}, _clean_outside(outside)


_OBJECT = re.compile(r"objects/(?:[0-9a-f]{2}/[0-9a-f]{38}|pack/pack-[0-9a-f]{40}\.(?:pack|idx))")
_REF = re.compile(r"(?:packed-refs|refs/(?:heads|cicada/merged)/[A-Za-z0-9._/-]+)")


def _top(zf: zipfile.ZipFile) -> str:
    """The one folder an export holds, when it is a memory."""
    names = [n for n in zf.namelist() if n]
    tops = {n.split("/", 1)[0] for n in names}
    if len(tops) != 1 or len(names) > MOST_FILES:
        raise FileRefused(NOT_OURS, "not_ours", 422)
    top = tops.pop()
    if not any(n.startswith((f"{top}/entities/", f"{top}/episodes/")) for n in names):
        raise FileRefused(NOT_OURS, "not_ours", 422)
    return top


def _plain_path(rel: str) -> bool:
    parts = rel.split("/")
    return bool(rel) and not any(p in ("", ".", "..") or "\\" in p or "\0" in p or p.casefold().startswith(".git") and
                                 p != ".gitignore" for p in parts)


def _from_export(inner: Path, folder: Path) -> tuple[dict, dict]:
    """An export from before this file: its files, and its history when it holds one. Of its ``.git`` only the objects and
    the branches are taken, into a repository made here: never its settings, hooks or borrowed objects."""
    from api.services import bank_registry

    repo = folder / _MEMORY
    _new_repo(repo)
    left = MOST_BYTES
    with zipfile.ZipFile(inner) as zf:
        top = _top(zf)
        old = folder / "old"
        files, branch = [], None
        for info in zf.infolist():
            rel = info.filename[len(top) + 1:]
            kind = stat.S_IFMT(info.external_attr >> 16)
            if info.is_dir() or not rel or kind not in (0, stat.S_IFREG):
                continue
            if rel.startswith(".git/"):
                inside = rel[5:]
                if inside == "HEAD":
                    with zf.open(info) as fh:
                        named = re.fullmatch(rb"ref: refs/heads/([A-Za-z0-9._/-]+)\s*", fh.read(300))
                    branch = named.group(1).decode() if named else None
                elif (_OBJECT.fullmatch(inside) or _REF.fullmatch(inside)) and ".." not in inside:
                    where = old / ".git" / inside
                    where.parent.mkdir(parents=True, exist_ok=True)
                    with where.open("xb") as fh:
                        left -= _copy(zf, info, fh, left)[0]
            elif _plain_path(rel):
                files.append((rel, info))
        if branch and old.is_dir():
            made = folder / "made"
            _new_repo(made)                      # settings of our own, then its objects and branches
            shutil.copytree(old / ".git", made / ".git", dirs_exist_ok=True)
            _git(repo, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(made),
                 f"+refs/heads/{branch}:refs/heads/arrived", f"+{_KEPT}*:{_KEPT}*")
            _git(repo, "update-ref", "refs/heads/main", _git(repo, "rev-parse", "refs/heads/arrived"))
            _git(repo, "update-ref", "-d", "refs/heads/arrived")
            _git(repo, "fsck", "--no-dangling", "--no-progress")
            _check_tree(repo)
            _git(repo, "read-tree", "HEAD")
            shutil.rmtree(made, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        for rel, info in files:
            where = repo / rel
            where.parent.mkdir(parents=True, exist_ok=True)
            with where.open("xb") as fh:
                left -= _copy(zf, info, fh, left)[0]
    inner.unlink()
    bank_registry.ensure_derived_excluded(repo)
    _git(repo, "add", "-A")
    if _git(repo, "status", "--porcelain"):
        _git(repo, "commit", "-q", "-m", f"Opened from an export {date.today().isoformat()}")
    counts = _counts(repo)
    if not counts["pages"] + counts["conversations"]:
        raise FileRefused(NOT_OURS, "not_ours", 422)
    return {"memory": {"name": top, "id": None}, "made": None, **counts, "numbers": 0, "recentlyDeleted": 0,
            "unknown": []}, {}


def _clean_outside(data: dict) -> dict:
    """The stores beside the memory, each held to the shape its own writer makes: anything else is left out."""
    from api.services import phone_numbers

    out: dict = {"deletedList": None, "numbers": None, "recentlyDeleted": []}
    vault = data.get("numbers")
    if isinstance(vault, dict) and isinstance(vault.get("numbers"), dict):
        try:
            whole = len(base64.b64decode(str(vault.get("key") or ""), validate=True)) == 32
        except (ValueError, binascii.Error):
            whole = False
        held = {}
        for tid, row in vault["numbers"].items():
            forms = row.get("forms") if isinstance(row, dict) else None
            forms = [f for f in forms or [] if isinstance(f, str) and phone_numbers.match_digits(f) and len(f) <= 60]
            if phone_numbers.TOKEN_ID_RE.match(str(tid)) and forms:
                held[tid] = {**row, "forms": forms}
        if whole and held:
            out["numbers"] = {"key": vault["key"], "numbers": held}
    out["deletedList"] = _clean_list(data.get("deletedList"))
    from api.services.recently_deleted import EPISODE_STEM

    for e in data.get("recentlyDeleted") or []:
        if (isinstance(e, dict) and re.fullmatch(r"rd_[0-9a-f]{12}", str(e.get("id"))) and _day(e.get("expires"))
                and e.get("state") == "deleted" and isinstance(e.get("episodes"), list)
                and all(isinstance(x, str) and EPISODE_STEM.match(x) for x in e["episodes"])
                and all(isinstance(x, str) and _SHA_RE.match(x) for x in e.get("commits") or [])):
            out["recentlyDeleted"].append(e)
    return out


def _clean_list(kset, *, deep: bool = True) -> dict | None:
    if not isinstance(kset, dict):
        return None
    try:
        key_ok = len(base64.b64decode(str(kset.get("key") or ""), validate=True)) == 32
    except (ValueError, binascii.Error):
        key_ok = False
    items = [{"h": i["h"], "n": min(int(i.get("n") or 1), 40)} for i in kset.get("items") or []
             if isinstance(i, dict) and re.fullmatch(r"[0-9a-f]{24}", str(i.get("h"))) and str(i.get("n") or 1).isdigit()]
    carried = []
    for other in (kset.get("carried") or []) if deep else []:
        clean = _clean_list(other, deep=False)
        if clean and clean["items"]:
            carried.append({"from": str(other.get("from") or "")[:200], "key": clean["key"], "items": clean["items"]})
    if not key_ok or not (items or carried):
        return None
    return {"key": kset["key"], "items": items, "carried": carried}


@private_store.raw("opens a file into a private folder, before it is anyone's memory")
def open_(file_id: str, password: str | None, active: Path) -> dict:
    """The file opened and checked, and what can be done with it here (:func:`_choice`). Nothing of the open memory is
    touched. A wrong password leaves the file waiting; a damaged one goes."""
    from api.services import from_someone

    folder = _folder(file_id)
    with _LOCK:
        if (folder / _OPENED).is_file():
            return _answer(file_id, json.loads((folder / _OPENED).read_text(encoding="utf-8")), active)
        kind = _kind(folder / _FILE)
        inner = folder / "inner.zip"
        try:
            if kind["sealed"]:
                _unseal(folder / _FILE, inner, password or "")
            elif kind["kind"] == "pages":
                with zipfile.ZipFile(folder / _FILE) as zf, inner.open("xb") as fh:
                    _copy(zf, zf.getinfo(OPEN_PART), fh, from_someone.MOST_INNER * 2)
            else:
                (folder / _FILE).rename(inner)
            if kind["kind"] == "pages":
                opened = {**from_someone.read(inner), "received": True}
                inner.unlink()
                private_store.unlink(folder / _FILE, missing_ok=True)
                private_store.write_text(folder / _OPENED, json.dumps(opened))
                logger.info(f"memory file: opened, {len(opened['pages'])} pages from someone else")
                return _answer(file_id, opened, active)
            contents, outside = (_from_ours if kind["kind"] == "memory" else _from_export)(inner, folder)
        except FileRefused as exc:
            if exc.code != "wrong_password":
                drop(file_id)
            raise
        except Exception as exc:  # noqa: BLE001 - whatever a file made to break this does, nothing opens
            logger.warning(f"memory file: not opened ({type(exc).__name__})")
            drop(file_id)
            raise FileRefused(DAMAGED, "damaged", 422) from None
        (folder / _FILE).unlink(missing_ok=True)
        named = contents.get("memory") if isinstance(contents.get("memory"), dict) else {}
        ident = str(named.get("id") or "")
        root = sorted(_git(folder / _MEMORY, "rev-list", "--max-parents=0", "HEAD").split())[0]
        opened = {"name": _name(named.get("name")), "made": _day(contents.get("made")), **_counts(folder / _MEMORY),
                  "bankId": ident if re.fullmatch(r"[0-9a-f]{16,64}", ident) else f"root-{root[:16]}", "root": root,
                  "numbers": len(((outside.get("numbers") or {}).get("numbers")) or {}),
                  "recentlyDeleted": len(outside.get("recentlyDeleted") or []), "unknown": contents["unknown"]}
        private_store.write_text(folder / OUTSIDE, json.dumps(outside))
        private_store.write_text(folder / _OPENED, json.dumps(opened))
    logger.info(f"memory file: opened, {opened['conversations']} conversations, {opened['pages']} pages")
    return _answer(file_id, opened, active)


def _name(raw) -> str:
    """A name a memory can have here, from the one the file says."""
    clean = re.sub(r"[^A-Za-z0-9 _-]+", "-", str(raw or "")).strip(" -_")[:60]
    return clean or "memory"


def _answer(file_id: str, opened: dict, active: Path) -> dict:
    if opened.get("received"):
        return _received(file_id, opened, Path(active))
    can, why = _choice(opened, Path(active))
    return {"id": file_id, **{k: opened[k] for k in ("name", "made", "pages", "conversations", "numbers",
                                                     "recentlyDeleted", "unknown")}, "can": can, "why": why}


def _received(file_id: str, opened: dict, active: Path) -> dict:
    """Somebody else's pages: who the file says it is from, the people here it could be, and every line to read."""
    from api.services import bank_index, bring_in, demo_guard

    if demo_guard.is_demo(active):
        raise FileRefused("The demo memory takes nothing in. Open your own first.", "demo")
    wanted = bring_in._fold(opened["from"])   # noqa: SLF001 - the bring-in's own way to compare two names
    people = [{"id": f.stem, "name": str(f.frontmatter.get("name") or f.stem)}
              for f in bank_index.files(active, "entities")
              if (f.frontmatter or {}).get("type") == "person" and not f.frontmatter.get("owner")]
    people.sort(key=lambda p: p["name"].casefold())
    return {"id": file_id, "can": "receive", "name": opened["title"], "from": opened["from"], "made": opened["made"],
            "people": people, "likely": [p["id"] for p in people if wanted and bring_in._fold(p["name"]) == wanted],   # noqa: SLF001
            "unknown": opened["unknown"], "why": None, "pages": len(opened["pages"]), "conversations": 0, "numbers": 0,
            "recentlyDeleted": 0,
            "sent": [{"name": p["name"], "type": p["type"], "lines": [
                {k: line[k] for k in ("kind", "text", "date", "quote")} for line in p["lines"]]} for p in opened["pages"]]}


def sender(active: Path, raw) -> dict:
    """Who the person says it is from: a person's page here, never their own, or a name."""
    from api.services import bank_index, everyday_names, from_someone

    raw = raw if isinstance(raw, dict) else {}
    page, name = raw.get("page"), raw.get("name")
    if page is not None:
        held = bank_index.file(Path(active), "entities", f"{page}.md") if re.fullmatch(r"[A-Za-z0-9][\w.-]{0,199}", str(page)) else None
        fm = (held.frontmatter or {}) if held is not None else {}
        if fm.get("type") != "person" or fm.get("owner") or page == everyday_names.owner_id(Path(active)):
            raise FileRefused("Pick the person who sent these pages.", "who", 400)
        name = str(fm.get("name") or page)
    try:
        name = from_someone._name(name)   # noqa: SLF001
    except from_someone.NotReadable:
        name = ""
    if not name:
        raise FileRefused("Say who sent these pages.", "who", 400)
    return {"name": name, "page": page}


def _choice(opened: dict, active: Path) -> tuple[str, str | None]:
    """``open`` (the memory here holds no conversation yet), ``bring_in`` (it does), or ``beside`` with why."""
    from api.services import demo_guard

    if demo_guard.is_demo(active) or not _counts(active)["conversations"]:
        return "open", None
    if (active / ".git").exists():
        roots = _git(active, "rev-list", "--max-parents=0", "HEAD", check=False).split()
        brought = _git(active, "rev-parse", "--verify", "-q", f"{_KEPT}{opened['bankId']}", check=False)
        if opened["root"] in roots or brought:
            return "beside", SAME
    return "bring_in", None


def _opened(file_id: str) -> tuple[Path, dict, dict]:
    folder = _folder(file_id)
    try:
        opened = json.loads(private_store.read_text(folder / _OPENED))
        return folder, opened, {} if opened.get("received") else json.loads(private_store.read_text(folder / OUTSIDE))
    except (OSError, ValueError):
        raise FileRefused(GONE, "gone", 404) from None


@private_store.raw("moves an opened memory into its place")
def as_memory(root: Path, file_id: str) -> str:
    """The opened file as a memory of its own, with a new id. Returns its name; the caller opens it. Whatever stops it,
    nothing of it stays among the memories."""
    from api.services import bank_registry, delete_tombstone, people_directory, phone_numbers, recently_deleted

    root = Path(root)
    with _LOCK:
        folder, opened, outside = _opened(file_id)
        if opened.get("received"):
            raise FileRefused("Say who sent these pages.", "who")
        registry = bank_registry._ensure_registry(root)   # noqa: SLF001
        banks = registry.setdefault("banks", {})
        base = opened["name"] if opened["name"] != bank_registry.DEFAULT_BANK else "memory"
        taken = {str(n).casefold() for n in banks}
        name = next(n for n in (base, *(f"{base}-{i}" for i in range(2, 10_000)))
                    if n.casefold() not in taken and not (root / bank_registry.BANKS_SUBDIR / n).exists()
                    and not people_directory.path(n, phone_numbers.VAULT_FILE).exists())
        target = root / bank_registry.BANKS_SUBDIR / name
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(folder / _MEMORY), str(target))
            bank_registry.ensure_derived_excluded(target)
            if outside.get("numbers"):
                people_directory.save_json(name, phone_numbers.VAULT_FILE, outside["numbers"])
            delete_tombstone.carry_in(target, opened["bankId"], outside.get("deletedList"))
            if outside.get("recentlyDeleted"):
                recently_deleted._save(target, outside["recentlyDeleted"])   # noqa: SLF001 - this memory's own list
            banks[name] = {"legacy": False, "created": date.today().isoformat(),
                           "description": f"From your other Mac, {opened['made']}" if opened.get("made")
                           else "From an export", "id": bank_registry.new_bank_id()}
            bank_registry.save_registry(root, registry)
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            people_directory.path(name, phone_numbers.VAULT_FILE).unlink(missing_ok=True)
            delete_tombstone.take_back(target, opened["bankId"])
            raise
        drop(file_id)
    logger.info("memory file: opened as a memory")
    return name


@private_store.raw("moves an opened memory into a bring-in's folder")
def to_bring_in(file_id: str, folder: Path, sender: dict | None = None) -> dict:
    """The opened file handed to the bring-in: its memory at ``folder/b``, where the plan reads and the end removes it.
    Returns ``{name, bankId, stores}``, the stores in the words `bring_in_source.stores` uses. Somebody else's pages
    are made a memory first, all of it said by ``sender``, and never come in as the person's own."""
    from api.services import from_someone, phone_numbers

    with _LOCK:
        source, opened, outside = _opened(file_id)
        if bool(opened.get("received")) != (sender is not None):
            raise FileRefused("Say who sent these pages." if sender is None else NOT_OURS, "who")
        if sender is not None:
            bank_id = from_someone.as_memory(opened, folder / _MEMORY, name=sender["name"], page=sender.get("page"))
            drop(file_id)
            who = {"from": sender["name"], "title": opened["title"], "made": opened["made"], "share": opened["share"]}
            return {"name": f"{opened['title']}, from {sender['name']}", "bankId": bank_id, "received": who,
                    "stores": {"tombstones": None, "vault": {}, "recentlyDeleted": []}}
        shutil.move(str(source / _MEMORY), str(folder / _MEMORY))
        drop(file_id)
    held = ((outside.get("numbers") or {}).get("numbers")) or {}
    return {"name": opened["name"], "bankId": opened["bankId"],
            "stores": {"tombstones": outside.get("deletedList"),
                       "vault": {tid: phone_numbers._shown(row["forms"]) for tid, row in held.items()},   # noqa: SLF001
                       "recentlyDeleted": outside.get("recentlyDeleted") or []}}

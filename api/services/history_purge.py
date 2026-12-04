"""The hard delete's history rewrite (ruling 98 (2), owner 2026-12-04): what an emptied deletion removed leaves the
bank's git history too, so its blobs are really gone.

**What changes.** Every commit is replayed (``git fast-export --all --no-data`` into ``git fast-import --force`` in the
same repository) with, for each file a commit writes:

- a path the caller drops (a removed page, its ledger): ``D`` instead of ``M``, so no commit holds it;
- a path the caller stubs (a deleted conversation): every older version becomes the stub the tip already holds;
- any other text blob: ``rewrite(path, data)``, the caller's transform (the forget's rules, the tombstone's mask, a
  line scrub), read only when a needle is in its bytes.

**What never changes.** A blob equal to the tip's blob at that path is never transformed, so the tip's tree is the
same tree, byte for byte: checked after the import, and on any difference every ref goes back to where it was and
nothing is kept. Commit messages pass ``message``; authors, dates and parents are kept, so a commit before the first
touched one keeps its id.

**After.** The old->new commit map (from both sides' marks), then ``reflog expire`` and ``gc --prune=now`` so the old
objects are gone, then every replaced blob is checked absent. The caller holds the bank's write admission and git
writer lock; a replica never runs this (it copies its home again, ``replica``).

Nothing from a blob reaches a log: counts and timings only.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from loguru import logger

_TIMEOUT_S = 3600
_MAX_TEXT = 64 * 1024 * 1024


class PurgeFailed(Exception):
    """The rewrite did not happen; every ref is where it was."""


@dataclass
class Spec:
    """What one rewrite does. ``needles``: lowercase byte strings, one of which a blob must hold to be read by
    ``rewrite``; ``always``: paths read whatever they hold."""
    drop: set[str] = field(default_factory=set)
    stub: dict[str, str] = field(default_factory=dict)          # path -> the tip's blob id
    needles: tuple[bytes, ...] = ()
    always: set[str] = field(default_factory=set)
    rewrite: Callable[[str, bytes], bytes | None] | None = None  # None: the path goes
    #: Paths never read (a picture, an index): their versions pass as they are.
    skip: Callable[[str], bool] | None = None
    #: A blob no needle names is still rewritten when this says it holds what goes (the tombstone's hashes).
    match: Callable[[str, bytes], bool] | None = None
    message: Callable[[bytes], bytes] | None = None


def _git(cwd: Path, *args: str, check: bool = True, input: bytes | None = None) -> str:
    proc = subprocess.run(["git", "-c", "gc.auto=0", *args], cwd=str(cwd), capture_output=True, timeout=_TIMEOUT_S,
                          input=input)
    if check and proc.returncode != 0:
        raise PurgeFailed(f"git {args[0]} failed")
    return proc.stdout.decode("utf-8", "replace")


def refs(cwd: Path) -> dict[str, str]:
    out = _git(cwd, "for-each-ref", "--format=%(objectname) %(refname)")
    return {r: sha for sha, r in (line.split(" ", 1) for line in out.splitlines() if " " in line)}


def tip_blobs(cwd: Path) -> dict[str, str]:
    out = subprocess.run(["git", "ls-tree", "-r", "-z", "--full-tree", "HEAD"], cwd=str(cwd), capture_output=True,
                         timeout=_TIMEOUT_S).stdout
    blobs = {}
    for rec in out.split(b"\0"):
        if b"\t" in rec:
            meta, path = rec.split(b"\t", 1)
            parts = meta.split()
            if len(parts) == 3 and parts[1] == b"blob":
                blobs[path.decode("utf-8", "surrogateescape")] = parts[2].decode()
    return blobs


_ESC = {b"n": b"\n", b"t": b"\t", b'"': b'"', b"\\": b"\\", b"a": b"\a", b"b": b"\b", b"f": b"\f", b"r": b"\r",
        b"v": b"\v"}


def _unquote(raw: bytes) -> str:
    """A fast-export path: C-quoted when it holds a special byte."""
    if not raw.startswith(b'"'):
        return raw.decode("utf-8", "surrogateescape")
    body, out, i = raw[1:-1], bytearray(), 0
    while i < len(body):
        c = body[i:i + 1]
        if c == b"\\" and i + 1 < len(body):
            nxt = body[i + 1:i + 2]
            if nxt in _ESC:
                out += _ESC[nxt]
                i += 2
                continue
            if nxt.isdigit():
                out.append(int(body[i + 1:i + 4], 8))
                i += 4
                continue
        out += c
        i += 1
    return bytes(out).decode("utf-8", "surrogateescape")


class _Blobs:
    """One ``cat-file --batch`` reader and one ``hash-object -w --stdin-paths`` writer for the whole run."""

    def __init__(self, cwd: Path, scratch: Path):
        self.cat = subprocess.Popen(["git", "cat-file", "--batch"], cwd=str(cwd), stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE)
        self.put = subprocess.Popen(["git", "hash-object", "-w", "--no-filters", "--stdin-paths"], cwd=str(cwd),
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.scratch = scratch
        self.read_bytes = 0

    def read(self, sha: str) -> bytes | None:
        self.cat.stdin.write(sha.encode() + b"\n")
        self.cat.stdin.flush()
        header = self.cat.stdout.readline().split()
        if len(header) != 3 or header[1] != b"blob":
            return None
        size = int(header[2])
        data = self.cat.stdout.read(size)
        self.cat.stdout.read(1)
        self.read_bytes += size
        return data

    def write(self, data: bytes) -> str:
        path = self.scratch / "blob"
        path.write_bytes(data)
        self.put.stdin.write(str(path).encode() + b"\n")
        self.put.stdin.flush()
        return self.put.stdout.readline().strip().decode()

    def close(self) -> None:
        for proc in (self.cat, self.put):
            try:
                proc.stdin.close()
                proc.wait(timeout=60)
            except (OSError, subprocess.SubprocessError):
                proc.kill()


@dataclass
class Result:
    commits: int = 0
    blobs_read: int = 0
    blobs_replaced: int = 0
    paths_dropped: int = 0
    messages_changed: int = 0
    bytes_read: int = 0
    seconds: float = 0.0
    mapping: dict[str, str] = field(default_factory=dict)   # old commit -> new commit (changed ones only)
    replaced: list[str] = field(default_factory=list)       # old blob ids no commit holds any more

    def counts(self) -> dict:
        return {"commits": self.commits, "blobsRead": self.blobs_read, "blobsReplaced": self.blobs_replaced,
                "pathsDropped": self.paths_dropped, "messagesChanged": self.messages_changed,
                "commitsRewritten": len(self.mapping), "seconds": round(self.seconds, 1)}


def _marks(path: Path) -> dict[str, str]:
    out = {}
    try:
        for line in path.read_text().splitlines():
            mark, _, sha = line.partition(" ")
            if mark.startswith(":") and len(sha) == 40:
                out[mark] = sha
    except OSError:
        pass
    return out


def rewrite(cwd: Path, spec: Spec, *, workdir: Path) -> Result:
    """Replay the whole history through ``spec``. Raises :class:`PurgeFailed` with every ref put back."""
    cwd = Path(cwd)
    t0 = time.monotonic()
    before = refs(cwd)
    if not before:
        raise PurgeFailed("This memory has no history.")
    tree = _git(cwd, "rev-parse", "HEAD^{tree}").strip()
    tip = tip_blobs(cwd)
    workdir.mkdir(parents=True, exist_ok=True)
    old_marks, new_marks = workdir / "old.marks", workdir / "new.marks"
    res = Result()
    decided: dict[tuple[str, str], str | None] = {}   # (path, old blob) -> new blob id, "" unchanged, None drop
    replaced: set[str] = set()
    kept: set[str] = set()
    with tempfile.TemporaryDirectory(dir=workdir) as scratch, open(workdir / "export.err", "wb") as eerr, \
            open(workdir / "import.err", "wb") as ierr:
        export = subprocess.Popen(
            ["git", "-c", "core.quotePath=true", "fast-export", "--all", "--no-data", "--reencode=no",
             "--signed-tags=strip", "--tag-of-filtered-object=rewrite", "--use-done-feature",
             f"--export-marks={old_marks}"], cwd=str(cwd), stdout=subprocess.PIPE, stderr=eerr)
        imp = subprocess.Popen(["git", "-c", "gc.auto=0", "fast-import", "--force", "--quiet",
                                f"--export-marks={new_marks}"], cwd=str(cwd), stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=ierr)
        blobs = _Blobs(cwd, Path(scratch))
        src, out = export.stdout, imp.stdin
        try:
            in_commit = False
            while True:
                line = src.readline()
                if not line:
                    break
                if line.startswith(b"data "):
                    size = int(line[5:].strip())
                    data = src.read(size)
                    if in_commit and spec.message is not None:
                        new = spec.message(data)
                        if new != data:
                            res.messages_changed += 1
                            data = new
                    out.write(b"data %d\n" % len(data) + data)
                    continue
                if line.startswith(b"commit "):
                    in_commit = True
                    res.commits += 1
                elif line.startswith((b"blob", b"reset ", b"tag ", b"done", b"feature ")):
                    in_commit = False
                if in_commit and line.startswith(b"M "):
                    parts = line.rstrip(b"\n").split(b" ", 3)
                    if len(parts) == 4 and parts[1] in (b"100644", b"100755"):
                        mode, sha, raw = parts[1], parts[2].decode(), parts[3]
                        path = _unquote(raw)
                        new = _decide(path, sha, spec, tip, decided, blobs, res)
                        if new is None:
                            if sha not in kept:
                                replaced.add(sha)
                            out.write(b"D " + raw + b"\n")
                            continue
                        if new:
                            replaced.add(sha)
                            out.write(b"M " + mode + b" " + new.encode() + b" " + raw + b"\n")
                            continue
                        kept.add(sha)
                out.write(line)
            out.close()
            code_i = imp.wait(timeout=_TIMEOUT_S)
            code_e = export.wait(timeout=_TIMEOUT_S)
        except Exception:
            export.kill()
            imp.kill()
            _put_back(cwd, before)
            raise
        finally:
            blobs.close()
            res.bytes_read = blobs.read_bytes
    if code_e != 0 or code_i != 0:
        _put_back(cwd, before)
        raise PurgeFailed("The history could not be replayed; nothing was changed.")
    if _git(cwd, "rev-parse", "HEAD^{tree}").strip() != tree:
        _put_back(cwd, before)
        raise PurgeFailed("The rewrite would have changed the memory as it is now; nothing was changed.")
    olds, news = _marks(old_marks), _marks(new_marks)
    res.mapping = {olds[m]: news[m] for m in olds if m in news and olds[m] != news[m]}
    # A blob a kept path still holds somewhere stays an object of the history: only the rest is checked gone.
    res.replaced = sorted(replaced - kept - set(tip.values()))
    res.seconds = time.monotonic() - t0
    return res


def _decide(path: str, sha: str, spec: Spec, tip: dict[str, str], decided: dict, blobs: _Blobs,
            res: Result) -> str | None:
    """The new blob id for ``path`` at ``sha``: ``""`` unchanged, ``None`` gone."""
    key = (path, sha)
    if key in decided:
        return decided[key]
    if path in spec.drop:
        res.paths_dropped += 1
        decided[key] = None
        return None
    if tip.get(path) == sha:
        decided[key] = ""
        return ""
    if path in spec.stub:
        decided[key] = spec.stub[path] if spec.stub[path] != sha else ""
        if decided[key]:
            res.blobs_replaced += 1
        return decided[key]
    if spec.rewrite is None or (spec.skip is not None and path not in spec.always and spec.skip(path)):
        decided[key] = ""
        return ""
    data = blobs.read(sha)
    res.blobs_read += 1
    if data is None or len(data) > _MAX_TEXT or (
            path not in spec.always and not any(n in data.lower() for n in spec.needles)
            and not (spec.match is not None and spec.match(path, data))):
        decided[key] = ""
        return ""
    new = spec.rewrite(path, data)
    if new is None:
        res.blobs_replaced += 1
        decided[key] = None
    elif new == data:
        decided[key] = ""
    else:
        res.blobs_replaced += 1
        decided[key] = blobs.write(new)
    return decided[key]


def _put_back(cwd: Path, before: dict[str, str]) -> None:
    now = refs(cwd)
    for ref, sha in before.items():
        if now.get(ref) != sha:
            _git(cwd, "update-ref", ref, sha, check=False)
    for ref in set(now) - set(before):
        _git(cwd, "update-ref", "-d", ref, check=False)
    logger.warning("History rewrite put every ref back")


def prune(cwd: Path) -> None:
    """The old objects leave: no reflog keeps them, no pack holds them."""
    cwd = Path(cwd)
    _git(cwd, "reflog", "expire", "--expire=now", "--expire-unreachable=now", "--all")
    for name in ("ORIG_HEAD", "FETCH_HEAD", "MERGE_HEAD", "COMMIT_EDITMSG"):
        (cwd / ".git" / name).unlink(missing_ok=True)
    _git(cwd, "gc", "--prune=now", "--quiet")
    _git(cwd, "update-index", "-q", "--refresh", check=False)


def absent(cwd: Path, shas: Iterable[str]) -> list[str]:
    """Which of ``shas`` the repository still holds (the check after :func:`prune`)."""
    shas = list(shas)
    if not shas:
        return []
    out = _git(Path(cwd), "cat-file", "--batch-check", input=("\n".join(shas) + "\n").encode())
    return [line.split()[0] for line in out.splitlines() if line and not line.endswith(" missing")]


_SHA = re.compile(r"\b[0-9a-f]{40}\b")


def remap(text: str, mapping: dict[str, str]) -> str:
    """Every full commit id ``mapping`` knows, replaced by its new id."""
    if not mapping:
        return text
    return _SHA.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)


def remap_file(path: Path, mapping: dict[str, str]) -> bool:
    """A store outside the bank that names commits by id, brought to the new ids in place (atomic)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    new = remap(text, mapping)
    if new == text:
        return False
    tmp = path.with_name(f".{path.name}.remap")
    tmp.write_text(new, encoding="utf-8")
    os.chmod(tmp, path.stat().st_mode & 0o777)
    os.replace(tmp, path)
    return True

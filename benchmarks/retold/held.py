"""What Cicada held at any moment, from the bank's own git history (G274).

A claim's ``recorded_at`` can't say when Cicada learned it: a restatement moves it to the day of the restatement, so the
very turn this benchmark looks for would hide its own hit. The history can: each commit that touched a page says which
claims the page carried from then on. :func:`read` walks every version of every page once and keeps, per claim, the
stretches of time it was there with the same words; :class:`Held` answers "what was held at this second".
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from array import array
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Iterator

from api.services import claims as claims_mod, text_fold

_NO_BLOB = "0" * 40
_YAML_ENTRY = re.compile(rb"^(?=- )", re.M)
_FENCE = re.compile(rb"^```claims[ \t]*\r?\n(?P<payload>.*?)^```[ \t]*\r?$", re.S | re.M)
#: git keeps what it has read; a fresh reader this often keeps it small.
_READER_LIFE = 10_000


@dataclass
class Stretch:
    """One claim, in the same words, on one page from ``since`` until ``until`` (epoch seconds; ``None``: still there)."""

    page: str
    id: str
    text: str
    since: int
    until: int | None = None
    first: int = 0                       #: when this claim id first stood on this page
    sources: list[str] = field(default_factory=list)
    sessions: list[str] = field(default_factory=list)
    began: str | None = None
    ends: str | None = None


def _git(bank: Path, *args: str) -> subprocess.Popen:
    return subprocess.Popen(["git", "-C", str(bank), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def versions(bank: Path, folder: str):
    """``(commit time, path, blob or None)`` for every change under ``folder``, oldest first. Times never go back."""
    p = subprocess.run(["git", "-C", str(bank), "-c", "core.quotepath=off", "log", "--reverse", "--first-parent",
                        "--diff-merges=first-parent", "--raw", "--no-abbrev", "--no-renames", "--format=C %ct", "--",
                        folder], capture_output=True, text=True, check=True, encoding="utf-8")
    now = 0
    for line in p.stdout.split("\n"):
        if line.startswith("C "):
            now = max(now, int(line[2:]))
        elif line.startswith(":"):
            meta, path = line.split("\t", 1)
            blob = meta.split(" ")[3]
            yield now, path, None if blob == _NO_BLOB else blob


def _changed_claims(raw: bytes, lines: dict[int, str | None]) -> tuple[list, set[str]]:
    """``(claims to read, ids standing unchanged)`` of one version of a file. A page's claims are one JSON line each, or
    one ``- `` entry each while it was still YAML, so only the entries its last version did not have are decoded and read
    (a large page is megabytes, rewritten every night): ``lines`` (entry hash -> the open claim's id, ``None`` for one
    that is closed) is brought up to date here. Entries that can't be read one by one are read together."""
    m = _FENCE.search(raw)
    payload = m["payload"] if m else b""
    entries = payload.split(b"\n") if payload.lstrip().startswith(b"{") else _YAML_ENTRY.split(payload)
    kept, fresh = {}, []
    for e in entries:
        if not e.strip():
            continue
        h = hash(e)
        if h in lines:
            kept[h] = lines[h]
            continue
        got = claims_mod.parse_claims(f"```claims\n{e.decode('utf-8', 'replace').rstrip()}\n```\n")
        if not got:
            lines.clear()
            return claims_mod.parse_claims(raw.decode("utf-8", "replace")), set()
        fresh += got
        kept[h] = got[0].id if _open(got[0]) else None
    lines.clear()
    lines.update(kept)
    return fresh, {i for i in kept.values() if i} - {c.id for c in fresh}


def _open(c) -> bool:
    return not (claims_mod.current_window(c)[0] or claims_mod.is_record(c) or not c.text.strip())


def read(bank: Path, *, progress=None) -> Iterator[Stretch]:
    """Every stretch of every open claim, from the bank's history, each given out as it ends (the ones still standing
    last), so a long history never sits in memory. A claim that was closed or withdrawn is not held from then on."""
    bank = Path(bank)
    live: dict[str, dict[str, Stretch]] = defaultdict(dict)   # file -> claim id -> its open stretch
    first: dict[tuple[str, str], int] = {}
    fence: dict[str, int] = {}
    lines: dict[str, dict[int, str | None]] = defaultdict(dict)

    def reader() -> subprocess.Popen:
        return _git(bank, "-c", "core.deltaBaseCacheLimit=16m", "cat-file", "--batch")

    cat = reader()
    n = 0
    try:
        for when, path, blob in versions(bank, "entities"):
            if not path.endswith((".md", ".claims.jsonl")):
                continue
            n += 1
            if progress and n % 20_000 == 0:
                progress(f"{n} page versions")
            raw = b""
            if blob:
                if n % _READER_LIFE == 0:
                    cat.stdin.close()
                    cat.wait()
                    cat = reader()
                cat.stdin.write(blob.encode() + b"\n")
                cat.stdin.flush()
                head = cat.stdout.readline().split()
                if len(head) == 3:
                    raw = cat.stdout.read(int(head[2]))
                    cat.stdout.read(1)
            at = raw.find(b"```claims") if path.endswith(".md") else 0
            raw = raw[at:] if at >= 0 else b""
            mark = hash(raw)
            if fence.get(path) == mark:      # the article changed, the claims did not
                continue
            fence[path] = mark
            page = path[len("entities/"):].removesuffix(".claims.jsonl").removesuffix(".md")
            if path.endswith(".claims.jsonl"):
                raw = b"```claims\n" + raw.rstrip(b"\n") + b"\n```\n"
            open_now = live[path]
            changed, seen = _changed_claims(raw, lines[path])
            for c in changed:
                if not _open(c):
                    continue
                _closed, began, ends = claims_mod.current_window(c)
                seen.add(c.id)
                new = Stretch(page=page, id=c.id, text=c.text, since=when, sources=sorted(set(c.source_episodes)),
                              sessions=sorted({s for s in [c.session_id, *c.session_ids] if s}),
                              began=began.isoformat() if began else None, ends=ends.isoformat() if ends else None)
                new.first = first.setdefault((page, c.id), when)
                old = open_now.get(c.id)
                if old and (old.text, old.sources, old.sessions, old.began, old.ends) == (
                        new.text, new.sources, new.sessions, new.began, new.ends):
                    continue
                if old:
                    old.until = when
                    yield old
                open_now[c.id] = new
            for gone in [k for k in open_now if k not in seen]:
                old = open_now.pop(gone)
                old.until = when
                yield old
    finally:
        cat.stdin.close()
        cat.wait()
    for standing in live.values():
        yield from standing.values()


NOTE_CHARS = 700


def read_notes(bank: Path) -> Iterator[Stretch]:
    """The notes agents saved about working with the person (``source: agent-memory``, ruling 43), each version from the
    commit that brought it. This is where Cicada holds most of how they like to work: no claim is made of those."""
    from api.services import evidence

    live: dict[str, Stretch] = {}
    first: dict[str, int] = {}
    files = {p.name for p in (Path(bank) / "episodes").glob("ep_*.md")
             if b"\nsource: agent-memory\n" in p.open("rb").read(2_000)}
    cat = _git(bank, "cat-file", "--batch")
    try:
        for when, path, blob in versions(Path(bank), "episodes"):
            if path.rsplit("/", 1)[-1] not in files:
                continue
            old = live.pop(path, None)
            text, session = "", None
            if blob:
                cat.stdin.write(blob.encode() + b"\n")
                cat.stdin.flush()
                head = cat.stdout.readline().split()
                raw = cat.stdout.read(int(head[2])).decode("utf-8", "replace")
                cat.stdout.read(1)
                header, _, body = raw.removeprefix("---\n").partition("\n---\n")
                m = re.search(r"^origin_session_id: '?([\w-]+)", header, re.M)
                session = m[1] if m else None
                turns = evidence.turns(body.lstrip("\n"))
                text = " ".join(body.lstrip("\n")[t.content_start:t.end] for t in turns)
                text = " ".join(text.split())[:NOTE_CHARS]
            if old and old.text == text:
                live[path] = old
                continue
            if old:
                old.until = when
                yield old
            if text:
                ep = path[len("episodes/"):-3]
                live[path] = Stretch(page=f"agent note {ep}", id=ep, text=text, since=when, sources=[ep],
                                     first=first.setdefault(path, when), sessions=[session] if session else [])
    finally:
        cat.stdin.close()
        cat.wait()
    yield from live.values()


def episode_touches(bank: Path) -> dict[str, list[int]]:
    """When each conversation's file was committed, oldest first."""
    out: dict[str, list[int]] = defaultdict(list)
    for when, path, blob in versions(Path(bank), "episodes"):
        if blob and path.endswith(".md"):
            out[path[len("episodes/"):-3]].append(when)
    return out


def dump(stretches: Iterable[Stretch], path: Path) -> int:
    n = 0
    with open(path, "w", encoding="utf-8") as fh:
        for n, s in enumerate(stretches, 1):
            fh.write(json.dumps(asdict(s), ensure_ascii=False) + "\n")
    return n


def load(path: Path) -> list[Stretch]:
    with open(path, encoding="utf-8") as fh:
        return [Stretch(**json.loads(line)) for line in fh]


class Held:
    """The claims held at a second, ranked by the words they share with a statement (rare words first)."""

    def __init__(self, stretches: list[Stretch]) -> None:
        self.rows = stretches
        self.sizes = array("I")
        self.postings: dict[str, array] = defaultdict(lambda: array("I"))
        for i, s in enumerate(stretches):
            terms = text_fold.subject_terms(f"{s.page.replace('-', ' ')} {s.text}", spanish=True)
            self.sizes.append(len(terms))
            for t in terms:
                self.postings[t].append(i)
        self.average = sum(self.sizes) / max(len(self.sizes), 1) or 1.0

    def at(self, i: int, when: int, *, day: date | None = None) -> bool:
        s = self.rows[i]
        if s.since >= when or (s.until is not None and s.until <= when):
            return False
        day = day or datetime.fromtimestamp(when).date()
        window = (False, date.fromisoformat(s.began) if s.began else None, date.fromisoformat(s.ends) if s.ends else None)
        return claims_mod.in_window(window, now=day)

    def search(self, text: str, when: int, *, episodes: set[str], session: str | None, limit: int = 12) -> list[Stretch]:
        """At most ``limit`` claims held at ``when`` that share words with ``text``. A claim drawn only from the
        conversation the statement was made in (``episodes``, ``session``) is that conversation's own, never a hit."""
        scores: dict[int, float] = defaultdict(float)
        total = len(self.rows) or 1
        for t in text_fold.subject_terms(text, spanish=True):
            rows = self.postings.get(t, ())
            idf = math.log(1 + (total - len(rows) + 0.5) / (len(rows) + 0.5))
            for i in rows:
                scores[i] += idf / (0.4 + 0.6 * self.sizes[i] / self.average + 1)
        out: list[Stretch] = []
        shown: set[tuple[str, str]] = set()
        for i in sorted(scores, key=lambda i: (-scores[i], i)):
            s = self.rows[i]
            if (s.page, s.text) in shown or own(s, episodes, session) or not self.at(i, when):
                continue
            shown.add((s.page, s.text))
            out.append(s)
            if len(out) == limit:
                break
        return out


def own(s: Stretch, episodes: set[str], session: str | None) -> bool:
    """Whether the claim comes from this conversation alone, so holding it says nothing about another one."""
    if not s.sources and not s.sessions:
        return False
    if s.sessions and all(x == session for x in s.sessions) and s.page.startswith("agent note "):
        return True
    return all(e in episodes for e in s.sources) and all(x == session for x in s.sessions)

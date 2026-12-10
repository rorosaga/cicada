"""What Cicada held at any moment, from the bank's own git history (G274).

A claim's ``recorded_at`` can't say when Cicada learned it: a restatement moves it to the day of the restatement, so the
very turn this benchmark looks for would hide its own hit. The history can: each commit that touched a page says which
claims the page carried from then on. :func:`read` walks every version of every page once and keeps, per claim, the
stretches of time it was there with the same words; :class:`Held` answers "what was held at this second".
"""
from __future__ import annotations

import json
import math
import subprocess
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path

from api.services import claims as claims_mod, text_fold

_NO_BLOB = "0" * 40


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
    closed: bool = False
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


def _claims_in(path: str, text: str) -> list:
    if path.endswith(".claims.jsonl"):
        text = "```claims\n" + text.rstrip("\n") + "\n```\n"
    return claims_mod.parse_claims(text)


def read(bank: Path, *, progress=None) -> list[Stretch]:
    """Every stretch of every claim, from the bank's history. Reads git objects one at a time: memory stays small."""
    bank = Path(bank)
    live: dict[str, dict[str, Stretch]] = defaultdict(dict)   # file -> claim id -> its open stretch
    first: dict[tuple[str, str], int] = {}
    fence: dict[str, int] = {}
    done: list[Stretch] = []
    cat = _git(bank, "cat-file", "--batch")
    n = 0
    try:
        for when, path, blob in versions(bank, "entities"):
            if not path.endswith((".md", ".claims.jsonl")):
                continue
            n += 1
            if progress and n % 20_000 == 0:
                progress(f"{n} page versions, {len(done)} stretches closed")
            text = ""
            if blob:
                cat.stdin.write(blob.encode() + b"\n")
                cat.stdin.flush()
                head = cat.stdout.readline().split()
                if len(head) == 3:
                    text = cat.stdout.read(int(head[2])).decode("utf-8", "replace")
                    cat.stdout.read(1)
            at = text.find("```claims") if path.endswith(".md") else 0
            mark = hash(text[at:]) if at >= 0 else 0
            if fence.get(path) == mark:      # the article changed, the claims did not
                continue
            fence[path] = mark
            page = path[len("entities/"):].removesuffix(".claims.jsonl").removesuffix(".md")
            open_now, seen = live[path], set()
            for c in _claims_in(path, text) if text else []:
                if claims_mod.is_record(c):
                    continue
                seen.add(c.id)
                closed, began, ends = claims_mod.current_window(c)
                new = Stretch(page=page, id=c.id, text=c.text, since=when, sources=sorted(set(c.source_episodes)),
                              sessions=sorted({s for s in [c.session_id, *c.session_ids] if s}), closed=closed,
                              began=began.isoformat() if began else None, ends=ends.isoformat() if ends else None)
                new.first = first.setdefault((page, c.id), when)
                old = open_now.get(c.id)
                if old and (old.text, old.sources, old.sessions, old.closed, old.began, old.ends) == (
                        new.text, new.sources, new.sessions, new.closed, new.began, new.ends):
                    continue
                if old:
                    old.until = when
                    done.append(old)
                open_now[c.id] = new
            for gone in [k for k in open_now if k not in seen]:
                old = open_now.pop(gone)
                old.until = when
                done.append(old)
    finally:
        cat.stdin.close()
        cat.wait()
    return [s for s in done + [s for v in live.values() for s in v.values()] if not s.closed and s.text.strip()]


def episode_touches(bank: Path) -> dict[str, list[int]]:
    """When each conversation's file was committed, oldest first."""
    out: dict[str, list[int]] = defaultdict(list)
    for when, path, blob in versions(Path(bank), "episodes"):
        if blob and path.endswith(".md"):
            out[path[len("episodes/"):-3]].append(when)
    return out


def dump(stretches: list[Stretch], path: Path) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for s in stretches:
            fh.write(json.dumps(asdict(s), ensure_ascii=False) + "\n")


def load(path: Path) -> list[Stretch]:
    with open(path, encoding="utf-8") as fh:
        return [Stretch(**json.loads(line)) for line in fh]


class Held:
    """The claims held at a second, ranked by the words they share with a statement (rare words first)."""

    def __init__(self, stretches: list[Stretch]) -> None:
        self.rows = stretches
        self.terms = [text_fold.subject_terms(f"{s.page.replace('-', ' ')} {s.text}", spanish=True) for s in stretches]
        self.postings: dict[str, list[int]] = defaultdict(list)
        for i, terms in enumerate(self.terms):
            for t in terms:
                self.postings[t].append(i)
        self.average = sum(map(len, self.terms)) / max(len(self.terms), 1) or 1.0

    def at(self, i: int, when: int, *, day: date | None = None) -> bool:
        s = self.rows[i]
        if s.closed or s.since >= when or (s.until is not None and s.until <= when):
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
                scores[i] += idf / (0.4 + 0.6 * len(self.terms[i]) / self.average + 1)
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
    return all(e in episodes for e in s.sources) and all(x == session for x in s.sessions)

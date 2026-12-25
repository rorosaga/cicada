"""Taking a join back after the rest of a night (ruling 121, 2026-12-25).

Sleep joins two names in the middle of its tail, and the steps after it write on the joined page within minutes: a link held
under Where to check, an In short, a fact's class, an end date passed. The first real night's undo was refused for that alone:
Where to check had put its line beside the join's. :func:`inbox_tend.undo` takes a change back line by line, which is right
when somebody's words came after the join and wrong when only Cicada's own housekeeping did.

So when **every** commit on a page since the join is a step of :data:`OWN` (:func:`only_cicada`: read from the commits' own
manifest lines, and the file on disk is what git holds, so an edit by hand is somebody's words), the page is not merged: it goes
back to what it was before the join, and what those steps noted is put where it belongs (:func:`plan`):

* a fact they closed is closed on the page it goes back to; one they classed keeps its class on the page that stayed (how a
  fact fades depends on its page, so the other page's are read again); a fact they read from a source goes with the fact it
  closed, or with the link it was read from;
* a link's check marks, and a wrong link they removed, follow the link to its page;
* a link they found on the joined page stays only where that page alone would have found it
  (``source_proposals.candidates`` over the page as it was), so one the other name brought is gone;
* text they wrote over both records (an article, an In short) goes: it told of two people as one. The page's own marks from
  before are back with its text, so the next Sleep writes it again.

Anything else (a conversation read since, an agent's write, the person's edit, a second join) is not in :data:`OWN`, and
nor is a change this cannot place: :func:`plan` says None and the undo is the line by line one, refused where it was refused."""
from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from api.services import claims as claims_mod
from api.services import claims_ledger, fact_sources, facts_ledger, markdown_parser, page_ledgers, private_store

#: The steps whose writes on a page come from what the page and its sources already hold: each does its work again on the pages
#: as they are. A step that brings in new words (`sleep/extraction`), or answers for somebody (`inbox/…`), is never here.
OWN = frozenset({"sleep/where-to-check", "sleep/in-short", "sleep/fact-classes", "maintenance/fact-classes", "sleep/decay",
                 "sleep/expiry", "sleep/source-refresh", "sleep/site-check", "sleep/source-links", "sleep/web-context",
                 "sleep/prose"})
_LINE = re.compile(r"^(entities/.+?\.(?:md|jsonl)): .*?\btrigger: ([^,)\s]+)", re.M)
#: What a join itself rewrites on a fact it carries: never taken from the joined page.
_JOINS_OWN = frozenset({"id", "subject", "object", "text"})
#: How a fact fades, worked out by the kind of page it stood on: kept where it stayed, worked out again where it goes back.
_FADING = frozenset({"decay_class", "class_by", "confidence", "decayed_through", "faded_by_age"})
_GONE = object()


def _git(memory_path: Path, *args: str) -> bytes | None:
    proc = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(memory_path), *args], capture_output=True)
    return proc.stdout if proc.returncode == 0 else None


def _at(memory_path: Path, rev: str, rel: str) -> bytes | None:
    return _git(memory_path, "cat-file", "blob", f"{rev}:{rel}")


def _disk(memory_path: Path, rel: str) -> bytes | None:
    path = Path(memory_path) / rel
    return private_store.read_bytes(path) if path.is_file() else None


def unit(rel: str) -> list[str]:
    return [rel, *page_ledgers.rels(rel)]


def only_cicada(memory_path: Path, sha: str, rel: str) -> bool:
    """Every commit on the page (or its ledgers) since ``sha`` is one of :data:`OWN`, and nothing is on disk git lacks."""
    files = unit(rel)
    if any(_disk(memory_path, r) != _at(memory_path, "HEAD", r) for r in files):
        return False
    log = _git(memory_path, "log", "--format=%x1e%B", f"{sha}..HEAD", "--", *files)
    if log is None:
        return False
    commits = log.decode("utf-8", "replace").split("\x1e")[1:]
    for body in commits:
        triggers = {t for r, t in _LINE.findall(body) if r in files}
        if not triggers or not triggers <= OWN:
            return False
    return bool(commits)


@dataclass
class _Page:
    fm: dict
    body: str                                   # the whole page's: what its ledgers hold is back in it
    claims: list[dict]


def _read(memory_path: Path, rel: str, get) -> _Page | None:
    data = get(rel)
    parts = markdown_parser.split_frontmatter(data.decode("utf-8", "replace")) if data is not None else None
    if parts is None:
        return None
    fm = markdown_parser.load_yaml(parts[0])
    if not isinstance(fm, dict):
        return None
    ledger, older = ((get(r) or b"").decode("utf-8", "replace") for r in page_ledgers.rels(rel))
    body = claims_ledger.merged(parts[1], [ln for ln in ledger.split("\n") if ln.strip()])
    if older:
        body = facts_ledger.at_revision(fm, body, older)
    _match, lines = claims_ledger._fence(body)
    if lines is None:
        return None
    try:
        rows = [json.loads(ln) for ln in lines]
    except ValueError:
        return None
    return _Page(fm, body, rows) if all(isinstance(r, dict) and r.get("id") for r in rows) else None


@dataclass
class Patch:
    """What goes on one page once it is back as it was before the join."""

    facts: list[tuple[str, dict, list[str]]] = field(default_factory=list)      # (claim id, its new fields, their order)
    added: list[dict] = field(default_factory=list)
    fm: dict = field(default_factory=dict)                                      # frontmatter keys, whole (`_GONE`: leaves)

    def __bool__(self) -> bool:
        return bool(self.facts or self.added or self.fm)


def _line(row: dict) -> str:
    return json.dumps(row, sort_keys=True, ensure_ascii=False, default=str)


def _delta(old: dict, new: dict) -> dict:
    return {k: new.get(k, _GONE) for k in {**old, **new} if old.get(k, _GONE) != new.get(k, _GONE)}


def _facts(before: _Page, joined: _Page, now: _Page, other: _Page | None, other_id: str, mine: Patch, theirs: Patch,
           their_episodes: set[str]) -> bool:
    """File every fact the steps changed or added since the join. False: one of them has no place to go."""
    was, is_ = Counter(map(_line, joined.claims)), Counter(map(_line, now.claims))
    gone: dict[str, list[dict]] = {}
    for ln in (was - is_).elements():
        row = json.loads(ln)
        gone.setdefault(str(row["id"]), []).append(row)
    order = {str(r["id"]): list(r) for r in now.claims}
    here = {str(r["id"]) for r in before.claims}
    there = {str(r["id"]) for r in other.claims} if other else set()

    def home(claim_id: str) -> tuple[Patch | None, str]:
        if claim_id in here:
            return mine, claim_id
        own = re.sub(rf"-from-{re.escape(other_id)}(?:-\d+)?$", "", claim_id) if other_id else claim_id
        return (theirs, own) if own in there else (None, claim_id)

    fresh, closed_by = [], {}
    for ln in sorted((is_ - was).elements()):
        new = json.loads(ln)
        olds = gone.get(str(new["id"]))
        if not olds:
            fresh.append(new)
            continue
        fields = {k: v for k, v in _delta(olds.pop(0), new).items() if k not in _JOINS_OWN}
        patch, own = home(str(new["id"]))
        if patch is theirs:
            fields = {k: v for k, v in fields.items() if k not in _FADING}
        if fields.get("superseded_by") not in (None, "", _GONE):
            closed_by[str(fields["superseded_by"])] = patch
        if patch is not None and fields:        # a held name's fact went back to its line: the mark goes with the join
            patch.facts.append((own, fields, order[str(new["id"])]))
    if any(gone.values()):
        return False                            # none of these steps drops a fact: whatever did is not one of them
    for new in fresh:
        patch = closed_by.get(str(new["id"]), mine)
        if their_episodes & {str(e.get("episode")) for e in new.get("evidence") or [] if isinstance(e, dict)}:
            patch = theirs if other else None
        if patch is None:
            return False
        patch.added.append({**new, "subject": other_id} if patch is theirs and new.get("subject") else new)
    return True


def _key(row: dict) -> tuple[str, str]:
    return str(row.get("ref") or "").strip(), str(row.get("predicate") or "").strip().lower()


def _links(before: _Page, joined: _Page, now: _Page, other: _Page | None, mine: Patch, theirs: Patch) -> list[dict] | None:
    """Send each link's marks and removals home. The links added since, or None when somebody else's hand is in it."""
    was = {_key(r): r for r in fact_sources.as_sources(joined.fm.get("sources"))}
    is_ = {_key(r): r for r in fact_sources.as_sources(now.fm.get("sources"))}
    since = [r for k, r in is_.items() if k not in was]
    tombs = {_key(t): t for t in fact_sources._tombstones(now.fm)}
    old_tombs = {_key(t) for t in fact_sources._tombstones(joined.fm)}
    if any(str(r.get("added_by") or fact_sources.USER) != fact_sources.CICADA for r in since) or any(
            str(t.get("by") or "") != fact_sources.CICADA for k, t in tombs.items() if k not in old_tombs):
        return None
    for page, patch in ((before, mine), (other, theirs)):
        if page is None:
            continue
        rows, dropped, changed = [], [], False
        for row in fact_sources.as_sources(page.fm.get("sources")):
            k = _key(row)
            if k in was and k not in is_:
                changed = True
                if k in tombs:
                    dropped.append(tombs[k])
                continue
            marks = {f: v for f, v in _delta(was[k], is_[k]).items() if f != "entity"} if k in was else {}
            changed |= bool(marks)
            rows.append({f: v for f, v in {**row, **marks}.items() if v is not _GONE})
        if changed:
            patch.fm["sources"] = rows or _GONE
        if dropped:
            patch.fm[fact_sources.REMOVED_KEY] = [*fact_sources._tombstones(page.fm), *dropped][-fact_sources.MAX_TOMBSTONES:]
    return since


def _found_alone(memory_path: Path, page_id: str, page: _Page, since: list[dict], patch: Patch, ctx) -> None:
    """The links found since the join that this page, as it was, gives by itself: proposed (and taken) as Sleep would."""
    from api.services import source_proposals

    kind = str(page.fm.get("type") or "").strip().lower()
    about = source_proposals.about_index(memory_path) if kind in source_proposals.SAVED_LINK_TYPES else None
    refs = {str(r.get("ref") or "").strip().lower() for r in since}
    fm = {**page.fm, **{k: v for k, v in patch.fm.items() if v is not _GONE}}
    if patch.fm.get("sources") is _GONE:
        fm.pop("sources", None)
    found = [c for c in source_proposals.candidates(memory_path, fm, page.body, page_id=page_id, about=about)
             if c.ref.lower() in refs]
    if found and source_proposals.propose_on(fm, found):
        source_proposals.adopt_on(memory_path, page_id, fm, ctx)
        patch.fm["sources"] = fm["sources"]


def plan(memory_path: Path, sha: str, rel: str, other_rel: str | None, *, joined_page: bool) -> dict[str, Patch] | None:
    """What to put on each page after both are back as they were before the join at ``sha``: ``{page: Patch}``, or None when
    the page must be undone line by line. ``other_rel``: the page that was joined into it, gone since. ``joined_page``: this
    is the page the two became (else one that only named them, whose own new links are its own)."""
    memory_path = Path(memory_path)
    before = _read(memory_path, rel, lambda r: _at(memory_path, f"{sha}^", r))
    joined = _read(memory_path, rel, lambda r: _at(memory_path, sha, r))
    now = _read(memory_path, rel, lambda r: _disk(memory_path, r))
    other = _read(memory_path, other_rel, lambda r: _at(memory_path, f"{sha}^", r)) if other_rel else None
    if None in (before, joined, now) or (other_rel and other is None):
        return None
    mine, theirs = Patch(), Patch()
    since = _links(before, joined, now, other, mine, theirs)
    if since is None:
        return None
    kept = {_key(r) for r in fact_sources.as_sources(before.fm.get("sources"))}
    their_episodes = {str(state["episode"]) for r in fact_sources.as_sources(now.fm.get("sources")) if _key(r) not in kept
                      and isinstance(state := r.get("refresh"), dict) and state.get("episode")}
    other_id = Path(other_rel).stem if other_rel else ""
    if not _facts(before, joined, now, other, other_id, mine, theirs, their_episodes):
        return None
    if since and joined_page:
        from api.services import source_proposals

        ctx = source_proposals.context(memory_path)
        _found_alone(memory_path, Path(rel).stem, before, since, mine, ctx)
        if other is not None:
            _found_alone(memory_path, other_id, other, since, theirs, ctx)
    elif since:
        rows = mine.fm.get("sources", fact_sources.as_sources(before.fm.get("sources")))
        mine.fm["sources"] = [*(rows if rows is not _GONE else []), *since]
    return {rel: mine, **({other_rel: theirs} if other_rel else {})}


def put(memory_path: Path, rel: str, patch: Patch) -> None:
    """Write ``patch`` onto the page, which is on disk as it was before the join."""
    path = Path(memory_path) / rel
    page = markdown_parser.parse_afresh(path)
    fm, body = page.frontmatter, page.body
    for key, value in patch.fm.items():
        if value is _GONE:
            fm.pop(key, None)
        else:
            fm[key] = value
    if patch.facts or patch.added:
        match, lines = claims_ledger._fence(body)
        rows = [json.loads(ln) for ln in lines or []]
        for claim_id, fields, order in patch.facts:
            i = next((i for i, r in enumerate(rows) if str(r.get("id")) == claim_id), None)
            if i is None:
                continue
            row = {k: v for k, v in {**rows[i], **fields}.items() if v is not _GONE}
            rows[i] = {**{k: row[k] for k in order if k in row}, **row}
        body = claims_ledger._with_fence(body, match, [claims_mod._jsonl_line(r) for r in [*rows, *patch.added]])
    markdown_parser.write(path, fm, body)

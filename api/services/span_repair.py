"""A one-time repair of claim spans that no longer point at the words they cite (2026-12-08). Plan first, then apply.

A span is coordinates and a body hash, never a copy (G118). When an episode is rewritten in place (a session that grew,
the 5 Dec recapture of cut sessions, an agent's notes file edited) its spans read ``stale`` until Sleep reads the
revision and re-anchors them (`episode_revision.reanchor`). Two kinds never got there: spans in sessions whose cap slid
before re-anchoring existed (October), and spans minted on a version Sleep never marked read, which re-anchoring did
not look up until the same day's fix (`episode_revision.place_older`). And a value question shows the stale span the
whole time an edited episode waits in Sleep's queue.

**Plan** (:func:`plan`, writes nothing): every span in every page's claims (the claims ledger folded in) into an episode
whose text no longer hashes to it is looked up in the episode's own git history: the version its hash names
(`episode_revision.minted_versions`). Its words are located again in today's text by Sleep's own rule
(`episode_revision.older_revision` and ``_relocate``: the matching lines of the diff, then exact, whitespace,
case-insensitive, never fuzzy), with the kind the words' turn gives now. A row carries ids, offsets, hashes and an
outcome (:data:`MOVED`, :data:`NO_MATCH`, :data:`NO_VERSION`), never a word of a conversation.

**Apply** (:func:`apply`, no model): writes exactly the ``moved`` rows of a reviewed plan, only the span the row names
on the claim it names, as long as the episode still hashes to the plan's new hash (else ``episode_changed``) and the
page's claim line still carries the old span (else ``span_changed``). Every other byte of a claim line is kept: the line
is decoded, its one evidence entry replaced, and encoded by the one encoder (`claims._jsonl_line`). A span that does not
move is left as it is: it reads ``stale``, which is the truth about that source, and is shown so (`source_spans`); it is
never guessed and its claim is never closed here. Held in write admission and the page lock, refused while Sleep runs,
ONE commit authored ``cicada`` with trailers, so ``git revert`` undoes it.
"""
from __future__ import annotations

import contextlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from loguru import logger

from api.services import authorship, episode_revision, evidence, git_service, markdown_parser, page_lock, write_admission
from api.services.claims import _CLAIMS_BLOCK_RE, _jsonl_line, is_jsonl_payload, parse_claims

MOVED = "moved"
NO_MATCH = "no_match"       # the version is in git; its words are not in today's text
NO_VERSION = "no_version"   # git holds no version the span's hash names
TRIGGER = "repair/stale-spans"
#: The one-time plan walks an episode's whole history (a live session can hold hundreds of capture commits); Sleep's
#: own lookup stops at `episode_revision.MINTED_HISTORY`.
HISTORY = 5000


class SleepRunning(RuntimeError):
    """Sleep holds the pages or a run is in progress: nothing written."""


def _episode_spans(memory_path: Path):
    """``(page id, claim id, Evidence)`` for every span into an episode, in page order."""
    for path in sorted((memory_path / "entities").glob("*.md")):
        try:
            body = markdown_parser.parse(path).body
        except Exception:  # noqa: BLE001 - an unreadable page is left out, as every bank-wide reader does
            continue
        for claim in parse_claims(body):
            for ev in claim.evidence:
                if ev.is_span() and evidence.is_episode_id(ev.episode):
                    yield path.stem, claim.id, ev


def plan(memory_path, *, only: set[str] | None = None) -> list[dict]:
    """One row per stale span (see the module doc). ``only`` limits it to those episode ids. A read."""
    memory_path = Path(memory_path)
    docs: dict[str, tuple[dict, str] | None] = {}
    stale: dict[str, list[tuple[str, str, object]]] = defaultdict(list)
    for page, claim_id, ev in _episode_spans(memory_path):
        if only is not None and ev.episode not in only:
            continue
        if ev.episode not in docs:
            docs[ev.episode] = evidence.source_document(memory_path, ev.episode)
        doc = docs[ev.episode]
        if doc is None:
            continue
        if evidence.span_status(doc[1], end=ev.end, hash=ev.hash) == evidence.SPAN_STALE:
            stale[ev.episode].append((page, claim_id, ev))
    rows: list[dict] = []
    for episode_id in sorted(stale):
        fm, text = docs[episode_id]
        spans = stale[episode_id]
        wanted: dict[str, int] = {}
        for _, _, ev in spans:
            wanted[ev.hash] = max(wanted.get(ev.hash, 0), ev.end)
        versions = episode_revision.minted_versions(memory_path, episode_id, wanted, history=HISTORY)
        base = episode_revision.Revision(
            episode_id=episode_id, prior=text, body=text, noop=True, changed=(), removed=(), windows=(), blocks=(),
            closes=False, override=authorship.of(fm), gaps=evidence.gap_ranges(fm, text))
        older = {h: episode_revision.older_revision(base, body) for h, body in versions.items()}
        for page, claim_id, ev in spans:
            row = {"page": page, "claim": claim_id, "episode": episode_id, "start": ev.start, "end": ev.end,
                   "hash": ev.hash, "kind": ev.kind}
            rev = older.get(ev.hash)
            moved = episode_revision._relocate(rev, ev) if rev is not None and ev.end <= len(rev.prior) else None
            if rev is None:
                row["outcome"] = NO_VERSION
            elif moved is None:
                row["outcome"] = NO_MATCH
            else:
                row.update(outcome=MOVED, new_start=moved.start, new_end=moved.end, new_hash=moved.hash,
                           new_kind=moved.kind)
            rows.append(row)
        docs[episode_id] = None   # a long session's text is not kept past its own rows
    return rows


def totals(rows: list[dict]) -> dict:
    out: dict = defaultdict(int)
    for r in rows:
        out[r["outcome"]] += 1
        if r["outcome"] == MOVED and r.get("new_kind") != r.get("kind"):
            out["moved_kind_changed"] += 1
    out["episodes"] = len({r["episode"] for r in rows})
    out["pages"] = len({r["page"] for r in rows})
    out["claims"] = len({(r["page"], r["claim"]) for r in rows})
    return dict(out)


@dataclass
class Result:
    pages: int = 0
    spans: int = 0
    written: int = 0
    committed: bool = False
    skipped: dict = field(default_factory=dict)

    def skip(self, why: str, n: int = 1) -> None:
        self.skipped[why] = self.skipped.get(why, 0) + n

    def as_dict(self) -> dict:
        return {"pages": self.pages, "spans_moved": self.spans, "pages_written": self.written,
                "committed": self.committed, "skipped": self.skipped}


def _same_span(entry: dict, row: dict) -> bool:
    try:
        return (str(entry.get("episode") or "") == row["episode"] and int(entry.get("start", -1)) == row["start"]
                and int(entry.get("end", -1)) == row["end"] and str(entry.get("hash") or "") == row["hash"])
    except (TypeError, ValueError):
        return False


def _move_line(line: str, rows: list[dict], done: set[int]) -> str:
    """``line`` with each of ``rows``' spans (on this line's claim, not yet ``done``) moved; byte for byte otherwise."""
    if not line.strip():
        return line
    try:
        entry = json.loads(line)
    except ValueError:
        return line
    if not isinstance(entry, dict) or not isinstance(entry.get("evidence"), list):
        return line
    changed = False
    for i, row in enumerate(rows):
        if i in done or str(entry.get("id") or "") != row["claim"]:
            continue
        for ev in entry["evidence"]:
            if isinstance(ev, dict) and _same_span(ev, row):
                ev.update(start=row["new_start"], end=row["new_end"], hash=row["new_hash"], kind=row["new_kind"])
                done.add(i)
                changed = True
                break
    return _jsonl_line(entry) if changed else line


def _apply_page(path: Path, rows: list[dict], current: dict[str, str], result: Result, check: bool) -> bool:
    try:
        parsed = markdown_parser.parse(path)
    except Exception:  # noqa: BLE001
        result.skip("unreadable", len(rows))
        return False
    fm, body = dict(parsed.frontmatter or {}), parsed.body
    match = _CLAIMS_BLOCK_RE.search(body)
    if match is None or not is_jsonl_payload(match.group("payload")):
        result.skip("no_jsonl_fence", len(rows))
        return False
    live = []
    for row in rows:
        if current.get(row["episode"]) != row["new_hash"]:
            result.skip("episode_changed")
        else:
            live.append(row)
    if not live:
        return False
    done: set[int] = set()
    payload = match.group("payload")
    lines = payload.split("\n")
    new_payload = "\n".join(_move_line(line, live, done) for line in lines)
    result.skip("span_changed", len(live) - len(done))
    if not done:
        return False
    new_body = body[:match.start("payload")] + new_payload + body[match.end("payload"):]
    # Read back: the same claims, the same count, every moved span where the plan put it.
    before, after = parse_claims(body, strict=True), parse_claims(new_body, strict=True)
    if [c.id for c in before] != [c.id for c in after]:
        result.skip("format", len(done))
        return False
    if not check:
        markdown_parser.write(path, fm, new_body)
    result.spans += len(done)
    return True


def apply(memory_path, rows: list[dict], *, sleep_running: Callable[[], bool], check: bool = False) -> Result:
    """Write the ``moved`` rows of a reviewed plan and commit them in ONE commit authored ``cicada``. No model call.
    Raises :class:`SleepRunning` before writing anything when Sleep holds the pages or a run is in progress. ``check``
    reads and writes nothing (it says what would be written)."""
    memory_path = Path(memory_path)
    result = Result()
    by_page: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("outcome") == MOVED:
            by_page[str(r["page"])].append(r)
    admission = (contextlib.nullcontext() if check else
                 write_admission.admitted(memory_path, refuse=lambda: SleepRunning("Sleep is holding this bank's pages")))
    written: list[str] = []
    with admission:
        if not check and sleep_running():
            raise SleepRunning("a Sleep run is in progress; apply after it ends")
        with (contextlib.nullcontext() if check else page_lock.page_lock(memory_path)):
            dirty: frozenset[str] = frozenset()
            if (memory_path / ".git").exists():
                dirty = git_service.dirty_paths_sync(memory_path, "entities")
            current: dict[str, str] = {}
            for episode_id in {r["episode"] for rs in by_page.values() for r in rs}:
                doc = evidence.source_document(memory_path, episode_id)
                if doc is not None:
                    current[episode_id] = evidence.body_hash(doc[1])
            for page_id, page_rows in sorted(by_page.items()):
                result.pages += 1
                path = memory_path / "entities" / f"{page_id}.md"
                rel = f"entities/{page_id}.md"
                if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", page_id) or not path.is_file():
                    result.skip("page_missing", len(page_rows))
                    continue
                if rel in dirty:
                    result.skip("dirty_in_git", len(page_rows))
                    continue
                if _apply_page(path, page_rows, current, result, check):
                    written.append(rel)
            if written and not check and (memory_path / ".git").exists():
                message = git_service.build_commit_message(
                    f"Stale spans re-anchored: {result.spans} span(s) on {len(written)} page(s)",
                    [f"{rel}: evidence spans moved onto their episode's current text (trigger: {TRIGGER})"
                     for rel in written],
                    authors=["cicada"],
                )
                git_service.commit_paths_sync(memory_path, message, written)
                result.committed = True
    result.written = len(written)
    if written and not check:
        logger.info(f"stale-span repair: {result.spans} span(s) on {len(written)} page(s)")
    return result

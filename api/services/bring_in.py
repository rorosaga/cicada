"""Bringing a second home's memory into the home: the plan (G132 slice "bring-in", ruling 51a's added sentence).

When a person has two homes (two banks of different bank ids that hold the same person: two computers set up on their
own, a fresh headless server beside a Mac that already had a memory), the second (B) is brought into the home (A) once,
reviewed and undoable: "A second bank enters a home only by a reviewed bring-in that the home writes through its own
tool bodies; git never merges it." A is the only writer before, during and after; B is sealed, read, and handed over as
data (a git bundle of its bank at a frozen sha), and git never merges content. Design and the 13 acceptance tests:
`docs/architecture/headless.md`, "Bringing in a second home".

This module is the **plan**: deterministic, read-only on A, no model, no network. It reads B from a scratch checkout of
the bundle (or a bank folder, for a dry run on a clone) and answers, item by item (the inspect-before-bank-writes rule:
answers, not counts):

* **Episodes**, classed by the id rule (`offered_episode`'s two tests): ``already`` (the same conversation with the same
  or fewer words, or the same words anywhere), ``continues`` (one text a prefix of the other; ``update`` when B heard
  more), ``diverged`` (same session, neither a prefix: its own episode), ``new``, ``deleted_here`` (A's own Delete of
  that conversation: refused, never shown in words) and ``deleted_there`` (B's Delete: the emptied record comes over,
  so B's citations still say deleted; when A still has the conversation it is listed for the person's own Delete). New
  ids are minted by A at apply time, so the map holds B's id and the day the new one will take.
* **Pages**: every B page enters first as a page of its own (``import_id``: its own id when free in A, else
  ``<slug>-<n>``, never a retired one), then a ticked pair is one `page_join.merge` of its own (undoable alone).
  ``same`` is pre-ticked (same id after A's redirects, same type, a shared title or alias; and the person's own page);
  ``maybe`` pairs (a shared name only, or a person by name only: same-name people hold doubt) are never pre-ticked; a
  pair either bank keeps apart is never offered.
* **Claims**: every B claim comes over with its page. Its sources and evidence are re-pointed through the episode map; a
  span is re-checked against the text A will hold (the same text: same offsets; else located exact, whitespace,
  case-insensitive, never fuzzy; else it becomes ``reasoning`` and the claim is still written, G118). A claim id A
  already uses anywhere is re-minted ``clm_<day>_m<digest>`` with ``merged_from``; premises and supersession links among
  B's claims follow the map. The ledger only gains lines: per target page, after = A's lines + B's lines.
* **Everything else in B's tree**, file by file: what is carried by which writer, what A regenerates, what stays on B.

Nothing here writes to either bank. The plan folder (``$CICADA_HOME/merge/<merge id>/``, 0700, files 0600) is outside
every bank. Telemetry and logs carry ids and enums only, never a title or text.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

from api.services import osproc, private_store

PLAN_VERSION = 1
PLAN_FILE = "plan.json"
EPISODE_MAP_FILE = "episode_map.json"
#: Episode classes, in the order the review counts them.
CLASSES = ("new", "already", "continues", "diverged", "deleted_here", "deleted_there")
#: Page pair kinds.
SAME, MAYBE = "same", "maybe"
_CLAIM_ID = re.compile(r"^clm_(\d{4}-\d{2}-\d{2})_")


class BringInRefused(Exception):
    """Nothing planned; ``code`` is an enum for telemetry, the message a sentence for the person."""

    def __init__(self, code: str, sentence: str):
        super().__init__(sentence)
        self.code = code


# --------------------------------------------------------------------------------------------------- the plan folder

def root() -> Path:
    return private_store.home("merge")


#: A merge id as :func:`new_merge_id` makes it (the routes take no other: it names a folder).
MERGE_ID_RE = re.compile(r"^bi_\d{8}_[0-9a-f]{8}$")


def new_merge_id() -> str:
    return f"bi_{datetime.now(timezone.utc).strftime('%Y%m%d')}_{secrets.token_hex(4)}"


def _private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _write_private(path: Path, data) -> None:
    private_store.write_text(path, json.dumps(data, indent=1, sort_keys=False, ensure_ascii=False))


# --------------------------------------------------------------------------------------------------- the source (B)

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                          timeout=600)
    if proc.returncode != 0:
        raise BringInRefused("git_failed", "The other memory could not be read; nothing was changed.")
    return proc.stdout.strip()


def _root_commit(path: Path) -> str | None:
    proc = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=str(path), capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    lines = proc.stdout.split() if proc.returncode == 0 else []
    return sorted(lines)[0] if lines else None


def open_source(source: Path, folder: Path, *, expected_sha: str | None = None) -> tuple[Path, str]:
    """B's bank as a folder to read, and its head sha. A bundle is checked, then cloned into ``folder/b`` (never into a
    bank); a bank folder (a dry run on a clone) is read where it is. ``expected_sha``: the sha B froze; a bundle whose
    head differs is refused before anything else."""
    source = Path(source).expanduser()
    if source.is_dir():
        if not (source / ".git").exists():
            raise BringInRefused("not_a_bank", "That folder is not a memory: it has no history.")
        head = _git(source, "rev-parse", "HEAD")
        path = source
    elif source.is_file():
        heads = subprocess.run(["git", "bundle", "list-heads", str(source)], capture_output=True, text=True,
                               encoding="utf-8", timeout=120)
        sha = next((ln.split()[0] for ln in heads.stdout.splitlines() if ln.endswith(" HEAD")), None)
        if heads.returncode != 0 or not sha:
            raise BringInRefused("bundle_unreadable", "The other memory arrived incomplete; nothing was changed.")
        if expected_sha and sha != expected_sha:
            raise BringInRefused("sha_mismatch", "The other memory changed after it was sealed; nothing was changed.")
        path = folder / "b"
        if path.exists():
            osproc.rmtree(path)
        proc = subprocess.run(["git", "clone", "-q", str(source), str(path)], capture_output=True, text=True,
                              encoding="utf-8", timeout=1800)
        if proc.returncode != 0:
            raise BringInRefused("bundle_unreadable", "The other memory arrived incomplete; nothing was changed.")
        head = _git(path, "rev-parse", "HEAD")
    else:
        raise BringInRefused("not_found", "There is no memory there to bring in.")
    if expected_sha and head != expected_sha:
        raise BringInRefused("sha_mismatch", "The other memory changed after it was sealed; nothing was changed.")
    return path, head


# --------------------------------------------------------------------------------------------------- reading a bank

@dataclass
class _Episode:
    id: str
    fm: dict
    body: str


def _episodes(memory_path: Path) -> list[_Episode]:
    from api.services import markdown_parser

    out = []
    for path in sorted(private_store.paths(private_store.folder(memory_path), "ep_*.md")):
        try:
            parsed = markdown_parser.parse(path)
        except Exception:  # noqa: BLE001 - an unreadable file is listed, never guessed
            out.append(_Episode(path.stem, {"_unreadable": True}, ""))
            continue
        out.append(_Episode(path.stem, dict(parsed.frontmatter or {}), parsed.body or ""))
    return out


def _hash(body: str) -> str:
    return hashlib.sha256(body.strip().encode("utf-8")).hexdigest()


def _when(fm: dict) -> str:
    return str(fm.get("timestamp") or fm.get("received_at") or "")


def _fold(text: str) -> str:
    from api.services.delete_tombstone import fold

    return " ".join(fold(text))


def _names(fm: dict, page_id: str) -> set[str]:
    raw = [fm.get("name"), *(fm.get("aliases") or [] if isinstance(fm.get("aliases"), list) else [])]
    return {n for n in (_fold(str(x)) for x in raw if x) if n} or {_fold(page_id.replace("-", " "))}


@dataclass
class _Page:
    id: str
    fm: dict
    claims: list
    names: set[str]


def _pages(memory_path: Path) -> dict[str, _Page]:
    from api.services import markdown_parser
    from api.services.claims import parse_claims

    out: dict[str, _Page] = {}
    for path in private_store.paths(memory_path / "entities", "*.md"):
        try:
            parsed = markdown_parser.parse(path)
            claims = parse_claims(parsed.body or "")
        except Exception:  # noqa: BLE001
            out[path.stem] = _Page(path.stem, {"_unreadable": True}, [], set())
            continue
        fm = dict(parsed.frontmatter or {})
        out[path.stem] = _Page(path.stem, fm, claims, _names(fm, path.stem))
    return out


# --------------------------------------------------------------------------------------------------- episodes

def _plan_episodes(a: Path, b_eps: list[_Episode], a_eps: list[_Episode]) -> tuple[list[dict], dict[str, str]]:
    """One row per B episode, and the text A will hold for each (by B id) for the span check."""
    from api.services import delete_tombstone, episode_delete, episode_scrub

    by_session: dict[tuple, _Episode] = {}
    by_words: dict[str, str] = {}
    for ep in a_eps:
        sid = ep.fm.get("session_id")
        if sid:
            by_session.setdefault((sid, ep.fm.get("source")), ep)
        if not episode_delete.is_deleted(ep.fm) and ep.body.strip():
            by_words.setdefault(_hash(ep.body), ep.id)
        if ep.fm.get("offered_hash"):
            by_words.setdefault(str(ep.fm["offered_hash"]), ep.id)
    tomb = delete_tombstone.index(a)
    rows: list[dict] = []
    texts: dict[str, str] = {}
    for ep in sorted(b_eps, key=lambda e: (_when(e.fm), e.id)):
        row: dict = {"b": ep.id, "day": ep.id[3:13], "processed": bool(ep.fm.get("processed"))}
        if ep.fm.get("_unreadable"):
            rows.append({**row, "class": "unreadable", "a": None})
            continue
        body, _ = episode_scrub.scrub(ep.body)
        masked, spans = delete_tombstone.mask_text(body, tomb) if tomb is not None else (body, [])
        if spans:
            row["masked_turns"] = len(spans)
        here = by_session.get((ep.fm.get("session_id"), ep.fm.get("source"))) if ep.fm.get("session_id") else None
        if episode_delete.is_deleted(ep.fm):
            row.update({"class": "deleted_there", "a": None})
            if here is not None and not episode_delete.is_deleted(here.fm):
                row.update({"a": here.id, "still_here": True})
            rows.append(row)
            continue
        if here is not None and episode_delete.is_deleted(here.fm):
            rows.append({**row, "class": "deleted_here", "a": here.id})
            continue
        if here is not None:
            mine, theirs = here.body.strip(), masked.strip()
            if theirs == mine or mine.startswith(theirs):
                row.update({"class": "already" if theirs == mine else "continues", "a": here.id, "update": False})
                texts[ep.id] = here.body
            elif theirs.startswith(mine):
                row.update({"class": "continues", "a": here.id, "update": True})
                texts[ep.id] = masked
            else:
                row.update({"class": "diverged", "a": None})
                texts[ep.id] = masked
            rows.append(row)
            continue
        same_words = by_words.get(_hash(masked))
        if same_words:
            rows.append({**row, "class": "already", "a": same_words, "update": False})
            texts[ep.id] = next((e.body for e in a_eps if e.id == same_words), masked)
            continue
        rows.append({**row, "class": "new", "a": None})
        texts[ep.id] = masked
    return rows, texts


# --------------------------------------------------------------------------------------------------- pages

def _free_id(name: str, taken: set[str]) -> str:
    """`page_join._new_id`'s rule over a set: the slug when free, else ``<slug>-2`` … (never a retired id)."""
    from api.services.id_utils import sanitize_id

    slug = sanitize_id(name) or "page"
    if slug not in taken:
        return slug
    n = 2
    while f"{slug}-{n}" in taken:
        n += 1
    return f"{slug}-{n}"


def _plan_pages(a: Path, b: Path, a_pages: dict[str, _Page], b_pages: dict[str, _Page], *,
                received: bool = False) -> list[dict]:
    from api.services import merge_rejections, page_redirects
    from api.services.everyday_names import owner_id

    a_redirects = page_redirects.load(a)
    b_redirects = page_redirects.load(b)
    apart = merge_rejections.kept_apart(a) | merge_rejections.kept_apart(b)
    by_name: dict[str, set[str]] = {}
    for p in a_pages.values():
        for n in p.names:
            by_name.setdefault(n, set()).add(p.id)
    a_owner, b_owner = owner_id(a), owner_id(b)
    taken = set(a_pages) | set(a_redirects)
    rows = []
    for bid in sorted(b_pages):
        bp = b_pages[bid]
        btype = str(bp.fm.get("type") or "")
        row: dict = {"b": bid, "type": btype, "claims": len(bp.claims)}
        if bp.fm.get("_unreadable"):
            rows.append({**row, "class": "unreadable"})
            continue
        own = bid if bid not in taken else _free_id(str(bp.fm.get("name") or bid), taken)
        taken.add(own)
        row["import_id"] = own
        pairs: list[dict] = []
        if a_owner and bid == b_owner:
            pairs.append({"a": a_owner, "kind": SAME, "why": "owner"})
        target = page_redirects.resolve(a, bid) if bid in a_redirects else bid
        tp = a_pages.get(target or "")
        if tp is not None and not pairs and str(tp.fm.get("type") or "") == btype and tp.names & bp.names:
            pairs.append({"a": tp.id, "kind": SAME, "why": "same_id"})
        seen = {p["a"] for p in pairs}
        for n in sorted(bp.names):
            for aid in sorted(by_name.get(n, ())):
                if aid in seen:
                    continue
                seen.add(aid)
                pairs.append({"a": aid, "kind": MAYBE,
                              "why": "same_name_person" if btype == "person" else "same_name"})
        pairs = [p for p in pairs if merge_rejections._pair(bid, p["a"]) not in apart
                 and merge_rejections._pair(own, p["a"]) not in apart]
        if received:                                  # somebody else's page is never surely one of theirs
            share = (bp.fm.get("received") or {}).get("share")
            # Nor is a page an earlier file of the same pages brought offered: the newer one takes its place.
            pairs = [{**p, "kind": MAYBE} for p in pairs if p["a"] != a_owner
                     and (a_pages[p["a"]].fm.get("received") or {}).get("share") != share]
        # One join per B page: the first pre-ticked pair. Further candidates stay unticked for the person.
        ticked = next((p for p in pairs if p["kind"] == SAME), None)
        for p in pairs:
            p["ticked"] = p is ticked
        row["pairs"] = pairs
        row["join_into"] = ticked["a"] if ticked else None
        row["class"] = SAME if ticked else (MAYBE if pairs else "new")
        b_former = sorted(k for k, v in b_redirects.items() if v == bid)
        if b_former:
            row["redirects"] = b_former
        rows.append(row)
    return rows


# --------------------------------------------------------------------------------------------------- claims and spans

def _remint(claim_id: str, bank_id: str) -> str:
    m = _CLAIM_ID.match(claim_id)
    day = m.group(1) if m else datetime.now(timezone.utc).strftime("%Y-%m-%d")
    digest = hashlib.blake2b(f"{bank_id}/{claim_id}".encode("utf-8"), digest_size=5).hexdigest()
    return f"clm_{day}_m{digest}"


def _span_check(ev, b_text: str | None, a_text: str | None) -> str:
    """``same`` (held at the same offsets), ``moved`` (located the rail's way), ``reasoning`` (not there: kept as the
    contributor's own reasoning), ``broken_in_b`` (did not hold in B either), ``page`` (cites a page). A span on a
    conversation A's person deleted is counted apart by the caller (``deleted_here``): it cites nothing A holds."""
    from api.services import evidence

    if not evidence.is_episode_id(ev.episode):
        return "page"
    if b_text is None or ev.end > len(b_text) or (ev.hash and evidence.body_hash(b_text) != ev.hash):
        return "broken_in_b"
    if a_text is None:
        return "reasoning"
    if a_text == b_text:
        return "same"
    quote = b_text[ev.start:ev.end]
    if a_text[ev.start:ev.end] == quote:
        return "same"
    return "moved" if evidence.locate(a_text, quote) is not None else "reasoning"


def _plan_claims(bank_id: str, page_rows: list[dict], a_pages: dict[str, _Page], b_pages: dict[str, _Page],
                 ep_map: dict[str, str | None], b_texts: dict[str, str], a_texts: dict[str, str]) -> dict:
    a_ids = {c.id for p in a_pages.values() for c in p.claims}
    reminted: dict[str, str] = {}
    for p in b_pages.values():
        for c in p.claims:
            if c.id in a_ids:
                reminted[c.id] = _remint(c.id, bank_id)
    spans = {k: 0 for k in ("same", "moved", "reasoning", "broken_in_b", "page", "deleted_here")}
    sources_unmapped = 0
    ledger: list[dict] = []
    for row in page_rows:
        bp = b_pages.get(row["b"])
        if bp is None or row.get("class") == "unreadable":
            continue
        for c in bp.claims:
            for src in c.source_episodes or []:
                if src.startswith("ep_") and not ep_map.get(src):
                    sources_unmapped += 1
            for ev in getattr(c, "evidence", None) or []:
                if not ev.is_span():
                    continue
                if ev.episode in ep_map and ep_map[ev.episode] is None:
                    spans["deleted_here"] += 1
                    continue
                spans[_span_check(ev, b_texts.get(ev.episode), a_texts.get(ev.episode))] += 1
        target = row.get("join_into")
        before = len(a_pages[target].claims) if target in a_pages else 0
        ledger.append({"page": target or row["import_id"], "b": row["b"], "a_before": before,
                       "b_imported": len(bp.claims), "after": before + len(bp.claims)})
    return {"reminted": reminted, "spans": spans, "sources_unmapped": sources_unmapped, "ledger": ledger}


# --------------------------------------------------------------------------------------------------- everything else

#: Where each of B's tracked files goes, by its first path part: (handling, writer). Anything not named here stays on
#: B and is listed by name, never carried silently.
_CARRIED = {
    "episodes": ("episodes", "episode_ids.create_episode"),
    "entities": ("pages", "markdown_parser.write_new, page_join.merge"),
    "inbox": ("choices", "inbox_generator.carry_in (open questions; an answer is on its page already)"),
    "clarifications": ("choices", "none: an older inbox, kept in the history"),
    "nudges": ("choices", "none: an older inbox, kept in the history"),
    "reminders": ("choices", "reminders.carry_in"),
    "groups": ("choices", "saved_groups.carry_in"),
    "graph_edges.yaml": ("choices", "entity_merge.carry_in_edges"),
    "pending_entities.jsonl": ("choices", "pending_store.carry_in"),
    "backlog": ("choices", "backlog.carry_in (one file per item)"),
    "design": ("choices", "design_refs.carry_in"),
    "captures": ("choices", "site_captures.carry_in (append-only), site_map.carry_in"),
    "sources": ("choices", "media_ingestor.save_url_index (what is saved; its own connections' records stay)"),
    "assets": ("choices", "entity_picture.carry_in, and each look's and capture's own"),
    "_merge_rejected.yaml": ("choices", "merge_rejections (union)"),
    "_redirects.yaml": ("choices", "page_redirects (union, re-pointed)"),
    "_preferences.md": ("choices", "preferences (the person's own block)"),
}
_REGENERATED = {"_state.md", "_index.md", "hubs", "derived", ".gitignore", "_predicates.yaml"}


def _choice_of(rel: str) -> tuple[str, bool]:
    """``(kind, comes)`` of a file under a ``choices`` name: what the review counts it as, and whether the apply brings
    it (``bring_in_choices``). ``("", True)`` is one that comes with another and is not counted."""
    parts = rel.split("/")
    if parts[0] == "inbox":
        return ("inbox", True) if len(parts) == 2 else ("settled", False)
    if parts[0] in ("clarifications", "nudges"):
        return "settled", False
    if parts[0] == "sources":
        return ("", True) if rel == "sources/url_index.json" else ("sources", False)
    if parts[0] == "assets":
        return ("pictures" if parts[1:2] == ["pictures"] else "", True)
    if parts[:2] in (["design", "techniques"], ["captures", "_sites"]) or parts[0].startswith("_") or parts[0] in (
            "groups", "graph_edges.yaml", "pending_entities.jsonl"):
        return "", True
    return parts[0], parts[0] in ("backlog", "reminders", "design", "captures")


def _inventory(b: Path) -> dict:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=str(b), capture_output=True, timeout=300)
    files = [f for f in out.stdout.decode("utf-8", "replace").split("\0") if f]
    carried: dict[str, int] = {}
    left: dict[str, int] = {}
    regenerated = 0
    stays: list[str] = []
    for rel in files:
        top = rel.split("/", 1)[0]
        if rel.rsplit("/", 1)[-1].startswith("."):
            regenerated += 1        # a one-time step's marker (`inbox/.deduped`), never something the person made
            continue
        if top in _CARRIED:
            kind = _CARRIED[top][0]
            name, comes = _choice_of(rel) if kind == "choices" else ("", True)
            if name:
                side = carried if comes else left
                side[name] = side.get(name, 0) + 1
        elif top in _REGENERATED:
            regenerated += 1
        else:
            stays.append(rel)
            left["other"] = left.get("other", 0) + 1
    return {"files": len(files), "choices": carried, "left": left, "regenerated": regenerated, "stays_on_b": sorted(stays),
            "writers": {k: v[1] for k, v in _CARRIED.items()}}


# --------------------------------------------------------------------------------------------------- the plan

def plan(a: Path, source: Path, *, bank_id: str | None = None, expected_sha: str | None = None,
         merge_id: str | None = None, folder: Path | None = None, received: bool = False) -> dict:
    """Build and store the plan for bringing ``source`` (B: a bundle or a bank folder) into ``a``. Read-only on both
    banks. ``received``: B is what somebody else sent (`from_someone`), so nothing in it is taken for the person's own:
    no conversation is matched with one here and no pair is ticked. Returns the plan; ``plan["folder"]`` holds ``plan.json`` and ``episode_map.json``."""
    from api.services import demo_guard

    t0 = time.monotonic()
    a = Path(a)
    if demo_guard.is_demo(a):
        raise BringInRefused("demo_bank", "A demo memory never takes in another memory.")
    merge_id = merge_id or new_merge_id()
    folder = _private_dir(Path(folder) if folder else root() / merge_id)
    b, head = open_source(Path(source), folder, expected_sha=expected_sha)
    if demo_guard.is_demo(b):
        raise BringInRefused("demo_bank", "A demo memory is never brought in.")
    if a.resolve() == b.resolve():
        raise BringInRefused("same_bank", "That is this memory itself; there is nothing to bring in.")
    a_root, b_root = _root_commit(a), _root_commit(b)
    if a_root and a_root == b_root:
        raise BringInRefused("same_bank", "That is a copy of this memory, not another one; there is nothing to "
                                          "bring in.")
    bank_id = bank_id or f"root-{(b_root or head)[:16]}"
    a_eps, b_eps = _episodes(a), _episodes(b)
    ep_rows, a_texts = _plan_episodes(a, b_eps, [] if received else a_eps)
    ep_map = {r["b"]: None if r["class"] in ("deleted_here", "unreadable") else (r.get("a") or f"new:{r['day']}")
              for r in ep_rows}
    b_texts = {e.id: e.body for e in b_eps}
    a_pages, b_pages = _pages(a), _pages(b)
    page_rows = _plan_pages(a, b, a_pages, b_pages, received=received)
    claims = _plan_claims(bank_id, page_rows, a_pages, b_pages, ep_map, b_texts, a_texts)
    counts = {c: sum(1 for r in ep_rows if r["class"] == c) for c in (*CLASSES, "unreadable")}
    pages = {k: sum(1 for r in page_rows if r.get("class") == k) for k in (SAME, MAYBE, "new", "unreadable")}
    unread = sum(1 for r in ep_rows if r["class"] in ("new", "diverged") and not r["processed"])
    revised = sum(1 for r in ep_rows if r["class"] == "continues" and r.get("update"))
    result = {
        "version": PLAN_VERSION, "mergeId": merge_id,
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": {"bank": a.name, "head": _git(a, "rev-parse", "HEAD") if (a / ".git").exists() else None},
        "source": {"bankId": bank_id, "head": head, "path": str(b)},
        "episodes": {"counts": counts, "writes": counts["new"] + counts["diverged"] + counts["deleted_there"]
                     - sum(1 for r in ep_rows if r["class"] == "deleted_there" and r.get("still_here")),
                     "revised": revised, "sleepReads": unread + revised,
                     "maskedTurns": sum(r.get("masked_turns", 0) for r in ep_rows),
                     "deletedOnBStillHere": [r["a"] for r in ep_rows if r.get("still_here")],
                     "rows": ep_rows},
        "pages": {"counts": pages, "ticked": sum(1 for r in page_rows if r.get("join_into")),
                  "rows": page_rows},
        "claims": {"total": sum(len(p.claims) for p in b_pages.values()), "reminted": claims["reminted"],
                   "spans": claims["spans"], "sourcesUnmapped": claims["sources_unmapped"],
                   "ledger": claims["ledger"]},
        "inventory": _inventory(b),
        "modelCalls": 0, "received": received,
        "seconds": round(time.monotonic() - t0, 2),
    }
    result["ledgerHolds"] = all(r["after"] >= r["a_before"] + r["b_imported"] for r in claims["ledger"])
    _write_private(folder / EPISODE_MAP_FILE, ep_map)
    _write_private(folder / PLAN_FILE, result)
    result["folder"] = str(folder)
    logger.info(f"bring_in: planned {merge_id}: {sum(counts.values())} episodes, {len(page_rows)} pages")
    return result


def summary_text(p: dict) -> str:
    """The plan as the review's lines, in words with no title or quoted text."""
    e, pg, c = p["episodes"]["counts"], p["pages"]["counts"], p["claims"]
    lines = [
        f"Conversations: {e['new'] + e['diverged']} new, {e['already'] + e['continues']} already here "
        f"({p['episodes']['revised']} heard further on the other computer), {e['diverged']} kept as other versions.",
        f"Pages: {pg['new'] + pg['maybe']} new, {pg[SAME]} the same as one here, {pg[MAYBE]} that may be the same "
        "(not ticked).",
        f"Facts: {c['total']} come over; {len(c['reminted'])} get a new id; spans: {c['spans']['same']} unchanged, "
        f"{c['spans']['moved']} found again, {c['spans']['reasoning']} kept as reasoning.",
        f"Deleted here, stays deleted: {e['deleted_here']}. Deleted on the other computer, still here: "
        f"{len(p['episodes']['deletedOnBStillHere'])}.",
    ]
    stays = p["inventory"]["stays_on_b"]
    if stays:
        lines.append(f"{len(stays)} other files stay on the other computer.")
    lines.append(f"Next Sleep reads {p['episodes']['sleepReads']} conversations. Nothing was written.")
    return "\n".join(lines)

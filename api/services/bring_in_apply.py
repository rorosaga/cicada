"""Bringing a second home's memory into the home: apply, journal, abort and undo (G132 slice "bring-in" 2, ruling 109).

The plan (`bring_in.plan`) answered item by item; this writes it, once, into the home (A) and only through A's own
writers. A is the only writer before, during and after; B (the source) is only read, from the folder the plan read, at
the sha the plan froze. Git never merges content (ruling 51a's added sentence): every byte that enters A's tree goes
through ``episode_ids.create_episode``, ``markdown_parser.write_new`` / ``write``, the kept-apart and redirect writers,
and ``page_join.merge``, and every commit through ``git_service``.

**The window.** ``$CICADA_HOME/sync/merging.json`` (fsynced) closes A's doors first: ``home_move.writes_closed`` is
true, so the tool door answers 503 ``home_merging`` with a sentence (an outbox or the hooks' spool sends it again
afterwards), Sleep does not start, and every guarded writer refuses (``write_admission.holding``) except the merge's
own thread. A running Sleep is parked at its next safe point (the move's rule), then the writers admitted before the
close are waited out (``write_admission.wait_for_writers``). Awake capture never takes admission; its episodes are
minted under the episode lock beside the merge's, so ids never collide.

**The steps**, each its own commit authored ``user`` (the person approved the review), trigger ``merge/<step>``:

1. ``episodes``: a new or diverged conversation is a new episode (A mints its id: the day of its own date, max + 1),
   ``received_at`` kept, ``processed`` as B had it (``processed_by: merge/<id>``: B's pages that rest on it come over
   too), scrubbed and masked by A's tombstones; a conversation B heard further is updated in place with a ``revised``
   record and read again; B's Delete comes over as the emptied record. Each carries ``merged_from: <bank>/<B id>``, so
   a re-run finds it.
2. ``pages``: every B page enters as a page of its own (``import_id``), its claims re-pointed: sources and spans
   through the episode map (a span is checked against A's text: the same offsets, else located the rail's way, else
   ``reasoning``), claim ids A already uses re-minted with ``merged_from``, links through the page map.
3. ``choices``: kept-apart pairs and redirects, unioned and re-pointed; then the second home's open questions, backlog
   items, reminders, pictures, looks, captures, groups, saved-links index and preferences (``bring_in_choices``).
4. ``joins``: one ``page_join.merge`` per ticked pair, each its own commit (undoable alone from the page's History).
5. ``history``: B's commits kept on ``refs/cicada/merged/<bank id>`` (never a parent of A's line), then the closing
   commit ``Brought in <B>'s memory`` with ``Cicada-Merge`` and ``Cicada-Merged-From`` trailers.

**The journal** (``merge/<id>/journal.json``, fsynced before and after each step) makes a crash resumable: a backend
that starts with ``merging.json`` present finishes (or, failing that, takes back) the merge before its doors open.
**Abort and undo** reverse the merge's commits newest first by new commits (``Undoes: <sha>``; a join through
``page_join.undo``), never by reset; the undo refuses whole, before writing anything, when a file the merge wrote
changed since, and names those pages.

Telemetry and logs carry ids, enums and counts, never a title or text.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

from api.services import osproc, private_store
from api.services.bring_in import EPISODE_MAP_FILE, PLAN_FILE, BringInRefused, _write_private, root

JOURNAL_FILE = "journal.json"
WINDOW_FILE = "merging.json"
STEPS = ("stores", "episodes", "pages", "choices", "joins", "history")
STORES_FILE = "stores.json"
TOKENS_FILE = "tokens.json"
TRIGGER = "merge"
MERGED_REF = "refs/cicada/merged/"
SUBJECT_STEP = "Bring-in"
SUBJECT_CLOSE = "Brought in {name}'s memory"
SUBJECT_UNDO = "Bring-in undone"
MERGE_TRAILER = "Cicada-Merge"
MERGED_FROM_TRAILER = "Cicada-Merged-From"
UNDOES = "Undoes: "
#: How long the window waits for a running Sleep to park, and for writers admitted before the close.
PARK_MAX_S = 600.0
WRITERS_MAX_S = 60.0
MERGING_TEXT = "Your memory is taking in {name}'s. Changes wait a minute or two and then go through."
JOINING_TEXT = "Pages from {name} are being joined with yours; Sleep starts once that is done."
#: The window's phases: the doors closed (episodes, pages, choices), then open while the joins run with Sleep held.
CLOSED, JOINING = "closed", "joining"
#: The steps that run behind closed doors; the rest run with the doors open, one admitted writer at a time.
CLOSED_STEPS = ("stores", "episodes", "pages", "choices")
#: Writer-owned episode keys a carried episode never keeps: A decides them.
_DROPPED = ("id", "processed", "processed_by", "processed_at", "device")
_EP_ID = re.compile(r"\bep_\d{4}-\d{2}-\d{2}_\d+\b")
_CLM_ID = re.compile(r"\bclm_[0-9A-Za-z_-]+\b")
_WIKILINK = re.compile(r"\[\[([^\]|#\n]+)((?:[|#][^\]\n]*)?)\]\]")
#: Keys whose value names a page by id (frontmatter and claim entries); every other string is left as written.
_PAGE_KEYS = frozenset({"subject", "object_id", "target", "entity", "entity_id", "page", "related", "about",
                        "parent", "project", "projects", "member_of", "part_of", "links", "edges", "see_also"})

_MINE = threading.local()


class ApplyRefused(BringInRefused):
    """Nothing applied (or everything taken back); ``code`` an enum, the message a sentence."""


# --------------------------------------------------------------------------------------------------- the window

def _window_path() -> Path:
    from api.services import home_move

    return home_move._sync_root() / WINDOW_FILE   # noqa: SLF001 - the move's own folder, outside every bank


_WCACHE: dict[str, tuple[tuple[int, int], dict | None]] = {}


def window() -> dict | None:
    """This computer's open bring-in window, or None. One ``stat`` when unchanged: the doors ask on every write."""
    path = _window_path()
    try:
        st = path.stat()
    except OSError:
        return None
    stamp = (st.st_mtime_ns, st.st_size)
    hit = _WCACHE.get(str(path))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        data = json.loads(private_store.read_text(path))
    except (OSError, ValueError):
        data = {"mergeId": None}
    data = data if isinstance(data, dict) else {"mergeId": None}
    _WCACHE[str(path)] = (stamp, data)
    return data


def mine() -> bool:
    """Is this thread the merge's own writer? (Its writes are admitted while the window is open.)"""
    return bool(getattr(_MINE, "active", False))


def doors_closed() -> bool:
    """Are this computer's doors closed by a bring-in? Its first steps close them; its joins run with them open."""
    state = window()
    return state is not None and state.get("phase") != JOINING


def closed_to_others() -> bool:
    """``write_admission.holding``'s second question: a bring-in holds the pages, and this is not its thread."""
    return not mine() and doors_closed()


def sleep_held() -> bool:
    """Sleep starts no run while any bring-in is open, its joins included (it would read B's pages twice)."""
    return window() is not None


def closed_text() -> str:
    state = window() or {}
    name = state.get("name") or "the other computer"
    return (JOINING_TEXT if state.get("phase") == JOINING else MERGING_TEXT).format(name=name)


def _open_window(merge_id: str, bank: Path, name: str, phase: str = CLOSED) -> None:
    from api.services import home_move

    path = _window_path()
    home_move._write_json(path, {"mergeId": merge_id, "bank": str(bank), "name": name,   # noqa: SLF001
                                 "phase": phase, "startedAt": time.time()})
    _WCACHE.clear()


def _close_window() -> None:
    private_store.unlink(_window_path(), missing_ok=True)
    _WCACHE.clear()


def _park_sleep(memory_path: Path) -> None:
    """The move's rule: a running Sleep is cancelled at its next safe point (never mid-write); what it filed stays."""
    from api.services import sleep_cycle

    if sleep_cycle.get_sleep_state().status != "running":
        return
    sleep_cycle.request_cancel()
    deadline = time.monotonic() + PARK_MAX_S
    while sleep_cycle.get_sleep_state().status == "running":
        if time.monotonic() > deadline:
            raise ApplyRefused("sleep_busy", "Sleep did not reach a safe point to stop; nothing was brought in. Try "
                                             "again in a moment.")
        time.sleep(0.25)


# --------------------------------------------------------------------------------------------------- the journal

def _folder(merge_id: str, folder: Path | None) -> Path:
    return Path(folder) if folder else root() / merge_id


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(private_store.read_text(path))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def journal(merge_id: str, folder: Path | None = None) -> dict | None:
    return _read(_folder(merge_id, folder) / JOURNAL_FILE)


def _save(folder: Path, j: dict) -> None:
    _write_private(folder / JOURNAL_FILE, j)


def _crash_point(step: str, when: str) -> None:
    """Test seam (acceptance test 7): ``CICADA_BRING_IN_CRASH=<step>:<before|after>`` ends the process there, as a
    ``kill -9`` would. Never set outside a test."""
    want = os.environ.get("CICADA_BRING_IN_CRASH")
    if want and want == f"{step}:{when}":
        os._exit(137)


# --------------------------------------------------------------------------------------------------- git

def _subject(a: Path, sha: str) -> str:
    return subprocess.run(["git", "-C", str(a), "log", "-1", "--format=%s", sha], capture_output=True, text=True,
                          encoding="utf-8").stdout.strip()


def _head(a: Path) -> str:
    out = subprocess.run(["git", "-C", str(a), "rev-parse", "HEAD"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    return out.stdout.strip()


def _message(subject: str, lines: list[str], merge_id: str, extra_trailers: list[str] = ()) -> str:
    from api.services import git_service

    msg = git_service.build_commit_message(subject, lines, authors=["user"])
    return msg + "".join(f"\n{t}" for t in [f"{MERGE_TRAILER}: {merge_id}", *extra_trailers])


def _commit(a: Path, step: str, merge_id: str, paths: list[str], *, created: set[str] = frozenset(),
            removed: set[str] = frozenset(), extra: list[str] = ()) -> str | None:
    """Commit exactly ``paths`` under the bank's write lock, authored ``user``, trigger ``merge/<step>``."""
    from api.services import git_service

    if not paths or not (a / ".git").exists():
        return None
    trig = f"{TRIGGER}/{step}"
    lines = [f"{p}: {'created' if p in created else 'removed' if p in removed else 'updated'} (trigger: {trig})"
             for p in dict.fromkeys(paths)]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    before = _head(a)
    git_service.commit_touched_sync(a, _message(f"{SUBJECT_STEP}: {step} {stamp}", [*lines, *extra], merge_id),
                                    paths)
    after = _head(a)
    return after if after != before else None


def _invalidate(a: Path) -> None:
    from api.services import bank_index, markdown_parser, page_redirects

    bank_index.invalidate(a)
    markdown_parser.invalidate_pages(os.path.realpath(a))
    page_redirects.invalidate()


# --------------------------------------------------------------------------------------------------- re-pointing

class _Maps:
    """B's ids to A's: episodes, pages and claim ids."""

    def __init__(self, bank_id: str, episodes: dict[str, str | None], pages: dict[str, str], reminted: dict[str, str],
                 tokens: dict[str, str] | None = None):
        self.bank_id = bank_id
        self.episodes = episodes
        self.pages = {k: v for k, v in pages.items() if k != v}
        self.reminted = reminted
        self.tokens = {k: v for k, v in (tokens or {}).items() if k != v}

    def numbers(self, s: str) -> str:
        """B's number tokens as A's (the same length: offsets hold)."""
        if self.tokens and "[number:" in s:
            from api.services.phone_numbers import TOKEN_RE

            s = TOKEN_RE.sub(lambda m: f"[number:{self.tokens.get(m.group(1), m.group(1))}]", s)
        return s

    def ep(self, eid: str) -> str | None:
        return self.episodes.get(eid, eid if eid not in self.episodes else None)

    def text(self, s: str) -> str:
        """Ids inside free text: episode ids through the map (an unmapped B episode id is left), claim ids re-minted,
        page ids only inside a wikilink, number tokens re-keyed."""
        s = self.numbers(s)
        if "ep_" in s:
            s = _EP_ID.sub(lambda m: self.episodes.get(m.group(0)) or m.group(0), s)
        if self.reminted and "clm_" in s:
            s = _CLM_ID.sub(lambda m: self.reminted.get(m.group(0), m.group(0)), s)
        if self.pages and "[[" in s:
            s = _WIKILINK.sub(lambda m: f"[[{self.pages.get(m.group(1).strip(), m.group(1))}{m.group(2)}]]", s)
        return s

    def value(self, v, key: str | None = None):
        if isinstance(v, str):
            if key in _PAGE_KEYS and v in self.pages:
                return self.pages[v]
            return self.text(v)
        if isinstance(v, list):
            return [self.value(x, key) for x in v]
        if isinstance(v, dict):
            return {k: self.value(x, k) for k, x in v.items()}
        return v


class _Texts:
    """Evidence texts, read once each: B's by B id, A's by A id (after the episodes step)."""

    def __init__(self, a: Path, b: Path):
        self.a, self.b = a, b
        self._a: dict[str, str | None] = {}
        self._b: dict[str, str | None] = {}

    def of_a(self, eid: str) -> str | None:
        from api.services import evidence

        if eid not in self._a:
            self._a[eid] = evidence.source_text(self.a, eid)
        return self._a[eid]

    def of_b(self, eid: str) -> str | None:
        from api.services import evidence

        if eid not in self._b:
            self._b[eid] = evidence.source_text(self.b, eid)
        return self._b[eid]


def _evidence(ev: dict, maps: _Maps, texts: _Texts, counts: dict) -> dict:
    """One evidence row re-pointed and re-checked against the text A holds: never located fuzzily (G118)."""
    from api.services import evidence

    doc = str(ev.get("episode") or "")
    try:
        start, end = int(ev.get("start", -1)), int(ev.get("end", -1))
    except (TypeError, ValueError):
        start, end = -1, -1
    if not evidence.is_episode_id(doc):
        new_doc = maps.pages.get(doc, doc)
        return {**ev, "episode": new_doc}
    new_doc = maps.ep(doc)
    is_span = str(ev.get("kind") or "reasoning") != "reasoning" and 0 <= start < end
    if not is_span:
        return {**ev, "episode": new_doc or ""}
    b_text, a_text = texts.of_b(doc), texts.of_a(new_doc) if new_doc else None
    if b_text is None or end > len(b_text):
        counts["broken_in_b"] += 1
        return {**ev, "episode": new_doc or ""}
    if a_text is None:
        counts["reasoning"] += 1
        return {**ev, "episode": new_doc or "", "start": -1, "end": -1, "kind": "reasoning", "hash": ""}
    quote = maps.numbers(b_text[start:end])
    if a_text[start:end] == quote:
        counts["same"] += 1
        return {**ev, "episode": new_doc, "hash": evidence.body_hash(a_text)}
    hit = evidence.locate(a_text, quote)
    if hit is None:
        counts["reasoning"] += 1
        return {**ev, "episode": new_doc, "start": -1, "end": -1, "kind": "reasoning", "hash": ""}
    counts["moved"] += 1
    return {**ev, "episode": new_doc, "start": hit[0], "end": hit[1], "hash": evidence.body_hash(a_text)}


def _claim_line(line: str, maps: _Maps, texts: _Texts, counts: dict) -> str:
    from api.services.claims import _jsonl_line

    try:
        entry = json.loads(line)
    except ValueError:
        return maps.text(line)
    if not isinstance(entry, dict):
        return maps.text(line)
    old_id = str(entry.get("id") or "")
    evs = entry.pop("evidence", None)
    out = maps.value(entry)
    if isinstance(evs, list):
        out["evidence"] = [_evidence(e, maps, texts, counts) if isinstance(e, dict) else e for e in evs]
    srcs = out.get("source_episodes")
    if isinstance(srcs, list):
        out["source_episodes"] = [s for s in srcs if not (isinstance(s, str) and s.startswith("ep_")
                                                          and s in maps.episodes and maps.episodes[s] is None)]
    if old_id in maps.reminted:
        out["merged_from"] = f"{maps.bank_id}/{old_id}"
    return _jsonl_line(out)


def _page_body(body: str, maps: _Maps, texts: _Texts, counts: dict) -> str:
    from api.services import claims_ledger

    match, lines = claims_ledger._fence(body)   # noqa: SLF001 - the ledger's own one-fence reader
    if match is None:
        return maps.text(body)
    head, tail = body[:match.start("payload")], body[match.end("payload"):]
    payload = "\n".join(_claim_line(ln, maps, texts, counts) for ln in (lines or []))
    return maps.text(head) + (payload or "[]") + "\n" + maps.text(tail)


# --------------------------------------------------------------------------------------------------- the steps

def _episode_files(a: Path, bank_id: str) -> dict[str, str]:
    """``merged_from`` → A's id, for every episode a bring-in of this bank already wrote (a re-run finds them)."""
    from api.services import markdown_parser

    found: dict[str, str] = {}
    prefix = f"{bank_id}/"
    for path in private_store.paths(private_store.folder(a), "ep_*.md"):
        try:
            head = private_store.read_text(path, errors="replace")[:4096]
        except OSError:
            continue
        if f"merged_from: {prefix}" not in head and f"merged_update: {prefix}" not in head:
            continue
        fm = markdown_parser.parse(path).frontmatter or {}
        for key in ("merged_from", "merged_update"):
            if str(fm.get(key) or "").startswith(prefix):
                found[str(fm[key])] = path.stem
    return found


def _step_episodes(a: Path, b: Path, plan: dict, merge_id: str, bank_id: str, j: dict) -> dict:
    from api.services import (delete_tombstone, episode_ids, episode_scrub, episode_staging, markdown_parser)

    episodes = private_store.folder(a)
    episodes.mkdir(exist_ok=True)
    done = _episode_files(a, bank_id)
    tomb = delete_tombstone.index(a)
    tokens = _Maps(bank_id, {}, {}, {}, _tokens(j))
    ep_map: dict[str, str | None] = {}
    created: list[str] = []
    updated: list[str] = []
    scrubbed = 0
    with episode_ids.episode_lock(episodes):
        top = episode_ids.max_suffix_by_date(episodes)   # one scan; create_episode re-mints if another writer won
        for row in plan["episodes"]["rows"]:
            cls, bid = row["class"], row["b"]
            key = f"{bank_id}/{bid}"
            if cls in ("already", "deleted_here") or (cls == "continues" and not row.get("update")):
                ep_map[bid] = row.get("a")
                continue
            if cls == "unreadable" or (cls == "deleted_there" and row.get("still_here")):
                ep_map[bid] = row.get("a")
                continue
            parsed = markdown_parser.parse(private_store.path(b, bid))
            fm_b = dict(parsed.frontmatter or {})
            body = parsed.body or ""
            if cls != "deleted_there":
                body, hits = episode_scrub.scrub(body)
                scrubbed += len(hits) if hits else 0
                if tomb is not None:
                    body, _ = delete_tombstone.mask_text(body, tomb)
            else:
                body = ""
            body = tokens.numbers(body)
            if cls == "continues":
                ep_map[bid] = row["a"]
                if key in done:
                    updated.append(private_store.rel(row['a']))   # a re-run: committed with the rest if it was not
                    continue
                path = episodes / f"{row['a']}.md"
                cur = markdown_parser.parse(path)
                fm = dict(cur.frontmatter or {})
                fm[episode_staging.REVISED_KEY] = episode_staging.revision_record(fm)
                fm.update({"processed": False, "merged_update": key})
                fm.pop("content_hash", None)
                markdown_parser.write(path, fm, body)
                updated.append(private_store.rel(row['a']))
                continue
            if key in done:
                ep_map[bid] = done[key]
                created.append(private_store.rel(done[key]))
                continue
            keep = {k: v for k, v in fm_b.items() if k not in _DROPPED}
            if body != (parsed.body or ""):
                keep.pop("content_hash", None)
            processed = bool(fm_b.get("processed"))
            top[row["day"]] = top.get(row["day"], 0) + 1
            fm = {"id": f"ep_{row['day']}_{top[row['day']]:03d}", **keep, "processed": processed,
                  "merged_from": key}
            if processed:
                fm["processed_by"] = f"{TRIGGER}/{merge_id}"
            new_id = episode_ids.create_episode(episodes, fm, body)
            top[row["day"]] = max(top[row["day"]], int(new_id.rsplit("_", 1)[1]))
            ep_map[bid] = new_id
            created.append(private_store.rel(new_id))
    _invalidate(a)
    if scrubbed:
        episode_scrub.record("bring_in", scrubbed, bank=a.name)
    _write_private(Path(j["folder"]) / EPISODE_MAP_FILE, ep_map)
    _crash_point("episodes", "written")
    sha = _commit(a, "episodes", merge_id, [*created, *updated], created=set(created))
    return {"commits": [sha] if sha else [], "created": len(created), "updated": len(updated)}


def receive_stores(merge_id: str, data: dict, folder: Path | None = None) -> None:
    """What the source sent from outside its bank (``bring_in_source.stores``): kept in the merge folder (0600,
    outside every bank) until the stores step takes it in; the vault's digits leave the folder in that same step."""
    _write_private(_folder(merge_id, folder) / STORES_FILE, data or {})


def _tokens(j: dict) -> dict[str, str]:
    return (_read(Path(j["folder"]) / TOKENS_FILE) or {}).get("map") or {}


def _step_stores(a: Path, b: Path, plan: dict, merge_id: str, bank_id: str, j: dict) -> dict:
    """Design 2.2, outside the bank: B's tombstone kept as a second key set of A's mask (a thing deleted there stays
    masked here), and B's numbers re-tokened under A's key through A's vault writer (the token map, letters only, is
    kept; the digits leave the merge folder). No commit: nothing here is in a tree."""
    from api.services import delete_tombstone, phone_numbers

    f = Path(j["folder"])
    data = _read(f / STORES_FILE) or {}
    held = delete_tombstone.carry_in(a, bank_id, data.get("tombstones"))
    tokens = _read(f / TOKENS_FILE)
    if tokens is None:
        vault = {k: v for k, v in (data.get("vault") or {}).items() if phone_numbers.TOKEN_ID_RE.match(str(k))}
        before = set(_vault_ids(a))
        minted = phone_numbers.mint_many(a, sorted(set(vault.values()))) if vault else {}
        tokens = {"map": {b_tid: minted[shown] for b_tid, shown in vault.items() if shown in minted},
                  "new": sorted({t for t in minted.values() if t not in before})}
        _write_private(f / TOKENS_FILE, tokens)
    if "vault" in data:
        data.pop("vault")
        _write_private(f / STORES_FILE, data)
    return {"commits": [], "tombstones": held, "tokens": len(tokens["map"]), "newTokens": tokens["new"]}


def _vault_ids(a: Path) -> list[str]:
    from api.services import phone_numbers

    try:
        return sorted(((phone_numbers._read(a.name) or {}).get("numbers") or {}))   # noqa: SLF001
    except phone_numbers.VaultUnavailable:
        return []


def _carry_recently_deleted(a: Path, j: dict) -> int:
    """B's Recently Deleted, into A's with the days each has left (its ``expires`` kept), its conversations named by
    A's ids. Restored only where it was deleted: here it waits out its days and is then deleted for good."""
    from api.services import recently_deleted

    entries = (_read(Path(j["folder"]) / STORES_FILE) or {}).get("recentlyDeleted") or []
    if not entries:
        return 0
    ep_map = _ep_map(j)
    have = recently_deleted.load(a)
    mine = {e["id"] for e in have if e.get("mergedFrom")}
    added = []
    for e in entries:
        nid = f"{e['id']}-{j['mergeId'][-8:]}"
        if nid in mine:
            continue
        added.append({**e, "id": nid, "episodes": [ep_map.get(x) or x for x in e.get("episodes") or []],
                      "commits": [], "mergedFrom": j["mergeId"]})
    if added:
        with recently_deleted._LOCK:   # noqa: SLF001
            recently_deleted._save(a, [*recently_deleted.load(a), *added])   # noqa: SLF001
    return len(added)


def _take_back_stores(a: Path, j: dict) -> None:
    from api.services import delete_tombstone, phone_numbers, recently_deleted

    delete_tombstone.take_back(a, j["bankId"])
    for tid in (_read(Path(j["folder"]) / TOKENS_FILE) or {}).get("new") or []:
        phone_numbers.discard_unused(a, tid)
    with recently_deleted._LOCK:   # noqa: SLF001
        entries = recently_deleted.load(a)
        kept = [e for e in entries if e.get("mergedFrom") != j["mergeId"]]
        if len(kept) != len(entries):
            recently_deleted._save(a, kept)   # noqa: SLF001


def _ep_map(j: dict) -> dict[str, str | None]:
    return _read(Path(j["folder"]) / EPISODE_MAP_FILE) or {}


def _step_pages(a: Path, b: Path, plan: dict, merge_id: str, bank_id: str, j: dict) -> dict:
    from api.services import markdown_parser

    rows = [r for r in plan["pages"]["rows"] if r.get("class") != "unreadable" and r.get("import_id")]
    maps = _Maps(bank_id, _ep_map(j), {r["b"]: r["import_id"] for r in rows}, plan["claims"]["reminted"], _tokens(j))
    texts = _Texts(a, b)
    counts = {k: 0 for k in ("same", "moved", "reasoning", "broken_in_b")}
    created: list[str] = []
    for row in rows:
        target = a / "entities" / f"{row['import_id']}.md"
        key = f"{bank_id}/{row['b']}"
        if target.exists():
            fm_here = markdown_parser.parse(target, ledger=False).frontmatter or {}
            if fm_here.get("merged_from") == key:
                created.append(f"entities/{row['import_id']}.md")
                continue
            raise ApplyRefused("page_taken", "A page here took a name the plan had kept free; plan again.")
        parsed = markdown_parser.parse(b / "entities" / f"{row['b']}.md")
        fm = {k: v for k, v in (parsed.frontmatter or {}).items() if k not in ("claims_ledger", "facts_ledger")}
        fm = maps.value(fm)
        fm["id"] = row["import_id"]
        fm["merged_from"] = key
        body = _page_body(parsed.body or "", maps, texts, counts)
        markdown_parser.write_new(target, fm, body)
        created.append(f"entities/{row['import_id']}.md")
    _invalidate(a)
    _crash_point("pages", "written")
    sha = _commit(a, "pages", merge_id, created, created=set(created))
    return {"commits": [sha] if sha else [], "created": len(created), "spans": counts}


def _step_choices(a: Path, b: Path, plan: dict, merge_id: str, bank_id: str, j: dict) -> dict:
    from api.services import bring_in_choices, merge_rejections, page_redirects

    # A commit a crash left unnamed: the step is whole, only its name was missing from the journal.
    landed = [s for s in _merge_commits_since(a, j) if _subject(a, s).startswith(f"{SUBJECT_STEP}: choices ")]
    if landed:
        return {"commits": landed[:1], "recentlyDeleted": _carry_recently_deleted(a, j), **(j.get("choices") or {})}
    bring_in_choices.clear(a, j)
    bring_in_choices.begin(a, j)
    _save(Path(j["folder"]), j)
    pages = {r["b"]: r["import_id"] for r in plan["pages"]["rows"] if r.get("import_id")}
    paths: list[str] = []
    rejected = split = redirects = 0
    have = merge_rejections.kept_apart(a)
    for x, y in sorted(merge_rejections.load_rejected(b)):
        pair = (pages.get(x, x), pages.get(y, y))
        if merge_rejections._pair(*pair) not in have:   # noqa: SLF001
            merge_rejections.add_rejected(a, *pair)
            rejected += 1
    for x, y in sorted(merge_rejections.load_split(b)):
        pair = (pages.get(x, x), pages.get(y, y))
        if merge_rejections._pair(*pair) not in have:   # noqa: SLF001
            merge_rejections.add_split(a, *pair)
            split += 1
    same = sum(merge_rejections.add_same(a, name, pages.get(page, page))
               for name, page in merge_rejections.same_rows(b)
               if merge_rejections._pair(name, pages.get(page, page)) not in have   # noqa: SLF001
               and not (a / "entities" / f"{name}.md").exists() and merge_rejections.said_same(a, name) is None)
    if plan.get("received"):             # two pages the person left apart: no later step joins them by their names
        ticks = j.get("ticks") or {}
        for row in plan["pages"]["rows"]:
            for p in row.get("pairs") or ():
                if ticks.get(row["b"]) != p["a"] and merge_rejections._pair(row["import_id"], p["a"]) not in have:   # noqa: SLF001
                    merge_rejections.add_rejected(a, row["import_id"], p["a"])
                    rejected += 1
    if rejected or split or same:
        paths.append(merge_rejections.FILE)
    a_redirects = page_redirects.load(a)
    for old, new in sorted(page_redirects.load(b).items()):
        to = pages.get(new, new)
        if old in a_redirects or (a / "entities" / f"{old}.md").exists() or old in pages:
            continue
        if page_redirects.add(a, old, to):
            redirects += 1
    if redirects:
        paths.append(page_redirects.path(a).relative_to(a).as_posix())
    _invalidate(a)
    carried, more = bring_in_choices.carry(a, b, plan, bank_id, j)
    made = {rel for rel, data in _blobs_at(a, "HEAD", more).items() if data is None} if (a / ".git").exists() else set()
    _invalidate(a)
    counts = {"rejected": rejected, "split": split, "redirects": redirects, "carried": carried}
    j["choices"] = counts
    _save(Path(j["folder"]), j)
    _crash_point("choices", "written")
    sha = _commit(a, "choices", merge_id, [*paths, *more], created=made)
    return {"commits": [sha] if sha else [], "recentlyDeleted": _carry_recently_deleted(a, j), **counts}


def _joined(a: Path, loser: str, winner: str) -> bool:
    from api.services import page_redirects

    return not (a / "entities" / f"{loser}.md").exists() and page_redirects.resolve(a, loser) == winner


def _step_joins(a: Path, b: Path, plan: dict, merge_id: str, bank_id: str, j: dict, ticks) -> dict:
    from api.services import page_join

    from api.services import entity_merge

    with entity_merge.reference_scan_cache():
        return _joins(a, plan, merge_id, j, ticks)


def _joins(a: Path, plan: dict, merge_id: str, j: dict, ticks) -> dict:
    from api.services import page_join

    state = j.setdefault("joins", {})
    refused = 0
    for row in plan["pages"]["rows"]:
        winner = ticks.get(row["b"], row.get("join_into")) if ticks is not None else row.get("join_into")
        loser = row.get("import_id")
        if not winner or not loser or loser in state:
            continue
        if _joined(a, loser, winner):
            found = page_join.latest(a, winner)
            state[loser] = {"winner": winner, "commit": found[0] if found else None}
            continue
        try:
            from api.services import write_admission

            # The doors are open again: each join is an admitted writer of its own, like a join from the app.
            with write_admission.admitted(a):
                done = page_join.merge(a, loser, winner, author="user", trigger=f"{TRIGGER}/joins",
                                       extra_lines=[f"{MERGE_TRAILER}: {merge_id}"])
        except page_join.JoinError:
            state[loser] = {"winner": winner, "commit": None, "refused": True}
            refused += 1
        else:
            state[loser] = {"winner": winner, "commit": done.get("commit")}
        _save(Path(j["folder"]), j)
        if len(state) == 1:
            _crash_point("joins", "one")
    commits = [v["commit"] for v in state.values() if v.get("commit")]
    return {"commits": [], "joins": commits, "joined": len(commits), "refused": refused}


def _step_history(a: Path, b: Path, plan: dict, merge_id: str, bank_id: str, j: dict) -> dict:
    from api.services import write_admission

    # The doors are open again: the history is one admitted writer, like each join.
    with write_admission.admitted(a):
        return _history(a, b, plan, merge_id, bank_id, j)


def _history(a: Path, b: Path, plan: dict, merge_id: str, bank_id: str, j: dict) -> dict:
    from api.services import git_service

    head = plan["source"]["head"]
    ref = f"{MERGED_REF}{bank_id}"
    if (a / ".git").exists():
        have = subprocess.run(["git", "-C", str(a), "rev-parse", "--verify", "--quiet", ref], capture_output=True,
                              text=True, encoding="utf-8").stdout.strip()
        if have != head:
            git_service.run_git_write_sync(a, "fetch", "--no-tags", "--quiet", str(b), f"+HEAD:{ref}")
            have = subprocess.run(["git", "-C", str(a), "rev-parse", "--verify", "--quiet", ref],
                                  capture_output=True, text=True, encoding="utf-8").stdout.strip()
            if have != head:
                raise ApplyRefused("sha_mismatch", "The other memory changed after it was sealed; it was taken back.")
        name = j.get("name") or "the other computer"
        msg = _message(f"Brought in {name}" if plan.get("received") else SUBJECT_CLOSE.format(name=name), [f"{ref}: kept (trigger: {TRIGGER}/history)"], merge_id,
                       [f"{MERGED_FROM_TRAILER}: {bank_id}@{head}"])
        before = _head(a)
        with git_service.write_lock(a):
            git_service.run_git_write_sync(a, "commit", "--allow-empty", "-q", "-m", msg)
        sha = _head(a)
        return {"commits": [sha] if sha != before else [], "ref": ref}
    return {"commits": [], "ref": None}


# --------------------------------------------------------------------------------------------------- apply

def _load(merge_id: str, folder: Path | None) -> tuple[Path, dict]:
    f = _folder(merge_id, folder)
    plan = _read(f / PLAN_FILE)
    if plan is None:
        raise ApplyRefused("no_plan", "There is no plan to bring in; plan it first.")
    return f, plan


def _source(plan: dict, f: Path) -> Path:
    path = plan["source"].get("path")
    b = Path(path) if path else f / "b"
    if not (b / ".git").exists():
        raise ApplyRefused("source_gone", "The other memory is no longer here to read; nothing was brought in.")
    head = subprocess.run(["git", "-C", str(b), "rev-parse", "HEAD"], capture_output=True, text=True, encoding="utf-8").stdout.strip()
    if head != plan["source"]["head"]:
        raise ApplyRefused("sha_mismatch", "The other memory changed after it was planned; plan again.")
    return b


def apply(a: Path, merge_id: str, *, folder: Path | None = None, ticks: dict[str, str | None] | None = None,
          name: str | None = None) -> dict:
    """Bring the planned memory into ``a``. ``ticks``: the review's answers, B page id → the A page to join it into
    (``None`` for none); absent, the plan's pre-ticked pairs. Resumes a journal it finds. Returns the journal."""
    from api.services import demo_guard, write_admission

    a = Path(a)
    f, plan = _load(merge_id, folder)
    if demo_guard.is_demo(a):
        raise ApplyRefused("demo_bank", "A demo memory never takes in another memory.")
    j = journal(merge_id, f)
    if j is not None and j.get("state") in ("done", "undone", "aborted"):
        return j
    b = _source(plan, f)
    bank_id = plan["source"]["bankId"]
    if j is None:
        if (a / ".git").exists() and plan["target"].get("head") and _head(a) != plan["target"]["head"]:
            raise ApplyRefused("stale_plan", "This memory changed since the plan was made; plan again.")
        j = {"mergeId": merge_id, "bank": str(a), "folder": str(f), "bankId": bank_id, "name": name or bank_id,
             "state": "applying", "preHead": _head(a) if (a / ".git").exists() else None, "steps": {},
             "ticks": ticks, "startedAt": time.time()}
        _save(f, j)
    ticks = j.get("ticks")
    t0 = time.monotonic()
    closed = [s for s in CLOSED_STEPS if not (j["steps"].get(s) or {}).get("done")]
    _open_window(merge_id, a, j["name"], CLOSED if closed else JOINING)
    _MINE.active = bool(closed)
    try:
        _park_sleep(a)
        if closed and not write_admission.wait_for_writers(a, give_up_after=WRITERS_MAX_S):
            raise ApplyRefused("writers_busy", "A change was still being saved; nothing was brought in. Try again in "
                                               "a moment.")
        for step in STEPS:
            if step not in CLOSED_STEPS and mine():
                # The doors open: the joins and the history run as ordinary admitted writes, Sleep still held.
                _open_window(merge_id, a, j["name"], JOINING)
                _MINE.active = False
                j.setdefault("windowSeconds", round(time.monotonic() - t0, 2))
                _save(f, j)
            if (j["steps"].get(step) or {}).get("done"):
                continue
            _crash_point(step, "before")
            if step == "joins":
                out = _step_joins(a, b, plan, merge_id, bank_id, j, ticks)
            else:
                out = globals()[f"_step_{step}"](a, b, plan, merge_id, bank_id, j)
            j["steps"][step] = {**out, "done": True}
            _save(f, j)
            _crash_point(step, "after")
        j.setdefault("windowSeconds", 0.0)
        j.update({"state": "done", "postHead": _head(a) if (a / ".git").exists() else None,
                  "applySeconds": round(time.monotonic() - t0, 2), "finishedAt": time.time()})
        _save(f, j)
    except BaseException as exc:
        code = getattr(exc, "code", type(exc).__name__)
        logger.warning(f"bring_in: {merge_id} stopped at a step ({code}); taking back what it applied")
        try:
            _open_window(merge_id, a, j["name"], CLOSED)
            _MINE.active = True
            write_admission.wait_for_writers(a, give_up_after=WRITERS_MAX_S)
            _undo_commits(a, j, f, reason="aborted")
        except Exception as undo_exc:  # noqa: BLE001
            logger.error(f"bring_in: {merge_id} could not be taken back ({type(undo_exc).__name__}); the window "
                         "stays closed until it is")
            raise
        _close_window()
        _MINE.active = False
        raise
    _MINE.active = False
    _close_window()
    _tidy(f)
    s = j["steps"]
    logger.info(f"bring_in: applied {merge_id}: {s['episodes']['created']} episodes, {s['pages']['created']} pages, "
                f"{s['joins']['joined']} joins, window {j['windowSeconds']}s")
    return j


# --------------------------------------------------------------------------------------------------- abort and undo

def _tidy(f: Path) -> None:
    """Nothing after the apply reads the other memory's files again (the undo works from git and the journal), and a
    hard delete would not reach them here: the checkout the plan read and the stores that came with it go."""
    from api.services import bring_in_choices

    bring_in_choices.tidy(f)
    osproc.rmtree(f / "b")       # only ever the plan's own checkout, never a bank it was given
    private_store.unlink(f / STORES_FILE, missing_ok=True)


def _commits(j: dict) -> list[tuple[str, str]]:
    """``(sha, kind)`` of every commit the merge made, oldest first; kind ``join`` or ``step``."""
    out: list[tuple[str, str]] = []
    for step in STEPS:
        s = j["steps"].get(step) or {}
        if step == "joins":
            out += [(v["commit"], "join") for v in (j.get("joins") or {}).values() if v.get("commit")]
        else:
            out += [(sha, "step") for sha in s.get("commits") or []]
    return out


def _merge_commits_since(a: Path, j: dict) -> list[str]:
    """Commits on A's line since the merge began that carry its trailer (a crash may have left one the journal does
    not name yet)."""
    pre = j.get("preHead")
    if not pre or not (a / ".git").exists():
        return []
    out = subprocess.run(["git", "-C", str(a), "log", "--format=%H", "-F",
                          f"--grep={MERGE_TRAILER}: {j['mergeId']}", f"{pre}..HEAD"], capture_output=True, text=True, encoding="utf-8")
    return [s for s in out.stdout.split() if s]


def _changed_since(a: Path, j: dict, commits: list[str]) -> list[str]:
    """Files the merge wrote whose bytes changed after its last commit (the whole undo's honest limit). A file daily
    use writes too is not one: only the merge's part of it is taken out (``bring_in_choices.take_back``)."""
    from api.services import bring_in_choices, inbox_tend

    if not commits:
        return []
    last = commits[-1]
    want = set(commits)
    rows = [(sha, files) for sha, files in _range(a, j["preHead"]) if sha in want] if j.get("preHead") else []
    if {sha for sha, _ in rows} == want:
        # One git log and one cat-file for the whole merge (thousands of joins), not two git calls per file.
        rels = list(dict.fromkeys(rel for _, files in rows for rel in files))
        at_end = _blobs_at(a, last, rels)
        return sorted(rel for rel in rels if bring_in_choices.blocks(
            rel, private_store.read_bytes(a / rel) if (a / rel).is_file() else None, at_end[rel]))
    seen: set[str] = set()
    changed: list[str] = []
    for sha in commits:
        for rel in inbox_tend._changed(a, sha):   # noqa: SLF001
            if rel in seen:
                continue
            seen.add(rel)
            at_end = inbox_tend._git_bytes(a, f"{last}:{rel}")   # noqa: SLF001
            p = a / rel
            now = private_store.read_bytes(p) if p.is_file() else None
            if bring_in_choices.blocks(rel, now, at_end):
                changed.append(rel)
    return sorted(changed)


def _reverse(a: Path, sha: str, merge_id: str) -> str | None:
    """Take one step commit back by a new commit: each file it wrote put back as it was before, when it is still as
    the commit left it."""
    from api.services import bring_in_choices, git_service, inbox_tend

    writes: list[tuple[str, bytes | None]] = []
    for rel in inbox_tend._changed(a, sha):   # noqa: SLF001
        before = inbox_tend._git_bytes(a, f"{sha}^:{rel}")   # noqa: SLF001
        after = inbox_tend._git_bytes(a, f"{sha}:{rel}")   # noqa: SLF001
        p = a / rel
        now = private_store.read_bytes(p) if p.is_file() else None
        if now == before:
            continue
        if now != after and not bring_in_choices.blocks(rel, now, after):
            if (back := bring_in_choices.take_back(rel, now, after, before)) != now:
                writes.append((rel, back))
            continue
        if now != after:
            raise ApplyRefused("changed_since", "A page the bring-in wrote changed since; nothing more was undone.")
        writes.append((rel, before))
    if not writes:
        return None
    for rel, data in writes:
        p = a / rel
        if data is None:
            private_store.unlink(p, missing_ok=True)
        else:
            inbox_tend._write_bytes(p, data)   # noqa: SLF001
    _invalidate(a)
    trig = f"{TRIGGER}/undo"
    lines = [f"{rel}: {'removed' if data is None else 'updated'} (trigger: {trig})" for rel, data in writes]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    before_head = _head(a)
    git_service.commit_touched_sync(a, _message(f"{SUBJECT_UNDO} {stamp}", [*lines, "", f"{UNDOES}{sha}"], merge_id),
                                    [rel for rel, _ in writes])
    after_head = _head(a)
    return after_head if after_head != before_head else None


def _range(a: Path, pre: str) -> list[tuple[str, list[str]]]:
    """``(sha, files)`` of every commit on A's line after ``pre``, one git call."""
    out = subprocess.run(["git", "-C", str(a), "log", "--format=%x1e%H", "--name-only", "-z", "--no-renames",
                          f"{pre}..HEAD"], capture_output=True)
    if out.returncode != 0:
        return []
    rows = []
    for rec in out.stdout.decode("utf-8", "replace").split("\x1e")[1:]:
        sha, _, rest = rec.partition("\0")
        rows.append((sha.strip(), [p.lstrip("\n") for p in rest.split("\0") if p.strip("\n")]))
    return rows


def _blobs_at(a: Path, rev: str, rels: list[str]) -> dict[str, bytes | None]:
    """Every file's bytes at ``rev`` in one ``git cat-file --batch`` (``None``: not there)."""
    if not rels:
        return {}
    proc = subprocess.run(["git", "-C", str(a), "cat-file", "--batch"],
                          input="".join(f"{rev}:{r}\n" for r in rels).encode("utf-8"), capture_output=True)
    data, i, out = proc.stdout, 0, {}
    for rel in rels:
        nl = data.index(b"\n", i)
        head = data[i:nl].split()
        i = nl + 1
        if len(head) == 3 and head[1] == b"blob":
            size = int(head[2])
            out[rel] = data[i:i + size]
            i += size + 1
        else:
            out[rel] = None
    return out


def _reverse_all(a: Path, j: dict, named: list[tuple[str, str]]) -> bool:
    """The whole merge taken back in ONE commit: every file it wrote put back as it was at ``preHead``. Exact, and
    only when nothing else since the merge began wrote any of those files (no other commit, no uncommitted change),
    save one ``bring_in_choices.take_back`` can take the merge out of, and no part of it was taken back yet; otherwise
    ``False`` and the one-commit-at-a-time path runs. Its message names
    every commit it takes back (``Undoes:``), so each join reads as undone in its page's History."""
    from api.services import bring_in_choices, git_service

    pre = j.get("preHead")
    if not named or not pre or j.get("undone") or not (a / ".git").exists():
        return False
    shas = {sha for sha, _ in named}
    rows = _range(a, pre)
    if not shas <= {sha for sha, _ in rows}:
        return False
    mine: dict[str, str] = {}       # file -> the merge's last commit that wrote it
    others: set[str] = set()
    for sha, files in reversed(rows):
        if sha not in shas:
            others.update(files)
        elif others & set(files):
            return False            # someone else's write sits under one of the merge's: only commit by commit keeps it
        else:
            mine.update(dict.fromkeys(files, sha))
    rels = list(mine)
    touched = (others | git_service.dirty_paths_sync(a)) & set(rels)
    before = _blobs_at(a, pre, rels)
    now = _blobs_at(a, "HEAD", rels)
    after = {rel: blob for sha in {mine[rel] for rel in touched}
             for rel, blob in _blobs_at(a, sha, sorted(r for r in touched if mine[r] == sha)).items()}
    for rel in sorted(touched):
        now[rel] = private_store.read_bytes(a / rel) if (a / rel).is_file() else None
        if bring_in_choices.blocks(rel, now[rel], after[rel]) or not bring_in_choices.is_choice(rel):
            return False
        try:
            before[rel] = bring_in_choices.take_back(rel, now[rel], after[rel], before[rel])
        except ValueError:
            return False
    if not mine:
        return False
    writes = [(rel, before[rel]) for rel in rels if before[rel] != now[rel]]
    if writes:
        for rel, data in writes:
            p = a / rel
            if data is None:
                private_store.unlink(p, missing_ok=True)
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                private_store.replace(private_store.stage(p, data), p)
        if any(rel.startswith("design/") for rel in touched):
            from api.services import design_refs

            have = dict(writes)     # rendered from the looks that are left
            writes += [(rel, b"") for rel in design_refs.sync_techniques(a) if rel not in have]
        _invalidate(a)
        trig = f"{TRIGGER}/undo"
        lines = [f"{rel}: {'removed' if data is None else 'restored' if now.get(rel) is None else 'updated'} "
                 f"(trigger: {trig})" for rel, data in writes]
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        git_service.commit_touched_sync(
            a, _message(f"{SUBJECT_UNDO} {stamp}", [*lines, "", *(f"{UNDOES}{sha}" for sha, _ in named)],
                        j["mergeId"]), [rel for rel, _ in writes])
    j["undone"] = [sha for sha, _ in named]
    j["undoneInOne"] = True
    _save(Path(j["folder"]), j)
    return True


def _undo_commits(a: Path, j: dict, f: Path, *, reason: str) -> None:
    from api.services import git_service, page_join

    j["state"] = "aborting" if reason == "aborted" else "undoing"
    _save(f, j)
    # Uncommitted files a crash left mid-step (written, never committed): episodes and pages the merge made.
    _sweep_uncommitted(a, j)
    named = _commits(j)
    known = {sha for sha, _ in named}
    # A commit a crash left unnamed: found by its trailer, taken back too (a join by its subject).
    for sha in reversed(_merge_commits_since(a, j)):
        if sha not in known:
            kind = "join" if page_join.kind_of(page_join._subject(a, sha)) == "merge" else "step"   # noqa: SLF001
            named.append((sha, kind))
    order = {sha: i for i, sha in enumerate(subprocess.run(
        ["git", "-C", str(a), "rev-list", "--reverse", "HEAD"], capture_output=True, text=True, encoding="utf-8").stdout.split())}
    named.sort(key=lambda x: order.get(x[0], -1))
    if _reverse_all(a, j, named):
        named = []
    undone: list[str] = list(j.get("undone") or [])
    for sha, kind in reversed(named):
        if sha in undone or page_join.undone(a, sha):
            continue
        if kind == "join":
            page_join.undo(a, sha, author="user", trigger=f"{TRIGGER}/undo",
                           extra_lines=[f"{MERGE_TRAILER}: {j['mergeId']}"])
        else:
            _reverse(a, sha, j["mergeId"])
        undone.append(sha)
        j["undone"] = undone
        _save(f, j)
    _take_back_stores(a, j)
    ref = f"{MERGED_REF}{j['bankId']}"
    if (a / ".git").exists() and subprocess.run(["git", "-C", str(a), "rev-parse", "--verify", "--quiet", ref],
                                                capture_output=True).returncode == 0:
        git_service.run_git_write_sync(a, "update-ref", "-d", ref)
    j["state"] = "aborted" if reason == "aborted" else "undone"
    j["endedAt"] = time.time()
    _save(f, j)
    _tidy(f)


def _sweep_uncommitted(a: Path, j: dict) -> None:
    """A crash between a step's writes and its commit leaves its files uncommitted: the merge's own (they carry its
    ``merged_from``) are taken away, an episode it updated in place put back as HEAD holds it. The choices step knows
    its own (``bring_in_choices.clear``)."""
    from api.services import bring_in_choices, git_service

    if not (j["steps"].get("choices") or {}).get("done"):
        bring_in_choices.clear(a, j)

    prefix = f"{j['bankId']}/"
    out = subprocess.run(["git", "-C", str(a), "status", "--porcelain", "-z", "--", "episodes", "entities"],
                         capture_output=True)
    for rec in out.stdout.decode("utf-8", "replace").split("\0"):
        if len(rec) < 4:
            continue
        status, rel = rec[:2], rec[3:]
        p = a / rel
        try:
            head = private_store.read_text(p, errors="replace")[:4096] if p.is_file() else ""
        except OSError:
            continue
        if status == "??" and (f"merged_from: {prefix}" in head):
            private_store.unlink(p, missing_ok=True)
        elif status.strip() == "M" and f"merged_update: {prefix}" in head:
            git_service.run_git_write_sync(a, "checkout", "HEAD", "--", rel)
    _invalidate(a)


def undo(a: Path, merge_id: str, *, folder: Path | None = None) -> dict:
    """The whole merge taken back, newest first, by new commits. Refused whole, with nothing written, when a file the
    merge wrote changed since: those pages are named (``changed``), each can be split, then Undo again."""
    a = Path(a)
    f = _folder(merge_id, folder)
    j = journal(merge_id, f)
    if j is None or j.get("state") != "done":
        raise ApplyRefused("not_done", "There is no finished bring-in to undo.")
    shas = [sha for sha, _ in _commits(j)]
    changed = _changed_since(a, j, shas)
    if changed:
        pages = sorted({Path(r).stem for r in changed if r.startswith("entities/")})
        exc = ApplyRefused("changed_since", f"{len(changed)} files the bring-in wrote changed since; nothing was "
                                            "undone." + (" Split those pages, then undo again." if pages else
                                                         " You worked on something it brought in, so it stays."))
        exc.changed = pages   # type: ignore[attr-defined]
        raise exc
    from api.services import write_admission

    _open_window(merge_id, a, j.get("name") or "")
    _MINE.active = True
    try:
        if not write_admission.wait_for_writers(a, give_up_after=WRITERS_MAX_S):
            raise ApplyRefused("writers_busy", "A change was still being saved; nothing was undone. Try again in a "
                                               "moment.")
        _undo_commits(a, j, f, reason="undone")
    finally:
        _MINE.active = False
        _close_window()
    return j


def resume_at_start() -> str | None:
    """The backend's first step: a window left open by a crash is finished, or else taken back, before the doors open.
    Returns what it did."""
    state = window()
    if state is None:
        return None
    merge_id = state.get("mergeId")
    bank = Path(str(state.get("bank") or ""))
    j = journal(merge_id) if merge_id else None
    try:
        if j is None:
            _close_window()
            return "cleared"
        if j.get("state") in ("aborting", "undoing"):
            _open_window(merge_id, bank, j.get("name") or "", CLOSED)
            _MINE.active = True
            try:
                _undo_commits(bank, j, Path(j["folder"]), reason="aborted" if j["state"] == "aborting" else "undone")
            finally:
                _MINE.active = False
            _close_window()
            return "taken_back"
        if j.get("state") == "applying":
            apply(bank, merge_id, folder=Path(j["folder"]))
            return "finished"
        _close_window()
        _tidy(Path(j["folder"]))
        return "cleared"
    except Exception as exc:  # noqa: BLE001 - apply took back what it could; the window stays closed if it could not
        logger.warning(f"bring_in: the bring-in cut short could not be finished at start ({type(exc).__name__})")
        return "failed"


def tree_hash(path: Path) -> str:
    """A hash of every tracked file's bytes at HEAD plus the working tree's state (the acceptance tests' measure)."""
    out = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD^{tree}"], capture_output=True, text=True, encoding="utf-8")
    dirty = subprocess.run(["git", "-C", str(path), "status", "--porcelain"], capture_output=True, text=True, encoding="utf-8")
    return hashlib.sha256((out.stdout.strip() + "\n" + dirty.stdout).encode()).hexdigest()

"""Per-bank cache of parsed markdown frontmatter, keyed by (mtime_ns, size).

`/status`, `/origins` and the Sleep queue used to re-parse every episode and
entity file on every call (2–3k YAML parses, ~1–3 s). One ``os.scandir`` per
directory (~5 ms) now decides what changed; only changed files are re-parsed,
bodies are read lazily. The cache is process-local and disposable.
"""
from __future__ import annotations

import contextvars
import hashlib
import contextlib
import itertools
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from loguru import logger

from api.services import header_snapshot, markdown_parser, private_store
from api.services.fresh_flight import FreshFlight

parse_count = 0
_lock = threading.Lock()
# (bank path, subdir) -> {filename: IndexedFile}
_cache: dict[tuple[str, str], dict[str, "IndexedFile"]] = {}


#: A folder with more files than this to parse takes its per-folder guard first (see `_files`).
_PARSE_GUARD_MIN = 32
_PARSE_GUARDS: dict[tuple[str, str], threading.Lock] = {}


def _parse_guard(key: tuple[str, str]) -> threading.Lock:
    with _lock:
        return _PARSE_GUARDS.setdefault(key, threading.Lock())


@dataclass(slots=True)
class IndexedFile:
    """One file's cached header. ``frontmatter`` never holds an episode's ``turns`` sidecar (2026-10-16 perf: it was
    ~90 % of the cache and of a cold scan's parse time) nor an entity page's ``section_provenance`` (2026-12-09, Neon:
    ~35% of a page header); ``has_turns`` says the file has a sidecar, and :func:`with_turns` reads it for the few
    readers that place a span in its turn, :meth:`frontmatter_with_provenance` the block for a reader of one page's
    prose. Slotted, with no per-entry ``__dict__``: a bank holds tens of thousands."""
    path: Path
    mtime_ns: int
    size: int
    frontmatter: dict = field(default_factory=dict)
    has_turns: bool = False
    _stem: str = field(default="", init=False, repr=False, compare=False)

    @property
    def stem(self) -> str:
        # Kept: a read model keys every page and episode by it, per request (`Path.stem` is ~1 µs; 13k a request).
        s = self._stem
        if not s:
            s = self.path.stem
            self._stem = s
        return s

    def body(self) -> str:
        """The file's body as ``markdown_parser.parse`` returns it (a page's ledger folded in). The frontmatter this
        entry holds is the file's own while its ``(mtime, size)`` is unchanged, so its YAML is not parsed a second
        time (2026-10-16 perf: a cold ``GET /graph`` parsed every page's frontmatter twice, ~0.9 s of 4.6 s at 4,701
        pages); a file that moved since it was listed is parsed whole, as before."""
        try:
            content = private_store.read_text(self.path)
            st = os.stat(self.path)
        except OSError:
            return markdown_parser.parse(self.path).body
        if (st.st_mtime_ns, st.st_size) != (self.mtime_ns, self.size):
            return markdown_parser.parse(self.path).body
        return markdown_parser.body_of(self.path, content, self.frontmatter)

    def frontmatter_with_provenance(self) -> dict:
        """``frontmatter`` with the page's ``section_provenance``, which the cached header leaves out: read from the
        file when it has one (a copy; the cached header stays lean), else ``frontmatter`` itself."""
        try:
            content = private_store.read_text(self.path)
        except OSError:
            content = ""
        split = markdown_parser.split_frontmatter(content)
        return markdown_parser.with_provenance(self.frontmatter, split[0] if split else "")


#: (bank, subdir) -> the cache's generation: a number from one process-wide counter, taken anew whenever the folder's
#: cached headers change (a file parsed, dropped, or the bank invalidated), so a value derived from one generation's
#: entries (:func:`derived`) is exact while the generation holds. Never reused, so a cleared cache never matches.
_GEN: dict[tuple[str, str], int] = {}
_GEN_COUNTER = itertools.count(1)
#: (bank, subdir) -> (the listing last reconciled with the cache, the generation that left). A listing is never mutated
#: once made, so the same object again (a `shared_scans` memo, the SSE tick's seeded walk) at the same generation needs
#: no second comparison of ~9k stamps (source page speed, 2026-10-29).
_LISTED: dict[tuple[str, str], tuple[dict, int]] = {}
#: (bank, subdir) -> (generation, the cached entries sorted by name): one sort per change, not per call.
_SORTED: dict[tuple[str, str], tuple[int, list]] = {}
#: (bank, subdir, name) -> (generation, value) for :func:`derived`.
_DERIVED: dict[tuple[str, str, str], tuple[int, object]] = {}


def _bump(key: tuple[str, str]) -> None:
    """The folder's cached headers changed: a new generation. Called under ``_lock``."""
    _GEN[key] = next(_GEN_COUNTER)


def invalidate(memory_path: Path | None = None, subdirs: tuple[str, ...] | None = None) -> None:
    """Forget the cached headers of a bank (every bank with ``None``). ``subdirs`` forgets only those folders: a writer
    that touched only ``inbox/`` (a Sleep settle that retires a question) leaves the ~20,000 page and conversation headers
    cached, so the next reader does not parse them all again (G113, 2026-12-07: one full re-parse per settled question)."""
    with _lock:
        if memory_path is None:
            _cache.clear()
            for key in list(_GEN):
                _bump(key)
        else:
            def mine(k: tuple[str, str]) -> bool:
                return k[0] == str(memory_path) and (subdirs is None or k[1] in subdirs)

            for key in [k for k in _cache if mine(k)]:
                _cache.pop(key, None)
            for key in [k for k in _GEN if mine(k)]:
                _bump(key)


def forget(memory_path: Path, rels) -> None:
    """Forget only these files' cached headers (``"<subdir>/<name>"``, memory-relative) and move their folders to a new
    generation: a writer that knows exactly what it wrote (a join) leaves the rest of an owner-scale folder cached, so
    the next reader parses those files only, not the ~16,000 others (G132: 0.4 s of every join of a bring-in)."""
    by_dir: dict[str, set[str]] = {}
    for rel in rels or ():
        sub, _, name = str(rel).partition("/")
        if name and "/" not in name:
            by_dir.setdefault(sub, set()).add(name)
        else:
            by_dir.setdefault(sub, set())
    with _lock:
        for sub, names in by_dir.items():
            key = (str(memory_path), sub)
            known = _cache.get(key)
            if known is not None:
                if names:
                    for name in names:
                        known.pop(name, None)
                else:
                    _cache.pop(key, None)
            if key in _GEN:
                _bump(key)


#: Audit A10 — a per-tick memo of `_scan`, set only by `shared_scans()`. A ContextVar, not a thread-local: the SSE
#: ticker's version walk and its debt walk run in two `asyncio.to_thread` calls, which copy the caller's context, so
#: both see the same dict and `episodes/` is listed once per tick. Unset everywhere else: every other caller stays exact.
_SCAN_MEMO: contextvars.ContextVar[dict | None] = contextvars.ContextVar("bank_index_scan_memo", default=None)


@contextmanager
def shared_scans(seed: dict | None = None):
    """Within this block, each directory is listed and stat'ed once (audit A10). Yields the memo (directory ->
    listing), so a caller can keep what one block listed.

    ``seed``: listings to answer from without a ``scandir`` — only for a caller that KNOWS those directories have not
    changed since they were listed (the SSE tick, between file-change events: ``sync_ticker``). Ignored inside an
    outer block, which keeps its own memo."""
    outer = _SCAN_MEMO.get()
    token = _SCAN_MEMO.set(dict(seed or {})) if outer is None else None
    try:
        yield _SCAN_MEMO.get()
    finally:
        if token is not None:
            _SCAN_MEMO.reset(token)


def _scan(directory: Path) -> dict[str, tuple[int, int]]:
    memo = _SCAN_MEMO.get()
    if memo is not None:
        key = str(directory)
        if key not in memo:
            memo[key] = _scan_shared(directory)
        return memo[key]
    return _scan_shared(directory)


#: Speed 2026-12-04: one walk of a folder at a time, shared by every caller that arrived before it started
#: (`fresh_flight`). Twenty requests at once used to walk the same 11,000 files twenty times side by side.
_SCANS: FreshFlight = FreshFlight()


#: True while a read request runs (``local_writes.CountWrites`` sets it for GET, HEAD and OPTIONS): a folder the bank's
#: watcher has seen no change in since a walk of it answers from that walk (:func:`_scan_shared`).
READS_MAY_REUSE: contextvars.ContextVar[bool] = contextvars.ContextVar("cicada_reads_may_reuse", default=False)
#: directory -> (its last listing, the watcher's token when that walk began, when it began). For read requests only.
_WATCHED: dict[str, tuple[dict, tuple, float]] = {}


def _watched_token(directory: Path) -> tuple | None:
    """``(watcher generation, its change count, this process's write count)`` while a healthy watcher covers
    ``directory`` and no Sleep run is under way; ``None`` otherwise (then every read walks, as before)."""
    from api.services import bank_watch, local_writes
    from api.services.sleep_cycle import get_sleep_state

    watch = bank_watch.covering(directory)
    if watch is None or getattr(get_sleep_state(), "status", "idle") == "running":
        return None
    return watch.generation, watch.seq, local_writes.current()


def _scan_shared(directory: Path) -> dict[str, tuple[int, int]]:
    """The folder's listing from a walk that started after the caller asked: as exact as walking it alone (the
    caller's own write is in it), but concurrent callers share one walk. A walk that finds the same files as the one
    before hands back that listing object, so everything keyed on a listing's identity (its fingerprint, the parse
    cache's reconciliation) answers without hashing or comparing ~10,000 stamps again.

    A read request (:data:`READS_MAY_REUSE`) answers from the last walk instead while the bank's watcher has reported
    no change since that walk began, this process wrote nothing since (``local_writes``) and the walk is younger than
    ``bank_watch.FALLBACK_S`` (event_loop, 2026-12-06): the app's polls stat-walked 12,000 conversations and 6,600 pages
    several times a second, under the interpreter lock, for folders that had not moved, and the event loop starved.
    The rule is the stream tick's (``sync_ticker.reusable_listings``): a change another process made reaches the
    watcher within its debounce, and until then a read sees the folder as the walk did."""
    key = str(directory)
    token = _watched_token(directory) if READS_MAY_REUSE.get() else None
    if token is not None:
        from api.services import bank_watch

        hit = _WATCHED.get(key)
        if hit is not None and hit[1] == token and time.monotonic() - hit[2] < bank_watch.FALLBACK_S:
            return hit[0]
    began = time.monotonic()

    def walk() -> dict[str, tuple[int, int]]:
        return _same_as_before(key, _scan_uncached(directory))

    listing = _SCANS.run(key, walk)[0]
    if token is not None:
        with _lock:
            _WATCHED[key] = (listing, token, began)
    return listing


def _same_as_before(key: str, listing: dict[str, tuple[int, int]]) -> dict[str, tuple[int, int]]:
    """``listing``, or the previous walk's listing when nothing (pages nor ledgers) moved between the two."""
    with _lock:
        seen = _LEDGERS.get(key) or []
        if len(seen) >= 2 and seen[-1][0] is listing:
            before, before_ledgers = seen[-2]
            if before == listing and before_ledgers == seen[-1][1]:
                seen.pop()
                return before
    return listing


def _scan_uncached(directory: Path) -> dict[str, tuple[int, int]]:
    """One listing of the folder, in bulk where the system can (``folder_list``: a ``stat`` a file waits for the
    interpreter lock once a file, 22.8 s for 16,280 files beside one busy thread)."""
    out: dict[str, tuple[int, int]] = {}
    ledgers: dict[str, tuple[int, int]] = {}
    try:
        for name, stamp in private_store.listing(directory, (".md", *LEDGER_SUFFIXES)).items():
            (out if name.endswith(".md") else ledgers)[name] = stamp
    except OSError:
        # Missing, a plain file, unreadable: an empty listing, never a raise into
        # /sync/version or an ETag (the old max-mtime stamp's contract).
        pass
    with _lock:
        seen = _LEDGERS.setdefault(str(directory), [])
        seen.append((out, ledgers))
        del seen[:-_LEDGERS_KEPT]
    return out


#: ``page_ledgers.SUFFIXES``: a page's claims past 64k characters and its older facts, beside it.
LEDGER_SUFFIXES = (".claims.jsonl", ".facts.jsonl")
#: directory -> the last few (listing, {ledger file: (mtime_ns, size)}) the scan saw together. The same scan stats both,
#: so a listing shared under :func:`shared_scans` — or seeded from the SSE tick's walk — has its ledgers for free.
_LEDGERS: dict[str, list[tuple[dict, dict[str, tuple[int, int]]]]] = {}
_LEDGERS_KEPT = 4


def ledger_fingerprint(directory: Path) -> str:
    """The folder's page ledgers as a change stamp (``""`` for none), seen by the same scan as its pages.

    A page write moves the page first and shrinks its ledger just after (``markdown_parser.write``: lines the ledger
    loses go after the page, so a crash never loses a claim). A read between the two folds a line the page now holds,
    and a cache keyed on the page's stamp alone would keep that read (review of #518). A key that holds this stamp
    moves when the ledger does."""
    listing = _scan(Path(directory))
    with _lock:
        ledgers = next((led for seen, led in _LEDGERS.get(str(directory), ()) if seen is listing), None)
    if ledgers is None:
        _scan_uncached(Path(directory))   # a listing too old to have its ledgers kept: read them now
        with _lock:
            ledgers = (_LEDGERS.get(str(directory)) or [({}, {})])[-1][1]
    return fingerprint((n, m, size) for n, (m, size) in ledgers.items()) if ledgers else ""


def shared_files(memory_path: Path, subdir: str) -> tuple[list[IndexedFile], int]:
    """:func:`files`' entries as the cache holds them (the SAME list object, generation after generation, while nothing
    in the folder moved: never change it) and their generation. For a caller that keeps a result computed over the
    folder and asks "is it still the folder I computed it from?" with an ``is`` and an ``==``."""
    return _files(memory_path, subdir)


#: (file, its stamp) already said in the log. A malformed file is never cached, so every read parses it again; the log
#: hears of it once per version.
_MALFORMED_SAID: set[tuple] = set()


def _say_malformed(path: Path, stamp: tuple[int, int], exc: Exception) -> None:
    said = (str(path), *stamp)
    if said not in _MALFORMED_SAID:
        _MALFORMED_SAID.add(said)
        logger.warning(f"bank_index: skipping malformed {path}: {exc}")


def files(memory_path: Path, subdir: str) -> list[IndexedFile]:
    """Return the cached, up-to-date ``IndexedFile`` list for ``subdir``.

    Parsing happens outside ``_lock`` so a cold scan (or a Sleep cycle's mass
    rewrite) doesn't serialise every other caller behind it — only the cheap
    bookkeeping (deciding what changed, storing results) holds the lock.
    Concurrent callers may both parse the same changed file; that's a wasted
    parse, never torn state, since each caller only stores what it itself
    parsed and only if the file hasn't moved again since.
    """
    return list(_files(memory_path, subdir)[0])


def generation(memory_path: Path, subdir: str) -> int:
    """A number that moves whenever a file of ``subdir`` does, for a caller that keeps something folded from its
    headers. Read it before :func:`files`: a change in between then only folds once more."""
    return _files(memory_path, subdir)[1]


def _files(memory_path: Path, subdir: str) -> tuple[list[IndexedFile], int]:
    """:func:`files`' entries (a shared list: callers copy it) and the generation they belong to, read together."""
    global parse_count
    directory = Path(memory_path) / subdir
    key = (str(memory_path), subdir)
    current = _scan(directory)

    to_parse: list[tuple[str, int, int]] = []
    with _lock:
        if key not in _GEN:
            _bump(key)
        listed = _LISTED.get(key)
        if listed is not None and listed[0] is current and listed[1] == _GEN[key]:
            # The same listing, reconciled at this generation: nothing to compare (2026-10-29).
            return _SORTED[key][1], listed[1]
        known = _cache.setdefault(key, {})
        gone = [n for n in known if n not in current]
        for name in gone:
            known.pop(name)
        if gone:
            _bump(key)
        # What this call answers with, by name: the cache is shared, and another caller may forget it (or some of it)
        # while the parses below run, so the answer is never read back from the cache alone (2026-12-22: 156 of 4,262
        # saves missing from one listing).
        mine_held: dict[str, IndexedFile] = {}
        for name, (mtime_ns, size) in current.items():
            hit = known.get(name)
            if hit is not None and hit.mtime_ns == mtime_ns and hit.size == size:
                mine_held[name] = hit
                continue
            to_parse.append((name, mtime_ns, size))
        # `exact`: the cache will match this listing exactly once the parses below are stored — false when one is not
        # stored, or another caller changed the cache meanwhile (the generation moved under us).
        exact, mine = True, _GEN[key]

    # Speed 2026-11-06: a cold folder is parsed by one caller at a time. The launch warm-ups (search, the sensitive
    # hold, the question order) and the app's first requests all list the same folders at once, and each parsed every
    # file itself: 22 s to the first `/status` and 45 s to `/graph` on a 9,000-page memory, ~10 s of work alone.
    # The ones that wait find the cache filled and parse nothing.
    guard = _parse_guard(key) if len(to_parse) > _PARSE_GUARD_MIN else contextlib.nullcontext()
    cold = len(to_parse) > _PARSE_GUARD_MIN
    with guard:
        if len(to_parse) > _PARSE_GUARD_MIN:
            with _lock:
                known = _cache.get(key, {})
                left = []
                for t in to_parse:
                    if (h := known.get(t[0])) is not None and h.mtime_ns == t[1] and h.size == t[2]:
                        mine_held[t[0]] = h
                    else:
                        left.append(t)
                to_parse = left
        for name, mtime_ns, size in to_parse:
            path = directory / name
            try:
                # Speed 2026-12-04: a header the last run parsed at this very stamp is not parsed again
                # (`header_snapshot`; a restart re-parsed ~21,000 headers, 17 s, on the owner's memory).
                kept = header_snapshot.take(memory_path, subdir, name, mtime_ns, size) if cold else None
                fm, has_turns = kept if kept is not None else markdown_parser.header(path, lean=True)
            except Exception as exc:  # malformed file: skip, never crash a caller
                _say_malformed(path, (mtime_ns, size), exc)
                with _lock:
                    exact = False
                    stale = _cache.get(key)
                    if stale is not None and stale.pop(name, None) is not None:
                        _bump(key)
                continue
            with _lock:
                store = _cache.setdefault(key, {})
                # The file may have changed again since we scanned/parsed it — in
                # that case leave the cache alone (stale or absent) and let the
                # next call pick up the newer copy rather than storing data that
                # no longer matches what's on disk.
                try:
                    st = os.stat(path)
                    stamp_now = (st.st_mtime_ns, st.st_size)
                except FileNotFoundError:
                    stamp_now = None
                entry = IndexedFile(path=path, mtime_ns=mtime_ns, size=size, frontmatter=fm, has_turns=has_turns)
                if stamp_now is not None:
                    mine_held[name] = entry   # rewritten since: still a file of this folder, read again next time
                if stamp_now == (mtime_ns, size):
                    parse_count += 1
                    store[name] = entry
                    exact = exact and _GEN[key] == mine
                    _bump(key)
                    mine = _GEN[key]
                else:
                    exact = False

    with _lock:
        gen = _GEN[key]
        known = _cache.get(key, {})
        if any(name not in known for name in mine_held):
            # The cache lost files this call holds: the whole answer, kept nowhere, and the next call parses what is missing.
            whole = {**mine_held, **known}
            return [whole[n] for n in sorted(whole)], gen
        held = _SORTED.get(key)
        if held is not None and held[0] == gen:
            entries = held[1]   # every change to the cache moves the generation: still its entries, sorted
        else:
            known = _cache.setdefault(key, {})
            entries = [known[n] for n in sorted(known)]
            _SORTED[key] = (gen, entries)
        # Remembered only when the cache now matches this listing exactly, so the same listing again skips the
        # comparison; a file that moved while it was parsed, or a change another caller made, is compared next time.
        if exact and gen == mine:
            _LISTED[key] = (current, gen)
        return entries, gen


def snapshot(memory_path: Path) -> tuple[tuple, dict[str, dict[str, tuple]]]:
    """For ``header_snapshot``: the bank's folder generations and ``{subdir: {name: (mtime_ns, size, frontmatter,
    has_turns)}}``. The frontmatter dicts are the cache's own (shared, never mutated by a reader)."""
    bank = str(memory_path)
    with _lock:
        keys = sorted(k for k in _cache if k[0] == bank)
        gens = tuple((k[1], _GEN.get(k)) for k in keys)
        entries = {k[1]: {n: (f.mtime_ns, f.size, f.frontmatter, f.has_turns) for n, f in _cache[k].items()}
                   for k in keys}
    return gens, entries


def banks() -> list[str]:
    """Every bank this process has cached headers for."""
    with _lock:
        return sorted({k[0] for k in _cache})


def derived(memory_path: Path, subdir: str, name: str, build):
    """``build(entries)`` over :func:`files`' entries for ``subdir``, kept until that folder's cached headers change —
    a per-folder index a read model would otherwise rebuild per request (e.g. ``channel_items``' episodes by origin:
    one source's list in time proportional to its items, 2026-10-29). ``build`` gets the entries (shared: never
    mutate them) and returns a value its callers treat as read-only. ``name`` keys it; process-local and disposable."""
    entries, gen = _files(memory_path, subdir)
    slot = (str(memory_path), subdir, name)
    with _lock:
        hit = _DERIVED.get(slot)
    if hit is not None and hit[0] == gen:
        return hit[1]
    value = build(entries)
    with _lock:
        _DERIVED[slot] = (gen, value)
    return value


def derived_over(memory_path: Path, subdirs: tuple[str, ...], name: str, build):
    """:func:`derived` over several folders: ``build(*entries)`` (one list per folder, in order), kept until any of
    those folders' cached headers change. For a read model that joins pages with episodes."""
    parts = [_files(memory_path, d) for d in subdirs]
    gens = tuple(gen for _entries, gen in parts)
    slot = (str(memory_path), "+".join(subdirs), name)
    with _lock:
        hit = _DERIVED.get(slot)
    if hit is not None and hit[0] == gens:
        return hit[1]
    value = build(*[entries for entries, _gen in parts])
    with _lock:
        _DERIVED[slot] = (gens, value)
    return value


def stamps(memory_path: Path, subdir: str, *, fresh: bool = False) -> dict[str, tuple[int, int]]:
    """``{filename: (mtime_ns, size)}`` for ``subdir``'s ``*.md`` files: one scandir, no parse.

    What a caller that needs to know *which* files exist and whether they moved — a freshness check, a
    name lookup — reads instead of :func:`files`, which parses every file it has not cached (the whole
    directory in a fresh process: ~2.4 s for ~5,900 files). ``fresh`` lists the directory now, ignoring
    a :func:`shared_scans` memo: a caller that compares the listing with state read LATER than the memo
    (the FTS index's stamps) must never hold a listing older than that state."""
    directory = Path(memory_path) / subdir
    # `fresh` is still shared: a walk that started after this call is at least as new as anything read before it.
    return dict(_scan_shared(directory) if fresh else _scan(directory))


def listing(memory_path: Path, subdir: str) -> dict[str, tuple[int, int]]:
    """:func:`stamps` without the copy: the listing itself (the one a :func:`shared_scans` block memoises, the SSE tick's
    when seeded). A listing is never mutated once made, so a caller may keep it and compare it by identity; it must never
    change it."""
    return _scan(Path(memory_path) / subdir)


def file(memory_path: Path, subdir: str, name: str) -> IndexedFile | None:
    """One file's cached entry, parsing only that file when its ``(mtime, size)`` moved or it was never
    read. ``name`` is the on-disk filename (``<stem>.md``); a missing or malformed file is ``None``.

    Shares :func:`files`' cache, so a long-lived process that has listed the directory answers from it,
    and a fresh one parses the one page a read needs instead of all of them. It reads the header exactly as
    :func:`files` does (``markdown_parser.header``): never a page's claims ledger, never the fold's read mark —
    :meth:`IndexedFile.body` folds the ledger only when a caller asks for the body."""
    global parse_count
    directory = Path(memory_path) / subdir
    path = directory / name
    try:
        st = os.stat(path)
    except OSError:
        return None
    stamp = (st.st_mtime_ns, st.st_size)
    key = (str(memory_path), subdir)
    with _lock:
        hit = _cache.get(key, {}).get(name)
        if hit is not None and (hit.mtime_ns, hit.size) == stamp:
            return hit
    try:
        fm, has_turns = markdown_parser.header(path, lean=True)   # the cache never holds the sidecar (`IndexedFile`)
    except Exception as exc:  # malformed file: skip, never crash a caller
        _say_malformed(path, stamp, exc)
        return None
    entry = IndexedFile(path=path, mtime_ns=stamp[0], size=stamp[1], frontmatter=fm, has_turns=has_turns)
    with _lock:
        try:
            st = os.stat(path)
            stamp_now = (st.st_mtime_ns, st.st_size)
        except FileNotFoundError:
            stamp_now = None
        if stamp_now == stamp:
            # A partial directory cache is safe: `files()` parses whatever it lacks, and `is_warm`
            # compares the whole listing, so one entry never reads as "the directory is warm".
            parse_count += 1
            _cache.setdefault(key, {})[name] = entry
            _bump(key)
    return entry


def with_turns(entry: IndexedFile | None) -> dict:
    """``entry``'s frontmatter WITH its ``turns`` sidecar — what ``evidence.turn_stamps`` and ``agent_turns.stamps``
    read — parsed from the file (a small memo keyed on its stamp, so a request placing many spans in one episode
    parses it once). The cached header itself when the file has no sidecar; ``{}`` for no entry."""
    if entry is None:
        return {}
    if not entry.has_turns:
        return entry.frontmatter
    key = str(entry.path)
    hit = _TURNS.get(key)
    if hit is not None and hit[0] == (entry.mtime_ns, entry.size):
        return {**entry.frontmatter, "turns": hit[1]}
    try:
        full = markdown_parser.parse(entry.path, ledger=False).frontmatter
    except Exception:  # noqa: BLE001 — gone or unreadable since it was listed: no sidecar, as for a malformed one
        return entry.frontmatter
    turns = full.get("turns") if isinstance(full, dict) else None
    with _lock:
        while len(_TURNS) >= _TURNS_MAX:
            _TURNS.pop(next(iter(_TURNS)))
        _TURNS[key] = ((entry.mtime_ns, entry.size), turns)
    return {**entry.frontmatter, "turns": turns}


#: path -> ((mtime_ns, size), turns) for :func:`with_turns`, bounded.
_TURNS: dict[str, tuple[tuple[int, int], object]] = {}
_TURNS_MAX = 64


def dir_stamp(memory_path: Path, subdir: str) -> tuple[int, int]:
    """(file count, max mtime_ns) — a cheap change stamp, no parsing. Worked out once per listing: a caller that asks
    per page inside one :func:`shared_scans` block pays for one walk and one pass over it, not one of each per page."""
    directory = Path(memory_path) / subdir
    current = _scan(directory)
    hit = _DIR_STAMPS.get(str(directory))
    if hit is not None and hit[0] is current:
        return hit[1]
    stamp = (len(current), max((m for m, _ in current.values()), default=0))
    _DIR_STAMPS[str(directory)] = (current, stamp)
    return stamp


#: directory -> (the listing last stamped, its stamp), as :data:`_FINGERPRINTS`: a listing is never mutated once made.
_DIR_STAMPS: dict[str, tuple[dict, tuple[int, int]]] = {}


def fingerprint(entries) -> str:
    """``<count>.<hash>`` over ``(name, mtime_ns, size)`` rows — moves when any
    row is added, removed, renamed, resized or re-stamped. No ``:`` in it, so a
    component that appends ``:<extra>`` stays parseable."""
    h = hashlib.blake2b(digest_size=8)
    n = 0
    for name, mtime_ns, size in sorted(entries):
        h.update(f"{name}\0{mtime_ns}\0{size}\n".encode("utf-8", errors="surrogatepass"))
        n += 1
    return f"{n}.{h.hexdigest()}"


def dir_fingerprint(directory: Path) -> str:
    """A directory's ``*.md`` files as a change stamp (audit 2026-10-05 P2-9).

    "The newest mtime" missed an edit whenever any other file was dated later
    — a future-dated file, a clock that stepped back — so a version or an ETag
    built on it never moved. This fingerprints every file's name, size and
    nanosecond mtime instead, from the same scan everything else uses (one per
    directory per SSE tick under :func:`shared_scans`, audit A10). No parse."""
    current = _scan(Path(directory))
    key = str(directory)
    hit = _FINGERPRINTS.get(key)
    if hit is not None and hit[0] is current:   # the same listing object (a memo's): the same fingerprint
        return hit[1]
    stamp = fingerprint((name, m, size) for name, (m, size) in current.items())
    _FINGERPRINTS[key] = (current, stamp)
    return stamp


#: directory -> (the listing last fingerprinted, its fingerprint). A listing is never mutated once made, so the same
#: object — what a `shared_scans` memo seeded across SSE ticks hands back — needs no second hash (2026-10-16 perf).
_FINGERPRINTS: dict[str, tuple[dict, str]] = {}


def is_warm(memory_path: Path, subdir: str) -> bool:
    """True when :func:`files` would answer from the cache without parsing a
    file: the subdir is cached and every file's (mtime, size) still matches its
    entry. One directory scan, no parse — the recall hook asks it so a cold
    cache never blows the hook's budget."""
    directory = Path(memory_path) / subdir
    with _lock:
        known = _cache.get((str(memory_path), subdir))
        if known is None:
            return False
        held = {n: (f.mtime_ns, f.size) for n, f in known.items()}
    return _scan(directory) == held

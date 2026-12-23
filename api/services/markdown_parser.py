import contextvars
import datetime
import os
import pickle
import re
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import yaml

from api.services import private_store

# The fences `write` emits: `---` alone on the first line, then `---` alone on a
# later line. L final review (finding 2): the old `content.split("---", 2)` cut
# at the first two `---` ANYWHERE, so a frontmatter value holding one — a folder
# file's relpath or H2 heading, a meeting title, a chat title — split mid-scalar
# and raised a YAML ScannerError. `bank_index` then skipped the episode as
# malformed, the stager never saw it, and every later edit minted another
# unreadable copy. Anchored to whole lines, the split is exact for every writer.
# The frontmatter group is optional so an empty block (`---\n---`) still parses.
_FENCED = re.compile(r"---[ \t]*\r?\n(?:(.*?)\r?\n)?---[ \t]*(?:\r?\n|$)(.*)", re.S)


# libyaml's C parser when PyYAML was built with it, else the pure-Python one.
# Both are the SAFE loader (same SafeConstructor, same output as safe_load);
# only the scanner differs. Why it matters: G118 slice 2 (R-PB4) writes a
# per-message `turns: [{offset, ts, speaker}]` list into imported episodes'
# frontmatter, and a 20-entry list costs ~1.35 ms per parse in pure Python vs
# ~0.15 ms without it. Every full episode scan pays that — measured on 2,000
# imported episodes, `sleep_cycle.list_all_episodes` went 0.41 s -> 2.88 s and
# `transcript_capture._find_session_episode` 0.38 s -> 2.99 s, against the Stop
# hook's 3 s timeout. With CSafeLoader the same scan is ~0.42 s (final review).
# `write` keeps `yaml.dump`: a different emitter would reformat pages already
# in a bank's git history, and writes are not on a scan path.
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_yaml(text: str):
    """``yaml.safe_load`` on the libyaml scanner when PyYAML has it — same constructor, same output, raises the same
    ``YAMLError``. For a bank file read whole on a hot path: `graph_edges.yaml` grows with the claims (3.7 MB, 35k
    edges on a 2,000-page synthetic bank) and costs ~3.8 s in pure Python against ~0.9 s here."""
    return yaml.load(text, Loader=_SAFE_LOADER)  # noqa: S506 — a SAFE loader


#: path -> ((st_ino, st_mtime_ns, st_size), pickled data): what :func:`load_yaml_file` parsed or :func:`write_yaml`
#: wrote, held as one pickle (a few MB for a 36k-edge ``graph_edges.yaml``, against ~30 MB of live objects).
_yaml_files: dict[str, tuple[tuple[int, int, int], bytes]] = {}
_yaml_files_lock = threading.Lock()


def _file_stamp(path: Path) -> tuple[int, int, int]:
    st = os.stat(path)
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def load_yaml_file(filepath: Path):
    """:func:`load_yaml` of a whole YAML file, parsed once per change of the file (2026-10-16 perf). One Sleep batch
    reads ``graph_edges.yaml`` (~5 MB, 36k edges at owner scale: ~1.1 s a parse) about five times, each read but the
    first straight after another step's :func:`write_yaml` — which leaves what it wrote here, so the next read is a
    copy, not a parse. Every caller gets its own copy (a pickle round trip, ~30 ms for that file), so a caller that
    edits what it read never edits what the next one sees. Keyed on the file's inode, mtime and size: any write — a
    replace, an in-place rewrite, a ``git checkout`` — is parsed afresh. Raises what reading and parsing raise."""
    path = Path(filepath)
    stamp = _file_stamp(path)
    with _yaml_files_lock:
        hit = _yaml_files.get(str(path))
    if hit is not None and hit[0] == stamp:
        return pickle.loads(hit[1])
    text = path.read_text(encoding="utf-8")
    data = load_yaml(text)
    try:
        if _file_stamp(path) == stamp:   # unchanged while it was read: the parse is this stamp's
            with _yaml_files_lock:
                _yaml_files[str(path)] = (stamp, pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL))
    except (OSError, pickle.PicklingError):
        pass
    return data


_SAFE_DUMPER = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


def write_yaml(filepath: Path, data) -> None:
    """Write a whole YAML file atomically: a temp file beside it, fsynced, then ``os.replace``d over it (the page
    rule, :func:`write`). For ``graph_edges.yaml`` (~4 MB on a real bank, four writers): ``write_text`` truncated
    first, so a write cut short left a torn file — unreadable, or worse, one that parses as a shorter file and loses
    its tail edges. A reader now sees the old file or the new one. Dumped by the libyaml safe dumper when PyYAML has
    it: for plain rows the same text ``yaml.dump`` writes, except that a character outside the Basic Multilingual Plane
    (an emoji) is written escaped (``"\U0001F389"``) — the first write after the change rewrites such a line once.
    The safe dumper refuses a value that is not a plain YAML type rather than writing a ``!!python/`` tag the safe
    loader could not read back."""
    path = Path(filepath)
    text = _dump_reusing_rows(path, data) or _dump(data)
    with _yaml_files_lock:
        _yaml_files.pop(str(path), None)
        _yaml_written.pop(str(path), None)
    stamp = _replace(path, text.encode("utf-8"))
    # What was written is what a parse of it returns (the safe dumper writes only plain YAML types, and quotes a
    # string that would read back as another type), so the next :func:`load_yaml_file` is a copy, not a parse. The
    # stamp is the written file's own (taken before its rename), never a later writer's.
    try:
        snapshot = pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL)
    except pickle.PicklingError:
        return
    with _yaml_files_lock:
        _yaml_files[str(path)] = (stamp, snapshot)
        _yaml_written[str(path)] = stamp


def _dump(data) -> str:
    return yaml.dump(data, Dumper=_SAFE_DUMPER, default_flow_style=False, sort_keys=False, allow_unicode=True)


#: Fewer rows than this are dumped whole.
_REUSE_ROWS_MIN = 500


def _dump_reusing_rows(path: Path, data) -> str | None:
    """``_dump(data)``, byte for byte, for a file that is one list of flat rows (``graph_edges.yaml``), taking each row
    the file already holds from the file's own text and dumping only the others (speed win 1, 2026-12-22: Sleep wrote
    82,800 rows two or three times a batch for a handful of new ones). ``None``: dump it whole — another shape, or a
    file this process did not write last, whose text may be another dumper's."""
    if not (isinstance(data, dict) and len(data) == 1):
        return None
    name, rows = next(iter(data.items()))
    if not (isinstance(name, str) and name.isidentifier() and isinstance(rows, list) and len(rows) >= _REUSE_ROWS_MIN):
        return None
    # The same row object twice is written as an anchor and an alias: whole.
    if len({id(r) for r in rows}) != len(rows) or not all(_flat(r) for r in rows):
        return None
    with _yaml_files_lock:
        written, hit = _yaml_written.get(str(path)), _yaml_files.get(str(path))
    try:
        if written is None or hit is None or hit[0] != written or _file_stamp(path) != written:
            return None
        was, text = pickle.loads(hit[1]), path.read_text(encoding="utf-8")
        if _file_stamp(path) != written:
            return None
    except OSError:
        return None
    held = _row_texts(name, was.get(name) if isinstance(was, dict) and len(was) == 1 else None, text)
    if held is None:
        return None
    keys = [_row_key(r) for r in rows]
    new = {key: row for key, row in zip(keys, rows) if key not in held}
    if new:
        made = _row_texts(name, list(new.values()), _dump({name: list(new.values())}))
        if made is None:
            return None
        held.update(made)
    return f"{name}:\n" + "".join([held[key] for key in keys])


def _flat(row) -> bool:
    return type(row) is dict and bool(row) and all(
        type(k) is str and (v is None or type(v) in (str, int, float, bool, datetime.date)) for k, v in row.items())


def _row_key(row: dict) -> tuple:
    """A row's identity as dumped: its keys in order, and each value with its type (``1 == True``, and they dump
    differently)."""
    return tuple([(k, type(v), v) for k, v in row.items()])


def _row_texts(name: str, rows, text: str) -> dict[tuple, str] | None:
    """``{row: its lines}`` of a dump of ``{name: rows}``. A row starts at the only lines with a dash in the first
    column: every other line of it, a wrapped value's included, is indented or empty. ``None`` when the text does not
    split into exactly these rows."""
    head = f"{name}:\n- "
    if not isinstance(rows, list) or not all(_flat(r) for r in rows) or not text.startswith(head) or text[-1] != "\n":
        return None
    parts = text[len(head):-1].split("\n- ")
    if len(parts) != len(rows):
        return None
    return {_row_key(row): f"- {part}\n" for row, part in zip(rows, parts)}


#: path -> the stamp :func:`write_yaml` left: the file holds exactly the dump of what it was given, while it stays.
_yaml_written: dict[str, tuple[int, int, int]] = {}


def write_yaml_if_changed(filepath: Path, data) -> bool:
    """:func:`write_yaml`, unless the file already holds exactly these bytes: :func:`write_yaml` itself wrote it (its
    stamp unchanged since) from data the same as ``data`` in every key, order and type. Returns whether it wrote. A
    file any other writer made is rewritten, so the bytes are always the dump of ``data`` (speed 2026-12-06: Stage 5.7
    re-dumped a 36k-row ``graph_edges.yaml``, ~2 s, on batches that changed none of its rows)."""
    path = Path(filepath)
    try:
        stamp = _file_stamp(path)
    except OSError:
        stamp = None
    with _yaml_files_lock:
        written = _yaml_written.get(str(path))
        hit = _yaml_files.get(str(path))
    if stamp is not None and written == stamp and hit is not None and hit[0] == stamp \
            and same_data(pickle.loads(hit[1]), data):
        return False
    write_yaml(path, data)
    return True


def same_data(a, b) -> bool:
    """``a`` and ``b`` dump to the same YAML: equal, with dict keys in the same order and every value of the same type
    (``1 == 1.0 == True``, and ``==`` ignores key order; a dump does not)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return len(a) == len(b) and list(a) == list(b) and all(same_data(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same_data(x, y) for x, y in zip(a, b))
    return a == b


@dataclass
class ParsedMarkdown:
    frontmatter: dict = field(default_factory=dict)
    body: str = ""


def split_frontmatter(content: str) -> tuple[str, str] | None:
    """`(frontmatter_text, body)` for a fenced document, else None.

    Line-anchored fences first (`_FENCED`); a file that starts with `---` but
    has no closing fence on its own line — hand-written, never ours — keeps the
    old first-two-`---` split, so nothing that parsed before stops parsing.
    """
    if not content.startswith("---"):
        return None
    m = _FENCED.match(content)
    if m:
        return (m.group(1) or ""), m.group(2)
    parts = content.split("---", 2)
    if len(parts) < 3:
        return None
    return parts[1], parts[2]


class PageCache:
    """One Sleep batch's page parses (2026-10-16 perf, owner decision 1): every step of a batch re-reads the pages,
    ~19 whole-bank reads a batch at owner scale, nearly all of files no step has written since. Opened by
    :func:`page_cache` around one batch and dropped when it ends — never across batches, never for another bank.

    An entry is keyed on the file's path and serves only while the file's own (inode, mtime_ns, size) is unchanged —
    and, for a page, its ledgers' too (absent counts as a stamp) — the
    discipline of ``load_yaml_file`` (#324). Every write through this module drops its path first (:func:`_forget`),
    and a writer's admission ending (``write_admission``) empties the cache of its bank, so neither Sleep's own writes
    nor anything admitted between its steps is served stale. Each caller gets its own frontmatter (a pickle round
    trip); the body is a ``str``."""

    __slots__ = ("roots", "entries", "lock", "hits", "misses", "closed", "served", "run_long")

    def __init__(self, root) -> None:
        given = os.path.abspath(os.fspath(root))
        real = os.path.realpath(given)
        self.roots = tuple({given.rstrip(os.sep) + os.sep, real.rstrip(os.sep) + os.sep})
        #: abspath -> {(claims, facts) flags: (stamp, ((ledger path, its stamp), …), pickled frontmatter, body)}
        self.entries: dict[str, dict[tuple, tuple]] = {}
        self.lock = threading.Lock()
        #: The files answered from here since the last :meth:`differs` pass over them (`tail_reads.audit`).
        self.served: set[str] = set()
        #: Open for a whole drain: checked at its end, so another writer's release does not empty it.
        self.run_long = False
        self.hits = 0
        self.misses = 0
        #: Set when the batch ends. A task or worker thread that copied the batch's context and outlives it (a
        #: cancelled batch's thread, a task it spawned) then parses uncached: a closed cache is out of the registry,
        #: so no write would ever reach it again.
        self.closed = False

    def covers(self, path: str) -> bool:
        return path.startswith(self.roots)

    def clear(self) -> None:
        with self.lock:
            self.entries.clear()

    def keep_only(self, folder) -> None:
        """Forget every file outside ``folder``: what a run's cache drops as a batch ends (its conversations are not
        asked for again, and there are more of them than pages)."""
        prefixes = tuple({os.path.abspath(os.fspath(folder)) + os.sep, os.path.realpath(os.fspath(folder)) + os.sep})
        with self.lock:
            for path in [p for p in self.entries if not p.startswith(prefixes)]:
                del self.entries[path]
                self.served.discard(path)

    def differs(self, path: str, parsed: "ParsedMarkdown") -> bool:
        """Does the whole parse held for ``path`` say something else than ``parsed``, read just now? One that does is
        forgotten. Only a parse of the file as it stands by its stamps is compared: another is never served."""
        with self.lock:
            self.served.discard(path)
            held = dict(self.entries.get(path) or {})
        hit = held.get((True, True))
        if hit is None or hit[0] != _stamp_or_none(path) or any(_stamp_or_none(p) != s for p, s in hit[1]):
            return False
        if hit[3] == parsed.body and pickle.loads(hit[2]) == parsed.frontmatter:
            return False
        with self.lock:
            self.entries.pop(path, None)
        return True


#: The batch's cache in the task (and the worker threads ``asyncio.to_thread`` starts, which copy the context).
_page_cache_var: contextvars.ContextVar["PageCache | None"] = contextvars.ContextVar("page_cache", default=None)
#: Every open cache, so a write from any thread or task of this process reaches it.
_open_caches: set = set()
_open_caches_lock = threading.Lock()


@contextmanager
def page_cache(root, *, run_long: bool = False) -> Iterator[PageCache]:
    """Serve :func:`parse` of files under ``root`` from a stat-checked cache for the length of the block (one Sleep
    batch, or a whole drain: a block inside another of the same root reads through the outer one, and leaves it only
    the pages). Only this context (and threads it starts with a copied context) reads through it; the memory is freed on
    exit, whichever way the block ends."""
    cache = PageCache(root)
    cache.run_long = run_long
    outer = _page_cache_var.get()
    if outer is not None and not outer.closed and set(outer.roots) == set(cache.roots):
        try:
            yield outer
        finally:
            outer.keep_only(Path(root) / "entities")
        return
    token = _page_cache_var.set(cache)
    with _open_caches_lock:
        _open_caches.add(cache)
    try:
        yield cache
    finally:
        cache.closed = True
        with _open_caches_lock:
            _open_caches.discard(cache)
        _page_cache_var.reset(token)
        cache.clear()


def open_page_cache() -> "PageCache | None":
    """The cache this context reads through, if one is open."""
    cache = _page_cache_var.get()
    return cache if cache is not None and not cache.closed else None


def parse_afresh(filepath: Path) -> ParsedMarkdown:
    """The file's whole parse, both ledgers folded in, from the file itself: never a kept copy, never the decay state
    held off the page."""
    return _parse(filepath)


def invalidate_pages(root=None, *, admitted: bool = False) -> None:
    """Empty every open page cache (of ``root``'s bank only, when given) — a writer outside this module's write path
    finished, so nothing it touched is served from before it. ``admitted``: any writer's release of the bank
    (``write_admission``), which on a live memory is every captured turn: a drain's cache stays, since each page's stamp
    is asked before it is served and the drain's full pass checks them all."""
    with _open_caches_lock:
        caches = list(_open_caches)
    if root is not None:
        probe = os.path.abspath(os.fspath(root)).rstrip(os.sep) + os.sep
        real = os.path.realpath(probe.rstrip(os.sep)).rstrip(os.sep) + os.sep
        caches = [c for c in caches if probe in c.roots or real in c.roots]
    for cache in caches:
        if not (admitted and cache.run_long):
            cache.clear()


def _forget(filepath) -> None:
    """Drop ``filepath`` from every open page cache — called before any write through this module lands."""
    if not _open_caches:
        return
    with _open_caches_lock:
        caches = list(_open_caches)
    path = os.path.abspath(os.fspath(filepath))
    for cache in caches:
        with cache.lock:
            cache.entries.pop(path, None)


def _stamp_or_none(path: str):
    try:
        st = os.stat(path)
    except OSError:
        return None
    # The change time too: an in-place rewrite of the same size that puts the modified time back still moves it (not on
    # Windows, where this is the creation time: there the run's full pass finds such a page).
    return (st.st_ino, st.st_mtime_ns, st.st_size, st.st_ctime_ns)


def parse(filepath: Path, *, ledger: bool = True, facts: bool | None = None, held: bool = True) -> ParsedMarkdown:
    """Parse a markdown file with YAML frontmatter delimited by --- fences.

    An entity page whose claims overflowed into its ledger (``claims_ledger``) comes back with the ledger's claims
    folded into its fence, so every reader sees the page's whole claim set. ``ledger=False`` — a frontmatter-only
    scan — never opens the ledger (the body is then the page file's own).

    Its older facts (``facts_ledger``) come back with ``ledger`` too, each where it stood. ``ledger=False, facts=True``: the
    page's whole prose, the claims left in their ledger — for a reader or an edit of its words.

    An entity page whose decay state a pass held off it (``decay_held``) comes back with that state: its exact
    ``confidence`` and ``decayed_through``. ``held=False`` is the page as the file holds it (that module's writer).

    Inside :func:`page_cache` (one Sleep batch), a file unchanged since its last parse is a copy, not a parse."""
    facts = ledger if facts is None else facts
    cache = _page_cache_var.get()
    parsed = None
    if cache is not None and not cache.closed:
        path = os.path.abspath(os.fspath(filepath))
        if cache.covers(path):
            parsed = _parse_cached(cache, filepath, path, ledger, facts)
    if parsed is None:
        parsed = _parse(filepath, ledger=ledger, facts=facts)
    if held and isinstance(parsed.frontmatter, dict) and "confidence" in parsed.frontmatter:
        from api.services import decay_held

        decay_held.fold(filepath, parsed.frontmatter)
    return parsed


def _parse_cached(cache: PageCache, filepath: Path, path: str, ledger: bool, facts: bool) -> ParsedMarkdown:
    stamp = _stamp_or_none(path)
    if stamp is not None:
        with cache.lock:
            hit = cache.entries.get(path, {}).get((ledger, facts))
        if hit is not None and hit[0] == stamp and all(_stamp_or_none(p) == s for p, s in hit[1]):
            cache.hits += 1
            cache.served.add(path)
            return ParsedMarkdown(frontmatter=pickle.loads(hit[2]), body=hit[3])
    cache.misses += 1
    ledgers: tuple = ()
    if (ledger or facts) and stamp is not None:
        from api.services import claims_ledger, facts_ledger

        if claims_ledger.is_page(Path(path)):   # taken BEFORE the read: a later change re-parses
            ledgers = tuple((p, _stamp_or_none(p)) for on, module in ((ledger, claims_ledger), (facts, facts_ledger))
                            if on for p in (os.fspath(module.path_for(Path(path))),))
    parsed = _parse(filepath, ledger=ledger, facts=facts)
    if stamp is None or not isinstance(parsed.frontmatter, dict):
        return parsed
    try:
        if _stamp_or_none(path) != stamp:   # moved while it was read: the parse may be either version's
            return parsed
        snapshot = pickle.dumps(parsed.frontmatter, protocol=pickle.HIGHEST_PROTOCOL)
    except (pickle.PicklingError, TypeError, AttributeError):
        return parsed
    with cache.lock:
        cache.entries.setdefault(path, {})[(ledger, facts)] = (stamp, ledgers, snapshot, parsed.body)
    return parsed


def _parse(filepath: Path, *, ledger: bool = True, facts: bool = True) -> ParsedMarkdown:
    content = private_store.read_text(filepath)
    split = split_frontmatter(content)
    if split is None:
        return ParsedMarkdown(body=content)

    fm = yaml.load(split[0].strip(), Loader=_SAFE_LOADER) or {}
    _normalize_dates(fm)
    body = split[1].strip()
    if (ledger or facts) and isinstance(fm, dict) and (_LEDGER_STAMP in fm or _FACTS_STAMP in fm):
        body = _folded(filepath, fm, body, claims=ledger, facts=facts)
    return ParsedMarkdown(frontmatter=fm, body=body)


_LEDGER_STAMP = "claims_ledger"   # `claims_ledger.STAMP`, spelled here so a plain parse imports nothing
_FACTS_STAMP = "facts_ledger"     # `facts_ledger.STAMP`, the same

#: An episode's per-message ``turns: [{offset, ts, speaker, …}]`` sidecar (R-PB4), a top-level key its writers keep
#: last. ``header`` parses a frontmatter without it.
_TURNS_LINE = re.compile(r"^turns:[ \t]*(.*)$", re.M)
#: An entity page's ``section_provenance`` block: which conversation each line of its prose came from. A lean header
#: (``header(lean=True)``, ``bank_index``'s cache) leaves it out: ~35% of a page header's memory on a 14.8k-page bank,
#: and only a reader of one page's prose needs it (Neon, 9 Dec).
PROVENANCE = "section_provenance"
#: The two long blocks a lean header leaves out (:func:`header_of`).
LEAN_LEAVES_OUT = ("turns", PROVENANCE)
_PROVENANCE_LINE = re.compile(r"^section_provenance:[ \t]*(.*)$", re.M)

#: Frontmatter keys whose string values repeat across tens of thousands of files: a header holds one shared copy.
_INTERN_VALUE_KEYS = frozenset({
    "type", "status", "decay_class", "origin", "source", "harness",
    "capture_kind", "evidence_kind", "processed_by", "kind", "provider",
})


class _LeftOut:
    """What a lean header holds in place of ``section_provenance`` while ``LEAN_GUARD`` is on (the test suite): every
    use raises, so a reader or writer handed a lean header where it needed the block fails loudly instead of reading
    "no provenance" (and a writer dropping it). Production headers simply lack the key."""

    __slots__ = ()

    def _refuse(self, *_args, **_kwargs):
        raise AssertionError("section_provenance was left out of this bank_index header: read the page itself "
                             "(IndexedFile.frontmatter_with_provenance or markdown_parser.parse)")

    __bool__ = __len__ = __iter__ = __getitem__ = __contains__ = __eq__ = __getattr__ = __reduce__ = _refuse
    __hash__ = None


LEFT_OUT = _LeftOut()
#: On in the test suite (``conftest``): a lean header holds ``LEFT_OUT`` where it left the block out.
LEAN_GUARD = False


def _cut_block(text: str, pattern: re.Pattern[str]) -> tuple[str, str | None]:
    """``text`` without the top-level key block ``pattern`` opens, and that block (``None`` when there is none). The
    block runs to the next line that opens another top-level key: a block sequence's ``- `` items sit at column 0 or
    deeper, every continuation is indented, and a blank line belongs to it."""
    match = pattern.search(text)
    if match is None:
        return text, None
    end = len(text)
    i = text.find("\n", match.start())
    i = len(text) if i == -1 else i + 1
    while i < len(text):
        j = text.find("\n", i)
        j = len(text) if j == -1 else j
        line = text[i:j]
        if line.strip() and line[0] not in " \t-":
            end = i
            break
        i = j + 1
    return text[:match.start()] + text[end:], text[match.start():end]


def _intern(fm: dict) -> dict:
    out: dict = {}
    for key, value in fm.items():
        key = sys.intern(key) if isinstance(key, str) else key
        if isinstance(value, str) and key in _INTERN_VALUE_KEYS:
            value = sys.intern(value)
        out[key] = value
    return out


def provenance_of(frontmatter_text: str):
    """The ``section_provenance`` block alone, parsed from a file's raw frontmatter text (``None`` when it has none)."""
    if "section_provenance:" not in frontmatter_text:
        return None
    _, block = _cut_block(frontmatter_text, _PROVENANCE_LINE)
    if not block:
        return None
    try:
        parsed = yaml.load(block.strip(), Loader=_SAFE_LOADER)
    except yaml.YAMLError:
        return None
    return parsed.get(PROVENANCE) if isinstance(parsed, dict) else None


def with_provenance(frontmatter: dict, frontmatter_text: str) -> dict:
    """A lean header made whole again: ``frontmatter`` itself when it lacks nothing, else a copy with the block parsed
    from the same file's ``frontmatter_text``."""
    held = dict.get(frontmatter, PROVENANCE)
    if held is not None and held is not LEFT_OUT:
        return frontmatter
    out = {k: v for k, v in dict.items(frontmatter) if v is not LEFT_OUT}
    prov = provenance_of(frontmatter_text)
    if prov is not None:
        out[PROVENANCE] = prov
    return out


def header(filepath: Path, *, lean: bool = False) -> tuple[dict, bool]:
    """A file's frontmatter WITHOUT its ``turns`` sidecar, and whether it had one — for a cache of every episode's
    header (``bank_index``), which the sidecar would otherwise dominate (2026-10-16 perf: 99,844 rows, 53 MB and
    3.6 s of a cold parse over 3,850 synthetic episodes; 5.5 MB and 0.5 s without). ``lean`` also leaves out an entity
    page's ``section_provenance`` (:func:`with_provenance` restores it). Every other key is exactly what :func:`parse`
    returns; a reader that needs the sidecar parses the file (``bank_index.with_turns``)."""
    return header_of(private_store.read_text(filepath), lean=lean)


def header_of(content: str, *, lean: bool = False) -> tuple[dict, bool]:
    split = split_frontmatter(content)
    if split is None:
        return {}, False
    text = split[0]
    cut, turns = _cut_block(text, _TURNS_LINE)
    prov = None
    if lean:
        cut, prov = _cut_block(cut, _PROVENANCE_LINE)
    if turns is None and prov is None:
        fm = yaml.load(text.strip(), Loader=_SAFE_LOADER) or {}
        _normalize_dates(fm)   # a header that is not a mapping raises here, and the index skips the file
        return _intern(fm), False
    try:
        fm = yaml.load(cut.strip(), Loader=_SAFE_LOADER) or {}
    except yaml.YAMLError:
        fm = None
    if not isinstance(fm, dict):   # an unusual layout: the whole parse, the left-out blocks dropped after
        fm = yaml.load(text.strip(), Loader=_SAFE_LOADER) or {}
    if isinstance(fm, dict):
        fm.pop("turns", None)
        if lean:
            fm.pop(PROVENANCE, None)
        _normalize_dates(fm)
        fm = _intern(fm)
        if prov is not None and LEAN_GUARD:
            fm[PROVENANCE] = LEFT_OUT
    return fm, turns is not None


def body_of(filepath: Path, content: str, frontmatter: dict) -> str:
    """``parse(filepath).body`` for ``content`` already read, given the frontmatter already parsed from that same
    content (``bank_index``'s cached entry) — the split and the ledger fold, without a second YAML parse. The fold's
    read mark goes on a copy, never on the caller's dict."""
    split = split_frontmatter(content)
    if split is None:
        return content
    body = split[1].strip()
    if isinstance(frontmatter, dict) and (_LEDGER_STAMP in frontmatter or _FACTS_STAMP in frontmatter):
        # Only what the fold reads goes on the copy: a lean header's source rows are not here to be put back.
        body = _folded(filepath, {k: frontmatter[k] for k in (_LEDGER_STAMP, _FACTS_STAMP) if k in frontmatter}, body)
    return body


def _folded(filepath: Path, frontmatter: dict, body: str, *, claims: bool = True, facts: bool = True) -> str:
    """``body`` with what its ledgers hold put back (``claims_ledger``, ``facts_ledger``); ``frontmatter`` is marked."""
    from api.services import claims_ledger

    if not claims_ledger.is_page(filepath):
        return body
    if claims and _LEDGER_STAMP in frontmatter:
        body = claims_ledger.fold(filepath, frontmatter, body).strip()
    if facts and _FACTS_STAMP in frontmatter:
        from api.services import facts_ledger

        body = facts_ledger.fold(filepath, frontmatter, body).strip()
    return body


def _split_ledgers(filepath: Path, frontmatter: dict, body: str) -> tuple[dict, str, list[tuple[Path, bytes | None,
                                                                                                bytes | None]]]:
    """An entity page's write: ``(frontmatter, body, [(ledger file, bytes before the page, bytes after it)])``. The claims
    its ledger holds and the oldest of an over-budget fence go to the claims ledger (``claims_ledger.split``), the facts
    that matter least now on a very long list to the facts ledger (``facts_ledger.split``); every other file is written
    as given."""
    from api.services import claims_ledger, facts_ledger

    if not claims_ledger.is_page(filepath):
        return frontmatter, body, []
    plans = []
    for ledger in (claims_ledger, facts_ledger):
        frontmatter, body, data = ledger.split(filepath, frontmatter, body)
        if data is not None:
            plans.append((ledger.path_for(filepath), *ledger.write_plan(filepath, data)))
    return frontmatter, body, plans


def _render(frontmatter: dict, body: str) -> bytes:
    fm_str = yaml.dump(frontmatter, default_flow_style=False, sort_keys=False).strip()
    return f"---\n{fm_str}\n---\n\n{body}\n".encode("utf-8")


def _stage(target: Path, data: bytes) -> str:
    """The whole document in a hidden sibling temp file, fsynced, 0600 (audit A02, G276): ``private_store.stage``."""
    return private_store.stage(target, data)


def _unlink_quietly(path: str) -> None:
    private_store.unlink_quietly(path)


def _replica_check() -> None:
    """G132 phase 1 (ruling 51e2): a replica's pages are written only by the follower's apply."""
    from api.services import replica_guard

    replica_guard.check("page")


def _inbox_check(filepath, frontmatter: dict) -> None:
    """A NEW inbox question the inbox could not show is refused here, whoever writes it (`inbox_shape`). One already on
    disk may be written again as it is: the reader takes the older words."""
    path = Path(filepath)
    from api.services import inbox_shape

    if inbox_shape.is_item(path) and not path.exists():
        inbox_shape.check(frontmatter)


def _person_page_body(filepath, frontmatter: dict, body: str) -> str:
    """Ruling 55: a person's page, while the feature is on, carries no number and no token in its prose, whoever
    wrote it (`phone_numbers.clean_page`). Any other page, and every page while off, is not touched."""
    path = Path(filepath)
    if path.parent.name != "entities" or (frontmatter or {}).get("type") != "person":
        return body
    from api.services import phone_numbers

    return phone_numbers.clean_page(body, path.parent.parent)


def write(filepath: Path, frontmatter: dict, body: str) -> None:
    """Write a markdown file with YAML frontmatter — atomically (audit A02).

    ``Path.write_text`` truncated the destination first, so an interrupted
    write (a full disk, a killed process, a body that cannot be encoded) left
    an empty or torn page where the old one was. The document is staged in a
    temp file beside it and ``os.replace``d over it, so a reader sees the old
    page or the new one, never half of either. An existing page keeps its
    permission bits; a symlinked page is replaced at its target, so the link
    survives as it did with ``write_text``. The file is fsynced; the directory
    is not (the guarantee is "never a torn page", not "the rename survives a
    power cut").

    An entity page's claims and facts are split with its ledgers (``claims_ledger``, ``facts_ledger``): lines a ledger
    gains are written before the page and lines it loses after it (``write_plan``), so a crash between the two leaves a
    line in both files, never in neither."""
    _replica_check()
    _inbox_check(filepath, frontmatter)
    body = _person_page_body(filepath, frontmatter, body)
    frontmatter, body, plans = _split_ledgers(Path(filepath), frontmatter, body)
    for ledger, before, _after in plans:
        if before:
            _replace(ledger, before)
    _replace(filepath, _render(frontmatter, body))
    for ledger, _before, after in plans:
        if after == b"":   # the writer kept no line in the ledger: the page holds them all now
            from api.services import page_ledgers, settle_guard

            settle_guard.writing(ledger)
            _unlink_quietly(str(ledger))
            page_ledgers.emptied(ledger, now=True)
            settle_guard.wrote(ledger, None)
            _wrote()
        elif after:
            _replace(ledger, after)


def write_document(filepath: Path, text: str) -> None:
    """Replace a page with ``text`` exactly as given — atomically, like :func:`write`, but without re-rendering the
    frontmatter. For a writer whose change must leave every other byte of the page as it was (G148's recovery)."""
    _replace(filepath, text.encode("utf-8"))


def _replace(filepath: Path, data: bytes) -> tuple[int, int, int]:
    """Atomically replace ``filepath`` with ``data``. Returns the written file's own (inode, mtime_ns, size), taken
    from the staged file before the rename (which keeps both), so a caller that caches on it never stamps another
    writer's file that replaced this one a moment later."""
    target = Path(os.path.realpath(filepath)) if os.path.islink(filepath) else Path(filepath)
    _forget(filepath)
    if target != Path(filepath):
        _forget(target)
    from api.services import settle_guard

    settle_guard.writing(target)   # inside a Sleep settle: the page as it is now is its picture (a no-op anywhere else)
    tmp = _stage(target, data)
    _wrote()
    try:
        try:
            os.chmod(tmp, os.stat(target).st_mode & 0o7777)
        except FileNotFoundError:
            pass
        st = os.stat(tmp)
        private_store.replace(tmp, target)
        settle_guard.wrote(target, data)
    except BaseException:
        _unlink_quietly(tmp)
        raise
    finally:
        _wrote()
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _wrote() -> None:
    """This process changed a file (``local_writes``: the gate on reusing the SSE tick's listings for an ETag)."""
    from api.services import local_writes

    local_writes.bump()


def write_new(filepath: Path, frontmatter: dict, body: str) -> None:
    """Create ``filepath`` with this document, never replacing a file (audit K01).

    Raises ``FileExistsError`` when the name is taken. The staged temp file is
    hard-linked to the destination — ``link`` refuses an existing name
    atomically, across processes, with no lock — so the page appears complete
    or not at all. A filesystem without hard links falls back to an
    ``O_EXCL`` create, which still never replaces a file."""
    _replica_check()
    _inbox_check(filepath, frontmatter)
    target = Path(filepath)
    data = _render(frontmatter, _person_page_body(target, frontmatter, body))
    _forget(target)
    from api.services import settle_guard

    settle_guard.writing(target)
    tmp = _stage(target, data)
    _wrote()
    try:
        private_store.link_new(tmp, target, data)
        settle_guard.wrote(target, data)
    finally:
        _unlink_quietly(tmp)
        _wrote()


def _normalize_dates(fm: dict) -> None:
    """Convert datetime.date values to strings (PyYAML auto-parses dates)."""
    for key, value in fm.items():
        if isinstance(value, (datetime.date, datetime.datetime)):
            fm[key] = str(value)

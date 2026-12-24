"""G136 — the derived full-text index: SQLite FTS5 beside the vector index.

Round-3 spec decision 7 and design §3.9 item 3. The vector index answers
"what is this *like*"; nothing answered "where did I *type* this" — the
keyword legs were whole-query substring scans that never read ``aliases``
(R3 P1), the ``/search`` fallback re-parsed every entity file per request
(R6 §4.2), and no path searched claims or conversation text at all. This
module is the lexical half: one SQLite database of FTS5 tables over entity
names + aliases + prose, claims (current AND superseded, so a query can show
"was X until <date>", R3 P4), episode titles + passages with offsets into
the evidence text (G118), media/paper metadata, and inbox questions.

Rails this module enforces rather than documents:

* **Derived and disposable** (TODO ruling 3). Markdown+git is the only
  truth; every row here is recomputed from a file. Deleting
  ``search_index.db`` costs one rebuild (3–6 s of CPU for 2,000 entities and
  1,500 episodes, measured 2026-09-23) and never a fact. A missing, corrupt
  or schema-mismatched file is rebuilt, never an error.
* **Never tracked** (G99a). The file lives in the bank directory beside
  ``vector_index.db`` — the caller passes the ACTIVE bank's path; this
  module never resolves a bank itself (the split-brain rule) — and
  ``bank_registry.ensure_derived_excluded`` writes ``.git/info/exclude``
  before the file is first created, so ``git add -A`` can never sweep it.
* **Engine-free.** No LLM, no embedding: tokenising is SQLite's own
  ``unicode61 remove_diacritics 2``, the same fold ``text_fold`` applies to
  the query side.
* **The query never persists.** Nothing here logs or stores query text (K9).

Freshness (G136 R3): Sleep rebuilds the whole file beside the vector index;
between cycles every read path calls :func:`ensure_fresh`, which compares
``bank_index``'s ``(mtime_ns, size)`` stamps (one ``scandir`` per directory,
~6 ms warm at 3,500 files) with the stamps recorded here and re-indexes only
what moved — throttled to one check per ``STALENESS_TTL_S``. A burst larger
than ``INLINE_REFRESH_LIMIT`` documents goes to a single background worker so
a keystroke never waits on a bulk import.

Row ids (G136 R5): every FTS row's rowid is ``doc_id << 16 | n``, where
``doc_id`` is the ``docs`` row of the file it came from. A document's rows
are therefore one contiguous rowid range (delete is a range scan), a passage
knows its episode without reading a column (``rowid >> 16`` — which is what
makes the distinct-episode count 2 ms instead of 33 ms), and because a
re-indexed document is re-inserted with a fresh, larger ``doc_id``,
``ORDER BY rowid DESC`` is "most recently written first" for free.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from loguru import logger

from api.services import (authorship, bank_index, bank_registry, episode_ids, evidence, fact_sources, history_index,
                          inbox_questions, markdown_parser, text_fold, window_join)
from api.services import private_store
from api.services.claims import is_event, is_record, parse_claims, strip_claims_block
from api.services.graph_builder import summarize
from api.services import save_dates, sensitive_titles

DB_FILE = "search_index.db"
# "2": withdrawal records (G140 Q-R5) are no longer indexed as claims. A bump
# rebuilds every existing index on its next open, so a record indexed under
# "1" stops surfacing without anyone deleting the file (final review).
# "3": G141 — `status` in the claim payload so an event hit renders as a dated
# happening (R-PJB11); the bump rebuilds every index once (TODO ruling 3).
# "4": G150 — backlog items are their own kind (`blg`); the bump rebuilds
# every index once (TODO ruling 3).
# "6": an episode's `docs.meta` says when it is index-only (a watched day, a list save: ruling 30), so Ask's search
# leg counts a word's rarity over the conversations it can show, not over thousands of watched days; the bump
# rebuilds every index once (TODO ruling 3).
# "7": a saved link's episode records its site key in `docs.meta` (`site`, review of #372), so the ⌘K palette draws
# a bookmark's conversation row with the site's own mark, never the browser's; the bump rebuilds every index once.
# "8": a saved item's `docs.meta` carries `evidence_kind: save` (`authorship.of`), so a hit in a bookmark's fetched
# description is the page's words, never the person's; the bump rebuilds every index once.
# "9": an agent's saved note's `docs.meta` carries `evidence_kind: agent` (ruling 50, `authorship.of`), so a hit in it
# is the agent's words, never the person's; the bump rebuilds every index once.
# "11": `pas.pairs` holds the overlapping pairs of unspaced scripts (G148, `text_fold.unspaced_pairs`); every index rebuilds once.
# "12": a saved link's site key (`docs.meta.site`) is its own host, not its registrable domain (owner 2026-11-23:
# a page on a subdomain drew its parked parent's icon); every index rebuilds once.
SCHEMA_VERSION = "14"   # 14: a title shows no value it holds (G235)
TOKENIZER = "unicode61 remove_diacritics 2"
# Prefix indexes for 2-, 3- and 4-character prefixes: type-as-you-go queries
# are mostly that short, and a prefix with no index is a range scan over
# every matching term (adding the 4 cut the 4-character p95 from 22 to 16 ms
# in the layout experiment, 2026-09-23).
PREFIX = "2 3 4"
# Passage size for episode text. Short enough that a hit's span highlights a
# paragraph, not a page; long enough that 1,500 episodes stay ~25k rows.
PASSAGE_CHARS = 600
# Prose in a page's (or a backlog item's) own row. What is past it is in `tail`, piece by piece.
BODY_CHARS = 8000
#: A piece of a long page past its first :data:`BODY_CHARS` (G288). New facts go at the end of a page, so the cut hid the
#: newest ones: a word in the last of 200 facts was not found. About eight facts, never half a one (`tail_pieces`): the
#: words of a query must stand together in a piece, so a page of 14,000 facts does not match whatever is asked.
TAIL_CHARS = 800
#: What the rows of `tail` were cut by (`tailed.cut`). A change here re-cuts long pages alone, in the background
#: (:func:`fill_tails`), never the whole index: search answers as before meanwhile.
_TAIL_CUT = f"1|{BODY_CHARS}|{TAIL_CHARS}"
STALENESS_TTL_S = 1.0
#: Ruling 86 (a), 2026-12-01: set for one prompt's note (`serving_as_is`). A freshness check there never walks the bank
#: inline (~90 ms of `stat` over 22,000 files on the owner-sized bank, against a 300 ms budget): the index is served as
#: it is and the background worker catches it up for the next message.
_AS_IS: contextvars.ContextVar[bool] = contextvars.ContextVar("search_index_as_is", default=False)
#: Set by a caller that answers before it catches up (the hook's own process, `hook_server`): a stale index served as it
#: is names its bank here instead of starting the walk beside the answer, and the caller starts it once it has replied
#: (`catch_up`). The walk holds the interpreter for ~100-150 ms on the owner-sized bank; beside a 300 ms answer it
#: doubled the answer's time.
_DEFERRED: contextvars.ContextVar[list | None] = contextvars.ContextVar("search_index_deferred", default=None)
INLINE_REFRESH_LIMIT = 64
ROW_BITS = 16
MAX_ROWS_PER_DOC = (1 << ROW_BITS) - 1
INDEXED_SUBDIRS = ("entities", "inbox", "episodes")
# G150 (R-B25): one folder per project under `backlog/`, one file per item —
# ordered after everything else, so a full build hands items the largest ids.
BACKLOG_SUBDIR = "backlog"
_ORDER = (*INDEXED_SUBDIRS, BACKLOG_SUBDIR)

# Column layout per table. `bm25()` weights are positional over ALL columns,
# UNINDEXED ones included — `WEIGHTS` is the one place they are written, and
# they mirror QuickMatch's field weights ×10 (title 1.0, alias 0.9,
# keyword 0.7, body 0.4; design §1.2).
_FTS_COLUMNS = {
    "ent": "title, aliases, keywords, body",
    "med": "title, aliases, keywords, body",
    "clm": "title, aliases, keywords, payload UNINDEXED",
    "epi": "title, keywords",
    "pas": "body, pairs, s UNINDEXED, e UNINDEXED",
    "inb": "title, aliases, keywords, body",
    "blg": "title, aliases, keywords, body",
    # A long document's text past its own row. Not `ent` rows: every reader of `ent` (the prompt hook's names, the row
    # counts, bm25's own averages) reads one row a page.
    "tail": "title, aliases, body",
}
WEIGHTS = {
    "ent": "10.0, 9.0, 7.0, 4.0",
    "med": "10.0, 9.0, 7.0, 4.0",
    "clm": "10.0, 9.0, 7.0, 0.0",
    "epi": "10.0, 7.0",
    "pas": "4.0, 4.0, 0.0, 0.0",
    "inb": "10.0, 9.0, 7.0, 4.0",
    "blg": "10.0, 9.0, 7.0, 4.0",
    "tail": "10.0, 9.0, 4.0",
}

_FTS5: bool | None = None


def db_path(memory_path: Path) -> Path:
    return Path(memory_path) / DB_FILE


def fts5_available() -> bool:
    """Whether this Python's SQLite was compiled with FTS5 (checked once)."""
    global _FTS5
    if _FTS5 is None:
        try:
            conn = sqlite3.connect(":memory:")
            try:
                conn.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
                _FTS5 = True
            finally:
                conn.close()
        except sqlite3.Error:
            _FTS5 = False
    return _FTS5


def _schema_tag() -> str:
    # Any change to how rows are cut or tokenised invalidates the file.
    return f"{SCHEMA_VERSION}|{TOKENIZER}|{PREFIX}|{PASSAGE_CHARS}|{BODY_CHARS}"


def match_expression(tokens: list[str]) -> str:
    """FTS5 MATCH text: every token a quoted prefix term, implicit AND.

    Tokens come from ``text_fold.query_tokens`` (alphanumeric only), and the
    quotes make FTS5 read ``AND``/``OR``/``NEAR`` as words, never operators.
    """
    return " ".join(f'"{tok}"*' for tok in tokens)


def _tail_match(match: str, words: list[str]) -> str:
    """``match`` over the pieces of long pages, one of ``words`` in the piece's own text: each carries its page's names."""
    return f"({match}) AND ({{body}} : ({' OR '.join(f'"{w}"*' for w in words)}))"


def passage_spans(body: str, cap: int = PASSAGE_CHARS) -> list[tuple[int, int]]:
    """Contiguous ``(start, end)`` windows that tile ``body`` exactly.

    Offsets are into the episode's evidence text (``parse(...).body``, R1 of
    G118), so ``body[start:end]`` IS the passage and ``/episodes/{id}/span``
    can verify it. A window prefers to end just after a newline in its last
    200 characters (a turn boundary), then after a space, then hard. No
    overlap and no gap: ``"".join(body[s:e] for s, e in spans) == body``,
    which is what lets a semantic chunk be located exactly (search_service).
    """
    spans: list[tuple[int, int]] = []
    start, n = 0, len(body or "")
    while start < n:
        end = min(n, start + cap)
        if end < n:
            cut = body.rfind("\n", max(start + 1, end - 200), end)
            if cut == -1:
                cut = body.rfind(" ", max(start + 1, end - 200), end)
            if cut > start:
                end = cut + 1
        spans.append((start, end))
        start = end
    return spans


def tail_pieces(text: str) -> list[str]:
    """What of a long page its own row leaves out, as pieces of whole lines, about :data:`TAIL_CHARS` each: a fact is
    never cut in two, and the line the row's cut fell in is here whole. A longer line is a piece of its own. ``[]`` for a
    text that fits."""
    if len(text or "") <= BODY_CHARS:
        return []
    out: list[str] = []
    held: list[str] = []
    size = 0
    for line in text[text.rfind("\n", 0, BODY_CHARS) + 1:].split("\n"):
        if held and size + len(line) > TAIL_CHARS:
            out.append("\n".join(held))
            held, size = [], 0
        if line.strip():
            held.append(line)
            size += len(line) + 1
    if held:
        out.append("\n".join(held))
    return out[:MAX_ROWS_PER_DOC]


def _open(db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db), timeout=5.0, isolation_level=None, check_same_thread=False)
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _discard_files(db: Path) -> None:
    """Remove the db AND its WAL/shm siblings — a fresh file next to a stale
    ``-wal`` is how a SQLite database gets corrupted."""
    for suffix in ("", "-wal", "-shm"):
        try:
            Path(f"{db}{suffix}").unlink()
        except FileNotFoundError:
            pass


# --- per-bank process state ---------------------------------------------------


@dataclass
class _BankState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    # doc_key -> (mtime_ns, size) of what the index holds; None = not loaded
    # (or no usable file). Replaced wholesale, never mutated in place, so a
    # reader iterating it never sees it change underneath.
    stamps: dict[str, tuple[int, int]] | None = None
    # The index's `generation` when `stamps` were loaded or last written by this
    # process. Every write stores a new random one, so a different value on disk
    # means another process wrote the file and `stamps` must be reloaded.
    generation: str | None = None
    checked_at: float = float("-inf")
    worker: threading.Thread | None = None
    #: Speed 2026-12-04: one freshness walk per bank at a time; a caller that finds one running serves the index as
    #: it is instead of walking the bank beside it.
    checking: threading.Lock = field(default_factory=threading.Lock)
    #: The bank watcher's mark (`_watch_mark`) read before the last walk that found the index current, and when that
    #: walk ran: while the mark holds, nothing in the bank moved and the walk is not repeated.
    watch_mark: tuple | None = None
    walked_at: float = float("-inf")
    #: Whether this process has looked for long pages an older index holds without their pieces (`_tails_owed`).
    tails_checked: bool = False
    #: One :func:`fill_tails` a bank at a time: a second waits, then finds nothing owed.
    filling: threading.Lock = field(default_factory=threading.Lock)


_STATES: dict[str, _BankState] = {}
_STATES_LOCK = threading.Lock()


def _state(memory_path: Path) -> _BankState:
    with _STATES_LOCK:
        return _STATES.setdefault(str(Path(memory_path)), _BankState())


def reset(memory_path: Path | None = None) -> None:
    """Forget cached process state (tests; never needed in production)."""
    from api.services import file_words

    file_words.reset(memory_path)
    # Ruling 86 (a)'s caches: keyed by the index file, so a memory's reset clears them all (tests only).
    with _ROW_COUNTS_LOCK:
        _ROW_COUNTS.clear()
    _UNREAD.clear()
    from api.services import saved_lookup

    saved_lookup._SAVED_DOCS.clear()
    with _STATES_LOCK:
        if memory_path is None:
            _STATES.clear()
        else:
            _STATES.pop(str(Path(memory_path)), None)
    with _NAMES_LOCK:
        if memory_path is None:
            _NAMES.clear()
        else:
            _NAMES.pop(str(Path(memory_path)), None)
    with _CLAIM_ROWS_LOCK:
        if memory_path is None:
            _CLAIM_ROWS.clear()
        else:
            _CLAIM_ROWS.pop(str(Path(memory_path)), None)


def invalidate(memory_path: Path) -> None:
    """A reader hit a broken file: the next ``ensure_fresh`` reloads it, and
    a load that fails rebuilds it."""
    _state(memory_path).stamps = None


# --- scanning -----------------------------------------------------------------


def _scan(memory_path: Path) -> dict[str, bank_index.IndexedFile]:
    """Every indexed file with its frontmatter — the full build's listing (it reads every file anyway)."""
    out: dict[str, bank_index.IndexedFile] = {}
    for subdir in _subdirs(memory_path):
        for f in bank_index.files(memory_path, subdir):
            if subdir == "inbox" and not f.path.name.startswith("inbox-"):
                continue
            out[f"{subdir}/{f.path.name}"] = f
    return out


def _subdirs(memory_path: Path) -> list[str]:
    """The indexed directories: ``INDEXED_SUBDIRS``, then one per backlog project (G150)."""
    out = list(INDEXED_SUBDIRS)
    root = Path(memory_path) / BACKLOG_SUBDIR
    if root.is_dir():
        out += [f"{BACKLOG_SUBDIR}/{p.name}" for p in sorted(root.iterdir()) if p.is_dir()]
    return out


def _current_stamps(memory_path: Path) -> dict[str, tuple[int, int]]:
    """``{doc_key: (mtime_ns, size)}`` for every indexed file: directory listings only, no parse.

    The freshness check compares these with the stamps the index holds. It used to list through
    ``bank_index.files``, which parses every frontmatter it has not cached — in a fresh process (the
    CLI, an MCP server's first call) that was every file in the bank, 2.4 s at ~5,900 files, to learn
    that nothing had changed. A file is read only once its stamp says it moved (:func:`_diff`)."""
    out: dict[str, tuple[int, int]] = {}
    for subdir in _subdirs(memory_path):
        # `fresh`: never a `shared_scans` memo. The listing must be at least as new as the stamps it is
        # compared with, or a page another process created and indexed in between reads as removed.
        for name, stamp in bank_index.stamps(memory_path, subdir, fresh=True).items():
            if subdir == "inbox" and not name.startswith("inbox-"):
                continue
            out[f"{subdir}/{name}"] = stamp
    return out


def _diff(memory_path: Path, stamps: dict[str, tuple[int, int]]):
    """What moved since the index was written: ``(changed, removed)``.

    Any difference in ``(mtime_ns, size)`` is a change — an edit that keeps the size still moves the
    nanosecond mtime, a checkout or a restore writes a new one, a rename is a removal plus an addition.
    Only the changed files are parsed (their frontmatter orders a refresh, :func:`_ordered`). A file whose
    frontmatter cannot be parsed counts as absent, exactly as ``bank_index.files`` — the listing this
    replaced — left it out."""
    current = _current_stamps(memory_path)
    removed = [k for k in stamps if k not in current]
    changed: dict[str, bank_index.IndexedFile] = {}
    for doc_key, stamp in current.items():
        if stamps.get(doc_key) == stamp:
            continue
        subdir, name = doc_key.rsplit("/", 1)
        f = bank_index.file(memory_path, subdir, name)
        if f is None:  # malformed, or gone since the listing
            if doc_key in stamps:
                removed.append(doc_key)
            continue
        changed[doc_key] = f
    return changed, removed


def _ordered(files: dict[str, bank_index.IndexedFile]) -> list[tuple[str, bank_index.IndexedFile]]:
    """Entities, then inbox, then episodes oldest-first — so a full build
    hands the newest conversation the largest ``doc_id`` and prefix mode's
    ``ORDER BY rowid DESC`` starts from the most recent one."""
    def key(item):
        doc_key, f = item
        subdir = doc_key.split("/", 1)[0]
        ts = episode_ids.timestamp_sort_key(f.frontmatter.get("timestamp")) if subdir == "episodes" else ""
        return (_ORDER.index(subdir), ts, doc_key)

    return sorted(files.items(), key=key)


def _load_stamps(db: Path) -> dict[str, tuple[int, int]] | None:
    return _load_state(db)[0]


def rows_at_once(conn: sqlite3.Connection, columns: str, sql: str, params=()) -> list[list]:
    """``sql``'s rows, its ``columns`` (names ``sql`` gives them), handed over as one value: for a read of thousands of
    rows whose order does not matter. Numbers and text only (a JSON list carries them).

    ``sqlite3`` gives the interpreter lock up around every row it steps to, so beside a busy thread a loop over 16,280
    rows waits for the lock 16,280 times (lookup_speed, 2026-12-11: 23% of five recalls side by side, 2% of one alone).
    SQLite gathers the rows itself here, in one step with the lock free."""
    packed = conn.execute(f"SELECT json_group_array(json_array({columns})) FROM ({sql})", params).fetchone()[0]
    return json.loads(packed)


def rowids_at_once(conn: sqlite3.Connection, sql: str, params=()) -> list[int]:
    """:func:`rows_at_once` for a ``SELECT rowid``."""
    return json.loads(conn.execute(f"SELECT json_group_array(rowid) FROM ({sql})", params).fetchone()[0])


def _stamps_in(conn) -> dict[str, tuple[int, int]]:
    return {k: (m, s) for k, m, s in rows_at_once(conn, "doc_key, mtime_ns, size",
                                                  "SELECT doc_key, mtime_ns, size FROM docs")}


def _generation_in(conn) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = 'generation'").fetchone()
    return row[0] if row else None


def _new_generation(conn) -> str:
    token = secrets.token_hex(8)
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('generation', ?)", (token,))
    return token


def _load_state(db: Path) -> tuple[dict[str, tuple[int, int]] | None, str | None]:
    """``(stamps, generation)`` from one read of the file; ``(None, None)`` when there is no usable index."""
    if not db.exists():
        return None, None
    try:
        conn = _open(db)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            if not row or row[0] != _schema_tag():
                return None, None
            conn.execute("BEGIN")
            return _stamps_in(conn), _generation_in(conn)
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        return None, None


def _read_generation(db: Path) -> str | None:
    """The file's ``generation`` (one row, once per freshness check); ``None`` when unreadable. Opened
    ``mode=rw`` so a check never creates a file that vanished since ``ensure_fresh`` looked."""
    try:
        conn = sqlite3.connect(db.resolve().as_uri() + "?mode=rw", uri=True, timeout=5.0, isolation_level=None)
        try:
            return _generation_in(conn)
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        return None


# --- writing ------------------------------------------------------------------


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute(
        "CREATE TABLE docs (id INTEGER PRIMARY KEY, doc_key TEXT NOT NULL UNIQUE, "
        "kind TEXT NOT NULL, ref TEXT NOT NULL, mtime_ns INTEGER NOT NULL, "
        "size INTEGER NOT NULL, meta TEXT NOT NULL)"
    )
    conn.execute("CREATE INDEX docs_by_ref ON docs(kind, ref)")
    conn.execute("CREATE TABLE claim_ref (claim_id TEXT PRIMARY KEY, row INTEGER NOT NULL)")
    conn.execute("CREATE INDEX claim_ref_by_row ON claim_ref(row)")
    # Every evidence SPAN of every claim (G118), keyed by the episode it
    # points into — design §3.9 item 3's `claims(…, evidence_episode, start,
    # end, kind, hash)`, and what `GET /episodes/{id}/citations` (Track P, P4)
    # reads instead of parsing every page that might cite an episode.
    conn.execute(
        "CREATE TABLE claim_evidence (row INTEGER NOT NULL, episode TEXT NOT NULL, "
        "s INTEGER NOT NULL, e INTEGER NOT NULL, kind TEXT NOT NULL, hash TEXT NOT NULL)"
    )
    conn.execute("CREATE INDEX claim_evidence_by_episode ON claim_evidence(episode)")
    conn.execute("CREATE INDEX claim_evidence_by_row ON claim_evidence(row)")
    for table in _FTS_COLUMNS:
        if table != "tail":
            _create_fts(conn, table)
    _ensure_tail(conn)


def _create_fts(conn: sqlite3.Connection, table: str) -> None:
    conn.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS {table} USING fts5({_FTS_COLUMNS[table]}, "
                 f"tokenize='{TOKENIZER}', prefix='{PREFIX}')")


def _ensure_tail(conn: sqlite3.Connection) -> None:
    """``tail`` and ``tailed``, added to an index written before them without rebuilding it. ``tailed`` names the document
    state each page's pieces were cut from: a process still running the code before them can rewrite a page, or hand its
    id to another, and never touch ``tail``, so a piece counts only while its row here matches the page's ``docs`` row."""
    _create_fts(conn, "tail")
    conn.execute("CREATE TABLE IF NOT EXISTS tailed (id INTEGER PRIMARY KEY, doc_key TEXT NOT NULL, "
                 "mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL, cut TEXT NOT NULL)")


def _insert_tail(conn, doc_id: int, doc_key: str, f, name: str, aliases: list[str], text: str) -> None:
    """The pieces of a page (or backlog item) past its own row, each under the page's names, so "<name> <word of a late
    fact>" meets in one row. Its tags stay in its own row (a hub holds over a thousand)."""
    if f.size <= BODY_CHARS:
        return   # the file itself is shorter than the row
    conn.executemany("INSERT INTO tail(rowid, title, aliases, body) VALUES (?, ?, ?, ?)",
                     [((doc_id << ROW_BITS) | n, name, " ".join(aliases[:8]), piece)
                      for n, piece in enumerate(tail_pieces(text), start=1)])
    conn.execute("INSERT OR REPLACE INTO tailed(id, doc_key, mtime_ns, size, cut) VALUES (?, ?, ?, ?, ?)",
                 (doc_id, doc_key, f.mtime_ns, f.size, _TAIL_CUT))


def _str_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v or "").strip()]


def _float(value) -> float:
    # A hand-edited `confidence: high` must not cost the page its row.
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _insert_doc(conn, doc_key: str, kind: str, ref: str, f, meta: dict) -> int:
    cur = conn.execute(
        "INSERT INTO docs(doc_key, kind, ref, mtime_ns, size, meta) VALUES (?, ?, ?, ?, ?, ?)",
        (doc_key, kind, ref, f.mtime_ns, f.size, json.dumps(meta, default=str)),
    )
    return int(cur.lastrowid)


def _index_entity(conn, doc_key: str, f, fm: dict, body: str) -> None:
    ref = f.path.stem
    prose = strip_claims_block(body)
    etype = str(fm.get("type", "concept") or "concept")
    name = str(fm.get("name") or ref.replace("-", " ").title())
    aliases = _str_list(fm.get("aliases"))
    tags = _str_list(fm.get("tags"))
    meta = {
        "name": name,
        "type": etype,
        "status": str(fm.get("status", "active") or "active"),
        "confidence": _float(fm.get("confidence")),
        "summary": summarize(prose) or "",
        "aliases": aliases[:8],
        "tags": tags[:8],
    }
    if meta["status"] == "dropped":
        # `dropped` = user-dismissed, never resurfaced (the status lifecycle).
        # The docs row keeps the file's stamp, so the page is not re-read on
        # every freshness check, but no FTS row and no claim is written: it
        # can never match, and never inflates a `totals` count (G136 R7/R11).
        _insert_doc(conn, doc_key, "media" if etype == "media" else "entity", ref, f, meta)
        return
    if etype == "media":
        media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
        # Paper metadata in the shape Track F writes (R7 §4: `paper:
        # {arxiv_id, doi, title, authors[]}`), read tolerantly so a paper
        # page is searchable by author or id the moment it exists.
        paper = fm.get("paper") if isinstance(fm.get("paper"), dict) else {}
        authors = _str_list(paper.get("authors"))
        ids = [str(paper.get(k) or "").strip() for k in ("arxiv_id", "doi")]
        site = str(media.get("site") or "")
        channel = str(media.get("channel") or "")
        meta.update(
            site=site,
            channel=channel,
            media_type=str(media.get("media_type") or ""),
            origin=str(fm.get("origin") or ""),
            saved_at=save_dates.page_day(fm) or "",
            authors=authors[:6],
            paper=bool(paper) or str(media.get("kind") or "") == "paper",
        )
        # G259: why the person saved it, in their words (the reason they gave, the line of theirs that holds the
        # link): searched beside the title, and the snippet a hit shows when nothing else of the page matches.
        from api.services import saved_join

        reason = saved_join.page_reason(f.path.parent.parent, fm)
        if reason:
            meta["reason"] = reason
            from api.services.saved_why import REJECT_LINE

            if reason.startswith(REJECT_LINE):
                # 2026-12-05: a save he marked "Not for me" (its reason line starts so); Find ranks it below a like.
                meta["stance"] = "reject"
        doc_id = _insert_doc(conn, doc_key, "media", ref, f, meta)
        conn.execute(
            "INSERT INTO med(rowid, title, aliases, keywords, body) VALUES (?, ?, ?, ?, ?)",
            (
                doc_id << ROW_BITS,
                name,
                " ".join([*aliases, *authors, *[i for i in ids if i], *([reason] if reason else [])]),
                " ".join(x for x in [*tags, site, channel, meta["media_type"], str(media.get("provider") or "")] if x),
                prose[:BODY_CHARS],
            ),
        )
        _insert_tail(conn, doc_id, doc_key, f, name, aliases, prose)
    else:
        doc_id = _insert_doc(conn, doc_key, "entity", ref, f, meta)
        conn.execute(
            "INSERT INTO ent(rowid, title, aliases, keywords, body) VALUES (?, ?, ?, ?, ?)",
            (doc_id << ROW_BITS, name, " ".join(aliases), " ".join(tags), prose[:BODY_CHARS]),
        )
        _insert_tail(conn, doc_id, doc_key, f, name, aliases, prose)
    # Claims — every one, superseded included (R3 P4: history is searchable
    # here even though the vector claims index holds current claims only).
    # Every BELIEF, that is: a withdrawal record (G140 Q-R5) is skipped, or a
    # `/search` hit named with the agent's reason rendered under "Beliefs"
    # (final review). The row number stays the fence position, so skipping
    # one never renumbers the claims after it.
    for n, claim in enumerate(parse_claims(body)[:MAX_ROWS_PER_DOC], start=1):
        text = (claim.text or "").strip()
        if not text or is_record(claim):
            continue
        spans = [e for e in claim.evidence if e.is_span()]
        payload = claim_payload(claim)
        rowid = (doc_id << ROW_BITS) | n
        conn.execute(
            "INSERT INTO clm(rowid, title, aliases, keywords, payload) VALUES (?, ?, ?, ?, ?)",
            (rowid, text, name, f"{claim.predicate} {claim.object}".strip(), json.dumps(payload, default=str)),
        )
        if claim.id:
            conn.execute("INSERT OR REPLACE INTO claim_ref(claim_id, row) VALUES (?, ?)", (claim.id, rowid))
        for ev in spans:
            conn.execute(
                "INSERT INTO claim_evidence(row, episode, s, e, kind, hash) VALUES (?, ?, ?, ?, ?, ?)",
                (rowid, ev.episode, ev.start, ev.end, ev.kind, ev.hash),
            )


def claim_payload(claim) -> dict:
    """The same claim metadata for indexing and read-time freshness checks."""
    spans = [e for e in claim.evidence if e.is_span()]
    first = spans[0] if spans else (claim.evidence[0] if claim.evidence else None)
    return {
        "id": claim.id, "predicate": claim.predicate, "object": claim.object,
        "confidence": _float(claim.confidence), "valid_from": claim.valid_from,
        "valid_to": claim.valid_to, "superseded_by": claim.superseded_by,
        "expected_end": claim.expected_end, "observer": claim.observer,
        "evidence": first.to_dict() if first else None,
        "status": claim.status if is_event(claim) else None,
        # The Projects list's reverse layer keeps page-to-page claims only (2026-10-19). Added without a schema
        # bump: a page indexed before carries no kind until its next edit, and the reader says what that means.
        "object_kind": claim.object_kind,
        "unsure": claim.unsure,   # `claims.unsure_note`; a page indexed before the mark existed holds none to miss
    }


def words_of_meta(fm: dict) -> dict:
    """Whose words an episode holds, as its index row keeps it: the declared kind, a save's or an agent's note's, and the
    turns another agent typed as a list (`evidence.AgentTurns` says which only as an object)."""
    override = authorship.of(fm)
    if isinstance(override, evidence.AgentTurns):
        return {"evidence_kind": "", "typed_by_agent": sorted(override.starts)}
    return {"evidence_kind": override or ""}


def _index_episode(conn, doc_key: str, f, fm: dict, body: str) -> None:
    if fm.get(evidence.LOCKED_NOTE_KEY):
        return   # G234: a retired locked note is in no index
    if window_join.kept_in(fm):
        return   # G255: a relayed copy folded into its window episode, whose words are indexed there
    if str(fm.get("origin") or "") == "book-scan":
        return   # G233: a scan is an act whose subject is the book; a search finds the book's page (its ISBN is an alias)
    ref = f.path.stem  # the evidence doc id (G118 R3) — the file stem, not `fm["id"]`
    meta = {
        "title": sensitive_titles.title_shown(str(fm.get("title") or "").strip(), fm),
        "harness": str(fm.get("harness") or "").strip(),
        "origin": str(fm.get("origin") or "").strip(),
        # The same identity rule as session_stats._group (G48).
        "conversation_id": (
            str(fm.get("session_id") or "").strip() or str(fm.get("source_id") or "").strip()
        ),
        "timestamp": str(fm.get("timestamp") or ""),
        "hash": evidence.body_hash(body),
        # R-LS7: a folder file's declared authorship (or a saved item's, `authorship.of`), so a hit's kind is the
        # same `evidence.kind_for` answer a stored span carries.
        **words_of_meta(fm),
    }
    if not fm.get("processed") and not history_index.is_index_only(fm):
        meta["unread"] = True   # G207: waiting for Sleep, `Reader.unread_episodes`
    if history_index.is_index_only(fm):
        meta["index_only"] = True   # ruling 30: a record to look up — Ask's search leg neither counts nor shows it
    if history_index.is_pageless_save(fm) and not fm.get("media_entity_id"):
        meta["saved_no_page"] = True   # ruling 62: a tab group, found by `saved_lookup` from its passages
    if site := _saved_site(fm):
        meta["site"] = site   # a saved link's own site key: its row's mark (owner 2026-10-20, review of #372)
    gaps = evidence.gap_ranges(fm, body)
    if gaps:
        meta["gaps"] = [list(g) for g in gaps]   # gate B2: the episode's own record, for a hit's kind
    doc_id = _insert_doc(conn, doc_key, "episode", ref, f, meta)
    conn.execute(
        "INSERT INTO epi(rowid, title, keywords) VALUES (?, ?, ?)",
        (doc_id << ROW_BITS, meta["title"], " ".join(x for x in (meta["harness"], meta["origin"]) if x)),
    )
    # Gate B2 (G110): a captured session's dropped-middle marker is blanked to
    # spaces — same offsets, so the rows still tile the body, but its words are
    # never indexed as anyone's (no schema bump: no index predates the marker).
    text = evidence.mask_gaps(body, gaps)
    for n, (s, e) in enumerate(passage_spans(body)[:MAX_ROWS_PER_DOC], start=1):
        conn.execute(
            "INSERT INTO pas(rowid, body, pairs, s, e) VALUES (?, ?, ?, ?, ?)",
            ((doc_id << ROW_BITS) | n, text[s:e], " ".join(text_fold.unspaced_pairs(text_fold.fold(text[s:e]))), s, e),
        )


def _saved_site(fm: dict) -> str | None:
    """The site key a saved link's episode is marked with — the Waiting row's and the Reader header's one rule
    (`channel_items.saved_episode_url` → `reading_hosts.mark_key`), else None. Read from the episode's own
    frontmatter, so a rebuild derives the same answer. Imported here: `channel_items` reads half the services."""
    from api.services import channel_items, reading_hosts

    url = channel_items.saved_episode_url(fm)
    return reading_hosts.mark_key(url) if url else None


def _index_inbox(conn, doc_key: str, f, fm: dict, body: str) -> None:
    ref = f.path.stem
    kind = str(fm.get("kind", "decay") or "decay")
    entity_id = str(fm.get("entity_id") or "")
    entity_name = str(fm.get("entity_name") or "")
    question = str(fm.get("question") or "").strip()
    if not question and kind == "decay":
        # Decay is SERVED as a question and never written as one (G115 R5);
        # index the served words, from the one function that composes them.
        question = inbox_questions.decay_question(entity_name or entity_id, None, str(date.today()))["question"]
    title = question or str(fm.get("title") or entity_name or "")
    meta = {
        "question": title,
        "kind": kind,
        "entity_id": entity_id,
        "entity_name": entity_name,
        "status": str(fm.get("status", "pending") or "pending"),
        "priority": _float(fm.get("priority")),
        "remind_after": str(fm.get("remind_after") or "") or None,
        # G209: a question about two names is about the other page as well.
        **({"other_id": str(fm.get("merge_target_hint") or "")} if fm.get("detected") == "two_names" else {}),
    }
    # G61 phase 2 S0 (R-AC23): the served hint, derived at index time — only a
    # conflict derives one, so only a conflict reads its subject page (an inbox
    # of thousands of decay items costs no extra parse). A source added later
    # reaches this row at the next rebuild.
    sources = fact_sources.list_sources(f.path.parents[1], entity_id) if kind == "conflict" else None
    hint = fact_sources.served_hint(fm, sources) or ""
    doc_id = _insert_doc(conn, doc_key, "inbox", ref, f, meta)
    conn.execute(
        "INSERT INTO inb(rowid, title, aliases, keywords, body) VALUES (?, ?, ?, ?, ?)",
        (
            doc_id << ROW_BITS,
            title,
            entity_name,
            " ".join(x for x in (kind, str(fm.get("predicate") or "")) if x),
            hint,
        ),
    )


def _backlog_text(body: str) -> str:
    """The words of an item: its description, then its notes."""
    from api.services import backlog

    description, notes = backlog.parse_body(body)
    return "\n".join([description, *(n[2] for n in notes)])


def _index_backlog(conn, doc_key: str, f, fm: dict, body: str) -> None:
    """G150 (R-B25): an item is found by its title, by its id (so "RAP3" or
    "G13" lands on it), by its project, state and triage, and by the words of
    its description and notes. `ref` is `<project>/<id>` — the address the
    palette opens."""
    project, iid = doc_key.split("/")[1], f.path.stem
    meta = {"id": iid, "project": project, "title": str(fm.get("title") or iid),
            "status": str(fm.get("status") or "open"), "triage": str(fm.get("triage") or "") or None,
            "updated": str(fm.get("updated") or fm.get("created") or "")[:10] or None}
    text = _backlog_text(body)
    doc_id = _insert_doc(conn, doc_key, "backlog", f"{project}/{iid}", f, meta)
    conn.execute(
        "INSERT INTO blg(rowid, title, aliases, keywords, body) VALUES (?, ?, ?, ?, ?)",
        (doc_id << ROW_BITS, meta["title"], iid,
         " ".join(x for x in (project, meta["status"], meta["triage"]) if x), text[:BODY_CHARS]),
    )
    _insert_tail(conn, doc_id, doc_key, f, meta["title"], [iid], text)


_INDEXERS = {"entities": _index_entity, "episodes": _index_episode, "inbox": _index_inbox,
             "backlog": _index_backlog}


def _index_doc(conn, doc_key: str, f) -> bool:
    """Index one file inside a savepoint: a page that cannot be read or
    indexed is skipped with its partial rows rolled back — one odd file never
    costs the whole build (and never loops a rebuild on every request).
    True when the file now has a ``docs`` row."""
    try:
        parsed = markdown_parser.parse(f.path)
    except Exception as exc:
        logger.warning(f"search_index: skipping unreadable {doc_key}: {type(exc).__name__}")
        return False
    conn.execute("SAVEPOINT doc")
    try:
        _INDEXERS[doc_key.split("/", 1)[0]](conn, doc_key, f, parsed.frontmatter or {}, parsed.body)
    except Exception as exc:
        conn.execute("ROLLBACK TO doc")
        logger.warning(f"search_index: skipping {doc_key}: {type(exc).__name__}")
    conn.execute("RELEASE doc")
    return conn.execute("SELECT 1 FROM docs WHERE doc_key = ?", (doc_key,)).fetchone() is not None


def _delete_doc(conn, doc_key: str) -> bool:
    """True when the file had rows (they are gone now)."""
    # By doc_key, read inside the transaction — never by a cached id — so two
    # processes refreshing the same file can never leave duplicate rows.
    row = conn.execute("SELECT id FROM docs WHERE doc_key = ?", (doc_key,)).fetchone()
    if row is None:
        return False
    lo = int(row[0]) << ROW_BITS
    hi = lo | MAX_ROWS_PER_DOC
    for table in _FTS_COLUMNS:
        conn.execute(f"DELETE FROM {table} WHERE rowid BETWEEN ? AND ?", (lo, hi))
    conn.execute("DELETE FROM claim_ref WHERE row BETWEEN ? AND ?", (lo, hi))
    conn.execute("DELETE FROM claim_evidence WHERE row BETWEEN ? AND ?", (lo, hi))
    conn.execute("DELETE FROM tailed WHERE id = ?", (row[0],))
    conn.execute("DELETE FROM docs WHERE id = ?", (row[0],))
    return True


def _write(db: Path, fn) -> None:
    conn = _open(db)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            fn(conn)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


#: The documents `tail` holds pieces of, by `docs.kind`.
_TAIL_KINDS = ("entity", "media", "backlog")
#: A `docs` row whose pieces are current: cut from the same state of the same file.
_TAIL_CURRENT = "t.id = d.id AND t.doc_key = d.doc_key AND t.mtime_ns = d.mtime_ns AND t.size = d.size"
_FILL_BATCH = 25


def _has_tail(conn) -> bool:
    return conn.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('tail', 'tailed')").fetchone()[0] == 2


def _tails_owed(db: Path) -> tuple[list[tuple[int, str, int, int]], list[int]]:
    """``(owed, stray)``: the ``docs`` rows long enough to have pieces whose pieces were never cut, or cut from another
    state or by another rule; and the ids whose pieces belong to no document any more."""
    kinds = ",".join(f"'{k}'" for k in _TAIL_KINDS)
    conn = _open(db)
    try:
        if not _has_tail(conn):
            return conn.execute(f"SELECT id, doc_key, mtime_ns, size FROM docs WHERE size > {BODY_CHARS} "
                                f"AND kind IN ({kinds})").fetchall(), []
        owed = conn.execute(
            f"SELECT d.id, d.doc_key, d.mtime_ns, d.size FROM docs d LEFT JOIN tailed t ON {_TAIL_CURRENT} AND t.cut = ? "
            f"WHERE d.size > {BODY_CHARS} AND d.kind IN ({kinds}) AND t.id IS NULL", (_TAIL_CUT,)).fetchall()
        stray = [i for (i,) in conn.execute(
            f"SELECT t.id FROM tailed t LEFT JOIN docs d ON {_TAIL_CURRENT} WHERE d.id IS NULL")]
        return owed, stray
    finally:
        conn.close()


def _tail_source(memory_path: Path, doc_key: str, stamp: tuple[int, int]):
    """``(file, name, aliases, text)`` a document's pieces are cut from, or ``None`` when the file moved since the index
    read it (the next refresh cuts them with the rest of the page)."""
    subdir, filename = doc_key.rsplit("/", 1)
    f = bank_index.file(memory_path, subdir, filename)
    if f is None or (f.mtime_ns, f.size) != stamp:
        return None
    parsed = markdown_parser.parse(f.path, ledger=False, facts=True)
    fm = parsed.frontmatter or {}
    if subdir.split("/", 1)[0] == BACKLOG_SUBDIR:
        return f, str(fm.get("title") or f.path.stem), [f.path.stem], _backlog_text(parsed.body)
    text = "" if fm.get("status") == "dropped" else strip_claims_block(parsed.body)
    return f, _page_name(f.path.stem, fm), _str_list(fm.get("aliases")), text


def fill_tails(memory_path: Path) -> int:
    """Cut the pieces of every long page an index holds without them, and return how many pages that was: how an index
    written before ``tail`` gets it. Only those pages are read, a few at a time in transactions of their own, so the
    index answers as it did until each lands. Normally nothing is owed and this is one query. Never raises."""
    memory_path = Path(memory_path)
    db = db_path(memory_path)
    if not db.exists():
        return 0
    state = _state(memory_path)
    with state.filling:
        return _fill_tails(memory_path, db, state)


def _fill_tails(memory_path: Path, db: Path, state: _BankState) -> int:
    done = 0
    try:
        owed, stray = _tails_owed(db)
        for i in range(0, max(len(owed), 1 if stray else 0), _FILL_BATCH):
            batch = []
            for doc_id, doc_key, mtime_ns, size in owed[i:i + _FILL_BATCH]:
                try:
                    source = _tail_source(memory_path, doc_key, (mtime_ns, size))
                except Exception as exc:  # noqa: BLE001 - one odd page never costs the others theirs
                    logger.warning(f"search_index: no pieces for {doc_key}: {type(exc).__name__}")
                    continue
                if source is not None:
                    batch.append((doc_id, doc_key, source))

            def apply(conn, batch=batch, gone=stray if i == 0 else ()):
                _ensure_tail(conn)
                for doc_id in (*gone, *(row[0] for row in batch)):
                    lo = int(doc_id) << ROW_BITS
                    conn.execute("DELETE FROM tail WHERE rowid BETWEEN ? AND ?", (lo, lo | MAX_ROWS_PER_DOC))
                    conn.execute("DELETE FROM tailed WHERE id = ?", (doc_id,))
                for doc_id, doc_key, (f, name, aliases, text) in batch:
                    if conn.execute("SELECT 1 FROM docs WHERE id = ? AND doc_key = ? AND mtime_ns = ? AND size = ?",
                                    (doc_id, doc_key, f.mtime_ns, f.size)).fetchone():
                        _insert_tail(conn, doc_id, doc_key, f, name, aliases, text)

            with state.lock:
                _write(db, apply)
            done += len(batch)
    except (sqlite3.Error, OSError) as exc:
        logger.debug(f"search_index: long pages' pieces deferred ({type(exc).__name__})")
    if done:
        logger.info(f"search_index: {done} long page(s) now searched to the end")
    return done


def _full_build(memory_path: Path, state: _BankState) -> int:
    db = db_path(memory_path)
    # Excluded BEFORE the file can exist: the order is the whole rail (G99a).
    bank_registry.ensure_derived_excluded(memory_path)
    files = _scan(memory_path)
    written: dict[str, str] = {}

    def build(conn):
        for table in (*_FTS_COLUMNS, "claim_ref", "claim_evidence", "tailed", "docs", "meta"):
            conn.execute(f"DROP TABLE IF EXISTS {table}")
        _create_schema(conn)
        for doc_key, f in _ordered(files):
            _index_doc(conn, doc_key, f)
        conn.execute("INSERT INTO meta(key, value) VALUES ('schema', ?)", (_schema_tag(),))
        written["generation"] = _new_generation(conn)

    def attempt():
        conn = _open(db)
        try:
            conn.execute("PRAGMA journal_mode=WAL").fetchone()
        finally:
            conn.close()
        _write(db, build)

    try:
        attempt()
    except sqlite3.OperationalError:
        raise  # locked or busy: a real, valid file — never discard it
    except sqlite3.DatabaseError:
        # Not a database, or damaged: disposable means start over.
        _discard_files(db)
        attempt()
    state.stamps = {k: (f.mtime_ns, f.size) for k, f in files.items()}
    state.generation = written.get("generation")
    state.checked_at = time.monotonic()
    logger.info(f"search_index: rebuilt ({len(files)} documents)")
    return len(files)


def _pages_of_saves(memory_path: Path, changed: dict) -> dict:
    """G259: a saved link's page is searched by its save's reason (``saved_join.page_reason``), which lives on the save's
    episode. When that episode moved, its page is indexed again with it: ``{doc_key: IndexedFile}`` of those pages."""
    out: dict = {}
    for doc_key, f in changed.items():
        if not doc_key.startswith(private_store.REL_PREFIX):
            continue
        fm = getattr(f, "frontmatter", None) or {}
        page = str(fm.get("media_entity_id") or "")
        if not page or doc_key in out or not (fm.get("said_with") or fm.get("saved_why")):
            continue
        key = f"entities/{page}.md"
        if key not in changed:
            g = bank_index.file(memory_path, "entities", f"{page}.md")
            if g is not None:
                out[key] = g
    return out


def _refresh(memory_path: Path, state: _BankState, changed: dict, removed: list[str]) -> None:
    """Apply a diff in one write transaction.

    A removal is re-checked against the disk inside the transaction: a page that exists and reads by
    then (another process created it after this one listed) keeps its rows — deleting them would leave a
    live page unsearchable until its next edit. And when another process wrote the index since this one
    loaded its stamps (the ``generation`` moved), the stamps are re-read from the file after the write,
    so this process never trusts its own copy over rows someone else changed."""
    out: dict = {}
    listings: dict[str, dict] = {}
    changed = {**changed, **_pages_of_saves(memory_path, changed)}

    def on_disk(doc_key: str) -> bool:
        # Exactly this name, case included, in a listing taken now: a stat of the old name succeeds on a
        # case-insensitive volume (APFS) after a case-only rename, and would keep the old rows forever.
        subdir, name = doc_key.rsplit("/", 1)
        if subdir not in listings:
            listings[subdir] = bank_index.stamps(memory_path, subdir, fresh=True)
        return name in listings[subdir] and bank_index.file(memory_path, subdir, name) is not None

    def apply(conn):
        _ensure_tail(conn)
        generation = _generation_in(conn)
        foreign = generation != state.generation
        wrote = False
        for doc_key in removed:
            if not on_disk(doc_key):
                wrote = _delete_doc(conn, doc_key) or wrote
        for doc_key in changed:
            wrote = _delete_doc(conn, doc_key) or wrote
        for doc_key, f in _ordered(changed):
            wrote = _index_doc(conn, doc_key, f) or wrote
        # A write that changed no row keeps the generation: a file that fails to index (no row) would
        # otherwise have two processes take turns re-reading each other's stamps and retrying it.
        out["generation"] = _new_generation(conn) if wrote else generation
        if foreign:
            out["stamps"] = _stamps_in(conn)

    _write(db_path(memory_path), apply)
    # The file's rows when someone else wrote it since this process loaded them, else this process's own.
    stamps = dict(out["stamps"]) if "stamps" in out else dict(state.stamps or {})
    for doc_key in removed:
        stamps.pop(doc_key, None)
    for doc_key, f in changed.items():
        # Recorded even when it did not index: one odd file is tried once per stamp, never per check.
        stamps[doc_key] = (f.mtime_ns, f.size)
    state.stamps = stamps
    state.generation = out["generation"]
    state.checked_at = time.monotonic()


# --- freshness ----------------------------------------------------------------


def _is_bank(memory_path: Path) -> bool:
    return (memory_path / "entities").is_dir() or private_store.folder(memory_path).is_dir()


def ensure_fresh(
    memory_path: Path, *, wait: bool = False, max_age_s: float | None = None, _raise: bool = False
) -> str:
    """Bring the index up to date with the markdown; return its state.

    ``"ready"`` — the index matches the files (within ``max_age_s``);
    ``"stale"`` — served as-is while a background worker catches up (a bulk
    change, or a builder holds the lock); ``"building"`` — no usable index
    yet, a background build started (callers fall back to ``bank_index``);
    ``"unavailable"`` — no FTS5, not a bank, or an error (logged, never
    raised: the index must never be the reason a request fails).

    ``wait=True`` (Sleep, the background worker, tests) does all the work
    inline instead of deferring any of it. ``_raise`` (for :func:`refresh`)
    lets a failure propagate instead of reading as ``"unavailable"``.
    """
    memory_path = Path(memory_path)
    if not fts5_available() or not _is_bank(memory_path):
        return "unavailable"
    state = _state(memory_path)
    db = db_path(memory_path)
    ttl = STALENESS_TTL_S if max_age_s is None else max_age_s
    try:
        if not db.exists():
            state.stamps = None
        if state.stamps is None:
            state.stamps, state.generation = _load_state(db)
        if state.stamps is None:
            if not wait:
                _spawn(memory_path, state)
                return "building"
            with state.lock:
                if state.stamps is None or not db.exists():
                    state.stamps, state.generation = _load_state(db)
                    if state.stamps is None:
                        _full_build(memory_path, state)
            fill_tails(memory_path)
            return "ready"
        if not state.tails_checked and not _AS_IS.get():
            # Once a process: an index from before `tail`, or one such a process wrote to since, gets its long pages'
            # pieces off the caller's thread. Search answers as it did until they land.
            state.tails_checked = True
            if wait:
                fill_tails(memory_path)
            else:
                with contextlib.suppress(sqlite3.Error):   # a damaged file is the readers' to repair
                    if any(_tails_owed(db)):
                        _spawn(memory_path, state)
        if time.monotonic() - state.checked_at < ttl:
            return "ready"
        if _AS_IS.get() and not wait:
            deferred = _DEFERRED.get()
            if deferred is not None:
                deferred.append(memory_path)
            else:
                _spawn(memory_path, state)
            return "stale"
        if not state.checking.acquire(blocking=wait):
            return "stale"   # another caller is walking the bank for this check right now: never a second walk beside it
        try:
            return _check(memory_path, state, db, wait)
        finally:
            state.checking.release()
    except Exception as exc:
        if _raise:
            raise
        logger.warning(f"search_index: freshness check failed ({type(exc).__name__}: {exc})")
        return "unavailable"


def _watch_mark(memory_path: Path) -> tuple | None:
    """What says nothing in the bank moved: the running bank watcher's identity and event count, and this process's
    own write count (`local_writes`, so a write here never waits on the OS to report it). ``None`` without a watcher."""
    from api.services import bank_watch, local_writes

    watch = bank_watch.running(memory_path)
    if watch is None:
        return None
    return watch.generation, watch.seq, local_writes.current()


def _check(memory_path: Path, state: _BankState, db: Path, wait: bool) -> str:
    """The walk half of :func:`ensure_fresh`, under ``state.checking``."""
    from api.services import bank_watch

    mark = _watch_mark(memory_path)   # read BEFORE anything is listed: a change during the walk moves it
    if (mark is not None and mark == state.watch_mark and time.monotonic() - state.walked_at < bank_watch.FALLBACK_S
            and _read_generation(db) == state.generation):
        # Speed 2026-12-04: no file event, no write here and no other process's index write since the last walk
        # found the index current: the bank is as that walk saw it (`sync_ticker`'s rule for the stream's walk).
        state.checked_at = time.monotonic()
        return "ready"
    if _read_generation(db) != state.generation:
        # Another process wrote the index since these stamps were loaded: its rows, not this
        # process's memory of them, are what the diff must compare with (a row someone deleted
        # is re-indexed, never trusted as present). Loaded BEFORE `_diff` lists the files.
        loaded, generation = _load_state(db)
        if loaded is not None:
            state.stamps, state.generation = loaded, generation
    changed, removed = _diff(memory_path, state.stamps)
    if not changed and not removed:
        state.checked_at = time.monotonic()
        state.watch_mark, state.walked_at = mark, state.checked_at
        return "ready"
    if not wait and len(changed) + len(removed) > INLINE_REFRESH_LIMIT:
        _spawn(memory_path, state)
        return "stale"
    # Never queue a keystroke behind a build: a busy lock means "serve
    # what is there" (the builder will leave it fresh).
    if not state.lock.acquire(blocking=wait):
        return "stale"
    try:
        changed, removed = _diff(memory_path, state.stamps)
        if changed or removed:
            _refresh(memory_path, state, changed, removed)
        else:
            state.checked_at = time.monotonic()
            state.watch_mark, state.walked_at = mark, state.checked_at
    finally:
        state.lock.release()
    return "ready"


def rebuild(memory_path: Path) -> int:
    """Full rebuild — the repair path (:func:`refresh` falls back to it, and
    the tests and maintenance call it). Raises on failure."""
    memory_path = Path(memory_path)
    if not fts5_available() or not _is_bank(memory_path):
        return 0
    state = _state(memory_path)
    with state.lock:
        return _full_build(memory_path, state)


def rebuild_fresh(memory_path: Path) -> int:
    """G235: a full rebuild on a NEW file. ``DROP TABLE`` frees pages without clearing them, so words the person removed
    would stay readable in the old file until SQLite reused the space. Derived and disposable, so the file simply goes;
    a reader's open handle keeps its old view only until its query ends."""
    memory_path = Path(memory_path)
    if not fts5_available() or not _is_bank(memory_path):
        return 0
    state = _state(memory_path)
    with state.lock:
        _discard_files(db_path(memory_path))
        state.stamps = None
        state.generation = None
        return _full_build(memory_path, state)


def refresh(memory_path: Path) -> str:
    """Sleep's call, beside the vector index: bring the file up to date
    incrementally — only the documents whose ``(mtime, size)`` stamp moved are
    re-indexed, the removed ones dropped — instead of rebuilding all of it.

    A missing, unreadable or schema-mismatched file still gets a full build
    (:func:`ensure_fresh`'s cold path), and a damaged one is discarded and
    rebuilt: the index is derived and disposable. A locked file raises, like
    :func:`rebuild`, so the cycle can record an index warning. Blocking — run
    it off the event loop. Returns the state ``ensure_fresh`` reports.
    """
    memory_path = Path(memory_path)
    try:
        state = ensure_fresh(memory_path, wait=True, max_age_s=0, _raise=True)
    except sqlite3.OperationalError:
        raise
    except sqlite3.DatabaseError as exc:
        logger.warning(f"search_index: refresh hit a damaged file ({exc}); rebuilding")
        rebuild(memory_path)
        return "ready"
    if state == "ready":
        fill_tails(memory_path)
        optimize_if_grown(memory_path)
    return state


#: G273: FTS5 adds a segment on every write and merges them only now and then, so an index kept up to date document by
#: document carries many partly dead segments (measured 2026-12-09 on a copy of the owner's bank: 304 MB, 213 MB after
#: ``'optimize'`` and a VACUUM, the same rows and answers). After Sleep's refresh, once the file has grown a quarter past
#: its size after the last optimize (or was never optimized), every table is merged into one segment and the file
#: vacuumed. About 8 s on that file; readers are never blocked (WAL), a writer waits on ``busy_timeout``.
OPTIMIZE_GROWTH = 1.25
OPTIMIZE_MIN_BYTES = 32 * 1024 * 1024


def optimize_if_grown(memory_path: Path, *, force: bool = False) -> bool:
    """Merge the index's segments and VACUUM when it grew past :data:`OPTIMIZE_GROWTH`; returns whether it did. Never
    raises: a busy or damaged file is left for the next refresh."""
    memory_path = Path(memory_path)
    db = db_path(memory_path)
    try:
        size = db.stat().st_size
    except OSError:
        return False
    if size < OPTIMIZE_MIN_BYTES and not force:
        return False
    state = _state(memory_path)
    if not state.lock.acquire(blocking=False):   # a build is running: next time
        return False
    try:
        conn = _open(db)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'optimized_size'").fetchone()
            if not force and row is not None and size < int(row[0]) * OPTIMIZE_GROWTH:
                return False

            def merge(c):
                for table in _FTS_COLUMNS:
                    if c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone():
                        c.execute(f"INSERT INTO {table}({table}) VALUES ('optimize')")

            _write(db, merge)
            conn.execute("VACUUM")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            after = db.stat().st_size
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('optimized_size', ?)", (str(after),))
            logger.info(f"search_index: optimized ({size // 1048576} MB -> {after // 1048576} MB)")
            return True
        finally:
            conn.close()
    except sqlite3.Error as exc:
        logger.debug(f"search_index: optimize deferred ({type(exc).__name__})")
        return False
    finally:
        state.lock.release()


def _background(memory_path: Path) -> None:
    ensure_fresh(memory_path, wait=True, max_age_s=0)
    fill_tails(memory_path)
    warm_reads(memory_path)


def warm_reads(memory_path: Path) -> None:
    """Fill what a prompt's note reads from whole-table scans (row counts, the unread conversations, the saved tab
    groups) off the request path, after the index caught up (ruling 86 (a)). Never raises."""
    try:
        from api.services import saved_lookup

        with Reader(memory_path) as reader:
            for table in ("pas", "clm", "med"):
                row_count(reader.conn, table, fresh=True)
            reader.unread_episodes()
            saved_lookup._saved_no_page(reader.conn)
            from api.services import hook_recall

            hook_recall.common_name_words(reader, memory_path, fresh=True)
        # Ruling 86 (d): the open questions' vectors, so a prompt can be read by meaning soon after launch.
        from api.services import question_meaning

        question_meaning.warm(memory_path)
    except Exception as exc:  # noqa: BLE001 — a warm cache is a nicety
        logger.debug(f"search_index: warm reads skipped ({type(exc).__name__})")


def _spawn(memory_path: Path, state: _BankState) -> None:
    with _STATES_LOCK:
        if state.worker is not None and state.worker.is_alive():
            return
        worker = threading.Thread(
            target=_background, args=(memory_path,), name="cicada-search-index", daemon=True
        )
        state.worker = worker
    worker.start()


@contextlib.contextmanager
def serving_as_is():
    """Within this block :func:`ensure_fresh` serves an index that exists as it is and leaves the catch-up to the
    background worker (one prompt's note, ruling 86 (a)). A missing index still starts its build."""
    token = _AS_IS.set(True)
    try:
        yield
    finally:
        _AS_IS.reset(token)


@contextlib.contextmanager
def deferring_catch_up():
    """Within this block a stale index served as it is (`serving_as_is`) is not caught up beside the answer; the banks
    it named are yielded, for :func:`catch_up` once the answer is out. A missing index still starts its build."""
    held: list = []
    token = _DEFERRED.set(held)
    try:
        yield held
    finally:
        _DEFERRED.reset(token)


def request_catch_up(memory_path: Path) -> None:
    """A read served something older than the index inside a prompt's note (`serving_as_is`): renew it in the
    background, after the answer when the caller defers (:func:`deferring_catch_up`), else at once. Never raises."""
    memory_path = _known_spelling(Path(memory_path))
    deferred = _DEFERRED.get()
    if deferred is not None:
        deferred.append(memory_path)
        return
    catch_up([memory_path])


def _known_spelling(memory_path: Path) -> Path:
    """The bank as this process already keys its state (a reader knows only the resolved file), so a renewal never
    starts a second state, and a second walk, for the same bank."""
    try:
        target = memory_path.resolve()
        with _STATES_LOCK:
            for key in _STATES:
                if Path(key).resolve() == target:
                    return Path(key)
    except OSError:
        pass
    return memory_path


def catch_up(paths) -> None:
    """Start the background catch-up for each bank a deferred answer named (one worker per bank, as ever)."""
    for memory_path in dict.fromkeys(Path(p) for p in paths):
        try:
            _spawn(memory_path, _state(memory_path))
        except Exception as exc:  # noqa: BLE001 — a late catch-up never costs the answer that went out
            logger.debug(f"search_index: deferred catch-up skipped ({type(exc).__name__})")


def warm_in_background(memory_path: Path) -> None:
    """Build or catch up off the caller's thread (lifespan, bank switch).
    Never raises, never blocks."""
    memory_path = Path(memory_path)
    if fts5_available() and _is_bank(memory_path):
        _spawn(memory_path, _state(memory_path))


def wait_idle(memory_path: Path, timeout: float = 30.0) -> bool:
    """Join the background worker, if any (tests and Sleep's hand-off)."""
    worker = _state(memory_path).worker
    if worker is not None:
        worker.join(timeout)
        return not worker.is_alive()
    return True


def pages_citing(memory_path: Path, episode_id: str) -> list[str] | None:
    """Pages holding a claim with a SPAN into `episode_id` (R-PJB20), sorted;
    `None` when no usable index answers."""
    if ensure_fresh(memory_path) not in ("ready", "stale"):
        return None
    try:
        with Reader(memory_path) as reader:
            rows = reader.claims_citing(episode_id)
            docs = reader.docs(sorted({doc_id for doc_id, *_ in rows}))
    except sqlite3.Error:
        return None
    return sorted({d.ref for d in docs.values()})


#: source-page-v3 — at most this many episodes answer one source's word search (newest written first): a source page
#: lists a page of rows, so a broader word is narrowed by typing more, never by a slower read.
EPISODE_WORDS_CAP = 2000


def episodes_with_words(memory_path: Path, q: str | None) -> set[str] | None:
    """The episodes whose title or words hold every token of ``q`` (prefix terms, AND) — the ids a source page's
    search widens its title match with (owner 2026-10-29: "searching and what comes from the sources"). Read off
    rowids, never a column; newest written first, capped at :data:`EPISODE_WORDS_CAP`. ``set()`` for a query with no
    usable token; ``None`` when no usable index answers (the caller then matches titles alone). The query is never
    logged or stored."""
    tokens = text_fold.query_tokens(q)
    if not tokens:
        return set()
    if ensure_fresh(memory_path) not in ("ready", "stale"):
        return None
    match = match_expression(tokens)
    sql = (
        f"SELECT DISTINCT d.ref FROM docs d JOIN (SELECT rowid >> {ROW_BITS} AS id FROM pas WHERE pas MATCH ?1 "
        f"UNION SELECT rowid >> {ROW_BITS} FROM epi WHERE epi MATCH ?1) m ON m.id = d.id "
        f"WHERE d.kind = 'episode' ORDER BY d.id DESC LIMIT ?2"
    )
    try:
        with Reader(memory_path) as reader:
            return {str(ref) for (ref,) in rows_at_once(reader.conn, "ref", sql, (match, EPISODE_WORDS_CAP))}
    except sqlite3.Error:
        return None


class _OneReader:
    """One lazily opened connection for one :func:`one_reader` block; a connection costs 0.9 ms (the schema is parsed
    again on each, measured at 4,700 pages)."""

    def __init__(self, memory_path: Path):
        self.memory_path = Path(memory_path)
        self._reader: Reader | None = None

    def reader(self) -> "Reader":
        if self._reader is None:
            self._reader = Reader(self.memory_path)
        return self._reader

    def close(self) -> None:
        if self._reader is not None:
            self._reader.close()


_ONE_READER: contextvars.ContextVar[_OneReader | None] = contextvars.ContextVar("search_index_one_reader", default=None)


@contextlib.contextmanager
def one_reader(memory_path: Path):
    """Within this block, :func:`episodes_naming_each` on this bank shares one read connection: a rebuild of the Inbox
    asks once per card. Opened only if something asks."""
    held = _OneReader(memory_path)
    token = _ONE_READER.set(held)
    try:
        yield
    finally:
        _ONE_READER.reset(token)
        held.close()


def episodes_naming_each(memory_path: Path, sides: tuple[list[str], ...], limit: int) -> list[str]:
    """The episodes holding a spelling of EVERY side (a title or any passage; the sides may sit in different passages),
    newest written first, at most ``limit``: one query off rowids, a side with no match costs nothing. A candidate list,
    prefix terms; the caller checks the words. The index as it is: this never builds, refreshes or starts a build. ``[]``
    when no usable index answers. The names are never logged or stored."""
    if not db_path(memory_path).exists():
        return []
    matches: list[str] = []
    for names in sides:
        spellings = [tokens for tokens in (text_fold.query_tokens(n) for n in names) if tokens]
        if not spellings:
            return []
        matches.append(" OR ".join(f"({match_expression(tokens)})" for tokens in spellings))
    held = " AND ".join(
        f"d.id IN (SELECT rowid >> {ROW_BITS} FROM pas WHERE pas MATCH ? UNION SELECT rowid >> {ROW_BITS} FROM epi WHERE epi MATCH ?)"
        for _ in matches)
    sql = f"SELECT d.ref FROM docs d WHERE d.kind = 'episode' AND {held} ORDER BY d.id DESC LIMIT ?"
    params = [m for match in matches for m in (match, match)] + [int(limit)]
    shared = _ONE_READER.get()
    try:
        if shared is not None and shared.memory_path == Path(memory_path):
            return [str(ref) for (ref,) in shared.reader().conn.execute(sql, params)]
        with Reader(memory_path) as reader:
            return [str(ref) for (ref,) in reader.conn.execute(sql, params)]
    except sqlite3.Error:
        return []


def pages_citing_many(memory_path: Path, episode_ids: list[str]) -> dict[str, list[str]] | None:
    """`pages_citing` for many episodes through ONE reader: `{episode: sorted
    page ids}`, every asked episode present (an uncited one maps to `[]`).
    A project read asks for every moment's episode at once (R-PJB9's bench).
    `None` when no usable index answers."""
    if not episode_ids:
        return {}
    if ensure_fresh(memory_path) not in ("ready", "stale"):
        return None
    out: dict[str, set[str]] = {ep: set() for ep in episode_ids}
    try:
        with Reader(memory_path) as reader:
            for i in range(0, len(episode_ids), 500):        # SQLite's bound-parameter ceiling
                chunk = episode_ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                rows = reader.conn.execute(
                    f"SELECT DISTINCT x.episode, d.ref FROM claim_evidence x "
                    f"JOIN docs d ON d.id = (x.row >> {ROW_BITS}) WHERE x.episode IN ({marks})", chunk)
                for ep, ref in rows:
                    out.setdefault(str(ep), set()).add(str(ref))
    except sqlite3.Error:
        return None
    return {ep: sorted(refs) for ep, refs in out.items()}


# --- every claim's object, per page -----------------------------------------------

#: bank path -> (the stamps it answered for, {doc_key: ((mtime_ns, size), ref, rows)}, the sorted answer). `rows` is
#: `((object, payload json), ...)` in fence order. Kept per page so a change re-reads only the pages it moved.
_CLAIM_ROWS: dict[str, tuple[dict, dict, list]] = {}
_CLAIM_ROWS_LOCK = threading.Lock()
#: Past this many moved pages one scan of the claim table beats a range read per page.
_CLAIM_ROWS_SCAN = 64


def claim_rows(memory_path: Path) -> list[tuple[str, tuple[tuple[str, str], ...]]] | None:
    """``[(subject page id, ((object, payload json), ...))]`` for every indexed claim, by page id, fence order.

    G141's reverse layer (§6.4, R-PJB19) resolves each object against the names it holds; this hands it every
    object at once instead of a MATCH over every project's name. That MATCH — one phrase per id and name, OR'ed —
    cost ~0.6 s per Projects list at 700 projects, after every change to the bank (2026-10-19). The rows are kept
    per page in this process and re-read only for a page whose stamp the index moved, so the read after one edit
    reads one page. ``None`` when no usable index answers (the caller falls back and says ``partial``); never
    raises. The payload stays JSON: a caller decodes only the rows it keeps."""
    memory_path = Path(memory_path)
    if ensure_fresh(memory_path) not in ("ready", "stale"):
        return None
    stamps = _state(memory_path).stamps or {}
    want = {k: v for k, v in stamps.items() if k.startswith("entities/")}
    key = str(memory_path)
    with _CLAIM_ROWS_LOCK:
        cached = _CLAIM_ROWS.get(key)
    if cached is not None and cached[0] == want:
        return cached[2]
    held = {k: v for k, v in (cached[1] if cached is not None else {}).items() if k in want}
    moved = [k for k, stamp in want.items() if (held.get(k) or (None,))[0] != stamp]
    try:
        with Reader(memory_path) as reader:      # one snapshot: the rows and the stamps they are filed under
            if len(moved) > _CLAIM_ROWS_SCAN:
                docs = {i: (k, (int(m), int(z)), str(r)) for i, k, m, z, r in reader.conn.execute(
                    "SELECT id, doc_key, mtime_ns, size, ref FROM docs "
                    "WHERE doc_key >= 'entities/' AND doc_key < 'entities0'")}
                rows: dict[int, list[tuple[str, str]]] = {}
                for rowid, obj, payload in reader.conn.execute(
                        "SELECT rowid, json_extract(payload, '$.object'), payload FROM clm ORDER BY rowid"):
                    rows.setdefault(int(rowid) >> ROW_BITS, []).append((str(obj or ""), str(payload or "{}")))
                held = {k: (stamp, ref, tuple(rows.get(i, ()))) for i, (k, stamp, ref) in docs.items()}
            else:
                for i in range(0, len(moved), 500):        # SQLite's bound-parameter ceiling
                    chunk = moved[i:i + 500]
                    found = reader.conn.execute(
                        f"SELECT id, doc_key, mtime_ns, size, ref FROM docs WHERE doc_key IN ({','.join('?' * len(chunk))})",
                        chunk).fetchall()
                    for doc_id, doc_key, m, z, ref in found:
                        lo = int(doc_id) << ROW_BITS
                        held[doc_key] = ((int(m), int(z)), str(ref), tuple(
                            (str(obj or ""), str(payload or "{}")) for obj, payload in reader.conn.execute(
                                "SELECT json_extract(payload, '$.object'), payload FROM clm "
                                "WHERE rowid BETWEEN ? AND ? ORDER BY rowid", (lo, lo | ((1 << ROW_BITS) - 1)))))
                    for doc_key in set(chunk) - {row[1] for row in found}:
                        held.pop(doc_key, None)        # stamped but not (yet) in this snapshot
    except sqlite3.Error:
        return None
    answer = [(ref, rows) for _doc_key, (_stamp, ref, rows) in sorted(held.items(), key=lambda kv: kv[1][1])]
    with _CLAIM_ROWS_LOCK:
        # Filed under the stamps the rows were read at: a page another writer moved in between reads as moved
        # next time, never as current.
        _CLAIM_ROWS[key] = ({k: v[0] for k, v in held.items()}, held, answer)
    return answer


# --- page names ---------------------------------------------------------------

# bank path -> (the listing it answered for, {filename: ((mtime_ns, size), name)}, the answer).
_NAMES: dict[str, tuple[dict, dict, dict]] = {}
_NAMES_LOCK = threading.Lock()


def _page_name(stem: str, fm: dict) -> str:
    """A page's display name — the rule :func:`_index_entity` stores, so both sources agree."""
    return str((fm or {}).get("name") or stem.replace("-", " ").title())


def _indexed_names(memory_path: Path) -> dict[str, tuple[tuple[int, int], str]]:
    """``{filename: (stamp, name)}`` for every entity page the index holds; ``{}`` when there is no
    usable index. Read-only: never creates, repairs or rebuilds the file."""
    db = db_path(memory_path)
    if not fts5_available() or not db.exists():
        return {}
    try:
        uri = db.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            if not row or row[0] != _schema_tag():
                return {}
            rows = conn.execute(
                "SELECT doc_key, mtime_ns, size, meta FROM docs WHERE doc_key >= 'entities/' AND doc_key < 'entities0'"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    out: dict[str, tuple[tuple[int, int], str]] = {}
    for doc_key, mtime_ns, size, meta in rows:
        filename = doc_key.split("/", 1)[1]
        if "/" in filename:
            continue
        try:
            name = json.loads(meta or "{}").get("name")
        except ValueError:
            continue
        if name:
            out[filename] = ((int(mtime_ns), int(size)), str(name))
    return out


def entity_names(memory_path: Path) -> dict[str, str | None]:
    """``{stem: name}`` for every page in ``entities/``, as the files say NOW (``None``: a page whose
    frontmatter cannot be read — it still has a stem).

    Name lookups (recall's one-hop links, a hub's members, ``recall_detail`` by name) used to read every
    page's frontmatter per name — 3,600 reads for each of eight names in a fresh process. This answers
    from one directory listing: a page whose ``(mtime_ns, size)`` matches what this process last read,
    or what the full-text index recorded, keeps that name; only a page that moved is parsed. So it is
    exact whether or not the index is fresh, and a missing or broken index only costs parses. The
    caller passes the active bank (the split-brain rule)."""
    memory_path = Path(memory_path)
    current = bank_index.stamps(memory_path, "entities")
    key = str(memory_path)
    with _NAMES_LOCK:
        cached = _NAMES.get(key)
    if cached is not None and cached[0] == current:
        return cached[2]  # nothing moved: the same dict, so a caller may key its own lookups on it
    held = dict(cached[1]) if cached is not None else {}
    moved = [n for n, stamp in current.items() if (held.get(n) or (None,))[0] != stamp]
    indexed = _indexed_names(memory_path) if len(moved) > 32 else {}
    for filename in moved:
        hit = indexed.get(filename)
        if hit is not None and hit[0] == current[filename]:
            held[filename] = hit
            continue
        f = bank_index.file(memory_path, "entities", filename)
        # Malformed (or gone since the listing): no name to match, remembered so it is not re-read.
        held[filename] = ((f.mtime_ns, f.size), _page_name(f.stem, f.frontmatter)) if f else (current[filename], None)
    held = {n: v for n, v in held.items() if n in current}
    names = {n[: -len(".md")]: name for n, (_stamp, name) in held.items()}
    with _NAMES_LOCK:
        _NAMES[key] = (current, held, names)
    return names


# --- reading ------------------------------------------------------------------


@dataclass(frozen=True)
class Doc:
    id: int
    kind: str
    ref: str
    meta: dict
    stamp: tuple[int, int] | None = None


#: How long a table's row count is reused (ruling 86 (a), 2026-12-01). ``count(*)`` walks a whole FTS5 table: about
#: 210 ms on a fresh connection to the owner-sized index and still ~25 ms warm, while every prefix lookup is ~1 ms. The
#: counts only feed a rarity weight, ``log(n / df)``, which a few new rows do not move, so the prompt path reads them
#: once in a while instead of on every message (the note's 300 ms budget timed out on 200 of 203 prompts on
#: 2026-12-01).
ROW_COUNT_TTL_S = 600.0
_ROW_COUNTS: dict[tuple[str, str], tuple[int, float]] = {}
_ROW_COUNTS_LOCK = threading.Lock()


def row_count(conn: sqlite3.Connection, table: str, *, clock=time.monotonic, fresh: bool = False) -> int:
    """``SELECT count(*) FROM <table>`` for an index connection, reused for :data:`ROW_COUNT_TTL_S` per file, and served
    whatever its age within a prompt's note (`serving_as_is`; the background worker renews it, `warm_reads`). For a
    rarity weight only: never a membership or an exact total. ``fresh`` counts now."""
    if table not in ("pas", "clm", "med", "ent", "cnv"):
        raise ValueError(f"not an index table: {table}")
    try:
        path = str(next((row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main"), "") or "")
    except sqlite3.DatabaseError:
        path = ""
    key = (path, table)
    now = clock()
    with _ROW_COUNTS_LOCK:
        hit = _ROW_COUNTS.get(key)
    if path and hit is not None and not fresh and (now - hit[1] < ROW_COUNT_TTL_S or _AS_IS.get()):
        return hit[0]
    n = int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
    if path:
        with _ROW_COUNTS_LOCK:
            _ROW_COUNTS[key] = (n, now)
    return n


def generation_of(conn: sqlite3.Connection) -> str | None:
    """The index's ``generation`` token through a reader's own connection: it changes with every write of the index, so
    a cache keyed by it is never stale."""
    try:
        return _generation_in(conn)
    except sqlite3.DatabaseError:
        return None


_UNREAD: dict[str, tuple[str, dict[int, str]]] = {}


class Reader:
    """One read connection for one search. Every method returns plain rows;
    ranking, fusion and wire shapes live in ``search_service``."""

    def __init__(self, memory_path: Path):
        # `mode=rw`: a reader must never CREATE the file (a plain connect
        # would leave an empty db behind if it vanished since ensure_fresh);
        # a missing file raises here and the caller falls back.
        self.path = str(db_path(memory_path).resolve())
        uri = db_path(memory_path).resolve().as_uri() + "?mode=rw"
        self.conn = sqlite3.connect(uri, uri=True, timeout=2.0, check_same_thread=False)
        self.conn.execute("PRAGMA query_only=ON")
        # Claim rows and document stamps must share one read snapshot.
        self.conn.execute("BEGIN")
        self._has_tail: bool | None = None

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Reader":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def ranked(self, table: str, match: str, limit: int, *, recent_first: bool = False) -> list[tuple[int, float]]:
        """``[(doc_id, bm25)]`` best first — bm25 is lower-is-better. With
        ``recent_first`` (prefix mode's passage leg) rows come newest-written
        first and bm25 is not computed at all: 0.4 ms instead of 33 ms for a
        two-letter prefix over 25k passages (measured)."""
        if recent_first:
            sql = f"SELECT rowid >> {ROW_BITS}, 0.0 FROM {table} WHERE {table} MATCH ? ORDER BY rowid DESC LIMIT ?"
        else:
            sql = (
                f"SELECT rowid >> {ROW_BITS}, bm25({table}, {WEIGHTS[table]}) AS r "
                f"FROM {table} WHERE {table} MATCH ? ORDER BY r LIMIT ?"
            )
        return [(int(i), float(r)) for i, r in self.conn.execute(sql, (match, int(limit)))]

    def count(self, table: str, match: str) -> int:
        return int(self.conn.execute(f"SELECT count(*) FROM {table} WHERE {table} MATCH ?", (match,)).fetchone()[0])

    def tails(self, match: str, words: list[str], kinds: tuple[str, ...], limit: int) -> list[tuple[int, int, float]]:
        """``[(doc_id, rowid of its best piece, bm25)]``, best first, of the documents ``match`` finds past their own row
        (``tail``), one row a document. ``words``: the query's, of which the piece's text must hold one itself, since
        every piece carries its page's names. bm25 here is over the pieces: it orders them, and compares with no other
        table's. ``[]`` on an index that has no pieces yet."""
        if not words or not self.has_tail:
            return []
        sql = (f"WITH p AS MATERIALIZED (SELECT rowid AS piece, rowid >> {ROW_BITS} AS doc, bm25(tail, {WEIGHTS['tail']}) AS r "
               f"FROM tail WHERE tail MATCH ?) "
               f"SELECT p.doc, p.piece, min(p.r) AS best FROM p JOIN docs d ON d.id = p.doc JOIN tailed t ON {_TAIL_CURRENT} "
               f"WHERE d.kind IN ({','.join('?' * len(kinds))}) GROUP BY p.doc ORDER BY best LIMIT ?")
        return [(int(d), int(piece), float(r)) for d, piece, r in
                self.conn.execute(sql, (_tail_match(match, words), *kinds, int(limit)))]

    def count_pages(self, table: str, kind: str, match: str, words: list[str]) -> int:
        """How many pages ``match`` finds in their own row of ``table`` or in a piece past it."""
        if not words or not self.has_tail:
            return self.count(table, match)
        sql = (f"SELECT count(*) FROM (SELECT rowid >> {ROW_BITS} AS doc FROM {table} WHERE {table} MATCH ? UNION "
               f"SELECT d.id FROM docs d JOIN tailed t ON {_TAIL_CURRENT} WHERE d.kind = ? AND d.id IN "
               f"(SELECT rowid >> {ROW_BITS} FROM tail WHERE tail MATCH ?))")
        return int(self.conn.execute(sql, (match, kind, _tail_match(match, words))).fetchone()[0])

    def words_held(self, table: str, rowids: list[int], words: list[str]) -> dict[int, int]:
        """``{rowid: how many of words (as word starts) that row holds}``; a row holding none is absent."""
        out: dict[int, int] = {}
        if not rowids:
            return out
        marks = ",".join("?" * len(rowids))
        for word in words:
            for (rowid,) in self.conn.execute(
                    # `+rowid`: one scan of the word's rows; without it SQLite runs the MATCH once for every rowid.
                    f"SELECT rowid FROM {table} WHERE {table} MATCH ? AND +rowid IN ({marks})", (f'"{word}"*', *rowids)):
                out[int(rowid)] = out.get(int(rowid), 0) + 1
        return out

    @property
    def has_tail(self) -> bool:
        if self._has_tail is None:
            self._has_tail = _has_tail(self.conn)
        return self._has_tail

    def tail_text(self, piece: int) -> str:
        row = self.conn.execute("SELECT body FROM tail WHERE rowid = ?", (int(piece),)).fetchone()
        return str(row[0] or "") if row else ""

    def count_episodes(self, match: str) -> int:
        """Distinct episodes matched by title OR passage — read off rowids,
        never a column (2 ms at a two-letter prefix, measured)."""
        sql = (
            f"SELECT count(*) FROM (SELECT rowid >> {ROW_BITS} FROM pas WHERE pas MATCH ?1 "
            f"UNION SELECT rowid >> {ROW_BITS} FROM epi WHERE epi MATCH ?1)"
        )
        return int(self.conn.execute(sql, (match,)).fetchone()[0])

    def passages(self, match: str, limit: int, *, recent_first: bool) -> list[tuple[int, int, int, int, float]]:
        """``[(rowid, doc_id, start, end, bm25)]`` for matching passages."""
        if recent_first:
            sql = (
                f"SELECT rowid, rowid >> {ROW_BITS}, s, e, 0.0 FROM pas WHERE pas MATCH ? "
                f"ORDER BY rowid DESC LIMIT ?"
            )
        else:
            sql = (
                f"SELECT rowid, rowid >> {ROW_BITS}, s, e, bm25(pas, {WEIGHTS['pas']}) AS r "
                f"FROM pas WHERE pas MATCH ? ORDER BY r LIMIT ?"
            )
        return [(int(a), int(b), int(s), int(e), float(r)) for a, b, s, e, r in self.conn.execute(sql, (match, int(limit)))]

    def claims(self, match: str, limit: int) -> list[tuple[int, int, float, str, dict]]:
        """``[(rowid, doc_id, bm25, text, payload)]`` for matching claims."""
        sql = (
            f"SELECT rowid, rowid >> {ROW_BITS}, bm25(clm, {WEIGHTS['clm']}) AS r, title, payload "
            f"FROM clm WHERE clm MATCH ? ORDER BY r LIMIT ?"
        )
        return [(int(a), int(b), float(r), t, json.loads(p or "{}")) for a, b, r, t, p in self.conn.execute(sql, (match, int(limit)))]

    def claims_by_id(self, claim_ids: list[str]) -> dict[str, tuple[int, str, dict]]:
        """``{claim_id: (doc_id, text, payload)}`` — how a vector claim hit
        gets its evidence span without re-reading the page."""
        if not claim_ids:
            return {}
        marks = ",".join("?" * len(claim_ids))
        sql = (
            f"SELECT r.claim_id, c.rowid >> {ROW_BITS}, c.title, c.payload FROM claim_ref r "
            f"JOIN clm c ON c.rowid = r.row WHERE r.claim_id IN ({marks})"
        )
        return {cid: (int(d), t, json.loads(p or "{}")) for cid, d, t, p in self.conn.execute(sql, claim_ids)}

    def claims_citing(self, episode_id: str) -> list[tuple[int, str, dict, dict]]:
        """``[(doc_id, text, payload, span)]`` — every claim with an evidence
        span into ``episode_id``, with THAT span (not the claim's first one).
        The read Track P's ``GET /episodes/{id}/citations`` needs (P4)."""
        sql = (
            f"SELECT c.rowid >> {ROW_BITS}, c.title, c.payload, x.episode, x.s, x.e, x.kind, x.hash "
            f"FROM claim_evidence x JOIN clm c ON c.rowid = x.row WHERE x.episode = ? ORDER BY x.row, x.s"
        )
        return [
            (int(d), t, json.loads(p or "{}"), {"episode": ep, "start": int(s), "end": int(e), "kind": k, "hash": h})
            for d, t, p, ep, s, e, k, h in self.conn.execute(sql, (episode_id,))
        ]

    def docs(self, ids: list[int]) -> dict[int, Doc]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        rows = rows_at_once(self.conn, "id, kind, ref, meta, mtime_ns, size",
                            f"SELECT id, kind, ref, meta, mtime_ns, size FROM docs WHERE id IN ({marks})", list(ids))
        return {int(i): Doc(int(i), k, r, json.loads(m or "{}"), (mt, sz)) for i, k, r, m, mt, sz in rows}

    def unread_episodes(self) -> dict[int, str]:
        """``{doc id: episode id}`` of the conversations Sleep has not read (G207): the hook's leg reads only these.
        Kept per index file and generation (ruling 86 (a)): the scan reads every document's metadata, ~140 ms on a fresh
        connection to the owner-sized index, and its answer changes only when the index does."""
        generation = generation_of(self.conn)
        path = self.path
        hit = _UNREAD.get(path)
        if generation is not None and hit is not None and hit[0] == generation:
            return dict(hit[1])
        if hit is not None and _AS_IS.get():
            # Inside a prompt's note: the last answer, whatever its generation (each capture writes the index, and the
            # scan inline cost the note its budget on the live bank); renewed once the answer is out (`warm_reads`).
            request_catch_up(Path(path).parent)
            return dict(hit[1])
        rows = self.conn.execute("SELECT id, ref FROM docs WHERE kind = 'episode' AND instr(meta, '\"unread\"') > 0")
        found = {int(i): str(r) for i, r in rows}
        if generation is not None:
            _UNREAD[path] = (generation, found)
        return dict(found)

    def name_candidates(self, terms: list[str], limit: int, *, statuses: frozenset[str] | None = None,
                        skip_types: frozenset[str] = frozenset(),
                        exclude_ref: str | None = None) -> list[tuple[int, float]]:
        """``[(doc_id, bm25)]`` of entity pages whose name or an alias holds one
        of ``terms`` as a WHOLE word, best first (G149 R-H3).

        The recall hook's candidate read. An OR over the ``title`` and
        ``aliases`` columns only, never the body and never a prefix: a prompt is
        prose, so ``match_expression``'s implicit AND would ask every word of it
        to match, and a prefix OR ("the"*) would match half the graph. ``terms``
        come from ``text_fold.words`` (alphanumeric) and are quoted, so FTS5
        reads an ``OR`` or ``NEAR`` in a prompt as a word, never an operator.

        ``statuses``, ``skip_types`` and ``exclude_ref`` filter on the docs row
        BEFORE the ``LIMIT`` (G149 final review): an archived page, a directory
        or the owner's own page can never count as named, and with a short
        one-word title it wins on bm25 — filtered after the cut, such pages
        took the slots and pushed the page the message did name out of it.
        A missing ``status``/``type`` reads as ``active``/``concept``, as
        ``_index_entity`` and the caller's own ``_eligible`` do."""
        if not terms:
            return []
        expr = "{title aliases} : (" + " OR ".join(f'"{t}"' for t in terms) + ")"
        where = ["ent MATCH ?"]
        params: list = [expr]
        if statuses is not None:
            where.append("COALESCE(json_extract(docs.meta, '$.status'), 'active') IN (%s)"
                         % ",".join("?" * len(statuses)))
            params.extend(sorted(statuses))
        if skip_types:
            where.append("COALESCE(json_extract(docs.meta, '$.type'), 'concept') NOT IN (%s)"
                         % ",".join("?" * len(skip_types)))
            params.extend(sorted(skip_types))
        if exclude_ref is not None:
            where.append("docs.ref != ?")
            params.append(exclude_ref)
        sql = (f"SELECT ent.rowid >> {ROW_BITS} AS doc, bm25(ent, {WEIGHTS['ent']}) AS r "
               f"FROM ent JOIN docs ON docs.id = (ent.rowid >> {ROW_BITS}) "
               f"WHERE {' AND '.join(where)} AND docs.kind = 'entity' ORDER BY r LIMIT ?")
        params.append(int(limit))
        # At once (2026-12-22): up to 400 rows one by one took 15 ms alone and ~1 s beside one busy thread.
        return [(int(i), float(r)) for i, r in rows_at_once(self.conn, "doc, r", sql, params)]

    def claims_of(self, doc_id: int) -> list[tuple[str, dict]]:
        """One page's indexed claims in fence order, ``[(text, payload)]``,
        superseded ones included (the caller decides what is current). A rowid
        range scan: claim ``n`` is row ``doc_id << ROW_BITS | n``, ``n >= 1``."""
        lo = int(doc_id) << ROW_BITS
        out: list[tuple[str, dict]] = []
        for text, payload in self.conn.execute(
                "SELECT title, payload FROM clm WHERE rowid > ? AND rowid <= ? ORDER BY rowid",
                (lo, lo | MAX_ROWS_PER_DOC)):
            try:
                out.append((str(text or ""), json.loads(payload or "{}")))
            except ValueError:
                continue
        return out

    def inbox_docs(self) -> list[Doc]:
        """Every indexed inbox item, at most a few hundred on a real bank.
        ``meta`` holds the served question, kind, subject and ``remind_after``
        (``_index_inbox``), which is everything ``mcp_tools.nudge_visible`` reads."""
        rows = rows_at_once(self.conn, "id, kind, ref, meta",
                            "SELECT id, kind, ref, meta FROM docs WHERE kind = 'inbox' ORDER BY id")
        return [Doc(int(i), k, r, json.loads(m or "{}")) for i, k, r, m in rows]

    def docs_by_ref(self, kinds: tuple[str, ...], refs: list[str]) -> dict[str, Doc]:
        if not refs:
            return {}
        kmarks = ",".join("?" * len(kinds))
        rmarks = ",".join("?" * len(refs))
        rows = self.conn.execute(
            f"SELECT id, kind, ref, meta FROM docs WHERE kind IN ({kmarks}) AND ref IN ({rmarks})",
            [*kinds, *refs],
        )
        return {r: Doc(int(i), k, r, json.loads(m or "{}")) for i, k, r, m in rows}

    def column(self, table: str, column: str, doc_ids: list[int]) -> dict[int, str]:
        """One text column of the head row (``n == 0``) of each doc."""
        if not doc_ids:
            return {}
        marks = ",".join("?" * len(doc_ids))
        rows = self.conn.execute(
            f"SELECT rowid >> {ROW_BITS}, {column} FROM {table} WHERE rowid IN ({marks})",
            [d << ROW_BITS for d in doc_ids],
        )
        return {int(d): t or "" for d, t in rows}

    def passage_text(self, rowids: list[int]) -> dict[int, str]:
        if not rowids:
            return {}
        marks = ",".join("?" * len(rowids))
        return {int(r): b or "" for r, b in self.conn.execute(f"SELECT rowid, body FROM pas WHERE rowid IN ({marks})", list(rowids))}

    def episode_passages(self, doc_id: int, *, until: int | None = None) -> list[tuple[int, int, int, str]]:
        """``[(rowid, start, end, text)]`` of one episode in order, up to and
        including rowid ``until`` when given. Passages tile the body from
        offset 0, so the joined texts ARE ``body[:end]`` of the last one."""
        lo = doc_id << ROW_BITS
        hi = lo | MAX_ROWS_PER_DOC if until is None else until
        return [
            (int(r), int(s), int(e), b or "")
            for r, s, e, b in self.conn.execute(
                "SELECT rowid, s, e, body FROM pas WHERE rowid BETWEEN ? AND ? ORDER BY rowid",
                (lo, hi),
            )
        ]

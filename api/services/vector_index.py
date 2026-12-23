"""sqlite-vec derived vector index — Cicada's retrieval index.

Replaces the LEANN wrapper (``leann_indexer.py``). The design contract,
established in ``docs/goals/improvement-dossier.md`` §2.1:

- **markdown+git stays the source of truth.** This index is *derived and
  disposable* — it is rebuilt from the entity/episode markdown by the Sleep
  cycle and can be deleted and regenerated at any time.
- Embeddings are *stored*, not recomputed at query time (LEANN's tradeoff),
  so search is a single in-process ANN lookup with no latency tax — which is
  what the interactive ``ask_memory`` endpoint and live graph search need.

Embedding is decoupled from indexing via an injected ``embed_fn`` so the
index can be tested offline with a deterministic embedder; production resolves
the OpenAI / local sentence-transformers backend from :class:`api.config.Settings`.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Callable

import numpy as np
from loguru import logger

from api.services import evidence, markdown_parser, window_join
from api.services import private_store
from api.services import pending_store as _store
# G141 PJ-0b (R-HP1): the pending store is its own module now. These two names
# stay importable from here — entity_resolver, link_recon and the tests use them.
from api.services.pending_store import PENDING_STORE_FILE, PendingEntity  # noqa: F401
from api.services import sensitive_titles

# An embed function takes texts and a query/document flag (EmbeddingGemma and
# other instruction-aware models embed queries and documents differently).
EmbedFn = Callable[..., np.ndarray]

INDEX_DB_FILE = "vector_index.db"

# "log once" for a WAL-enable failure (Devin PR #24 finding 4) — _connect()
# runs on every search call; a persistently-locked file must not spam a
# warning on every single one.
_warned_wal_failure = False

# Episode bodies are split into overlapping passages before embedding so a
# single multi-thousand-token conversation isn't embedded as one vector.
# Sized to what the search models read (2026-10-19): both on-device models (multilingual-e5-small, EmbeddingGemma 2)
# embed a text's first 512 tokens, about 2,000 characters of English, so a 4,000-character passage left roughly half
# of itself unread (measured: docs/research/2026-10-17-memory-benchmarks.md, "Ask depth").
EPISODE_CHUNK_CHARS = 1600

# Audit 2026-10-05 P2-8: one query embedding per model, reused by every search
# that asks within a minute — MCP recall's entity and episode legs, a multi-kind
# search. Keyed by the model id, the table's width and a hash of the query (the
# text is never kept), and emptied whenever a table is written; only a NAMED model is cached (an injected test embedder has no name to
# key on). Process memory only, never written anywhere.
QUERY_CACHE_TTL_S = 60.0
QUERY_CACHE_SIZE = 16
_QUERY_CACHE: "OrderedDict[tuple[str, str], tuple[float, np.ndarray]]" = OrderedDict()
_QUERY_CACHE_LOCK = threading.Lock()

# One writer per index file at a time (EmbeddingGemma 2, owner 2026-10-09): Sleep's syncs and the background
# re-embed after a model change (``embedding_models``) both run in the backend process and both write tables;
# each holds this for one table's diff → embed → write, so neither writes a table the other read a moment
# before. Readers never take it (WAL serves them the last committed table).
_WRITE_LOCKS: dict[str, threading.Lock] = {}
_WRITE_LOCKS_GUARD = threading.Lock()
#: How many texts one embed call takes while a stoppable sync runs (the re-embed checks between calls).
STOPPABLE_CHUNK = 64
#: The most texts any one embed call takes (index-oom-1207): a full build of a bank sent every document in one call,
#: and an embedder's working set for that call (tokens, activations, a GPU allocator's cache) grew with the bank, to
#: 22 GB of footprint on a 10,000-page bank. Chunks bound it whatever the bank's size.
BULK_CHUNK = 256


class IndexSyncStopped(RuntimeError):
    """A stoppable sync (the background re-embed) gave way — Sleep started. Nothing was written."""


def _write_lock(db_path: Path) -> threading.Lock:
    key = str(Path(db_path).expanduser().resolve())
    with _WRITE_LOCKS_GUARD:
        lock = _WRITE_LOCKS.get(key)
        if lock is None:
            lock = _WRITE_LOCKS[key] = threading.Lock()
        return lock


def clear_query_cache() -> None:
    with _QUERY_CACHE_LOCK:
        _QUERY_CACHE.clear()


def _cached_query_vector(model: str, dim, query: str, embed: Callable[[], np.ndarray]) -> np.ndarray:
    # The table's width is part of the key: a table rebuilt at another width under the same model id must
    # never be queried with a vector cached for the old one (it would match nothing, silently).
    key = (f"{model}#{dim or ''}", hashlib.sha256(query.encode("utf-8", errors="surrogatepass")).hexdigest())
    now = time.monotonic()
    with _QUERY_CACHE_LOCK:
        hit = _QUERY_CACHE.get(key)
        if hit is not None and now - hit[0] < QUERY_CACHE_TTL_S:
            _QUERY_CACHE.move_to_end(key)
            return hit[1]
    vec = embed()
    with _QUERY_CACHE_LOCK:
        _QUERY_CACHE[key] = (now, vec)
        _QUERY_CACHE.move_to_end(key)
        while len(_QUERY_CACHE) > QUERY_CACHE_SIZE:
            _QUERY_CACHE.popitem(last=False)
    return vec


def _named(model: str | None) -> bool:
    return bool(model) and model != "unknown"


def _current_status(path: Path) -> str | None:
    """A page's status as its markdown says NOW, or ``None`` when the page is
    gone (audit 2026-10-05 P2-5: the stored metadata is as old as the last
    sync, so a page the person dropped since would still read ``active``)."""
    try:
        fm = markdown_parser.parse(path).frontmatter or {}
    except Exception:  # noqa: BLE001 — a missing or unreadable page is not a hit
        return None
    return str(fm.get("status", "active") or "active")
EPISODE_CHUNK_OVERLAP = 200
#: How a table's episode vectors were cut, recorded beside them (``chunks:episodes``). A table cut another way is
#: re-cut by the background re-embed, exactly like a model change (``embedding_models.pending_switch``) — never by
#: Sleep's own sync, which keeps the recorded layout meanwhile, so recall answers from the old table until the new one
#: commits.
EPISODE_CHUNKING = f"{EPISODE_CHUNK_CHARS}/{EPISODE_CHUNK_OVERLAP}"
#: The layout of every episode table written before layouts were recorded.
LEGACY_EPISODE_CHUNKING = "4000/200"
CHUNKING_KEY = "chunks:episodes"


def _try_enable_wal(conn: sqlite3.Connection) -> None:
    """Best-effort ``journal_mode=WAL`` + ``synchronous=NORMAL`` (Wave-1 1.4).

    Devin PR #24 round 1, finding 4: the PRAGMA itself can raise
    ``sqlite3.OperationalError`` (e.g. a concurrent writer holding a lock the
    mode switch can't acquire) — and this runs inside ``_connect()``, i.e.
    BEFORE the caller's own graceful ``except sqlite3.OperationalError``
    around the query, so an unguarded PRAGMA here would turn a lock into an
    unhandled 500 instead of a degraded response. Never propagates: on
    failure the connection just continues on whatever journal mode the file
    already has, logged once per process so a persistently-locked file
    doesn't spam a warning on every single search call.
    """
    global _warned_wal_failure
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.OperationalError as exc:
        if not _warned_wal_failure:
            _warned_wal_failure = True
            logger.warning(
                f"vector_index: could not enable WAL journal mode ({exc}); "
                "continuing on the existing journal mode. The index must "
                "never be the reason a request 500s."
            )


class SqliteVecIndexer:
    """Stored-embedding vector index over the markdown knowledge graph."""

    def __init__(
        self,
        memory_path: Path,
        *,
        embed_fn: EmbedFn | None = None,
        model_name: str | None = None,
        db_path: Path | None = None,
        defer_model_switch: bool = False,
        should_stop: Callable[[], bool] | None = None,
        entity_text: str | None = None,
    ):
        self.memory_path = Path(memory_path)
        # What an entity's vector is made from (`ENTITY_TEXT_MODES`); None reads `entity_embed_text` from Settings.
        self.entity_text = entity_text
        self.entities_dir = self.memory_path / "entities"
        self.episodes_dir = private_store.folder(self.memory_path)
        self.db_path = Path(db_path) if db_path else self.memory_path / INDEX_DB_FILE
        self.pending_store = self.memory_path / PENDING_STORE_FILE
        self._embed_fn = embed_fn
        self._injected = embed_fn is not None
        # Recorded next to the vectors so a reindex knows what it built and can
        # detect a model swap (different model => different dim => full rebuild).
        self.model_name = model_name or ("unknown" if embed_fn else None)
        # What the last `index_*` call of each kind did: embedded / reused /
        # removed / rebuilt counts (Sleep's report and the tests read it).
        self.last_sync: dict[str, dict[str, int]] = {}
        # Sleep's syncs pass ``defer_model_switch``: a table built with a model this Mac can still run keeps that
        # model (synced incrementally with it) even when the bank's model changed — the re-embed into the new
        # model is the background job's (``embedding_models.start_reindex_if_needed``), never Sleep's.
        self.defer_model_switch = defer_model_switch
        # The background re-embed passes ``should_stop``: it embeds in chunks and gives way when this says so.
        self._should_stop = should_stop

    # ---------- embedding ----------

    def _ensure_embed_fn(self) -> None:
        if self._embed_fn is None:
            self._embed_fn, resolved_model = _resolve_embed_fn(self.memory_path)
            if self.model_name is None:
                self.model_name = resolved_model

    def _query_embed_fn(self, kind: str | None = None, info: dict | None = None) -> tuple[EmbedFn, str | None]:
        """The embed_fn — and its model — for a SEARCH query against ``kind``.

        Per-bank and per-table (audit 2026-10-05 P2-4): every kind records the
        model its vectors were built with (``model:<kind>``), and the kinds are
        re-synced one after another, so after a model switch one table can hold
        the new model's vectors while another still holds the old one's. The
        query is embedded with the model of the table it searches — never the
        bank-wide stamp, which only names whichever kind was rebuilt last.

        An injected ``embed_fn`` is used as given when it names no model (a
        hermetic test) or names the table's model; one that names a DIFFERENT
        model is not used on that table. With nothing recorded (an unbuilt
        index) the global configured embedder answers.
        """
        if info is None:
            info = self.index_info(kind) if kind else self.index_info()
        recorded = (info or {}).get("model")
        if self._embed_fn is not None and (
            not _named(self.model_name) or not _named(recorded) or recorded == self.model_name
        ):
            return self._embed_fn, (self.model_name if _named(self.model_name) else None)
        if _named(recorded):
            from api.services.providers import resolve_embed_fn_for_model

            embed_fn, _model = resolve_embed_fn_for_model(recorded)
            return embed_fn, recorded
        self._ensure_embed_fn()
        return self._embed_fn, (self.model_name if _named(self.model_name) else None)

    def _query_vector(self, query: str, kind: str | None = None) -> np.ndarray:
        """``query`` embedded for ``kind``'s table — once per model (P2-8)."""
        info = self.index_info(kind) if kind else self.index_info()
        embed_fn, model = self._query_embed_fn(kind, info)

        def embed() -> np.ndarray:
            return self._checked(embed_fn([query], is_query=True), 1)[0]

        if model is None:
            key = id(embed_fn)
            cache = self.__dict__.setdefault("_local_qvecs", {})
            if (key, query) not in cache:
                cache[(key, query)] = embed()
            return cache[(key, query)]
        return _cached_query_vector(model, (info or {}).get("dim"), query, embed)

    def _ensure_or_global(self) -> EmbedFn:
        """The build/document-side embed_fn (injected fn, else global config).

        Unchanged from prior behavior — indexing always uses the globally
        configured model so a *fresh* bank is built with whatever
        ``CICADA_EMBEDDING_MODE`` says.
        """
        self._ensure_embed_fn()
        return self._embed_fn

    def _embed(self, texts: list[str], *, is_query: bool = False) -> np.ndarray:
        if is_query:
            embed_fn, _model = self._query_embed_fn()
        else:
            embed_fn = self._ensure_or_global()
        return self._checked(embed_fn(texts, is_query=is_query), len(texts))

    @staticmethod
    def _checked(raw, n: int) -> np.ndarray:
        vectors = np.asarray(raw, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[0] != n:
            raise ValueError(f"embed_fn returned shape {vectors.shape} for {n} texts")
        return vectors

    # ---------- connection ----------

    def _connect(self) -> sqlite3.Connection:
        import sqlite_vec

        conn = sqlite3.connect(str(self.db_path))
        # Wave-1 1.4: this index runs `journal_mode=delete` (sqlite3's default)
        # with NO pragma set at all, so a nightly Sleep rebuild (`_rebuild_table`
        # DROPs + re-creates + writes thousands of rows inside one transaction)
        # locks the whole db file against concurrent API + MCP readers for the
        # duration. WAL lets readers proceed against the last-committed snapshot
        # while a writer holds the file; NORMAL is WAL's recommended durability
        # tradeoff (safe against app crashes, not full OS/power loss) for a
        # derived, disposable, rebuild-from-markdown-anytime index.
        _try_enable_wal(conn)
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        return conn

    def _rebuild_table(
        self,
        conn: sqlite3.Connection,
        kind: str,
        rows: list[tuple[np.ndarray, str, dict]],
        keys: list[str] | None = None,
        model: str | None = None,
        extra_meta: dict[str, str] | None = None,
    ) -> None:
        """(Re)create the vec + metadata tables for ``kind`` and load ``rows``.

        ``rows`` is a list of ``(embedding, text, metadata)``. rowid is the
        1-based position so the vec row and meta row line up. Each meta row
        also carries the document's stable ``key`` (default: its position) and
        the ``hash`` of the text that was embedded — what :meth:`_sync_kind`
        diffs against so the next cycle embeds only what changed.
        """
        dim = int(rows[0][0].shape[0])
        vec_table = f"vec_{kind}"
        meta_table = f"meta_{kind}"
        # One transaction from the DROP to the commit: Python's sqlite3 opens none before DDL, and without it a
        # reader would find the table gone (or empty, at the new width) for as long as the rows take to write.
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        conn.execute(f"DROP TABLE IF EXISTS {vec_table}")
        conn.execute(f"DROP TABLE IF EXISTS {meta_table}")
        conn.execute(
            f"CREATE VIRTUAL TABLE {vec_table} USING vec0("
            f"embedding float[{dim}] distance_metric=cosine)"
        )
        conn.execute(
            f"CREATE TABLE {meta_table} ("
            f"rowid INTEGER PRIMARY KEY, text TEXT, metadata TEXT, "
            f"key TEXT, hash TEXT)"
        )
        for i, (embedding, text, metadata) in enumerate(rows, start=1):
            conn.execute(
                f"INSERT INTO {vec_table}(rowid, embedding) VALUES (?, ?)",
                (i, _blob(embedding)),
            )
            conn.execute(
                f"INSERT INTO {meta_table}(rowid, text, metadata, key, hash) "
                f"VALUES (?, ?, ?, ?, ?)",
                (i, text, json.dumps(metadata),
                 keys[i - 1] if keys is not None else str(i), _text_hash(text)),
            )
        self._write_index_meta(conn, model=model or self.model_name or "unknown", dim=dim, kind=kind,
                               extra=extra_meta)
        conn.commit()

    # ---------- incremental sync ----------

    def _existing_rows(
        self, conn: sqlite3.Connection, kind: str, model: str | None = None
    ) -> tuple[dict[str, tuple[int, str, str]], int] | None:
        """``({key: (rowid, hash, metadata_json)}, dim)`` of what ``kind`` holds,
        or ``None`` when it cannot be diffed and must be rebuilt in full: no
        table, an older schema without ``key``/``hash``, or vectors built with
        a different model (a model swap changes the dim and the meaning of every
        vector). The model is recorded per kind because the kinds are rebuilt
        one after another — a global stamp would say "current" after the first.
        """
        try:
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info(meta_{kind})")}
            if not {"key", "hash"} <= cols:
                return None
            kv = dict(conn.execute("SELECT key, value FROM index_meta").fetchall())
            if kv.get(f"model:{kind}") != (model or self.model_name or "unknown"):
                return None
            dim = int(kv.get(f"dim:{kind}", 0) or 0)
            rows = {
                key: (rowid, hash_, metadata)
                for rowid, key, hash_, metadata in conn.execute(
                    f"SELECT rowid, key, hash, metadata FROM meta_{kind}"
                )
            }
            return rows, dim
        except sqlite3.OperationalError:
            return None

    def _build_embedder(self, kind: str, recorded: str | None) -> tuple[EmbedFn, str]:
        """The embed_fn — and the model it records — that builds ``kind``'s table.

        An injected embedder, or the bank's build model (``embedding_models.build_model``). With
        ``defer_model_switch`` (Sleep's syncs), a table whose recorded model differs from the bank's but still
        runs on this Mac keeps it: the switch is the background re-embed's, so Sleep never spends minutes
        re-embedding a whole bank, and recall keeps answering from the old table until the new one is written."""
        build_fn = self._ensure_or_global()
        model = self.model_name or "unknown"
        injected = getattr(self, "_injected", False)
        if (self.defer_model_switch and not injected and _named(recorded) and _named(model)
                and recorded != model):
            from api.services import embedding_models

            if embedding_models.is_available(recorded) and embedding_models.reindexes_in_background(model):
                from api.services.providers import resolve_embed_fn_for_model

                embed_fn, _model = resolve_embed_fn_for_model(recorded)
                return embed_fn, recorded
        return build_fn, model

    def _embed_documents(self, embed_fn: EmbedFn, texts: list[str], model: str | None = None) -> np.ndarray:
        """Documents through ``embed_fn``, at most :data:`BULK_CHUNK` per call (a full build is a bank's worth); a
        stoppable sync embeds in smaller chunks and gives way between them.

        A long batch for an on-device ``model`` is embedded in a child process with that same model
        (``embed_worker``): Core ML holds the GIL for every predict, and minutes of them in this process starved
        the event loop. Everything else here — the chunks, the stop check, what is written — is unchanged."""
        if not getattr(self, "_injected", False) and _named(model):
            from api.services import embed_worker

            if embed_worker.eligible(model):
                embed_fn = embed_worker.documents(model, embed_fn)
        stoppable = self._should_stop is not None
        if not stoppable and len(texts) <= BULK_CHUNK:
            return self._checked(embed_fn(texts, is_query=False), len(texts))
        size = STOPPABLE_CHUNK if stoppable else BULK_CHUNK
        parts: list[np.ndarray] = []
        for start in range(0, len(texts), size):
            if stoppable and self._should_stop():
                raise IndexSyncStopped("the index sync gave way")
            chunk = texts[start : start + size]
            parts.append(self._checked(embed_fn(chunk, is_query=False), len(chunk)))
        if stoppable and self._should_stop():
            raise IndexSyncStopped("the index sync gave way")
        return np.concatenate(parts, axis=0) if parts else np.zeros((0, 0), dtype=np.float32)

    def _recorded_kind_model(self, conn: sqlite3.Connection, kind: str) -> str | None:
        try:
            row = conn.execute("SELECT value FROM index_meta WHERE key = ?", (f"model:{kind}",)).fetchone()
        except sqlite3.OperationalError:
            return None
        return row[0] if row else None

    def _sync_kind(self, kind: str, staged: "list[tuple[str, str, dict]] | Stage",
                   extra_meta: dict[str, str] | None = None) -> dict[str, int]:
        """Bring ``kind``'s table in line with ``staged`` ``(key, text, metadata)``
        rows, embedding only the texts whose content hash is new or changed.

        Unchanged documents keep their stored vector (their metadata is
        refreshed in place — a page's status moves without its text moving),
        deleted documents are removed, and a schema, model or dimension change
        rebuilds the whole table. The embed happens BEFORE anything is written,
        so a failed embed leaves the previous index exactly as it was. The
        index stays derived and disposable: dropping the file just costs one
        full build. Returns ``{"embedded", "reused", "removed", "rebuilt"}``.
        One writer per index file at a time (``_write_lock``). ``extra_meta``: stamps written beside the table's model
        in the same transaction (the episode layout, ``chunks:episodes``). ``staged`` may be a function instead of the
        rows (:data:`Stage`): given the table's rows, it says which documents it had to read (``index_reads``).
        """
        with _write_lock(self.db_path):
            return self._sync_kind_locked(kind, staged, extra_meta)

    def _sync_kind_locked(self, kind: str, staged: "list[tuple[str, str, dict]] | Stage",
                          extra_meta: dict[str, str] | None = None,
                          only_stems: set[str] | None = None, *, bank_model: bool = False) -> dict[str, int]:
        """``only_stems`` (G207 step 0): ``staged`` is just those documents' passages. Only their own rows may change
        or go; every other row stays as it is, and a table this sync cannot diff (another model, another width) is
        left alone — ``skipped`` — rather than rebuilt from a part of the bank. With no table yet it builds one.
        ``bank_model``: always the bank's build model, never a deferral (a table under another model is rebuilt)."""
        stats = {"embedded": 0, "reused": 0, "removed": 0, "rebuilt": 0}

        # The bank's build model first: resolving it reads the index's stamp, which must not find a file this
        # call has just created empty.
        self._ensure_or_global()
        conn = self._connect()
        try:
            # The model this table is built with, before the diff: the bank's, or — deferred — its own.
            embed_fn, model = self._build_embedder(kind, None if bank_model else self._recorded_kind_model(conn, kind))
            existing = self._existing_rows(conn, kind, model)
            partial = only_stems is not None
            stage = staged if callable(staged) else None
            rows = stage(existing[0] if existing else None) if stage else _index_rows(staged)
            if partial and (not rows or (existing is None and self._has_table(conn, kind))):
                stats["skipped"] = 1
                return stats
            if not rows:
                # Nothing to index: no table, whatever model the old one was built with (a table left behind
                # under another model would read as a switch still to do).
                try:
                    present = conn.execute(f"SELECT count(*) FROM meta_{kind}").fetchone()[0]
                except sqlite3.OperationalError:
                    present = None
                if present is not None:
                    conn.execute(f"DROP TABLE IF EXISTS vec_{kind}")
                    conn.execute(f"DROP TABLE IF EXISTS meta_{kind}")
                    conn.commit()
                    stats["removed"] = int(present)
                return stats

            def full() -> dict[str, int]:
                # Every text is embedded: a stage that answered some documents from the table reads them now.
                whole = stage(None) if stage and existing is not None else rows
                embeddings = self._embed_documents(embed_fn, [text for _k, text, _m, _h in whole], model)
                self._rebuild_table(
                    conn, kind, [(embeddings[i], row[1], json.loads(row[2])) for i, row in enumerate(whole)],
                    keys=_unique_keys(whole), model=model, extra_meta=extra_meta)
                stats.update(embedded=len(whole), rebuilt=1)
                return stats

            if existing is None:
                return full()
            rows_by_key, dim = existing
            unique_keys = _unique_keys(rows)
            hashes = [hash_ for _k, _t, _m, hash_ in rows]
            meta_json = [metadata for _k, _t, metadata, _h in rows]
            todo = [i for i, k in enumerate(unique_keys)
                    if k not in rows_by_key or rows_by_key[k][1] != hashes[i]]
            wanted = set(unique_keys)
            gone = [k for k in rows_by_key if k not in wanted
                    and (not partial or k.split("#", 1)[0] in only_stems)]
            meta_moved = [i for i, k in enumerate(unique_keys)
                          if k in rows_by_key and rows_by_key[k][1] == hashes[i]
                          and rows_by_key[k][2] != meta_json[i]]
            stats["reused"] = len(rows) - len(todo)
            if not todo and not gone and not meta_moved:
                stamps = dict(conn.execute("SELECT key, value FROM index_meta").fetchall())
                if any(stamps.get(k) != v for k, v in (extra_meta or {}).items()):
                    conn.executemany("INSERT OR REPLACE INTO index_meta(key, value) VALUES (?, ?)",
                                     list(extra_meta.items()))
                    conn.commit()
                return stats
            embeddings = self._embed_documents(embed_fn, [rows[i][1] for i in todo], model) if todo else None
            if embeddings is not None and dim and int(embeddings.shape[1]) != dim:
                if partial:
                    stats["skipped"] = 1
                    return stats
                return full()  # same model name, different width: nothing is reusable

            vec_table, meta_table = f"vec_{kind}", f"meta_{kind}"
            next_rowid = max((r for r, _h, _m in rows_by_key.values()), default=0) + 1
            try:
                for k in gone:
                    conn.execute(f"DELETE FROM {vec_table} WHERE rowid = ?", (rows_by_key[k][0],))
                    conn.execute(f"DELETE FROM {meta_table} WHERE rowid = ?", (rows_by_key[k][0],))
                for j, i in enumerate(todo):
                    key = unique_keys[i]
                    if key in rows_by_key:  # changed text: same slot, new vector
                        rowid = rows_by_key[key][0]
                        conn.execute(f"DELETE FROM {vec_table} WHERE rowid = ?", (rowid,))
                        conn.execute(f"DELETE FROM {meta_table} WHERE rowid = ?", (rowid,))
                    else:
                        rowid, next_rowid = next_rowid, next_rowid + 1
                    conn.execute(
                        f"INSERT INTO {vec_table}(rowid, embedding) VALUES (?, ?)",
                        (rowid, _blob(embeddings[j])),
                    )
                    conn.execute(
                        f"INSERT INTO {meta_table}(rowid, text, metadata, key, hash) "
                        f"VALUES (?, ?, ?, ?, ?)",
                        (rowid, rows[i][1], meta_json[i], key, hashes[i]),
                    )
                for i in meta_moved:
                    conn.execute(f"UPDATE {meta_table} SET metadata = ? WHERE rowid = ?",
                                 (meta_json[i], rows_by_key[unique_keys[i]][0]))
                self._write_index_meta(
                    conn, model=model,
                    dim=int(embeddings.shape[1]) if embeddings is not None else dim, kind=kind,
                    extra=extra_meta,
                )
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            stats.update(embedded=len(todo), removed=len(gone))
            if gone or any(unique_keys[i] in rows_by_key for i in todo):
                _tidy(conn, (kind,))   # a removed or re-embedded row left an empty slot
            return stats
        finally:
            conn.close()

    @staticmethod
    def _has_table(conn: sqlite3.Connection, kind: str) -> bool:
        return conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (f"meta_{kind}",)).fetchone() is not None

    def _write_index_meta(
        self, conn: sqlite3.Connection, *, model: str, dim: int, kind: str | None = None,
        extra: dict[str, str] | None = None,
    ) -> None:
        clear_query_cache()   # a table changed: no cached query vector outlives it
        conn.execute(
            "CREATE TABLE IF NOT EXISTS index_meta (key TEXT PRIMARY KEY, value TEXT)"
        )
        if kind is not None:
            conn.execute(
                "INSERT OR REPLACE INTO index_meta(key, value) VALUES (?, ?)",
                (f"model:{kind}", model),
            )
            conn.execute(
                "INSERT OR REPLACE INTO index_meta(key, value) VALUES (?, ?)",
                (f"dim:{kind}", str(dim)),
            )
        conn.execute(
            "INSERT OR REPLACE INTO index_meta(key, value) VALUES ('model', ?)", (model,)
        )
        conn.execute(
            "INSERT OR REPLACE INTO index_meta(key, value) VALUES ('dim', ?)", (str(dim),)
        )
        for key, value in (extra or {}).items():
            conn.execute("INSERT OR REPLACE INTO index_meta(key, value) VALUES (?, ?)", (key, value))

    def kind_model(self, kind: str) -> str | None:
        """The model ``kind``'s vectors were built with: its own ``model:<kind>``
        stamp, else the bank-wide one (an index written before per-kind stamps)."""
        return (self.index_info(kind) or {}).get("model")

    def table_models(self) -> dict[str, str]:
        """``{kind: model}`` for every vector table that exists — its own ``model:<kind>`` stamp, else the
        bank-wide one (an index written before per-kind stamps). ``{}`` when unbuilt or unreadable."""
        if not self.db_path.exists():
            return {}
        conn = self._connect()
        try:
            names = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'meta\\_%' ESCAPE '\\'")]
            kv = dict(conn.execute("SELECT key, value FROM index_meta").fetchall())
        except sqlite3.OperationalError:
            return {}
        finally:
            conn.close()
        out: dict[str, str] = {}
        for name in names:
            kind = name[len("meta_"):]
            model = kv.get(f"model:{kind}") or kv.get("model")
            if model:
                out[kind] = model
        return out

    def index_info(self, kind: str | None = None) -> dict:
        """Return ``{model, dim}`` recorded at build time, or ``{}`` if unbuilt.
        With ``kind``, that table's own stamp (falling back to the bank-wide one)."""
        if not self.db_path.exists():
            return {}
        conn = self._connect()
        try:
            cur = conn.execute("SELECT key, value FROM index_meta")
            kv = dict(cur.fetchall())
        except sqlite3.OperationalError as exc:
            # Wave-1 1.4: a lock (or any other operational failure) must not
            # read as "index has no metadata yet" — that's indistinguishable
            # from "the agent has no memory" at the call site.
            logger.warning(f"vector_index.index_info: query failed ({exc}); degrading to {{}}")
            return {}
        finally:
            conn.close()
        info: dict = {}
        model = kv.get(f"model:{kind}") if kind else None
        dim = kv.get(f"dim:{kind}") if kind else None
        if model is None and "model" in kv:
            model = kv["model"]
        if dim is None and "dim" in kv:
            dim = kv["dim"]
        if model is not None:
            info["model"] = model
        if dim is not None:
            info["dim"] = int(dim)
        return info

    def _knn(
        self,
        conn: sqlite3.Connection,
        kind: str,
        query: str,
        top_k: int,
        *,
        qvec: np.ndarray | None = None,
    ) -> list[dict]:
        vec_table = f"vec_{kind}"
        meta_table = f"meta_{kind}"
        if qvec is None:
            try:
                qvec = self._query_vector(query, kind)
            except Exception as exc:  # noqa: BLE001
                from api.services import embedding_health

                embedding_health.say_leg_lost(kind, exc)
                return []
        cur = conn.execute(
            f"SELECT v.rowid, v.distance, m.text, m.metadata "
            f"FROM {vec_table} v JOIN {meta_table} m ON m.rowid = v.rowid "
            f"WHERE v.embedding MATCH ? AND k = ? ORDER BY v.distance",
            (_blob(qvec), int(top_k)),
        )
        results: list[dict] = []
        for _rowid, distance, text, metadata_json in cur.fetchall():
            results.append(
                {
                    # cosine distance -> similarity score in [0, 1]-ish
                    "score": float(1.0 - distance),
                    "text": text or "",
                    "metadata": json.loads(metadata_json) if metadata_json else {},
                }
            )
        return results

    # ---------- entity index ----------

    def index_entities(self) -> int:
        """Sync the entity index with the markdown entity pages.

        Incremental by content hash of the embedded text (:meth:`_sync_kind`):
        a page whose text did not change keeps its vector; only new and edited
        pages are embedded and deleted pages are removed. A page nothing of
        whose row moved since the last sync is not read (``index_reads``).
        """
        if not self.entities_dir.exists():
            return 0
        from api.services import decay_held, index_reads

        mode = entity_text_mode(self.entity_text)
        reasons = index_reads.Reasons(self.memory_path)
        held = decay_held.load(self.memory_path)
        stamps = {name[:-3]: (mode, *pages, held.get(name[:-3]))
                  for name, pages in index_reads.page_stamps(self.entities_dir).items()}

        def build(stem: str) -> tuple[list, tuple | None]:
            filepath = self.entities_dir / f"{stem}.md"
            try:
                parsed = markdown_parser.parse(filepath)
            except Exception:
                return [], None
            fm = parsed.frontmatter or {}
            text = _entity_embed_text(fm, parsed.body, filepath.stem, mode=mode)
            if not text:
                return [], None
            reason = ""
            if fm.get("type") == "media":
                # G259: a saved thing is found by why the person saved it, in their words (``saved_join``).
                from api.services import saved_join

                reason = saved_join.page_reason(self.memory_path, fm)
                if reason:
                    # Right under the title: a read's long description must never push it past the model's window.
                    head, _, rest = text.partition("\n")
                    text = f"{head}\nSaved because: {reason}" + (f"\n{rest}" if rest else "")
            return _index_rows([(
                filepath.stem,
                text,
                {
                    "entity_id": filepath.stem,
                    "entity_name": str(fm.get("name", filepath.stem)),
                    "type": str(fm.get("type", "concept")),
                    "status": str(fm.get("status", "active")),
                    "confidence": float(fm.get("confidence", 0.0) or 0.0),
                    "file_path": str(filepath),
                },
            )]), reasons.signature(fm, reason)

        stats = self._sync_kind("entities", lambda table: index_reads.rows(
            self.memory_path, "entities", stamps, build, table, reasons.now))
        self.last_sync["entities"] = stats
        synced = stats["embedded"] + stats["reused"]
        logger.info(
            f"Vector entity index synced: {synced} entities "
            f"({stats['embedded']} embedded, {stats['reused']} reused, {stats['removed']} removed)"
        )
        return synced

    def search_entities(
        self, query: str, top_k: int = 5, include_archived: bool = False
    ) -> list[dict]:
        """Semantic search over promoted entity pages.

        When ``include_archived`` is False (default), active entities are
        preferred, but if fewer than ``top_k`` active hits exist, archived hits
        are appended as a *fallback tier* (ranked last, status preserved) so a
        paraphrased query can still reach a decayed page (e.g. a rejected
        application). ``include_archived=True`` returns the raw ranking.
        """
        if not self.db_path.exists():
            return []
        conn = self._connect()
        try:
            fetch_k = top_k * 3 if not include_archived else top_k
            results = self._knn(conn, "entities", query, fetch_k)
        except sqlite3.OperationalError as exc:
            logger.warning(f"vector_index.search_entities: query failed ({exc}); degrading to []")
            return []
        finally:
            conn.close()
        results = self._as_pages_now(results)
        if include_archived:
            return results[:top_k]
        active = [r for r in results if r.get("metadata", {}).get("status") != "archived"]
        if len(active) >= top_k:
            return active[:top_k]
        archived = [r for r in results if r.get("metadata", {}).get("status") == "archived"]
        return (active + archived)[:top_k]

    def _as_pages_now(self, results: list[dict]) -> list[dict]:
        """Entity hits as the markdown says now (audit 2026-10-05 P2-5): a page
        that is gone or ``dropped`` — the person's "never resurface" — is not a
        hit at all, even with ``include_archived``; every other hit carries its
        current status, so the archived tier is decided on today's page and not
        on the last sync's copy."""
        out: list[dict] = []
        for r in results:
            meta = dict(r.get("metadata") or {})
            eid = str(meta.get("entity_id") or "")
            path = self.entities_dir / f"{eid}.md" if eid else Path(str(meta.get("file_path") or ""))
            status = _current_status(path) if str(path) else None
            if status is None or status == "dropped":
                continue
            meta["status"] = status
            out.append({**r, "metadata": meta})
        return out

    def search_kinds(self, query: str, top_k_by_kind: dict[str, int]) -> dict[str, list[dict]]:
        """KNN over several kinds with ONE query embedding per model (G136, P2-4).

        ``/search``'s hybrid mode wants the entity, claim and episode legs of
        one query at once; three ``search_*`` calls embed the same text three
        times, and the embed is the dominant cost of a warm search (G58). The
        kinds are grouped by the model their table was built with — after a
        partial model switch that is two embeds, never one in the wrong space.
        Same graceful degrade as :meth:`_search_kind`: a missing db, a missing
        table or a failed embed gives empty lists, never a raise. No
        archived-tier filtering happens here — the caller ranks. Claim hits
        are checked against their current markdown before they leave the index.
        """
        out: dict[str, list[dict]] = {kind: [] for kind in top_k_by_kind}
        if not top_k_by_kind or not self.db_path.exists():
            return out
        conn = self._connect()
        try:
            for kind, top_k in top_k_by_kind.items():
                try:
                    # Each kind's own model (P2-4); kinds that share one share a
                    # single embed through the query cache (P2-8). A failed
                    # embed empties that kind only.
                    out[kind] = self._knn(conn, kind, query, top_k)
                except sqlite3.OperationalError as exc:
                    logger.warning(
                        f"vector_index.search_kinds({kind!r}): query failed ({exc}); degrading to []"
                    )
        finally:
            conn.close()
        if "claims" in out:
            out["claims"] = self._current_claim_hits(out["claims"])
        if "episodes" in out:
            out["episodes"] = self._without_locked_notes(out["episodes"])
        return out

    def _without_locked_notes(self, hits: list[dict]) -> list[dict]:
        """G234: a retired locked note's rows stay in the table until Sleep's next whole sync removes them, so a hit is
        checked against its episode before it leaves the index."""
        from api.services import bank_index

        def locked(hit: dict) -> bool:
            stem = str(hit.get("episode_id") or (hit.get("metadata") or {}).get("episode_id") or "")
            f = bank_index.file(self.memory_path, "episodes", f"{stem}.md") if stem else None
            fm = (f.frontmatter or {}) if f is not None else {}
            return bool(fm.get(evidence.LOCKED_NOTE_KEY) or window_join.kept_in(fm))   # G255: its words are in another

        return [hit for hit in hits if not locked(hit)]

    def _search_kind(self, kind: str, query: str, top_k: int) -> list[dict]:
        """Shared search helper: returns [] for a missing db or missing table."""
        if not self.db_path.exists():
            return []
        conn = self._connect()
        try:
            hits = self._knn(conn, kind, query, top_k)
            return self._without_locked_notes(hits) if kind == "episodes" else hits
        except sqlite3.OperationalError as exc:
            logger.warning(f"vector_index._search_kind({kind!r}): query failed ({exc}); degrading to []")
            return []
        finally:
            conn.close()

    # ---------- episode index ----------

    def index_episodes(self) -> int:
        """Sync the episode index over all episode files (chunked).

        Incremental: an episode whose passages hash the same keeps its vectors,
        so a nightly cycle embeds the new and grown conversations only, not the
        whole history (:meth:`_sync_kind`), and reads only those (``index_reads``).
        """
        if not self.episodes_dir.exists():
            return 0
        stats, passages, episodes_added = self._sync_all_episodes()
        logger.info(
            f"Vector episode index synced: {episodes_added} episodes / {passages} passages "
            f"({stats['embedded']} embedded, {stats['reused']} reused, {stats['removed']} removed)"
        )
        return episodes_added

    def index_episode_stems(self, stems: list[str]) -> dict[str, int]:
        """G207 step 0: embed just these episodes' passages, right after capture, so recall can find a conversation
        before Sleep reads it. The same cut and the same model as the table already holds (never a switch: a table
        this sync cannot diff is ``skipped``), and no other episode's rows are touched. A stem with no file or an
        empty body changes nothing (Sleep's whole sync removes what is gone)."""
        wanted = {str(s) for s in stems if s}
        paths = [self.episodes_dir / f"{s}.md" for s in sorted(wanted)]
        bodies = self._episode_bodies([p for p in paths if p.is_file()])
        stats, _passages = self._sync_episode_bodies(bodies, only_stems=wanted)
        return stats

    def _episode_bodies(self, filepaths) -> list[tuple[str, str, dict]]:
        bodies: list[tuple[str, str, dict]] = []
        for filepath in filepaths:
            try:
                parsed = markdown_parser.parse(filepath)
            except Exception:
                continue
            fm = parsed.frontmatter or {}
            if fm.get(evidence.LOCKED_NOTE_KEY):
                continue   # G234: a retired locked note is in no index
            if window_join.kept_in(fm):
                continue   # G255: a relayed copy folded into its window episode, embedded there
            # Gate B2: the dropped-middle marker (the episode's own record) is blanked before chunking.
            body = evidence.mask_gaps(parsed.body, evidence.gap_ranges(fm, parsed.body)).strip()
            if not body:
                continue
            bodies.append((filepath.stem, body, {
                "episode_id": str(fm.get("id", filepath.stem)),
                "source": str(fm.get("source", "unknown")),
                "timestamp": str(fm.get("timestamp", "")),
                "title": str(sensitive_titles.title_shown(str(fm.get("title", "")), fm) or ""),
                "file_path": str(filepath),
            }))
        return bodies

    def _sync_all_episodes(self) -> tuple[dict[str, int], int, int]:
        """The whole folder's sync: ``(stats, passages, conversations with any)``."""
        from api.services import index_reads

        with _write_lock(self.db_path):   # the cut is read under it: see `_sync_episode_bodies`
            layout = self._episode_layout()
            stamps = {name[:-3]: (layout, stamp) for name, stamp in sorted(
                private_store.listing(self.episodes_dir, (".md",)).items())}
            found: dict[str, int] = {}

            def build(stem: str) -> tuple[list, None]:
                bodies = self._episode_bodies([self.episodes_dir / f"{stem}.md"])
                return _index_rows(self._passages(bodies, layout)), None

            def stage(table):
                rows = index_reads.rows(self.memory_path, "episodes", stamps, build, table)
                found["passages"], found["episodes"] = len(rows), len({row[0].rsplit("#", 1)[0] for row in rows})
                return rows

            stats = self._sync_kind_locked("episodes", stage, {CHUNKING_KEY: layout})
        self.last_sync["episodes"] = stats
        return stats, found["passages"], found["episodes"]

    @staticmethod
    def _passages(bodies, layout: str) -> list[tuple[str, str, dict]]:
        chars, overlap = _parse_chunking(layout)
        staged: list[tuple[str, str, dict]] = []
        for stem, body, base_meta in bodies:
            chunks = _chunk_episode_body(body, chars=chars, overlap=overlap)
            for chunk_idx, chunk in enumerate(chunks):
                meta = dict(base_meta)
                meta["chunk_index"] = chunk_idx
                meta["chunk_count"] = len(chunks)
                staged.append((f"{stem}#{chunk_idx}", chunk, meta))
        return staged

    def _sync_episode_bodies(self, bodies, only_stems: set[str] | None = None) -> tuple[dict[str, int], int]:
        # The cut is read under the write lock, with the diff it decides (review of #349): read before it, Sleep's
        # sync could stage the old cut while the background job was committing the new one, then find every passage
        # changed and re-embed the whole bank at the old cut inside Sleep — and stamp the old cut back.
        with _write_lock(self.db_path):
            layout = self._episode_layout()
            staged = self._passages(bodies, layout)
            stats = self._sync_kind_locked("episodes", staged, {CHUNKING_KEY: layout}, only_stems=only_stems)
        self.last_sync["episodes"] = stats
        return stats, len(staged)

    def similarity(self, query: str, texts: list[str], *, kind: str = "episodes") -> list[float]:
        """How near each of ``texts`` is to ``query`` (cosine), both embedded by the model ``kind``'s table was
        built with — the query as a query, the texts as passages, as that table's rows were. Computed now, never
        stored. Only with a model that runs on this machine (a hosted model would be sent the page's text at answer
        time — review of #381): a table built by any other, or none, raises :class:`SimilarityUnavailable`. An
        on-device model whose passage functions aren't loaded waits at most :data:`PASSAGE_LOAD_WAIT_S` for them
        (a dropped compile cache never stalls an answer); past it, and on a failed embed, this raises (the caller
        degrades)."""
        if not texts:
            return []
        info = self.index_info(kind)
        recorded = (info or {}).get("model")
        if not _named(recorded) or not runs_on_device(recorded):
            raise SimilarityUnavailable("no on-device model for this table")
        embed_fn, _model = self._query_embed_fn(kind, info)
        qvec = self._query_vector(query, kind)
        passages = getattr(embed_fn, "passages", None)
        if callable(passages):
            embed_fn = passages(wait=PASSAGE_LOAD_WAIT_S)
        docs = self._checked(embed_fn(list(texts), is_query=False), len(texts))
        norms = np.linalg.norm(docs, axis=1) * (float(np.linalg.norm(qvec)) or 1.0)
        norms[norms == 0] = 1.0
        return [float(x) for x in (docs @ qvec) / norms]

    def nearness(self, query: str, passages: "dict[str, list[str]]", *, kind: str = "episodes") -> dict[str, np.ndarray]:
        """Per group of fixed ``passages``, each one's cosine to ``query``, under :meth:`similarity`'s rule (a model on
        this machine, or :class:`SimilarityUnavailable`). The passages are embedded once per model, so a caller with
        fixed texts pays for one query. Never stored."""
        info = self.index_info(kind)
        recorded = (info or {}).get("model")
        if not _named(recorded) or not runs_on_device(recorded):
            raise SimilarityUnavailable("no on-device model for this table")
        embed_fn, _model = self._query_embed_fn(kind, info)
        qvec = self._query_vector(query, kind)
        qvec = qvec / (float(np.linalg.norm(qvec)) or 1.0)
        out: dict[str, np.ndarray] = {}
        for group, texts in passages.items():
            key = (str(recorded), group, tuple(texts))
            vectors = _FIXED_PASSAGES.get(key)
            if vectors is None:
                fn = embed_fn
                load = getattr(fn, "passages", None)
                if callable(load):
                    fn = load(wait=PASSAGE_LOAD_WAIT_S)
                vectors = self._checked(fn(list(texts), is_query=False), len(texts))
                norms = np.linalg.norm(vectors, axis=1, keepdims=True)
                norms[norms == 0] = 1.0
                vectors = vectors / norms
                _FIXED_PASSAGES[key] = vectors
            out[group] = vectors @ qvec
        return out

    def search_episodes(self, query: str, top_k: int = 3) -> list[dict]:
        return self._search_kind("episodes", query, top_k)

    def episode_chunking(self) -> str | None:
        """How the episode table's passages were cut (``EPISODE_CHUNKING``'s form), ``None`` when there is no table.
        A table written before layouts were recorded was cut as :data:`LEGACY_EPISODE_CHUNKING`."""
        if not self.db_path.exists():
            return None
        conn = self._connect()
        try:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'meta_episodes'").fetchone() is None:
                return None
            row = conn.execute("SELECT value FROM index_meta WHERE key = ?", (CHUNKING_KEY,)).fetchone()
        except sqlite3.OperationalError:
            return None
        finally:
            conn.close()
        return row[0] if row else LEGACY_EPISODE_CHUNKING

    def _episode_layout(self) -> str:
        """The layout this sync cuts episodes with: :data:`EPISODE_CHUNKING`, except in Sleep's own sync
        (``defer_model_switch``) when the table was cut another way and the background re-embed will re-cut it —
        then the recorded layout, so Sleep embeds only the new conversations and never re-embeds a whole bank."""
        if not self.defer_model_switch or getattr(self, "_injected", False):
            return EPISODE_CHUNKING
        recorded = self.episode_chunking()
        if recorded is None or recorded == EPISODE_CHUNKING or _parse_chunking(recorded) is None:
            return EPISODE_CHUNKING
        from api.services import embedding_models

        self._ensure_or_global()
        return recorded if embedding_models.reindexes_in_background(self.model_name) else EPISODE_CHUNKING

    # ---------- pending (sub-threshold) index ----------
    #
    # The file is `pending_store`'s (G141 PJ-0b, R-HP1): these methods keep
    # their names and contracts for Stage 2 and link recon and delegate every
    # read and write to that one module. The vectors below stay here.

    def _load_pending(self) -> list[PendingEntity]:
        return _store.load(self.memory_path)

    def _save_pending(self, entries: list[PendingEntity]) -> None:
        _store.save(self.memory_path, entries)

    def index_pending_entity(self, entity: PendingEntity) -> None:
        """Append/replace a sub-threshold entity in the store (no vec rebuild).

        Rebuilding the vec table per add would be O(N^2) embedding calls in a
        single sleep batch; call :meth:`rebuild_pending_index` once afterward.
        A replaced line's held claims are carried, never dropped
        (``pending_store.upsert``, G141 PJ-0b R-HP4).
        """
        _store.upsert(self.memory_path, entity)

    def rebuild_pending_index(self) -> int:
        entries = self._load_pending()
        self._rebuild_pending_index(entries)
        return len(entries)

    def list_pending(self) -> list[PendingEntity]:
        return self._load_pending()

    def pending_by_name(self, name: str) -> PendingEntity | None:
        return _store.held_line(self.memory_path, name)

    def promote_from_pending(self, entity_name: str) -> PendingEntity | None:
        """Remove and return an entry from the pending store, rebuild the index.

        G141 PJ-0b (R-HP4): an entry that still holds claims is returned but
        STAYS — it leaves through ``pending_store.release`` once Stage 5.56 has
        written its claims onto the new page — and nothing is rebuilt for it,
        since nothing left the store.
        """
        promoted, removed = _store.take(self.memory_path, entity_name)
        if removed:
            self._rebuild_pending_index(self._load_pending())
        return promoted

    def _rebuild_pending_index(self, entries: list[PendingEntity]) -> None:
        texts = [f"{e.name}: {e.description}".strip() for e in entries]
        rows_meta = [
            {
                "entity_name": e.name,
                "type": e.type,
                "source_episode": e.source_episode,
                "confidence": float(e.confidence),
            }
            for e in entries
        ]
        keep = [i for i, t in enumerate(texts) if t]
        if not keep:
            # An empty store leaves no table behind: its rows would name entities no longer pending.
            if self.db_path.exists():
                with _write_lock(self.db_path):
                    conn = self._connect()
                    try:
                        conn.execute("DROP TABLE IF EXISTS vec_pending")
                        conn.execute("DROP TABLE IF EXISTS meta_pending")
                        conn.commit()
                    finally:
                        conn.close()
            return
        # Synced by content hash like the other kinds (index-oom-1207): Stage 2 calls this on every batch, and
        # re-embedding all ~7,000 held names each time cost 16-20 s and 3.5 GB of footprint. Always the bank's
        # model, never a deferral: a table built with another model is rebuilt in full.
        staged = [(entries[i].name, texts[i], rows_meta[i]) for i in keep]
        with _write_lock(self.db_path):
            self.last_sync["pending"] = self._sync_kind_locked("pending", staged, bank_model=True)

    def search_pending(self, query: str, top_k: int = 5) -> list[dict]:
        return self._search_kind("pending", query, top_k)

    # ---------- claims index (derived from in-page ```claims blocks) ----------

    def index_claims(self) -> int:
        """Sync the claims index with the ` ```claims ` blocks in entity pages.

        Incremental by content hash like the other kinds (:meth:`_sync_kind`).

        Source of truth is the editable markdown page; this index is derived and
        disposable (D2 ADDENDUM). Only **currently-valid** claims are indexed
        (``valid_to is None``) — invalidated/closed claims live on in the page
        and in git for audit, but are excluded from retrieval. The embedded
        string is ``claim.text``; ``observer``/``context`` are stored as
        post-filter/pivot axes (mirrors the ``claims``-kind metadata in the D2
        index spec).
        """
        from api.services.claims import current_day, is_current, parse_claims

        if not self.entities_dir.exists():
            return 0
        from api.services import index_reads

        today = str(current_day())   # whether a claim is current depends on the day
        stamps = {name[:-3]: (today, *pages) for name, pages in index_reads.page_stamps(self.entities_dir).items()}

        def build(stem: str) -> tuple[list, None]:
            filepath = self.entities_dir / f"{stem}.md"
            staged: list[tuple[str, str, dict]] = []
            try:
                parsed = markdown_parser.parse(filepath)
            except Exception:
                return [], None
            for claim in parse_claims(parsed.body):
                if not is_current(claim):
                    continue  # only currently-valid claims are indexed
                text = (claim.text or "").strip()
                if not text:
                    continue
                staged.append((
                    f"{filepath.stem}:{claim.id}",
                    text,
                    {
                        "claim_id": claim.id,
                        "subject": claim.subject,
                        "predicate": claim.predicate,
                        "object": claim.object,
                        "observer": claim.observer,
                        "context": claim.context,
                        "epistemic": claim.epistemic,
                        "source_trust": claim.source_trust,
                        "confidence": float(claim.confidence),
                        "valid_from": claim.valid_from,
                        "valid_to": claim.valid_to,
                        "expected_end": claim.expected_end,
                        "superseded_by": claim.superseded_by,
                        "origin": claim.origin,
                        "file_path": str(filepath),
                    },
                ))
            return _index_rows(staged), None

        stats = self._sync_kind("claims", lambda table: index_reads.rows(
            self.memory_path, "claims", stamps, build, table))
        self.last_sync["claims"] = stats
        synced = stats["embedded"] + stats["reused"]
        logger.info(
            f"Vector claims index synced: {synced} valid claims "
            f"({stats['embedded']} embedded, {stats['reused']} reused, {stats['removed']} removed)"
        )
        return synced

    def search_claims(
        self,
        query: str,
        top_k: int = 5,
        *,
        observer: str | None = None,
        context: str | None = None,
    ) -> list[dict]:
        """KNN over currently-valid claims, with optional perspective filters.

        ``observer`` / ``context`` are SQL-free post-filters applied to the
        ``claims``-kind metadata. A claim carrying a ``superseded_by`` marker
        is never returned. G140 Q-R3 removed ``include_superseded``: this index
        holds only claims with no ``valid_to`` (``index_claims``) and
        ``claim_reconciler._close`` always stamps both fields, so the flag
        could only surface a marker-only claim no writer produces. History is
        the page's (MCP recall, ``cicada_get_perspective(history=true)``) and
        the FTS index's (G136 R10). Returns ``[]`` gracefully on a missing db
        or a missing ``claims`` table.
        """
        if not self.db_path.exists():
            return []
        conn = self._connect()
        try:
            # over-fetch so post-filtering doesn't starve the result set
            results = self._knn(conn, "claims", query, top_k * 3)
        except sqlite3.OperationalError as exc:
            logger.warning(f"vector_index.search_claims: query failed ({exc}); degrading to []")
            return []
        finally:
            conn.close()
        filtered: list[dict] = []
        for r in self._current_claim_hits(results):
            meta = r.get("metadata", {})
            if observer is not None and meta.get("observer") != observer:
                continue
            if context is not None and meta.get("context") != context:
                continue
            if meta.get("superseded_by"):
                continue
            filtered.append(r)
        return filtered[:top_k]

    def _current_claim_hits(self, results: list[dict]) -> list[dict]:
        """A derived vector can outlive a closure or edit; markdown decides now.

        Read each candidate page once. Never follow an indexed absolute path
        outside this bank, and never revive a deleted page from indexed text.
        """
        from api.services.claims import is_current, parse_claims
        from api.services.id_utils import resolve_entity_file

        pages: dict[Path, dict] = {}
        out = []
        for hit in results:
            meta = hit.get("metadata") or {}
            raw = meta.get("file_path")
            page = (self.entities_dir / Path(raw).name if raw else
                    resolve_entity_file(self.memory_path, str(meta.get("subject") or "")))
            if page is None:
                continue
            if page not in pages:
                try:
                    parsed = markdown_parser.parse(page)
                    pages[page] = ({} if parsed.frontmatter.get("status") == "dropped" else
                                   {c.id: c for c in parse_claims(parsed.body)})
                except Exception:
                    pages[page] = {}
            claim = pages[page].get(meta.get("claim_id"))
            if claim is None or not is_current(claim):
                continue
            out.append({**hit, "text": claim.text,
                        "metadata": {**meta, **claim.to_dict(), "claim_id": claim.id,
                                     "file_path": str(page)}})
        return out


#: Fixed texts' vectors, per model (:meth:`SqliteVecIndexer.nearness`). A few dozen short lines; derived, in memory only.
_FIXED_PASSAGES: dict[tuple, np.ndarray] = {}


class SimilarityUnavailable(RuntimeError):
    """No on-device model to compare texts with (:meth:`SqliteVecIndexer.similarity`)."""


#: How long an answer waits for an on-device model's passage functions to load (a warm load is ~1 s; a cold
#: Neural Engine compile ~90 s keeps loading in the background, and the answer goes on without the ranking).
PASSAGE_LOAD_WAIT_S = 1.5


def forget_passages(memory_path: Path, values: tuple[str, ...], episodes: tuple[str, ...] = ()) -> int:
    """G235: delete every stored passage holding one of these exact strings, or belonging to one of these conversations,
    from every table of the bank's index, with ``secure_delete`` so the bytes go too. The sync that follows embeds what the
    files say now. No embedding model is touched. Returns the rows removed; the value is a bound parameter, never in a
    statement or a log."""
    index = SqliteVecIndexer(Path(memory_path))
    if not index.db_path.exists() or not (values or episodes):
        return 0
    removed = 0
    with _write_lock(index.db_path):
        conn = index._connect()
        try:
            conn.execute("PRAGMA secure_delete=ON")
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'meta\\_%' ESCAPE '\\'")]
            for meta in tables:
                vec = "vec_" + meta[len("meta_"):]
                rowids: set[int] = set()
                for value in values:
                    rowids.update(r[0] for r in conn.execute(
                        f"SELECT rowid FROM {meta} WHERE instr(text, ?) > 0 OR instr(metadata, ?) > 0", (value, value)))
                for episode in episodes:
                    fragment = json.dumps({"episode_id": episode})[1:-1]
                    rowids.update(r[0] for r in conn.execute(
                        f"SELECT rowid FROM {meta} WHERE instr(metadata, ?) > 0", (fragment,)))
                for rowid in rowids:
                    conn.execute(f"DELETE FROM {vec} WHERE rowid = ?", (rowid,))
                    conn.execute(f"DELETE FROM {meta} WHERE rowid = ?", (rowid,))
                removed += len(rowids)
            conn.commit()
            if removed:
                _tidy(conn, [m[len("meta_"):] for m in tables])
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")   # the deleted text does not linger in the log either
        finally:
            conn.close()
    return removed


#: A vector table only grows by itself: sqlite-vec appends every insert to its last chunk (1,024 slots) and a deleted or
#: re-embedded row leaves an empty slot behind (a chunk is dropped only once it is wholly empty), so a page that changes
#: every night takes a new slot each time (G273, measured 2026-12-09 on the owner's bank: the pages table 37% full, 123 MB
#: holding 45 MB of vectors). Past both bars a table is rewritten from its own stored vectors: nothing is re-embedded,
#: every rowid (and so its ``meta_*`` row) is kept, and a query answers exactly as before.
COMPACT_BELOW_FILL = 0.6
COMPACT_MIN_EMPTY_SLOTS = 2048
#: Then, once free pages are a quarter of the file and at least 32 MB, one VACUUM gives the disk back.
VACUUM_FREE_SHARE = 0.25
VACUUM_MIN_FREE_BYTES = 32 * 1024 * 1024


def _slot_fill(conn: sqlite3.Connection, kind: str) -> tuple[int, int] | None:
    """``(rows, slots)`` of ``vec_<kind>``, or None when it has no table."""
    try:
        rows = conn.execute(f"SELECT count(*) FROM vec_{kind}_rowids").fetchone()[0]
        slots = conn.execute(f"SELECT coalesce(sum(size), 0) FROM vec_{kind}_chunks").fetchone()[0]
    except sqlite3.OperationalError:
        return None
    return int(rows), int(slots)


def compact_sparse(conn: sqlite3.Connection, kinds) -> dict[str, int]:
    """Rewrite each of ``kinds``' vector tables that passed both bars; returns the empty slots given back per kind. The
    caller holds ``_write_lock``. Each table is one transaction: a reader sees it whole, before or after."""
    done: dict[str, int] = {}
    for kind in kinds:
        fill = _slot_fill(conn, kind)
        if fill is None:
            continue
        rows, slots = fill
        if slots - rows < COMPACT_MIN_EMPTY_SLOTS or rows >= slots * COMPACT_BELOW_FILL:
            continue
        found = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                             (f"vec_{kind}",)).fetchone()
        if not found or not found[0]:
            continue
        if conn.in_transaction:
            conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        try:
            # A plain copy first: renaming a vec0 table leaves its shadow tables under the old name.
            conn.execute("CREATE TEMP TABLE _vec_compact(r INTEGER PRIMARY KEY, e BLOB)")
            conn.execute(f"INSERT INTO _vec_compact SELECT rowid, embedding FROM vec_{kind}")
            conn.execute(f"DROP TABLE vec_{kind}")
            conn.execute(found[0])
            conn.execute(f"INSERT INTO vec_{kind}(rowid, embedding) SELECT r, e FROM _vec_compact ORDER BY r")
            conn.execute("DROP TABLE _vec_compact")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        done[kind] = slots - rows
    return done


def vacuum_if_worth_it(conn: sqlite3.Connection) -> bool:
    """VACUUM when the free pages pass both bars; a busy file is left for the next time."""
    page = conn.execute("PRAGMA page_size").fetchone()[0]
    pages = conn.execute("PRAGMA page_count").fetchone()[0]
    free = conn.execute("PRAGMA freelist_count").fetchone()[0]
    if free * page < VACUUM_MIN_FREE_BYTES or free < pages * VACUUM_FREE_SHARE:
        return False
    if conn.in_transaction:
        conn.commit()
    try:
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.OperationalError as exc:   # another connection is writing: next time
        logger.debug(f"vector_index: vacuum deferred ({type(exc).__name__})")
        return False
    return True


def _tidy(conn: sqlite3.Connection, kinds) -> None:
    """Compaction and VACUUM after a write that removed or replaced rows. Never fails the write it follows."""
    try:
        done = compact_sparse(conn, kinds)
        vacuumed = vacuum_if_worth_it(conn) if done else False
        if done:
            logger.info(f"vector_index: compacted {sorted(done)} ({sum(done.values())} empty slots), vacuum={vacuumed}")
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"vector_index: compaction skipped ({type(exc).__name__})")


def runs_on_device(model_id: str | None) -> bool:
    """Whether ``model_id`` is a model this machine runs itself (a bundled or downloaded ONNX / Core ML model) —
    never a hosted one (OpenAI, OpenRouter), whatever its name says."""
    from api.services import onnx_embedder, providers

    mid = (model_id or "").strip()
    if not mid or providers._model_is_openai(mid) or providers._model_is_openrouter(mid):
        return False
    try:
        return onnx_embedder.find(mid) is not None
    except Exception:  # noqa: BLE001 — an unreadable models folder runs nothing
        return False


def _blob(vector) -> bytes:
    """A vector as the raw float32 bytes sqlite-vec stores. ``tolist()`` converts in C: the per-element Python loop it
    replaces was a GIL-held second per thousand-odd rows of a re-embed's write (byte-identical output)."""
    import sqlite_vec

    return sqlite_vec.serialize_float32(np.asarray(vector, dtype=np.float32).tolist())


def _text_hash(text: str) -> str:
    """The identity of an embedded text: what a sync compares to decide whether
    a stored vector is still the right one."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


#: A document set's rows as a sync compares them: ``(key, text, metadata JSON, text hash)``; ``text`` is ``None`` for a
#: row taken from the table itself (``index_reads.rows``). A stage is given the table's rows (``None``: build all).
Stage = Callable[["dict[str, tuple[int, str, str]] | None"], "list[tuple[str, str | None, str, str]]"]


def _index_rows(staged: list[tuple[str, str, dict]]) -> list[tuple[str, str | None, str, str]]:
    """``(key, text, metadata)`` rows with their metadata as stored, their text's hash, and a repeated key made unique."""
    rows = [(key, text, json.dumps(meta), _text_hash(text)) for key, text, meta in staged]
    return [(key, *row[1:]) for key, row in zip(_unique_keys(rows), rows)]


def _unique_keys(rows) -> list[str]:
    out: list[str] = []
    seen: dict[str, int] = {}
    for key, *_rest in rows:
        n = seen.get(key, 0)
        seen[key] = n + 1
        out.append(key if n == 0 else f"{key}~{n}")
    return out


def _parse_chunking(layout: str | None) -> tuple[int, int] | None:
    """``"1600/200"`` -> ``(1600, 200)``; ``None`` for anything else."""
    try:
        chars, overlap = (int(x) for x in str(layout or "").split("/"))
    except ValueError:
        return None
    return (chars, overlap) if chars > 0 and 0 <= overlap < chars else None


def _chunk_episode_body(body: str, *, chars: int = EPISODE_CHUNK_CHARS,
                        overlap: int = EPISODE_CHUNK_OVERLAP) -> list[str]:
    """Split an episode body into overlapping passages for embedding. The
    caller blanks a gate-B2 gap marker first (``evidence.mask_gaps``), exactly
    as the lexical index does, so a chunk still finds its passage and never
    embeds Cicada's own line."""
    body = body.strip()
    if not body:
        return []
    if len(body) <= chars:
        return [body]
    chunks: list[str] = []
    start = 0
    while start < len(body):
        end = start + chars
        if end < len(body):
            newline_pos = body.rfind("\n", max(start + 1, end - 300), end)
            if newline_pos > start:
                end = newline_pos + 1
        chunk = body[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(body):
            break
        start = max(end - overlap, start + 1)
    return chunks


#: What an entity's vector can be made from (Settings ``entity_embed_text``): ``full`` — today's — or ``prose``.
ENTITY_TEXT_MODES = ("full", "prose")
#: ``prose``'s cap on the embedded text: ~2k tokens, past every local model's window (EmbeddingGemma reads the first
#: 512 tokens) and well inside a hosted model's (OpenAI refuses past 8,191 tokens — the owner page's 5M characters
#: could never be embedded there). The page's head is what is kept: name, type, aliases, then its prose.
ENTITY_EMBED_MAX_CHARS = 8_000


def entity_text_mode(explicit: str | None = None) -> str:
    """``explicit`` when given, else the setting; anything unknown is today's ``full``."""
    mode = explicit
    if mode is None:
        try:
            from api.config import get_settings

            mode = getattr(get_settings(), "entity_embed_text", "full")
        except Exception:  # noqa: BLE001 — a settings read never stops an index build
            mode = "full"
    mode = str(mode or "full").strip().lower()
    return mode if mode in ENTITY_TEXT_MODES else "full"


def _entity_embed_text(fm: dict, body: str, stem: str, *, mode: str = "full") -> str:
    """Compose the text embedded for an entity.

    ``mode="prose"`` (2026-10-16, behind the ``entity_embed_text`` setting): the claims fence is left out — every
    claim has its own vector in the claims index, and on a page whose claims overflow into its ledger the fence is
    nearly all of the text (the synthetic owner page: 5.0M characters) — and the result is capped at
    :data:`ENTITY_EMBED_MAX_CHARS`.

    We embed **name + type + aliases + body** but deliberately exclude the
    free-form ``tags``: tags are highly repetitive across the graph (many
    nodes share ``career``/``robotics``/…), so embedding them injects a shared
    direction that dilutes discrimination between otherwise-distinct nodes.
    Tags remain available as filterable metadata. ``type`` is low-cardinality
    and genuinely informative ("FastAPI is a tool"), so it stays. This choice
    is a tunable knob — the index is derived, so changing it is just a reindex.
    """
    header = [str(fm.get("name", stem))]
    if fm.get("type"):
        header.append(f"({fm['type']})")
    aliases = fm.get("aliases") or []
    if aliases:
        header.append("aka: " + ", ".join(str(a) for a in aliases))
    if mode == "prose":
        from api.services import claims as claims_mod

        body = claims_mod.served_prose(body or "")[0]
    else:
        body = without_decay_marks(body or "")
    text = "\n".join(str(p) for p in [" ".join(header), body] if p).strip()
    if mode == "prose" and len(text) > ENTITY_EMBED_MAX_CHARS:
        text = text[:ENTITY_EMBED_MAX_CHARS].rstrip()
    return text


#: The claim keys decay's bookkeeping moves while the words stay (perf 2026-10-24): a night's decay charges each
#: claim's ``confidence`` and advances its ``decayed_through`` watermark (``faded_by_age`` marks one its age took
#: below the question line). In ``full`` mode they sat inside the embedded claims fence, so every page decay touched
#: (~1,500 a night on the owner's bank) hashed as changed and was re-embedded with the same words — ~30 ms a page
#: with the small on-device model, all cores busy. Left out of the embedded text, a page is re-embedded only when
#: what it says moves, and an entity vector no longer carries a confidence (confidence does not rank recall).
_DECAY_MARK = r'"(?:confidence|decayed_through|faded_by_age)": (?:null|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|"[^"\\]*")'
#: A mark after another key (``, "key": value`` before the next ``,`` or the closing brace), then one that opens the
#: object (``{"key": value, ``). Run in that order, every mark goes, however many sit side by side.
_DECAY_MARK_RE = re.compile(r", " + _DECAY_MARK + r"(?=[,}])")
_DECAY_MARK_FIRST_RE = re.compile(r"(?<=\{)" + _DECAY_MARK + r"(?:, )?")


def without_decay_marks(body: str) -> str:
    """``body`` with decay's bookkeeping keys (:data:`_DECAY_MARK_RE`) taken out of its claims fence's JSON lines.

    Only inside a ```claims block, and only the one-line JSON shape every claims writer renders
    (``claims._jsonl_line``): a key quoted in a claim's text is escaped (``\\"``) there and never matches, and prose
    outside the fence is untouched. A legacy YAML fence is left as it is (it is rewritten as JSON on its next write)."""
    if "```claims" not in body:
        return body
    from api.services.claims import _CLAIMS_BLOCK_RE

    return _CLAIMS_BLOCK_RE.sub(lambda m: _DECAY_MARK_FIRST_RE.sub("", _DECAY_MARK_RE.sub("", m.group(0))), body)


def _resolve_embed_fn(memory_path: Path | None = None) -> tuple[EmbedFn, str]:
    """Build the production embedding fn + its model name from Settings.

    Thin shim: the resolution logic now lives in
    :func:`api.services.providers.resolve_embed_fn` (openai / openrouter / local),
    which preserves the ``(embed_fn, model_name)`` contract and the
    ``embed_fn(texts, *, is_query=False) -> np.ndarray`` shape this index relies
    on. Kept here so callers (``_ensure_embed_fn``) don't have to move.

    Not exercised by unit tests (needs a key or a gated model download); the
    unit tests inject ``embed_fn`` directly. Covered by ``test_providers.py``
    (hermetic) and integration runs.
    """
    from api.services.providers import resolve_embed_fn

    # G182: the bank's own model (the person's choice, else what it already records, else the default).
    return resolve_embed_fn(memory_path=memory_path)

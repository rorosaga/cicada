"""G273: a vector table that only grew is rewritten from its own vectors once it is mostly empty slots."""
from __future__ import annotations

import hashlib

import numpy as np

from api.services import vector_index
from api.services.vector_index import SqliteVecIndexer


def _embed(texts: list[str], *, is_query: bool = False) -> np.ndarray:
    out = []
    for t in texts:
        seed = int.from_bytes(hashlib.sha256(t.encode()).digest()[:4], "little")
        out.append(np.random.default_rng(seed).standard_normal(16))
    return np.array(out, np.float32)


def _knn(indexer: SqliteVecIndexer, kind: str, q: np.ndarray, k: int = 10) -> list[str]:
    conn = indexer._connect()
    try:
        return [r[0] for r in conn.execute(
            f"SELECT m.key FROM vec_{kind} v JOIN meta_{kind} m ON m.rowid = v.rowid "
            f"WHERE v.embedding MATCH ? AND k = ? ORDER BY v.distance", (q.tobytes(), k))]
    finally:
        conn.close()


def _fill(indexer: SqliteVecIndexer, kind: str) -> tuple[int, int]:
    conn = indexer._connect()
    try:
        return vector_index._slot_fill(conn, kind)
    finally:
        conn.close()


def test_a_table_left_mostly_empty_by_changed_pages_is_compacted_and_answers_the_same(tmp_path, monkeypatch):
    monkeypatch.setattr(vector_index, "VACUUM_MIN_FREE_BYTES", 0)
    (tmp_path / "live").mkdir()
    (tmp_path / "fresh").mkdir()
    live = SqliteVecIndexer(tmp_path / "live", embed_fn=_embed)
    n = 3000
    staged = [(f"page-{i}", f"page {i} first", {"i": i}) for i in range(n)]
    live._sync_kind("entities", staged)
    assert _fill(live, "entities") == (n, 3072)
    size_before = live.db_path.stat().st_size

    # Three pages in four change: each takes a new slot and leaves its old one empty in a chunk still in use.
    staged = [(k, t if i % 4 == 0 else f"page {i} second", m) for i, (k, t, m) in enumerate(staged)]
    stats = live._sync_kind("entities", staged)
    assert stats["embedded"] == 2250 and stats["reused"] == 750

    rows, slots = _fill(live, "entities")
    assert rows == n and slots == 3072                       # 6,144 slots before compaction, 49% full
    assert live.db_path.stat().st_size < size_before * 1.2   # vacuumed: the dropped table's pages went back

    fresh = SqliteVecIndexer(tmp_path / "fresh", embed_fn=_embed)
    fresh._sync_kind("entities", staged)
    for q in _embed([f"query {j}" for j in range(5)]):
        assert _knn(live, "entities", q) == _knn(fresh, "entities", q)


def test_a_table_with_few_empty_slots_is_left_as_it_is(tmp_path):
    live = SqliteVecIndexer(tmp_path, embed_fn=_embed)
    staged = [(f"page-{i}", f"page {i}", {}) for i in range(1500)]
    live._sync_kind("entities", staged)
    live._sync_kind("entities", staged[:1400])   # 100 removed: far under both bars
    assert _fill(live, "entities") == (1400, 2048)

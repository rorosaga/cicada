"""index-oom-1207: a full vector build embeds in bounded pieces, a sentence-transformers embed holds a bounded
working set, and the held-names index embeds only the names it hasn't seen."""
from __future__ import annotations

import numpy as np

from api.services import providers, vector_index
from api.services.pending_store import PendingEntity
from api.services.vector_index import SqliteVecIndexer


def _recording_embed(calls: list[int]):
    def embed(texts: list[str], *, is_query: bool = False) -> np.ndarray:
        calls.append(len(texts))
        return np.array([[float(len(t) % 7) + 1.0, 1.0, float(i % 3)] for i, t in enumerate(texts)], np.float32)
    return embed


def test_a_full_build_embeds_in_bounded_chunks(tmp_path):
    calls: list[int] = []
    indexer = SqliteVecIndexer(tmp_path, embed_fn=_recording_embed(calls))
    n = vector_index.BULK_CHUNK * 3 + 17
    staged = [(f"page-{i}", f"text of page {i}", {"i": i}) for i in range(n)]

    stats = indexer._sync_kind("entities", staged)

    assert stats["embedded"] == n and stats["rebuilt"] == 1
    assert sum(calls) == n
    assert max(calls) <= vector_index.BULK_CHUNK
    assert len(calls) == 4


def test_a_small_sync_is_still_one_call(tmp_path):
    calls: list[int] = []
    indexer = SqliteVecIndexer(tmp_path, embed_fn=_recording_embed(calls))
    indexer._sync_kind("entities", [(f"p{i}", f"t{i}", {}) for i in range(40)])
    assert calls == [40]


class _Tokenizer:
    """One token per word; records every text length it is handed."""

    def __init__(self):
        self.seen: list[int] = []

    def __call__(self, texts, add_special_tokens=True, truncation=False, max_length=None, verbose=True):
        single = isinstance(texts, str)
        items = [texts] if single else texts
        out = []
        for t in items:
            self.seen.append(len(t))
            ids = list(range(len(t.split()) + (2 if add_special_tokens else 0)))
            out.append(ids[:max_length] if truncation and max_length else ids)
        return {"input_ids": out[0] if single else out}


class _FakeST:
    """Embeds a text as (its first word count up to the window, its length class): enough to check order and
    that a clipped text reads like the whole."""

    max_seq_length = 64

    def __init__(self):
        self.tokenizer = _Tokenizer()
        self.batches: list[list[int]] = []

    def encode_document(self, texts):
        lengths = [min(len(t.split()), self.max_seq_length) for t in texts]
        self.batches.append(lengths)
        return [[float(n), float(t.split()[0] == "w0" if t else 0)] for n, t in zip(lengths, texts)]


def test_st_documents_batches_by_area_clips_giants_and_keeps_order(monkeypatch):
    monkeypatch.setattr(providers, "ST_BATCH_AREA", 64 * 64)
    model = _FakeST()
    giant = " ".join(f"w{i}" for i in range(200_000))           # ~1.4 MB: the model reads 64 tokens of it
    texts = ["short text"] * 50 + [giant] + ["a b c d e f g h"] * 10

    out = providers._st_documents(model, texts)

    assert out.shape == (len(texts), 2)
    assert out[50, 0] == 64.0 and out[50, 1] == 1.0               # the giant reads as the model would read it whole
    assert out[0, 0] == 2.0 and out[51, 0] == 8.0                  # the caller's order
    assert max(model.tokenizer.seen) < len(giant)                  # never tokenized whole
    for lengths in model.batches:                                  # batch × longest² within the area
        assert len(lengths) * max(lengths) ** 2 <= 64 * 64 or len(lengths) == 1
        assert len(lengths) <= providers.ST_MAX_BATCH
    assert model.batches[0] == [64]                                # the full-window text alone


def test_st_documents_without_a_tokenizer_estimates():
    class Bare:
        def encode_document(self, texts):
            return [[1.0, float(len(t))] for t in texts]

    out = providers._st_documents(Bare(), ["x" * 10, "y"])
    assert out[:, 1].tolist() == [10.0, 1.0]


def test_sentence_transformers_load_on_the_cpu():
    seen = {}

    def factory(source, **kw):
        seen.update(kw, source=source)
        return object()

    providers._load_st(factory, "some/model")
    assert seen == {"source": "some/model", "device": "cpu"}

    class NameOnly:
        def __init__(self, name):
            self.name = name

    assert providers._load_st(NameOnly, "m").name == "m"


def _held(name: str, description: str) -> PendingEntity:
    return PendingEntity(name=name, type="person", description=description, source_episode="ep_001",
                         confidence=0.3, tags=[], history_entries=[])


def test_held_names_embed_only_what_is_new(tmp_path):
    (tmp_path / "entities").mkdir()
    calls: list[int] = []
    indexer = SqliteVecIndexer(tmp_path, embed_fn=_recording_embed(calls))
    for i in range(30):
        indexer.index_pending_entity(_held(f"name-{i}", f"mentioned once in talk {i}"))
    indexer.rebuild_pending_index()
    assert sum(calls) == 30

    calls.clear()
    indexer.rebuild_pending_index()                                # a later batch, nothing new
    assert calls == []

    indexer.index_pending_entity(_held("name-new", "a new one"))
    indexer.index_pending_entity(_held("name-3", "said again, another way"))
    indexer.rebuild_pending_index()
    assert sum(calls) == 2
    assert {r["metadata"]["entity_name"] for r in indexer.search_pending("a new one", top_k=40)} >= {"name-new"}

    calls.clear()
    indexer.promote_from_pending("name-5")                         # one leaves: a delete, no embed
    assert calls == []
    assert len(indexer.search_pending("talk", top_k=50)) == 30

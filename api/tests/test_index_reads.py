"""Speed win 1 (G237): an index sync reads only the documents whose rows can have moved (`index_reads`).

The rule under test: a table synced that way holds exactly what a sync that reads every document gives, whichever input
of a row moved; and the run's full pass finds and repairs what a sync missed, on every way out of a run.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
from datetime import date, timedelta

import pytest

from api.services import claims as claims_mod
from api.services import decay_held, index_reads, markdown_parser, save_folders, sleep_cycle, sleep_drain
from api.services.claims import Claim, write_claims
from api.services.vector_index import SqliteVecIndexer
from api.tests import _modes, drain_harness as h
from api.tests.test_index_incremental import CountingEmbedder, _bank, _entity, _episode

KINDS = ("entities", "episodes", "claims")


@pytest.fixture(autouse=True)
def _nothing_kept():
    index_reads.clear()
    yield
    index_reads.clear()


def _sync(memory, embed=None):
    idx = SqliteVecIndexer(memory, embed_fn=embed or CountingEmbedder(), model_name="fake-model")
    idx.index_entities(), idx.index_episodes(), idx.index_claims()
    return idx


def _table(memory, *, rowids=False):
    """Every row of the three tables, vectors included."""
    idx = SqliteVecIndexer(memory, embed_fn=CountingEmbedder(), model_name="fake-model")
    conn = idx._connect()
    try:
        out = {}
        for kind in KINDS:
            try:
                rows = conn.execute(f"SELECT m.key, m.hash, m.metadata, m.text, v.embedding, m.rowid FROM meta_{kind} m "
                                    f"JOIN vec_{kind} v ON v.rowid = m.rowid ORDER BY m.key").fetchall()
            except sqlite3.OperationalError:
                rows = []
            out[kind] = [tuple(r) if rowids else tuple(r)[:-1] for r in rows]
        return out
    finally:
        conn.close()


def _builds(run) -> int:
    before = index_reads.builds
    run()
    return index_reads.builds - before


def _as_a_full_read(memory):
    """The table now, after proving a sync that keeps nothing finds nothing to change in it."""
    held = _table(memory)
    index_reads.clear()
    idx = _sync(memory)
    for kind in KINDS:
        stats = idx.last_sync.get(kind) or {}
        assert not stats.get("embedded") and not stats.get("removed"), (kind, stats)
    assert _table(memory) == held
    return held


def _claim(n, **kw):
    return Claim(id=f"clm-{n}", subject="alpha", predicate="uses", object=f"thing {n}", text=f"alpha uses thing {n}", **kw)


def _seed(tmp_path):
    memory = _bank(tmp_path)
    _entity(memory, "alpha", write_claims("## Summary\npython web\n", [_claim(1), _claim(2)]))
    _entity(memory, "beta", "## Summary\nguitar music\n")
    _episode(memory, 1, "python talk")
    _episode(memory, 2, "graph memory " * 400)
    _episode(memory, 3, "a saved link", source="bookmark")
    markdown_parser.write(memory / "entities" / "media-link.md",
                          {"name": "A link", "type": "media", "status": "active", "confidence": 0.8,
                           "source_episodes": ["ep_2026-06-01_003"]}, "## Summary\nsleep cycle\n")
    return memory


def test_a_second_sync_reads_nothing_and_a_change_reads_that_document_alone(tmp_path):
    memory = _seed(tmp_path)
    assert _builds(lambda: _sync(memory)) == 3 + 3 + 3
    assert _builds(lambda: _sync(memory)) == 0
    _entity(memory, "beta", "## Summary\nguitar python\n")
    emb = CountingEmbedder()
    assert _builds(lambda: _sync(memory, emb)) == 2 and len(emb.seen) == 1   # its page row and its claims
    _episode(memory, 4, "sleep talk")
    (memory / "episodes" / "ep_2026-06-01_001.md").unlink()
    assert _builds(lambda: _sync(memory)) == 1
    rows = _as_a_full_read(memory)
    assert {r[0].split("#")[0] for r in rows["episodes"]} == {f"ep_2026-06-01_{n:03d}" for n in (2, 3, 4)}


def test_a_row_rests_on_more_than_its_page(tmp_path, monkeypatch):
    """Every input of a row that lives outside the page's own file, moved alone."""
    memory = _seed(tmp_path)
    _sync(memory)

    def row(kind, key):
        return next(r for r in _table(memory)[kind] if r[0] == key)

    # The decay state held off the page.
    fm = markdown_parser.parse(memory / "entities" / "beta.md").frontmatter
    decay_held.path_for(memory).write_text(json.dumps(
        {"version": 1, "pages": {"beta": [fm["confidence"], fm.get("decayed_through"), 0.7961, "2026-06-02"]}}))
    _sync(memory)
    assert json.loads(row("entities", "beta")[2])["confidence"] == 0.7961
    # Why a saved thing was saved: the person's answer, then a folder's reason, both kept elsewhere.
    ep = memory / "episodes" / "ep_2026-06-01_003.md"
    parsed = markdown_parser.parse(ep)
    markdown_parser.write(ep, {**parsed.frontmatter, "saved_why": {"text": "for the guitar", "at": "2026-06-02T10:00:00"}},
                          parsed.body)
    _sync(memory)
    assert "for the guitar" in row("entities", "media-link")[3]
    monkeypatch.setattr("api.services.saved_join.page_reason", lambda *_a: "for the web")   # an answered save is asked
    _sync(memory)
    assert "for the web" in row("entities", "media-link")[3]
    monkeypatch.undo()
    _sync(memory)
    _as_a_full_read(memory)


def test_a_folders_reason_reaches_its_saves(tmp_path):
    memory = _seed(tmp_path)
    reasons = index_reads.Reasons(memory)
    kept = reasons.signature({"type": "media", "source_episodes": ["ep_2026-06-01_003"]}, "")
    assert kept[0] == "held" and index_reads.Reasons(memory).now(kept) == kept
    store = memory / save_folders.STORE
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps({"version": 1, "folders": {}}))
    assert index_reads.Reasons(memory).now(kept) != kept


def test_a_claim_leaves_the_index_the_day_it_ends(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    today = date.today()
    _entity(memory, "alpha", write_claims("## Summary\npython\n", [_claim(1), _claim(2, expected_end=str(today))]))
    _sync(memory)
    assert len(_table(memory)["claims"]) == 2
    monkeypatch.setattr(claims_mod, "current_day", lambda: today + timedelta(days=1))
    _sync(memory)
    assert [r[0] for r in _table(memory)["claims"]] == ["alpha:clm-1"]


def test_a_row_another_writer_took_or_left_is_put_right(tmp_path):
    memory = _seed(tmp_path)
    _sync(memory)
    want = _table(memory)
    idx = SqliteVecIndexer(memory, embed_fn=CountingEmbedder(), model_name="fake-model")
    conn = idx._connect()
    conn.execute("DELETE FROM meta_episodes WHERE key = 'ep_2026-06-01_001#0'")
    conn.execute("UPDATE meta_claims SET metadata = '{}' WHERE key = 'alpha:clm-1'")
    conn.commit()
    conn.close()
    _sync(memory)
    assert _table(memory) == want


def test_a_table_built_whole_embeds_every_text(tmp_path):
    memory = _seed(tmp_path)
    _sync(memory)
    wider = CountingEmbedder(dim_pad=3)   # the same model name, another width: nothing stored is reusable
    _entity(memory, "beta", "## Summary\nmusic\n")
    SqliteVecIndexer(memory, embed_fn=wider, model_name="fake-model").index_entities()
    assert all(isinstance(t, str) for t in wider.seen) and len(_table(memory)["entities"]) == 3


def test_the_full_pass_counts_and_repairs_a_change_with_no_mark(tmp_path):
    memory = _seed(tmp_path)
    _sync(memory)
    page = memory / "entities" / "beta.md"
    st = page.stat()
    page.write_text(page.read_text().replace("guitar", "python"))   # the same size, and its time put back
    os.utime(page, ns=(st.st_atime_ns, st.st_mtime_ns))
    _sync(memory)
    assert "guitar" in next(r for r in _table(memory)["entities"] if r[0] == "beta")[3]
    assert index_reads.owed(memory)
    with index_reads.audit() as found:
        _sync(memory)
    assert (found.differences, index_reads.owed(memory)) == (1, False)
    _as_a_full_read(memory)
    with index_reads.audit() as again:
        _sync(memory)
    assert (again.checked, again.differences) == (0, 0)


# --- a whole run ----------------------------------------------------------------------------------------------------

def _run(tmp_path, monkeypatch, *, keep: bool, n=6, hook=None):
    """A drain of three batches over a real index. ``keep=False`` is the sync as it was: every document read."""
    memory = h.seed_bank(tmp_path, h.episode_ids(n), extra=lambda m: _entity(
        m, "beta", write_claims("## Summary\nguitar\n", [_claim(1)])))
    rig = h.install(monkeypatch)
    if hook:
        hook(rig)

    def indexer(path, **_k):
        if not keep:
            index_reads.clear()
        return SqliteVecIndexer(path, embed_fn=CountingEmbedder(), model_name="fake-model")

    monkeypatch.setattr("api.services.vector_index.SqliteVecIndexer", indexer)
    built: list[set] = []
    real = sleep_cycle._sync_vector_indexes

    def sync(path):
        seen: set[str] = set()
        rows = index_reads.rows

        def spy(bank, kind, documents, build, table, rests_on=None):
            return rows(bank, kind, documents, lambda d: (seen.add(f"{'episodes' if kind == 'episodes' else 'entities'}/{d}.md"),
                                                          build(d))[1], table, rests_on)
        index_reads.rows = spy
        try:
            return real(path)
        finally:
            index_reads.rows = rows
            built.append(seen)

    monkeypatch.setattr(sleep_cycle, "_sync_vector_indexes", sync)
    asyncio.run(sleep_cycle.run(h.settings(memory, sleep_max_episodes_per_cycle=2), "sleep_t", user_triggered=True, drain=True))
    return memory, built


def _files(memory):
    """Every file's bytes, the time of day a run stamped (``read_at``) apart: the clock ticks between two runs."""
    return {str(p.relative_to(memory)): re.sub(rb"(\d{4}-\d\d-\d\d)T12:0\d:[\d.]+", rb"\1", p.read_bytes()) for p in sorted(memory.rglob("*"))
            if p.is_file() and ".git" not in p.parts and "vector_index.db" not in p.name and "search_index" not in p.name}


def test_a_run_leaves_the_same_files_and_the_same_index_either_way(tmp_path, monkeypatch, pinned_clock):
    got = []
    for keep in (False, True):
        root = tmp_path / "run"
        root.mkdir()
        with monkeypatch.context() as patch:
            memory, built = _run(root, patch, keep=keep)
        got.append((_files(memory), _table(memory, rowids=True)))
        if keep:
            assert sleep_cycle.get_sleep_state().touched_differences == 0
            # What each batch read for the index is what git says it changed, or more: never less.
            commits = [c for c in h.git(memory, "log", "--reverse", "--format=%H", "--grep=batch").split()]
            changed = [{f for f in h.git(memory, "show", "--name-only", "--format=", c).split()
                        if f.startswith(("entities/", "episodes/"))} for c in commits]
            assert len(changed) == 3 and all(changed)
            for read, files in zip(built, changed):
                assert files <= read
            assert len(built[1]) == 4   # its two conversations and their two pages, of eleven documents
        _modes.rmtree(root)   # both runs at one path: a row holds its page's
    assert got[0][1] == got[1][1]
    assert got[0][0].keys() == got[1][0].keys()
    assert [k for k in got[0][0] if got[0][0][k] != got[1][0][k]] == []


def _stops(rig):
    async def cancel(batch_no, _episodes):
        if batch_no == 3:
            sleep_cycle.request_cancel()
    rig.on_extract = cancel


def _crashes(rig):
    async def crash(calls):
        if calls == 3:
            raise RuntimeError("the disk went away")
    rig.on_generate = crash


def _limited(rig):
    async def limit(batch_no, _episodes):
        if batch_no == 3:
            raise RuntimeError("limit")
    rig.on_extract = limit


@pytest.mark.parametrize("way", [_stops, _crashes, _limited])
def test_the_full_pass_runs_on_every_way_out(tmp_path, monkeypatch, way):
    if way is _limited:
        monkeypatch.setattr(sleep_drain, "classify", lambda *_a, **_k: sleep_drain.DrainStop("plan_limit", "The plan's limit."))
    memory, _built = _run(tmp_path, monkeypatch, keep=True, hook=way)
    assert sleep_cycle.get_sleep_state().touched_differences == 0
    assert sleep_cycle.get_sleep_state().edge_differences == 0   # the pages its edges and hubs were drawn from
    assert not index_reads.owed(memory)
    _as_a_full_read(memory)

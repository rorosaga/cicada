"""A lookup takes the word index's rows in one step, not one by one (G238, 2026-12-11).

``sqlite3`` gives the interpreter lock up around every row it steps to, so a loop over one row per conversation, beside
one busy thread, took 8.6 s on a bank of 16,280 conversations and 0.03 s once SQLite gathered the rows itself. These
tests count the rows Python steps over, which no machine's load moves. Synthetic banks only.
"""
from __future__ import annotations

import sqlite3

import pytest

from api.services import ask_sources, history_index, hook_recall, markdown_parser, saved_lookup, search_index


def _bank(tmp_path, name: str, n: int):
    memory = tmp_path / name
    for sub in ("entities", "episodes", "inbox"):
        (memory / sub).mkdir(parents=True)
    for i in range(n):
        word = "postgres" if i % 4 == 0 else "errands"
        meta = {"id": f"ep_2025-03-14_{i:03d}", "timestamp": "2025-03-14T10:00:00+00:00", "processed": True,
                "source": "import"}
        if i == 1:
            meta["source"] = history_index.HISTORY_SOURCE
        markdown_parser.write(memory / "episodes" / f"ep_2025-03-14_{i:03d}.md", meta,
                              f"user: alpha-project keeps its {word} notes number {i}.\n")
        markdown_parser.write(memory / "entities" / f"link-{i:03d}.md",
                              {"name": f"Postgres guide {i}", "type": "media", "status": "active"},
                              f"## Summary\nA guide about postgres joins, part {i}.\n\n```claims\n"
                              f"- id: clm_{i:03d}\n  text: \"part {i} covers postgres\"\n  subject: link-{i:03d}\n"
                              f"  predicate: covers\n  object: {'postgres' if i % 4 == 0 else 'errands'} {i}\n```\n")
    assert search_index.ensure_fresh(memory, wait=True) == "ready"
    return memory


class _Cursor(sqlite3.Cursor):
    stepped = 0

    def __next__(self):
        row = super().__next__()
        _Cursor.stepped += 1
        return row

    def fetchall(self):
        rows = super().fetchall()
        _Cursor.stepped += len(rows)
        return rows


class _Connection(sqlite3.Connection):
    def cursor(self, factory=_Cursor):
        return super().cursor(factory)

    def execute(self, sql, params=()):
        return self.cursor().execute(sql, params)


def _stepped(monkeypatch, read, memory) -> int:
    read(memory)                                  # what is kept between calls is not this test's subject
    real = sqlite3.connect
    with monkeypatch.context() as patch:
        patch.setattr(search_index.sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "factory": _Connection}))
        _Cursor.stepped = 0
        read(memory)
    return _Cursor.stepped


def _hook_topic(memory):
    with search_index.Reader(memory) as reader:
        return hook_recall._topic_weights(reader, ["postgres"])


READS = {
    "ask-words": lambda m: ask_sources._lexical(m, {"postgres", "notes"}, common_share=1.0),
    "rare-words": lambda m: ask_sources.rare_word_conversations(m, "postgres notes for alpha", 3),
    "saved-item": lambda m: saved_lookup.find(m, "postgres joins guide", k=3),
    "hook-topic": _hook_topic,
    "stamps": lambda m: search_index._load_state(search_index.db_path(m)),
}


@pytest.mark.parametrize("read", list(READS))
def test_a_lookup_steps_over_no_more_rows_on_a_larger_bank(tmp_path, monkeypatch, read):
    small, large = _bank(tmp_path, "small", 24), _bank(tmp_path, "large", 96)
    few, many = (_stepped(monkeypatch, READS[read], m) for m in (small, large))
    assert max(few, many) <= 12, f"{read}: {few} rows at 24 conversations, {many} at 96"


def test_the_counter_sees_a_row_by_row_loop(tmp_path, monkeypatch):
    def loop(memory):
        with search_index.Reader(memory) as reader:
            return [r for r in reader.conn.execute("SELECT id FROM docs")]
    assert _stepped(monkeypatch, loop, _bank(tmp_path, "bank", 24)) >= 48


def test_rows_at_once_are_the_rows_in_their_order(tmp_path):
    memory = _bank(tmp_path, "bank", 24)
    with search_index.Reader(memory) as reader:
        sql = "SELECT id, ref, meta FROM docs WHERE kind = ? ORDER BY ref DESC"
        assert [tuple(r) for r in search_index.rows_at_once(reader.conn, "id, ref, meta", sql, ("episode",))] \
            == reader.conn.execute(sql, ("episode",)).fetchall()
        match = "SELECT rowid FROM pas WHERE pas MATCH ? LIMIT ?"
        for word, cap in (('"postgres"*', 3), ('"postgres"*', 5000), ('"nothing"*', 10)):
            assert search_index.rowids_at_once(reader.conn, match, (word, cap)) \
                == [r for (r,) in reader.conn.execute(match, (word, cap))]


def test_an_index_only_conversation_is_still_left_out(tmp_path):
    memory = _bank(tmp_path, "bank", 24)
    _weights, ranked, _held = ask_sources._lexical(memory, {"alpha"}, common_share=1.0)
    assert "ep_2025-03-14_001" not in ranked and len(ranked) == 23

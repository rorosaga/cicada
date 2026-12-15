"""Recall quotes the key facts a question is about, not the page's first ones (G274, settled-facts).

On LoCoMo's slept banks the facts a list question needed were on the page 30 times of 32 and in recall's block 10: a page
was quoted from its top whatever was asked. Synthetic pages only."""
from __future__ import annotations

from pathlib import Path

import pytest

from api.services import markdown_parser, mcp_tools, vector_index

#: Distinct facts (each its own day), so recall's fold of repeats keeps every one.
FILLER = [f"- Bob moved a lamp to the blue shelf on 2025-01-{d:02d} before opening." for d in range(1, 31)]
TRIPS = ["- Bob visited Lisbon in March 2025.", "- Bob stayed in Oslo for a week in June 2025."]


def _body(facts):
    return "## Summary\nBob is a shopkeeper.\n\n## Key Facts\n" + "\n".join(facts) + "\n"


def _quote(body, *, max_chars=700, **kw):
    return mcp_tools._type_aware_truncate(body, "person", max_chars=max_chars, collapse=True, **kw)


def _facts(text):
    return [ln for ln in text.splitlines() if ln.startswith("- ") and "more on the full page" not in ln]


def test_the_facts_a_question_names_are_quoted_from_anywhere_on_the_page():
    body = _body(FILLER + ["- Bob keeps two beehives behind the shop."])
    plain = _quote(body, max_chars=700)
    picked = _quote(body, max_chars=700, about={"beehiv"})
    assert "beehives" not in plain and "beehives" in picked
    assert len(picked) <= 700 + 60                                # the same room, the cut still said in words
    assert "more on the full page" in picked


def test_nearness_finds_the_items_that_share_no_word_with_the_question():
    body = _body(FILLER[:10] + TRIPS + FILLER[10:])

    def similar(texts):
        return [0.9 if ("Lisbon" in t or "Oslo" in t) else 0.1 for t in texts]

    picked = _quote(body, max_chars=700, about={"citi"}, similar=similar)
    assert "Lisbon" in picked and "Oslo" in picked
    facts = _facts(picked)
    assert facts == [ln for ln in body.splitlines() if ln in facts]   # in page order


def test_a_page_that_fits_and_a_question_that_is_only_the_name_read_as_before():
    short = _body(TRIPS)
    assert _quote(short, about={"citi"}) == _quote(short)
    long = _body(FILLER + TRIPS)
    about = mcp_tools._about("Bob Example", "bob-example", {"name": "Bob Example", "aliases": ["Bobby"]})
    assert about == set()
    assert _quote(long, max_chars=700, about=about) == \
        _quote(long, max_chars=700)


def test_a_word_on_every_line_ranks_below_a_rare_one():
    lines = FILLER + ["- Bob repaired the shelf with walnut."]
    assert lines[-1] in mcp_tools.pick_lines(lines, {"shelf", "walnut"}, 200)


def test_the_fold_note_is_never_quoted_as_a_fact():
    repeats = ["- Bob keeps beehives behind the shop."] * 5
    picked = _quote(_body(repeats + FILLER), max_chars=600, about={"beehiv"})
    assert "repeat the facts above" not in picked


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox", "hubs"):
        (memory / sub).mkdir(parents=True)
    markdown_parser.write(memory / "entities" / "bob-example.md",
                          {"name": "Bob Example", "type": "person", "status": "active", "aliases": [], "related": []},
                          _body(FILLER + TRIPS))
    return memory


def _recall(memory: Path, query: str) -> str:
    ctx = mcp_tools.ToolContext(memory_path=lambda: memory, session_id="", harness="unknown", read_surface="ask",
                                available=frozenset({"cicada_recall"}), raw_excerpts=False, local_files=False,
                                post=lambda path, payload: {})
    return str(mcp_tools.recall(ctx, query))


def test_recall_ranks_the_best_pages_facts_by_meaning_and_still_answers_without_an_index(bank, monkeypatch):
    class _Index:
        def __init__(self, *a, **k):
            pass

        def search_entities(self, query, top_k=8):
            return [{"text": "Bob", "score": 0.9, "metadata": {"entity_id": "bob-example"}}]

        def similarity(self, query, texts, *, kind="episodes"):
            return [0.9 if ("Lisbon" in t or "Oslo" in t) else 0.1 for t in texts]

        def __getattr__(self, name):
            raise RuntimeError("not in this bank")

    monkeypatch.setattr(mcp_tools, "RECALL_TOP_BODY", 900)
    monkeypatch.setattr(vector_index, "SqliteVecIndexer", _Index)
    reply = _recall(bank, "Bob Example cities")
    assert "Lisbon" in reply and "Oslo" in reply

    class _NoIndex:
        def __init__(self, *a, **k):
            raise RuntimeError("no vector index in this bank")

    monkeypatch.setattr(vector_index, "SqliteVecIndexer", _NoIndex)
    assert "Bob Example" in _recall(bank, "Bob Example walnut")

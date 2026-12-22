"""G288: search, recall and Ask reach the end of a long page, where new facts are written.

Word search read a page's first 8,000 characters, recall ranked its first 400 bullets, and Ask broke a tie by the oldest.
Synthetic pages only."""
from __future__ import annotations

import sqlite3

import pytest

from api.services import ask_service, backlog, bank_index, mcp_tools, markdown_parser, search_index, search_service, text_fold

LATE = "- Alpha project keeps its backups in Reykjavik with a vendor called Nordlys."


@pytest.fixture(autouse=True)
def _fresh_state():
    bank_index.invalidate()
    search_index.reset()
    yield
    search_index.reset()
    bank_index.invalidate()


@pytest.fixture
def bank(tmp_path):
    memory = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox", "hubs"):
        (memory / sub).mkdir(parents=True)
    return memory


def _page(memory, ref, facts, **fm):
    name = ref.replace("-", " ").capitalize()
    markdown_parser.write(memory / "entities" / f"{ref}.md",
                          {"name": name, "type": "project", "status": "active", "aliases": [], "tags": [], "related": [], **fm},
                          f"## Summary\n{name} is a web service.\n\n## Key Facts\n" + "\n".join(facts) + "\n")


def _notes(n, name="Alpha project"):
    return [f"- {name} note {i}: the team met about item {i}." for i in range(n)]


def _found(memory, q, mode="prefix", kinds=("entity",)):
    return search_service.search(memory, q, kinds=kinds, mode=mode, freshness_ttl_s=0)


def _fresh(memory):
    assert search_index.ensure_fresh(memory, wait=True, max_age_s=0) == "ready"


# --- word search ---------------------------------------------------------------------------


@pytest.mark.parametrize("n", [20, 200, 1000])
def test_a_word_in_the_last_fact_finds_the_page_however_long_it_is(bank, n):
    _page(bank, "alpha-project", [*_notes(n - 1), LATE])
    _fresh(bank)
    for q in ("Nordlys", "alpha project backups", "backups reykjavik nordlys"):
        assert [h.id for h in _found(bank, q).results] == ["alpha-project"], q
    hit = _found(bank, "Nordlys")
    assert "Nordlys" in hit.results[0].snippet, "the snippet shows the fact that matched"
    assert hit.totals["entity"] == 1


def test_pieces_hold_whole_lines_and_every_line_past_the_row():
    text = "\n".join(f"- fact {i} " + "word " * (i % 60) for i in range(600))
    pieces = search_index.tail_pieces(text)
    lines = "\n".join(pieces).split("\n")
    assert lines == text.split("\n")[-len(lines):], "whole lines, in order, to the end"
    assert len("\n".join(lines)) >= len(text) - search_index.BODY_CHARS, "nothing past the row is left out"
    assert search_index.tail_pieces("x" * search_index.BODY_CHARS) == []


def test_a_long_page_never_goes_ahead_of_a_page_holding_as_many_of_the_words(bank):
    """The long page holds every word, but scattered; then in one late fact. Neither outranks the short page's own row."""
    _page(bank, "beta-studio", ["- Beta studio stores lanterns in Torholm."])
    scattered = [*_notes(300), "- Alpha project bought lanterns.", *_notes(200), "- Alpha project visited Torholm."]
    _page(bank, "alpha-project", scattered)
    _fresh(bank)
    assert [h.id for h in _found(bank, "lanterns torholm").results] == ["beta-studio"]
    _page(bank, "alpha-project", [*scattered, "- Alpha project sold lanterns in Torholm."])
    _fresh(bank)
    for mode in ("prefix", "hybrid"):
        assert [h.id for h in _found(bank, "lanterns torholm", mode).results] == ["beta-studio", "alpha-project"]
    ranked = [h.id for h in _found(bank, "a page about lanterns kept somewhere in torholm", "hybrid").results]
    assert ranked[:2] == ["beta-studio", "alpha-project"]


def test_a_described_late_fact_goes_ahead_of_pages_holding_fewer_of_its_words(bank):
    for i in range(6):
        _page(bank, f"other-{i}", [f"- Other {i} keeps backups."])
    _page(bank, "alpha-project", [*_notes(600), LATE])
    _fresh(bank)
    top = _found(bank, "which one keeps the backups in reykjavik with nordlys", "hybrid").results[0]
    assert top.id == "alpha-project" and "Nordlys" in top.snippet


def test_words_spread_over_neighbouring_facts_do_not_outrank_a_page_that_holds_them(bank):
    """One piece holds all four words, no fact of it more than one; the short page's own row holds three."""
    _page(bank, "beta-studio", ["- Beta studio stores copper lanterns in Torholm."])
    _page(bank, "alpha-project", [*_notes(500), *(f"- Alpha project saw {w}." for w in ("copper", "lanterns", "Torholm", "velvet"))])
    _fresh(bank)
    ranked = [h.id for h in _found(bank, "something about copper lanterns from torholm or velvet", "hybrid").results]
    assert ranked[:2] == ["beta-studio", "alpha-project"]


def test_a_late_page_past_a_full_candidate_list_has_no_vote_and_ties_keep_their_names(bank):
    for i in range(12):
        _page(bank, f"other-{i:02d}", ["- It keeps copper lanterns."], name=f"Other {chr(ord('z') - i)}")
    _page(bank, "alpha-project", [*_notes(500), "- Alpha project saw copper.", "- Alpha project saw lanterns."])
    _page(bank, "copper-lab", [*_notes(500, "Copper lab"), "- Copper lab bought lanterns."])
    _fresh(bank)
    with search_index.Reader(bank) as reader:
        def leg(per_kind):
            ctx = search_service._Ctx(bank, reader, "something about those copper lanterns", ["copper", "lanterns"], ["entity"],
                                      per_kind, "hybrid", terms=["copper", "lanterns"])
            assert ctx.described
            return [p.doc.ref for p in search_service._lexical_pages(ctx, ["ent"])]
        full, whole = leg(2), leg(8)
    others = [r for r in whole if r.startswith("other-")]
    assert others == [f"other-{i:02d}" for i in reversed(range(12))], "equal pages are ordered by name, as before"
    assert whole[0] == "copper-lab", "a late fact of a page the query names still leads"
    assert whole[-1] == "alpha-project"
    # Twelve pages hold as much, so both facts land past the cut; sharing a name word must not lift one back in.
    assert full and all(r.startswith("other-") for r in full)


def test_two_fills_at_once_cut_each_page_once(bank):
    import threading

    for i in range(5):
        _page(bank, f"other-{i}", _notes(300, f"Other {i}"))
    _fresh(bank)
    _as_before(bank)
    done = []
    workers = [threading.Thread(target=lambda: done.append(search_index.fill_tails(bank))) for _ in range(3)]
    [w.start() for w in workers]
    [w.join() for w in workers]
    assert sorted(done) == [0, 0, 5]


def test_an_edit_a_drop_and_a_removal_leave_no_old_piece(bank):
    _page(bank, "alpha-project", [*_notes(400), LATE])
    _fresh(bank)
    _page(bank, "alpha-project", [*_notes(400), "- Alpha project moved to Halora."])
    _fresh(bank)
    assert not _found(bank, "Nordlys").results and _found(bank, "Halora").results
    _page(bank, "alpha-project", [*_notes(400), LATE], status="dropped")
    _fresh(bank)
    assert not _found(bank, "Nordlys").results
    (bank / "entities" / "alpha-project.md").unlink()
    _fresh(bank)
    with search_index.Reader(bank) as r:
        assert r.conn.execute("SELECT (SELECT count(*) FROM tail) + (SELECT count(*) FROM tailed)").fetchone()[0] == 0


def test_a_saved_page_and_a_backlog_item_are_searched_to_the_end(bank):
    _page(bank, "media-long-read", [*_notes(400), LATE], type="media")
    _page(bank, "alpha-project", _notes(3))
    backlog.add_item(bank, project="alpha-project", title="Cache the timeline", author="user",
                     description="A long one.")
    for i in range(6):
        backlog.add_note(bank, project="alpha-project", item="AP1", author="user",
                         note="\n".join(_notes(40)) + ("\nThe culprit is Zepwick." if i == 5 else ""))
    _fresh(bank)
    assert [h.id for h in _found(bank, "Nordlys", kinds=("media",)).results] == ["media-long-read"]
    assert [h.name for h in _found(bank, "Zepwick", kinds=("backlog",)).results] == ["Cache the timeline"]


# --- an index written before the pieces ----------------------------------------------------


def _as_before(memory):
    """The index as the code before `tail` wrote it."""
    with sqlite3.connect(search_index.db_path(memory)) as conn:
        conn.execute("DROP TABLE tail")
        conn.execute("DROP TABLE tailed")
    search_index.reset()


def test_an_older_index_gets_its_pieces_without_a_rebuild_and_answers_meanwhile(bank, monkeypatch):
    _page(bank, "alpha-project", [*_notes(400), LATE])
    _page(bank, "beta-studio", ["- Beta studio is small."])
    _fresh(bank)
    _as_before(bank)
    monkeypatch.setattr(search_index, "_full_build", lambda *a: pytest.fail("an older index is never rebuilt for this"))
    monkeypatch.setattr(search_index, "_spawn", lambda *a: None)          # the background worker has not run yet
    assert [h.id for h in _found(bank, "beta small").results] == ["beta-studio"]
    assert not _found(bank, "Nordlys").results
    assert search_index.fill_tails(bank) == 1
    assert [h.id for h in _found(bank, "Nordlys").results] == ["alpha-project"]
    assert search_index.fill_tails(bank) == 0, "done once"


def test_pieces_an_older_process_left_behind_are_never_read_and_are_cut_again(bank):
    """Such a process rewrites a page's rows, or hands its id to another page, and does not know `tail`."""
    _page(bank, "alpha-project", [*_notes(400), LATE])
    _fresh(bank)
    _page(bank, "beta-studio", [*_notes(400, "Beta studio"), "- Beta studio moved to Halora."])
    f = bank_index.file(bank, "entities", "beta-studio.md")
    with sqlite3.connect(search_index.db_path(bank)) as conn:
        conn.execute("UPDATE docs SET doc_key = 'entities/beta-studio.md', ref = 'beta-studio', mtime_ns = ?, size = ?",
                     (f.mtime_ns, f.size))
    (bank / "entities" / "alpha-project.md").unlink()
    with search_index.Reader(bank) as r:
        assert r.tails('"nordlys"*', ["nordlys"], ("entity",), 5) == []
    assert search_index.fill_tails(bank) == 1
    with search_index.Reader(bank) as r:
        assert r.tails('"nordlys"*', ["nordlys"], ("entity",), 5) == []
        assert len(r.tails('"halora"*', ["halora"], ("entity",), 5)) == 1


# --- recall ----------------------------------------------------------------------------------


@pytest.mark.parametrize("at", [0, 240, 800, 999])
def test_recall_quotes_the_fact_a_question_names_from_anywhere_on_the_page(bank, at):
    facts = _notes(1000)
    facts[at] = LATE
    picked = mcp_tools.pick_lines(facts, {"backup"}, 600)
    assert LATE in picked
    assert facts[999] in picked, "the room left goes to the newest"


def test_a_new_fact_in_old_words_is_not_taken_for_a_repeat():
    """Every word of it is somewhere on the page; no line says it."""
    old = [f"- Alpha project note {i}: {w} was discussed." for i, w in enumerate(["backups", "the blue vendor", "moving"] * 50)]
    late = "- Alpha project is moving backups to the blue vendor."
    body = "## Summary\nAlpha project.\n\n## Key Facts\n" + "\n".join([*old, late]) + "\n"
    quoted = mcp_tools._type_aware_truncate(body, "project", max_chars=900, collapse=True, about={"backup", "vendor", "move"})
    assert late in quoted


def test_the_search_model_reads_the_best_word_matches_and_the_newest(bank):
    facts = _notes(1000)
    facts[10] = LATE
    seen: list[str] = []

    def similar(texts):
        seen.extend(texts)
        return [1.0 if "note 990:" in t else 0.0 for t in texts]

    picked = mcp_tools.pick_lines(facts, {"backup"}, 200, similar)
    assert len(seen) == mcp_tools.PICK_NEAR and LATE[2:] in seen and facts[999][2:] in seen
    assert LATE in picked and facts[990] in picked


def test_a_question_that_reaches_nothing_reads_the_page_as_before(bank):
    body = "## Summary\nAlpha project.\n\n## Key Facts\n" + "\n".join(_notes(300)) + "\n"
    assert mcp_tools.pick_lines(_notes(300), {"zebra"}, 600) == []
    assert mcp_tools._type_aware_truncate(body, "project", max_chars=700, about={"zebra"}) == \
        mcp_tools._type_aware_truncate(body, "project", max_chars=700)


# --- Ask -------------------------------------------------------------------------------------


def _ask_lines(facts, similar=None, history=()):
    body = "## Summary\nAlpha project.\n\n## Key Facts\n" + "\n".join(facts) + "\n"
    if history:
        body += "\n## History\n" + "\n".join(history) + "\n"
    ent = {"entity_id": "alpha-project", "entity_name": "Alpha Project", "body": body, "context_body": body, "summary": "",
           "frontmatter": {}}
    terms = text_fold.subject_terms("which region is the deploy target of the alpha project now?")
    return ask_service._page_lines(ent, terms, ask_service._PROSE_CHARS, similar)[0]


def test_ask_shows_the_newest_of_lines_that_answer_equally():
    out = _ask_lines([f"- The alpha project deploy target is region-{i:04d}." for i in range(1000)],
                     history=[f"- 2026-01-01: deploy target region-h{i:04d}." for i in range(1000)])
    assert "region-0999." in out and "region-0500." not in out
    better = [f"- The alpha project deploy target is region-{i:04d}." for i in range(1000)]
    better[5] = "- The alpha project deploy target region is Oslo."
    assert "Oslo" in _ask_lines(better), "sharing more of the words still beats being newer"


def test_asks_search_model_reads_the_newest_lines_first():
    seen: list[str] = []

    def similar(texts):
        seen.extend(texts)
        return [0.0] * len(texts)

    _ask_lines([f"- Bob painted shelf {i}." for i in range(500)], similar)
    assert seen[0] == "Bob painted shelf 499."

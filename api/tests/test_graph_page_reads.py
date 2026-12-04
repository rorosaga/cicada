"""Speed 2026-12-04: a graph rebuild after one page changed parsed every page's claims again. What the build reads of
a page is now kept per page version (`graph_builder._read_page`); what depends on the day or on other files is asked on
every build. Placeholder names only."""
from __future__ import annotations

import time
from datetime import date

from api.services import graph_builder, markdown_parser
from api.services.claims import Claim, write_claims


def _page(memory_path, stem, claims=(), text="A page."):
    (memory_path / "entities").mkdir(parents=True, exist_ok=True)
    markdown_parser.write(memory_path / "entities" / f"{stem}.md",
                          {"name": stem.replace("-", " ").title(), "type": "concept", "status": "active"},
                          write_claims(text, list(claims)))


def test_a_rebuild_after_one_page_changed_parses_only_that_page(tmp_path, monkeypatch):
    for i in range(12):
        _page(tmp_path, f"alpha-{i}", [Claim(id=f"c{i}", text="t", subject=f"alpha-{i}", predicate="uses",
                                               object="beta-tool", observer="agent", context="work")])
    graph_builder.reset_cache()
    first = graph_builder.build_graph(tmp_path)
    parsed: list[int] = []
    real = graph_builder.parse_claims
    monkeypatch.setattr(graph_builder, "parse_claims", lambda body: parsed.append(1) or real(body))
    time.sleep(0.01)
    _page(tmp_path, "alpha-3", [Claim(id="c3", text="t", subject="alpha-3", predicate="uses", object="gamma-tool",
                                      observer="person", context="home")], text="Changed.")
    second = graph_builder.build_graph(tmp_path)
    assert len(parsed) == 1, "only the page that moved is read again"
    node = {n.id: n for n in second.nodes}["alpha-3"]
    assert node.observers == ["person"] and node.contexts == ["home"] and node.summary == "Changed."
    assert {n.id: n.content_hash for n in first.nodes if n.id != "alpha-3"} == \
        {n.id: n.content_hash for n in second.nodes if n.id != "alpha-3"}


def test_a_fact_past_its_stated_end_leaves_the_overlay_on_a_later_day_though_its_page_never_moved(tmp_path,
                                                                                                    monkeypatch):
    _page(tmp_path, "alpha-project", [Claim(id="c1", text="t", subject="alpha-project", predicate="status",
                                            object="running", observer="agent", context="work",
                                            expected_end="2026-12-10")])
    monkeypatch.setattr(graph_builder, "current_day", lambda: date(2026, 12, 4))
    graph_builder.reset_cache()
    assert {n.id: n for n in graph_builder.build_graph(tmp_path).nodes}["alpha-project"].observers == ["agent"]
    monkeypatch.setattr(graph_builder, "current_day", lambda: date(2026, 12, 11))
    graph_builder.reset_cache()   # the whole-graph cache is keyed on the files; the page's own read is kept
    assert {n.id: n for n in graph_builder.build_graph(tmp_path).nodes}["alpha-project"].observers == []


def test_after_a_restart_the_first_build_parses_no_page_that_did_not_move(tmp_path, monkeypatch):
    from api.services import bank_index, header_snapshot

    monkeypatch.setenv("CICADA_HEADER_SNAPSHOT", "1")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    bank = (tmp_path / "memory").resolve()
    for i in range(40):
        _page(bank, f"alpha-{i}", [Claim(id=f"c{i}", text="t", subject=f"alpha-{i}", predicate="uses",
                                           object="beta-tool", observer="agent", context="work")])
    header_snapshot.reset(); bank_index.invalidate(); graph_builder.reset_cache()
    with graph_builder._PAGE_READS_LOCK:
        graph_builder._PAGE_READS.clear()
    before = graph_builder.build_graph(bank).model_dump_json()
    assert header_snapshot.save(bank, force=True)
    # A new process: nothing parsed, nothing kept.
    header_snapshot.reset(); bank_index.invalidate(); graph_builder.reset_cache()
    with graph_builder._PAGE_READS_LOCK:
        graph_builder._PAGE_READS.clear()
    parsed: list[int] = []
    real = graph_builder.parse_claims
    monkeypatch.setattr(graph_builder, "parse_claims", lambda body: parsed.append(1) or real(body))
    try:
        assert graph_builder.build_graph(bank).model_dump_json() == before
        assert parsed == []
    finally:
        header_snapshot.reset(); bank_index.invalidate()

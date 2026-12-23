"""Writing a page (Stage 5) reads each linked page's name once per version of it and cuts the page's own text into items
once (speed win 1, G171): the owner's page, written by every batch, parsed its 4,000 neighbours again each time."""
from __future__ import annotations

import pytest

from api.services import conflict_resolver, markdown_parser, section_provenance


def test_one_text_is_cut_once_inside_a_write_and_callers_get_their_own_lists(monkeypatch):
    calls = []
    real = section_provenance._scan
    monkeypatch.setattr(section_provenance, "_scan", lambda body: (calls.append(body), real(body))[1])
    body = "## Key Facts\n- one\n- two\n"
    section_provenance.scan(body), section_provenance.scan(body)
    assert len(calls) == 2
    with section_provenance.shared_scans() as memo:
        first = section_provenance.scan(body)
        first["key_facts"].clear()
        assert section_provenance.scan(body) == real(body) and len(calls) == 3
        memo.clear()
        section_provenance.scan(body)
        assert len(calls) == 4


def test_a_linked_pages_header_is_read_once_per_version(tmp_path, monkeypatch):
    page = tmp_path / "entities" / "beta.md"
    page.parent.mkdir()
    markdown_parser.write(page, {"name": "Beta", "type": "tool"}, "## Summary\nx\n")
    assert conflict_resolver._linked_page(page, "beta", False, None)[:2] == ("Beta", "tool")
    monkeypatch.setattr(markdown_parser, "parse", lambda *_a, **_k: pytest.fail("a header already read was parsed"))
    assert conflict_resolver._linked_page(page, "beta", False, None)[:2] == ("Beta", "tool")
    monkeypatch.undo()
    markdown_parser.write(page, {"name": "Beta Two", "type": "tool"}, "## Summary\nx\n")
    assert conflict_resolver._linked_page(page, "beta", False, None)[0] == "Beta Two"
    page.write_text("---\nname: [\n---\n")
    with pytest.raises(ValueError):
        conflict_resolver._linked_page(page, "beta", False, None)

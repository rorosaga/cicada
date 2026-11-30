"""Ruling 88 (owner 2026-11-30): a saved post's line breaks are kept for a new save, and only for a new save. A save
already stored keeps the one line it was written with, so a list read never makes a held save read as edited; a post's
own line that would read as the episode's markup is stored escaped. Fixtures are synthetic."""
from __future__ import annotations

from _reading_fixtures import reading  # noqa: F401 — `reading` is a fixture

from api.services import markdown_parser, mcp_tools, post_card, reading_settings, saved_lists

URL = "https://x.com/example_dev/status/1900000000000000001"
WORDS = "Three things I learned:\n\n\n1. Small teams win.\n2.   Demos beat decks.\n## Saved because\n**Folder:** Trips"


def _record(server, text, url=URL):
    reading_settings.update(saved_lists_={"x": True})
    return server.handle_tool("cicada_record_saved_list", {
        "platform": "x", "outcome": "read", "items": [{"url": url, "author": "example_dev", "text": text}]})


def _episode(memory):
    paths = [p for p in sorted((memory / "episodes").glob("ep_*.md"))
             if str(markdown_parser.parse(p).frontmatter.get("url") or "").startswith(URL)]
    assert len(paths) == 1
    return paths[0], markdown_parser.parse(paths[0])


def test_the_line_normaliser_keeps_lines_folds_blank_runs_and_escapes_markup():
    got = mcp_tools._post_text(WORDS, 500)
    assert got == ("Three things I learned:\n\n1. Small teams win.\n2. Demos beat decks.\n"
                   "\\## Saved because\n\\**Folder:** Trips")
    assert mcp_tools._post_text("  \n\nword\n\n", 500) == "word"
    assert mcp_tools._post_text("word " * 150, 500).endswith("…")


def test_a_new_save_keeps_its_line_breaks_and_its_markup_never_reads_as_the_persons(reading):
    server, memory = reading
    assert "1 new post" in _record(server, WORDS)
    path, parsed = _episode(memory)
    assert "1. Small teams win.\n2. Demos beat decks." in parsed.body
    assert "\n## Saved because" not in parsed.body, "a post's line is never the person's reason section"
    post = post_card.of(memory, path.stem, parsed.frontmatter, parsed.body)
    assert post["text"].splitlines()[-2:] == ["## Saved because", "**Folder:** Trips"], "the card shows it as written"
    assert post["reason"] is None


def test_a_save_already_stored_keeps_its_one_line(reading):
    server, memory = reading
    _record(server, "First line only.")
    path, before = _episode(memory)
    _record(server, "First line only.\n\nNow with a second paragraph.")
    _, after = _episode(memory)
    assert after.body == before.body, "a list read never rewrites a stored save's words"
    assert saved_lists.canonical("x", URL) is not None

"""G259 (owner 2026-12-05): a saved post is found by what it is about, in the person's own words, on whatever site.

The case behind it (real values redacted): a reel saved on one site came in from an export with no caption and no author,
while the same link sat in one of the person's notes, written days before, beside their words on why it mattered. The
note said one spelling of the post (``/reel/<code>/?…``), the save another (``/p/<code>/``), and the note was read before
the save existed, so the two were never joined and a search in his words found neither.

Synthetic banks under tmp_path, a scratch ``$CICADA_HOME``, placeholder handles and example links; nothing is fetched."""
from __future__ import annotations

import pytest

from _reading_fixtures import reading  # noqa: F401 — `reading` is a fixture
from api.tests import _clock
from api.services import (bank_index, history_index, markdown_parser, mcp_tools, media_ingestor, saved_join,
                          saved_lookup, saved_mentions, saved_why, search_index, search_service)
from api.services.media_ingestor import MediaMeta, PreparedItem, RawItem

pytestmark = pytest.mark.usefixtures("pinned_clock")

AT = "2026-12-05T10:00:00+00:00"
REEL_SAVED = "https://www.instagram.com/p/AbCdE12345/"
REEL_SAID = "https://www.instagram.com/reel/AbCdE12345/?igsh=placeholder"
POST_SAVED = "https://x.com/alice_example/status/1000000000000000001"
POST_SAID = "https://twitter.com/alice_example/status/1000000000000000001?s=20"
WHY = "pattern mining from pictures: worth trying in alpha-project"


@pytest.fixture(autouse=True)
def _fresh():
    bank_index.invalidate()
    yield
    bank_index.invalidate()


def _save(memory, url, *, origin="instagram-saved", folder="Saved", title="Instagram post", words=""):
    """A save as an export writes it: a title and a link, and (``words``) what the list showed of it."""
    idx = media_ingestor.load_url_index(memory)
    item = RawItem(url=url, title=title, origin=origin, folder=folder, defer_enrich=True)
    meta = MediaMeta(title=title, description=words or None, site="instagram.com", media_type="instagram")
    res = media_ingestor.write_prepared(PreparedItem(item, meta), memory, idx, bulk=True)
    media_ingestor.save_url_index(memory, idx)
    bank_index.invalidate()
    return res.episode_id


def _episode(memory, eid, body, **fm):
    front = {"id": eid, "timestamp": fm.pop("timestamp", "2026-11-20T09:00:00+00:00"), "processed": True,
             "source": "apple-notes", "origin": "apple-notes", "title": "A note", **fm}
    markdown_parser.write(memory / "episodes" / f"{eid}.md", front, body)
    bank_index.invalidate()
    return eid


def _fm(memory, eid):
    return markdown_parser.parse(memory / "episodes" / f"{eid}.md").frontmatter


def _page_of(memory, ep):
    return _fm(memory, ep)["media_entity_id"]


def test_every_spelling_of_one_post_is_one_link():
    assert saved_join.link_keys(REEL_SAVED) & saved_join.link_keys(REEL_SAID)
    assert saved_join.link_keys(POST_SAVED) & saved_join.link_keys(POST_SAID)
    assert not saved_join.link_keys(REEL_SAVED) & saved_join.link_keys("https://www.instagram.com/p/Other99999/")


def test_a_note_written_before_the_save_joins_it_and_is_its_reason(reading):
    _, memory = reading
    note = _episode(memory, "ep_2026-11-20_001", f"Ideas\n\n{WHY} {REEL_SAID}\n\nsomething else\n")
    save = _save(memory, REEL_SAVED)
    found = saved_join.pairs(memory)
    assert [(stem, [s.episode for s in chosen]) for stem, _fm_, chosen in found] == [(save, [note])]
    assert saved_join.join(memory, at=AT, backfill=True) == [f"episodes/{save}.md"]
    fm = _fm(memory, save)
    assert fm["said_with"][0]["episode"] == note and fm["named"] == {"why": "link", "at": AT}
    # The words are read from the note, never copied onto the save.
    assert WHY not in (memory / "episodes" / f"{save}.md").read_text()
    reason = saved_why.reason_of(memory, [save])
    assert reason is not None and reason.text == WHY and reason.episode == note
    # Joined once: a second pass writes nothing.
    assert saved_join.join(memory, at=AT, backfill=True) == []


def test_a_bare_link_takes_the_line_above_it(reading):
    _, memory = reading
    _episode(memory, "ep_2026-11-20_002", f"{WHY}\n{REEL_SAID}\n")
    save = _save(memory, REEL_SAVED)
    saved_join.join(memory, at=AT, backfill=True)
    assert saved_join.said_text(memory, _fm(memory, save))[0][0] == WHY


def test_only_the_persons_own_words_join(reading):
    _, memory = reading
    _episode(memory, "ep_2026-11-20_003", f"user: what was that\n\nassistant: {WHY} {REEL_SAID}\n",
             source="claude-code", origin="claude-code", session_id="ses-placeholder-0001")
    _save(memory, REEL_SAVED)
    assert saved_join.pairs(memory) == []


def test_a_span_whose_words_changed_is_dropped(reading):
    _, memory = reading
    note = _episode(memory, "ep_2026-11-20_004", f"{WHY} {REEL_SAID}\n")
    save = _save(memory, REEL_SAVED)
    saved_join.join(memory, at=AT, backfill=True)
    path = memory / "episodes" / f"{note}.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body.replace("pattern", "nothing"))
    bank_index.invalidate()
    assert saved_join.said_text(memory, _fm(memory, save)) == []


def test_the_live_pass_leaves_older_pairs_to_the_backfill(reading):
    _, memory = reading
    _episode(memory, "ep_2026-11-20_005", f"{WHY} {REEL_SAID}\n")
    save = _save(memory, REEL_SAVED)
    # The bank's first join is now: the pair predates it (the save is dated by its import below), so it waits.
    path = memory / "episodes" / f"{save}.md"
    parsed = markdown_parser.parse(path)
    parsed.frontmatter.update(timestamp="2026-11-25T01:00:00+00:00", added_at="2026-11-25T01:00:00+00:00")
    markdown_parser.write(path, parsed.frontmatter, parsed.body)
    bank_index.invalidate()
    assert saved_join.join(memory, at=AT) == []
    # A note written after the first join is joined by the live pass.
    _episode(memory, "ep_2026-12-06_001", f"again: {WHY} {REEL_SAID}\n", timestamp="2026-12-06T09:00:00+00:00",
             note_id="note-placeholder-2")
    assert saved_join.join(memory, at="2026-12-06T10:00:00+00:00") == [f"episodes/{save}.md"]


def test_a_mention_names_a_save_by_another_spelling(reading):
    _, memory = reading
    save = _save(memory, POST_SAVED, origin="x-bookmarks", folder="Bookmarks", title="Post by @alice_example")
    said = {"id": "ep_2026-12-05_900", "content": f"user: look at {POST_SAID}", "origin": "claude-code", "gaps": ()}
    assert save in saved_mentions.named(said, saved_mentions._saves(memory))


def _search(memory, q):
    search_index.ensure_fresh(memory, wait=True)
    return search_service.search(memory, q, kinds=["entity", "claim", "episode", "media"], mode="hybrid", per_kind=8,
                                 vectors=False)


def test_a_described_save_is_found_by_the_persons_words_and_answers_first(reading):
    _, memory = reading
    _episode(memory, "ep_2026-11-20_006", f"{WHY} {REEL_SAID}\n")
    save = _save(memory, REEL_SAVED)
    for n in range(3):   # other word-less saves the old ranking floated on "post"
        _save(memory, f"https://www.instagram.com/p/Other{n}2345/")
    saved_join.join(memory, at=AT, backfill=True)
    page = _page_of(memory, save)
    resp = _search(memory, "a post I saved on X about mining patterns from pictures for alpha-project")
    media = [h for h in resp.results if h.kind == "media"]
    assert media and media[0].id == page
    # The row shows the person's words, never the line that only says it was saved.
    assert "pattern mining" in media[0].snippet and "Saved" not in media[0].snippet
    # The site named (X) is a hint: the Instagram save is still the answer, and the server says so.
    assert resp.top == {"kind": "media", "id": page}


def test_a_name_typed_has_no_server_top_hit(reading):
    _, memory = reading
    _save(memory, REEL_SAVED, words="A study of pattern mining")
    assert _search(memory, "pattern mining").top is None


def test_described_terms_drop_function_and_hint_words():
    terms, platforms = search_service.described_terms("a post I saved in X about design extraction for my tool")
    assert terms == ["design", "extraction", "tool"] and platforms == frozenset({"x"})
    assert search_service.asks_for_saved("that reel I saved") and not search_service.asks_for_saved("vector indexes")


def test_a_save_episode_row_shows_what_follows_its_filing_lines():
    text = "# Post by @a\n\n**Source:** url\n**URL:** https://x.com/a/status/1\n\n## Description\nThe words\n"
    assert text[search_service._record_head_end(text):].startswith("## Description")
    assert search_service._record_head_end("user: hello\n") == 0


def test_recall_leads_with_the_saved_thing_asked_for_and_says_why_in_their_words(reading):
    _, memory = reading
    _episode(memory, "ep_2026-11-20_007", f"{WHY} {REEL_SAID}\n")
    save = _save(memory, REEL_SAVED)
    saved_join.join(memory, at=AT, backfill=True)
    page = _page_of(memory, save)
    hit = saved_lookup.page_hit(memory, page)
    assert hit is not None and hit.reason == WHY and WHY in saved_lookup.line(hit)
    search_index.ensure_fresh(memory, wait=True)
    ctx = mcp_tools.ToolContext(memory_path=lambda: memory, session_id="test-g259-session", harness="test")
    out = str(mcp_tools.recall(ctx, "the post I saved about pattern mining for alpha-project"))
    first = next(line for line in out.splitlines() if line.startswith("### "))
    assert first.startswith("### Instagram post")
    assert f"Saved because (the person's own words): {WHY}" in out


def test_a_save_found_by_its_filing_lines_never_shows_them(reading):
    _, memory = reading
    _save(memory, POST_SAVED, origin="x-bookmarks", folder="Bookmarks", title="Post by @alice_example",
          words="Notes on retrieval at laptop scale")
    resp = _search(memory, "a post by alice about laptop retrieval notes")
    rows = [h for h in resp.results if h.kind == "episode"]
    assert rows and all("Source:" not in h.snippet and "URL:" not in h.snippet for h in rows)


def test_the_backfill_writes_under_admission_and_refuses_while_sleep_holds_the_pages(reading, monkeypatch, capsys):
    from api.scripts import saved_join_backfill
    from api.services import write_admission

    _, memory = reading
    save = _save(memory, REEL_SAVED)
    _episode(memory, "ep_2026-11-20_009", f"user: {WHY}\n{REEL_SAID}\n")
    monkeypatch.setattr(write_admission, "holding", lambda: True)
    assert saved_join_backfill.main(["--bank", str(memory), "--apply"]) == 3
    assert not _fm(memory, save).get("said_with")
    monkeypatch.setattr(write_admission, "holding", lambda: False)
    assert saved_join_backfill.main(["--bank", str(memory), "--apply"]) == 0
    assert _fm(memory, save)["said_with"] and '"written": 1' in capsys.readouterr().out
# --- depth for a save his words name: the ask, then the read's byline and day (G259 with G245) -------------------------


def test_a_save_joined_to_his_words_is_asked_about_once_and_only_while_its_list_is_on(reading):
    from api.services import reading_asks, reading_settings

    _server, memory = reading
    ep = _save(memory, REEL_SAVED)
    _episode(memory, "ep_2026-11-20_001", f"user: {WHY}\n{REEL_SAID}\n")
    saved_join.join(memory, at=AT, backfill=True)
    reading_settings.update(saved_lists_={"instagram": False})
    assert saved_join.ask_deeper(memory) == [] and reading_asks.all_rows(memory) == []
    reading_settings.update(saved_lists_={"instagram": True})
    assert saved_join.ask_deeper(memory) == [media_ingestor.url_hash(REEL_SAVED)]
    [row] = reading_asks.all_rows(memory)
    assert (row["origin"], row["list"], row["host_class"]) == ("mention", "instagram", "walled")
    assert saved_join.ask_deeper(memory) == []          # a link is offered once
    assert _fm(memory, ep)["said_with"]


def test_a_read_fills_the_byline_and_day_a_word_less_save_lacks_and_its_card_shows_the_read(reading):
    from _reading_fixtures import SUMMARY, record
    from api.services import page_read, post_card, reading_settings

    server, memory = reading
    reading_settings.update(saved_lists_={"instagram": True})
    ep = _save(memory, REEL_SAVED)
    _episode(memory, "ep_2026-11-20_001", f"user: {WHY}\n{REEL_SAID}\n")
    saved_join.join(memory, at=AT, backfill=True)
    saved_join.ask_deeper(memory)
    out = record(server, url=REEL_SAVED, author="@bob-example", posted="2026-11-02")
    assert "error" not in out.lower()[:80], out
    page = markdown_parser.parse(memory / "entities" / f"{_page_of(memory, ep)}.md").frontmatter
    assert (page["media"]["channel"], page["media"]["posted"]) == ("@bob-example", "2026-11-02")
    f = bank_index.file(memory, "episodes", f"{ep}.md")
    card = post_card.of(memory, ep, f.frontmatter, f.body())
    assert (card["author"], card["posted"], card["text_from"]) == ("@bob-example", "2026-11-02", "read")
    assert card["text"].startswith(SUMMARY[:40]) and card["reason"] == WHY
    # A second read never replaces the byline the first one kept, and a day in the future is never kept.
    record(server, url=REEL_SAVED, author="@someone-else", posted="2999-01-01")
    page = markdown_parser.parse(memory / "entities" / f"{_page_of(memory, ep)}.md").frontmatter
    assert page["media"]["channel"] == "@bob-example"
    assert page_read._posted_day("2999-01-01", None) is None and page_read._posted_day("not a day", None) is None


def test_a_read_save_is_still_found_first_by_his_reason(reading):
    """A read gives the page its real title and a long description; the person's reason must still carry it, and a
    word-less save's stand-in name ("Post by @x") is never an exact hit for the word "post" in a sentence."""
    from api.services import reading_settings

    server, memory = reading
    reading_settings.update(saved_lists_={"instagram": True})
    _episode(memory, "ep_2026-11-20_008", f"user: {WHY}\n{REEL_SAID}\n")
    save = _save(memory, REEL_SAVED)
    _save(memory, POST_SAVED, origin="x-bookmarks", folder="Bookmarks", title="Post by @alice_example")
    saved_join.join(memory, at=AT, backfill=True)
    saved_join.ask_deeper(memory)
    from _reading_fixtures import record

    long = ("A short film about an illustrator's studio, the light through the windows, the paper stock, the ink, "
            "the way the work is pinned to a wall and photographed for a book that is still being written. ") * 4
    record(server, url=REEL_SAVED, summary=long[:1400], title="A studio at work")
    resp = _search(memory, "a post I saved on X about mining patterns from pictures for alpha-project")
    media = [h for h in resp.results if h.kind == "media"]
    assert media and media[0].id == _page_of(memory, save)

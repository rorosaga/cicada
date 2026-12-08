"""One link identity for "already saved" and "still saved" (ruling 87; found 2026-12-08): a post stored with a
percent-encoded link whose list showed it raw was counted as known and marked unsaved. Synthetic posts only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest

from _reading_fixtures import reading  # noqa: F401 — `reading` is a fixture
from api.services import bookmark_seen, history_index, media_ingestor, reading_settings, saved_lists
from api.tests.test_saved_why import _bank, _chrome, _leaf, _offline, _sync  # noqa: F401 — fixtures and scratch bank
from api.tests.test_unsaved_saves import _episode_of, _fm, _set

WORDS = "Why the sync engine was rebuilt around one append-only log."


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))


@pytest.mark.parametrize("one,other", [
    ("https://alpha.example/café_notes/", "https://alpha.example/caf%C3%A9_notes"),
    ("https://alpha.example/caf%c3%a9", "https://alpha.example/caf%C3%A9"),
    ("https://alpha.example/%7Ebob a", "https://alpha.example/~bob%20a"),
    ("https://bücher.example/x", "https://xn--bcher-kva.example/x"),
    ("https://straße.example/", "https://xn--strae-oqa.example"),
    ("https://alpha.example/s?q=caf%c3%a9", "https://alpha.example/s?q=café"),
])
def test_two_spellings_of_a_link_are_one_identity(one, other):
    assert media_ingestor.url_hash(one) == media_ingestor.url_hash(other)


def test_an_escaped_slash_is_not_a_slash_and_a_plain_link_keeps_its_hash():
    assert media_ingestor.url_hash("https://alpha.example/a%2Fb") != media_ingestor.url_hash("https://alpha.example/a/b")
    plain = "https://alpha.example/notes/page-1?id=2"
    assert media_ingestor.url_hash(plain) == media_ingestor.legacy_url_hash(plain)


def _raw(n: int) -> str:
    return f"https://www.reddit.com/r/alpha_sub/comments/abc12{n:02d}/über_die_brücke/"


def _encoded(n: int) -> str:
    return quote(_raw(n), safe=":/")


def _read(server, urls, **kw):
    items = [{"url": url, "text": WORDS} for url in urls]
    return server.handle_tool("cicada_record_saved_list",
                              {"platform": "reddit", "outcome": "read", "items": items, **kw})


def _saves(memory) -> list[str]:
    return sorted(p.stem for p in (memory / "episodes").glob("*.md")
                  if _fm(memory, p.stem).get("origin") in ("reddit-saved", "chrome-bookmark"))


def _marked(memory) -> list[str]:
    return [e for e in _saves(memory) if history_index.unsaved_at(_fm(memory, e))]


def _earlier(memory, server, urls) -> None:
    """The list held these before: saved days ago by a pass that is over."""
    _read(server, urls)
    at = (datetime.now(timezone.utc) - timedelta(days=3)).replace(microsecond=0).isoformat()
    for episode in _saves(memory):
        _set(memory, episode, received_at=at, timestamp=at)
    saved_lists.note(memory, "reddit", "read", items=0, now=datetime.now(timezone.utc) - timedelta(days=2))


@pytest.mark.parametrize("stored,shown", [(_encoded, _raw), (_raw, _encoded)])
def test_a_save_seen_in_another_spelling_stays_saved_and_is_not_saved_twice(reading, stored, shown):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"reddit": True})
    _earlier(memory, server, [stored(n) for n in (1, 2, 3)])
    out = _read(server, [shown(n) for n in (1, 2, 3)] + [stored(1)], reached_end=True)
    assert "0 new post(s) saved; 3 already in memory" in out and "no longer on this list" not in out, out
    assert len(_saves(memory)) == 3 and _marked(memory) == []


def test_a_held_end_is_settled_by_a_full_read_in_the_other_spelling(reading):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"reddit": True})
    _earlier(memory, server, [_encoded(n) for n in range(1, 13)])
    out = _read(server, [_raw(1)], reached_end=True)
    assert "not taken as the end of the list" in out and "11 saved post(s)" in out, out
    out = _read(server, [_raw(n) for n in range(1, 13)], reached_end=True)
    assert "whole list is in memory" in out and "no longer on this list" not in out, out
    assert saved_lists.pending_gone(memory, "reddit") == {} and len(_saves(memory)) == 12 and _marked(memory) == []


def test_a_row_filed_before_there_was_one_identity_is_still_found(reading):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"reddit": True})
    _earlier(memory, server, [_raw(1)])
    idx = media_ingestor.load_url_index(memory)
    new, old = media_ingestor.url_hash(_raw(1)), media_ingestor.legacy_url_hash(_raw(1))
    assert new != old
    rows = {old if k == new else k: ({**v, "alias_of": old} if v.get("alias_of") == new else v) for k, v in idx.items()}
    media_ingestor.save_url_index(memory, rows)
    for url in (_raw(1), _encoded(1)):
        assert "0 new post(s) saved; 1 already in memory" in _read(server, [url], reached_end=True)
    assert len(_saves(memory)) == 1 and _marked(memory) == []


def test_a_post_already_held_twice_is_not_half_unsaved(reading):  # noqa: F811
    """What the bug left behind: one post, a record per spelling. The list shows one row; neither record is gone."""
    server, memory = reading
    reading_settings.update(saved_lists_={"reddit": True})
    _earlier(memory, server, [_raw(1), _raw(2)])
    _set(memory, _episode_of(memory, _raw(2)), url=_encoded(1))   # the second record is the first post's other spelling
    out = _read(server, [_raw(1)], reached_end=True)
    assert "no longer on this list" not in out and _marked(memory) == [], out


def test_a_long_non_latin_title_is_a_post_in_either_spelling():
    raw = "https://www.reddit.com/r/alpha_sub/comments/abc123/" + "ж" * 90 + "/"
    for url in (raw, quote(raw, safe=":/")):
        found = saved_lists.canonical("reddit", url)
        assert found is not None and media_ingestor.url_hash(found[0]) == media_ingestor.url_hash(raw)


def test_a_bookmark_set_stored_under_an_older_hash_is_not_read_as_removed(tmp_path):
    memory = _bank(tmp_path)
    url = "https://blog.bob-example.org/caf%c3%a9"   # a lower-case escape, kept as written by the browser
    leaves = [_leaf(url, "Café")] + [_leaf(f"https://blog.bob-example.org/page-{n}", f"Page {n}") for n in range(4)]
    _sync(memory, _chrome(*leaves))
    new, old = media_ingestor.url_hash(url), media_ingestor.legacy_url_hash(url)
    assert new != old
    entry = bookmark_seen.read_seen(memory)["chrome-bookmarks"]
    hashes = sorted(old if h == new else h for h in entry["hashes"])
    for channel in ("chrome-bookmarks", "safari-bookmarks"):   # and another browser, not read by this sync
        bookmark_seen.write_channel_seen(memory, channel, folders=None, hashes=hashes, at=entry["at"],
                                         newest_added=entry.get("newest_added"))
    result = _sync(memory, _chrome(*leaves))
    assert result["left_marked"] == 0 and _marked(memory) == []
    assert new in bookmark_seen.read_seen(memory)["chrome-bookmarks"]["hashes"]
    _sync(memory, _chrome(*leaves[1:]))                       # gone from Chrome, still held by the other browser
    assert _marked(memory) == []

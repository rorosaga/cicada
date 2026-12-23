"""A link saved twice under two spellings: a remove reaches every copy, a re-save brings every one back, and composed or
decomposed Unicode is one link (2026-12-21). Synthetic links only; nothing reads a browser."""
from __future__ import annotations

import unicodedata
from urllib.parse import quote

import pytest

from api.services import (bank_index, bookmark_forget, bookmark_seen, history_index, markdown_parser,
                          media_ingestor, saved_why)
from api.tests.test_saved_why import _bank, _chrome, _leaf, _offline, _sync  # noqa: F401 (fixtures and scratch bank)

HOST = "https://blog.bob-example.org"
RAW = f"{HOST}/notes/über-die-brücke"
ENCODED = quote(RAW, safe=":/")
OTHER = f"{HOST}/notes/über-den-fluss"
DECOMPOSED = unicodedata.normalize("NFD", RAW)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))


def _fm(memory, folder, stem):
    return markdown_parser.parse(memory / folder / f"{stem}.md").frontmatter


def _held_twice(memory):
    """What was left behind: one link saved under its raw spelling's own hash, then again under today's identity."""
    _sync(memory, _chrome(_leaf(RAW, "The bridge"), _leaf(OTHER, "The river"), _leaf(f"{HOST}/plain", "Plain")))
    idx = media_ingestor.load_url_index(memory)
    new, old = media_ingestor.url_hash(RAW), media_ingestor.legacy_url_hash(RAW)
    first = idx.pop(new)
    rows = {k: v for k, v in idx.items() if v.get("alias_of") != new}
    media_ingestor.save_url_index(memory, {**rows, old: first})
    second = {**first, "url": ENCODED, "episode_id": "ep_2026-10-09_901", "media_entity_id": f"{first['media_entity_id']}-2"}
    for folder, key in (("episodes", "episode_id"), ("entities", "media_entity_id")):
        parsed = markdown_parser.parse(memory / folder / f"{first[key]}.md")
        fm = {**parsed.frontmatter, **({"id": second[key], "url": ENCODED} if folder == "episodes" else {})}
        markdown_parser.write(memory / folder / f"{second[key]}.md", fm, parsed.body)
    media_ingestor.save_url_index(memory, {**rows, old: first, new: second})
    bank_index.invalidate()
    return first, second


def _states(memory, *rows):
    return [(_fm(memory, "entities", r["media_entity_id"]).get("status") or "active",
             bool(_fm(memory, "episodes", r["episode_id"]).get(bookmark_forget.TOMBSTONE))) for r in rows]


@pytest.mark.parametrize("asked", [RAW, ENCODED, DECOMPOSED])
def test_a_remove_reaches_every_copy_of_the_link_and_nothing_else(tmp_path, asked):
    memory = _bank(tmp_path)
    first, second = _held_twice(memory)
    other = media_ingestor.load_url_index(memory)[media_ingestor.url_hash(OTHER)]
    out = bookmark_forget.forget(memory, url=asked)
    assert _states(memory, first, second) == [("archived", True)] * 2
    assert _states(memory, other) == [("active", False)]
    assert out["episode_id"] == second["episode_id"], "the answer still names the copy a lookup finds"
    assert set(out["paths"]) == {f"entities/{r['media_entity_id']}.md" for r in (first, second)} | {
        f"episodes/{r['episode_id']}.md" for r in (first, second)}
    assert bookmark_forget.forget(memory, url=asked)["paths"] == [], "a second call changes nothing"


def test_a_copy_left_behind_by_an_earlier_remove_goes_with_the_next_one(tmp_path):
    memory = _bank(tmp_path)
    first, second = _held_twice(memory)
    page = memory / "entities" / f"{second['media_entity_id']}.md"
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, {**parsed.frontmatter, "status": "archived"}, parsed.body)
    bookmark_forget._tombstone(memory / "episodes" / f"{second['episode_id']}.md", "2026-10-10T00:00:00Z")
    out = bookmark_forget.forget(memory, url=RAW)
    assert _states(memory, first, second) == [("archived", True)] * 2
    assert set(out["paths"]) == {f"entities/{first['media_entity_id']}.md", f"episodes/{first['episode_id']}.md"}


def test_an_unread_copy_is_withdrawn_and_a_read_one_is_kept(tmp_path):
    from api.services import episode_staging

    memory = _bank(tmp_path)
    first, second = _held_twice(memory)
    for row, read in ((first, True), (second, False)):
        path = memory / "episodes" / f"{row['episode_id']}.md"
        parsed = markdown_parser.parse(path)
        fm = {k: v for k, v in parsed.frontmatter.items() if k not in ("processed_by", "read_at")}
        markdown_parser.write(path, {**fm, "processed": read, **({"processed_by": "sleep"} if read else {})}, parsed.body)
    words = markdown_parser.parse(memory / "episodes" / f"{first['episode_id']}.md").body
    bookmark_forget.forget(memory, url=RAW)
    assert episode_staging.is_deleted_unread(_fm(memory, "episodes", second["episode_id"]))
    kept = markdown_parser.parse(memory / "episodes" / f"{first['episode_id']}.md")
    assert not episode_staging.is_deleted_unread(kept.frontmatter) and kept.body == words


def test_saving_the_link_again_brings_every_copy_back_and_makes_no_third(tmp_path):
    memory = _bank(tmp_path)
    first, second = _held_twice(memory)
    bookmark_forget.forget(memory, url=RAW)
    keep = [_leaf(OTHER, "The river"), _leaf(f"{HOST}/plain", "Plain")]
    _sync(memory, _chrome(*keep))
    episodes = len(list((memory / "episodes").glob("*.md")))
    result = _sync(memory, _chrome(*keep, _leaf(DECOMPOSED, "The bridge")))
    assert result["new"] == 0 and len(list((memory / "episodes").glob("*.md"))) == episodes
    assert _states(memory, first, second) == [("active", False)] * 2


@pytest.mark.parametrize("one,other", [
    (RAW, DECOMPOSED), (ENCODED, quote(DECOMPOSED, safe=":/")), (DECOMPOSED, ENCODED),
    (f"{HOST}/s?q=über", unicodedata.normalize("NFD", f"{HOST}/s?q=über")),
    (f"{HOST}/s?q=%C3%BCber", f"{HOST}/s?q=u%CC%88ber"),
])
def test_composed_and_decomposed_unicode_are_one_link(one, other):
    assert media_ingestor.url_hash(one) == media_ingestor.url_hash(other)


def test_bytes_that_are_no_text_keep_their_escapes():
    for path in ("/a%FFb", "/a%C3", "/a%2Fb"):
        assert media_ingestor.normalize_url(HOST + path) == HOST + path


def test_a_save_filed_under_the_identity_before_this_one_is_still_found_and_not_read_as_removed(tmp_path):
    memory = _bank(tmp_path)
    leaves = [_leaf(DECOMPOSED, "The bridge")] + [_leaf(f"{HOST}/page-{n}", f"Page {n}") for n in range(4)]
    _sync(memory, _chrome(*leaves))
    new = media_ingestor.url_hash(DECOMPOSED)
    [before] = media_ingestor.earlier_hashes(DECOMPOSED) - {media_ingestor.legacy_url_hash(DECOMPOSED)}
    idx = media_ingestor.load_url_index(memory)
    media_ingestor.save_url_index(memory, {before if k == new else k: v for k, v in idx.items() if v.get("alias_of") != new})
    entry = bookmark_seen.read_seen(memory)["chrome-bookmarks"]
    bookmark_seen.write_channel_seen(memory, "chrome-bookmarks", folders=None, at=entry["at"],
                                     hashes=sorted(before if h == new else h for h in entry["hashes"]),
                                     newest_added=entry.get("newest_added"))
    result = _sync(memory, _chrome(*leaves))
    assert result["new"] == 0 and result["left_marked"] == 0
    episode = media_ingestor.load_url_index(memory)[before]["episode_id"]
    assert history_index.unsaved_at(_fm(memory, "episodes", episode)) is None
    assert saved_why.find_episode(memory, RAW)[0] == episode

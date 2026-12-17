"""G221 (ruling 77e) — a save the app noticed on a page that names no post (LinkedIn's feed), named by the words the
post's block showed: settled by the record when Cicada holds the post, else a save in the bank at once under a
placeholder address (so tonight's Sleep reads it, owner 2026-11-30), given its real link in place when the site's saved
list names it. Synthetic posts and words only."""
from __future__ import annotations

from pathlib import Path

import pytest

from _reading_fixtures import git_log, porcelain, reading  # noqa: F401 — `reading` is a fixture
from api.routers import sources as sources_routes
from api.services import (history_index, later_saves, markdown_parser, media_ingestor, reading_settings, saved_why,
                          site_later, write_admission)

from api.tests.test_saved_why import _bank, _client, _offline, run  # noqa: F401 — the offline fixture, scratch bank

LI = "https://www.linkedin.com/feed/update/urn:li:activity:7000000000000000001/"
POST = "We rebuilt the sync engine around an append-only log, and three things surprised us along the way."
#: What the feed's block shows around the post: who liked it, the author and their headline, then the post, cut off.
BLOCK = "\n".join(["Carol Example likes this", "Alice Example", "Staff engineer at alpha-project", "3d",
                   POST[:70], "…more", "42 comments"])


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))


def _words(client, words=BLOCK, site="linkedin"):
    return client.post("/sources/site-words", json={"site": site, "words": words})


def _row(memory, url):
    idx = media_ingestor.load_url_index(memory)
    entry = idx[media_ingestor.url_hash(url)]
    return idx.get(entry.get("alias_of"), entry)


def _episode(memory, url):
    return markdown_parser.parse(memory / "episodes" / f"{_row(memory, url)['episode_id']}.md")


def test_a_post_nobody_named_is_a_save_at_once_and_waits_for_tonights_sleep(tmp_path, monkeypatch):
    """The owner's case (2026-11-30): saved on the feed, answered the notch, and the save was missing from the queue."""
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    r = _words(client)
    assert r.status_code == 200, r.text
    said = r.json()
    assert said["direction"] == "saved" and said["save"]["status"] == "created"
    address = said["save"]["url"]
    assert site_later.key_of(address) is not None and address.startswith("https://www.linkedin.com/?")
    assert said["save"]["origin"] == "linkedin-saved" and said["save"]["title"] == POST[:70]
    # It is in the bank now: an episode, a page and an index row, under the placeholder address.
    episode = markdown_parser.parse(memory / "episodes" / f"{said['save']['episodeId']}.md")
    assert episode.frontmatter["url"] == address and episode.frontmatter["origin"] == "linkedin-saved"
    assert POST[:70] in episode.body and (memory / "entities" / f"{said['save']['mediaEntityId']}.md").is_file()
    # A single save waits for tonight: unread, and never in the pile.
    assert episode.frontmatter["processed"] is False and "processed_by" not in episode.frontmatter
    assert history_index.save_shaped(episode.frontmatter) is not None
    # The notch's answer is on the save itself, as for any saved link.
    why = client.post("/sources/saved-why", json={"url": address, "reasons": ["read_later"], "text": "for the sync idea",
                                                  "addedAt": said["save"]["addedAt"], "via": "linkedin-saved"})
    assert why.status_code == 200, why.text
    assert why.json()["episodeId"] == said["save"]["episodeId"]
    episode = markdown_parser.parse(memory / "episodes" / f"{said['save']['episodeId']}.md")
    assert episode.frontmatter["saved_why"]["text"] == "for the sync idea" and "for the sync idea" in episode.body
    assert episode.frontmatter["processed"] is False
    # Outside the bank only the pointer is kept, with no answer of its own.
    held = site_later.find(memory, site_later.key_of(address)[1])
    assert held is not None and held["answers"] == []
    at = why.json()["savedWhy"]["at"]
    edited = client.put("/sources/saved-why", json={"url": address, "at": at, "reasons": ["idea"], "text": "sync"})
    assert edited.status_code == 200, edited.text
    assert _episode(memory, address).frontmatter["saved_why"]["text"] == "sync"


def test_the_list_read_gives_the_save_its_link_and_never_a_second_save(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"linkedin": True})
    client = _client(memory, monkeypatch)
    seeded = len(list((memory / "episodes").glob("*.md")))
    said = _words(client).json()
    address = said["save"]["url"]
    client.post("/sources/saved-why", json={"url": address, "reasons": ["read_later"], "text": "for the sync idea"})
    other = "https://www.linkedin.com/feed/update/urn:li:activity:7000000000000000002/"
    out = server.handle_tool("cicada_record_saved_list", {"platform": "linkedin", "outcome": "read", "items": [
        {"url": other, "text": "A different post about hiring that shares nothing with the first one at all."},
        {"url": LI, "text": POST, "author": "Alice Example"}]})
    assert "1 new post(s) saved; 1 already in memory" in out, out
    # One save: the same episode and page, under the post's own link now.
    assert len(list((memory / "episodes").glob("*.md"))) == seeded + 2
    row = _row(memory, LI)
    assert row["url"] == LI and row["episode_id"] == said["save"]["episodeId"]
    assert row["media_entity_id"] == said["save"]["mediaEntityId"]
    episode = _episode(memory, LI)
    assert episode.frontmatter["url"] == LI and f"**URL:** {LI}" in episode.body and address not in episode.body
    assert episode.frontmatter["saved_why"]["text"] == "for the sync idea"
    page = markdown_parser.parse(memory / "entities" / f"{row['media_entity_id']}.md")
    assert page.frontmatter["media"]["url"] == LI
    assert page.frontmatter["media"]["url_hash"] == media_ingestor.url_hash(LI)
    assert page.frontmatter["media"]["channel"] == "Alice Example"
    # The read's own commit carries the re-addressed save: nothing is left uncommitted.
    assert porcelain(memory) == "" and "given its link" in git_log(memory, 3)
    # The pointer is gone; the placeholder address still finds the save (an answer the app holds against it).
    assert site_later.find(memory, site_later.key_of(address)[1]) is None
    assert saved_why.find_episode(memory, address)[0] == said["save"]["episodeId"]
    # The feed shows the post again and the person takes it off: the record knows it by its link now.
    off = _words(client).json()
    assert off["direction"] == "unsaved" and off["unsave"]["url"] == LI and off["unsave"]["status"] == "marked"
    # A second read finds nothing to link and writes nothing new.
    again = server.handle_tool("cicada_record_saved_list", {"platform": "linkedin", "outcome": "read", "items": [
        {"url": LI, "text": POST}], "continues": True})
    assert "0 new post(s) saved; 1 already in memory" in again, again


def test_a_post_already_kept_by_its_link_is_not_merged(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    address = _words(client).json()["save"]["url"]
    idx = media_ingestor.load_url_index(memory)
    idx[media_ingestor.url_hash(LI)] = {"media_entity_id": "media-other", "episode_id": "ep_x", "url": LI}
    assert later_saves.give_link(memory, idx, address, LI) == []
    assert idx[media_ingestor.url_hash(address)].get("alias_of") is None
    assert later_saves.give_link(memory, idx, "https://www.linkedin.com/?cicada-later=nothere", LI) is None


def test_a_save_made_while_sleep_holds_the_pages_waits_with_its_answer_and_is_written_after(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    monkeypatch.setattr(sources_routes, "land_held_saves_soon", lambda *a, **k: False)
    monkeypatch.setattr(write_admission, "holding", lambda: True)
    said = _words(client).json()
    assert said["direction"] == "saved" and said["save"]["episodeId"] == ""
    address = said["save"]["url"]
    assert not list((memory / "episodes").glob("*.md"))
    why = client.post("/sources/saved-why", json={"url": address, "reasons": ["read_later"], "text": "for the sync idea"})
    assert why.status_code == 200 and why.json()["episodeId"] == ""
    key = site_later.key_of(address)[1]
    assert len(site_later.find(memory, key)["answers"]) == 1
    with pytest.raises(sources_routes.SleepWriting):
        run(sources_routes.land_held_saves(sources_routes.get_settings()))
    # The pages are free: the save is written as a save, with the answer as said when it was said.
    monkeypatch.setattr(write_admission, "holding", lambda: False)
    assert run(sources_routes.land_held_saves(sources_routes.get_settings())) == 1
    episode = _episode(memory, address)
    assert episode.frontmatter["saved_why"]["text"] == "for the sync idea" and POST[:70] in episode.body
    assert episode.frontmatter["saved_why"]["at"] == why.json()["savedWhy"]["at"]
    assert episode.frontmatter["processed"] is False
    assert site_later.find(memory, key)["answers"] == []
    # Nothing more to do: a second pass writes nothing.
    assert run(sources_routes.land_held_saves(sources_routes.get_settings())) == 0
    assert len(list((memory / "episodes").glob("*.md"))) == 1


def test_a_list_read_before_a_held_save_reached_the_bank_answers_the_row_it_wrote(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"linkedin": True})
    client = _client(memory, monkeypatch)
    seeded = len(list((memory / "episodes").glob("*.md")))
    monkeypatch.setattr(sources_routes, "land_held_saves_soon", lambda *a, **k: False)
    monkeypatch.setattr(write_admission, "holding", lambda: True)
    address = _words(client).json()["save"]["url"]
    client.post("/sources/saved-why", json={"url": address, "reasons": ["read_later"], "text": "for the sync idea"})
    monkeypatch.setattr(write_admission, "holding", lambda: False)
    server.handle_tool("cicada_record_saved_list", {"platform": "linkedin", "outcome": "read",
                                                    "items": [{"url": LI, "text": POST}]})
    assert len(list((memory / "episodes").glob("*.md"))) == seeded + 1
    assert _episode(memory, LI).frontmatter["saved_why"]["text"] == "for the sync idea"
    assert site_later.find(memory, site_later.key_of(address)[1]) is None
    assert run(sources_routes.land_held_saves(sources_routes.get_settings())) == 0


def test_a_post_cicada_holds_is_settled_by_the_record(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    saved = client.post("/sources/site-save", json={"site": "linkedin", "url": LI, "text": POST}).json()
    # Held as on the list: the click took it off.
    off = _words(client).json()
    assert off["direction"] == "unsaved" and off["unsave"]["url"] == LI and off["unsave"]["status"] == "marked"
    # Off the list: the next click saved it again, by its link.
    again = _words(client).json()
    assert again["direction"] == "saved" and again["save"]["url"] == LI
    assert again["save"]["episodeId"] == saved["episodeId"]


def test_another_authors_post_that_starts_alike_is_not_the_held_one(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    saved = client.post("/sources/site-save", json={"site": "linkedin", "url": LI, "text": POST}).json()
    page = memory / "entities" / f"{saved['mediaEntityId']}.md"
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, {**parsed.frontmatter, "media": {**parsed.frontmatter["media"],
                                                                 "channel": "Alice Example"}}, parsed.body)
    theirs = BLOCK.replace("Alice Example", "Bob Example")
    assert site_later.held_url(memory, "linkedin", theirs) is None
    assert site_later.held_url(memory, "linkedin", BLOCK) == LI


def test_the_same_words_clicked_again_are_settled_by_the_record(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    first = _words(client).json()
    address = first["save"]["url"]
    # The count on the post moved between the two clicks: still the same post, held as on the list, so taken off.
    second = _words(client, BLOCK.replace("42 comments", "43 comments")).json()
    assert second["direction"] == "unsaved" and second["unsave"]["url"] == address
    assert second["unsave"]["status"] == "marked" and "left_site_at" in _episode(memory, address).frontmatter
    # Nothing is removed: the save and its pointer stay, and a third click saves it again.
    third = _words(client).json()
    assert third["direction"] == "saved" and third["save"]["status"] == "duplicate"
    assert third["save"]["episodeId"] == first["save"]["episodeId"]
    assert "left_site_at" not in _episode(memory, address).frontmatter
    assert len(list((memory / "episodes").glob("*.md"))) == 1


def test_a_save_taken_back_before_it_reached_the_bank_leaves_nothing(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    monkeypatch.setattr(sources_routes, "land_held_saves_soon", lambda *a, **k: False)
    monkeypatch.setattr(write_admission, "holding", lambda: True)
    first = _words(client).json()
    second = _words(client).json()
    assert second["direction"] == "unsaved" and second["unsave"]["status"] == "unknown"
    assert site_later.find(memory, site_later.key_of(first["save"]["url"])[1]) is None
    assert client.post("/sources/saved-why", json={"url": first["save"]["url"], "reasons": ["idea"]}).status_code == 404
    monkeypatch.setattr(write_admission, "holding", lambda: False)
    assert run(sources_routes.land_held_saves(sources_routes.get_settings())) == 0


def test_a_placeholder_address_nobody_holds_is_not_a_save(tmp_path, monkeypatch):
    client = _client(_bank(tmp_path), monkeypatch)
    r = client.post("/sources/site-save", json={"site": "linkedin", "url": site_later.later_url("linkedin", "abc123")})
    assert r.status_code == 422
    r = client.post("/sources/site-save", json={"site": "x", "url": site_later.later_url("linkedin", "abc123")})
    assert r.status_code == 422


@pytest.mark.parametrize("body", [
    {"site": "x", "words": BLOCK},                 # a site whose pages name their posts
    {"site": "linkedin", "words": "Too short"},    # nothing a post could be told by
])
def test_what_names_no_post_is_refused(tmp_path, monkeypatch, body):
    client = _client(_bank(tmp_path), monkeypatch)
    assert client.post("/sources/site-words", json=body).status_code == 422


def test_a_placeholder_address_is_never_a_page_for_an_agent_to_read():
    from api.services import reading_hosts

    assert not reading_hosts.classify(site_later.later_url("linkedin", "abc123")).ok
    assert reading_hosts.classify(LI).ok
    a, b = (media_ingestor.url_hash(site_later.later_url("linkedin", k)) for k in ("abc123", "abc124"))
    assert a != b


def test_folding_and_the_placeholder_address():
    assert site_later.fold("Héllo,  WORLD — #sync…more") == "héllo" + "world" + "sync" + "more"
    assert site_later.key_of("https://www.linkedin.com/feed/update/urn:li:activity:7000000000000000001/") is None
    assert site_later.key_of("https://example.org/?cicada-later=abc123") is None
    assert site_later.key_of(site_later.later_url("linkedin", "abc123")) == ("linkedin", "abc123")

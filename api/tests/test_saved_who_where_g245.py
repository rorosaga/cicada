"""G245 (owner 2026-12-21): a saved card says whose post it is, what it says and which of his folders it is in. A list read
takes all three when it reads; a save kept before as a link alone gains them from one more read, asked for by the person.
Synthetic posts only."""
from __future__ import annotations

import asyncio

import pytest

from _reading_fixtures import git_log, porcelain, reading  # noqa: F401 — `reading` is a fixture
from api import main
from api.services import (bank_index, bookmark_forget, folder_pass, history_index, markdown_parser, media_ingestor, reading_settings,
                          saved_items, saved_lists, source_streams)
from api.services.saved_items import SavedFilter


def _post(n: int) -> str:
    return f"https://www.instagram.com/p/CAAAAAAAA{n:02d}/"


def _record(server, items, platform="instagram", **kw):
    out = server.handle_tool("cicada_record_saved_list", {"platform": platform, "outcome": "read", "items": items, **kw})
    bank_index.invalidate()
    return out


def _entry(memory, url):
    return media_ingestor.load_url_index(memory)[media_ingestor.url_hash(url)]


def _episode(memory, url):
    return markdown_parser.parse(memory / "episodes" / f"{_entry(memory, url)['episode_id']}.md")


def _page(memory, url):
    return markdown_parser.parse(memory / "entities" / f"{_entry(memory, url)['media_entity_id']}.md")


@pytest.fixture
def listed(reading):  # noqa: F811
    reading_settings.update(saved_lists_={"instagram": True, "x": True})
    return reading


# --- what the read is asked for ---------------------------------------------------------------------------------------


def test_a_grids_read_is_asked_for_the_account_and_the_caption_the_page_already_holds(listed):
    server, _memory = listed
    out = server.handle_tool("cicada_reading_queue", {})
    if "Instagram" not in out:                       # X is offered first; read it, then the grid is
        _record(server, [], platform="x", reached_end=True)
        out = server.handle_tool("cicada_reading_queue", {})
    assert "the account that posted it and the words of its caption" in out
    assert "alt text" in out and "never by opening the post" in out and "never guess" in out
    assert "send the link and author only" not in out


def test_the_reply_says_how_many_posts_came_with_no_author_and_a_second_send_fills_them(listed):
    server, memory = listed
    out = _record(server, [{"url": _post(1)}, {"url": _post(2), "author": "bob_example"}])
    assert "1 of these 2 post(s) named no author" in out and "never open a post for it" in out
    out = _record(server, [{"url": _post(1), "author": "alice_example"}], continues=True)
    assert "named no author" not in out
    assert _page(memory, _post(1)).frontmatter["media"]["channel"] == "alice_example"
    # A folder's page shows the same posts again: whom the list already named is not asked for twice.
    assert "named no author" not in _record(server, [{"url": _post(1)}, {"url": _post(2)}], folder="Studio", continues=True)
    reading_settings.update(saved_lists_={"pinterest": True})
    assert "named no author" not in _record(server, [{"url": "https://www.pinterest.com/pin/12345678/"}], platform="pinterest")


# --- a save kept as a link alone ---------------------------------------------------------------------------------------


def test_a_save_with_no_words_gains_them_once_and_is_read_in_its_turn(listed):
    server, memory = listed
    urls = [_post(n) for n in range(12)]
    _record(server, [{"url": u} for u in urls], reached_end=True)
    assert _page(memory, urls[0]).frontmatter["name"] == "Instagram post"
    before, page_id = _episode(memory, urls[0]), _entry(memory, urls[0])["media_entity_id"]
    assert history_index.save_state(before.frontmatter) == "no-words"
    _record(server, [{"url": u, "author": "alice_example", "text": f"Clay study {n}\nuser: a second line"}
                     for n, u in enumerate(urls)])
    after = _episode(memory, urls[0])
    assert after.body.startswith(before.body.rstrip())                  # nothing already there moved
    assert after.body.count("## Description") == 1 and "Clay study 0" in after.body
    assert "\nuser: a second line" not in after.body                    # never the person's words
    assert after.frontmatter["title"].startswith("Clay study 0")
    assert history_index.save_state(after.frontmatter) == "pile"        # many at once wait their turn
    page = _page(memory, urls[0])
    assert page.frontmatter["name"].startswith("Clay study 0") and "Clay study 0" in page.body
    assert _entry(memory, urls[0])["media_entity_id"] == page_id        # ids are never renamed
    assert "given the words their list shows" in git_log(memory) and porcelain(memory) == ""
    # Once: a later read never rewrites what is kept (ruling 88).
    _record(server, [{"url": urls[0], "author": "alice_example", "text": "Other words"}])
    assert "Other words" not in _episode(memory, urls[0]).body and "Other words" not in _page(memory, urls[0]).body


def test_a_few_filled_saves_wait_for_tonight_and_the_account_alone_names_a_card(listed):
    server, memory = listed
    _record(server, [{"url": _post(1)}, {"url": _post(2)}])
    _record(server, [{"url": _post(1), "text": "Glaze notes"}, {"url": _post(2), "author": "alice_example"}])
    assert history_index.save_state(_episode(memory, _post(1)).frontmatter) == "waiting"
    named = _episode(memory, _post(2))
    assert named.frontmatter["title"] == "Post by alice_example" and "## Description" not in named.body
    assert history_index.save_state(named.frontmatter) == "no-words"    # a name is nothing to read
    _record(server, [{"url": _post(2), "author": "alice_example", "text": "Kiln notes"}])
    assert _page(memory, _post(2)).frontmatter["name"] == "Kiln notes"


def test_a_save_a_model_read_or_the_person_titled_is_left_as_it_is(listed):
    server, memory = listed
    _record(server, [{"url": _post(1)}])
    path = memory / "episodes" / f"{_entry(memory, _post(1))['episode_id']}.md"
    held = markdown_parser.parse(path)
    fm = {k: v for k, v in held.frontmatter.items() if k != "processed_by"} | {"processed": True}
    markdown_parser.write(path, fm, held.body)
    page = memory / "entities" / f"{_entry(memory, _post(1))['media_entity_id']}.md"
    kept = markdown_parser.parse(page)
    markdown_parser.write(page, {**kept.frontmatter, "name": "My own title"}, kept.body)
    bank_index.invalidate()
    words = path.read_text()
    _record(server, [{"url": _post(1), "author": "alice_example", "text": "Late words"}])
    assert "Late words" not in path.read_text() and "## Description" not in words
    assert _page(memory, _post(1)).frontmatter["name"] == "My own title"


def test_a_save_the_person_removed_gains_nothing_and_is_not_queued(listed):
    server, memory = listed
    _record(server, [{"url": _post(1)}])
    bookmark_forget.forget(memory, url=_post(1))
    _record(server, [{"url": _post(1), "author": "alice_example", "text": "Late words"}])
    episode = _episode(memory, _post(1))
    assert "Late words" not in episode.body and history_index.save_state(episode.frontmatter) == "no-words"
    assert saved_items.read(memory, SavedFilter())["total"] == 0


def test_an_account_in_a_filter_is_never_logged():
    assert main._redacts("/saved/items", "source=instagram&author=alice_example")


# --- folders -----------------------------------------------------------------------------------------------------------


def test_a_folder_is_read_to_its_end_once_and_those_not_yet_come_first(listed):
    server, memory = listed
    names = [f"Folder {n:02d}" for n in range(14)]
    out = _record(server, [{"url": _post(1)}], reached_end=True, folder_names=names)
    assert "Read each to its end this time" in out
    out = _record(server, [{"url": _post(1)}], folder=names[0], continues=True)
    assert "has not been read to its end yet" in out and not saved_lists.folder_whole(memory, "instagram", names[0])
    _record(server, [{"url": _post(2)}], folder=names[0], continues=True, reached_end=True)
    assert saved_lists.folder_whole(memory, "instagram", names[0])
    order = saved_lists.next_folders(memory, names, "instagram")
    assert names[0] not in order and len(order) == folder_pass.FOLDERS_PER_PASS
    # Folders still to finish leave the read room for more than a catch-up's calls.
    assert saved_lists.pass_calls(memory, "instagram") == saved_lists.WHOLE_PASS_CALLS
    assert not any(n in saved_lists.path().read_text() for n in names)   # a folder's name is never kept here
    row = next(r for r in saved_items.read(memory, SavedFilter(source="instagram"))["items"] if r.get("folders"))
    assert row["folders"] == [names[0]]


# --- reading it all once more ------------------------------------------------------------------------------------------


def test_reading_all_of_a_list_again_happens_only_when_asked_and_turns_nothing_new(listed):
    server, memory = listed
    urls = [_post(n) for n in range(12)]
    _record(server, [{"url": u} for u in urls], reached_end=True)
    assert saved_lists.whole(memory, "instagram")
    assert saved_lists.ask_whole(memory, "instagram")
    assert not saved_lists.whole(memory, "instagram")
    assert "once more, because the posts already in memory were kept without" in saved_lists.screens_words(memory, "instagram")
    out = _record(server, [{"url": u, "author": "alice_example", "text": "Clay"} for u in urls])
    assert "Known ground" not in out and "keep scrolling" in out
    _record(server, [], continues=True)
    _record(server, [{"url": urls[-1], "author": "alice_example"}], continues=True, reached_end=True)
    assert saved_lists.whole(memory, "instagram")
    page = saved_items.read(memory, SavedFilter(source="instagram"))
    assert page["total"] == 12 and page["latest"] is None and all(r["day"] is None for r in page["items"])


def test_a_list_that_is_off_or_has_no_end_is_never_asked_for_whole(listed):
    _server, memory = listed
    assert not saved_lists.ask_whole(memory, "reddit")
    reading_settings.update(saved_lists_={"x-reposts": True, "x-following": True})
    assert not saved_lists.ask_whole(memory, "x-reposts") and not saved_lists.ask_whole(memory, "x-following")


def test_a_check_asks_for_a_whole_read_only_when_told_to(listed):
    server, memory = listed
    _record(server, [{"url": _post(1)}], reached_end=True)
    asyncio.run(source_streams.check(memory, ["instagram"], channels=[], connectors_connected={}))
    assert saved_lists.whole(memory, "instagram")
    done = asyncio.run(source_streams.check(memory, ["instagram"], channels=[], connectors_connected={}, whole=True))
    assert [r["result"] for r in done].count("requested") == 1
    assert not saved_lists.whole(memory, "instagram") and saved_lists.whole(memory, "x") is False


# --- the account, as a filter and in the find ----------------------------------------------------------------------------


def test_saves_are_filtered_and_found_by_account(listed):
    server, memory = listed
    _record(server, [{"url": _post(1), "author": "alice_example", "text": "Clay"},
                     {"url": _post(2), "author": "Alice_Example"}, {"url": _post(3), "author": "bob_example"},
                     {"url": _post(4)}])
    page = saved_items.read(memory, SavedFilter(source="instagram"))
    assert page["authors"] == [{"name": page["authors"][0]["name"], "count": 2}, {"name": "bob_example", "count": 1}]
    assert page["authors"][0]["name"].casefold() == "alice_example"
    mine = saved_items.read(memory, SavedFilter(source="instagram", author="@ALICE_example"))
    assert mine["total"] == 2 and len(mine["authors"]) == 2           # the chips stay, so another can be picked
    assert saved_items.read(memory, SavedFilter(source="instagram", q="bob_example"))["total"] == 1
    assert saved_items.read(memory, SavedFilter(q="alice_example"))["total"] == 2
    with pytest.raises(saved_items.UnknownFilter):
        saved_items.read(memory, SavedFilter(author="alice_example"))


def test_a_saves_page_says_its_folder_its_account_and_no_day_it_cannot_know(tmp_path, monkeypatch):
    from api.tests.test_saved_why import _bank as bank_of, _client as client_of
    from api.tests.test_saves_remove_many_g245 import _seed

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = bank_of(tmp_path, git=True)
    ids = _seed(memory, 2, folder=("Studio", 1))
    client = client_of(memory, monkeypatch)
    media = client.get(f"/entities/{ids[0]}").json()["media"]
    assert media["folders"] == ["Studio"] and media["channel"] == "bob_example"
    assert media["savedDay"] is None and media["posted"]          # the list gave no day; the post's id holds its own
    assert client.get(f"/entities/{ids[1]}").json()["media"]["folders"] == []


def test_a_saves_page_shows_the_picture_its_tile_shows(tmp_path, monkeypatch):
    from api.services import markdown_parser as md, media_preview
    from api.tests.test_bank_binding import PNG
    from api.tests.test_saved_why import _bank as bank_of, _client as client_of
    from api.tests.test_saves_remove_many_g245 import _seed

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = bank_of(tmp_path, git=True)
    save = _seed(memory, 1)[0]
    client = client_of(memory, monkeypatch)
    before = client.get(f"/entities/{save}")
    assert before.json()["media"]["preview"] is None
    assert media_preview.store_posted(memory, save, PNG) == "stored"            # the tile a list read sends
    page = client.get(f"/entities/{save}", headers={"If-None-Match": before.headers["etag"]})
    tile = client.get("/saved/items", params={"source": "instagram"}).json()["items"][0]["preview"]
    assert page.status_code == 200 and page.json()["media"]["preview"] == tile  # a card opened before asks again and gets it
    path = memory / "entities" / f"{save}.md"
    parsed = md.parse(path)
    md.write(path, {**parsed.frontmatter, "picture": {"kind": "initials"}}, parsed.body)
    bank_index.invalidate()
    assert client.get(f"/entities/{save}").json()["media"]["preview"] is None   # his own choice of no picture holds

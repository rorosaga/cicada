"""Ruling 87 (owner 2026-11-30: "unsaves must be captured") — a save taken off the list it was saved on. Before any
model read it, it leaves the queue and the pile and is never read; after, it keeps what was learned and carries the
mark with its date; saved again, it is back as it was. Noticed by the notch (``site-unsave``), by a re-read of the
site's list, by the bookmark sync and by the stars sync. Synthetic posts and links only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from _reading_fixtures import git_log, porcelain, reading  # noqa: F401 — `reading` is a fixture
from api.services import (bookmark_seen, bookmark_sync, github_repos, history_index, markdown_parser, media_ingestor,
                          reading_settings, saved_lists, site_saves, unsaved_lists)

from api.routers import sources as sources_routes
from api.tests.test_saved_why import _bank, _chrome, _client, _leaf, _offline, _sync, run  # noqa: F401 — fixtures and scratch bank

POST = "https://x.com/alpha_user/status/1900000000000000001"
WORDS = "A long thread about append-only logs and why the sync engine was rebuilt around one."


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))


def _fm(memory, episode_id) -> dict:
    return markdown_parser.parse(memory / "episodes" / f"{episode_id}.md").frontmatter


def _set(memory, episode_id, **keys) -> None:
    path = memory / "episodes" / f"{episode_id}.md"
    parsed = markdown_parser.parse(path)
    fm = {**parsed.frontmatter, **keys}
    markdown_parser.write(path, {k: v for k, v in fm.items() if v is not None}, parsed.body)


def _save(client, url=POST, text=WORDS, site="x"):
    r = client.post("/sources/site-save", json={"site": site, "url": url, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def _unsave(client, url=POST, site="x"):
    r = client.post("/sources/site-unsave", json={"site": site, "url": url})
    assert r.status_code == 200, r.text
    return r.json()


def _row(client, url):
    return next(i for i in client.get("/sources").json()["items"] if i["url"] == url)


# --- before Sleep read it ----------------------------------------------------------------------------------------


def test_an_unsave_before_sleep_read_it_takes_the_save_out_of_the_queue(tmp_path, monkeypatch):
    """The owner's case: bookmarked on X, unbookmarked three seconds later, and it was still waiting for Sleep."""
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    saved = _save(client)
    assert history_index.save_state(_fm(memory, saved["episodeId"])) == "waiting"
    assert _unsave(client)["status"] == "marked"
    fm = _fm(memory, saved["episodeId"])
    # Out of the queue for good, and it says why. Nothing is removed: the episode, its page and its row stay.
    assert fm["processed"] is True and fm["processed_by"] == "unsaved" and fm["unsaved_from"] == "waiting"
    assert history_index.save_state(fm) == "unsaved" and not history_index.waits_for_model(fm)
    assert not history_index.mentionable(fm) and not history_index.in_pile(fm)
    assert (memory / "entities" / f"{saved['mediaEntityId']}.md").is_file()
    row = _row(client, POST)
    assert row["unsavedAt"] and row["unsavedAt"].endswith("Z") and row["leftBrowser"][0]["browser"] == "X"
    assert client.get(f"/episodes/{saved['episodeId']}/text").json()["unsavedAt"] == row["unsavedAt"]
    # Saved again: it waits for tonight as it did, and the mark is gone.
    again = _save(client)
    assert again["status"] == "duplicate"
    fm = _fm(memory, saved["episodeId"])
    assert fm["processed"] is False and "processed_by" not in fm and "unsaved_from" not in fm
    assert "left_site_at" not in fm and _row(client, POST)["unsavedAt"] is None


def test_an_answer_given_after_the_unsave_does_not_queue_it_again(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    saved = _save(client)
    _unsave(client)
    why = client.post("/sources/saved-why", json={"url": POST, "reasons": ["read_later"], "text": "for the sync idea"})
    assert why.status_code == 200, why.text
    fm = _fm(memory, saved["episodeId"])
    # The person's words are kept on the save; it still never reaches a model while it is off the list.
    assert fm["saved_why"]["text"] == "for the sync idea" and history_index.save_state(fm) == "unsaved"


def test_a_save_in_the_pile_leaves_it_and_goes_back_when_saved_again(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    saved = _save(client)
    _set(memory, saved["episodeId"], processed=True, processed_by="index")
    _unsave(client)
    fm = _fm(memory, saved["episodeId"])
    assert fm["processed_by"] == "unsaved" and fm["unsaved_from"] == "pile"
    # Its turn never comes while it is off the list.
    turns = history_index.take_turns(memory)
    assert turns.pile == 0 and not turns.released
    _save(client)
    assert history_index.save_state(_fm(memory, saved["episodeId"])) == "pile"


def test_a_save_marked_before_the_rule_leaves_the_queue_at_the_next_sleep(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    saved = _save(client)
    _set(memory, saved["episodeId"], left_site_at="2026-11-30T16:08:07Z")   # how a build before this left it
    assert history_index.save_state(_fm(memory, saved["episodeId"])) == "waiting"
    turns = history_index.take_turns(memory)
    assert turns.withdrawn == [f"episodes/{saved['episodeId']}.md"] and turns.withdrawn[0] in turns.paths
    assert history_index.save_state(_fm(memory, saved["episodeId"])) == "unsaved"
    assert history_index.take_turns(memory).withdrawn == []
    # The backend's start does the same sweep, so the person does not see it wait until the night.
    _set(memory, saved["episodeId"], processed=False, processed_by=None, unsaved_from=None)
    assert run(sources_routes.withdraw_unsaved_saves(sources_routes.get_settings())) == 1
    assert history_index.save_state(_fm(memory, saved["episodeId"])) == "unsaved"


# --- after Sleep read it -----------------------------------------------------------------------------------------


def test_an_unsave_after_sleep_read_it_keeps_what_was_learned_and_carries_the_mark(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    saved = _save(client)
    _set(memory, saved["episodeId"], processed=True, processed_by="sleep")
    before = _row(client, POST)["relevance"]
    _unsave(client)
    fm = _fm(memory, saved["episodeId"])
    assert fm["processed"] is True and fm["processed_by"] == "sleep" and "unsaved_from" not in fm
    assert history_index.save_state(fm) == "read" and history_index.unsaved_at(fm)
    row = _row(client, POST)
    # Its weight from then on: half of what a kept save would have, derived on read.
    assert row["unsavedAt"] and row["relevance"] == pytest.approx(before * history_index.UNSAVED_WEIGHT)
    _save(client)
    assert _row(client, POST)["relevance"] == pytest.approx(before)
    assert history_index.save_state(_fm(memory, saved["episodeId"])) == "read"


def test_the_wire_form_is_one_instant():
    assert history_index.unsaved_wire({"left_site_at": "2026-11-30T16:08:07Z"}) == "2026-11-30T16:08:07Z"
    assert history_index.unsaved_wire({"left_site_at": "2026-11-30T17:08:07+01:00"}) == "2026-11-30T16:08:07Z"
    assert history_index.unsaved_wire({"left_site_at": "2026-11-30"}) == "2026-11-30T12:00:00Z"
    assert history_index.unsaved_wire({}) is None


# --- a re-read of the site's list ---------------------------------------------------------------------------------


def _x(n: int) -> str:
    return f"https://x.com/alpha_user/status/19000000000000000{n:02d}"


def _read(server, items, **kw):
    return server.handle_tool("cicada_record_saved_list", {"platform": "x", "outcome": "read", "items": items, **kw})


def _episode_of(memory, url) -> str:
    idx = media_ingestor.load_url_index(memory)
    entry = idx[media_ingestor.url_hash(url)]
    return idx.get(entry.get("alias_of"), entry)["episode_id"]


def _age(memory, url, *, days: float, clicked: bool = False) -> None:
    """Make the save look received ``days`` ago; ``clicked`` keeps the click's own instant, as the notch writes it."""
    at = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
    _set(memory, _episode_of(memory, url), received_at=at, timestamp=at, added_at=at if clicked else None)


def test_a_whole_read_marks_the_saves_the_list_no_longer_shows(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"x": True})
    _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in (1, 2, 3)], reached_end=True)
    for n in (1, 2, 3):
        _age(memory, _x(n), days=3)
    saved_lists.note(memory, "x", "read", items=0, now=datetime.now(timezone.utc) - timedelta(days=2))   # that pass is over
    out = _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in (1, 3)], reached_end=True)
    assert "1 post(s) saved before are no longer on this list" in out, out
    gone = _fm(memory, _episode_of(memory, _x(2)))
    assert history_index.unsaved_at(gone) and history_index.save_state(gone) == "unsaved"
    assert not history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(1))))
    # The read's own commit carries it (the two rows this test aged by hand are the only files left dirty).
    assert _episode_of(memory, _x(2)) not in porcelain(memory) and "no longer on the list" in git_log(memory, 1)
    # The list shows it again (saved again somewhere else): the mark goes and it waits as before.
    saved_lists.note(memory, "x", "read", items=0, now=datetime.now(timezone.utc) - timedelta(days=1))
    back = _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in (2, 1, 3)])
    assert "1 post(s) held as unsaved are on this list again" in back, back
    again = _fm(memory, _episode_of(memory, _x(2)))
    assert not history_index.unsaved_at(again) and history_index.save_state(again) == "waiting"


def test_a_read_of_the_top_marks_only_a_save_whose_click_was_seen(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"x": True})
    client = _client(memory, monkeypatch)
    _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in (1, 2, 3, 4)])
    for n in (1, 2, 3, 4):
        _age(memory, _x(n), days=9 - n)        # 1 is the oldest known row, 4 the newest
    _save(client, url=_x(7))                    # bookmarked on this Mac two days ago: the notch saw the click
    _age(memory, _x(7), days=2, clicked=True)
    saved_lists.note(memory, "x", "read", items=0, now=datetime.now(timezone.utc) - timedelta(days=1))
    # Today's read of the top shows a new post and three older ones, and not the one bookmarked here.
    out = _read(server, [{"url": _x(9), "text": f"{WORDS} 9"}] + [{"url": _x(n), "text": f"{WORDS} {n}"} for n in (4, 3, 2)])
    assert "1 post(s) saved before are no longer on this list" in out, out
    assert history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(7))))
    # The oldest known save was below where the read stopped: nothing is said about it.
    assert not history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(1))))


def test_one_older_row_is_not_enough_and_a_folder_page_says_nothing(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"x": True})
    client = _client(memory, monkeypatch)
    _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in (1, 2)])
    for n in (1, 2):
        _age(memory, _x(n), days=9 - n)
    _save(client, url=_x(7))
    _age(memory, _x(7), days=2, clicked=True)
    saved_lists.note(memory, "x", "read", items=0, now=datetime.now(timezone.utc) - timedelta(days=1))
    _read(server, [{"url": _x(2), "text": f"{WORDS} 2"}])
    assert not history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(7))))


def test_too_many_gone_at_once_is_taken_as_a_bad_read(tmp_path):
    memory = _bank(tmp_path)
    started = datetime.now(timezone.utc)
    old = (started - timedelta(days=5)).isoformat()
    for n in range(1, 13):
        markdown_parser.write(memory / "episodes" / f"ep_2026-11-01_{n:03d}.md", {
            "id": f"ep_2026-11-01_{n:03d}", "timestamp": old, "received_at": old, "origin": "x-bookmarks",
            "folder": "Bookmarks", "url": _x(n), "media_entity_id": f"media-{n}", "processed": True,
            "processed_by": "sleep"}, "# post")
    seen = {"started": started.isoformat(), "from_top": True, "shown": ["ep_2026-11-01_001"]}
    assert unsaved_lists.gone(memory, key="x", origin="x-bookmarks", seen=seen, whole=True) == ([], 11)
    seen["shown"] = [f"ep_2026-11-01_{n:03d}" for n in range(1, 11)]
    ids, doubt = unsaved_lists.gone(memory, key="x", origin="x-bookmarks", seen=seen, whole=True)
    assert sorted(ids) == ["ep_2026-11-01_011", "ep_2026-11-01_012"] and doubt == 0
    # A pass that did not begin at the top, or forgot part of what it showed, says nothing.
    assert unsaved_lists.gone(memory, key="x", origin="x-bookmarks", seen={**seen, "from_top": False}, whole=True) == ([], 0)
    assert unsaved_lists.gone(memory, key="x", origin="x-bookmarks", seen={**seen, "shown_cut": True}, whole=True) == ([], 0)


# --- G262: a read that looks short is a held end, not the end of the list ---------------------------------------


def _twelve(memory, *, reached_end=False, server=None):
    _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in range(1, 13)], **(
        {"reached_end": True} if reached_end else {}))
    for n in range(1, 13):
        _age(memory, _x(n), days=3)
    saved_lists.note(memory, "x", "read", items=0, now=datetime.now(timezone.utc) - timedelta(days=2))   # that pass is over


def test_a_short_read_that_says_it_reached_the_end_is_held_and_a_full_read_clears_it(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"x": True})
    _twelve(memory, server=server)
    # The page stopped loading after one row and the reader took that for the end: eleven of twelve look gone.
    out = _read(server, [{"url": _x(1), "text": f"{WORDS} 1"}], reached_end=True)
    assert "not taken as the end of the list" in out and "11 saved post(s)" in out, out
    assert "whole list is in memory" not in out and "setFocusEmulationEnabled" in out
    assert not any(history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(n)))) for n in range(1, 13))
    assert not saved_lists.whole(memory, "x")          # the next read is asked for the whole list again
    held = saved_lists.pending_gone(memory, "x")
    assert len(held["ids"]) == 11 and held["shown"] == 1
    # That read goes all the way and shows every post: nothing was off the list, and the check is settled.
    out = _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in range(1, 13)], reached_end=True)
    assert "no longer on this list" not in out and "whole list is in memory" in out, out
    assert saved_lists.whole(memory, "x") and saved_lists.pending_gone(memory, "x") == {}
    assert not any(history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(n)))) for n in range(1, 13))


def test_a_held_end_is_marked_when_the_next_full_read_agrees(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"x": True})
    _twelve(memory, server=server)
    _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in (1, 2)], reached_end=True)
    assert len(saved_lists.pending_gone(memory, "x")["ids"]) == 10
    # Shorter full reads say nothing about them, however many: still held, and the bar stays where it was.
    for _ in range(2):
        out = _read(server, [{"url": _x(1), "text": f"{WORDS} 1"}], reached_end=True)
        assert "not taken as the end of the list" in out, out
    assert saved_lists.pending_gone(memory, "x")["shown"] == 2
    assert not any(history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(n)))) for n in range(1, 13))
    # A full read that went as far agrees: the person really took them off the list.
    out = _read(server, [{"url": _x(n), "text": f"{WORDS} {n}"} for n in (1, 2)], reached_end=True)
    assert "10 post(s) saved before are no longer on this list" in out, out
    gone = [n for n in range(1, 13) if history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(n))))]
    assert gone == list(range(3, 13)), gone
    assert saved_lists.whole(memory, "x") and saved_lists.pending_gone(memory, "x") == {}


def test_a_list_already_whole_keeps_its_end_and_a_short_later_read_never_confirms(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"x": True})
    _twelve(memory, server=server, reached_end=True)
    assert saved_lists.whole(memory, "x")
    # A later read (asked only for what is new) that claims the end after one row: held, the list stays whole.
    for _ in range(2):
        _read(server, [{"url": _x(1), "text": f"{WORDS} 1"}], reached_end=True)
    assert saved_lists.whole(memory, "x") and len(saved_lists.pending_gone(memory, "x")["ids"]) == 11
    assert not any(history_index.unsaved_at(_fm(memory, _episode_of(memory, _x(n)))) for n in range(1, 13))


def test_an_empty_page_of_a_list_memory_holds_many_saves_for_is_not_its_end(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(saved_lists_={"x": True})
    _twelve(memory, server=server)
    _read(server, [])
    assert not saved_lists.whole(memory, "x")


def test_every_list_read_is_told_to_keep_its_tab_focused(reading, monkeypatch):  # noqa: F811
    _, memory = reading
    reading_settings.update(saved_lists_={"x": True})
    lines = saved_lists.queue_lines(memory, can_record=True)
    assert lines and lines[-1] == saved_lists.FOCUS_WORDS


def test_look_settles_a_pending_check_only_from_a_later_full_read(tmp_path):
    memory = _bank(tmp_path)
    started = datetime.now(timezone.utc)
    old = (started - timedelta(days=5)).isoformat()
    ids = [f"ep_2026-11-01_{n:03d}" for n in range(1, 13)]
    for n, eid in enumerate(ids, 1):
        markdown_parser.write(memory / "episodes" / f"{eid}.md", {
            "id": eid, "timestamp": old, "received_at": old, "origin": "x-bookmarks", "folder": "Bookmarks",
            "url": _x(n), "media_entity_id": f"media-{n}", "processed": True, "processed_by": "sleep"}, "# post")
    assert unsaved_lists.cap(12) == 5 and unsaved_lists.cap(579) == 25 and unsaved_lists.cap(200) == 10
    seen = {"started": started.isoformat(), "from_top": True, "shown": ids[:1], "full": True, "id": "b"}
    first = unsaved_lists.look(memory, key="x", origin="x-bookmarks", seen=seen, whole=True)
    assert first.ids == [] and sorted(first.held) == ids[1:] and not first.settled
    pending = {"ids": first.held, "at": started.isoformat(), "shown": 1, "pass": "a"}
    agree = unsaved_lists.look(memory, key="x", origin="x-bookmarks", seen=seen, whole=True, pending=pending)
    assert sorted(agree.ids) == ids[1:] and agree.held == [] and agree.settled
    # Not asked for the whole list, the very pass that held it, or a shorter read: nothing is confirmed.
    for other, check in (({**seen, "full": False}, pending), ({**seen, "id": "a"}, pending),
                         ({**seen, "id": None}, pending), (seen, {**pending, "shown": 2})):
        out = unsaved_lists.look(memory, key="x", origin="x-bookmarks", seen=other, whole=True, pending=check)
        assert out.ids == [] and len(out.held) == 11
    # The old gone() is unchanged for every other caller.
    assert unsaved_lists.gone(memory, key="x", origin="x-bookmarks", seen=seen, whole=True) == ([], 11)


# --- the other doors ----------------------------------------------------------------------------------------------


def test_a_bookmark_gone_from_its_browser_is_unsaved_and_one_put_back_is_saved(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    leaves = [_leaf(f"https://blog.bob-example.org/notes/page-{n}", f"Page {n}") for n in range(1, 6)]
    _sync(memory, _chrome(*leaves))
    gone_url = leaves[2]["url"]
    episode = _episode_of(memory, gone_url)
    waited = history_index.save_state(_fm(memory, episode))
    assert waited in ("waiting", "pile")
    _sync(memory, _chrome(*(leaf for leaf in leaves if leaf["url"] != gone_url)))
    fm = _fm(memory, episode)
    assert history_index.unsaved_at(fm) and history_index.save_state(fm) == "unsaved" and fm["unsaved_from"] == waited
    assert not history_index.unsaved_at(_fm(memory, _episode_of(memory, leaves[0]["url"])))
    _sync(memory, _chrome(*leaves))
    fm = _fm(memory, episode)
    assert not history_index.unsaved_at(fm) and history_index.save_state(fm) == waited


def test_a_repository_no_longer_starred_is_unsaved_on_its_own_save(tmp_path):
    memory = _bank(tmp_path)
    markdown_parser.write(memory / "episodes" / "ep_2026-11-01_001.md", {
        "id": "ep_2026-11-01_001", "timestamp": "2026-11-01T10:00:00+00:00", "origin": "github-starred",
        "url": "https://github.com/alpha-org/alpha-project", "media_entity_id": "media-alpha", "processed": True,
        "processed_by": "index"}, "# alpha-project")
    page = {"source_episodes": ["ep_2026-11-01_001"]}
    assert github_repos._star_left(memory, page, True) == ["episodes/ep_2026-11-01_001.md"]
    fm = _fm(memory, "ep_2026-11-01_001")
    assert history_index.unsaved_at(fm) and fm["processed_by"] == "unsaved" and fm["unsaved_from"] == "pile"
    assert github_repos._star_left(memory, page, True) == []
    assert github_repos._star_left(memory, page, False) == ["episodes/ep_2026-11-01_001.md"]
    assert history_index.save_state(_fm(memory, "ep_2026-11-01_001")) == "pile"


def test_a_whole_read_of_substack_saved_marks_what_it_no_longer_shows(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    reading_settings.update(substack_lists_={"saved": True, "liked": True})

    def post(n: int) -> dict:
        return {"url": f"https://alpha-letter.substack.com/p/post-{n}", "title": f"Post {n}", "author": "Alice Example"}

    def read(items, name="saved", **kw):
        return server.handle_tool("cicada_record_substack_list", {"list": name, "outcome": "read", "items": items, **kw})

    read([post(n) for n in (1, 2, 3)])
    read([post(9)], name="liked")
    for n in (1, 2, 3, 9):
        _age(memory, post(n)["url"], days=3)
    # A read that stopped early says nothing; the whole list does. A liked post is not the saved list's to judge.
    assert "no longer on this list" not in read([post(1)])
    out = read([post(1), post(3)], reached_end=True)
    assert "1 post(s) saved before are no longer on this list" in out, out
    assert history_index.unsaved_at(_fm(memory, _episode_of(memory, post(2)["url"])))
    assert not history_index.unsaved_at(_fm(memory, _episode_of(memory, post(9)["url"])))
    assert "held as unsaved are on this list again" in read([post(2)])
    assert not history_index.unsaved_at(_fm(memory, _episode_of(memory, post(2)["url"])))


def test_a_feed_save_the_notch_misread_keeps_one_marked_save(tmp_path, monkeypatch):
    """#967: the same words clicked again are settled by the record, through the same mark."""
    memory = _bank(tmp_path)
    client = _client(memory, monkeypatch)
    block = "\\n".join(["Alice Example", "Staff engineer at alpha-project", "3d", WORDS, "42 comments"])
    first = client.post("/sources/site-words", json={"site": "linkedin", "words": block}).json()
    second = client.post("/sources/site-words", json={"site": "linkedin", "words": block}).json()
    assert second["direction"] == "unsaved"
    fm = _fm(memory, first["save"]["episodeId"])
    assert history_index.save_state(fm) == "unsaved" and fm["unsaved_from"] == "waiting"
    third = client.post("/sources/site-words", json={"site": "linkedin", "words": block}).json()
    assert third["direction"] == "saved"
    assert history_index.save_state(_fm(memory, first["save"]["episodeId"])) == "waiting"

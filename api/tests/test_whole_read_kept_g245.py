"""G245 (owner 2026-12-21): a whole read of an old list that is kept and searchable, never queued for Sleep: every save gains
its account, words and folder, no model is owed a read, what he removed stays removed, and a post he took off the site's list
is told from a read that stopped early. Synthetic list, placeholder names."""
from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from _reading_fixtures import porcelain, reading  # noqa: F401 — `reading` is a fixture
from test_folders_follow_site_g245 import Site, ig  # noqa: F401 — `ig` is a fixture
from api.services import (bank_index, episode_staging, history_index, markdown_parser, private_store, save_folders, saved_lists,
                          saved_lookup, saved_mentions, saved_why, site_saves)
from test_more_lists_g245 import _entry, _episode, _page, _record

N = 60


def _fm(ig, i):
    return _episode(ig.memory, ig.url(i)).frontmatter


def _path(ig, i):
    return private_store.path(ig.memory, _entry(ig.memory, ig.url(i))["episode_id"])


@pytest.fixture
def old(ig):  # noqa: F811
    """A list read as links alone, weeks ago: no account, no words, nothing to read."""
    ig.server.handle_tool("cicada_record_saved_list", {"platform": "instagram", "outcome": "read", "reached_end": True,
                                                       "items": [{"url": ig.url(i)} for i in range(N)]})
    then = (datetime.now(timezone.utc) - timedelta(days=13)).isoformat()
    for i in range(N):
        episode_staging.amend_frontmatter(_path(ig, i), lambda fm: fm.update(received_at=then, timestamp=then) or True)
    with saved_lists._locked() as data:
        data["banks"][ig.memory.name]["instagram"]["pass"]["at"] = then
    bank_index.invalidate(ig.memory)
    assert {history_index.save_state(_fm(ig, i)) for i in range(N)} == {"no-words"}
    return ig


def _queued(ig):
    """The saves of this list that wait for Sleep (the fixture's own conversation is no save)."""
    return [f.path.stem for f in bank_index.files(ig.memory, "episodes")
            if not (f.frontmatter or {}).get("processed") and history_index.save_shaped(f.frontmatter or {}) is not None]


def test_a_kept_read_gives_every_save_its_words_and_queues_none(old):
    assert saved_lists.ask_whole(old.memory, "instagram", keep=True)
    out = old.all(range(N + 3), ["Kitchen", "Trips"])           # three saved since: kept the same way
    assert "kept and searchable" in out and "3 new post(s)" in out
    old.folder("Kitchen", range(5)), old.folder("Trips", range(3, 9))
    for i in range(N + 3):
        fm, page = _fm(old, i), _page(old.memory, old.url(i))
        assert history_index.save_state(fm) == "kept" and history_index.not_read(fm)
        assert page.frontmatter["media"]["channel"] == "alice_example" and f"words {i}" in page.body
    assert old.held() == {"Kitchen": 5, "Trips": 6}
    assert _queued(old) == [] and not history_index.turns_due(old.memory)
    assert history_index.take_turns(old.memory).released == []   # no night ever takes one from here
    # the read is over: the next, ordinary one is not a kept one
    assert not saved_lists.keeps_only(old.memory, "instagram")
    assert "Sleep reads about" in old.all(range(5))


def test_the_kept_read_stays_one_over_several_passes(old):
    saved_lists.ask_whole(old.memory, "instagram", keep=True)
    _record(old.server, "instagram", items=old.rows(range(10)))
    with saved_lists._locked() as data:                          # the browser stopped; it goes on the next day
        data["banks"][old.memory.name]["instagram"]["pass"]["at"] = "2026-01-01T00:00:00+00:00"
    old.all(range(N), ["Kitchen", "Trips"])
    old.folder("Kitchen", [0])
    with saved_lists._locked() as data:
        data["banks"][old.memory.name]["instagram"]["pass"]["at"] = "2026-01-01T00:00:00+00:00"
    assert saved_lists.keeps_only(old.memory, "instagram")       # Trips is still to be read
    old.folder("Trips", [1])
    assert _queued(old) == [] and not saved_lists.keeps_only(old.memory, "instagram")


def test_a_kept_save_is_read_once_he_talks_about_it_or_gives_its_folder_a_reason(old):
    saved_lists.ask_whole(old.memory, "instagram", keep=True)
    old.all(range(N), ["Kitchen"])
    old.folder("Kitchen", [1])
    assert history_index.mentionable(_fm(old, 0))
    episode = _entry(old.memory, old.url(0))["episode_id"]
    assert history_index.wake(old.memory, episode, saved_mentions.WHY_LINK, "2026-12-21T00:00:00+00:00")
    save_folders.set_reason(old.memory, site="instagram", folder="Kitchen",
                            answer=saved_why.Answer(reasons=[], text="for the kitchen", project=None, project_name=None))
    bank_index.invalidate(old.memory)
    assert len(_queued(old)) == 2
    assert saved_lookup._unread_state(_fm(old, 2)) == "kept"


def test_an_unsaved_kept_save_is_withdrawn_and_comes_back_as_it_was(old):
    saved_lists.ask_whole(old.memory, "instagram", keep=True)
    old.all(range(N))
    assert site_saves.mark_left(_path(old, 4), "2026-12-21T00:00:00Z")
    assert history_index.save_state(_fm(old, 4)) == "unsaved" and not history_index.mentionable(_fm(old, 4))
    site_saves.clear_left(_path(old, 4))
    assert history_index.save_state(_fm(old, 4)) == "kept"


def test_what_he_removed_stays_removed_to_the_byte(old):
    path = _path(old, 7)
    episode_staging.amend_frontmatter(path, lambda fm: fm.update(source_deleted_at="2026-12-20T00:00:00+00:00") or True)
    page = old.memory / "entities" / f"{_entry(old.memory, old.url(7))['media_entity_id']}.md"
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, {**parsed.frontmatter, "status": "archived"}, parsed.body)
    bank_index.invalidate(old.memory)
    before = path.read_bytes(), page.read_bytes()
    saved_lists.ask_whole(old.memory, "instagram", keep=True)
    assert "1 post(s) the person removed from Cicada" in old.all(range(N), ["Kitchen"])
    old.folder("Kitchen", [7, 8])
    assert (path.read_bytes(), page.read_bytes()) == before and old.held() == {"Kitchen": 1}


def test_gone_from_the_list_is_told_from_a_read_that_stopped_early(old):
    def unsaved():
        return {i for i in range(N) if history_index.unsaved_at(_fm(old, i))}

    old.all([i for i in range(N) if i not in (3, 20, 41)])       # three taken off, here and there
    assert unsaved() == {3, 20, 41}
    # cut short of the end by a run of the oldest: nothing is marked on that read alone
    with saved_lists._locked() as data:
        assert not data["banks"][old.memory.name]["instagram"].get("pending_gone")
    out = _record(old.server, "instagram", items=old.rows(range(30)))
    assert unsaved() == {41}                                     # two are on the list again, and no end was claimed
    assert "very bottom" not in out


def test_a_run_missing_from_the_bottom_waits_for_a_second_read(reading, monkeypatch):  # noqa: F811
    monkeypatch.setattr(saved_lists, "DAILY_READS", 999)
    from api.services import reading_settings

    server, memory = reading
    reading_settings.update(saved_lists_={"instagram": True})
    site = Site(server, memory, "instagram")
    for start in (0, 200):
        _record(server, "instagram", items=site.rows(range(start, start + 200)), continues=start > 0, reached_end=start > 0)
    then = (datetime.now(timezone.utc) - timedelta(days=13)).isoformat()
    for f in list(bank_index.files(memory, "episodes")):
        episode_staging.amend_frontmatter(f.path, lambda fm: fm.update(received_at=then, timestamp=then) or True)
    subprocess.run(["git", "-C", str(memory), "commit", "-qam", "backdate"], check=True)
    bank_index.invalidate(memory)

    def whole():
        gone = {5, 390, 391, 392, 393, 394, 395, 396, 397, 398, 399}
        _record(server, "instagram", items=site.rows(range(200) if 5 not in gone else [i for i in range(200) if i != 5]))
        return _record(server, "instagram", items=site.rows([i for i in range(200, 400) if i not in gone]), continues=True,
                       reached_end=True)

    saved_lists.ask_whole(memory, "instagram")
    out = whole()
    marked = {i for i in range(400) if history_index.unsaved_at(_episode(memory, site.url(i)).frontmatter)}
    assert "10 saved post(s) at the very bottom" in out and marked == {5}
    saved_lists.ask_whole(memory, "instagram")
    whole()
    assert sum(bool(history_index.unsaved_at(_episode(memory, site.url(i)).frontmatter)) for i in range(400)) == 11
    assert porcelain(memory) == ""


def test_ranking_a_long_list_reads_the_pages_once(old, monkeypatch):
    from api.services import save_dates, unsaved_lists

    calls, real = [], save_dates.every
    monkeypatch.setattr(save_dates, "every", lambda m: calls.append(1) or real(m))
    held = [(f.path.stem, f.frontmatter) for f in bank_index.files(old.memory, "episodes")]
    unsaved_lists._below(old.memory, held, {held[0][0]})
    assert len(calls) == 1

"""G245 (22 Dec: the browser was signed in to another account of the person's, whose whole saved list was two posts): a read
that shares nothing with what Cicada holds takes nothing away and says why, however often it is repeated, on every source.
The account is part of a list's identity. Two made-up accounts, placeholder names."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from _reading_fixtures import porcelain, reading  # noqa: F401 — `reading` is a fixture
from test_folders_follow_site_g245 import SITES, Site
from test_more_lists_g245 import _episode, _on, _record
from api.services import (bank_index, bookmark_seen, folder_pass, follows_people, history_index, list_pages, markdown_parser,
                          media_ingestor, save_folders, saved_lists, unsaved_lists)

MINE, OTHER = range(12), (50, 51)
FOLDERS = [{"name": "Kitchen", "id": "1", "count": 6}, {"name": "Studio", "id": "2", "count": 6}]


def _days_ago(memory, days):
    """Every save so far came in ``days`` ago, and the read that brought them is over."""
    at = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
    for f in list(bank_index.files(memory, "episodes")):
        parsed = markdown_parser.parse(f.path)
        markdown_parser.write(f.path, {**parsed.frontmatter, "received_at": at, "timestamp": at}, parsed.body)
    bank_index.invalidate(memory)


class Two(Site):
    def next_day(self):
        saved_lists.note(self.memory, self.key, "read", items=0, now=datetime.now(timezone.utc) - timedelta(days=1))

    def gone(self, ids):
        return [i for i in ids if history_index.unsaved_at(_episode(self.memory, self.url(i)).frontmatter)]


@pytest.fixture(params=sorted(SITES))
def two(request, reading, monkeypatch):  # noqa: F811
    server, memory = reading
    monkeypatch.setattr(saved_lists, "DAILY_READS", 999)
    monkeypatch.setattr(list_pages, "start_sync", lambda *a, **k: False)
    _on(request.param)
    site = Two(server, memory, request.param)
    site.all(MINE, FOLDERS, handle="alice_example")
    site.folder("Kitchen", range(6)), site.folder("Studio", range(6, 12))
    _days_ago(memory, 3)
    site.next_day()
    return site


def test_another_accounts_whole_list_takes_nothing_however_often_it_is_read(two):
    for _ in range(4):
        out = two.all(OTHER, [{"name": "Other things", "id": "9", "count": 2}])
        assert "signed in to another account" in out and "no longer on this list" not in out and "taken out" not in out, out
        two.folder("Kitchen", OTHER)               # a folder of the same name over there
        two.next_day()
    assert two.gone(MINE) == [] and two.held()["Studio"] == 6
    assert all("Kitchen" in two.of(i) for i in range(6))
    # The person's own account again: the doubt goes, and the read is believed as before.
    out = two.all([*MINE[:-1]], FOLDERS)
    assert "another account" not in out and saved_lists.strange_since(two.memory, two.key) is None, out
    assert two.gone(MINE) == [11]


def test_an_empty_first_screen_takes_nothing(two):
    for _ in range(3):
        two.all([], [{"name": "Other things", "id": "9"}])
        two.next_day()
    assert two.gone(MINE) == [] and two.held() == {"Kitchen": 6, "Studio": 6}


def test_two_accounts_that_share_a_few_posts_are_still_two(two):
    for _ in range(3):
        out = two.all([0, 1, 2, *range(50, 60)])
        assert "signed in to another account" in out, out
        two.next_day()
    assert two.gone(MINE) == []


def test_a_real_clear_out_is_still_followed_by_the_second_read(two):
    saved_lists.ask_whole(two.memory, two.key)
    assert "not taken as the end" in two.all([0, 1])
    two.next_day()
    two.all([0, 1])
    assert two.gone(MINE) == list(range(2, 12))


def test_new_saves_over_known_ones_are_the_same_list(two):
    out = _record(two.server, two.key, items=two.rows([*range(20, 60), 0, 1, 2]), folder_names=FOLDERS)   # down to known ground
    assert "another account" not in out and saved_lists.strange_since(two.memory, two.key) is None, out


def test_a_short_list_is_not_emptied_and_another_name_says_so(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    monkeypatch.setattr(list_pages, "start_sync", lambda *a, **k: False)
    _on("instagram")
    site = Two(server, memory, "instagram")
    site.all([1, 2, 3], handle="alice_example")
    _days_ago(memory, 3), site.next_day()
    site.all(OTHER)                                # no name given: it still takes nothing
    assert site.gone([1, 2, 3]) == []
    site.next_day()
    for _ in range(2):
        site.all((52, 53), handle="bob_example"), site.next_day()
        assert site.gone([1, 2, 3]) == [] and saved_lists.last(memory, "instagram")["handle"] == "alice_example"
    site.all([1, 2], handle="alice_new_name")      # his own account under a new name
    assert site.gone([1, 2, 3]) == [3] and saved_lists.last(memory, "instagram")["handle"] == "alice_new_name"


def test_another_accounts_follows_mark_nobody_gone(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    key = next(iter(follows_people.SITES))
    rows = lambda who, n: [{"url": f"https://{follows_people.SITES[key].host}/{who}{i}", "name": f"{who} {i}"} for i in range(n)]
    follows_people.record_read("alpha", key, rows("mine", 20), "2026-12-01", reached_end=True)
    for day in ("2026-12-08", "2026-12-15", "2026-12-22"):
        out = follows_people.record_read("alpha", key, rows("other", 30), day, reached_end=True)
        assert out.strange and not out.trusted and out.marked_gone == 0
    out = follows_people.record_read("alpha", key, rows("mine", 19), "2026-12-29", reached_end=True)
    assert out.trusted and not out.strange


def test_another_profiles_bookmarks_and_an_empty_file_are_no_clear_out():
    diff = lambda was, now: bookmark_seen.diff_removed({"hashes": was}, now, previous_folders=None, current_folders=None)
    mine = [f"h{i}" for i in range(10)]
    assert diff(mine, ["x1", "x2"]) is None and diff(mine, []) is None
    assert diff(mine, mine[:2]) == sorted(mine[2:]) and diff(["a", "b"], ["c"]) == ["a", "b"]

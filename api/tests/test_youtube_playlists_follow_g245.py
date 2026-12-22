"""G245 (owner 2026-12-21): a saved video's playlists are YouTube's as they are now: renamed by id, deleted, a video moved
out; an unfinished read only adds, and Watch later or another list is never a playlist. Synthetic, placeholder names."""
from __future__ import annotations

import pytest

from _reading_fixtures import porcelain, reading  # noqa: F401 — `reading` is a fixture
from test_more_lists_g245 import _entry, _episode, _page
from test_youtube_lists import _on, _record, _url
from api.services import episode_staging, id_utils, private_store, youtube_playlists


@pytest.fixture
def yt(reading):  # noqa: F811
    server, memory = reading
    _on("playlists", "watch_later")
    return server, memory


def _vid(i):
    return _url(f"vid{i:08d}")


def _rows(ids):
    return [{"url": _vid(i), "title": f"Video {i}", "channel": "alice_example"} for i in ids]


def _index(server, *names):
    return _record(server, "playlists", videos=[], playlist_names=[{"name": n, "id": i} for i, n in names])


def _show(server, name, ids, end=True):
    return _record(server, "playlists", videos=_rows(ids), playlist=name, reached_end=end)


def _lists(memory, i):
    return id_utils.page_lists(_page(memory, _vid(i)).frontmatter)


def test_playlists_renamed_deleted_and_left_are_followed(yt):
    server, memory = yt
    _record(server, "watch_later", videos=_rows([0, 9]))
    _index(server, ("PL1", "Old name"), ("PL2", "Stays"), ("PL3", "To delete"))
    _show(server, "Old name", [0, 1, 2]), _show(server, "Stays", [1, 3, 4]), _show(server, "To delete", [5])
    assert _lists(memory, 0) == ["Watch later", "Old name"] and _lists(memory, 1) == ["Old name", "Stays"]

    now = (("PL1", "New name"), ("PL2", "Stays"), ("PL4", "Fresh"))
    out = _index(server, *now)                 # a new name at once; what is missing waits for the next read
    assert "1 playlist(s) have a new name" in out and "are not on YouTube" not in out
    assert "taken out" not in _show(server, "Stays", [1, 3]) and _lists(memory, 5) == ["To delete"]
    assert "1 playlist(s) memory held are not on YouTube now" in _index(server, *now)
    assert "1 video(s) held in \u201cStays\u201d are not in it now" in _show(server, "Stays", [1, 3])
    _show(server, "Fresh", [4])
    assert {i: _lists(memory, i) for i in (0, 1, 2, 3, 4, 5, 9)} == {
        0: ["Watch later", "New name"], 1: ["New name", "Stays"], 2: ["New name"], 3: ["Stays"], 4: ["Fresh"], 5: [],
        9: ["Watch later"]}
    assert _episode(memory, _vid(2)).frontmatter["folder"] == "New name"
    assert "folder" not in _episode(memory, _vid(5)).frontmatter      # still a save, in no playlist
    assert porcelain(memory) == ""


def test_an_unfinished_read_and_an_empty_index_take_nothing_and_an_empty_playlist_is_emptied(yt):
    server, memory = yt
    _index(server, ("PL1", "One"))
    _show(server, "One", range(30))
    _show(server, "One", [0], end=False)
    _record(server, "playlists", videos=[], playlist_names=[])
    assert all(_lists(memory, i) == ["One"] for i in range(30))
    # its end after one video of thirty: a page that stopped loading, until a second read says the same
    assert "29 more video(s)" in _show(server, "One", [0])
    assert _lists(memory, 7) == ["One"]
    assert "29 video(s)" in _show(server, "One", [0])
    assert _lists(memory, 7) == [] and _lists(memory, 0) == ["One"]
    for _ in range(2):
        _record(server, "playlists", videos=[], playlist="One", reached_end=True)
    assert youtube_playlists.held_in(memory) == {}


def test_a_list_that_is_no_playlist_and_a_video_he_removed_are_never_touched(yt):
    server, memory = yt
    _index(server, ("PL1", "One"))
    _show(server, "One", [1, 2])
    path = private_store.path(memory, _entry(memory, _vid(2))["episode_id"])
    episode_staging.amend_frontmatter(path, lambda fm: fm.update(source_deleted_at="2026-12-20T00:00:00+00:00") or True)
    from api.services import media_ingestor

    page = _entry(memory, _vid(1))["media_entity_id"]
    assert media_ingestor.add_collection(memory, page, "A browser folder")
    before = path.read_bytes()
    _index(server, ("PL9", "Other")), _index(server, ("PL9", "Other"))
    assert _lists(memory, 1) == ["A browser folder"] and _lists(memory, 2) == ["One"]
    assert "removed from Cicada" in _show(server, "Other", [2])
    assert path.read_bytes() == before and _lists(memory, 2) == ["One"]

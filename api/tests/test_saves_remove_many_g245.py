"""G245 (owner 2026-12-21, "act on many"): the saves of one account or one folder leave Cicada in one step, on one confirm
of an exact number, and come back with one Undo. Nothing on the site changes. Synthetic saves only."""
from __future__ import annotations

import subprocess

import pytest

from api.services import (bank_index, bookmark_forget, history_index, markdown_parser, media_ingestor, save_folders,
                          write_admission)
from api.tests.test_saved_why import _bank, _client, _offline  # noqa: F401 — fixtures and scratch bank


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))


def _post(n: int) -> str:
    return f"https://www.instagram.com/p/CAAAAAAA{n:03d}/"


def _seed(memory, count: int, *, author=lambda n: "alice_example" if n % 2 else "bob_example", folder=None) -> list[str]:
    index, ids = media_ingestor.load_url_index(memory), []
    for n in range(count):
        res = media_ingestor.write_prepared(media_ingestor.PreparedItem(media_ingestor.RawItem(
            url=_post(n), origin="instagram-saved", folder="Saved", defer_enrich=True), media_ingestor.MediaMeta(
            title=f"Post {n}", description="", site="instagram.com", media_type="social", channel=author(n))),
            memory, index, bulk=True)
        ids.append(res.media_entity_id)
        if folder and n < folder[1]:
            save_folders.file_save(memory, res.episode_id, "instagram-saved", add=[folder[0]])
    media_ingestor.save_url_index(memory, index)
    subprocess.run(["git", "-C", str(memory), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(memory), "commit", "-qm", "seed"], check=True)
    bank_index.invalidate()
    return ids


def _remove(client, **body):
    return client.post("/sources/saves/remove", json=body)


def _total(client, **params) -> int:
    return client.get("/saved/items", params=params).json()["total"]


def _status(memory, entity_id: str) -> str:
    return markdown_parser.parse(memory / "entities" / f"{entity_id}.md").frontmatter["status"]


def _git(memory, *args) -> str:
    return subprocess.run(["git", "-C", str(memory), *args], capture_output=True, text=True, check=True).stdout


def test_one_accounts_saves_go_on_one_confirm_of_their_number_and_come_back(tmp_path, monkeypatch):
    memory = _bank(tmp_path, git=True)
    ids = _seed(memory, 6)
    client, head = _client(memory, monkeypatch), _git(memory, "rev-parse", "HEAD")
    mine = {"source": "instagram", "author": "alice_example"}
    asked = _remove(client, filter=mine)
    assert asked.json() == {"count": 3, "needsConfirm": True, "removed": []}
    assert _git(memory, "rev-parse", "HEAD") == head and _git(memory, "status", "--porcelain") == ""   # only counted
    done = _remove(client, filter=mine, expect=3).json()
    assert done["count"] == 3 and set(done["removed"]) == set(ids[1::2]) and done["needsConfirm"] is False
    assert [_status(memory, i) for i in ids] == ["active", "archived"] * 3
    assert all((memory / "entities" / f"{i}.md").is_file() for i in ids)                                # never deleted
    assert _total(client, source="instagram") == 3 and _git(memory, "status", "--porcelain") == ""
    log = _git(memory, "log", "-1", "--format=%B")
    assert "Cicada-Author: user" in log and bookmark_forget.TRIGGER in log and "alice" not in log
    assert _remove(client, filter=mine, expect=3).json() == {"count": 0, "needsConfirm": False, "removed": []}
    back = client.post("/sources/saves/restore", json={"ids": done["removed"]})
    assert back.json() == {"restored": 3} and _total(client, source="instagram") == 6
    assert "removed_at" not in markdown_parser.parse(memory / "entities" / f"{ids[1]}.md").frontmatter
    assert bookmark_forget.RESTORE_TRIGGER in _git(memory, "log", "-1", "--format=%B")


def test_a_folder_and_a_hand_picked_few(tmp_path, monkeypatch):
    memory = _bank(tmp_path, git=True)
    ids = _seed(memory, 6, folder=("Studio", 4))
    client = _client(memory, monkeypatch)
    assert _remove(client, filter={"source": "instagram", "folder": "studio"}, expect=4).json()["count"] == 4
    assert _remove(client, ids=[ids[5], ids[5], ids[0], "media-nothing-here"], expect=1).json()["removed"] == [ids[5]]
    assert _total(client, source="instagram") == 1


def test_a_number_that_moved_since_the_confirm_writes_nothing(tmp_path, monkeypatch):
    memory = _bank(tmp_path, git=True)
    ids = _seed(memory, 4)
    r = _remove(_client(memory, monkeypatch), ids=ids, expect=3)
    assert r.json() == {"count": 4, "needsConfirm": True, "removed": []}
    assert {_status(memory, i) for i in ids} == {"active"}


@pytest.mark.parametrize("body,status", [
    ({}, 422), ({"ids": ["a"], "filter": {"source": "instagram", "folder": "x"}}, 422), ({"filter": {}}, 422),
    ({"filter": {"source": "instagram"}}, 422), ({"filter": {"author": "alice_example"}}, 422),
    ({"filter": {"source": "nowhere", "folder": "x"}}, 404)])
def test_a_whole_source_or_an_unclear_request_is_refused(tmp_path, monkeypatch, body, status):
    memory = _bank(tmp_path, git=True)
    _seed(memory, 2)
    assert _remove(_client(memory, monkeypatch), **body).status_code == status


def test_while_sleep_holds_the_pages_nothing_goes(tmp_path, monkeypatch):
    memory = _bank(tmp_path, git=True)
    ids = _seed(memory, 2)
    client = _client(memory, monkeypatch)
    monkeypatch.setattr(write_admission, "holding", lambda: True)
    assert _remove(client, ids=ids, expect=2).status_code == 409
    assert client.post("/sources/saves/restore", json={"ids": ids}).status_code == 409
    assert {_status(memory, i) for i in ids} == {"active"}


def test_a_removed_save_still_on_the_sites_list_stays_removed(tmp_path, monkeypatch):
    memory = _bank(tmp_path, git=True)
    ids = _seed(memory, 3)
    client = _client(memory, monkeypatch)
    _remove(client, ids=ids[:1], expect=1)
    index = media_ingestor.load_url_index(memory)
    res = media_ingestor.write_prepared(media_ingestor.PreparedItem(media_ingestor.RawItem(
        url=_post(0), origin="instagram-saved", folder="Saved", defer_enrich=True), None), memory, index, append_list=True)
    assert res.status == "duplicate" and _status(memory, ids[0]) == "archived"


def test_restore_leaves_a_page_something_else_archived(tmp_path, monkeypatch):
    memory = _bank(tmp_path, git=True)
    ids = _seed(memory, 1)
    path = memory / "entities" / f"{ids[0]}.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, {**parsed.frontmatter, "status": "archived"}, parsed.body)
    r = _client(memory, monkeypatch).post("/sources/saves/restore", json={"ids": ids})
    assert r.json() == {"restored": 0} and _status(memory, ids[0]) == "archived"


def test_a_large_removal_is_committed_in_parts_none_left_behind(tmp_path, monkeypatch):
    memory = _bank(tmp_path, git=True)
    monkeypatch.setattr(history_index, "COMMIT_STEP", 10)
    ids = _seed(memory, 24)
    before = int(_git(memory, "rev-list", "--count", "HEAD"))
    assert _remove(_client(memory, monkeypatch), ids=ids, expect=24).json()["count"] == 24
    assert _git(memory, "status", "--porcelain") == ""
    assert int(_git(memory, "rev-list", "--count", "HEAD")) == before + 5     # 24 pages and 24 episodes, ten a commit


def test_everything_but_the_few_he_took_out(tmp_path, monkeypatch):
    memory = _bank(tmp_path, git=True)
    ids = _seed(memory, 6)
    client = _client(memory, monkeypatch)
    mine = {"source": "instagram", "author": "alice_example"}
    assert _remove(client, filter=mine, **{"except": [ids[1]]}).json()["count"] == 2
    done = _remove(client, filter=mine, expect=2, **{"except": [ids[1]]}).json()
    assert set(done["removed"]) == {ids[3], ids[5]} and _status(memory, ids[1]) == "active"

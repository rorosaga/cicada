"""Ruling 119 (4): the list's line is the page's own newest row; Finish and Reopen are the person's click. Synthetic only."""
import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api import config, main
from api.services import bank_index, handshake, markdown_parser, project_ownership, project_timeline, project_work

ALPHA = "alpha-project"


@pytest.fixture
def client(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setattr(handshake, "local_timezone", lambda: "UTC")
    config.get_settings.cache_clear()
    bank_index.invalidate()
    c = TestClient(main.app)
    assert c.post(f"/projects/{ALPHA}/accept", json={}).status_code == 200
    bank_index.invalidate()
    yield c, memory
    config.get_settings.cache_clear()


def _row(c):
    bank_index.invalidate()
    return next(r for r in c.get("/projects").json()["projects"] if r["id"] == ALPHA)


def test_the_lists_line_is_the_row_its_page_opens_with(client):
    c, memory = client
    ep = next((memory / "episodes").rglob("*.md")).stem
    assert c.post(f"/projects/{ALPHA}/conversations", json={"episode": ep}).status_code == 200
    row = _row(c)
    assert row["last"] is not None and row["last"] == c.get(f"/projects/{ALPHA}/work").json()["rows"][0]
    assert project_work.newest(memory, ["no-such-page"], tz_name="UTC") == {}


def test_finish_and_open_again_are_one_key_and_nothing_else_moves(client):
    c, memory = client
    page = memory / "entities" / f"{ALPHA}.md"
    before = markdown_parser.parse(page)
    assert _row(c)["finishedOn"] is None
    for finished, action in ((True, "updated"), (True, "unchanged"), (False, "updated")):
        r = c.patch(f"/projects/{ALPHA}", json={"finished": finished})
        assert r.status_code == 200 and r.json()["action"] == action
        assert (_row(c)["finishedOn"] is not None) is finished
        assert (c.get(f"/projects/{ALPHA}/timeline").json()["project"]["finishedOn"] is not None) is finished
    after = markdown_parser.parse(page)
    assert after.frontmatter == before.frontmatter and after.body == before.body
    assert c.patch(f"/projects/{ALPHA}", json={}).status_code == 400


def test_a_finished_project_asks_nothing_and_is_not_called_current(client):
    from datetime import date

    from api.services import followups, state_dictionary

    c, memory = client

    def asked():
        # From the files each time: whether the list is remembered or read again (its index rebuilt meanwhile) is no
        # part of the answer.
        project_timeline._LISTS.clear()
        bank_index.invalidate()
        return [row[0] for row in followups._eligible(memory, date(2026, 9, 20), "UTC")]

    def current():
        return [p["id"] for p in state_dictionary.build(memory)[0]["projects"]]

    assert ALPHA in asked() and ALPHA in current()
    c.patch(f"/projects/{ALPHA}", json={"finished": True})
    assert ALPHA not in asked() and ALPHA not in current()
    c.patch(f"/projects/{ALPHA}", json={"finished": False})
    assert ALPHA in asked() and ALPHA in current()


def test_a_hand_written_day_that_is_no_day_finishes_nothing():
    assert project_ownership.finished_on({"finished_on": "soon"}) is None
    assert project_ownership.finished_on({"finished_on": "2026-12-22"}) == "2026-12-22"

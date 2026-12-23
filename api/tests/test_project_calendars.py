"""Ruling 119 (3): a project shows the calendars the person ticked and no other; read only. Synthetic data only."""
import subprocess
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api import config, main
from api.services import (bank_index, calendar_local, episode_staging, handshake, markdown_parser, project_calendars,
                          project_ownership, project_timeline, project_work, source_collections)

ALPHA = "alpha-project"
NOW = datetime.fromisoformat("2026-09-20T12:00:00+00:00")
LAB = {"id": "cal-lab", "title": "Lab", "account": "example.com", "provider": "exchange"}
HOME = {"id": "cal-home", "title": "Home", "account": "iCloud", "provider": "icloud"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setattr(handshake, "local_timezone", lambda: "UTC")
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield TestClient(main.app), memory
    config.get_settings.cache_clear()


def _ev(eid, title, start, end=None, cal="cal-lab", all_day=False):
    return {"id": eid, "calendarId": cal, "title": title, "start": start, "end": end or start, "allDay": all_day}


def _sync(c, events, calendars=(LAB, HOME)):
    r = c.post("/sources/calendar-local/sync", json={
        "window": {"from": "2026-08-20T00:00:00+00:00", "to": "2026-11-20T00:00:00+00:00"},
        "calendars": list(calendars), "events": events})
    assert r.status_code == 200, r.text
    bank_index.invalidate()


def _tick(c, *ids):
    r = c.put(f"/projects/{ALPHA}/calendars", json={"ids": list(ids)})
    bank_index.invalidate()
    return r


def _build(memory, tz="UTC", now=NOW):
    bank_index.invalidate()
    t = project_timeline.build(memory, ALPHA, tz_name=tz, now=now)
    return t.calendars, t.events


def test_only_a_ticked_calendar_s_events_show_and_they_are_not_work(client):
    c, memory = client
    _sync(c, [_ev("E1", "Lab slot for alpha project", "2026-09-28T15:00:00+00:00", "2026-09-28T16:00:00+00:00"),
              _ev("E2", "Alpha project dinner", "2026-09-29T19:00:00+00:00", cal="cal-home"),
              _ev("E3", "Lab slot, past", "2026-09-10T15:00:00+00:00")])
    assert _build(memory) == ([], []), "a title that names the project ticks nothing"
    before = project_work.build(memory, ALPHA, tz_name="UTC", now=NOW)
    assert _tick(c, "cal-lab").json()["action"] == "updated"
    calendars, events = _build(memory)
    assert [(k.id, k.title, k.account, k.missing) for k in calendars] == [("cal-lab", "Lab", "example.com", False)]
    assert [(e.title, e.day, e.end_day, e.at, e.calendar) for e in events] == [
        ("Lab slot for alpha project", "2026-09-28", "2026-09-28", "2026-09-28T15:00:00+00:00", "cal-lab")]
    after = project_work.build(memory, ALPHA, tz_name="UTC", now=NOW)
    assert (after.total, after.days, after.rows) == (before.total, before.days, before.rows)


def test_a_tick_is_the_persons_whole_list_one_commit_and_undone_by_the_list_before(client):
    c, memory = client
    _sync(c, [_ev("E1", "Slot", "2026-09-28T15:00:00+00:00"), _ev("E2", "Dinner", "2026-09-29T19:00:00+00:00", cal="cal-home")])
    page = memory / "entities" / f"{ALPHA}.md"
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, parsed.frontmatter, parsed.body)   # the fixture as Cicada itself writes a page
    before = page.read_bytes()
    _tick(c, "cal-lab")
    entry, = markdown_parser.parse(page).frontmatter["calendars"]
    assert {k: entry[k] for k in ("id", "title", "account", "provider", "by")} == {**LAB, "by": "user"}
    assert _tick(c, "cal-lab").json()["action"] == "unchanged"
    log = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=memory, capture_output=True, text=True, check=True).stdout
    assert log.strip() == f"Project calendars {ALPHA}"
    _tick(c, "cal-home", "cal-lab")
    assert [k["id"] for k in markdown_parser.parse(page).frontmatter["calendars"]] == ["cal-home", "cal-lab"]
    _tick(c)
    assert page.read_bytes() == before
    refused = _tick(c, "cal-unknown")
    assert refused.status_code in (400, 422) and page.read_bytes() == before


def test_the_picker_lists_what_the_last_sync_read_with_the_ticked_marked(client):
    c, _ = client
    url = f"/projects/{ALPHA}/calendars"
    assert c.get(url).json() == {"project": ALPHA, "synced": False, "calendars": []}
    _sync(c, [_ev("E1", "Slot", "2026-09-28T15:00:00+00:00"), _ev("E2", "Dinner", "2026-09-29T19:00:00+00:00", cal="cal-home")])
    _tick(c, "cal-lab")
    body = c.get(url).json()
    assert body["synced"] and [(k["title"], k["ticked"]) for k in body["calendars"]] == [("Lab", True), ("Home", False)]


def test_a_calendar_whose_id_changed_is_followed_by_its_name_and_account_only_when_one_matches(client):
    c, memory = client
    slot = ("E1", "Slot", "2026-09-28T15:00:00+00:00")
    _sync(c, [_ev(*slot)])
    _tick(c, "cal-lab")
    token = project_calendars.token(memory)
    renewed = {**LAB, "id": "cal-lab-2"}
    _sync(c, [_ev(*slot, cal="cal-lab-2")], calendars=(renewed, HOME))
    calendars, events = _build(memory)
    assert not calendars[0].missing and [(e.title, e.calendar) for e in events] == [("Slot", "cal-lab")]
    assert [k["id"] for k in c.get(f"/projects/{ALPHA}/calendars").json()["calendars"] if k["ticked"]] == ["cal-lab-2"]
    assert _tick(c, "cal-lab-2").json()["action"] == "updated", "the next tick keeps the new id"
    twin = {**LAB, "id": "cal-lab-3"}
    _sync(c, [_ev(*slot, cal="cal-lab-3"), _ev("E9", "Other", "2026-09-28T16:00:00+00:00", cal="cal-lab-4")],
          calendars=(twin, {**LAB, "id": "cal-lab-4"}))
    calendars, events = _build(memory)
    assert calendars[0].missing and events == [], "two of that name: the page asks him again"
    assert project_calendars.token(memory) != token, "the open page hears of it"


def test_a_removed_calendar_is_missing_and_its_events_go_though_none_was_deleted(client):
    c, memory = client
    _sync(c, [_ev("E1", "Slot", "2026-09-28T15:00:00+00:00")])
    _tick(c, "cal-lab")
    _sync(c, [_ev("E2", "Dinner", "2026-09-29T19:00:00+00:00", cal="cal-home")], calendars=(HOME,))
    calendars, events = _build(memory)
    assert calendars[0].missing and events == []
    lab = next(k for k in c.get(f"/projects/{ALPHA}/calendars").json()["calendars"] if k["title"] == "Lab")
    assert lab["ticked"] and lab["missing"]
    assert _tick(c).json()["action"] == "updated" and _build(memory) == ([], [])


def test_a_deleted_event_goes_and_a_repeating_one_shares_a_series(client):
    c, memory = client
    weekly = [_ev(f"W|2026-{d}T15:00:00+00:00", "Standup", f"2026-{d}T15:00:00+00:00") for d in ("09-21", "09-28", "10-05")]
    _sync(c, [*weekly, _ev("E1", "Slot", "2026-09-28T09:00:00+00:00")])
    _tick(c, "cal-lab")
    _, events = _build(memory)
    assert [(e.title, e.day) for e in events] == [("Standup", "2026-09-21"), ("Slot", "2026-09-28"),
                                                  ("Standup", "2026-09-28"), ("Standup", "2026-10-05")]
    assert {e.series for e in events if e.title == "Standup"} == {"W"} and events[1].series is None
    _sync(c, weekly)
    assert {e.title for e in _build(memory)[1]} == {"Standup"}


@pytest.mark.parametrize("tz, timed, party", [("Pacific/Pago_Pago", "2026-09-27", "2026-09-28"),
                                              ("Pacific/Auckland", "2026-09-28", "2026-09-29"), ("UTC", "2026-09-28", "2026-09-29")])
def test_a_timed_event_is_on_the_persons_day_and_an_all_day_one_on_its_own(client, tz, timed, party):
    c, memory = client
    _sync(c, [_ev("E1", "Slot", "2026-09-28T05:00:00+00:00", "2026-09-28T06:00:00+00:00"),
              _ev("E2", "Lab closed", "2026-10-01T00:00:00-04:00", "2026-10-02T23:59:59-04:00", all_day=True),
              _ev("E3", "Holiday", "2026-10-05T00:00:00-04:00", "2026-10-06T00:00:00-04:00", all_day=True),
              _ev("E4", "Party", "2026-09-28T20:00:00+00:00", "2026-09-29T00:00:00+00:00")])
    _tick(c, "cal-lab")
    rows = {e.title: (e.day, e.end_day, e.at is None) for e in _build(memory, tz)[1]}
    assert rows["Slot"] == (timed, timed, False)
    assert rows["Lab closed"] == ("2026-10-01", "2026-10-02", True)
    assert rows["Holiday"] == ("2026-10-05", "2026-10-05", True), "midnight the next morning is still that one day"
    if tz == "UTC":
        assert rows["Party"] == ("2026-09-28", "2026-09-28", False), "a party that ends at midnight is one day"


def test_a_google_calendar_read_through_both_doors_still_shows(client):
    """Google's reader holds the event once and the Mac's copy is a tombstone (`calendar_twins`): the tick still finds it."""
    c, memory = client
    lab = {**LAB, "account": "Google", "provider": "google"}
    _sync(c, [_ev("U1", "Slot", "2026-09-28T15:00:00+00:00")], calendars=(lab, HOME))
    _tick(c, "cal-lab")
    body, _ = calendar_local.body_for({"title": "Slot", "start": "2026-09-28T15:00:00+00:00"}, {"title": "Lab", "account": "Google"})
    other, _ = calendar_local.body_for({"title": "Private", "start": "2026-09-28T15:00:00+00:00"}, {"title": "Family", "account": "Google"})
    episode_staging.stage([
        episode_staging.EpisodeDraft(title=t, source_id=f"google-calendar:g:{t}", source_updated_at=None, timestamp=None,
                                     source="google-calendar", origin="google-calendar", body=b, writer="calendar",
                                     extra={"event_start": "2026-09-28T15:00:00+00:00", "calendar_id": "g", "ical_uid": t})
        for t, b in (("Slot", body), ("Private", other))], memory / "episodes",
        deleted_source_ids=["calendar-local:U1"], bank=memory.name)
    assert [(e.title, e.calendar) for e in _build(memory)[1]] == [("Slot", "cal-lab")]


def test_a_merge_keeps_both_pages_calendars_and_a_hand_edit_never_breaks_the_page():
    winner, loser = {"calendars": [LAB]}, {"calendars": [{**LAB, "title": "Old"}, HOME]}
    project_ownership.carry_on_merge(winner, loser)
    assert winner["calendars"] == [LAB, HOME]
    assert project_calendars.ticked({"calendars": "Lab"}) == [] == project_calendars.ticked({"calendars": ["x", {"title": "y"}]})


def test_a_calendar_that_comes_back_is_no_longer_gone(tmp_path):
    memory = _bank(tmp_path)
    from api.services import sync_state

    def sync(*rows):
        sync_state.record_sync(memory, "calendar-local", count=1, extra={source_collections.KEY: source_collections.after_sync(
            memory, "calendar-local", list(rows), {r["id"] for r in rows})})
        return {k: bool(r.get("gone")) for k, r in source_collections.known(memory, "calendar-local").items()}
    assert sync(LAB, HOME) == {"cal-lab": False, "cal-home": False}
    assert sync(HOME) == {"cal-lab": True, "cal-home": False}
    assert sync(HOME, LAB) == {"cal-lab": False, "cal-home": False}

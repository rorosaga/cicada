"""G272 slice e: long-term reminders. A thing with its own time (a deadline, a renewal, an event) and alerts some time
before it ("a month and a week before"), monthly and yearly cycles that keep their day, read with no model from the
person's words, set by an assistant with `before=`, and listed for the phone with every lead alert ahead.

Synthetic only: every phrasing below is made up (real values redacted)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api import config, main
from api.routers import reminders as reminders_router
from api.services import bank_index, handshake, mcp_tools, reminder_hook, reminder_rule, reminders

TZ = "Europe/Madrid"
NOW = datetime(2026, 12, 17, 10, 0, tzinfo=ZoneInfo(TZ))   # a Thursday morning
DAY = 1440


@pytest.fixture(autouse=True)
def _pinned_clock(monkeypatch):
    monkeypatch.setattr(reminders, "_now", lambda now=None: (now or NOW).astimezone(UTC))
    monkeypatch.setattr(reminders_router, "_now", lambda: NOW.astimezone(UTC))


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(handshake, "local_timezone", lambda: TZ)
    bank_index.invalidate()
    return memory


def _local(value) -> datetime:
    return reminders.parse_when(value).astimezone(ZoneInfo(TZ))


def _planned(text: str) -> reminders.Reminder:
    ask = reminder_rule.find(text)[0]
    what, quote, due, sched = reminder_hook.plan(ask, NOW, TZ)
    it = reminders.Reminder(id="R1", what=what, quote=quote, due=reminders._iso(due) if due else None, tz=TZ)
    if sched is not None:
        sched.apply(it)
        reminders._settle_due(it, NOW, keep=False)
    return it


# --- the rule ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, leads", [
    ("remind me a month before my library card expires on 3 March 2027", [30 * DAY]),
    ("remind me a week and a day before the exam on 20 January", [7 * DAY, DAY]),
    ("remind me a month before and a week before the deadline on 1 March", [30 * DAY, 7 * DAY]),
    ("remind me an hour or two before the session at 6pm tomorrow", [120]),
    ("remind me the day before the flight on Friday and on the day itself", [DAY, 0]),
    ("remind me 30 minutes before the call", [30]),
    ("remind me two weeks in advance of the conference on 10 February", [14 * DAY]),
    ("remind me tomorrow at 3 to send the form", []),
    ("remind me before December 20th to book the train", []),
])
def test_the_rule_reads_lead_times(text, leads):
    assert reminder_rule.leads(text) == leads


@pytest.mark.parametrize("text, repeat, day", [
    ("remind me every year on 3 March to renew the insurance", "yearly", None),
    ("remind me annually to renew the domain", "yearly", None),
    ("remind me on the 1st of every month to pay rent", "monthly", 1),
    ("remind me every month on the 15th to check the statement", "monthly", 15),
    ("remind me monthly to back up the photos", "monthly", None),
    ("remind me every 2 weeks to water the cactus", "every", None),
])
def test_the_rule_reads_monthly_and_yearly(text, repeat, day):
    rep = reminder_rule.repeats(text)
    assert rep is not None and rep.repeat == repeat and rep.day_of_month == day


def test_a_year_said_is_the_year_kept():
    at = reminder_rule.resolve("on 3 March 2028", NOW, TZ)
    assert (at.year, at.month, at.day) == (2028, 3, 3)
    assert reminder_rule.resolve("on 3 March", NOW, TZ).year == 2027


# --- what the hook files ----------------------------------------------------------------------------------------------


def test_a_deadline_with_a_lead_alerts_before_it_and_says_both():
    it = _planned("remind me a month before my library card expires on 3 March 2027")
    assert it.what == "my library card expires"
    assert _local(it.on).date().isoformat() == "2027-03-03"
    assert _local(it.due) == _local(it.on) - timedelta(days=30)
    words = reminder_hook.schedule_words(it, TZ)
    assert "a month before Wed, Mar 3rd, 2027" in words


def test_before_a_date_with_a_lead_counts_from_that_date_not_the_day_before():
    it = _planned("remind me a week before 20 January to renew the card")
    assert _local(it.on).date().isoformat() == "2027-01-20"
    assert _local(it.due).date().isoformat() == "2027-01-13"


def test_a_yearly_renewal_and_a_monthly_rent_are_set():
    renew = _planned("remind me every year on 3 March to renew the insurance")
    assert renew.repeat == "yearly" and renew.what == "renew the insurance"
    assert _local(renew.due).date().isoformat() == "2027-03-03"
    rent = _planned("remind me on the 1st of every month to pay rent")
    assert rent.repeat == "monthly" and _local(rent.due).date().isoformat() == "2027-01-01"


def test_a_lead_with_no_time_said_waits_and_is_asked_about():
    assert _planned("remind me 30 minutes before the call").due is None


# --- the store's cycles -----------------------------------------------------------------------------------------------


def _yearly(bank):
    on = datetime(2027, 3, 3, 15, 0, tzinfo=ZoneInfo(TZ))
    return reminders.add(bank, what="renew the insurance", quote="remind me every year", due=on, tz=TZ,
                         made_by="claude-code", now=NOW,
                         schedule=reminders.Schedule(repeat="yearly", on=on, leads=[30 * DAY, 7 * DAY]))["item"], on


def test_lead_alerts_come_in_turn_and_the_phone_gets_them_all_ahead(bank):
    item, on = _yearly(bank)
    first, second = on - timedelta(days=30), on - timedelta(days=7)
    assert _local(item.due) == first
    assert [_local(t) for t in reminders.upcoming(item, NOW)][:3] == [first, second, on.replace(year=2028) - timedelta(days=30)]
    # The month-ahead one passed unmarked: the week-ahead one is next, not next year's.
    assert _local(reminders.next_alert(item, first + timedelta(days=1))) == second
    # Both passed and the day itself too: next year's month-ahead one.
    assert _local(reminders.next_alert(item, on + timedelta(days=1))) == on.replace(year=2028) - timedelta(days=30)


def test_done_early_settles_this_year_and_a_snooze_stands(bank):
    item, on = _yearly(bank)
    renewed = on - timedelta(days=20)
    it = reminders.close(bank, item.id, outcome="done", by="user", now=renewed)["item"]
    assert it.state == "open" and _local(it.due) == on.replace(year=2028) - timedelta(days=30)
    later = NOW + timedelta(hours=1)
    it = reminders.move(bank, item.id, due=later, by="user", now=NOW)["item"]
    assert reminders.next_alert(it, NOW) == reminders._iso(later)


def test_a_one_time_deadline_closes_on_done_and_stays_overdue_unmarked(bank):
    on = datetime(2027, 1, 20, 15, 0, tzinfo=ZoneInfo(TZ))
    item = reminders.add(bank, what="the exam", quote="remind me a week and a day before the exam", due=on, tz=TZ,
                         made_by="claude-code", now=NOW,
                         schedule=reminders.Schedule(on=on, leads=[7 * DAY, DAY]))["item"]
    assert reminders.next_alert(item, on + timedelta(days=2)) == item.due           # overdue at its last state
    assert reminders.close(bank, item.id, outcome="done", by="user", now=NOW)["item"].state == "done"


def test_a_monthly_31st_is_each_months_last_day_without_drifting(bank):
    on = datetime(2027, 1, 31, 9, 0, tzinfo=ZoneInfo(TZ))
    item = reminders.add(bank, what="pay rent", quote="remind me on the 31st of every month", due=on, tz=TZ,
                         made_by="claude-code", now=NOW, schedule=reminders.Schedule(repeat="monthly"))["item"]
    days = [_local(reminders._cycle(item, k)) for k in range(4)]
    assert [(d.month, d.day, d.hour) for d in days] == [(1, 31, 9), (2, 28, 9), (3, 31, 9), (4, 30, 9)]


# --- an assistant, and the phone's list --------------------------------------------------------------------------------


def _ctx(bank):
    return mcp_tools.ToolContext(memory_path=lambda: bank, session_id="ses_test", harness="claude-code")


def test_an_assistant_sets_a_renewal_with_before_and_moves_its_day(bank):
    reply = mcp_tools.remind(_ctx(bank), what="renew the domain", when="2027-06-10T10:00", repeat="yearly",
                             before="1 month, 1 week", quote="remind me before my domain renewal on 10 June")
    assert "a month and a week before Thu, Jun 10th, 2027" in reply
    (item,) = reminders.list_items(bank)
    assert item.lead_minutes == [30 * DAY, 7 * DAY] and _local(item.due).date().isoformat() == "2027-05-11"
    mcp_tools.remind(_ctx(bank), move=item.id, when="2027-06-20T10:00")
    it = reminders.get_item(bank, item.id)
    assert _local(it.on).day == 20 and _local(it.due).date().isoformat() == "2027-05-21"
    bad = mcp_tools.remind(_ctx(bank), what="x", when="2027-06-10T10:00", before="soonish", quote="remind me")
    assert bad.code == "invalid_arguments"


def test_the_phone_list_carries_the_things_own_time_and_its_leads(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setattr(handshake, "local_timezone", lambda: TZ)
    config.get_settings.cache_clear()
    bank_index.invalidate()
    try:
        _yearly(memory)
        row = TestClient(main.app).get("/reminders").json()["reminders"][0]
        assert row["alerts"] is True and row["leadMinutes"] == [30 * DAY, 7 * DAY]
        assert _local(row["on"]).date().isoformat() == "2027-03-03" and len(row["upcoming"]) >= 2
    finally:
        config.get_settings.cache_clear()

"""A phone reads an answer's days in words (2026-12-22); a quote, code, a link or an id keeps the day as written."""
from datetime import date, datetime

import pytest

from api.services import day_words

TODAY = date(2026, 12, 22)


@pytest.mark.parametrize("written,read", [
    ("Noted 2026-12-19, due (2027-01-02).", "Noted December 19th, due (January 2nd, 2027)."),
    ("It ran from 2026-11-07 to 2026-11-09.", "It ran from November 7th to November 9th."),
    ("Open 2025-12-28\u20132026-01-03.", "Open December 28th, 2025\u2013January 3rd."),
    ("El brazo está montado desde el 2026-11-07 y se movió el 2027-03-01.",
     "El brazo está montado desde el 7 de noviembre y se movió el 1 de marzo de 2027."),
])
def test_a_day_in_prose_is_said_in_words(written, read):
    assert day_words.in_words(written, today=TODAY) == read


@pytest.mark.parametrize("kept", [
    "The plan says \u201cassembled by 2026-11-09\u201d.", 'He wrote "due 2026-11-09" there.',
    "Dijo \u00ablisto el 2026-11-09\u00bb.", "> ship on 2026-11-09", "```\nran = 2026-11-07\n```",
    "The file is `notes 2026-11-07.md`.", "Open plan-2026-11-07.md or 2026-11-07.md.",
    "See https://example.com/2026-11-07 for it.", "[here](x/2026-11-07)", "[[Review 2026-11-07]]",
    "It is ep_2026-11-07_001.", "It ran at 2026-11-07T10:00.", "There is no 2026-02-30.",
])
def test_a_day_that_is_not_prose_stays_as_written(kept):
    assert day_words.in_words(kept, today=TODAY) == kept


def test_every_day_of_a_month_has_its_ending():
    said = [day_words.say(date(2026, 5, n), today=TODAY) for n in range(1, 32)]
    odd = {1: "st", 2: "nd", 3: "rd", 21: "st", 22: "nd", 23: "rd", 31: "st"}
    assert said == [f"May {n}{odd.get(n, 'th')}" for n in range(1, 32)]


def test_a_short_day_and_its_weekday():
    day = date(2026, 9, 17)
    assert day_words.say(day, today=TODAY, short=True) == "Sep 17th"
    assert day_words.say(day, today=TODAY, short=True, weekday=True) == "Thu, Sep 17th"
    assert day_words.say(day, today=date(2027, 1, 1), short=True, weekday=True) == "Thu, Sep 17th, 2026"


def test_a_terminal_reads_an_instant_as_its_day_and_time():
    now = datetime(2026, 12, 22, 12, 0)
    said = day_words.for_terminal("2026-12-21T09:05  sleep  3 new\n2026-05-17T09:05:10  decay", now=now)
    assert said == "yesterday 09:05  sleep  3 new\nMay 17th 09:05  decay"
    assert day_words.for_terminal("Updated 2025-05-17.", now=now) == "Updated May 17th, 2025."
    kept = "Run `cicada timeline --since 2026-05-17`; see ep_2026-05-17_001."
    assert day_words.for_terminal(kept, now=now) == kept

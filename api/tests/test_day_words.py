"""A phone reads an answer's days in words (2026-12-22); a quote, code, a link or an id keeps the day as written."""
from datetime import date, datetime

import pytest

from api.services import day_words

TODAY = date(2026, 12, 22)


@pytest.mark.parametrize("written,read", [
    ("Noted 2026-12-19, due (2027-01-02).", "Noted 19 December, due (2 January 2027)."),
    ("It ran from 2026-11-07 to 2026-11-09.", "It ran from 7 November to 9 November."),
    ("Open 2025-12-28\u20132026-01-03.", "Open 28 December 2025\u20133 January."),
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


@pytest.mark.parametrize("locale,first", [
    ("en-US,en;q=0.9", True), ("en_US.UTF-8", True), ("en_GB.UTF-8", False), ("es-VE", False), ("C.UTF-8", False),
    ("en", False), (None, False),
])
def test_the_region_sets_the_order(locale, first):
    assert day_words.month_first(locale) is first


def test_an_american_reader_gets_the_month_first():
    assert day_words.in_words("From 2026-05-17 to 2027-05-17.", today=TODAY, us=True) == "From May 17 to May 17, 2027."


def test_a_terminal_reads_an_instant_as_its_day_and_time():
    now = datetime(2026, 12, 22, 12, 0)
    us, gb = {"LANG": "en_US.UTF-8"}, {"LANG": "en_GB.UTF-8"}
    said = day_words.for_terminal("2026-12-21T09:05  sleep  3 new\n2026-05-17T09:05:10  decay", now=now, environ=us)
    assert said == "yesterday 09:05  sleep  3 new\nMay 17 09:05  decay"
    assert day_words.for_terminal("Updated 2025-05-17.", now=now, environ=gb) == "Updated 17 May 2025."
    kept = "Run `cicada timeline --since 2026-05-17`; see ep_2026-05-17_001."
    assert day_words.for_terminal(kept, now=now, environ=gb) == kept

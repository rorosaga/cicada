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


@pytest.mark.parametrize("written,read", [
    ("The first grasp slipped on Dec 10, and it waits.", "The first grasp slipped on December 10th, and it waits."),
    ("Assembled by Nov 9 (noted Dec. 20): done.", "Assembled by November 9th (noted December 20th): done."),
    ("Due Jan 4, 2027 and Feb 1, 2027. Set Dec 9, 2026.", "Due January 4th, 2027 and February 1st, 2027. Set December 9th."),
    ("Dec 10: slipped. December 22 and 2026-12-23 too.", "December 10th: slipped. December 22nd and December 23rd too."),
    ("Born Feb 29, moved Sept 3.", "Born February 29th, moved September 3rd."),
    ("Opens 14 March 2027. Ran 3 May 2026 to 5 Sept 2026.", "Opens March 14th, 2027. Ran May 3rd to September 5th."),
])
def test_an_answer_says_every_day_one_way(written, read):
    """Orchestrator 2026-12-22: "Dec 10" in an answer reads "December 10th"."""
    assert day_words.in_answer(written, today=TODAY) == read
    assert day_words.in_answer(read, today=TODAY) == read, "a day already in words is left alone"


@pytest.mark.parametrize("kept", [
    "You said \u201cdone by Dec 10\u201d.", 'He wrote "due Dec 10" there.', "> ship on Dec 10", "Run `log Dec 10`.",
    "See https://example.com/Dec 10a for it.", "[[Review Dec 10]]", "In Dec 2026 it moved.", "From Dec 9\u201312 it ran.",
    "It ran Dec 10-12.", "At Dec 10:30 it ran.", "Feb 30 is no day.", "They may 10 times.", "Dec 10th was fine.",
    "14 to 16 March 2027", "14\u201316 March 2027", "14 March 2027\u201316 March 2027", "10 March photos", "31 February 2027",
    'The note says "14 March 2027".', "Plan 14 March 2027.pdf", "Se abre el 14 March 2027 para el equipo.",
    "El brazo de la mesa se movi\u00f3 y el plan es del Nov 9.",
])
def test_what_is_not_a_short_day_of_the_answers_stays(kept):
    assert day_words.in_answer(kept, today=TODAY) == kept


def test_a_page_or_conversation_keeps_its_own_name_in_an_answer():
    said = day_words.in_answer("Dec 10 bench notes say it slipped on Dec 10.", keeping=["Dec 10 bench notes", "Alpha"], today=TODAY)
    assert said == "Dec 10 bench notes say it slipped on December 10th."
    assert day_words.in_words("Dec 10 bench notes", today=TODAY) == "Dec 10 bench notes", "a title is never re-spelled"

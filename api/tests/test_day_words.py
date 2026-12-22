"""A phone reads an answer's days in words (2026-12-22); a quote, code, a link or an id keeps the day as written."""
from datetime import date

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

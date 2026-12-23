"""Days in words, for a person reading them: "May 17th" in every region, "17 de mayo" in Spanish, with the year only when
it is not this one (owner 2026-12-22: "something normal like May 17th, 2026 rather than 2026-xx-xx").

The backend's one place for it. Only a door a person reads calls it: the phone's Ask (``phone_memory``), a terminal
(``cli._emit``, never a pipe or ``--json``), a reminder's lines and the sentence an agent is told to ask (``nudge_card``). What a tool
returns, what is stored and what a script parses keep ``YYYY-MM-DD``. The Mac does the same as it draws
(``DayWords.swift``, the same spans left alone), and so does the browser app (``api/web/days.js``).

Only days in prose change. A quote, code, a link, a page link, a file name or an id keeps the day as written.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime

_KEPT = (r"```[\s\S]*?```|`[^`\n]*`|https?://\S+|\]\([^)\n]*\)|\[\[[^\]\n]*\]\]"
         r'|"[^"\n]*"|\u201c[^\u201d\n]*\u201d|\u00ab[^\u00bb\n]*\u00bb|^[ \t]*>.*')
_DAY = r"(?<![\w/.:=#-])([0-9]{4})-([0-9]{2})-([0-9]{2})(?![\w/=-]|[.:]\w)"
_DAYS = re.compile(f"{_KEPT}|{_DAY}", re.MULTILINE)
#: A stored instant standing alone: ``2026-12-19T14:02``, with seconds, a fraction and an offset or not.
_STAMP = (r"(?<![\w/.:=#-])([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?"
          r"(?:Z|[+-][0-9]{2}:?[0-9]{2})?)(?![\w/=-]|[.:]\w)")
_STAMPS = re.compile(f"{_KEPT}|{_STAMP}", re.MULTILINE)

_EN_MONTHS = ("January February March April May June July August September October November December").split()
_ES_MONTHS = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre").split()
#: Words one of the two languages has and the other doesn't.
_ES = frozenset("el los las del una está fue y pero según que se con para su".split())
_EN = frozenset("the and of is was to it with for that on in are".split())


def ending(day: int) -> str:
    """"st", "nd", "rd" or "th", as English says a day of the month: 1st, 2nd, 3rd, 4th, 11th to 13th."""
    return "th" if day in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def _spanish(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", text.lower())
    return sum(w in _ES for w in words) > sum(w in _EN for w in words)


def say(day: date, *, today: date | None = None, spanish: bool = False, short: bool = False, weekday: bool = False,
        tight: bool = False) -> str:
    """One day in words: "September 17th", "Sep 17th" (``short``), "Thu, Sep 17th" (``weekday`` too), with the year when it
    is not this year. ``tight`` is for a row that pays for each letter: "Sep 17"."""
    year = "" if day.year == (today or date.today()).year else str(day.year)
    if spanish:
        return f"{day.day} de {_ES_MONTHS[day.month - 1]}" + (f" de {year}" if year else "")
    month = _EN_MONTHS[day.month - 1][:3 if short or tight else None]
    return (f"{day:%a}, " if weekday else "") + f"{month} {day.day}{'' if tight else ending(day.day)}" + (f", {year}" if year else "")


def in_words(text: str, *, today: date | None = None) -> str:
    """``text`` with its days in words. English, or Spanish for a Spanish text."""
    if "-" not in text:
        return text
    spanish = _spanish(text)

    def words(match: re.Match) -> str:
        if match.group(1) is None:
            return match.group(0)
        try:
            day = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return match.group(0)
        return say(day, today=today, spanish=spanish)

    return _DAYS.sub(words, text)


#: "Dec 10", "Dec. 10, 2026", "December 10" as a model writes them. Not a month and year, a range, a time or "Dec 10th".
_MONTH = "|".join(f"{m}|{m[:3]}" + ("|Sept" if m == "September" else "") for m in _EN_MONTHS)
_AFTER = r"(?![\w/=]|-\w|:[0-9]|[ \u00a0]?[\u2013\u2014-][ \u00a0]?[0-9]|\.[0-9])"
_SHORT = rf"(?<![\w/.:=#-])({_MONTH})\.?[ \u00a0]([0-9]{{1,2}})(?:, ([0-9]{{4}}))?{_AFTER}"
#: "14 March 2027", as the note a model copied it from had it. Only with its year: "10 March photos" is no day.
_DAY_FIRST = rf"(?<![\w/.:=#\u2013\u2014-])([0-9]{{1,2}})[ \u00a0]({_MONTH})\.?[ \u00a0]([0-9]{{4}})(?!\.\w){_AFTER}"
#: "14 to 16 March 2027": the first half has no month of its own, so both stay.
_RANGE = (r"(?<![\w/.:=#-])[0-9]{1,2}[ \u00a0]?(?:[\u2013\u2014,&/-]|to\b|and\b|or\b)[ \u00a0]?[0-9]{1,2}[ \u00a0]"
          rf"(?:{_MONTH})\b")


def in_answer(text: str, *, keeping: Iterable[str] = (), today: date | None = None) -> str:
    """An answer a model wrote, with every day in it said one way: :func:`in_words`, and "Dec 10" reads "December 10th" as
    "2026-12-10" already did, "14 March 2027" too. ``keeping``: names in it (a page, a conversation) whose own "Dec 10" is not ours to spell.
    Only for the model's own words: a title or a text of the person's goes through :func:`in_words`. A Spanish text keeps
    its short days, since English months are not its words."""
    text = in_words(text, today=today)
    if _spanish(text):
        return text
    names = sorted({n for n in keeping if n and re.search(f"{_SHORT}|{_DAY_FIRST}", n)}, key=len, reverse=True)
    find = re.compile("|".join([_KEPT, *map(re.escape, names), _RANGE, _SHORT, _DAY_FIRST]), re.MULTILINE)

    def words(match: re.Match) -> str:
        name, number, year = match.group(1) or match.group(5), match.group(2) or match.group(4), match.group(3) or match.group(6)
        if name is None:
            return match.group(0)
        month = next(i for i, m in enumerate(_EN_MONTHS, 1) if m.startswith(name[:3]))
        try:   # a leap year with no year said: "Feb 29" is a day
            day = date(int(year or 2028), month, int(number))
        except ValueError:
            return match.group(0)
        return say(day, today=today if year else day)

    return find.sub(words, text)


def for_terminal(text: str, *, now: datetime | None = None) -> str:
    """A command's text as a person reads it on this computer: days in words, and a stored instant as its day and time on
    this computer's clock ("today 14:02", "May 17th 14:02")."""
    now = (now or datetime.now()).astimezone()

    def moment(match: re.Match) -> str:
        if match.group(1) is None:
            return match.group(0)
        try:
            at = datetime.fromisoformat(match.group(1).replace("Z", "+00:00")).astimezone()
        except ValueError:
            return match.group(0)
        away = (at.date() - now.date()).days
        day = {0: "today", 1: "tomorrow", -1: "yesterday"}.get(away) or say(at.date(), today=now.date())
        return f"{day} {at:%H:%M}"

    return in_words(_STAMPS.sub(moment, text), today=now.date())

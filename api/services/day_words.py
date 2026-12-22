"""Days in words, for a person reading them: "May 17", "17 May", with the year only when it is not this one (owner
2026-12-22: "something normal like May 17th, 2026 rather than 2026-xx-xx").

The backend's one place for it. Only a door a person reads calls it: the phone's Ask (``phone_memory``), a terminal
(``cli._emit``, never a pipe or ``--json``) and the sentence an agent is told to ask (``nudge_card``). What a tool
returns, what is stored and what a script parses keep ``YYYY-MM-DD``. The Mac does the same as it draws
(``DayWords.swift``, the same spans left alone).

Only days in prose change. A quote, code, a link, a page link, a file name or an id keeps the day as written.
"""
from __future__ import annotations

import os
import re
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

#: The regions that write the month first in English (CLDR: every other one writes "17 May").
_MONTH_FIRST = frozenset("AS BI CA GU MH MP PH PR UM US VI".split())


def month_first(locale: str | None) -> bool:
    """Whether a locale ("en_US.UTF-8", "en-US,en;q=0.9") puts the month before the day. Unknown is day first."""
    first = (locale or "").split(",")[0].split(";")[0].split(".")[0].split("@")[0].replace("_", "-")
    return first.split("-")[-1].upper() in _MONTH_FIRST if "-" in first else False


def _spanish(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", text.lower())
    return sum(w in _ES for w in words) > sum(w in _EN for w in words)


def say(day: date, *, today: date | None = None, us: bool = False, spanish: bool = False) -> str:
    """One day in words: "17 May", or "May 17" (``us``), with the year when it is not this year."""
    year = "" if day.year == (today or date.today()).year else str(day.year)
    if spanish:
        return f"{day.day} de {_ES_MONTHS[day.month - 1]}" + (f" de {year}" if year else "")
    month = _EN_MONTHS[day.month - 1]
    return f"{month} {day.day}" + (f", {year}" if year else "") if us else f"{day.day} {month}" + (f" {year}" if year else "")


def in_words(text: str, *, today: date | None = None, us: bool = False) -> str:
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
        return say(day, today=today, us=us, spanish=spanish)

    return _DAYS.sub(words, text)


def for_terminal(text: str, *, now: datetime | None = None, environ=None) -> str:
    """A command's text as a person reads it on this computer: days in words, and a stored instant as its day and time on
    this computer's clock ("today 14:02", "17 May 14:02"). The order is the shell locale's."""
    environ = os.environ if environ is None else environ
    now = (now or datetime.now()).astimezone()
    us = month_first(environ.get("LC_ALL") or environ.get("LC_TIME") or environ.get("LANG"))

    def moment(match: re.Match) -> str:
        if match.group(1) is None:
            return match.group(0)
        try:
            at = datetime.fromisoformat(match.group(1).replace("Z", "+00:00")).astimezone()
        except ValueError:
            return match.group(0)
        away = (at.date() - now.date()).days
        day = {0: "today", 1: "tomorrow", -1: "yesterday"}.get(away) or say(at.date(), today=now.date(), us=us)
        return f"{day} {at:%H:%M}"

    return in_words(_STAMPS.sub(moment, text), today=now.date(), us=us)

"""An answer's days in words, for a person reading it on a phone: the model writes 2026-11-07 and they read
"7 November". The Mac does the same as it draws (``AskDays.swift``, the same spans left alone). What an agent reads
keeps the exact day: only the phone's door calls this.

Only whole days in prose change. A quote, code, a link, a page link, a file name or an id keeps the day as written.
"""
from __future__ import annotations

import re
from datetime import date

_DAYS = re.compile(
    r"```[\s\S]*?```|`[^`\n]*`|https?://\S+|\]\([^)\n]*\)|\[\[[^\]\n]*\]\]"
    r'|"[^"\n]*"|\u201c[^\u201d\n]*\u201d|\u00ab[^\u00bb\n]*\u00bb|^[ \t]*>.*'
    r"|(?<![\w/.:=#-])([0-9]{4})-([0-9]{2})-([0-9]{2})(?![\w/=-]|[.:]\w)",
    re.MULTILINE)

_EN_MONTHS = ("January February March April May June July August September October November December").split()
_ES_MONTHS = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre").split()
#: Words one of the two languages has and the other doesn't.
_ES = frozenset("el los las del una está fue y pero según que se con para su".split())
_EN = frozenset("the and of is was to it with for that on in are".split())


def _spanish(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", text.lower())
    return sum(w in _ES for w in words) > sum(w in _EN for w in words)


def in_words(text: str, *, today: date | None = None) -> str:
    """``text`` with its days in words, the year only when it is not this year. English, or Spanish for a Spanish text."""
    year_now = (today or date.today()).year
    spanish = _spanish(text)

    def words(match: re.Match) -> str:
        if match.group(1) is None:
            return match.group(0)
        try:
            day = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return match.group(0)
        if spanish:
            said = f"{day.day} de {_ES_MONTHS[day.month - 1]}"
            return said if day.year == year_now else f"{said} de {day.year}"
        said = f"{day.day} {_EN_MONTHS[day.month - 1]}"
        return said if day.year == year_now else f"{said} {day.year}"

    return _DAYS.sub(words, text)

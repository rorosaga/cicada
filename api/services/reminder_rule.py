"""The "remind me" rule (G272): find the person's own ask in a message they typed, and the time it names, with no model.

Two jobs, both plain string work so the prompt hook stays inside its budget (R-H5) and no model runs at capture:

* :func:`find` reads the text of one message and returns each ask it holds, future sense only: "remind me to ...",
  "remind me tomorrow at 3", "ping me in an hour", "set a reminder for Friday". It skips the recall sense ("remind me
  how this works", "remind me of the thesis ideas" with no time), the noun ("write a friendly reminder to the team"),
  someone else ("remind us", "remind him"), a refusal ("don't remind me"), and text the person did not type in this
  message: fenced code, quoted lines (``>``) and the wrapper of a paste.
* :func:`resolve` turns the time phrase into an aware datetime in the person's zone: exact for clock times, "in N
  minutes/hours/days/weeks", weekdays and dates; a documented default for the loose ones (:data:`DAY_PARTS`, "later
  today", "this weekend", "end of <month>", "before <date>"). No phrase is ``None``: the reminder waits in the list
  with no time and never alerts.

The rule reads words, never meaning, so its misses are measured (``api/tests/test_reminder_rule.py`` on a synthetic
set; the person's own asks only privately, as numbers).
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

#: The hour a phrase with a day and no time gets ("Friday", "tomorrow", "end of December"): the afternoon.
DEFAULT_HOUR = 15
#: Loose parts of a day, each one hour.
DAY_PARTS = {"morning": 9, "noon": 12, "midday": 12, "lunch": 13, "afternoon": 15, "evening": 19, "tonight": 21,
             "night": 21}
#: "later" / "later today": this many hours on, and never past the evening; past it, tomorrow at the default hour.
LATER_HOURS = 3
LATEST_LATER = 21
#: "end of <month>": this many days before its last day (the 28th of a 31-day month).
END_OF_MONTH_BACK = 3
MAX_ASK_CHARS = 400

_WEEKDAYS = {name: i for i, names in enumerate((
    ("monday", "mon"), ("tuesday", "tue", "tues"), ("wednesday", "wed"), ("thursday", "thu", "thur", "thurs"),
    ("friday", "fri"), ("saturday", "sat"), ("sunday", "sun"))) for name in names}
_MONTHS = {name: i + 1 for i, names in enumerate((
    ("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"),
    ("july", "jul"), ("august", "aug"), ("september", "sep", "sept"), ("october", "oct"), ("november", "nov"),
    ("december", "dec"))) for name in names}
_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
            "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
            "thirty": 30, "forty": 40, "forty-five": 45, "fortyfive": 45, "a couple of": 2, "a couple": 2,
            "couple of": 2, "a few": 3, "few": 3}
_UNITS = {"min": 60, "mins": 60, "minute": 60, "minutes": 60, "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600,
          "hours": 3600, "day": 86400, "days": 86400, "week": 604800, "weeks": 604800}

# --------------------------------------------------------------------------- #
# finding the ask
# --------------------------------------------------------------------------- #

_NUM = r"(?:\d{1,3}|a couple of|a couple|couple of|a few|few|an?|one|two|three|four|five|six|seven|eight|nine|ten|" \
       r"eleven|twelve|fifteen|twenty|thirty|forty-?five|forty)"
#: The trigger: the person asking to be brought something back later. Group `verb` is what was said.
_TRIGGER = re.compile(
    r"(?P<verb>\bremind\s+me\b|\bping\s+me\b|\bnudge\s+me\b|\bpush\s+me\b|\bbuzz\s+me\b"
    r"|\b(?:set|put|add|make|create|schedule)\s+(?:me\s+)?(?:up\s+)?an?\s+(?:quick\s+)?reminder\b"
    r"|\breminder\s+(?:for|at|on|in|tomorrow|tonight)\b"
    r"|\brecu[eé]rdame\b|\bav[ií]same\b)", re.I)
#: Before the trigger in its sentence: a refusal or a report, never an ask.
_NOT_BEFORE = re.compile(
    r"\b(?:don'?t|do\s+not|never|no\s+need\s+to|stop|didn'?t|did\s+not|without|won'?t)\s+(?:\w+\s+)?$", re.I)
#: Right after "remind me": the recall sense (a question about what is already known).
_RECALL_AFTER = re.compile(
    r"^\s*(?:again\s+)?(?:how|what|why|who|whom|whose|where|which|whether|if)\b", re.I)
#: "remind me of / about X" is the recall sense unless a time rides with it.
_OF_AFTER = re.compile(r"^\s*(?:of|about)\b", re.I)
_FILLER = re.compile(r"^\W*(?:(?:ok(?:ay)?|hey|pls|please|also|and|so|oh|quick)\W+)*$", re.I)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_FENCE = re.compile(r"```.*?(?:```|$)", re.S)
_PASTE_TAGS = re.compile(r"<(?P<tag>[a-z_-]+)(?:\s[^>]*)?>.*?</(?P=tag)>", re.S | re.I)


@dataclass(frozen=True)
class Ask:
    """One ask in a message: the sentence it sits in (the person's own words, the span), what to bring back, the
    phrase that named the time (empty when none did) and where the sentence sits in the text it was read from."""

    sentence: str
    what: str
    when_phrase: str
    start: int
    end: int
    #: The sentence just before it in the same typed part, as written through the ask ("I take it every 8 hours for
    #: 7 days. Can you remind me every time?"): where a schedule said a moment earlier is read from.
    lead_in: str = ""


def _typed_spans(text: str) -> list[tuple[int, int]]:
    """The parts of ``text`` the person typed in this message: everything but fenced code, quoted lines and a tagged
    paste. Positions are kept so a span points into the original text."""
    blocked = [(m.start(), m.end()) for m in _FENCE.finditer(text)]
    blocked += [(m.start(), m.end()) for m in _PASTE_TAGS.finditer(text)]
    pos = 0
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith(">"):
            blocked.append((pos, pos + len(line)))
        pos += len(line)
    blocked.sort()
    spans, cursor = [], 0
    for s, e in blocked:
        if s > cursor:
            spans.append((cursor, s))
        cursor = max(cursor, e)
    if cursor < len(text):
        spans.append((cursor, len(text)))
    return spans


def _sentences(text: str, lo: int, hi: int):
    """Sentences of ``text[lo:hi]`` with their positions."""
    start = lo
    for m in _SENTENCE_END.finditer(text, lo, hi):
        if m.start() > start:
            yield start, m.start()
        start = m.end()
    if start < hi:
        yield start, hi


def has_trigger(text: str) -> bool:
    """The cheap first test: does the text name an ask's words at all? (Most messages don't.)"""
    return bool(_TRIGGER.search(text or ""))


def find(text: str) -> list[Ask]:
    """Every ask in a message, in order. Empty when there is none, and always for text the person did not type."""
    out: list[Ask] = []
    text = text or ""
    if not text.strip():
        return out
    for lo, hi in _typed_spans(text):
        prev: int | None = None
        for s, e in _sentences(text, lo, hi):
            here, prev = prev, s
            sentence = text[s:e]
            stripped = sentence.strip()
            if not stripped or len(stripped) > MAX_ASK_CHARS:
                continue
            ask = _ask_in(stripped)
            if ask is None:
                continue
            lead = len(sentence) - len(sentence.lstrip())
            lead_in = text[here:s + lead + len(stripped)].strip() if here is not None else ""
            out.append(Ask(sentence=stripped, what=ask[0], when_phrase=ask[1], start=s + lead,
                           end=s + lead + len(stripped), lead_in=lead_in[:MAX_ASK_CHARS * 2]))
    return out


def _ask_in(sentence: str) -> tuple[str, str] | None:
    m = _TRIGGER.search(sentence)
    if m is None:
        return None
    before, after = sentence[:m.start()], sentence[m.end():]
    if _NOT_BEFORE.search(before):
        return None
    if m.group("verb").lower().startswith("reminder") and not _FILLER.match(before):
        return None   # the noun is an ask only as the sentence's head ("Reminder for 5pm: ..."), never "the reminder at 3"
    phrase = time_phrase(after) or time_phrase(before)
    verb = m.group("verb").lower()
    if verb.startswith("remind"):
        if _RECALL_AFTER.match(after) and not phrase:
            return None
        if _OF_AFTER.match(after) and not phrase:
            return None
    asked = re.search(r"\b(?:pls|please|plz)\b", sentence, re.I)
    if verb.startswith("push") and not phrase and not asked and not re.match(r"^\s*to\b", after, re.I):
        return None   # "push me the branch" is not an ask
    if verb.startswith(("ping", "nudge", "buzz")) and not phrase and not asked and \
            re.match(r"^\s*(?:the|a|an|your|this|that|it)\b", after, re.I):
        return None
    return _what(after, phrase) or sentence.strip(" .!?"), phrase


def _what(after: str, phrase: str) -> str:
    """What to bring back: the words after the trigger, less the time phrase and the joining words."""
    words = after
    if phrase:
        words = words.replace(phrase, " ", 1)
    words = re.sub(r"^\s*(?:,|please|again|also|to|that|about|of|for|me)\b\s*", "", words.strip(), flags=re.I)
    words = re.sub(r"^\s*(?:to|that|about|of|for)\b\s*", "", words, flags=re.I)
    words = re.sub(r"\s+", " ", words).strip(" ,.;:!?")
    words = re.sub(r"\s+(?:to|at|on|in|by|for|please)$", "", words, flags=re.I)
    return words[:200]


# --------------------------------------------------------------------------- #
# the time phrase
# --------------------------------------------------------------------------- #

_CLOCK = r"(?:\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)|\d{1,2}:\d{2}|noon|midnight)"
_DAY_WORD = r"(?:tomorrow\s+(?:morning|afternoon|evening|night)|today|tomorrow|tmrw|tmr|tonight|later\s+today|later" \
            r"|this\s+(?:morning|afternoon|evening|weekend)|(?:on\s+)?(?:the\s+)?weekend" \
            r"|ma[ñn]ana(?:\s+por\s+la\s+(?:ma[ñn]ana|tarde|noche))?|esta\s+(?:tarde|noche)" \
            r"|next\s+week|end\s+of\s+(?:the\s+)?(?:week|month|day)|in\s+the\s+(?:morning|afternoon|evening))"
_WEEKDAY = r"(?:(?:this|next|on)\s+)?(?:" + "|".join(sorted(_WEEKDAYS, key=len, reverse=True)) + r")\b" \
           r"(?:\s+(?:morning|afternoon|evening|night))?"
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_YEAR = r"(?:,?\s+20\d\d\b)?"
_DATE = rf"(?:(?:on\s+)?(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)?\s+(?:(?:and|&|,)\s+\d{{1,2}}(?:st|nd|rd|th)?\s+)?(?:of\s+)?(?:{_MONTH})\b{_YEAR}|(?:on\s+)?(?:{_MONTH})\s+" \
        rf"\d{{1,2}}(?:st|nd|rd|th)?\b{_YEAR}|end\s+of\s+(?:{_MONTH})\b)"
_RELATIVE = rf"(?:in\s+(?:half\s+an\s+hour|{_NUM}\s*(?:min(?:ute)?s?|h(?:ou)?rs?|hours?|h|days?|weeks?)\b))"
_PHRASE = re.compile(
    rf"(?:\b(?:before|by)\s+)?(?:{_RELATIVE}|{_DATE}|{_WEEKDAY}|{_DAY_WORD})(?:\s*,?\s*(?:at\s+|around\s+|@\s*)?{_CLOCK})?"
    rf"|(?:\b(?:at|around|@)\s*){_CLOCK}(?:\s+(?:on\s+)?(?:{_WEEKDAY}|{_DAY_WORD}|{_DATE}))?"
    rf"|\b(?:at|around)\s+\d{{1,2}}\b(?:\s+(?:{_WEEKDAY}|{_DAY_WORD}|{_DATE}))?",
    re.I)


def time_phrase(text: str) -> str:
    """The first time phrase in ``text``, as written, or ``""``."""
    m = _PHRASE.search(text or "")
    return m.group(0).strip() if m else ""


def _clock(text: str) -> time | None:
    t = text.lower().replace(".", "")
    if re.search(r"\bnoon\b", t):
        return time(12, 0)
    if re.search(r"\bmidnight\b", t):
        return time(0, 0)
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", t)
    if m:
        hour, minute = int(m.group(1)) % 12, int(m.group(2) or 0)
        hour += 12 if m.group(3) == "pm" else 0
        return time(hour, minute) if hour < 24 and minute < 60 else None
    m = re.search(r"(\d{1,2}):(\d{2})", t)
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return time(int(m.group(1)), int(m.group(2)))
    m = re.search(r"\b(?:at|around)\s+(\d{1,2})\b", t)
    if m and 1 <= int(m.group(1)) <= 12:
        hour = int(m.group(1))
        # "at 3" with no am/pm: the afternoon for 1-7, the morning for 8-11, noon for 12.
        return time(hour + 12 if hour <= 7 else hour, 0)
    if m and 13 <= int(m.group(1)) <= 23:
        return time(int(m.group(1)), 0)
    return None


def _number(raw: str) -> int | None:
    raw = raw.strip().lower()
    if raw.isdigit():
        return int(raw)
    return _NUMBERS.get(raw) or _NUMBERS.get(raw.replace("-", ""))


def _month_day(text: str, today: date) -> date | None:
    t = text.lower()
    m = re.search(rf"end\s+of\s+({_MONTH})\b", t)
    if m:
        month = _MONTHS[m.group(1)]
        year = today.year + (1 if month < today.month else 0)
        last = calendar.monthrange(year, month)[1]
        return date(year, month, last - END_OF_MONTH_BACK)
    m = re.search(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:(?:and|&|,)\s+\d{{1,2}}(?:st|nd|rd|th)?\s+)?(?:of\s+)?({_MONTH})\b", t) or \
        re.search(rf"({_MONTH})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", t)
    if not m:
        return None
    a, b = m.group(1), m.group(2)
    day, month = (int(a), _MONTHS[b]) if a.isdigit() else (int(b), _MONTHS[a])
    said = re.match(r"\s*,?\s+(20\d\d)\b", t[m.end():])
    years = (int(said.group(1)),) if said else (today.year, today.year + 1)
    for year in years:
        try:
            d = date(year, month, day)
        except ValueError:
            return None
        if d >= today:
            return d
    return None


def resolve(phrase: str, now: datetime, tz: str | None = None) -> datetime | None:
    """The instant a phrase names, in the person's zone; ``None`` when it names none. ``now`` is aware."""
    phrase = (phrase or "").strip()
    if not phrase:
        return None
    zone = ZoneInfo(tz) if tz else now.tzinfo
    now = now.astimezone(zone)
    t = phrase.lower()
    before = bool(re.match(r"^(?:before|by)\b", t))
    clock = _clock(t)

    def at(d: date, hour_time: time | None) -> datetime:
        return datetime.combine(d, hour_time or time(DEFAULT_HOUR, 0), tzinfo=zone)

    m = re.search(r"in\s+half\s+an\s+hour", t)
    if m:
        return now + timedelta(minutes=30)
    m = re.search(rf"in\s+({_NUM})\s*(min(?:ute)?s?|h(?:ou)?rs?|hours?|h|days?|weeks?)\b", t)
    if m:
        n = _number(m.group(1)) or 1
        unit = m.group(2)
        seconds = _UNITS.get(unit) or (3600 if unit.startswith("h") else 60)
        out = now + timedelta(seconds=n * seconds)
        # Days and weeks land on a day: its clock time when one was said, else the default hour.
        return at(out.date(), clock) if seconds >= 86400 else out.replace(microsecond=0)
    if "later" in t and "today" in t or t.strip() == "later":
        out = now + timedelta(hours=LATER_HOURS)
        if out.date() != now.date() or out.hour >= LATEST_LATER + 1:
            return at(now.date() + timedelta(days=1), None)
        return out.replace(second=0, microsecond=0)
    day: date | None = None
    part: str | None = next((p for p in DAY_PARTS if re.search(rf"\b{p}\b", t)), None)
    t = re.sub(r"\bma[ñn]ana\s+por\s+la\s+", "tomorrow ", t)
    t = re.sub(r"\bma[ñn]ana\b", "tomorrow", t).replace("esta tarde", "this afternoon").replace("esta noche", "tonight")
    t = t.replace("tarde", "afternoon").replace("noche", "night")
    part = part or next((p for p in DAY_PARTS if re.search(rf"\b{p}\b", t)), None)
    if re.search(r"\b(?:tomorrow|tmrw|tmr)\b", t):
        day = now.date() + timedelta(days=1)
    elif re.search(r"\b(?:today|tonight|this\s+(?:morning|afternoon|evening))\b", t):
        day = now.date()
    elif re.search(r"\bweekend\b", t):
        ahead = (5 - now.weekday()) % 7
        day = now.date() + timedelta(days=ahead)
        part = part or "morning"
    elif re.search(r"\bnext\s+week\b", t):
        day = now.date() + timedelta(days=7 - now.weekday())
        part = part or "morning"
    elif re.search(r"\bend\s+of\s+(?:the\s+)?week\b", t):
        day = now.date() + timedelta(days=(4 - now.weekday()) % 7)
    elif re.search(r"\bend\s+of\s+(?:the\s+)?month\b", t):
        last = calendar.monthrange(now.year, now.month)[1]
        day = date(now.year, now.month, max(now.day, last - END_OF_MONTH_BACK))
    elif re.search(r"\bend\s+of\s+(?:the\s+)?day\b", t):
        day, part = now.date(), part or "evening"
    elif (md := _month_day(t, now.date())) is not None:
        day = md
    else:
        wd = next((n for n in sorted(_WEEKDAYS, key=len, reverse=True) if re.search(rf"\b{n}\b", t)), None)
        if wd is not None:
            ahead = (_WEEKDAYS[wd] - now.weekday()) % 7
            if ahead == 0 and not re.search(r"\b(?:today|this)\b", t):
                ahead = 7
            day = now.date() + timedelta(days=ahead)
    if before and day is not None:
        day = day - timedelta(days=1)
    hour_time = clock or (time(DAY_PARTS[part], 0) if part else None)
    if day is None:
        if hour_time is None:
            return None
        out = at(now.date(), hour_time)
        # A bare clock time already past today is tomorrow's.
        return out if out > now else out + timedelta(days=1)
    return at(day, hour_time)


# --------------------------------------------------------------------------- #
# the schedule: how often, and until when (no model)
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Repeats:
    """How an ask repeats, read from its words: ``repeat`` (daily | weekly | every), ``every_minutes`` for an interval,
    ``lasts`` ("for 7 days") or ``until_phrase`` ("until Friday") for its end, ``ends_on_done`` for "until I tell you
    I've done it", and ``clock`` for a habit's hour ("every 7pm", "every evening")."""
    repeat: str
    every_minutes: int | None = None
    lasts: timedelta | None = None
    until_phrase: str = ""
    ends_on_done: bool = False
    clock: time | None = None
    weekday: int | None = None
    day_of_month: int | None = None


_UNIT = r"(min(?:ute)?s?|h(?:ou)?rs?|hours?|h|days?|weeks?)"
_EVERY_N = re.compile(rf"\bevery\s+({_NUM})?\s*{_UNIT}\b", re.I)
_TIMES_A_DAY = re.compile(r"\b(once|twice|two|three|four|five|six|\d)\s*(?:times\s+)?(?:a|per|each)\s+day\b", re.I)
_DAILY = re.compile(r"\b(?:every\s*day|everyday|daily|each\s+day|every\s+(?:morning|afternoon|evening|night)|"
                    r"each\s+(?:morning|afternoon|evening|night)|nightly|todos\s+los\s+d[ií]as|cada\s+d[ií]a)\b", re.I)
_EVERY_CLOCK = re.compile(rf"\bevery\s+(?:day\s+)?(?:at\s+)?({_CLOCK})", re.I)
_WEEKLY = re.compile(r"\b(?:weekly|every\s+week|each\s+week)\b", re.I)
_EVERY_WEEKDAY = re.compile(r"\b(?:every|each)\s+(" + "|".join(sorted(_WEEKDAYS, key=len, reverse=True)) + r")\b", re.I)
_MONTHLY_DAY = re.compile(r"\b(?:on\s+)?the\s+(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(?:every|each)\s+month\b|"
                          r"\b(?:every|each)\s+month\s+on\s+the\s+(\d{1,2})(?:st|nd|rd|th)?\b|"
                          r"\b(?:every|each)\s+(\d{1,2})(?:st|nd|rd|th)\b(?!\s+(?:of\s+)?(?:" + _MONTH + r"))", re.I)
_MONTHLY = re.compile(r"\b(?:monthly|every\s+month|each\s+month|once\s+a\s+month)\b", re.I)
_YEARLY = re.compile(r"\b(?:yearly|annually|every\s+year|each\s+year|once\s+a\s+year|every\s+12\s+months|"
                     rf"(?:every|each)\s+(?=(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTH})|(?:{_MONTH})\s+\d)))", re.I)
_LASTS = re.compile(rf"\bfor\s+(?:the\s+next\s+)?({_NUM})\s*(days?|weeks?)\b", re.I)
_UNTIL_DONE = re.compile(
    r"\buntil\s+(?:i\s+(?:tell|say|confirm|let)|i'?ve\s+done|i\s+have\s+done|i\s+do\s+it|it'?s\s+done|i'?m\s+done|"
    r"i\s+(?:finish|did)|done)|\bkeep\s+(?:reminding|pinging|nudging)\s+me\b|\bif\s+i\s+don'?t\s+confirm\b", re.I)
_UNTIL = re.compile(rf"\b(?:until|till|through|thru)\s+((?:{_DATE}|{_WEEKDAY}|tomorrow|end\s+of\s+(?:the\s+)?(?:week|month)))",
                    re.I)
#: The schedule words, struck from what to bring back.
SCHEDULE_WORDS = re.compile(
    rf"(?:{_EVERY_N.pattern}|{_TIMES_A_DAY.pattern}|{_EVERY_CLOCK.pattern}|{_EVERY_WEEKDAY.pattern}|{_DAILY.pattern}"
    rf"|{_WEEKLY.pattern}|{_MONTHLY_DAY.pattern}|{_MONTHLY.pattern}|\b(?:yearly|annually|every\s+year|each\s+year|once\s+a\s+year)\b"
    rf"|{_LASTS.pattern}|{_UNTIL_DONE.pattern}.*$|{_UNTIL.pattern}|\bevery\s+time\b)", re.I)


def repeats(text: str) -> Repeats | None:
    """How the words in ``text`` repeat, or ``None`` for a one-time ask. Plain string work, like :func:`find`."""
    t = text or ""
    lasts = until_phrase = None
    if m := _LASTS.search(t):
        n = _number(m.group(1)) or 1
        lasts = timedelta(days=n * (7 if m.group(2).lower().startswith("week") else 1))
    if m := _UNTIL.search(t):
        until_phrase = m.group(1)
    ends_on_done = bool(_UNTIL_DONE.search(t))
    kw = {"lasts": lasts, "until_phrase": until_phrase or "", "ends_on_done": ends_on_done}
    if _YEARLY.search(t):
        return Repeats("yearly", clock=_clock(t), **kw)
    if m := _MONTHLY_DAY.search(t):
        day = int(next(g for g in m.groups() if g))
        return Repeats("monthly", clock=_clock(t), day_of_month=day if 1 <= day <= 31 else None, **kw)
    if _MONTHLY.search(t):
        return Repeats("monthly", clock=_clock(t), **kw)
    if m := _EVERY_N.search(t):
        n = _number(m.group(1) or "1") or 1
        minutes = n * (_UNITS.get(m.group(2).lower()) or 3600) // 60
        if minutes == 24 * 60:
            return Repeats("daily", clock=_clock(t), **kw)
        if minutes == 7 * 24 * 60:
            return Repeats("weekly", clock=_clock(t), **kw)
        return Repeats("every", every_minutes=minutes, **kw)
    if m := _TIMES_A_DAY.search(t):
        n = {"once": 1, "twice": 2}.get(m.group(1).lower()) or _number(m.group(1)) or 1
        return Repeats("daily", **kw) if n == 1 else Repeats("every", every_minutes=24 * 60 // n, **kw)
    if m := _EVERY_WEEKDAY.search(t):
        return Repeats("weekly", weekday=_WEEKDAYS[m.group(1).lower()], clock=_clock(t), **kw)
    if _WEEKLY.search(t):
        return Repeats("weekly", clock=_clock(t), **kw)
    if m := _EVERY_CLOCK.search(t):
        return Repeats("daily", clock=_clock("at " + m.group(1) if m.group(1).isdigit() else m.group(1)), **kw)
    if m := _DAILY.search(t):
        part = next((p for p in DAY_PARTS if re.search(rf"\b{p}\b", m.group(0), re.I)), None)
        clock = _clock(t) or (time(DAY_PARTS[part], 0) if part else None)
        return Repeats("daily", clock=clock, **kw)
    if ends_on_done:
        return Repeats("daily", **kw)   # "keep reminding me until I've done it": once a day until then
    return None


# --------------------------------------------------------------------------- #
# lead times: "a month before", "a week and a day before", "the day before", "an hour or two before"
# --------------------------------------------------------------------------- #

_LEAD_UNITS = {"min": 1, "minute": 1, "h": 60, "hr": 60, "hour": 60, "day": 1440, "week": 10080, "month": 43200}
_LEAD_UNIT = r"(min(?:ute)?s?|h(?:ou)?rs?|hours?|days?|weeks?|months?)"
_LEAD_ONE = re.compile(rf"\b({_NUM})\s*{_LEAD_UNIT}\b", re.I)
_LEAD_AFTER = r"\s+(?:before|ahead(?:\s+of)?|in\s+advance|prior|earlier)\b"
_LEAD_LIST = re.compile(rf"((?:\b{_NUM}\s*{_LEAD_UNIT}\s*(?:,|and|&)\s*)*\b{_NUM}\s*{_LEAD_UNIT}){_LEAD_AFTER}", re.I)
_LEAD_OR = re.compile(rf"\b({_NUM})\s*{_LEAD_UNIT}\s+or\s+({_NUM})(?:\s*{_LEAD_UNIT})?{_LEAD_AFTER}", re.I)
_LEAD_THE = re.compile(r"\b(?:on\s+)?the\s+(day|night|week|month)\s+before\b", re.I)
_ON_THE_DAY = re.compile(r"\b(?:(?:and|also|then)\s+(?:again\s+)?)?on\s+the\s+day(?:\s+itself)?\b(?!\s+before)|"
                         r"\band\s+the\s+day\s+of\b", re.I)


def _unit_minutes(unit: str) -> int:
    u = unit.lower().rstrip("s")
    return _LEAD_UNITS.get(u) or _LEAD_UNITS.get(u[:3]) or (60 if u.startswith("h") else 1440)


def leads(text: str) -> list[int]:
    """How long before the thing itself to bring it back, in minutes, largest first; ``[]`` when none is said. "and on
    the day" adds the moment itself (0). "an hour or two" is the earlier of the two (two hours)."""
    t = text or ""
    out: set[int] = set()
    for m in _LEAD_OR.finditer(t):
        a, b = _number(m.group(1)) or 1, _number(m.group(3)) or 1
        unit = m.group(4) or m.group(2)
        out.add(max(a * _unit_minutes(m.group(2)), b * _unit_minutes(unit)))
    if not out:
        for m in _LEAD_LIST.finditer(t):
            for q in _LEAD_ONE.finditer(m.group(1)):
                out.add((_number(q.group(1)) or 1) * _unit_minutes(q.group(2)))
    for m in _LEAD_THE.finditer(t):
        out.add({"day": 1440, "night": 1440, "week": 10080, "month": 43200}[m.group(1).lower()])
    if out and _ON_THE_DAY.search(t):
        out.add(0)
    return sorted((n for n in out if n <= 366 * 1440), reverse=True)[:4]


#: Lead words, struck from what to bring back ("a month before the visa expires" -> "the visa expires").
LEAD_WORDS = re.compile(rf"{_LEAD_OR.pattern}|{_LEAD_LIST.pattern}|{_LEAD_THE.pattern}|{_ON_THE_DAY.pattern}", re.I)


def first_due(rep: Repeats, now: datetime) -> datetime | None:
    """The first occurrence when the words name no time of their own: an interval starts one interval from now (the
    ask is made at the first dose); a habit at its hour, today if still ahead; otherwise ``None`` (no time said)."""
    if rep.repeat == "every" and rep.every_minutes:
        return (now + timedelta(minutes=rep.every_minutes)).replace(second=0, microsecond=0)
    if rep.repeat == "monthly":
        # The day said ("the 1st of every month"), this month if still ahead; else a month from now.
        hour = rep.clock or time(DEFAULT_HOUR, 0)
        day = rep.day_of_month or now.day
        for months in (0, 1, 2):
            y, m = divmod(now.month - 1 + months, 12)
            year, month = now.year + y, m + 1
            out = datetime.combine(date(year, month, min(day, calendar.monthrange(year, month)[1])), hour,
                                   tzinfo=now.tzinfo)
            if out > now and (rep.day_of_month or months):
                return out
        return None
    if rep.repeat == "yearly":
        return None   # a yearly thing with no day said: ask when
    if rep.clock is None:
        return None
    out = datetime.combine(now.date(), rep.clock, tzinfo=now.tzinfo)
    if rep.weekday is not None:
        out += timedelta(days=(rep.weekday - now.weekday()) % 7)
    while out <= now:
        out += timedelta(days=7 if rep.repeat == "weekly" else 1)
    return out


def end_of(rep: Repeats, start: datetime, now: datetime, tz: str | None = None) -> datetime | None:
    """The schedule's last moment: ``lasts`` from now (the course began with this ask), or the end of the ``until``
    day, inclusive."""
    if rep.lasts is not None:
        return now + rep.lasts
    if rep.until_phrase:
        day = resolve(rep.until_phrase, now, tz)
        if day is not None:
            return day.replace(hour=23, minute=59, second=0, microsecond=0)
    return None

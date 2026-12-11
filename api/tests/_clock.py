"""One pinned wall clock for tests that mix fixture dates with "today" (2026-12-06: dev's full CI went red right after
UTC midnight, because those tests read `date.today()` at import and again at run time, or set fixed fixture dates beside
the live clock).

A test file that says "today" in any form opts in with `pytestmark = pytest.mark.usefixtures("pinned_clock")` and takes
its day from `PINNED_DAY` / `PINNED_NOW` here, never from the wall clock. While pinned, `date.today()`, `datetime.now()`,
`datetime.utcnow()` and `time.time()` all start at `PINNED_NOW` and then tick with real time, so a wait loop still ends
and the pin cannot cross a midnight inside a test (it sits at noon). `CICADA_TEST_NOW=<iso instant>` pins every test in
the run to that instant instead (the way to prove a file does not care what the day is: set it to just before and after a
midnight); a file's own pin wins over it.

Stdlib only. `datetime.date` and `datetime.datetime` are replaced by stand-ins (`_Proxy`) whose `now`/`today`/`utcnow`
read the pinned clock; every value they build or return is a real `date`/`datetime`, and `isinstance` against them holds. The replacement is made in the `datetime` module and in every loaded module that holds one of the two names,
and undone at teardown (including modules first imported while it was on).
"""
from __future__ import annotations

import datetime as _dt
import sys
import time as _time

PINNED_NOW = _dt.datetime(2026, 12, 5, 12, 0, 0, tzinfo=_dt.timezone.utc)
PINNED_DAY = PINNED_NOW.date()

_REAL_DATE = _dt.date
_REAL_DATETIME = _dt.datetime
_REAL_TIME = _time.time


class _Clock:
    """The pinned instant plus the real time elapsed since the pin was set."""

    def __init__(self, start: _dt.datetime):
        if start.tzinfo is None:
            start = start.replace(tzinfo=_dt.timezone.utc)
        self.start = start
        self._real0 = _REAL_TIME()

    def instant(self) -> _dt.datetime:
        return self.start + _dt.timedelta(seconds=_REAL_TIME() - self._real0)

    def time(self) -> float:
        return self.instant().timestamp()


class _Proxy:
    """Stands in for `datetime.date` / `datetime.datetime` while the pin is on. Not a class, on purpose: a class would
    need a metaclass for `isinstance(real_value, datetime)` to keep working, and a library that subclasses `date`
    with a metaclass of its own (pydantic.v1.types, imported lazily) would then fail on a metaclass conflict. As an
    object, `isinstance`/`issubclass` still answer for the real class, a subclass statement gets the real class
    (`__mro_entries__`), a call builds a real value, and anything else reads through to the real class."""

    def __init__(self, real, **overrides):
        self.__dict__["_real"] = real
        self.__dict__["_overrides"] = overrides

    def __instancecheck__(self, obj):
        return isinstance(obj, self._real)

    def __subclasscheck__(self, sub):
        return issubclass(sub, self._real)

    def __mro_entries__(self, bases):
        return (self._real,)

    def __call__(self, *a, **k):
        return self._real(*a, **k)

    def __getattr__(self, name):
        try:
            return self._overrides[name]
        except KeyError:
            return getattr(self._real, name)

    def __or__(self, other):  # `datetime | None` in an annotation evaluated while pinned
        return self._real | other

    def __ror__(self, other):
        return other | self._real

    def __eq__(self, other):
        return other is self or other is self._real

    def __hash__(self):
        return hash(self._real)

    def __repr__(self):
        return f"<pinned {self._real.__name__}>"


def _fakes(clock: _Clock):
    def today():
        return clock.instant().astimezone(_dt.timezone.utc).replace(tzinfo=None).date()

    def now(tz=None):
        instant = clock.instant()
        return instant.astimezone(tz) if tz is not None else instant.astimezone(_dt.timezone.utc).replace(tzinfo=None)

    fake_date = _Proxy(_REAL_DATE, today=today)
    fake_datetime = _Proxy(_REAL_DATETIME, now=now, utcnow=lambda: now(), today=lambda: now())
    return fake_date, fake_datetime


def install(monkeypatch, now: _dt.datetime | str = PINNED_NOW):
    """Pin the clock to `now` for the rest of the test; `monkeypatch` undoes it. Naive "local" time is UTC while pinned,
    so a run is the same on a laptop in any zone and on CI. Returns the clock."""
    if isinstance(now, str):
        now = _REAL_DATETIME.fromisoformat(now)
    clock = _Clock(now)
    fake_date, fake_datetime = _fakes(clock)
    swaps = {_REAL_DATE: fake_date, _REAL_DATETIME: fake_datetime}
    monkeypatch.setattr(_dt, "date", fake_date)
    monkeypatch.setattr(_dt, "datetime", fake_datetime)
    for name, module in list(sys.modules.items()):
        if module is None or module is _dt or getattr(module, "__file__", None) == __file__:
            continue
        try:
            # A copy first: a background thread may still be importing this module, and adds names to it as it goes.
            held = [(k, v) for k, v in list(vars(module).items()) if v is _REAL_DATE or v is _REAL_DATETIME]
        except TypeError:
            continue
        for key, value in held:
            monkeypatch.setattr(module, key, swaps[value], raising=False)
    monkeypatch.setattr(_time, "time", clock.time)
    return clock


def release_strays() -> None:
    """Teardown companion of `install`: a module first imported while the pin was on (`from datetime import datetime`
    inside a function, or a lazy import) captured the fake. Put the real classes back wherever a fake is still held."""
    for module in list(sys.modules.values()):
        if module is None or module is _dt or getattr(module, "__file__", None) == __file__:
            continue
        try:
            items = list(vars(module).items())
        except TypeError:
            continue
        for key, value in items:
            if isinstance(value, _Proxy):
                setattr(module, key, value._real)

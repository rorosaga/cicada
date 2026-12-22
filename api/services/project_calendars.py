"""The calendars a project shows (ruling 119, slice 3): only the ones the person ticked, never one guessed from a title.

Reading only. The list is on the project's page (``calendars``, `project_ownership.set_calendars` its one writer), each
as it was ticked: ``{id, title, account, provider, by, day}``. Its events are the episodes the calendar readers already
stage (`calendar_local`, 30 days back and 60 ahead): nothing here asks macOS or Google for anything. An event is not work
and not a mention: it lights no day behind today, ties no conversation, and Sleep reads nothing from the tick.

**Following a calendar.** macOS can give every calendar of an account a new id in a full sync, and Apple's docs say to
plan for it. So a tick whose id the last sync no longer named follows the one calendar with the same title in the same
account; with none, or two, it is ``missing`` and shows no event until the person ticks again (a removed calendar's events
stay live in the bank, since a sync says nothing about a calendar it does not name).

**A Google calendar on this Mac** may be read through both doors, and then only the Google episode is live
(`calendar_twins`). Its calendar is found by the title its episodes' own bodies carry, for a tick in a Google account.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.models.schemas import ProjectCalendar, ProjectEvent
from api.services import calendar_local, project_ownership, source_collections, when

#: At most this many events are answered: every day of the 60 ahead with ten on it.
MAX_EVENTS = 600
_GOOGLE = "google-calendar"
_CALENDAR_LINE = re.compile(r"^\*\*Calendar:\*\* (.*?)(?: \(Google\))?$", re.M)
_ALL_DAY = re.compile(r"^\*\*Start:\*\* .* \(all-day\)$", re.M)


def ticked(fm: dict | None) -> list[dict]:
    """The page's own list, tolerant of a hand edit."""
    rows = (fm or {}).get(project_ownership.CALENDARS_KEY)
    return [r for r in rows if isinstance(r, dict) and str(r.get("id") or "").strip()] if isinstance(rows, list) else []


def _same(a: dict, b: dict) -> bool:
    def name(r: dict, key: str) -> str:
        return " ".join(str(r.get(key) or "").split()).casefold()
    return bool(name(a, "title")) and name(a, "title") == name(b, "title") and name(a, "account") == name(b, "account")


def follow(entry: dict, known: dict[str, dict]) -> str | None:
    """The id this tick means now, or None when its calendar is gone. Before any sync named calendars, its own id."""
    cid = str(entry["id"])
    if not known or (cid in known and not known[cid].get("gone")):
        return cid
    twins = [k for k, r in known.items() if not r.get("gone") and _same(entry, r)]
    return twins[0] if len(twins) == 1 else None


def _row(record: dict, **more) -> ProjectCalendar:
    return ProjectCalendar(id=str(record["id"]), title=str(record.get("title") or ""),
                           account=str(record.get("account") or "") or None, provider=record.get("provider"), **more)


def choices(memory_path: Path, fm: dict | None) -> list[ProjectCalendar]:
    """What the picker lists: every calendar the last sync read that holds an event, the ticked ones marked, and a ticked
    one that is gone, so it can be taken off."""
    known = source_collections.known(memory_path, calendar_local.CHANNEL_ID)
    now = {follow(e, known): e for e in ticked(fm)}
    live = [_row(r, ticked=cid in now) for cid, r in known.items() if not r.get("gone")]
    lost = [_row(e, ticked=True, missing=True) for e in ticked(fm) if follow(e, known) is None]
    have = {c.id for c in live}
    lost += [_row(e, ticked=True) for cid, e in now.items() if cid is not None and cid not in have]
    return sorted(live + lost, key=lambda c: ((c.account or "").casefold(), c.title.casefold(), c.id))


def token(memory_path: Path) -> str:
    """The calendars the last sync named, for the timeline's ETag: a calendar can go with no episode moving."""
    known = source_collections.known(memory_path, calendar_local.CHANNEL_ID)
    return ",".join(sorted(f"{cid}{'-' if r.get('gone') else ''}" for cid, r in known.items()))


def _local(value, tz) -> datetime | None:
    at = calendar_local.instant(value)
    return at.astimezone(tz) if at is not None else None


def _event(stem: str, fm: dict, body: str, calendar: str, tz) -> ProjectEvent | None:
    """One stored event. An all-day one is its own written days, never moved by a zone; a timed one the person's."""
    start, end = str(fm.get("event_start") or ""), str(fm.get("event_end") or "")
    day_only = len(start) == 10 or bool(_ALL_DAY.search(body[:2000]))
    if day_only:
        first, last = start[:10], end[:10] or start[:10]
        ends = calendar_local.instant(end) if len(end) > 10 else None
        if ends is not None and last > first and (ends.hour, ends.minute, ends.second) == (0, 0, 0):
            last = (ends.date() - timedelta(days=1)).isoformat()   # EventKit may end a day at the next one's midnight
        at = None
    else:
        a, b = _local(start, tz), _local(end, tz)
        if a is None:
            return None
        if b is not None and b > a and (b.hour, b.minute, b.second) == (0, 0, 0):
            b -= timedelta(seconds=1)
        first, last, at = a.date().isoformat(), (b or a).date().isoformat(), start
    if calendar_local.instant(first) is None:
        return None
    sid = str(fm.get("source_id") or "")
    if sid.startswith(calendar_local.SOURCE_PREFIX):
        uid, bar, _ = sid.removeprefix(calendar_local.SOURCE_PREFIX).partition("|")
        series = uid if bar else None
    else:
        series = str(fm.get("ical_uid") or "") or None if fm.get("event_recurring") else None
    return ProjectEvent(id=stem, title=str(fm.get("title") or ""), day=first, end_day=max(first, last), at=at,
                        calendar=calendar, series=series)


def build(bank, root: str, *, now: datetime | None = None) -> tuple[list[ProjectCalendar], list[ProjectEvent]]:
    """The project's ticked calendars and their events from yesterday on, soonest first. The app cuts at its own today;
    a day kept behind it covers a viewer in another zone. ``bank`` is the timeline's own view of this request."""
    entries = ticked(bank.fm(root))
    if not entries:
        return [], []
    known = source_collections.known(bank.path, calendar_local.CHANNEL_ID)
    calendars, local, google = [], {}, {}
    for entry in entries:
        cid = follow(entry, known)
        calendars.append(_row(entry, ticked=True, missing=cid is None))
        if cid is None:
            continue
        local[cid] = str(entry["id"])
        if entry.get("provider") == "google":
            google[" ".join(str(entry.get("title") or "").split()).casefold()] = str(entry["id"])
    since = (when.local_day(now or datetime.now(timezone.utc), bank.tz) - timedelta(days=1)).isoformat()
    events = []
    for stem, f in bank.episodes.items():
        fm = f.frontmatter or {}
        origin = fm.get("origin")
        if origin not in (calendar_local.ORIGIN, _GOOGLE) or fm.get("source_deleted_at"):
            continue
        if max(str(fm.get("event_start") or ""), str(fm.get("event_end") or ""))[:10] < since:
            continue
        calendar = local.get(str(fm.get("calendar_id") or "")) if origin == calendar_local.ORIGIN else None
        if calendar is None and not (origin == _GOOGLE and google):
            continue
        body = bank.episode_text(stem) or ""
        if calendar is None:
            named = _CALENDAR_LINE.search(body[:2000])
            calendar = google.get(named.group(1).casefold()) if named else None
        if calendar is None:
            continue
        event = _event(stem, fm, body, calendar, bank.tz)
        if event is not None and event.end_day >= since:
            events.append(event)
    events.sort(key=lambda e: (e.day, e.at is not None, calendar_local.instant(e.at) or datetime.min.replace(tzinfo=timezone.utc), e.id))
    return calendars, events[:MAX_EVENTS]

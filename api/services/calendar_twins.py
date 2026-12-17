"""One event, one episode, across the two doors a Google event can come through (G155).

A person with a Google account in macOS's Internet Accounts has the same events twice: Apple Calendar's reader
(``calendar_local``, keyed ``calendar-local:<id>``) and the Google reader (``connectors/google_calendar``, keyed
``google-calendar:<calendarId>:<eventId>``). Both carry the event's **iCalUID** — EventKit's
``calendarItemExternalIdentifier`` for a CalDAV event is the UID, and Google's API names it ``iCalUID`` — and, for one
occurrence of a recurring series, its start. That pair is the identity (:func:`key`).

**Google wins when it is connected**, because it alone carries a citable link (``htmlLink``). So:

* ``calendar_local.sync`` drops an incoming event that a live Google episode already holds (:func:`covered_by_google`),
  and its own tombstone pass then retires an older twin the ordinary way (an event no longer posted, inside the window);
* the Google sync tombstones a live Apple twin of an event it just staged (:func:`local_twins`), so the doubling never
  lasts until the Mac's next post.

A tombstone keeps the words and every claim they taught (``episode_staging``); nothing is deleted. An event only one
door holds is never touched.
"""

from __future__ import annotations

from datetime import datetime, timezone

LOCAL_PREFIX = "calendar-local:"
GOOGLE_PREFIX = "google-calendar:"


def _instant(value) -> datetime | None:
    from api.services import calendar_local

    at = calendar_local.instant(value)
    return at.astimezone(timezone.utc) if at is not None else None


def _day(value) -> str:
    return str(value or "")[:10]


class Keys:
    """The identities one door holds: ``uid -> [(utc instant | None, the day as written)]``. A non-recurring event is
    its uid alone (``None``); an occurrence of a series is its uid with its start."""

    def __init__(self) -> None:
        self._by_uid: dict[str, list[tuple[datetime | None, str]]] = {}

    def add(self, uid: str, start, *, recurring: bool) -> None:
        if uid:
            self._by_uid.setdefault(uid, []).append((_instant(start) if recurring else None, _day(start)))

    def __contains__(self, item) -> bool:
        uid, start, recurring = item
        for at, day in self._by_uid.get(uid, ()):
            if not recurring or at is None:
                return True
            # The instant is exact; the day catches an all-day event or a zone one door wrote differently.
            if at == _instant(start) or day == _day(start):
                return True
        return False

    def __bool__(self) -> bool:
        return bool(self._by_uid)


def local_identity(source_id: str, fm: dict | None = None, *, start=None) -> tuple[str, str, bool]:
    """``(uid, start, recurring)`` of a ``calendar-local`` event from its id: ``<uid>`` or ``<uid>|<iso start>``."""
    raw = str(source_id or "").removeprefix(LOCAL_PREFIX)
    uid, bar, occurrence = raw.partition("|")
    if bar:
        return uid, occurrence, True
    return uid, str(start if start is not None else (fm or {}).get("event_start") or ""), False


def google_keys(index: dict) -> Keys:
    """What the live Google episodes in a staging ``index`` hold."""
    keys = Keys()
    for sid, entry in index.items():
        fm = entry.fm
        if sid.startswith(GOOGLE_PREFIX) and not fm.get("source_deleted_at") and fm.get("ical_uid"):
            keys.add(str(fm["ical_uid"]), fm.get("event_start"), recurring=bool(fm.get("event_recurring")))
    return keys


def covered_by_google(event_id: str, start, keys: Keys) -> bool:
    """Whether an Apple Calendar event (its C6 ``id`` and ``start``) is already held by a live Google episode."""
    if not keys:
        return False
    uid, at, recurring = local_identity(event_id, start=start)
    return (uid, at, recurring) in keys


def local_twins(index: dict, staged: Keys) -> list[str]:
    """The live ``calendar-local`` source ids whose event the Google sync just staged (``staged``)."""
    out = []
    for sid, entry in index.items():
        if sid.startswith(LOCAL_PREFIX) and not entry.fm.get("source_deleted_at"):
            if local_identity(sid, entry.fm) in staged:
                out.append(sid)
    return sorted(out)

"""Google Calendar — the events on the person's calendars, read through their Google sign-in (G155).

Built on ``tier2`` (the normal capture path: ``episode_staging``, scrub, one writer, no model at capture) and
``google_auth`` (the one sign-in on the person's own OAuth client that Gmail and Drive share; Calendar is one more
consent on it, ``calendar.readonly``, through incremental authorization). **Nothing is ever written to Google**: every
request is a ``GET`` on :data:`_READ_PATHS`; anything else is refused before a byte is sent.

**One episode per event**, keyed ``google-calendar:<calendarId>:<eventId>``, so a belief can cite *the* event: its
``htmlLink`` rides the episode (``event_link`` in the frontmatter, a line in the body). A recurring series is read
through its instances (``singleEvents=true``), inside the window, so each occurrence is an event with its own id. A
cancelled event, and an invitation the person declined, is tombstoned (kept, marked), never deleted.

**Whose words.** An event is a record, not a conversation: its text is the title, the place, the organizer and
attendees by name and the description, scrubbed first and then cut at 2,000 characters (``calendar_local.body_for``'s
rule, the same function). It carries no turns, so none of it is ever the person's own words; the organizer and the
attendees are other people's names, never speakers.

**What is read.** Calendars the person owns or can write to and shows (``minAccessRole=writer``; a holiday or birthday
calendar is read-only and never listed). The first read of a calendar is a full list of :data:`DAYS_BACK` days back and
:data:`DAYS_AHEAD` ahead, then incremental through Google's ``syncToken``. A token fixes the window it was made in, so a
full read starts over every ~3 weeks (when the window's far edge is :data:`REBASE_DAYS` away); an unchanged event is a
hash skip in the stager, and an event of the old window that the full read no longer lists is tombstoned. An expired
token (HTTP 410) is a full read, said nowhere but in the log.

**One event, one episode** across the two doors a Google event can come through: ``calendar_twins`` keeps Apple
Calendar's copy of an event (the same iCalUID and start) from becoming a second episode when this reader holds it.
"""

from __future__ import annotations

import hashlib
import re
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from api.services import calendar_local, calendar_twins, episode_ids, episode_scrub, episode_staging
from api.services.connectors import base, gmail, google_auth, tier2

CHANNEL_ID = "google-calendar"
LABEL = "Google Calendar"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "event"
TIER = tier2.TIER
ORIGIN = "google-calendar"
SOURCE_PREFIX = "google-calendar:"
SCRUB_WRITER = "calendar"
SERVICE = "calendar"
TOKEN_ENV = google_auth.TOKEN_ENV
#: No field: Google connects by a downloaded file (Gmail's, once) and a sign-in, never by a pasted key.
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = google_auth.SECRET_NAMES
API_BASE = "https://www.googleapis.com"
TOKEN_HELP = None
READS = "Read-only. Signs in as you: the events on the calendars you own or edit, 90 days back and 30 ahead."
REFUSED_WORDS = "Google signed Cicada out. Connect Google Calendar again in Sources → Google Calendar."
SYNC_AFTER_CONNECT = True
CALLBACK_PATH = f"/sources/connectors/{CHANNEL_ID}/callback"

DAYS_BACK = 90
DAYS_AHEAD = 30
#: A full read starts over when the window of the token in hand ends within this many days.
REBASE_DAYS = 7
MAX_CALENDARS = 15
PAGE_SIZE = 250
MAX_PAGES_PER_SYNC = 12
MAX_EVENTS_PER_SYNC = 3000
TITLE_CAP = 200

_READ_PATHS = re.compile(r"^/calendar/v3/(?:users/me/calendarList|calendars/[A-Za-z0-9%._~-]+/events)$")
#: Event types that are the calendar's furniture, not something that happened to the person.
_SKIPPED_TYPES = frozenset({"workingLocation", "birthday"})


class WriteRefused(base.ConnectorError):
    """A request outside the read list was asked for; nothing was sent."""


def _self():
    return sys.modules[__name__]


def app_available() -> bool:
    return True


def how() -> str | None:
    return google_auth.how() if google_auth.has_service(SERVICE) else None


def needs_reconnect() -> bool:
    return google_auth.has_service(SERVICE) and google_auth.needs_reconnect()


def needs_client() -> bool:
    return not google_auth.has_client()


def setup_url() -> str:
    return google_auth.SETUP_URL


def save_client(raw: bytes) -> None:
    google_auth.save_client(raw)


def authorize_url(state: str, *, base_url: str = "http://127.0.0.1:8000") -> str:
    return google_auth.authorize_url(state, base_url=base_url, callback_path=CALLBACK_PATH, service=SERVICE)


async def exchange_code(code: str, *, state: str = "", http_fn=None, base_url: str = "") -> None:
    await google_auth.exchange_code(code, state=state)


async def prepare() -> None:
    await google_auth.prepare()


async def revoke() -> None:
    await google_auth.revoke(SERVICE)


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def is_connected() -> bool:
    return google_auth.has_service(SERVICE) and not google_auth.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    google_auth.forget_service(_self(), SERVICE)


is_rate_limit_body = google_auth.is_rate_limit_body


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Google Calendar connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- the read-only API ---------------------------------------------------------------------------------------------


class Api:
    """Calendar's read endpoints, ``GET`` only, on :data:`_READ_PATHS` only."""

    def __init__(self, client: tier2.Client):
        self.client = client

    async def get(self, path: str, **params) -> dict:
        if not _READ_PATHS.match(path):
            raise WriteRefused("a Google Calendar request outside the read list was refused")
        data = await self.client.get(path, **params)
        return data if isinstance(data, dict) else {}


def _status_of(exc: Exception) -> int:
    return int(getattr(exc, "status", 0) or 0)


# --- one event -----------------------------------------------------------------------------------------------------


def _when(block) -> str:
    """An event's start or end as written: its ``dateTime``, else its all-day ``date``."""
    block = block if isinstance(block, dict) else {}
    return str(block.get("dateTime") or block.get("date") or "")


def _person(who) -> str:
    who = who if isinstance(who, dict) else {}
    return str(who.get("displayName") or who.get("email") or "").strip()


def _text(raw) -> str:
    """A description: HTML when it looks like markup (Google keeps formatting as tags), else as written."""
    text = str(raw or "")
    return gmail.strip_html(text) if re.search(r"</?[a-zA-Z][^>]*>", text) else text


def _meeting_link(event: dict) -> str | None:
    for point in ((event.get("conferenceData") or {}).get("entryPoints") or []):
        if isinstance(point, dict) and point.get("entryPointType") == "video" and point.get("uri"):
            return str(point["uri"])
    return str(event.get("hangoutLink") or "") or None


def _end_shown(event: dict) -> str:
    """An all-day event's end is the day after it; the body says the last day it covers."""
    end = _when(event.get("end"))
    if "date" in (event.get("end") or {}) and "dateTime" not in (event.get("end") or {}) and len(end) == 10:
        try:
            last = datetime.fromisoformat(end).date() - timedelta(days=1)
            return last.isoformat() if last.isoformat() > _when(event.get("start")) else ""
        except ValueError:
            return end
    return end


def declined(event: dict) -> bool:
    return any(isinstance(a, dict) and a.get("self") and a.get("responseStatus") == "declined"
               for a in event.get("attendees") or [])


def source_id(calendar_id: str, event_id: str) -> str:
    return f"{SOURCE_PREFIX}{calendar_id}:{event_id}"


def draft_for(event: dict, calendar: dict) -> tuple[episode_staging.EpisodeDraft, str, int] | None:
    """``(draft, ical uid, scrub count)`` for one event, or None when it has no id or start."""
    eid = str(event.get("id") or "")
    cal_id = str(calendar.get("id") or "")
    start = _when(event.get("start"))
    if not eid or not cal_id or not start:
        return None
    shape = {
        "title": event.get("summary"), "start": start, "all_day": "date" in (event.get("start") or {})
        and "dateTime" not in (event.get("start") or {}), "end": _end_shown(event),
        "location": event.get("location"), "organizer": _person(event.get("organizer")) or None,
        "attendees": [p for a in event.get("attendees") or [] if isinstance(a, dict) and not a.get("resource")
                      and (p := _person(a))],
        "url": _meeting_link(event), "notes": _text(event.get("description"))}
    body, scrubbed = calendar_local.body_for(shape, {"title": calendar.get("summary"), "account": "Google"})
    link = str(event.get("htmlLink") or "")
    if link.startswith("https://"):
        body += f"\n**Google Calendar:** {link}"
    title, m = episode_scrub.scrub(calendar_local._clip(event.get("summary"), TITLE_CAP) or "Untitled event")
    uid = str(event.get("iCalUID") or "")
    recurring = bool(event.get("recurringEventId"))
    extra = {"event_start": start, "calendar_id": cal_id, "google_event_id": eid, "event_recurring": recurring}
    if end := _end_shown(event):
        extra["event_end"] = end
    if uid:
        extra["ical_uid"] = uid
    if link.startswith("https://"):
        extra["event_link"] = link
    when = calendar_local._happened({"start": start}, datetime.now(timezone.utc))
    draft = episode_staging.EpisodeDraft(
        title=title, source_id=source_id(cal_id, eid), source_updated_at=str(event.get("updated") or "") or None,
        timestamp=when.isoformat() if when else None, original_date=episode_ids.id_day(when) if when else None,
        source=ORIGIN, origin=ORIGIN, body=body, extra=extra, writer=SCRUB_WRITER)
    return draft, uid, scrubbed + m


# --- the calendars -------------------------------------------------------------------------------------------------


_NOT_MINE = re.compile(r"(?:#holiday|#weeknum|#contacts|addressbook#)")


async def calendars(api: Api) -> list[dict]:
    """The calendars to read: ones the person owns or writes to and has switched on (their own primary always)."""
    data = await api.get("/calendar/v3/users/me/calendarList", minAccessRole="writer", showHidden="false",
                         maxResults=100)
    out = []
    for row in data.get("items") or []:
        if not isinstance(row, dict) or not row.get("id") or row.get("deleted") or _NOT_MINE.search(str(row["id"])):
            continue
        if not row.get("selected") and not row.get("primary"):
            continue                                # Google's default for a calendar is hidden
        out.append({"id": str(row["id"]), "primary": bool(row.get("primary")),
                    "summary": str(row.get("summaryOverride") or row.get("summary") or "")})
    out.sort(key=lambda c: (not c["primary"], c["id"]))
    return out[:MAX_CALENDARS]


def _account_key(email: str) -> str:
    return hashlib.sha256(f"calendar:{email.lower()}".encode()).hexdigest()[:16]


class _Budget:
    def __init__(self) -> None:
        self.pages = 0
        self.events = 0

    @property
    def spent(self) -> bool:
        return self.pages >= MAX_PAGES_PER_SYNC or self.events >= MAX_EVENTS_PER_SYNC


async def _read(api: Api, cal_id: str, budget: _Budget, *, token: str | None, window: tuple[str, str] | None,
                resume: str | None) -> tuple[list[dict], str | None, str | None]:
    """Pages of one calendar's events: ``(events, nextSyncToken | None, pageToken left over | None)``. ``token`` is an
    incremental read; ``window`` a full one (``timeMin``/``timeMax``, which Google refuses beside a token)."""
    path = f"/calendar/v3/calendars/{quote(cal_id, safe='')}/events"
    events: list[dict] = []
    page = resume
    while True:
        params: dict = {"singleEvents": "true", "maxResults": PAGE_SIZE, "pageToken": page}
        if token:
            params["syncToken"] = token
        elif window:
            params["timeMin"], params["timeMax"] = window
        data = await api.get(path, **params)
        budget.pages += 1
        events.extend(e for e in data.get("items") or [] if isinstance(e, dict))
        budget.events += len(data.get("items") or [])
        page = data.get("nextPageToken")
        if not page:
            return events, str(data.get("nextSyncToken") or "") or None, None
        if budget.spent:
            return events, None, str(page)


def _window(now: float) -> tuple[str, str]:
    lo = datetime.fromtimestamp(now - DAYS_BACK * 86400, tz=timezone.utc)
    hi = datetime.fromtimestamp(now + DAYS_AHEAD * 86400, tz=timezone.utc)
    return lo.strftime("%Y-%m-%dT%H:%M:%SZ"), hi.strftime("%Y-%m-%dT%H:%M:%SZ")


def _stored_in_window(index: dict, cal_id: str, window: tuple[str, str]) -> list[str]:
    """Live episodes of this calendar whose event starts inside the window."""
    lo, hi = calendar_local.instant(window[0]), calendar_local.instant(window[1])
    out = []
    for sid, entry in index.items():
        fm = entry.fm
        if sid.startswith(SOURCE_PREFIX) and not fm.get("source_deleted_at") and str(fm.get("calendar_id")) == cal_id:
            at = calendar_local.instant(fm.get("event_start"))
            if at is not None and lo <= at < hi:
                out.append(sid)
    return out


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    api = Api(client)
    email = google_auth.account_email()
    if not email:
        raise tier2.Refused(REFUSED_WORDS, kind="sign-in")
    cursor = dict(cursor or {})
    account = _account_key(email)
    if cursor.get("account") != account:
        cursor = {}                                 # another account than the one this position was made with
    known = {str(k): dict(v) for k, v in (cursor.get("calendars") or {}).items() if isinstance(v, dict)}
    now = time.time()
    index, _ = episode_staging.scan(Path(memory_path) / "episodes")
    budget = _Budget()
    batch = tier2.Batch()
    keys = calendar_twins.Keys()
    skipped: Counter = Counter()
    kept: dict[str, dict] = {}
    deleted: set[str] = set()
    state: dict[str, dict] = {}
    listed = await calendars(api)
    for cal in listed:
        cal_id = cal["id"]
        mine = known.get(cal_id) or {}
        events: list[dict] = []
        full = True
        window = _window(now)
        finished = False
        token = mine.get("token") if isinstance(mine.get("token"), str) else None
        stale = float(mine.get("window_end") or 0) - now < REBASE_DAYS * 86400
        if token and not stale:
            full = False
            try:
                events, new_token, left = await _read(api, cal_id, budget, token=token, window=None, resume=None)
                state[cal_id] = {"token": new_token or token, "window_end": mine.get("window_end")}
                finished = True
            except tier2.Refused:
                raise
            except base.ConnectorError as exc:
                if _status_of(exc) != 410:
                    raise
                full = True                         # Google dropped the token: read the window again
        if full:
            if budget.spent:
                state[cal_id] = mine                # no budget left: this calendar waits for the next sync
                continue
            resume_window = mine.get("walk") if isinstance(mine.get("walk"), dict) else None
            if resume_window:
                window = (str(resume_window.get("lo")), str(resume_window.get("hi")))
            events, new_token, left = await _read(api, cal_id, budget, token=None, window=window,
                                                  resume=str(resume_window["page"]) if resume_window else None)
            if left:
                # Out of budget mid-walk: keep the place; nothing is tombstoned by absence until a walk finishes.
                state[cal_id] = {"walk": {"lo": window[0], "hi": window[1], "page": left},
                                 "token": None, "window_end": 0}
                finished = False
            else:
                finished = not resume_window
                state[cal_id] = {"token": new_token, "window_end": calendar_local.instant(window[1]).timestamp()}
        seen: set[str] = set()
        for ev in events:
            eid = str(ev.get("id") or "")
            if not eid:
                continue
            sid = source_id(cal_id, eid)
            seen.add(sid)
            if ev.get("status") == "cancelled":
                deleted.add(sid)
                continue
            if declined(ev):
                deleted.add(sid)
                skipped["declined invitations"] += 1
                continue
            if ev.get("eventType") in _SKIPPED_TYPES:
                skipped["working-location and birthday entries"] += 1
                continue
            made = draft_for(ev, cal)
            if made is None:
                continue
            draft, uid, scrubbed = made
            if scrubbed:
                episode_scrub.record(SCRUB_WRITER, scrubbed, bank=Path(memory_path).name)
            batch.drafts.append(draft)
            if uid:
                keys.add(uid, draft.extra["event_start"], recurring=draft.extra["event_recurring"])
        if full and finished:
            # A whole walk of the window: a stored event of it that Google no longer lists is gone there.
            deleted.update(sid for sid in _stored_in_window(index, cal_id, window) if sid not in seen)
    # An event staged this time is not also deleted (a cancelled instance of a series is, its siblings are not).
    wanted = {d.source_id for d in batch.drafts}
    batch.deleted = sorted(deleted - wanted)
    batch.seen = len(batch.drafts)
    for cal_id in known:
        state.setdefault(cal_id, known[cal_id])    # a calendar not listed this time keeps its place
    batch.cursor = {"account": account, "calendars": state, "synced_at": int(now)}
    if keys:
        batch.after = _tombstone_apple_twins(keys)
    batch.words = _words(batch.seen, len(listed), skipped, any(v.get("walk") for v in state.values()))
    return batch


def _tombstone_apple_twins(keys: calendar_twins.Keys):
    """After this sync's staging, in the same commit: the Apple Calendar copy of an event this reader now holds is
    tombstoned (``calendar_twins``), so one event is never two live episodes, even until the Mac next posts."""
    def run(memory_path: Path) -> dict:
        episodes_dir = Path(memory_path) / "episodes"
        with episode_staging.STAGE_LOCK:
            index, _ = episode_staging.scan(episodes_dir)
            twins = calendar_twins.local_twins(index, keys)
            if not twins:
                return {"paths": [], "created": 0, "updated": 0, "live": 0}
            result = episode_staging.stage([], episodes_dir, deleted_source_ids=twins, bank=Path(memory_path).name)
        return {"paths": list(result.paths), "created": 0, "updated": 0, "live": 0}
    return run


def _words(read: int, calendars_read: int, skipped: Counter, more: bool) -> str | None:
    parts: list[str] = []
    if more:
        parts.append(f"Reading your calendars: {read} event(s) this time; the next sync carries on.")
    elif read:
        parts.append(f"Read {read} event(s) from {calendars_read} calendar(s).")
    elif not calendars_read:
        parts.append("No calendar you own or edit is switched on in Google Calendar.")
    if skipped:
        parts.append("Left out " + ", ".join(f"{n} {w}" for w, n in skipped.most_common()) + ".")
    return " ".join(parts) or None


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "draft_for", "fetch", "sync"]

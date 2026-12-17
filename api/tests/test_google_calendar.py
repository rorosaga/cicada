"""Google Calendar as a source (G155): one more consent on the Google sign-in Gmail made, and the reader.

Hermetic: a fake Google (token, userinfo, revoke) and a fake Calendar API answer every request and record it. Every
address, name, title and description is invented (``example.test``). The live API is never called.
"""

from __future__ import annotations

import asyncio
import json as jsonlib
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from api.tests import _clock
from api.services import calendar_local, markdown_parser, sleep_cycle
from api.services.connections import secrets
from api.services.connectors import ADAPTERS, base, gmail, google_auth, google_calendar, tier2

REDIRECT_BASE = "http://127.0.0.1:8000"
ME = "me@example.test"
PRIMARY = "me@example.test"
TEAM = "team@group.example.test"
CLIENT_JSON = jsonlib.dumps({"installed": {
    "client_id": "123456-abc.apps.googleusercontent.com", "client_secret": "GOCSPX-placeholder", "project_id": "p",
    "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token",
    "redirect_uris": ["http://localhost"]}}).encode()
pytestmark = pytest.mark.usefixtures("pinned_clock")

NOW = _clock.PINNED_NOW.replace(microsecond=0)
LINK = "https://www.google.com/calendar/event?eid=ZXZlbnQtMQ"


def at(days: float, hour: int = 10) -> str:
    day = (NOW + timedelta(days=days)).replace(hour=hour, minute=0, second=0)
    return day.strftime("%Y-%m-%dT%H:%M:%S+00:00")


class FakeGoogle:
    """The token, userinfo and revoke endpoints."""

    def __init__(self, scope, email=ME):
        self.calls: list[tuple] = []
        self.scope = scope
        self.email = email

    async def __call__(self, method, url, *, data=None, headers=None):
        self.calls.append((method, url, data, headers))
        if url == google_auth.TOKEN_URL and data and data["grant_type"] == "authorization_code":
            return tier2.Response(200, {"access_token": "access-1", "refresh_token": "refresh-1", "expires_in": 3600,
                                        "scope": self.scope})
        if url == google_auth.TOKEN_URL:
            return tier2.Response(200, {"access_token": "access-2", "expires_in": 3600, "scope": self.scope})
        if url == google_auth.USERINFO_URL:
            return tier2.Response(200, {"email": self.email, "email_verified": True})
        if url == google_auth.REVOKE_URL:
            return tier2.Response(200, {})
        return tier2.Response(404, None)

    def revoked(self) -> list[str]:
        return [c[2]["token"] for c in self.calls if c[1] == google_auth.REVOKE_URL]


def ev(eid, summary="Roadmap review", *, start=None, end=None, cal=PRIMARY, status="confirmed", **kw):
    start = start or at(2)
    out = {"id": eid, "status": status, "summary": summary, "iCalUID": f"{eid}@google.com",
           "htmlLink": f"https://www.google.com/calendar/event?eid={eid}", "updated": at(-1),
           "start": {"dateTime": start}, "end": {"dateTime": end or start},
           "organizer": {"email": "ana@example.test", "displayName": "Ana Example"},
           "attendees": [{"email": ME, "self": True, "responseStatus": "accepted"},
                         {"email": "bob@example.test", "displayName": "Bob Example", "responseStatus": "accepted"},
                         {"email": "room-4@resource.example.test", "resource": True}], **kw}
    if status == "cancelled":
        return {"id": eid, "status": "cancelled"}
    return out


class FakeCalendar:
    """The Calendar API: ``calendars`` is ``{id: {"events": [...], "next_token": "t1"}}``; records every request."""

    def __init__(self, calendars=None, lists=None):
        self.lists = lists or [
            {"id": PRIMARY, "summary": "Me", "primary": True, "selected": True, "accessRole": "owner"},
            {"id": TEAM, "summary": "Team", "selected": True, "accessRole": "writer"},
            {"id": "hidden@group.example.test", "summary": "Hidden", "accessRole": "owner"},
            {"id": "en.usa#holiday@group.v.calendar.google.com", "summary": "Holidays", "selected": True,
             "accessRole": "reader"},
        ]
        self.events: dict[str, list[dict]] = calendars or {PRIMARY: [], TEAM: []}
        self.requests: list[tuple] = []
        self.gone = False               # answer 410 to a syncToken once
        self.token = 0
        self.change_log: dict[str, list[dict]] = {}     # what the next incremental read returns, per calendar

    def event_reads(self):
        return [r for r in self.requests if r[1].endswith("/events")]

    async def __call__(self, method, url, *, headers, params=None, json=None):
        self.requests.append((method, url, params, headers))
        assert method == "GET" and url.startswith(google_calendar.API_BASE + "/calendar/v3/"), (method, url)
        p = params or {}
        path = url.removeprefix(google_calendar.API_BASE)
        if path == "/calendar/v3/users/me/calendarList":
            assert p["minAccessRole"] == "writer"
            return tier2.Response(200, {"items": [c for c in self.lists if c.get("accessRole") in ("owner", "writer")]})
        cal = path.removeprefix("/calendar/v3/calendars/").removesuffix("/events").replace("%40", "@")
        assert cal in self.events, cal
        assert p.get("singleEvents") == "true"
        if p.get("syncToken"):
            assert "timeMin" not in p and "timeMax" not in p, "Google refuses a window beside a syncToken"
            if self.gone:
                self.gone = False
                return tier2.Response(410, {"error": {"code": 410, "errors": [{"reason": "fullSyncRequired"}]}})
            self.token += 1
            return tier2.Response(200, {"items": self.change_log.pop(cal, []), "nextSyncToken": f"t{self.token}"})
        assert p["timeMin"] and p["timeMax"]
        self.token += 1
        return tier2.Response(200, {"items": list(self.events[cal]), "nextSyncToken": f"t{self.token}"})


@pytest.fixture
def bank(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "sources"):
        (memory / sub).mkdir(parents=True)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: False)
    for name in google_auth.SECRET_NAMES:
        monkeypatch.delenv(name, raising=False)
    yield memory
    for name in google_auth.SECRET_NAMES:
        os.environ.pop(name, None)


def _signed_in(*, services=("gmail", "calendar"), email=ME):
    google_auth.save_client(CLIENT_JSON)
    scopes = ["openid", "email", *(google_auth.SERVICES[s] for s in services)]
    secrets.set_secret(google_auth.TOKEN_ENV, "access-1")
    secrets.set_secret(google_auth.REFRESH_ENV, "refresh-1")
    secrets.set_secret(google_auth.EXPIRES_ENV, str(int(time.time()) + 3600))
    secrets.set_secret(google_auth.SCOPES_ENV, " ".join(scopes))
    secrets.set_secret(google_auth.EMAIL_ENV, email)
    secrets.set_secret(google_auth.HOW_ENV, google_auth.HOW_APP)
    secrets.set_secret(google_auth.SERVICES_ENV, " ".join(services))


def _stored(bank, prefix="google-calendar:"):
    out = {}
    for path in (bank / "episodes").glob("*.md"):
        parsed = markdown_parser.parse(path)
        sid = str(parsed.frontmatter.get("source_id") or "")
        if sid.startswith(prefix):
            out[sid] = parsed
    return out


def _live(bank, prefix="google-calendar:"):
    return {s: p for s, p in _stored(bank, prefix).items() if not p.frontmatter.get("source_deleted_at")}


def _run(bank, server, **kw):
    return asyncio.run(google_calendar.sync(bank, http_fn=server, **kw))


def sid(eid, cal=PRIMARY):
    return f"google-calendar:{cal}:{eid}"


# --- one consent more on the same sign-in -----------------------------------------------------------------------------


def test_the_first_google_row_asks_for_its_own_scope_alone(bank):
    google_auth.save_client(CLIENT_JSON)
    q = {k: v[0] for k, v in parse_qs(urlparse(google_calendar.authorize_url("s1", base_url=REDIRECT_BASE)).query).items()}
    assert q["scope"] == "openid email https://www.googleapis.com/auth/calendar.readonly"
    assert q["include_granted_scopes"] == "false"
    assert q["redirect_uri"] == REDIRECT_BASE + "/sources/connectors/google-calendar/callback"


def test_a_second_row_is_one_incremental_consent_on_the_same_client(bank, monkeypatch):
    _signed_in(services=("gmail",))
    assert gmail.is_connected() and not google_calendar.is_connected() and not google_calendar.needs_client()
    q = {k: v[0] for k, v in parse_qs(urlparse(google_calendar.authorize_url("s2", base_url=REDIRECT_BASE)).query).items()}
    assert q["scope"] == ("openid email https://www.googleapis.com/auth/gmail.readonly "
                          "https://www.googleapis.com/auth/calendar.readonly")
    assert q["include_granted_scopes"] == "true" and q["login_hint"] == ME and q["prompt"] == "consent"
    fake = FakeGoogle(scope=q["scope"])
    monkeypatch.setattr(google_auth, "TRANSPORT", fake)
    asyncio.run(google_calendar.exchange_code("code", state="s2"))
    assert google_auth.services() == ["gmail", "calendar"]
    assert gmail.is_connected() and google_calendar.is_connected() and google_calendar.how() == "app"


def test_a_sign_in_made_before_services_were_named_is_gmail_alone(bank):
    _signed_in(services=("gmail",))
    secrets.remove_secret(google_auth.SERVICES_ENV)
    assert google_auth.services() == ["gmail"]
    assert gmail.is_connected() and not google_calendar.is_connected() and google_calendar.how() is None


def test_a_grant_that_left_calendar_unticked_is_refused_in_words(bank, monkeypatch):
    _signed_in(services=("gmail",))
    google_calendar.authorize_url("s3", base_url=REDIRECT_BASE)
    monkeypatch.setattr(google_auth, "TRANSPORT", FakeGoogle(scope="openid email " + google_auth.GMAIL_READ))
    with pytest.raises(base.ConnectorError) as err:
        asyncio.run(google_calendar.exchange_code("code", state="s3"))
    assert "Google Calendar was left unticked" in str(err.value) and not google_calendar.is_connected()


def test_another_google_account_is_never_mixed_into_the_sign_in(bank, monkeypatch):
    _signed_in(services=("gmail",))
    url = google_calendar.authorize_url("s4", base_url=REDIRECT_BASE)
    fake = FakeGoogle(scope=parse_qs(urlparse(url).query)["scope"][0], email="someone-else@example.test")
    monkeypatch.setattr(google_auth, "TRANSPORT", fake)
    with pytest.raises(base.ConnectorError) as err:
        asyncio.run(google_calendar.exchange_code("code", state="s4"))
    assert "not the Google account" in str(err.value)
    assert google_auth.services() == ["gmail"] and google_auth.account_email() == ME and fake.revoked() == ["refresh-1"]


def test_a_write_scope_is_still_refused_whichever_row_asked(bank, monkeypatch):
    google_auth.save_client(CLIENT_JSON)
    google_calendar.authorize_url("s5", base_url=REDIRECT_BASE)
    monkeypatch.setattr(google_auth, "TRANSPORT", FakeGoogle(
        scope="openid email https://www.googleapis.com/auth/calendar"))     # the read-write calendar scope
    with pytest.raises(base.ConnectorError):
        asyncio.run(google_calendar.exchange_code("code", state="s5"))
    assert not google_calendar.is_connected() and not secrets.has_secret(google_auth.REFRESH_ENV)


def test_disconnecting_one_row_keeps_the_other_signed_in_and_the_last_ends_the_grant(bank, monkeypatch):
    _signed_in()
    fake = FakeGoogle(scope="")
    monkeypatch.setattr(google_auth, "TRANSPORT", fake)
    asyncio.run(google_calendar.revoke())
    google_calendar.forget()
    assert fake.revoked() == []                                      # Gmail still needs the grant
    assert gmail.is_connected() and not google_calendar.is_connected() and google_auth.has_client()
    asyncio.run(gmail.revoke())
    gmail.forget()
    assert fake.revoked() == ["refresh-1"]
    assert not gmail.is_connected() and not google_auth.has_client() and not secrets.has_secret(google_auth.TOKEN_ENV)


def test_the_services_secret_is_declared_so_every_forget_and_every_engine_child_sheds_it():
    from api.services.connections import base as connections_base

    assert google_auth.SERVICES_ENV in google_auth.SECRET_NAMES
    assert google_auth.SERVICES_ENV in connections_base.SCRUBBED_ENV_KEYS
    assert ADAPTERS["google-calendar"] is google_calendar and base.signs_in(google_calendar)


# --- reading -----------------------------------------------------------------------------------------------------------


def test_a_first_read_takes_the_calendars_the_person_owns_and_shows_each_event_one_episode_with_its_link(bank):
    _signed_in()
    server = FakeCalendar({PRIMARY: [
        ev("evt1", "Roadmap review", location="Room 4", attendees=None,
           description="Bring the draft. <b>Agenda</b> sk-ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ"),
        ev("evt2", "Lunch with Bob", start=at(-3), end=at(-3, 11))], TEAM: [ev("evt3", "Team sync", cal=TEAM)]})
    out = _run(bank, server)
    assert out["status"] == "ok" and out["seen"] == 3
    reads = server.event_reads()
    assert len(reads) == 2                                           # primary + the shown team calendar; not hidden/holiday
    assert reads[0][2]["timeMin"] < reads[0][2]["timeMax"]
    stored = _live(bank)
    assert set(stored) == {sid("evt1"), sid("evt2"), sid("evt3", TEAM)}
    first = stored[sid("evt1")]
    fm = first.frontmatter
    assert fm["event_link"] == "https://www.google.com/calendar/event?eid=evt1" and fm["ical_uid"] == "evt1@google.com"
    assert fm["calendar_id"] == PRIMARY and fm["origin"] == "google-calendar" and fm["connector"] == "google-calendar"
    assert "Roadmap review" in first.body and "Room 4" in first.body and "Agenda" in first.body
    assert "<b>" not in first.body and "ZZZZZZZZ" not in first.body              # HTML read as text; the secret scrubbed
    assert "https://www.google.com/calendar/event?eid=evt1" in first.body
    assert "Ana Example" in first.body                                           # the organizer, by name
    assert not any(ln.startswith(("user:", "assistant:", "speaker:")) for ln in first.body.splitlines())
    assert fm.get("evidence_kind") is None
    # A past event is dated the day it started (read on time); one still ahead is dated when it was learned.
    assert str(stored[sid("evt2")].frontmatter["timestamp"]).startswith((NOW - timedelta(days=3)).strftime("%Y-%m-%d"))


def test_attendees_are_names_never_speakers_and_a_room_is_no_attendee(bank):
    _signed_in()
    server = FakeCalendar({PRIMARY: [ev("evt1")], TEAM: []})
    _run(bank, server)
    body = _live(bank)[sid("evt1")].body
    assert "Bob Example" in body and "resource.example.test" not in body


def test_a_second_sync_is_incremental_through_the_sync_token_and_edits_cancels_and_declines_follow(bank):
    _signed_in()
    server = FakeCalendar({PRIMARY: [ev("evt1", "Roadmap review"), ev("evt2", "Dentist"), ev("evt3", "Standup")], TEAM: []})
    _run(bank, server)
    assert set(_live(bank)) == {sid("evt1"), sid("evt2"), sid("evt3")}
    server.requests.clear()
    declined = ev("evt3", "Standup")
    declined["attendees"][0]["responseStatus"] = "declined"
    server.change_log[PRIMARY] = [ev("evt1", "Roadmap review (moved)", start=at(3)), ev("evt2", status="cancelled"), declined]
    out = _run(bank, server)
    assert out["status"] == "ok" and out["updated"] == 1 and out["removed"] == 2
    primary = [r for r in server.event_reads() if "syncToken" in (r[2] or {})]
    assert len(primary) == 2 and {r[2]["syncToken"] for r in primary} == {"t1", "t2"}      # one token per calendar
    assert all(r[2].get("timeMin") is None for r in primary)
    live = _live(bank)
    assert set(live) == {sid("evt1")} and "(moved)" in live[sid("evt1")].body
    assert _stored(bank)[sid("evt2")].frontmatter["source_deleted_at"]        # tombstoned, never deleted
    assert len(_stored(bank)) == 3


def test_an_expired_sync_token_is_one_full_read_again(bank):
    _signed_in()
    server = FakeCalendar({PRIMARY: [ev("evt1")], TEAM: []})
    _run(bank, server)
    server.requests.clear()
    server.gone = True
    out = _run(bank, server)
    assert out["status"] == "ok"
    reads = [r[2] for r in server.event_reads() if r[1].endswith("me%40example.test/events") or "example.test" in r[1]]
    assert any("syncToken" in p for p in reads) and any("timeMin" in p for p in reads)
    assert set(_live(bank)) == {sid("evt1")}


def test_a_window_nearing_its_end_is_read_again_and_an_event_the_full_read_no_longer_lists_is_tombstoned(bank):
    _signed_in()
    server = FakeCalendar({PRIMARY: [ev("evt1"), ev("evt2", start=at(5)), ev("old", start=at(-200), end=at(-200))], TEAM: []})
    _run(bank, server)
    # evt2 vanished upstream (a cancelled instance an incremental read never saw); "old" lies outside the window.
    server.events[PRIMARY] = [ev("evt1")]
    cursor = tier2.read_cursor("google-calendar", bank)
    cursor["calendars"][PRIMARY]["window_end"] = time.time() + 2 * 86400
    tier2.write_cursor("google-calendar", bank, cursor)
    server.requests.clear()
    _run(bank, server)
    assert any("timeMin" in (r[2] or {}) for r in server.event_reads())
    live = _live(bank)
    assert sid("evt1") in live and sid("evt2") not in live and sid("old") in live


def test_a_recurring_series_is_its_instances_and_one_cancelled_instance_is_only_itself(bank):
    _signed_in()
    base_id = "series1"
    instances = [ev(f"{base_id}_2026{m:02d}01T090000Z", "Weekly sync", start=at(d), recurringEventId=base_id)
                 for m, d in ((1, 1), (2, 8), (3, 15))]
    server = FakeCalendar({PRIMARY: instances, TEAM: []})
    _run(bank, server)
    assert len(_live(bank)) == 3
    assert all(p.frontmatter["event_recurring"] is True for p in _live(bank).values())
    server.change_log[PRIMARY] = [{"id": instances[1]["id"], "status": "cancelled"}]
    _run(bank, server)
    assert set(_live(bank)) == {sid(instances[0]["id"]), sid(instances[2]["id"])}


def test_only_get_requests_on_the_read_list_are_ever_sent(bank):
    _signed_in()
    server = FakeCalendar({PRIMARY: [ev("evt1")], TEAM: []})
    _run(bank, server)
    assert {r[0] for r in server.requests} == {"GET"}
    api = google_calendar.Api(tier2.Client(google_calendar, "t", server))
    for bad in ("/calendar/v3/calendars/me%40example.test", "/calendar/v3/calendars/x/events/evt1",
                "/calendar/v3/calendars/x/acl", "/calendar/v3/users/me/settings", "/gmail/v1/users/me/messages"):
        with pytest.raises(google_calendar.WriteRefused):
            asyncio.run(api.get(bad))


def test_a_refused_account_and_a_quota_are_said_in_words(bank):
    _signed_in()

    class Answer:
        def __init__(self, status, body):
            self.answer = tier2.Response(status, body)

        def __call__(self, *a, **k):
            return self.answer

    out = _run(bank, Answer(403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}))
    assert out["status"] == "error" and "slow down" in out["error"]
    out = _run(bank, Answer(401, {"error": {"code": 401}}))
    assert out["status"] == "error" and "Connect Google Calendar again" in out["error"]


def test_a_sync_without_the_row_connected_reads_nothing(bank):
    _signed_in(services=("gmail",))
    server = FakeCalendar()
    out = _run(bank, server)
    assert out["status"] == "skipped" and server.requests == []


# --- one event, one episode ---------------------------------------------------------------------------------------------


def _local_payload(*events, window=None):
    return {"window": window or {"start": at(-60), "end": at(60)},
            "calendars": [{"id": "local-cal", "title": "Me", "account": "Google"}], "events": list(events)}


def _apple(eid, title="Roadmap review", start=None):
    return {"id": eid, "calendar_id": "local-cal", "title": title, "start": start or at(2), "end": start or at(2),
            "all_day": False}


def test_an_event_apple_calendar_already_holds_is_tombstoned_there_when_the_google_reader_stages_it(bank):
    _signed_in()
    calendar_local.sync(bank, _local_payload(_apple("evt1@google.com"), _apple("only-on-the-mac@icloud.com", "Haircut")))
    assert len(_live(bank, "calendar-local:")) == 2
    _run(bank, FakeCalendar({PRIMARY: [ev("evt1")], TEAM: []}))
    assert set(_live(bank, "calendar-local:")) == {"calendar-local:only-on-the-mac@icloud.com"}
    assert set(_live(bank)) == {sid("evt1")}
    assert _stored(bank, "calendar-local:")["calendar-local:evt1@google.com"].frontmatter["source_deleted_at"]


def test_the_mac_does_not_bring_back_an_event_the_google_reader_holds(bank):
    _signed_in()
    _run(bank, FakeCalendar({PRIMARY: [ev("evt1")], TEAM: []}))
    out = calendar_local.sync(bank, _local_payload(_apple("evt1@google.com"), _apple("only-on-the-mac@icloud.com", "Haircut")))
    assert out["created"] == 1 and out["live"] == 1
    assert set(_live(bank, "calendar-local:")) == {"calendar-local:only-on-the-mac@icloud.com"}
    again = calendar_local.sync(bank, _local_payload(_apple("evt1@google.com"), _apple("only-on-the-mac@icloud.com", "Haircut")))
    assert again["created"] == 0 and len(_live(bank, "calendar-local:")) == 1


def test_a_series_matches_by_its_uid_and_the_occurrence_start(bank):
    _signed_in()
    start = at(4)
    inst = ev("series1_20261205T100000Z", "Weekly sync", start=start, recurringEventId="series1")
    inst["iCalUID"] = "series1@google.com"
    other = ev("series1_20261212T100000Z", "Weekly sync", start=at(11), recurringEventId="series1")
    other["iCalUID"] = "series1@google.com"
    _run(bank, FakeCalendar({PRIMARY: [inst], TEAM: []}))
    out = calendar_local.sync(bank, _local_payload(
        _apple(f"series1@google.com|{start}", "Weekly sync", start), _apple(f"series1@google.com|{at(11)}", "Weekly sync", at(11))))
    assert out["created"] == 1                                       # this occurrence is Google's; next week's is not yet
    assert set(_live(bank, "calendar-local:")) == {f"calendar-local:series1@google.com|{at(11)}"}


def test_apple_calendar_alone_is_unchanged(bank):
    out = calendar_local.sync(bank, _local_payload(_apple("a@icloud.com"), _apple("b@icloud.com", "Haircut")))
    assert out["created"] == 2 and out["live"] == 2 and len(_live(bank, "calendar-local:")) == 2

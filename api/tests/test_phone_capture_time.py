"""G272-era follow-up to the phone's outbox (cicada-app #61): a note or a link saved with no reason that a phone sends
late keeps the time the phone made it ("decay counts from when it was said"). The phone's `at` is bounded: never in
the future, never before the phone was paired, never naive or unreadable; then the arrival time stands, and the send
is never refused for a bad clock. Synthetic bank, no network."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest
from test_capture_queue import _auth, server  # noqa: F401 (fixture)

from api.services import device_tokens, markdown_parser, media_ingestor


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    async def offline(url, client, from_bookmark_file=False):
        return media_ingestor.MediaMeta(title=media_ingestor._fallback_title(url), description="",
                                        site=media_ingestor._site_of(url),
                                        media_type=media_ingestor._classify(url, from_bookmark_file=from_bookmark_file))

    monkeypatch.setattr(media_ingestor, "enrich", offline)


@pytest.fixture
def caracas(monkeypatch):
    """A zone behind UTC, so 02:00 UTC is still the evening before: the id carries that local day (ruling 34)."""
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset unavailable on this platform")
    monkeypatch.setenv("TZ", "America/Caracas")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _late_evening(days_ago):
    """02:00 UTC, ``days_ago`` days back, and the day it is in Caracas (the one before)."""
    made = (datetime.now(timezone.utc) - timedelta(days=days_ago)).replace(hour=2, minute=0, second=0, microsecond=0)
    return made, (made - timedelta(days=1)).date().isoformat()


def _phone(client, master, *, paired_days_ago=10):
    made = client.post("/devices/pairing", json={"kind": "capture"}, headers=_auth(master)).json()
    paired = client.post("/pair", json={"code": made["code"], "name": "Example Phone", "kind": "capture"}).json()
    paired_at = (datetime.now(timezone.utc) - timedelta(days=paired_days_ago)).replace(microsecond=0)
    with device_tokens.store()._db() as db:
        db.execute("UPDATE devices SET created_at=? WHERE id=?", (paired_at.isoformat(), paired["device"]["id"]))
    return paired["token"], paired_at


def _iso(dt):
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _episode(memory, episode_id):
    return markdown_parser.parse(memory / "episodes" / f"{episode_id}.md").frontmatter


def _note(client, token, nid, at=None, text="A synthetic thought."):
    body = {"text": f"{text} {nid}", "id": nid}
    if at is not None:
        body["at"] = at
    got = client.post("/capture/note", json=body, headers=_auth(token))
    assert got.status_code == 200, got.text
    return got.json()["episodeId"]


def test_a_note_sent_days_late_is_dated_when_the_phone_made_it(server, caracas):  # noqa: F811
    client, master, memory = server
    token, _ = _phone(client, master)
    made, day = _late_evening(3)
    fm = _episode(memory, _note(client, token, "late", _iso(made)))
    assert fm["timestamp"].startswith(made.strftime("%Y-%m-%dT%H:%M:%S"))
    assert fm["id"].startswith(f"ep_{day}_")


def test_a_note_without_a_time_is_dated_on_arrival_as_before(server):  # noqa: F811
    client, master, memory = server
    token, _ = _phone(client, master)
    fm = _episode(memory, _note(client, token, "plain"))
    assert datetime.fromisoformat(fm["timestamp"].replace("Z", "+00:00")) > datetime.now(timezone.utc) - timedelta(minutes=2)


@pytest.mark.parametrize("name,at", [
    ("future", lambda now, paired: _iso(now + timedelta(days=2))),
    ("before-pairing", lambda now, paired: _iso(paired - timedelta(days=1))),
    ("naive", lambda now, paired: (now - timedelta(days=1)).replace(tzinfo=None, microsecond=0).isoformat()),
    ("garbage", lambda now, paired: "last tuesday"),
    ("epoch", lambda now, paired: "1970-01-01T00:00:00Z"),
])
def test_a_bad_clock_never_refuses_the_note_it_is_dated_on_arrival(server, name, at):  # noqa: F811
    client, master, memory = server
    token, paired_at = _phone(client, master)
    now = datetime.now(timezone.utc)
    fm = _episode(memory, _note(client, token, name, at(now, paired_at)))
    stamped = datetime.fromisoformat(fm["timestamp"].replace("Z", "+00:00"))
    assert now - timedelta(minutes=2) < stamped < now + timedelta(minutes=2)


def test_a_resend_of_a_late_note_is_the_same_note(server):  # noqa: F811
    client, master, memory = server
    token, _ = _phone(client, master)
    at = _iso(datetime.now(timezone.utc) - timedelta(days=2))
    first = _note(client, token, "twice", at)
    assert _note(client, token, "twice", at) == first


def _save(client, token, url, **extra):
    got = client.post("/sources/save", json={"url": url, **extra}, headers=_auth(token))
    assert got.status_code == 200, got.text
    return got.json()["episodeId"]


def test_a_link_saved_with_no_reason_and_sent_late_keeps_its_save_time(server, caracas):  # noqa: F811
    client, master, memory = server
    token, _ = _phone(client, master)
    made, day = _late_evening(4)
    fm = _episode(memory, _save(client, token, "https://alpha.example/late", at=_iso(made)))
    assert fm["timestamp"].startswith(made.strftime("%Y-%m-%dT%H:%M:%S"))
    assert fm["added_at"].startswith(made.strftime("%Y-%m-%dT%H:%M:%S"))
    assert fm["id"].startswith(f"ep_{day}_")


def test_a_reasons_own_time_wins_over_the_save_time(server):  # noqa: F811
    client, master, memory = server
    token, _ = _phone(client, master)
    now = datetime.now(timezone.utc)
    reason_at, save_at = now - timedelta(days=3), now - timedelta(days=2)
    fm = _episode(memory, _save(client, token, "https://alpha.example/both", at=_iso(save_at),
                                why={"reasons": ["read_later"], "at": _iso(reason_at)}))
    assert fm["timestamp"].startswith(reason_at.strftime("%Y-%m-%dT%H:%M:%S"))


@pytest.mark.parametrize("name,at", [
    ("future", lambda now, paired: _iso(now + timedelta(days=2))),
    ("before-pairing", lambda now, paired: _iso(paired - timedelta(days=1))),
    ("naive", lambda now, paired: (now - timedelta(days=1)).replace(tzinfo=None, microsecond=0).isoformat()),
])
def test_a_bad_clock_never_refuses_the_link_it_is_dated_on_arrival(server, name, at):  # noqa: F811
    client, master, memory = server
    token, paired_at = _phone(client, master)
    now = datetime.now(timezone.utc)
    fm = _episode(memory, _save(client, token, f"https://alpha.example/{name}", at=at(now, paired_at)))
    stamped = datetime.fromisoformat(fm["timestamp"].replace("Z", "+00:00"))
    assert now - timedelta(minutes=2) < stamped < now + timedelta(minutes=2)
    assert "added_at" not in fm

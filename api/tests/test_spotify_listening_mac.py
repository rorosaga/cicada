"""G32 (owner 2026-12-09, "make Spotify work properly"): what plays in Spotify's Mac app, read by the app from Spotify's
own playback notification and posted to ``POST /sources/spotify/listening/sync``, lands in the download's listening
days — one index-only episode per day, never a save — and a play the download brings later is the same play.

Synthetic plays only (placeholder names and ids); no network.
"""
from __future__ import annotations

import io
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, demo_guard, history_index, listening_history, markdown_parser, sync_state

FIX = Path(__file__).parent / "fixtures" / "spotify"
ROUTE = "/sources/spotify/listening/sync"


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def client(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "sources"):
        (memory / sub).mkdir(parents=True)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield TestClient(main.app), memory
    config.get_settings.cache_clear()


def _days(memory: Path) -> dict[str, markdown_parser.ParsedMarkdown]:
    out = {}
    for path in sorted((memory / "episodes").glob("*.md")):
        parsed = markdown_parser.parse(path)
        sid = str(parsed.frontmatter.get("source_id") or "")
        if sid.startswith(listening_history.SOURCE_PREFIX):
            out[sid] = parsed
    return out


def _play(ended: datetime, title="Example Song One", by="Artist A", kind="music", ms=201_000,
          uri="spotify:track:0000000000000000000001", album="Album A") -> dict:
    return {"endedAt": ended.isoformat(), "title": title, "by": by, "album": album, "kind": kind, "ms": ms, "uri": uri}


def test_a_play_on_the_mac_becomes_its_listening_day(client):
    c, memory = client
    ended = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=1)
    answer = c.post(ROUTE, json={"plays": [_play(ended), _play(ended + timedelta(minutes=4), title="Episode 12: an example",
                                                                by="Example Show", kind="podcast", ms=1_500_000,
                                                                uri="spotify:episode:0000000000000000000009")]})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["received"] == 2 and body["added"] == 2 and body["daysCreated"] >= 1 and body["days"] >= 1
    days = _days(memory)
    assert len(days) in (1, 2)
    fm = next(iter(days.values())).frontmatter
    # The download's own day: same origin, indexed, never read by a model (ruling 30), never a saved link.
    assert fm["origin"] == "spotify-history" and fm["processed_by"] == history_index.INDEXED_BY
    assert not history_index.waits_for_model(fm)
    assert not list((memory / "entities").glob("*.md"))
    # The Sources row's count is the days memory holds.
    assert sync_state.read_sync_state(memory)["spotify-listening"]["count"] == body["days"]


@pytest.mark.usefixtures("pinned_clock")   # 20 seconds apart: just before 02:00 UTC they fell on two days
def test_the_same_plays_posted_again_add_nothing(client):
    c, memory = client
    ended = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=2)
    first = c.post(ROUTE, json={"plays": [_play(ended)]}).json()
    again = c.post(ROUTE, json={"plays": [_play(ended + timedelta(seconds=20))]}).json()
    assert first["added"] == 1 and again["added"] == 0 and again["daysUnchanged"] == 1


def test_a_play_the_download_brings_later_is_the_same_play(tmp_path):
    """The download's ``ts`` is when the stream ended, to the second; the app's is when it saw the track end. Same
    minute (or the next): one play. The download's URI-less Account data meets it too."""
    memory = tmp_path / "memory"
    (memory / "episodes").mkdir(parents=True)
    now = datetime(2026, 9, 2, tzinfo=timezone.utc)
    # The fixture's first play ended 2026-09-01T08:15:42Z; the app saw it end 30 s later.
    out = listening_history.sync_mac(memory, [{"ended_at": "2026-09-01T08:16:12+00:00", "title": "Example Song One",
                                               "by": "Artist A", "kind": "music", "ms": 201_000,
                                               "uri": "spotify:track:0000000000000000000001"}], now=now)
    assert out["added"] == 1
    from api.services import spotify_export
    name = "Streaming_History_Audio_2026_0.json"
    rows = spotify_export.parse_member(name, (FIX / "extended" / name).read_bytes())
    later = listening_history.record(memory, listening_history.from_items(rows))
    held = listening_history._stored_rows(memory, datetime(2026, 9, 1).date())
    assert sum(1 for r in held if r["title"] == "Example Song One"
               and r["at"].startswith("2026-09-01T08:1")) == 1
    assert later.added == later.kept - 1


def test_rows_out_of_range_or_unnamed_are_ignored_never_guessed(client):
    c, memory = client
    now = datetime.now(timezone.utc)
    answer = c.post(ROUTE, json={"plays": [
        _play(now - timedelta(days=45)),                       # older than the app could have held it
        _play(now + timedelta(hours=2)),                       # in the future
        _play(now - timedelta(minutes=5), title="   "),        # no name
        _play(now - timedelta(minutes=6), kind="ad"),          # not a kind memory keeps
        {"endedAt": "2026-12-01T10:00:00", "title": "No zone"},  # no time zone: not guessed
        _play(now - timedelta(minutes=7), uri="spotify:ad:0000000000000000000001", title="Kept, no link"),
    ]}).json()
    assert answer["received"] == 6 and answer["ignored"] == 5 and answer["added"] == 1
    rows = [r for day in (memory / "sources" / "listening" / "spotify").glob("*.json")
            for r in listening_history._stored_rows(memory, datetime.fromisoformat(day.stem).date())]
    assert [r["title"] for r in rows] == ["Kept, no link"] and "uri" not in rows[0]


def test_a_play_longer_than_six_hours_is_capped(tmp_path):
    plays, ignored = listening_history.mac_plays([{"ended_at": "2026-12-01T10:00:00+00:00", "title": "A long one",
                                                   "ms": 10 ** 9}], now=datetime(2026, 12, 2, tzinfo=timezone.utc))
    assert not ignored and plays[0].ms == listening_history.MAC_MAX_MS


def test_too_many_plays_are_refused_whole(client):
    c, _ = client
    ended = datetime.now(timezone.utc) - timedelta(hours=1)
    answer = c.post(ROUTE, json={"plays": [_play(ended)] * (listening_history.MAC_MAX_PLAYS + 1)})
    assert answer.status_code == 413


def test_names_are_scrubbed_and_a_demo_bank_takes_nothing(client, monkeypatch):
    c, memory = client
    ended = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=1)
    secret = "sk-abcdefghijklmnopqrstuvwx0123456789"
    c.post(ROUTE, json={"plays": [_play(ended, title=f"Song {secret}")]})
    text = "".join(p.read_text() for p in (memory / "sources" / "listening" / "spotify").glob("*.json"))
    text += "".join(p.read_text() for p in (memory / "episodes").glob("*.md"))
    assert secret not in text and "Song" in text
    monkeypatch.setattr(demo_guard, "is_demo", lambda path: True)
    assert c.post(ROUTE, json={"plays": [_play(ended - timedelta(hours=1))]}).status_code == 409

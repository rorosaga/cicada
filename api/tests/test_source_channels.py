"""Hermetic tests for sync_state.json + GET /sources/channels (G62).

Every test builds its own tmp_path workspace; the real memory/ is untouched.
No network: channel derivation is pure filesystem + env reads.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, sync_state


def test_record_sync_writes_and_reads_back(tmp_path):
    sync_state.record_sync(tmp_path, "bookmarks", count=412, at="2026-08-29T10:00:00Z")
    state = sync_state.read_sync_state(tmp_path)
    assert state["bookmarks"] == {"last_sync": "2026-08-29T10:00:00Z", "count": 412}


def test_record_sync_preserves_other_channels(tmp_path):
    sync_state.record_sync(tmp_path, "bookmarks", count=412, at="2026-08-29T10:00:00Z")
    sync_state.record_sync(tmp_path, "notes", count=18, at="2026-08-30T09:00:00Z")
    state = sync_state.read_sync_state(tmp_path)
    assert set(state) == {"bookmarks", "notes"}
    assert state["notes"]["count"] == 18


def test_read_sync_state_missing_or_corrupt_is_empty(tmp_path):
    assert sync_state.read_sync_state(tmp_path) == {}
    sync_state.sync_state_path(tmp_path).write_text("{not json", encoding="utf-8")
    assert sync_state.read_sync_state(tmp_path) == {}


def test_record_sync_accepts_extra_state_and_clears_a_previous_error(tmp_path):
    sync_state.record_error(tmp_path, "pinterest", "HTTPStatusError: 401")
    sync_state.record_sync(tmp_path, "pinterest", count=12, at="2026-08-31T10:00:00Z",
                           extra={"last_seen": "t3_abc"})
    entry = sync_state.read_sync_state(tmp_path)["pinterest"]
    assert entry["count"] == 12
    assert entry["last_seen"] == "t3_abc"
    assert "last_error" not in entry, "a successful sync must clear the failure"


def test_record_error_keeps_the_last_successful_sync(tmp_path):
    sync_state.record_sync(tmp_path, "pinterest", count=40, at="2026-08-30T10:00:00Z")
    sync_state.record_error(tmp_path, "pinterest", "ConnectorError: token expired",
                            at="2026-08-31T10:00:00Z")
    entry = sync_state.read_sync_state(tmp_path)["pinterest"]
    assert entry["last_sync"] == "2026-08-30T10:00:00Z"
    assert entry["count"] == 40
    assert entry["last_error"] == "ConnectorError: token expired"
    assert entry["last_error_at"] == "2026-08-31T10:00:00Z"


def _channels(memory_path, *, telegram_enabled=False, **kwargs):
    from api.services import channel_registry

    bank_index.invalidate()
    return {c["id"]: c for c in channel_registry.build_channels(
        memory_path, telegram_enabled=telegram_enabled, **kwargs)}


def test_rss_channel_connected_when_a_feed_is_subscribed(tmp_path):
    from api.services import feed_registry

    feed_registry.subscribe_feed(tmp_path, "https://example.com/feed.xml")
    ch = _channels(tmp_path)["rss"]
    assert ch["connected"] is True
    assert ch["count"] == 1
    assert ch["label"] == "RSS feeds"
    assert ch["actions"] == ["poll", "manage"]
    assert (ch["count"], ch["count_noun"]) == (1, "feed")
    assert ch["detail"] == "not polled yet", "R-S5: the count left the line"


def test_calendar_channel_disconnected_with_empty_registry(tmp_path):
    ch = _channels(tmp_path)["calendar"]
    assert ch["connected"] is False
    assert ch["count"] == 0
    assert ch["last_sync"] is None
    assert ch["detail"] is None
    assert ch["actions"] == ["poll", "manage"]


def test_bookmarks_and_notes_channels_read_sync_state(tmp_path):
    # The legacy-fallback contract (R4): a bank whose only bookmark sync
    # predates the per-browser split still shows BOTH browser rows connected.
    sync_state.record_sync(tmp_path, "bookmarks", count=412, at="2026-08-29T10:00:00Z")
    chans = _channels(tmp_path)
    for cid in ("chrome-bookmarks", "safari-bookmarks"):
        row = chans[cid]
        assert row["connected"] is True
        assert row["count"] == 412
        assert row["last_sync"] == "2026-08-29T10:00:00Z"
        assert row["count_noun"] == "bookmark" and row["count_is_delta"] is False
        assert row["detail"] == "synced 2026-08-29", "R-S5: the count left the line"
        assert row["actions"] == ["sync"]
    assert chans["notes"]["connected"] is False


def test_browser_rows_fall_back_to_the_legacy_bookmarks_entry_until_they_sync(tmp_path):
    sync_state.record_sync(tmp_path, "bookmarks", count=412, at="2026-08-29T10:00:00Z")
    ch = _channels(tmp_path)
    assert ch["chrome-bookmarks"]["connected"] and ch["chrome-bookmarks"]["count"] == 412
    assert ch["safari-bookmarks"]["connected"] and ch["safari-bookmarks"]["count"] == 412
    sync_state.record_sync(tmp_path, "safari-bookmarks", count=7, at="2026-09-02T10:00:00Z")
    bank_index.invalidate()
    ch = _channels(tmp_path)
    assert ch["safari-bookmarks"]["count"] == 7, "its own entry wins once it exists"
    assert ch["chrome-bookmarks"]["count"] == 412, "the other row keeps the legacy value"


def test_telegram_channel_follows_the_env_flag_and_counts_episodes(tmp_path):
    episodes = tmp_path / "episodes"
    episodes.mkdir(parents=True)
    (episodes / "ep_2026-08-01_001.md").write_text(
        "---\nid: ep_2026-08-01_001\norigin: telegram\ntimestamp: '2026-08-01T09:00:00Z'\n---\nhi\n",
        encoding="utf-8")
    assert _channels(tmp_path, telegram_enabled=False)["telegram"]["connected"] is False
    ch = _channels(tmp_path, telegram_enabled=True)["telegram"]
    assert ch["connected"] is True
    assert ch["count"] == 1
    assert ch["count_noun"] == "capture"
    assert ch["detail"] == "Bot configured", "R-S5: the count left the line"
    assert ch["actions"] == []


def test_a_telegram_token_with_nothing_arrived_is_not_a_connection(tmp_path):
    """2026-10-23: the bot reaches Cicada only through a webhook on a public address Cicada never opens, so a token
    alone said Connected over a channel nothing had ever come through."""
    ch = _channels(tmp_path, telegram_enabled=True)["telegram"]
    assert ch["connected"] is False
    assert ch["detail"] == "Bot configured · no message has reached Cicada yet"
    assert ch["count_noun"] is None


def test_a_subscribed_feed_is_not_connected_while_this_backend_fetches_no_feeds(tmp_path):
    """2026-10-23: with the opt-in feed gate off, a subscribed feed read Connected and nothing ever arrived — the row
    now says why, in words the app shows under the feed's actions."""
    from api.services import calendar_registry, channel_registry, feed_registry

    feed_registry.subscribe_feed(tmp_path, "https://example.com/feed.xml")
    calendar_registry.subscribe_calendar(tmp_path, "https://example.com/cal.ics")
    chans = _channels(tmp_path, feed_fetch_allowed=False)
    for cid in ("rss", "calendar"):
        assert chans[cid]["connected"] is False
        assert chans[cid]["count"] == 1, "the subscription is kept"
        assert chans[cid]["last_error"] == channel_registry.FEED_FETCH_OFF
        assert chans[cid]["detail"] == "Not checked"
        assert "CICADA_" not in chans[cid]["last_error"], "words the person can act on, never a variable's name"
    assert _channels(tmp_path, feed_fetch_allowed=True)["rss"]["connected"] is True
    # Nothing subscribed says nothing either way.
    assert _channels(tmp_path / "empty", feed_fetch_allowed=False)["rss"]["last_error"] is None


def test_messages_is_not_connected_once_every_conversation_is_unticked(tmp_path):
    """2026-10-23: unticking every chat stops every read (the backend refuses an unticked one), but the row kept
    reading Connected from its last sync."""
    from api.services import messages_source

    cid = "a" * 32
    messages_source.update_settings(tmp_path, conversation={"id": cid, "name": "Bob", "ticked": True})
    sync_state.record_sync(tmp_path, messages_source.CHANNEL_ID, count=1, at="2026-10-22T10:00:00Z")
    assert _channels(tmp_path)["imessage"]["connected"] is True
    messages_source.update_settings(tmp_path, conversation={"id": cid, "ticked": False})
    row = _channels(tmp_path)["imessage"]
    assert row["connected"] is False
    assert row["detail"] == "No conversation ticked"
    assert row["count"] == 1 and row["last_sync"] == "2026-10-22T10:00:00Z", "what came in is kept"


def test_wispr_flow_is_not_connected_once_turned_off(tmp_path):
    from api.services import wispr_flow

    wispr_flow.save_settings(tmp_path, enabled=True, include_dictation=False, owner_speaker_names=[])
    sync_state.record_sync(tmp_path, wispr_flow.CHANNEL_ID, count=2, at="2026-10-22T10:00:00Z")
    assert _channels(tmp_path)["wispr-flow"]["connected"] is True
    wispr_flow.save_settings(tmp_path, enabled=False, include_dictation=False, owner_speaker_names=[])
    row = _channels(tmp_path)["wispr-flow"]
    assert row["connected"] is False
    assert row["detail"] == "Turned off"


def test_chat_export_channels_come_from_origin_counts(tmp_path):
    episodes = tmp_path / "episodes"
    episodes.mkdir(parents=True)
    for i, origin in enumerate(("claude-export", "claude-export", "chatgpt-export")):
        (episodes / f"ep_2026-06-1{i}_001.md").write_text(
            f"---\nid: ep_2026-06-1{i}_001\norigin: {origin}\ntimestamp: '2026-06-1{i}T09:00:00Z'\n---\nx\n",
            encoding="utf-8")
    chans = _channels(tmp_path)
    claude = chans["chat-export:claude"]
    assert claude["connected"] is True and claude["count"] == 2
    assert claude["label"] == "Claude chat export"
    assert claude["actions"] == ["import"]
    assert chans["chat-export:chatgpt"]["count"] == 1


def test_a_gemini_takeout_has_its_own_channel(tmp_path):
    """D11 / R-IA14: counted by origin, in prompts."""
    episodes = tmp_path / "episodes"
    episodes.mkdir(parents=True)
    (episodes / "ep_2026-02-24_001.md").write_text(
        "---\nid: ep_2026-02-24_001\norigin: gemini-export\ntimestamp: '2026-02-24T12:39:02+00:00'\n---\nuser: alpha-project\n",
        encoding="utf-8")
    gemini = _channels(tmp_path)["chat-export:gemini"]
    assert gemini["count"] == 1 and gemini["count_noun"] == "prompt"
    assert gemini["label"] == "Gemini chat export" and gemini["actions"] == ["import"]


# --- G71: the direct Pinterest + Reddit connectors as capture channels ------


def test_connector_channel_is_disconnected_without_credentials(tmp_path):
    channels = _channels(tmp_path)
    assert channels["pinterest"]["connected"] is False
    assert channels["pinterest"]["actions"] == ["connect"]
    assert channels["pinterest"]["detail"] is None
    assert channels["pinterest"]["label"] == "Pinterest"
    assert channels["reddit"]["connected"] is False
    assert channels["reddit"]["actions"] == [], "this build has no Reddit sign-in to offer (ruling 128: no form either)"
    assert channels["reddit"]["detail"] is None
    assert channels["reddit"]["label"] == "Reddit"


def test_connector_channel_reports_connected_but_never_synced(tmp_path):
    ch = _channels(tmp_path, connectors_connected={"pinterest": True})["pinterest"]
    assert ch["connected"] is True
    assert ch["detail"] == "Connected · not synced yet"
    assert ch["actions"] == ["sync", "disconnect"]


def test_connector_channel_reports_a_successful_sync(tmp_path):
    sync_state.record_sync(tmp_path, "pinterest", count=42, at="2026-08-30T10:00:00Z")
    ch = _channels(tmp_path, connectors_connected={"pinterest": True})["pinterest"]
    assert ch["count"] == 42
    assert ch["count_noun"] == "pin" and ch["count_is_delta"] is True
    assert ch["detail"] == "synced 2026-08-30"
    assert ch["last_error"] is None


def test_reddit_channel_reports_a_successful_sync(tmp_path):
    sync_state.record_sync(tmp_path, "reddit", count=42, at="2026-08-30T10:00:00Z")
    ch = _channels(tmp_path, connectors_connected={"reddit": True})["reddit"]
    assert ch["count"] == 42
    assert ch["count_noun"] == "saved item" and ch["count_is_delta"] is True
    assert ch["detail"] == "synced 2026-08-30"
    assert ch["last_error"] is None


def test_connector_channel_surfaces_the_last_failure(tmp_path):
    sync_state.record_sync(tmp_path, "pinterest", count=42, at="2026-08-30T10:00:00Z")
    sync_state.record_error(tmp_path, "pinterest", "RuntimeError: 429 rate limited")
    ch = _channels(tmp_path, connectors_connected={"pinterest": True})["pinterest"]
    assert ch["last_error"] == "RuntimeError: 429 rate limited"
    assert ch["detail"].startswith("Last sync failed")


# --- Task 14: the X (Twitter) bookmarks connector as a capture channel -----
#
# Unlike Pinterest/Reddit, X's row must show its pay-per-use cost model
# (G71 cost honesty) BEFORE the user ever connects — the point is to disclose
# the billing shape up front, not just once they're already paying for reads.


def test_x_channel_shows_the_cost_note_even_when_disconnected(tmp_path):
    from api.services.connectors import x as x_connector

    ch = _channels(tmp_path)["x"]
    assert ch["connected"] is False
    assert ch["actions"] == ["connect"]
    assert ch["label"] == "X (Twitter)"
    assert ch["detail"] == x_connector.PRICE_NOTE


def test_x_channel_reports_connected_but_never_synced_with_the_cost_note(tmp_path):
    from api.services.connectors import x as x_connector

    ch = _channels(tmp_path, connectors_connected={"x": True})["x"]
    assert ch["connected"] is True
    assert ch["detail"] == f"Connected · not synced yet · {x_connector.PRICE_NOTE}"
    assert ch["actions"] == ["sync", "disconnect"]


def test_x_channel_reports_a_successful_sync_with_the_cost_note(tmp_path):
    from api.services.connectors import x as x_connector

    sync_state.record_sync(tmp_path, "x", count=17, at="2026-08-30T10:00:00Z")
    ch = _channels(tmp_path, connectors_connected={"x": True})["x"]
    assert ch["count"] == 17
    assert ch["count_noun"] == "bookmark" and ch["count_is_delta"] is True
    assert ch["detail"].startswith("synced 2026-08-30")
    assert ch["detail"].endswith(x_connector.PRICE_NOTE)
    assert ch["last_error"] is None


def test_x_channel_surfaces_the_last_failure_with_the_cost_note(tmp_path):
    from api.services.connectors import x as x_connector

    sync_state.record_sync(tmp_path, "x", count=17, at="2026-08-30T10:00:00Z")
    sync_state.record_error(tmp_path, "x", "RuntimeError: 429 rate limited")
    ch = _channels(tmp_path, connectors_connected={"x": True})["x"]
    assert ch["last_error"] == "RuntimeError: 429 rate limited"
    assert ch["detail"].startswith("Last sync failed")
    assert ch["detail"].endswith(x_connector.PRICE_NOTE)


def test_channel_ids_now_include_all_three_connectors(client):
    c, _ = client
    ids = [ch["id"] for ch in c.get("/sources/channels").json()["channels"]]
    assert ids == [
        "chat-export:claude", "chat-export:chatgpt", "chat-export:gemini", "chrome-bookmarks",
        "safari-bookmarks", "safari-tabs", "notes", "rss", "substack-feeds", "calendar", "pinterest", "reddit", "x",
        "notion-api", "github", "linear-api", "clickup-api", "fireflies-api", "granola-api", "circleback-api", "wispr-flow-api", "read-ai-api", "otter-api", "gmail-api", "google-calendar", "google-drive", "telegram", "files", "calendar-local", "contacts-local", "reminders-local", "apple-mail", "notion", "goodreads",
        "book-scan",
    ]


def test_channels_etag_covers_connector_connectedness(client, monkeypatch):
    """Saving a credential flips a channel to connected without touching any
    file the ETag already hashes, so it must ride the ETag explicitly."""
    from api.services.connectors import pinterest

    c, _ = client
    etag = c.get("/sources/channels").headers["etag"]
    assert c.get("/sources/channels", headers={"If-None-Match": etag}).status_code == 304

    monkeypatch.setattr(pinterest, "is_connected", lambda: True)
    resp = c.get("/sources/channels", headers={"If-None-Match": etag})
    assert resp.status_code == 200, "connecting Pinterest must break the ETag"


def test_channels_etag_recipe_is_unchanged_by_the_two_new_fields(client):
    """ETag ship-together: `count_noun` and `count_is_delta` (R-S5) are derived
    from the same registries and sync_state the recipe already names, so the
    recipe must NOT move and no `VersionVector.mapping` change is owed. Pinned
    behaviourally, the way test_source_overview.py:305 pins the overview's —
    note this one has no `overview|` prefix."""
    from api.routers.sources import ADAPTERS, _connector_tag
    from api.services import channel_registry, sync_service

    c, path = client
    r = c.get("/sources/channels")
    assert r.status_code == 200
    assert "countNoun" in r.json()["channels"][0]
    from api.services import feed_registry

    tag = _connector_tag({k: a.is_connected() for k, a in ADAPTERS.items()})
    expected = sync_service.etag_for(
        path, "sources", "episodes", "entities",
        extra=(f"{channel_registry.CHANNELS_SHAPE}|telegram:False|connectors:{tag}"
               f"|feeds:{feed_registry.fetch_allowed()}"),
    )
    assert r.headers["etag"] == expected
    assert c.get("/sources/channels", headers={"If-None-Match": expected}).status_code == 304


def test_channels_etag_moves_when_the_always_listed_rows_change(client, monkeypatch):
    """Round 4 final review #3: the Apple Calendar row joined the body with no
    bank file changing, so a client's cached list 304'd without it. The body's
    shape rides the ETag like `graph.NODE_SHAPE`; a bump must break it."""
    from api.services import channel_registry

    c, _ = client
    etag = c.get("/sources/channels").headers["etag"]
    assert c.get("/sources/channels", headers={"If-None-Match": etag}).status_code == 304
    monkeypatch.setattr(channel_registry, "CHANNELS_SHAPE", "next-shape")
    assert c.get("/sources/channels", headers={"If-None-Match": etag}).status_code == 200


def test_files_channel_counts_the_links_the_person_saved_not_every_indexed_item(tmp_path):
    entities = tmp_path / "entities"
    entities.mkdir(parents=True)
    for name, origin in (("media-a", ""), ("media-b", "origin: saved-link\n"), ("media-c", "origin: x-bookmarks\n"),
                         ("media-d", "origin: safari-bookmark\n")):
        (entities / f"{name}.md").write_text(
            f"---\nid: {name}\ntype: media\nstatus: active\n{origin}source_episodes: []\n---\n\n# {name}\n",
            encoding="utf-8")
    ch = _channels(tmp_path)["files"]
    assert ch["connected"] is True and ch["count"] == 2
    assert ch["count_noun"] == "saved item" and ch["detail"] is None
    assert ch["actions"] == ["import"]
    # only another source's saves: Files & links is not connected
    (entities / "media-a.md").unlink()
    (entities / "media-b.md").unlink()
    bank_index.invalidate()
    ch = _channels(tmp_path)["files"]
    assert ch["connected"] is False and ch["count"] == 0


@pytest.fixture
def client(tmp_path, monkeypatch):
    memory = tmp_path / "memory"
    for sub in ("episodes", "entities", "sources"):
        (memory / sub).mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CICADA_TELEGRAM_BOT_TOKEN", raising=False)
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield TestClient(main.app), memory
    config.get_settings.cache_clear()


def test_get_sources_channels_returns_every_known_channel(client):
    c, _ = client
    resp = c.get("/sources/channels")
    assert resp.status_code == 200, resp.text
    ids = [ch["id"] for ch in resp.json()["channels"]]
    assert ids == [
        "chat-export:claude", "chat-export:chatgpt", "chat-export:gemini", "chrome-bookmarks",
        "safari-bookmarks", "safari-tabs", "notes", "rss", "substack-feeds", "calendar", "pinterest", "reddit", "x",
        "notion-api", "github", "linear-api", "clickup-api", "fireflies-api", "granola-api", "circleback-api", "wispr-flow-api", "read-ai-api", "otter-api", "gmail-api", "google-calendar", "google-drive", "telegram", "files", "calendar-local", "contacts-local", "reminders-local", "apple-mail", "notion", "goodreads",
        "book-scan",
    ]
    assert all(ch["connected"] is False for ch in resp.json()["channels"])


def test_get_sources_channels_is_camel_cased(client):
    c, memory = client
    sync_state.record_sync(memory, "notes", count=7, at="2026-08-30T09:00:00Z")
    bank_index.invalidate()
    notes = next(ch for ch in c.get("/sources/channels").json()["channels"] if ch["id"] == "notes")
    assert notes["lastSync"] == "2026-08-30T09:00:00Z"
    assert notes["count"] == 7


def test_get_sources_channels_etag_304_then_200_after_a_sync(client):
    c, memory = client
    first = c.get("/sources/channels")
    etag = first.headers["etag"]
    assert c.get("/sources/channels", headers={"If-None-Match": etag}).status_code == 304

    sync_state.record_sync(memory, "bookmarks", count=3, at="2026-08-30T10:00:00Z")
    bank_index.invalidate()
    again = c.get("/sources/channels", headers={"If-None-Match": etag})
    assert again.status_code == 200, "a new sync_state entry must break the ETag"


def test_channels_etag_covers_the_telegram_flag(client, monkeypatch):
    """`telegram_enabled` comes from the environment, not the filesystem: with
    it missing from the ETag, a client that cached the list before the bot
    token was configured kept getting 304 and showing "not connected"."""
    c, _memory = client
    etag = c.get("/sources/channels").headers["etag"]
    assert c.get("/sources/channels", headers={"If-None-Match": etag}).status_code == 304

    monkeypatch.setenv("CICADA_TELEGRAM_BOT_TOKEN", "123:abc")
    config.get_settings.cache_clear()
    resp = c.get("/sources/channels", headers={"If-None-Match": etag})
    assert resp.status_code == 200, "configuring Telegram must break the ETag"
    telegram = next(ch for ch in resp.json()["channels"] if ch["id"] == "telegram")
    # 2026-10-23: a token is not a connection — nothing has reached Cicada through the bot yet.
    assert telegram["connected"] is False
    assert telegram["detail"] == "Bot configured · no message has reached Cicada yet"


def test_sync_state_rides_the_sources_version_component(client):
    c, memory = client
    before = c.get("/sync/version").json()["components"]["sources"]
    sync_state.record_sync(memory, "bookmarks", count=3, at="2026-08-30T10:00:00Z")
    bank_index.invalidate()
    after = c.get("/sync/version").json()["components"]["sources"]
    assert after != before


def test_sync_notes_endpoint_records_sync_state(client):
    c, memory = client
    # Malformed dump (wrong field count) parses to zero notes; what matters
    # here is only that `record_sync` fires with a non-null timestamp.
    dump = "not-a-valid-note-record"
    resp = c.post("/sources/sync-notes", json={"notesDump": dump})
    assert resp.status_code == 200, resp.text
    notes_state = sync_state.read_sync_state(memory).get("notes", {})
    assert notes_state.get("last_sync")
    assert notes_state.get("count") == 0


def test_build_channels_runs_off_the_event_loop(client, monkeypatch):
    """MED-2: `build_channels` runs the same full episode+entity origin scan
    `/origins` does, so it must go through `run_in_threadpool` — running it
    inline stalls the SSE stream and every concurrent request."""
    import asyncio

    from api.routers import sources as sources_router

    real = sources_router.channel_registry.build_channels
    seen: list[bool] = []

    def spy(memory_path, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append(True)  # called on the event loop thread
        except RuntimeError:
            seen.append(False)  # called on a worker thread — correct
        return real(memory_path, **kwargs)

    monkeypatch.setattr(sources_router.channel_registry, "build_channels", spy)
    assert client[0].get("/sources/channels").status_code == 200
    assert seen == [False], "build_channels must not run on the event loop"


def test_a_chromium_browser_row_appears_only_once_it_has_synced(tmp_path):
    """R-SR15: the app's inventory offers Brave before its first sync; the registry lists it only after, so an
    install without Brave never carries a Brave row."""
    assert "brave-bookmarks" not in _channels(tmp_path)
    sync_state.record_sync(tmp_path, "brave-bookmarks", count=5, at="2026-09-24T10:00:00Z")
    ch = _channels(tmp_path)["brave-bookmarks"]
    assert (ch["label"], ch["connected"], ch["count"], ch["count_noun"], ch["actions"], ch["parts"]) == (
        "Brave bookmarks", True, 5, "bookmark", ["sync"], [])


def test_parts_ship_only_positive_known_counts(tmp_path):
    sync_state.record_sync(tmp_path, "safari-bookmarks", count=9,
                           extra={"reading_list": 2, "favorites": 0, "surprise": 4})
    assert _channels(tmp_path)["safari-bookmarks"]["parts"] == [{"key": "reading-list", "count": 2}]


def test_a_connector_failure_ships_its_typed_code_beside_the_plain_words(tmp_path):
    sync_state.record_error(tmp_path, "github", "GitHub asked Cicada to slow down. Nothing is lost.", kind="rate")
    from api.services import channel_registry

    row = {r["id"]: r for r in channel_registry.build_channels(
        tmp_path, telegram_enabled=False, connectors_connected={"github": True})}["github"]
    assert row["last_error_code"] == "rate" and row["last_error"].startswith("GitHub asked")
    sync_state.record_sync(tmp_path, "github", count=2)
    row = {r["id"]: r for r in channel_registry.build_channels(
        tmp_path, telegram_enabled=False, connectors_connected={"github": True})}["github"]
    assert row["last_error_code"] is None

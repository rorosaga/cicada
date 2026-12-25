"""G124 — one row per memory source (harness / browser / social / feed /
messaging / import), computed from episode frontmatter, `source_episodes`
credits and `GET /sources/channels` state. Hermetic: a throwaway bank under
tmp_path; the real memory/ is never read. No network, no LLM."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, channel_registry, episode_ids, feed_registry, media_ingestor, source_overview, sync_state

UUID_A = "0f8f1c2a-4b5d-4e6f-8a9b-0c1d2e3f4a5b"
UUID_B = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"


def _episode(memory, episode_id, *, timestamp, origin=None, session_id=None,
             source_id=None, harness=None, title="Untitled", media_entity_id=None):
    d = memory / "episodes"
    d.mkdir(parents=True, exist_ok=True)
    lines = ["---", f"id: {episode_id}", f"timestamp: '{timestamp}'", f"title: {title}",
             "processed: true"]
    for key, value in (("origin", origin), ("session_id", session_id),
                       ("source_id", source_id), ("harness", harness), ("media_entity_id", media_entity_id)):
        if value is not None:
            lines.append(f"{key}: {value}")
    lines += ["---", "", "body"]
    (d / f"{episode_id}.md").write_text("\n".join(lines), encoding="utf-8")


def _entity(memory, entity_id, source_episodes):
    d = memory / "entities"
    d.mkdir(parents=True, exist_ok=True)
    eps = "\n".join(f"- {e}" for e in source_episodes) if source_episodes else "[]"
    (d / f"{entity_id}.md").write_text(
        f"---\nid: {entity_id}\ntype: concept\nstatus: active\nconfidence: 0.8\n"
        f"source_episodes:\n{eps}\n---\n\n# {entity_id}\n", encoding="utf-8")


@pytest.fixture
def bank(tmp_path):
    memory = tmp_path / "memory"
    memory.mkdir()
    # two Claude Code sessions, one Cursor session, one legacy mcp episode (no session)
    _episode(memory, "ep_2026-08-01_001", timestamp="2026-08-01T09:00:00+00:00",
             origin="mcp", session_id=UUID_A, harness="claude-code")
    _episode(memory, "ep_2026-08-01_002", timestamp="2026-08-01T10:00:00+00:00",
             origin="mcp", session_id=UUID_A, harness="claude-code")
    _episode(memory, "ep_2026-08-02_001", timestamp="2026-08-02T09:00:00+00:00",
             origin="mcp", session_id=UUID_B, harness="cursor")
    _episode(memory, "ep_2026-07-01_001", timestamp="2026-07-01T09:00:00+00:00", origin="mcp")
    # one imported Claude thread, two Safari bookmarks, one telegram capture
    _episode(memory, "ep_2026-08-03_001", timestamp="2026-08-03T09:00:00+00:00",
             origin="claude-export", source_id="thread-1")
    _episode(memory, "ep_2026-08-04_001", timestamp="2026-08-04T09:00:00+00:00", origin="safari-bookmark")
    _episode(memory, "ep_2026-08-04_002", timestamp="2026-08-04T10:00:00+00:00", origin="safari-bookmark")
    _episode(memory, "ep_2026-08-05_001", timestamp="2026-08-05T09:00:00+00:00", origin="telegram")
    # an origin the catalog does not know
    _episode(memory, "ep_2026-08-06_001", timestamp="2026-08-06T09:00:00+00:00", origin="mystery-app")
    _entity(memory, "alpha-project", ["ep_2026-08-01_001", "ep_2026-08-04_001"])
    _entity(memory, "bob-example", ["ep_2026-08-01_002"])
    _entity(memory, "gamma-tool", ["ep_2026-07-01_001"])
    sync_state.record_sync(memory, "safari-bookmarks", count=42, at="2026-08-04T10:05:00Z")
    bank_index.invalidate()
    return memory


def _rows(memory, telegram_enabled=False):
    channels = channel_registry.build_channels(memory, telegram_enabled=telegram_enabled)
    return {r["id"]: r for r in source_overview.build_overview(memory, channels=channels)}


def test_source_key_routes_mcp_and_session_episodes_to_a_harness_row():
    assert source_overview.source_key({"origin": "mcp", "session_id": UUID_A, "harness": "claude-code"}) == "harness:claude-code"
    assert source_overview.source_key({"origin": "mcp"}) == "harness:unknown", "R4: legacy mcp episodes still belong to a harness row"
    assert source_overview.source_key({"session_id": UUID_A, "harness": "cursor"}) == "harness:cursor"
    assert source_overview.source_key({"origin": "safari-bookmark"}) == "safari-bookmarks"
    assert source_overview.source_key({"origin": "claude-export", "source_id": "t"}) == "chat-export:claude"
    assert source_overview.source_key({"origin": "gemini-export", "source_id": "t"}) == "chat-export:gemini", "conversations.py:599 writes it"
    assert source_overview.source_key({"origin": "tiktok-history"}) == "tiktok-history", "history is never a save (#347)"
    assert source_overview.source_key({"origin": "youtube-history"}) == "youtube-history"
    assert source_overview.source_key({"origin": "mystery-app"}) == "origin:mystery-app"
    assert source_overview.source_key({}) == "origin:unknown"
    # 2026-10-23: a bookmarks file imported through Files and links writes nil-origin saves; they read as a row called
    # "unknown" until they joined the card that already counts their nil-origin pages.
    assert source_overview.source_key({"source": "bookmark", "media_entity_id": "media-a"}) == "files"
    assert source_overview.source_key({"origin": "phone"}) == "phone"
    assert source_overview.source_key({"origin": "note"}) == "device-notes"


def test_a_harness_rows_last_activity_is_its_newest_capture_write_not_the_sessions_start(tmp_path):
    """2026-10-23 (live test): one session is one episode whose `timestamp` is when it began, so Claude Code read
    "1 day ago" right after a capture updated yesterday's session. The newest write (`captured_at`) wins."""
    memory = tmp_path / "memory"
    (memory / "episodes").mkdir(parents=True)
    (memory / "episodes" / "ep_2026-10-22_001.md").write_text(
        "---\nid: ep_2026-10-22_001\ntimestamp: '2026-10-22T08:00:00+00:00'\ntitle: T\nprocessed: false\n"
        f"origin: claude-code\nsession_id: {UUID_A}\nharness: claude-code\n"
        "captured_at: '2026-10-23T16:30:00+00:00'\nlast_turn_at: '2026-10-23T16:29:00+00:00'\n---\n\nbody",
        encoding="utf-8")
    row = _rows(memory)["harness:claude-code"]
    assert row["last_activity_at"] == "2026-10-23T16:30:00+00:00"
    assert row["activity"] == {} or "2026-10-22" in row["activity"], "the activity day stays the session's start"


def test_an_imports_recency_is_when_cicada_received_it_never_the_chats_own_date(tmp_path):
    """CIC8 (2026-10-29, ruling 39): a chat export read "Connected · 1 yr. ago" right after its import, because the
    row's recency was the conversations' own (backdated) dates. Both recency lines — the overview's and the import
    channel's — read `received_at`; an episode from before ruling 39 keeps its timestamp."""
    from api.services import origin_stats

    memory = tmp_path / "memory"
    (memory / "episodes").mkdir(parents=True)
    for i, (said, received) in enumerate((("2025-10-09T10:00:00+00:00", "2026-10-29T13:10:00+00:00"),
                                          ("2025-10-10T10:00:00+00:00", "2026-10-29T13:10:01+00:00"))):
        (memory / "episodes" / f"ep_{said[:10]}_001.md").write_text(
            f"---\nid: ep_{said[:10]}_001\ntimestamp: '{said}'\ntitle: T{i}\nprocessed: false\n"
            f"origin: chatgpt-export\nsource: chatgpt\nsource_id: chatgpt:gpt-{i}\nreceived_at: '{received}'\n---\n\nbody",
            encoding="utf-8")
    # An episode from before ruling 39 (no received_at): its own date is all that is known.
    _episode(memory, "ep_2024-01-01_001", timestamp="2024-01-01T09:00:00+00:00", origin="claude-export")

    rows = _rows(memory)
    assert rows["chat-export:chatgpt"]["last_activity_at"] == "2026-10-29T13:10:01+00:00"
    assert rows["chat-export:claude"]["last_activity_at"] == "2024-01-01T09:00:00+00:00"
    origin_stats._MEMO.clear()
    channels = {c["id"]: c for c in channel_registry.build_channels(memory, telegram_enabled=False)}
    assert channels["chat-export:chatgpt"]["last_sync"] == "2026-10-29T13:10:01+00:00"
    assert channels["chat-export:claude"]["last_sync"] == "2024-01-01T09:00:00+00:00"


def test_a_phone_note_reads_as_phone_never_its_raw_id(tmp_path):
    memory = tmp_path / "memory"
    memory.mkdir()
    _episode(memory, "ep_2026-10-23_001", timestamp="2026-10-23T09:00:00+00:00", origin="phone")
    row = _rows(memory)["phone"]
    assert (row["label"], row["mark"], row["intent"]) == ("Phone", "phone", "captured")


def test_harness_rows_count_conversations_episodes_and_entities(bank):
    rows = _rows(bank)
    cc = rows["harness:claude-code"]
    assert cc["kind"] == "harness" and cc["label"] == "Claude Code" and cc["mark"] == "claude-code"
    assert cc["conversations"] == 1 and cc["episodes"] == 2 and cc["entities"] == 2
    assert cc["harness"] == "claude-code" and cc["connected"] is True
    assert cc["last_activity_at"] == "2026-08-01T10:00:00+00:00"
    cursor = rows["harness:cursor"]
    assert cursor["conversations"] == 1 and cursor["episodes"] == 1 and cursor["entities"] == 0
    legacy = rows["harness:unknown"]
    assert legacy["conversations"] == 0 and legacy["episodes"] == 1 and legacy["entities"] == 1
    assert legacy["harness"] == "unknown", "the filter value the app sends back to /conversations/recent"


def test_catalog_rows_join_channel_state(bank):
    rows = _rows(bank)
    safari = rows["safari-bookmarks"]
    assert safari["kind"] == "browser" and safari["channel_id"] == "safari-bookmarks"
    assert safari["episodes"] == 2 and safari["entities"] == 1
    assert safari["items"] == 42 and safari["connected"] is True and safari["actions"] == ["sync"]
    assert safari["last_activity_at"] == "2026-08-04T10:05:00Z", "channel last_sync is newer than the last episode"
    assert safari["origins"] == ["safari-bookmark"]
    claude_export = rows["chat-export:claude"]
    assert claude_export["kind"] == "harness" and claude_export["conversations"] == 1
    assert claude_export["mark"] == "claude-export"


def test_telegram_row_follows_the_env_flag(bank):
    assert _rows(bank, telegram_enabled=False)["telegram"]["connected"] is False
    assert _rows(bank, telegram_enabled=True)["telegram"]["connected"] is True
    assert _rows(bank)["telegram"]["episodes"] == 1, "shown even when not connected — it has episodes (R2)"


def test_unknown_origin_gets_an_open_family_row_and_empty_catalog_rows_are_hidden(bank):
    rows = _rows(bank)
    mystery = rows["origin:mystery-app"]
    assert mystery["kind"] == "import" and mystery["label"] == "mystery-app" and mystery["episodes"] == 1
    assert "pinterest" not in rows and "rss" not in rows, "R2: no evidence, no card"
    assert "files" not in rows, "an empty url index is no evidence either (R1: files has no origins of its own)"


def _media_page(memory, entity_id, *, origin=None, status="active", enrichment_status=None):
    origin_line = f"origin: {origin}\n" if origin else ""
    enrichment_line = f"enrichment_status: {enrichment_status}\n" if enrichment_status else ""
    (memory / "entities" / f"{entity_id}.md").write_text(
        f"---\nid: {entity_id}\ntype: media\nstatus: {status}\nconfidence: 0.9\n{origin_line}{enrichment_line}"
        f"source_episodes: []\nrelated: []\nmedia:\n  url: https://example.com/{entity_id}\n---\n\n# {entity_id}\n",
        encoding="utf-8")


def test_files_row_counts_nil_origin_media_pages_not_the_url_index(bank):
    """Final review M1: the Files & links page lists the Feed items whose page
    carries no `origin:`, so its card must count exactly those — not
    `len(url_index)`, which is every item `ingest_batch` ever wrote. Three
    imported bookmarks + one pasted link: the card says 1, not 4."""
    from api.services import media_ingestor
    index = {}
    for i, origin in enumerate(("safari-bookmark", "safari-bookmark", "chrome-bookmark", None)):
        entity_id = f"media-{i}"
        _media_page(bank, entity_id, origin=origin)
        index[f"h{i}"] = {"media_entity_id": entity_id, "episode_id": "ep_x", "url": f"https://example.com/{i}",
                          "title": entity_id, "media_type": "url", "thumbnail": None,
                          "saved_at": "2026-08-04T10:00:00+00:00"}
    media_ingestor.save_url_index(bank, index)
    bank_index.invalidate()
    rows = _rows(bank)
    assert rows["files"]["items"] == 1 and rows["files"]["connected"] is True
    channels = {c["id"]: c for c in channel_registry.build_channels(bank, telegram_enabled=False)}
    assert channels["files"]["count"] == 1 and channels["files"]["connected"] is True, \
        "the channel row counts the set the page lists, so the app's Connected agrees with the card (sources-truth)"
    assert rows["safari-bookmarks"]["items"] == 42, "an origin-bearing row still reads its channel's count"
    # only imported pages -> no nil-origin evidence -> no Files & links card (R2)
    (bank / "entities" / "media-3.md").unlink()
    bank_index.invalidate()
    assert "files" not in _rows(bank)


def test_rows_are_ordered_by_kind_then_recency(bank):
    ordered = source_overview.build_overview(
        bank, channels=channel_registry.build_channels(bank, telegram_enabled=False))
    kinds = [r["kind"] for r in ordered]
    assert kinds == sorted(kinds, key=source_overview.KIND_ORDER.index)
    harness_rows = [r for r in ordered if r["kind"] == "harness"]
    assert harness_rows[0]["id"] == "chat-export:claude", "newest activity first within a kind"


def test_empty_bank_yields_no_rows(tmp_path):
    memory = tmp_path / "memory"
    memory.mkdir()
    bank_index.invalidate()
    channels = channel_registry.build_channels(memory, telegram_enabled=False)
    assert source_overview.build_overview(memory, channels=channels) == []


# --- the route --------------------------------------------------------------


@pytest.fixture
def client(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setenv("CICADA_HOME", str(bank.parent / "home"))
    monkeypatch.delenv("CICADA_TELEGRAM_BOT_TOKEN", raising=False)
    config.get_settings.cache_clear()
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def test_overview_route_is_camel_case_and_etagged(client, bank):
    first = client.get("/sources/overview")
    assert first.status_code == 200, first.text
    body = first.json()
    ids = {r["id"] for r in body["sources"]}
    assert {"harness:claude-code", "safari-bookmarks", "chat-export:claude"} <= ids
    row = next(r for r in body["sources"] if r["id"] == "safari-bookmarks")
    assert {"lastActivityAt", "channelId", "lastError", "conversations", "entities", "items"} <= set(row)
    etag = first.headers["etag"]
    assert client.get("/sources/overview", headers={"If-None-Match": etag}).status_code == 304
    # a new episode moves the `episodes` component -> the etag must move too
    _episode(bank, "ep_2026-08-07_001", timestamp="2026-08-07T09:00:00+00:00", origin="safari-bookmark")
    bank_index.invalidate()
    again = client.get("/sources/overview", headers={"If-None-Match": etag})
    assert again.status_code == 200 and again.headers["etag"] != etag


def test_sources_items_carry_origin_and_folder(client, bank):
    """R6 — the per-source page filters the existing Feed items by origin and
    groups them by folder, so both must ride `GET /sources`."""
    from api.services import media_ingestor
    media_ingestor.save_url_index(bank, {
        "h1": {"media_entity_id": "media-alpha", "episode_id": "ep_x", "url": "https://example.com/a",
               "title": "A", "media_type": "url", "thumbnail": None, "saved_at": "2026-08-04T10:00:00+00:00"},
    })
    (bank / "entities" / "media-alpha.md").write_text(
        "---\nid: media-alpha\ntype: media\nstatus: active\nconfidence: 0.9\norigin: safari-bookmark\n"
        "folder: Favorites/Papers\nsource_episodes: []\nrelated: []\nmedia:\n  url: https://example.com/a\n---\n\n# A\n",
        encoding="utf-8")
    bank_index.invalidate()
    items = client.get("/sources").json()["items"]
    row = next(i for i in items if i["mediaEntityId"] == "media-alpha")
    assert row["origin"] == "safari-bookmark" and row["folder"] == "Favorites/Papers"


def test_a_publications_episodes_and_count_leave_rss_for_its_own_row(bank):
    """G89 (owner 2026-11-05): a publication's episodes count on its own row, once, and never on RSS."""
    url = "https://alpha.substack.com/feed"
    feed_registry.subscribe_feed(bank, url, [])
    post = "https://alpha.substack.com/p/one"
    (bank / "sources").mkdir(exist_ok=True)
    (bank / "sources" / "url_index.json").write_text(json.dumps({media_ingestor.url_hash(post): {
        "media_entity_id": "media-post", "url": post, "title": "x", "saved_at": "2026-08-07",
        "feed": feed_registry.feed_id(url)}}))
    _episode(bank, "ep_2026-08-07_001", timestamp="2026-08-07T10:00:00+00:00", origin="rss",
             media_entity_id="media-post")
    _media_page(bank, "media-post", origin="rss")
    bank_index.invalidate()

    channels = channel_registry.build_channels(bank, telegram_enabled=False, connectors_connected={},
                                               feed_fetch_allowed=True)
    by_id = {c["id"]: c for c in channels}
    # ROR-138 (owner 2026-11-06): a Substack publication is followed through its public feed, so RSS lists it too.
    assert by_id["rss"]["count"] == 1 and by_id["rss"]["connected"] is True
    assert by_id["substack-feeds"]["count"] == 1 and by_id["substack-feeds"]["connected"] is True
    rows = {r["id"]: r for r in source_overview.build_overview(bank, channels=channels)}
    assert rows["rss"]["episodes"] == 0, "each episode counts once"
    assert rows["substack-feeds"]["episodes"] == 1 and rows["substack-feeds"]["items"] == 1


def test_saved_links_and_feeds_now_credit_their_own_rows(bank):
    """G124 follow-up. Both rows used to carry no origins at all: the cards
    showed a count and nothing else, because no episode on disk pointed at
    them. With `saved-link` and `rss` stamped at the writers, the same joins
    every other row uses start working for these two."""
    _episode(bank, "ep_2026-08-07_001", timestamp="2026-08-07T09:00:00+00:00", origin="saved-link")
    _episode(bank, "ep_2026-08-07_002", timestamp="2026-08-07T10:00:00+00:00", origin="rss")
    _entity(bank, "delta-concept", ["ep_2026-08-07_001"])
    _entity(bank, "epsilon-concept", ["ep_2026-08-07_002"])
    _media_page(bank, "media-saved", origin="saved-link")
    bank_index.invalidate()

    rows = _rows(bank)
    assert rows["files"]["episodes"] == 1
    assert rows["files"]["entities"] == 1
    assert rows["files"]["last_activity_at"] == "2026-08-07T09:00:00+00:00"
    assert rows["rss"]["episodes"] == 1
    assert rows["rss"]["entities"] == 1
    assert rows["rss"]["last_activity_at"] == "2026-08-07T10:00:00+00:00"
    # Neither leaks into the open `origin:<id>` family any more.
    assert "origin:saved-link" not in rows and "origin:rss" not in rows


def test_the_files_card_counts_stamped_and_pre_stamp_saves_together(bank):
    """A bank spans the change: links saved before the writers stamped an
    origin carry none, links saved after carry `saved-link`, and they are the
    same card and the same page. Counting only one of the two would make the
    card disagree with its own list — the M1 bug, inverted."""
    _media_page(bank, "media-legacy", origin=None)
    _media_page(bank, "media-new", origin="saved-link")
    _media_page(bank, "media-bookmark", origin="safari-bookmark")
    bank_index.invalidate()

    assert _rows(bank)["files"]["items"] == 2


# --- activity (R-A16, the Memory-sources sparkline) -------------------------


def test_activity_buckets_captures_by_day_inside_the_window(bank):
    """R-A16 — one sparse ISO-day histogram per source, computed in the loop
    `build_overview` already runs. Absolute date keys, never a rolling array:
    a 304'd payload must render a day SHORT, never a day SHIFTED.

    `today=2026-08-10` puts the fixture's window start at 2026-07-12, so the
    two Aug 4 Safari bookmarks land in one bucket and the Jul 1 episode is
    dropped — inclusion and the bound in one assertion.
    """
    from datetime import date
    rows = {r["id"]: r for r in source_overview.build_overview(
        bank, channels=[], today=date(2026, 8, 10))}
    assert rows["safari-bookmarks"]["activity"] == {"2026-08-04": 2}
    assert rows["harness:unknown"]["activity"] == {}      # the Jul 1 legacy mcp episode
    # A silent day has NO key — the series is sparse on the wire and densified
    # client-side, so a gap can never be read as a zero the backend asserted.
    assert "2026-08-05" not in rows["safari-bookmarks"]["activity"]


def test_activity_reads_a_naive_stamp_as_local_then_converts_to_utc():
    """The trap the design panel named: banks hold naive-local stamps
    (pre-G114) beside aware ones, so `raw[:10]` calls a local day a UTC day
    and is off by one, invisibly, for a subset of rows."""
    import os
    import time

    from api.services import source_overview as mod
    os.environ["TZ"] = "Pacific/Auckland"
    time.tzset()                                             # UTC+12/+13
    try:
        assert mod._activity_day("2026-09-02T09:00:00") == "2026-09-01"
        assert mod._activity_day("2026-09-02T09:00:00+00:00") == "2026-09-02"
        assert mod._activity_day("2026-09-02T09:00:00Z") == "2026-09-02"
        assert mod._activity_day("") is None
        assert mod._activity_day("not-a-date") is None
    finally:
        os.environ.pop("TZ", None)
        time.tzset()


def test_overview_etag_recipe_is_unchanged_by_the_activity_field(client, bank):
    """ETag ship-together (R-A16): `activity` is computed from episodes, which
    the recipe already covers and `VersionVector.mapping` already routes to
    `.sourcesOverview`. Pinned behaviourally, not by grepping the source.
    Sources v4 adds `photos` (a Messages face carries its chat photo's hash),
    which the app's mapping routes to `.sourcesOverview` in the same PR.
    marks-2 adds `siteIcons` (the own-site icon index, outside the bank), which
    the app's mapping routes to `.sourcesOverview` in the same PR.

    (The connector tag is built from `ADAPTERS`, so read it off the response
    rather than retyping it: the point of this test is that adding `activity`
    changed nothing about the recipe's INPUTS, which the recomputation below
    proves by reproducing the same value from the same four arguments.)
    """
    from api.routers.sources import ADAPTERS, _connector_tag
    from api.services import sync_service
    r = client.get("/sources/overview")
    assert r.status_code == 200
    assert "activity" in r.json()["sources"][0]
    from api.services import feed_registry

    tag = _connector_tag({k: a.is_connected() for k, a in ADAPTERS.items()})
    expected = sync_service.etag_for(
        bank, "sources", "episodes", "entities", "photos", "siteIcons",
        extra=(f"{source_overview.SHAPE}|{episode_ids.zone_tag()}|telegram:False|connectors:{tag}"
               f"|feeds:{feed_registry.fetch_allowed()}"),
    )
    assert r.headers["etag"] == expected
    assert client.get("/sources/overview", headers={"If-None-Match": expected}).status_code == 304
def test_the_files_card_does_not_count_what_its_page_hides(bank):
    """F6: `GET /sources/{id}` stopped listing archived / dropped / junk media
    (commit 2ff60f6), and this walk has to stop counting them in the same
    breath — otherwise the card's headline number exceeds the list on its own
    page, which is precisely the M1 defect the walk exists to prevent. One
    live link, one archived by an inbox `remove` (G129 slice 2), one
    `dropped`, one retired as `junk` behind a consent wall: the card says 1."""
    _media_page(bank, "media-live", origin="saved-link")
    _media_page(bank, "media-removed", origin="saved-link", status="archived")
    _media_page(bank, "media-dropped", origin=None, status="dropped")
    _media_page(bank, "media-junk", origin="saved-link", enrichment_status="junk")
    bank_index.invalidate()

    assert _rows(bank)["files"]["items"] == 1

    # And with nothing but hidden pages there is no evidence at all (R2) —
    # a card reading "0 items" would be worse than no card.
    (bank / "entities" / "media-live.md").unlink()
    bank_index.invalidate()
    assert "files" not in _rows(bank)


# --- Sources v3: saved on purpose vs captured (owner 2026-10-19) -------------------------------------------------


def test_every_row_says_whether_the_person_saved_it_or_cicada_captured_it():
    saved = {spec.id for spec in source_overview.CATALOG if source_overview.intent_of(spec.id) == "saved"}
    assert {"chrome-bookmarks", "safari-bookmarks", "pinterest", "x", "youtube", "files"} <= saved
    for captured in ("chat-export:claude", "safari-tabs", "chrome-tab-groups", "rss", "calendar-local", "imessage",
                     "telegram", "wispr-flow", "notes"):
        assert source_overview.intent_of(captured) == "captured", captured
    assert source_overview.intent_of("harness:claude-code") == "captured"
    assert source_overview.intent_of("folder:abc") == "captured"
    assert source_overview.intent_of("origin:something-new") == "captured", "nothing says the person picked it"
    assert source_overview.SAVED_SOURCES <= {spec.id for spec in source_overview.CATALOG}, "no stray id"


def test_the_overview_carries_the_intent_on_the_wire(client):
    r = client.get("/sources/overview")
    assert r.status_code == 200
    rows = r.json()["sources"]
    assert rows and all(row["intent"] in source_overview.INTENTS for row in rows)


def test_watch_history_is_captured_and_never_counted_as_saved(tmp_path):
    """Review of #347: 30 days of YouTube history and no save read "YouTube · 30 saved" over an empty list. History is
    its own captured row; a saved row counts what its list lists."""
    m = tmp_path / "memory"
    m.mkdir()
    for d in range(1, 31):
        _episode(m, f"ep_2026-09-{d:02d}_001", timestamp=f"2026-09-{d:02d}T09:00:00+00:00", origin="youtube-history")
    bank_index.invalidate()
    rows = _rows(m)
    assert "youtube" not in rows, "no save, no YouTube row"
    history = rows["youtube-history"]
    assert history["intent"] == "captured" and history["episodes"] == 30 and history["items"] == 0
    from api.services import channel_items
    assert channel_items.known(m, "youtube") and channel_items.items(m, "youtube")["total"] == 0
    days = channel_items.items(m, "youtube-history")
    assert days["total"] == 30 and all(r["kind"] == "episode" for r in days["items"]), "its days open in the Reader"
    assert days["items"][0]["day"] == "2026-09-30", "newest first"
    assert not any("why" in r or "site" in r for r in days["items"]), "a watched day is never a save"


def test_a_saved_row_without_a_channel_counts_its_saved_pages_like_its_list(tmp_path):
    m = tmp_path / "memory"
    m.mkdir()
    for n, origin in enumerate(["youtube-playlist", "youtube-playlist", "youtube-history"]):
        _episode(m, f"ep_2026-09-0{n + 1}_001", timestamp=f"2026-09-0{n + 1}T09:00:00+00:00", origin=origin)
    (m / "entities").mkdir(exist_ok=True)
    for name, status in (("media-a", "active"), ("media-b", "active"), ("media-c", "archived")):
        (m / "entities" / f"{name}.md").write_text(
            f"---\nid: {name}\ntype: media\nname: {name}\norigin: youtube-playlist\nstatus: {status}\n---\n", encoding="utf-8")
    bank_index.invalidate()
    youtube = _rows(m)["youtube"]
    from api.services import channel_items
    assert youtube["intent"] == "saved"
    assert youtube["items"] == 2 == channel_items.items(m, "youtube")["total"], "the row's number is its list's"


def test_the_pinterest_saved_list_origin_is_the_pinterest_row_not_an_unnamed_import():
    from api.services import saved_lists, source_overview

    origins = {o for spec in source_overview.CATALOG for o in spec.origins}
    for key, platform in saved_lists.PLATFORMS.items():
        if not platform.origin:   # connections (G245): people kept outside every bank, no saved link and no origin
            continue
        assert platform.origin in origins, f"{key}'s saved list files under {platform.origin}, which no overview row names"

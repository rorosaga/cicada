"""G260 S1: the unattended warm-up of saves' own pictures. Fake HTTP only, scratch CICADA_HOME."""
import asyncio

import pytest

from api.services import book_covers, image_index, markdown_parser, media_preview
from api.tests.test_media_preview import FakeWeb, ok, png


def _save(memory, entity_id, media, **fm):
    (memory / "entities").mkdir(parents=True, exist_ok=True)
    markdown_parser.write(memory / "entities" / f"{entity_id}.md",
                          {"id": entity_id, "name": entity_id, "type": "media", "origin": "chrome-bookmark",
                           "media": media, **fm}, "\n## Summary\n\nx\n")


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "bank"
    _save(memory, "new-one", {"url": "https://example.com/a", "thumbnail": "https://cdn.example.com/a.png"},
          saved_at="2026-12-01")
    _save(memory, "old-one", {"url": "https://www.youtube.com/watch?v=abcDEF12345"}, saved_at="2026-01-01")
    _save(memory, "a-book", {"kind": "book"}, book={"isbns": ["9780000000002"]})
    _save(memory, "bare", {"url": "https://example.com/no-picture"})
    _save(memory, "gone", {"url": "https://example.com/b", "thumbnail": "https://cdn.example.com/b.png"},
          status="dropped")
    return memory


def test_the_plan_is_newest_first_and_never_the_covers_host(bank):
    plan = media_preview.warm_plan(bank)
    assert [i.entity_id for i in plan] == ["new-one", "old-one"]
    assert plan[1].host == "i.ytimg.com"


def test_unattended_needs_both_gates(bank, monkeypatch):
    monkeypatch.setenv("CICADA_ALLOW_LOGO_FETCH", "on")
    monkeypatch.setenv("CICADA_ALLOW_CONNECTOR_FETCH", "off")
    assert asyncio.run(media_preview.warm_previews(bank)) == {"asked": 0, "stored": 0, "missed": 0}


def test_warm_stores_hits_remembers_misses_and_skips_them_next_time(bank, monkeypatch):
    monkeypatch.setattr(media_preview, "_picture_stored", lambda _m: None)
    web = FakeWeb({"https://cdn.example.com/a.png": ok(png())})
    counts = asyncio.run(media_preview.warm_previews(bank, fetcher=web))
    assert counts == {"asked": 2, "stored": 1, "missed": 1}
    assert media_preview.stored_file("bank", "new-one") is not None
    assert media_preview.warm_plan(bank) == []   # a hit is kept, a miss waits its TTL
    assert asyncio.run(media_preview.warm_previews(bank, fetcher=web))["asked"] == 0
    assert len(web.asked) == 2


def test_the_limit_bounds_a_night(bank, monkeypatch):
    monkeypatch.setattr(media_preview, "_picture_stored", lambda _m: None)
    web = FakeWeb({})
    assert asyncio.run(media_preview.warm_previews(bank, fetcher=web, limit=1))["asked"] == 1
    assert web.asked == ["https://cdn.example.com/a.png"]


def test_a_books_own_cover_is_in_the_picture_index(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "bank"
    sha = "0123456789ab"
    root = book_covers._root("bank")
    root.mkdir(parents=True)
    (root / f"{sha}.png").write_bytes(png())
    _save(memory, "a-book", {"kind": "book"}, book={"local_cover": sha})
    assert book_covers.stored("bank", sha) is not None
    keys = {p.key: p for p in image_index.sources(memory)}
    assert keys["preview:a-book"].entity_id == "a-book"


# --- GitHub's social preview, a walled list's tile, the saves report --------------------------------------------


@pytest.mark.parametrize("url, expected", [
    ("https://github.com/alpha-org/alpha-project", "https://opengraph.githubassets.com/1/alpha-org/alpha-project"),
    ("https://github.com/alpha-org/alpha-project/", "https://opengraph.githubassets.com/1/alpha-org/alpha-project"),
    ("https://github.com/alpha-org/alpha-project/issues", None),
    ("https://github.com/alpha-org", None),
    ("http://github.com/alpha-org/alpha-project", None),
    ("https://gitlab.com/alpha-org/alpha-project", None),
])
def test_a_repository_with_no_picture_gets_githubs_own_preview(url, expected):
    source = media_preview.source_for({"type": "media", "media": {"kind": "repository", "url": url}})
    assert (source.url if source else None) == expected


def test_a_repositorys_own_thumbnail_still_wins():
    fm = {"type": "media", "media": {"kind": "repository", "url": "https://github.com/a-org/b",
                                     "thumbnail": "https://avatars.example.com/u/1"}}
    assert media_preview.source_for(fm).url == "https://avatars.example.com/u/1"


def _walled(memory, monkeypatch):
    monkeypatch.setattr(media_preview, "_walled", lambda url: "walled.example" in url)
    _save(memory, "a-post", {"url": "https://walled.example/p/1"}, origin="instagram-saved")


def test_a_posted_tile_is_kept_served_and_indexed(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "bank"
    _walled(memory, monkeypatch)
    _save(memory, "own", {"url": "https://example.com/a", "thumbnail": "https://cdn.example.com/a.png"})
    assert media_preview.store_posted(memory, "a-post", b"not an image") == "not_an_image"
    assert media_preview.store_posted(memory, "own", png()) == "has_own_picture"
    assert media_preview.store_posted(memory, "nobody", png()) == "not_a_save"
    assert media_preview.store_posted(memory, "a-post", png()) == "stored"
    assert media_preview.store_posted(memory, "a-post", png()) == "same"
    served = asyncio.run(media_preview.ensure_preview(memory, "a-post"))
    assert served is not None and served.read_bytes() == png()
    assert "preview:a-post" in {p.key for p in image_index.sources(memory)}
    # G260 S2: the saves grid asks for it by the tile's own key (a newer tile is a new path).
    fm = {"type": "media", "media": {"url": "https://walled.example/p/1"}}
    assert media_preview.served_path(memory, "a-post", fm).startswith("/entities/a-post/preview?v=posted%3A")
    assert media_preview.served_path(memory, "nobody", fm) is None
    report = __import__("api.services.coverage_report", fromlist=["saves"]).saves(memory)
    assert report["by_origin"]["instagram-saved"] == {"saves": 1, "with_picture": 1, "none": {}}


def test_the_saves_report_says_why_not(tmp_path, monkeypatch):
    from api.services import coverage_report

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "bank"
    _walled(memory, monkeypatch)
    _save(memory, "bare", {"url": "https://example.com/no-picture"})
    _save(memory, "named", {"url": "https://example.com/a", "thumbnail": "https://cdn.example.com/a.png"})
    report = coverage_report.saves(memory)
    assert report["saves"] == 3 and report["with_picture"] == 0
    assert report["reasons"] == {"tile_not_posted": 1, "no_preview_declared": 1, "not_fetched_yet": 1}
    assert coverage_report.text("saves", report).startswith("0 of 3 save(s)")


def test_the_tiles_route_finds_the_save_by_its_link(tmp_path, monkeypatch):
    import base64

    from fastapi.testclient import TestClient

    from api import config, main
    from api.services import bank_index, bank_registry, media_ingestor

    memory = tmp_path / "banks" / "work"
    bank_registry.scaffold_bank(memory)
    _walled(memory, monkeypatch)
    media_ingestor.save_url_index(memory, {media_ingestor.url_hash("https://walled.example/p/1"): {
        "url": "https://walled.example/p/1", "media_entity_id": "a-post"}})
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(media_preview, "_picture_stored", lambda _m: None)
    config.get_settings.cache_clear()
    bank_index.invalidate()
    image = base64.b64encode(png()).decode()
    try:
        with TestClient(main.app) as c:
            r = c.post("/sources/saved/tiles", json={"items": [
                {"url": "https://walled.example/p/1", "image": image},
                {"url": "https://walled.example/p/2", "image": image},
                {"url": "https://walled.example/p/1", "image": "!!"}]})
    finally:
        config.get_settings.cache_clear()
    assert r.status_code == 200
    assert r.json()["counts"] == {"stored": 1, "not_a_save": 1, "not_an_image": 1}
    assert media_preview.posted_file("work", "a-post") is not None


def test_a_list_read_whole_before_tiles_is_offered_whole_once_more(tmp_path, monkeypatch):
    import json

    from api.services import saved_lists

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "bank"
    memory.mkdir()
    saved_lists.note(memory, "instagram", "read", items=1, reached_end=True)
    assert saved_lists.whole(memory, "instagram") and not saved_lists.tiles_pending(memory, "instagram")
    # A list read whole before tiles were kept: its entry has `whole` and no `tiles`.
    path = tmp_path / "home" / saved_lists.FILENAME
    data = json.loads(path.read_text())
    for bank in data.get("banks", {}).values():
        bank.get("instagram", {}).pop("tiles", None)
    path.write_text(json.dumps(data))
    assert saved_lists.tiles_pending(memory, "instagram") and not saved_lists.whole(memory, "instagram")
    assert "once more" in saved_lists.screens_words(memory, "instagram")
    assert saved_lists.pass_calls(memory, "instagram") == saved_lists.WHOLE_PASS_CALLS
    saved_lists.note(memory, "instagram", "read", items=1, reached_end=True)
    assert saved_lists.whole(memory, "instagram")
    assert "once more" not in saved_lists.screens_words(memory, "instagram")

"""G245 (owner 2026-12-21: "looks like newest saved is just a bunch of hella old saved instagram posts"): newest means
newest saved. The moment a list was read never stands in for when a post on it was saved, in the order or in the day
shown, for any list read in bulk. Synthetic posts only: every id below is made from a date."""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from _reading_fixtures import git_log, porcelain, reading  # noqa: F401 — `reading` is a fixture
from api.services import (bank_index, channel_items, history_index, list_pages, markdown_parser, media_ingestor,
                          reading_settings, save_dates, saved_items, saved_lists, saved_lookup, saved_order)
from api.services.saved_items import SavedFilter

_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _ms(day: str) -> int:
    return int(datetime.fromisoformat(f"{day}T12:00:00+00:00").timestamp() * 1000)


def ig(day: str, n: int = 0) -> str:
    """An Instagram post made at noon UTC on ``day``: the moment in the top bits of its id, as the site makes them."""
    number, code = ((_ms(day) - 1_314_220_021_721) << 23) | n, ""
    for _ in range(11):
        number, digit = divmod(number, 64)
        code = _ALPHABET[digit] + code
    return f"https://www.instagram.com/p/{code}/"


def x(day: str) -> str:
    return f"https://x.com/bob_example/status/{(_ms(day) - 1_288_834_974_657) << 22}"


def reddit(n: int) -> str:
    return f"https://www.reddit.com/r/alpha/comments/abc{n:03d}/a_post/"


def _on(*keys):
    reading_settings.update(saved_lists_={k: True for k in keys})


def _record(server, platform, urls, **kw):
    out = server.handle_tool("cicada_record_saved_list", {
        "platform": platform, "outcome": "read", "items": [u if isinstance(u, dict) else {"url": u} for u in urls], **kw})
    bank_index.invalidate()
    return out


def _entry(memory, url):
    return media_ingestor.load_url_index(memory)[media_ingestor.url_hash(url)]


def _urls(memory, **flt):
    of_page = {e["media_entity_id"]: e["url"] for e in media_ingestor.load_url_index(memory).values()
               if not e.get("alias_of")}
    return [of_page[r["id"]] for r in saved_items.read(memory, SavedFilter(**flt), limit=200)["items"]]


def _aged(memory, days: int, urls=None) -> None:
    """The saves as if they had been taken in ``days`` ago (their read, never their own day)."""
    index = media_ingestor.load_url_index(memory)
    wanted = None if urls is None else {media_ingestor.url_hash(u) for u in urls}
    for h, entry in index.items():
        if "saved_at" in entry and (wanted is None or h in wanted):
            entry["saved_at"] = (datetime.fromisoformat(entry["saved_at"]) - timedelta(days=days)).isoformat()
    media_ingestor.save_url_index(memory, index)
    bank_index.invalidate()


# --- the day inside a post's own id --------------------------------------------------------------------------------


def test_a_posts_own_id_says_when_it_was_posted():
    assert save_dates.posted_day(ig("2019-03-04")) == "2019-03-04"
    assert save_dates.posted_day(ig("2019-03-04").replace("/p/", "/bob_example/reel/")) == "2019-03-04"
    assert save_dates.posted_day(x("2023-07-01")) == "2023-07-01"
    assert save_dates.posted_day(f"https://www.tiktok.com/@bob/video/{(_ms('2022-02-02') // 1000) << 32}") == "2022-02-02"
    activity = _ms("2025-05-05") << 22
    assert save_dates.posted_day(f"https://www.linkedin.com/feed/update/urn:li:activity:{activity}/") == "2025-05-05"
    assert save_dates.posted_day(f"https://www.linkedin.com/posts/bob-example_a-title-activity-{activity}-AbCd") == "2025-05-05"


@pytest.mark.parametrize("url", [
    reddit(1), "https://www.pinterest.com/pin/123456789012345678/", "https://x.com/bob_example/status/12",
    "https://www.instagram.com/bob_example/", "https://example.com/p/Cabcdefghij/", "https://x.com/bob_example", "", None,
    "http://[bad", "https://x.com/bob_example/status/99999999999999999999"])
def test_a_link_whose_id_says_no_day_gives_none(url):
    assert save_dates.posted_day(url) is None


# --- a first read of an old list -------------------------------------------------------------------------------------


def test_a_first_read_of_an_old_list_is_no_news(reading):
    """The owner's screen: thousands of old posts read today led "Newest", the oldest of them first, each dated today."""
    server, memory = reading
    _on("instagram")
    old = [ig(f"20{y}-0{m}-10") for y in (25, 23, 20, 18) for m in (9, 6, 3)]
    _record(server, "instagram", old, reached_end=True)
    recent = x("2026-12-01")
    _record_single(memory, recent)
    assert _urls(memory) == [recent, *old]                         # as the site lists them, after what is really new
    assert _urls(memory, order="oldest") == [*reversed(old), recent]
    page = saved_items.read(memory, SavedFilter(source="instagram"))
    assert all(r["day"] is None for r in page["items"])            # never the day the list was read
    assert page["items"][0]["posted"] == "2025-09-10"
    assert page["latest"] is None and next(s for s in page["sources"] if s["id"] == "instagram")["latest"] is None


def _record_single(memory, url):
    """A link the person pasted: saved the moment Cicada took it in."""
    index = media_ingestor.load_url_index(memory)
    media_ingestor.write_prepared(media_ingestor.PreparedItem(
        media_ingestor.RawItem(url=url, origin="saved-link", defer_enrich=True), None), memory, index)
    media_ingestor.save_url_index(memory, index)
    bank_index.invalidate()


def test_a_list_whose_posts_have_no_day_goes_last_in_the_lists_own_order(reading):
    server, memory = reading
    _on("reddit", "instagram")
    posts = [reddit(n) for n in range(12)]
    _record(server, "reddit", posts, reached_end=True)
    _record(server, "instagram", [ig("2018-01-01", n) for n in range(12)], reached_end=True)
    assert _urls(memory)[-12:] == posts                            # nothing says when, so nothing is claimed
    assert _urls(memory, order="oldest")[-12:] == posts[::-1]      # nor are they the oldest
    assert all("posted" not in r and r["day"] is None for r in saved_items.read(memory, SavedFilter(source="reddit"))["items"])


def test_the_lists_place_wins_over_an_older_posts_day(reading):
    """An old post saved last week sits at the top of the list, so it was saved after everything below it."""
    server, memory = reading
    _on("instagram")
    posts = [ig("2017-01-01"), *(ig(f"2026-0{m}-01") for m in range(9, 0, -1)), ig("2020-01-01"), ig("2019-01-01")]
    _record(server, "instagram", posts, reached_end=True)
    assert _urls(memory) == posts


def test_what_a_later_read_finds_on_top_is_new_and_has_no_made_up_day(reading):
    server, memory = reading
    _on("instagram")
    old = [ig(f"2024-{m:02d}-10") for m in range(12, 0, -1)]
    _record(server, "instagram", old, reached_end=True)
    _aged(memory, 40)
    orders = json.loads((memory / save_dates.FILE).read_text())
    orders["lists"]["instagram"]["caught_up_at"] = (datetime.now(timezone.utc) - timedelta(days=39)).isoformat()
    (memory / save_dates.FILE).write_text(json.dumps(orders))
    _record_single(memory, "https://example.com/between")
    _aged(memory, 5, ["https://example.com/between"])
    new = [ig("2016-05-0" + str(d)) for d in range(1, 3)]          # old posts he saved since
    saved_lists.path().unlink()                                     # a later read, not the same pass
    _record(server, "instagram", [*new, *old[:3]])
    assert _urls(memory)[:4] == [*new, "https://example.com/between", old[0]]
    rows = saved_items.read(memory, SavedFilter(source="instagram"))["items"]
    assert rows[0]["day"] is None and rows[0]["posted"].startswith("2016-05")


def test_a_big_catch_up_after_the_list_was_whole_is_still_new(reading):
    server, memory = reading
    _on("reddit")
    old, new = [reddit(n) for n in range(100, 112)], [reddit(n) for n in range(12)]
    _record(server, "reddit", old, reached_end=True)
    time.sleep(2.1)                                                 # the end's stamp holds whole seconds
    _record(server, "reddit", [*new, *old[:3]], continues=False)
    assert _urls(memory) == [*new, *old]


def test_the_sources_own_date_is_the_day(reading):
    _server, memory = reading
    index = media_ingestor.load_url_index(memory)
    for n in range(12):
        media_ingestor.write_prepared(media_ingestor.PreparedItem(media_ingestor.RawItem(
            url=reddit(n), origin="reddit-saved", folder="Saved posts", added=f"2021-03-{n + 1:02d}",
            defer_enrich=True), None), memory, index)
    media_ingestor.save_url_index(memory, index)
    bank_index.invalidate()
    page = saved_items.read(memory, SavedFilter(source="reddit"))
    assert [r["day"] for r in page["items"]] == [f"2021-03-{n:02d}" for n in range(12, 0, -1)]
    assert page["latest"] == "2021-03-12"


def test_a_file_of_undated_links_is_a_bulk_and_a_few_pasted_links_are_not(reading):
    _server, memory = reading
    for n in range(12):
        _record_single(memory, f"https://example.com/file/{n}")
    assert all(save_dates.undated(w.sort) and w.day is None for w in save_dates.every(memory).values())
    _record_single(memory, "https://example.com/pasted")
    _aged(memory, 1, [f"https://example.com/file/{n}" for n in range(12)])
    today = datetime.now(timezone.utc).date().isoformat()
    assert save_dates.of(memory, _entry(memory, "https://example.com/pasted")["media_entity_id"]).day == today


# --- the order file --------------------------------------------------------------------------------------------------


def test_a_read_keeps_the_lists_order_and_a_folders_page_does_not_touch_it(reading):
    server, memory = reading
    _on("instagram")
    posts = [ig(f"2024-{m:02d}-10") for m in range(12, 0, -1)]
    _record(server, "instagram", posts[:6])
    _record(server, "instagram", posts[6:], continues=True, reached_end=True)
    held = save_dates.orders(memory)["instagram"]
    ids = [_entry(memory, u)["episode_id"] for u in posts]
    assert held["ids"] == ids and held["caught_up_at"]
    assert "list's own order" in git_log(memory) and porcelain(memory) == ""
    _record(server, "instagram", [posts[8]], continues=True, folder="Studio")
    assert save_dates.orders(memory)["instagram"]["ids"] == ids
    # Saved again: the site moves it to the top, and so does the next read.
    saved_lists.path().unlink()
    _record(server, "instagram", [posts[8], posts[0]])
    assert save_dates.orders(memory)["instagram"]["ids"][:2] == [ids[8], ids[0]]
    assert save_dates.orders(memory)["instagram"]["caught_up_at"] == held["caught_up_at"]


def test_a_list_already_whole_gains_its_order_from_one_read_and_its_old_saves_stay_old(reading):
    """The owner's memory today: read whole before the order was kept. One more read orders it; nothing turns new."""
    server, memory = reading
    _on("instagram")
    posts = [ig(f"2024-{m:02d}-10") for m in range(12, 0, -1)]
    _record(server, "instagram", posts, reached_end=True)
    (memory / save_dates.FILE).unlink()
    bank_index.invalidate()
    assert _urls(memory) == posts                                   # by the days in the posts' ids until then
    time.sleep(1.1)
    _record(server, "instagram", [posts[5], *posts[:5], *posts[6:]], reached_end=True)
    assert _urls(memory) == [posts[5], *posts[:5], *posts[6:]]
    assert all(r["day"] is None for r in saved_items.read(memory, SavedFilter())["items"])


def test_an_unreadable_order_file_is_no_order(reading):
    server, memory = reading
    _on("instagram")
    _record(server, "instagram", [ig("2024-01-01")])
    (memory / save_dates.FILE).write_text("{not json")
    assert save_dates.orders(memory) == {} and _urls(memory) == [ig("2024-01-01")]


# --- the other readers of "when was it saved" ------------------------------------------------------------------------


def test_every_reader_of_the_day_says_none_rather_than_the_reads(reading):
    server, memory = reading
    _on("instagram")
    posts = [ig(f"2024-{m:02d}-10") for m in range(12, 0, -1)]
    _record(server, "instagram", posts, reached_end=True)
    entry = _entry(memory, posts[0])
    page = entry["media_entity_id"]
    hit = saved_lookup.page_hit(memory, page)
    assert hit.day is None and "saved 20" not in saved_lookup.line(hit)
    held = markdown_parser.parse(memory / "episodes" / f"{entry['episode_id']}.md")
    assert "**Saved:**" not in held.body and held.frontmatter["posted"] == "2024-12-10"
    info = list_pages.groups(memory).lists["list-instagram-saved"]
    assert info.newest is None and [_entry(memory, u)["media_entity_id"] for u in posts] == list(info.members)
    # The source's own page still says when something last came in.
    assert channel_items.items(memory, "instagram")["latest"] == datetime.now(timezone.utc).date().isoformat()
    assert save_dates.said_stamp("instagram-saved", "2026-12-08T20:46:12+00:00") is None
    assert save_dates.said_stamp("instagram-saved", "2021-03-04") == "2021-03-04"
    assert save_dates.said_stamp("saved-link", "2026-12-08T20:46:12+00:00")


def test_sleep_takes_the_newest_saved_first(reading):
    server, memory = reading
    _on("instagram")
    posts = [ig(f"2024-{m:02d}-10") for m in range(12, 0, -1)]
    _record(server, "instagram", [{"url": u, "text": f"Post number {n} says something about clay."}
                                  for n, u in enumerate(posts)], reached_end=True)
    ids = [_entry(memory, u)["episode_id"] for u in posts]
    turn = history_index.take_turns(memory, per_day=3)
    assert sorted(p.rsplit("/", 1)[-1].removesuffix(".md") for p in turn.released) == sorted(ids[:3])
    bank_index.invalidate()
    ordered, _background = saved_order.order(memory, sorted(ids[:3]))
    assert ordered == ids[:3]

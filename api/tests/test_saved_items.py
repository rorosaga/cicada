"""G260 S2 — every save from every source, one filter: `saved_items.read` and `GET /saved/items`.

Every test builds a synthetic bank under tmp_path; nothing real is read.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, channel_items, saved_items
from api.services.saved_items import SavedFilter


def _write(path, fm: dict, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["---", *(f"{k}: {json.dumps(v)}" for k, v in fm.items()), "---", "", body]
    path.write_text("\n".join(lines), encoding="utf-8")


def _page(bank, entity_id, **fm):
    _write(bank / "entities" / f"{entity_id}.md", {"id": entity_id, "status": "active", "type": "media", **fm},
           "PAGE BODY THAT MUST NEVER TRAVEL")


@pytest.fixture(autouse=True)
def _no_words_index(monkeypatch):
    from api.services import search_index

    monkeypatch.setattr(search_index, "episodes_with_words", lambda memory_path, q: None)


@pytest.fixture
def bank(tmp_path):
    b = tmp_path / "memory"
    b.mkdir()
    # Instagram: three saves, filed in two of the site's collections ("Saved" is the stream, never a folder).
    _page(b, "ig-calm", name="A calm dashboard", origin="instagram-saved", folder="Saved",
          collections=["Saved", "Kitchen"], created="2026-11-28")
    _page(b, "ig-riso", name="Riso poster", origin="instagram-saved", folder="Saved",
          collections=["Saved", "Studio"], created="2026-11-27")
    _page(b, "ig-shelf", name="Kitchen shelf", origin="instagram-saved", folder="Saved",
          collections=["Saved", "kitchen"], created="2026-11-26")
    # X: one bookmark.
    _page(b, "x-thread", name="A thread on type", origin="x-bookmarks", folder="Bookmarks", created="2026-11-20",
          media={"url": "https://example.com/a-thread", "thumbnail": "https://example.com/a-thread.jpg"})
    # Chrome: one bookmark (no seen set, so the browser's pages are its list).
    _page(b, "bm-one", name="Bauhaus chair", origin="chrome-bookmark", created="2026-11-10")
    # Files & links: a link pasted in.
    _page(b, "link-one", name="Linen palette", origin="saved-link", created="2026-11-05")
    # Pinterest: an archived pin (hidden everywhere) and nothing else.
    _page(b, "pin-gone", name="Old pin", origin="pinterest", created="2026-11-01", status="archived")
    # Captured, never a save: a person page and a note episode.
    _page(b, "bob-example", type="person", name="Bob Example")
    _write(b / "episodes" / "ep_2026-11-02_001.md", {"id": "ep_2026-11-02_001", "origin": "apple-notes",
                                                     "title": "A note", "timestamp": "2026-11-02T08:00:00+00:00"})
    bank_index.invalidate()
    return b


def _ids(out):
    return [row["id"] for row in out["items"]]


def test_all_saves_lists_every_save_once_newest_first(bank):
    out = saved_items.read(bank, SavedFilter())
    assert _ids(out) == ["ig-calm", "ig-riso", "ig-shelf", "x-thread", "bm-one", "link-one"]
    assert out["all"] == out["total"] == out["within"] == 6
    assert {row["id"]: row["source"] for row in out["items"]}["x-thread"] == "x"
    by_id = {s["id"]: s for s in out["sources"]}
    assert by_id["instagram"]["count"] == 3 and by_id["instagram"]["mark"] == "instagram-saved"
    assert "pinterest" not in by_id          # only an archived pin: nothing to show
    assert [s["id"] for s in out["sources"]][0] == "instagram"   # the newest save leads
    assert out["streams"] == [] and out["folders"] == []          # chips only for a chosen source
    previews = {row["id"]: row.get("preview") for row in out["items"]}
    assert previews["x-thread"].startswith("/entities/x-thread/preview?v=") and previews["bm-one"] is None


def test_a_source_holds_what_its_own_page_lists(bank):
    for source in saved_items.read(bank, SavedFilter())["sources"]:
        mine = saved_items.read(bank, SavedFilter(source=source["id"]))
        page = channel_items.items(bank, source["channel"], limit=200)
        assert mine["total"] == source["count"] == page["all"]
        assert sorted(_ids(mine)) == sorted(_ids(page))


def test_a_source_offers_its_streams_and_folders(bank):
    out = saved_items.read(bank, SavedFilter(source="instagram"))
    assert _ids(out) == ["ig-calm", "ig-riso", "ig-shelf"]
    assert {s["id"]: s["count"] for s in out["streams"]}.get("instagram.saved") == 3
    # Folders fold case ("Kitchen" and "kitchen" are one), the biggest first; the stream's own list is no folder.
    assert out["folders"] == [{"name": "Kitchen", "count": 2}, {"name": "Studio", "count": 1}]


def test_a_folder_and_a_stream_narrow_the_grid(bank):
    kitchen = saved_items.read(bank, SavedFilter(source="instagram", folder="kitchen"))
    assert _ids(kitchen) == ["ig-calm", "ig-shelf"]
    assert kitchen["within"] == 2
    saved = saved_items.read(bank, SavedFilter(source="instagram", stream="instagram.saved"))
    assert saved["total"] == 3


def test_order_and_find(bank):
    assert _ids(saved_items.read(bank, SavedFilter(order="oldest")))[0] == "link-one"
    found = saved_items.read(bank, SavedFilter(q="poster"))
    assert _ids(found) == ["ig-riso"] and found["within"] == 6


def test_paging(bank):
    first = saved_items.read(bank, SavedFilter(), offset=0, limit=4)
    rest = saved_items.read(bank, SavedFilter(), offset=4, limit=4)
    assert _ids(first) + _ids(rest) == _ids(saved_items.read(bank, SavedFilter()))


@pytest.mark.parametrize("flt", [SavedFilter(source="no-such-source"), SavedFilter(stream="instagram.saved"),
                                 SavedFilter(source="instagram", stream="x.bookmarks"), SavedFilter(order="by-mood")])
def test_an_unknown_filter_is_refused(bank, flt):
    with pytest.raises(saved_items.UnknownFilter):
        saved_items.read(bank, flt)


def test_bodies_never_travel(bank):
    assert "NEVER TRAVEL" not in json.dumps(saved_items.read(bank, SavedFilter()))


@pytest.fixture
def client(bank, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setenv("CICADA_HOME", str(bank.parent / "home"))
    config.get_settings.cache_clear()
    yield TestClient(main.app)
    config.get_settings.cache_clear()


def test_route_answers_304s_and_moves_with_the_filter(client):
    first = client.get("/saved/items")
    assert first.status_code == 200 and len(first.json()["items"]) == 6
    etag = first.headers["etag"]
    assert client.get("/saved/items", headers={"If-None-Match": etag}).status_code == 304
    narrowed = client.get("/saved/items", params={"source": "instagram", "folder": "Studio"})
    assert narrowed.headers["etag"] != etag
    assert [r["id"] for r in narrowed.json()["items"]] == ["ig-riso"]


def test_route_404s_an_unknown_filter(client):
    assert client.get("/saved/items", params={"source": "nope"}).status_code == 404
    assert client.get("/saved/items", params={"order": "sideways"}).status_code == 404


# --------------------------------------------------------------------------- G260 S4: Graph › Map and Grid


def test_map_holds_the_same_set_as_the_grid_compact(bank):
    for flt in (SavedFilter(), SavedFilter(source="instagram"), SavedFilter(source="instagram", folder="kitchen"),
                SavedFilter(q="poster"), SavedFilter(order="oldest")):
        grid = saved_items.read(bank, flt, limit=200)
        out = saved_items.map_rows(bank, flt)
        assert _ids(out) == _ids(grid)
        assert out["total"] == grid["total"] and out["all"] == grid["all"] and out["sources"] == grid["sources"]
    row = {r["id"]: r for r in saved_items.map_rows(bank, SavedFilter())["items"]}["x-thread"]
    assert set(row) <= {"id", "title", "source", "day", "picture"}
    assert row["source"] == "x" and row["title"] == "A thread on type"
    assert row["picture"].startswith("/entities/x-thread/preview?v=")
    assert "picture" not in {r["id"]: r for r in saved_items.map_rows(bank, SavedFilter())["items"]}["bm-one"]


def test_map_never_carries_a_body_or_a_provider_url(bank):
    text = json.dumps(saved_items.map_rows(bank, SavedFilter()))
    assert "NEVER TRAVEL" not in text and "https://" not in text


def test_map_refuses_an_unknown_filter(bank):
    with pytest.raises(saved_items.UnknownFilter):
        saved_items.map_rows(bank, SavedFilter(source="no-such-source"))


def test_map_route_answers_304s_and_404s(client):
    first = client.get("/saved/map")
    assert first.status_code == 200 and len(first.json()["items"]) == 6
    assert client.get("/saved/map", headers={"If-None-Match": first.headers["etag"]}).status_code == 304
    assert client.get("/saved/map", params={"source": "instagram"}).headers["etag"] != first.headers["etag"]
    assert client.get("/saved/map", headers={"If-None-Match": client.get("/saved/items").headers["etag"]}).status_code == 200
    assert client.get("/saved/map", params={"source": "nope"}).status_code == 404


def test_by_look_puts_like_next_to_like_then_the_rest_newest(bank, monkeypatch):
    from api.services import image_index

    monkeypatch.setattr(image_index, "look_order", lambda memory_path: ("s1", {"bm-one": 0, "ig-shelf": 1, "x-thread": 2}))
    out = saved_items.read(bank, SavedFilter(order="look"))
    assert _ids(out) == ["bm-one", "ig-shelf", "x-thread", "ig-calm", "ig-riso", "link-one"]
    assert _ids(saved_items.map_rows(bank, SavedFilter(order="look"))) == _ids(out)
    assert saved_items.order_stamp(bank, "look") == "s1" and saved_items.order_stamp(bank, "newest") == ""


def test_look_order_is_an_angle_on_the_pictures_main_plane(tmp_path, monkeypatch):
    import numpy as np
    from api.services import image_index

    angles = [0.1, 2.0, 0.2, 2.1, -1.5, -1.4]
    x = np.array([[np.cos(a), np.sin(a), 0.01 * i] for i, a in enumerate(angles)], dtype=np.float32)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    ids = [f"s{i}" for i in range(len(angles))]
    space = image_index._Space(ids, [f"h{i}" for i in ids], [""] * 6, x, x.mean(axis=0), {e: i for i, e in enumerate(ids)})
    (tmp_path / "index").mkdir()
    monkeypatch.setattr(image_index, "_db", lambda memory_path: tmp_path / "index" / "x.db")
    (tmp_path / "index" / "x.db").write_bytes(b"")

    class Conn:
        def close(self):
            pass

    monkeypatch.setattr(image_index, "_connect", lambda memory_path: Conn())
    monkeypatch.setattr(image_index, "_space", lambda conn, memory_path, name: space)
    image_index._LOOK_ORDERS.clear()
    stamp, place = image_index.look_order(tmp_path)
    order = sorted(place, key=place.get)
    # Pictures at nearby angles sit together, whichever end of the wheel the order starts from.
    pos = {e: order.index(e) for e in ids}
    for a, b in (("s0", "s2"), ("s1", "s3"), ("s4", "s5")):
        assert abs(pos[a] - pos[b]) == 1

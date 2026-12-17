"""Look-alikes (G260 S3): ``image_index.neighbours`` and its one body on both doors (``look_alikes.find`` behind
``GET /sources/saved/{id}/like`` and ``cicada_find_saved``).

Synthetic saves only. The index tables are written directly with hand-made vectors (no encoder runs): "red" saves
point one way, "blue" another, so a red save's look-alikes are the red ones.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from api.services import image_index, look_alikes, mcp_tools

DIM = 8
AXES = {"red": 0, "blue": 1, "green": 2, "stock": 3}


def _vec(colour: str, salt: int) -> np.ndarray:
    rng = np.random.default_rng(salt)
    v = rng.standard_normal(DIM).astype(np.float32) * 0.2
    v[7] += 0.6   # what every save shares (the space's mean direction)
    v[AXES[colour]] += 1.0
    return v / np.linalg.norm(v)


def _page(bank: Path, stem: str, *, url: str, type_: str = "media", status: str = "active") -> None:
    (bank / "entities" / f"{stem}.md").write_text(
        f"---\nname: {stem.replace('-', ' ').title()}\ntype: {type_}\nstatus: {status}\nurl: {url}\n---\n\nA save.\n")


def _table(conn, name: str, rows: list[tuple[str, dict, str, np.ndarray]]) -> None:
    conn.execute(f"CREATE VIRTUAL TABLE vec_{name} USING vec0(embedding float[{DIM}] distance_metric=cosine)")
    conn.execute(f"CREATE TABLE meta_{name} (rowid INTEGER PRIMARY KEY, text TEXT, metadata TEXT, key TEXT, hash TEXT)")
    for i, (key, meta, h, vec) in enumerate(rows, start=1):
        conn.execute(f"INSERT INTO meta_{name}(rowid, text, metadata, key, hash) VALUES (?, ?, ?, ?, ?)",
                     (i, key, json.dumps(meta), key, h))
        conn.execute(f"INSERT INTO vec_{name}(rowid, embedding) VALUES (?, ?)", (i, vec.astype(np.float32).tobytes()))


#: stem -> (url, picture colour or None, words colour); picture hashes default to the stem.
SAVES = {
    "red-one": ("https://video.example/1", "red", "red"),
    "red-two": ("https://video.example/2", "red", "red"),
    "red-three": ("https://code.example/a", "red", "red"),
    "red-again": ("https://video.example/1", "red", "red"),          # another page of red-one's link
    "red-dropped": ("https://video.example/9", "red", "red"),
    "blue-one": ("https://video.example/3", "blue", "blue"),
    "blue-two": ("https://social.example/p/4", "blue", "blue"),
    "green-one": ("https://video.example/5", "green", "green"),
    "green-two": ("https://video.example/6", "green", "green"),
    "words-red": ("https://social.example/p/7", None, "red"),
    "words-red-2": ("https://social.example/p/8", None, "red"),
    "words-blue": ("https://social.example/p/11", None, "blue"),
    "stock-a": ("https://social.example/p/12", "stock", "stock"),     # a site's placeholder picture and stock title
    "stock-b": ("https://social.example/p/13", "stock", "stock"),
    "stock-c": ("https://social.example/p/14", "stock", "stock"),
}


@pytest.fixture
def bank(tmp_path, monkeypatch):
    b = tmp_path / "bank"
    (b / "entities").mkdir(parents=True)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    for stem, (url, _pic, _words) in SAVES.items():
        _page(b, stem, url=url, status="dropped" if stem == "red-dropped" else "active")
    _page(b, "a-person", url="", type_="person")
    image_index._SPACES.clear()
    conn = image_index._connect(b)
    pictures, words = [], []
    for n, (stem, (url, pic, wcol)) in enumerate(SAVES.items()):
        if pic:
            h = "stockpic" if pic == "stock" else f"h-{stem}"
            pictures.append((f"preview:{stem}", {"source": "preview", "entity_id": stem,
                                                 "thumb": f"/entities/{stem}/preview?v=1"}, h, _vec(pic, n)))
        h = "stocktext" if wcol == "stock" else f"t-{stem}"
        words.append((stem, {"entity_id": stem, "type": "media"}, h, _vec(wcol, 100 + n)))
    words.append(("a-person", {"entity_id": "a-person", "type": "person"}, "t-person", _vec("red", 999)))
    _table(conn, "images", pictures)
    _table(conn, "entities", words)
    conn.execute("CREATE TABLE IF NOT EXISTS index_meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT OR REPLACE INTO index_meta(key, value) VALUES ('serving:images', 'images')")
    conn.commit()
    conn.close()
    yield b
    image_index._SPACES.clear()


def _ids(got):
    return [i["entity_id"] for i in got["items"]]


def test_a_save_with_a_picture_finds_the_saves_that_look_like_it_and_nothing_unlike(bank):
    got = image_index.neighbours(bank, "red-one", 8)
    assert got["basis"] == "picture"
    assert set(_ids(got)) == {"red-two", "red-three"}, "the red ones only: never itself, its other page, a dropped page"
    assert all(i["score"] >= image_index.NEIGHBOUR_LIFT_MIN for i in got["items"])
    assert got["items"][0]["thumb"].startswith("/entities/")
    assert [i["score"] for i in got["items"]] == sorted((i["score"] for i in got["items"]), reverse=True)


def test_without_a_picture_it_matches_by_words_and_never_a_page_that_is_not_a_save(bank):
    got = image_index.neighbours(bank, "words-red", 8)
    assert got["basis"] == "words"
    assert "words-red-2" in _ids(got) and "a-person" not in _ids(got)
    assert not {"blue-one", "blue-two", "words-blue"} & set(_ids(got))


def test_a_placeholder_picture_is_no_look_and_a_stock_title_no_words(bank):
    # Three different links sharing one picture: a site's stand-in, never a neighbour and never a basis.
    assert not {"stock-a", "stock-b", "stock-c"} & set(_ids(image_index.neighbours(bank, "blue-two", 8)))
    got = image_index.neighbours(bank, "stock-a", 8)
    assert got == {"basis": None, "items": []}


def test_the_same_picture_under_another_link_is_not_a_look_alike(bank):
    conn = image_index._connect(bank)
    v = np.frombuffer(conn.execute("SELECT v.embedding FROM vec_images v JOIN meta_images m ON m.rowid = v.rowid "
                                   "WHERE m.key = 'preview:green-one'").fetchone()[0], dtype=np.float32)
    rowid = conn.execute("SELECT rowid FROM meta_images WHERE key = 'preview:green-two'").fetchone()[0]
    conn.execute("DELETE FROM vec_images WHERE rowid = ?", (rowid,))
    conn.execute("INSERT INTO vec_images(rowid, embedding) VALUES (?, ?)", (rowid, (v * 1.0001).tobytes()))
    conn.commit()
    conn.close()
    assert "green-two" not in _ids(image_index.neighbours(bank, "green-one", 8))


def test_the_space_is_read_again_when_a_row_changes(bank):
    assert "blue-two" in _ids(image_index.neighbours(bank, "blue-one", 8))
    conn = image_index._connect(bank)
    rowid = conn.execute("SELECT rowid FROM meta_images WHERE key = 'preview:blue-two'").fetchone()[0]
    conn.execute("DELETE FROM vec_images WHERE rowid = ?", (rowid,))
    conn.execute("INSERT INTO vec_images(rowid, embedding) VALUES (?, ?)", (rowid, _vec("green", 77).tobytes()))
    conn.execute("UPDATE meta_images SET hash = 'h-new' WHERE rowid = ?", (rowid,))
    conn.commit()
    conn.close()
    assert "blue-two" not in _ids(image_index.neighbours(bank, "blue-one", 8))


def test_no_index_and_an_unknown_save(bank, tmp_path):
    empty = tmp_path / "empty"
    (empty / "entities").mkdir(parents=True)
    _page(empty, "lonely", url="https://x.example/1")
    assert image_index.neighbours(empty, "lonely", 8) == {"basis": None, "items": []}
    for bad in ("nope", "a-person", "red-dropped", "../red-one", ""):
        with pytest.raises(look_alikes.NotASave):
            look_alikes.find(bank, bad)


def test_the_body_names_each_look_alike_for_the_card(bank):
    got = look_alikes.find(bank, "red-one", 1)
    assert got["of"] == "red-one" and got["basis"] == "picture" and len(got["items"]) == 1
    item = got["items"][0]
    assert set(item) == {"id", "title", "url", "site", "picture", "score"}
    assert item["site"] in {"video.example", "code.example"} and item["picture"].startswith("/entities/")


def _ctx(bank):
    return mcp_tools.ToolContext(memory_path=lambda: bank, session_id="ses_like", harness="claude-code")


def test_the_tool_reads_the_same_body_and_refuses_what_is_no_save(bank):
    out = mcp_tools.find_saved(_ctx(bank), "red-one", 8)
    assert "by its picture" in out and "page `red-two`" in out and "page `blue-one`" not in out
    assert out.data == look_alikes.find(bank, "red-one", 8)
    assert "by its words" in mcp_tools.find_saved(_ctx(bank), "words-red")
    assert mcp_tools.find_saved(_ctx(bank), "stock-a").startswith("Nothing to compare yet")
    assert mcp_tools.find_saved(_ctx(bank), "nope").code == "not_found"
    assert mcp_tools.find_saved(_ctx(bank), "").code == "invalid_arguments"


def test_the_tool_is_on_stdio_and_the_device_door_never_remote():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcp"))
    from api.remote import catalog
    from api.services import cli_map, tool_door

    import server

    assert "cicada_find_saved" in {t["name"] for t in server.TOOLS}
    assert "cicada_find_saved" in catalog.NEVER_REMOTE
    assert "cicada_find_saved" not in catalog.READ_TOOLS
    assert "cicada_find_saved" in tool_door.DISPATCH
    assert cli_map.by_tool()["cicada_find_saved"].command == ("saved", "like")


def test_the_route(bank, monkeypatch):
    from api import config, main

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    try:
        c = TestClient(main.app)
        r = c.get("/sources/saved/red-one/like", params={"k": 5})
        assert r.status_code == 200 and r.json() == look_alikes.find(bank, "red-one", 5)
        assert c.get("/sources/saved/a-person/like").status_code == 404
        assert c.get("/sources/saved/red-one/like", params={"k": 99}).status_code == 422
    finally:
        config.get_settings.cache_clear()


# --------------------------------------------------------------------------- G260 S8: search by words and by picture


def _query(colour: str):
    """A stand-in text encoder: every query lands where ``colour``'s saves sit."""
    axis = np.zeros(DIM, dtype=np.float32)
    axis[AXES[colour]] = 1.0
    return lambda texts, is_query=False: np.stack([axis] * len(texts))


def _picture_embedder(colour: str):
    return (lambda blobs: np.stack([_vec(colour, 6000)] * len(blobs))), "test-model"


def test_a_text_query_finds_saves_by_how_they_look_and_what_they_say(bank):
    got = image_index.search_saves(bank, "anything", 8, embed_fn=_query("blue"))
    ids = _ids(got)
    assert {"blue-one", "blue-two"} <= set(ids)
    assert "words-blue" in ids, "a save with no picture is found by its words"
    assert not {"red-one", "green-one", "a-person", "red-dropped"} & set(ids)
    assert not {"stock-a", "stock-b", "stock-c"} & set(ids), "a site's placeholder is never a hit"
    by_id = {i["entity_id"]: i for i in got["items"]}
    assert by_id["blue-one"]["via"] == ["picture", "words"] and by_id["words-blue"]["via"] == ["words"]
    assert [i["score"] for i in got["items"]] == sorted((i["score"] for i in got["items"]), reverse=True)


def test_a_text_query_that_nothing_matches_shows_nothing(bank):
    assert image_index.search_saves(bank, "   ", 8, embed_fn=_query("blue")) == {"items": []}
    broken = lambda texts, is_query=False: np.full((len(texts), DIM), np.nan, dtype=np.float32)  # noqa: E731
    assert image_index.search_saves(bank, "no vector", 8, embed_fn=broken) == {"items": []}


def test_a_text_query_with_no_text_model_here_finds_nothing_and_fetches_nothing(bank):
    # No embed_fn and no model stamp in the index: the query is never embedded, so never a download or a network call.
    assert image_index.search_saves(bank, "blue", 8) == {"items": []}


def test_a_picture_finds_the_saves_that_look_like_it_across_sources(bank):
    got = image_index.search_saves_by_picture(bank, b"png-bytes", 8, embedder=_picture_embedder("red"))
    assert got["basis"] == "picture"
    assert {"red-one", "red-two", "red-three"} <= set(_ids(got))
    assert not {"blue-one", "green-one", "stock-a", "red-dropped", "a-person"} & set(_ids(got))
    # another page of one link counts once
    assert not {"red-one", "red-again"} <= set(_ids(got))


def test_a_picture_with_no_encoder_or_one_that_cannot_read_it_says_why_and_writes_nothing(bank):
    assert image_index.search_saves_by_picture(bank, b"x", 8, embedder=None) == {
        "basis": None, "items": [], "unavailable": "picture_model"}
    bad = (lambda blobs: np.full((len(blobs), DIM), np.nan, dtype=np.float32)), "m"
    assert image_index.search_saves_by_picture(bank, b"x", 8, embedder=bad)["unavailable"] == "unreadable"
    before = {p: p.stat().st_mtime_ns for p in bank.rglob("*") if p.is_file()}
    image_index.search_saves_by_picture(bank, b"x", 8, embedder=_picture_embedder("blue"))
    assert before == {p: p.stat().st_mtime_ns for p in bank.rglob("*") if p.is_file()}


def test_the_search_body_names_each_save_and_says_what_matched(bank):
    got = look_alikes.search(bank, "q", None, 3, embed_fn=_query("red"))
    assert got["by"] == "words" and 0 < len(got["items"]) <= 3
    assert set(got["items"][0]) == {"id", "title", "url", "site", "picture", "score", "via"}
    got = look_alikes.search(bank, None, b"png", 3, embedder=_picture_embedder("green"))
    assert got["by"] == "picture" and {i["id"] for i in got["items"]} >= {"green-one", "green-two"}
    assert look_alikes.search(bank, None, b"png", 3, embedder=None)["unavailable"] == "picture_model"


def test_the_tool_finds_by_words_or_picture_and_wants_exactly_one_ask(bank, monkeypatch):
    import base64

    from api.services import entity_picture

    ctx = _ctx(bank)
    assert mcp_tools.find_saved(ctx, None).code == "invalid_arguments"
    assert mcp_tools.find_saved(ctx, "red-one", 8, "words").code == "invalid_arguments"
    real = image_index.search_saves
    monkeypatch.setattr(image_index, "search_saves", lambda mp, q, k, embed_fn=None: real(mp, q, k, embed_fn=embed_fn or _query("blue")))
    out = mcp_tools.find_saved(ctx, None, 8, "something blue")
    assert "those words" in out and "page `blue-one`" in out and "by picture and words" in out
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode()
    assert entity_picture.sniff(base64.b64decode(png)) is not None
    monkeypatch.setattr(image_index, "default_embedder", lambda: _picture_embedder("green"))
    out = mcp_tools.find_saved(ctx, None, 8, None, None, png)
    assert "that picture" in out and "page `green-one`" in out
    monkeypatch.setattr(image_index, "default_embedder", lambda: None)
    assert mcp_tools.find_saved(ctx, None, 8, None, None, png).code == "unavailable"
    assert mcp_tools.find_saved(ctx, None, 8, None, None, base64.b64encode(b"not a picture").decode()).startswith("Can't search with it")


def test_the_saved_find_route_takes_words_or_a_picture_by_post(bank, monkeypatch):
    import base64

    from api import config, main

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    real = image_index.search_saves
    monkeypatch.setattr(image_index, "search_saves", lambda mp, q, k, embed_fn=None: real(mp, q, k, embed_fn=embed_fn or _query("red")))
    monkeypatch.setattr(image_index, "default_embedder", lambda: _picture_embedder("blue"))
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode()
    try:
        c = TestClient(main.app)
        r = c.post("/saved/find", json={"q": "red things"})
        assert r.status_code == 200 and r.json()["by"] == "words" and {"red-two", "red-three"} <= {i["id"] for i in r.json()["items"]}
        r = c.post("/saved/find", json={"image_base64": png, "k": 5})
        assert r.status_code == 200 and r.json()["by"] == "picture" and "blue-one" in {i["id"] for i in r.json()["items"]}
        assert c.post("/saved/find", json={}).status_code == 400
        assert c.post("/saved/find", json={"q": "a", "image_base64": png}).status_code == 400
        assert c.post("/saved/find", json={"image_base64": "!!"}).status_code == 400
        assert c.post("/saved/find", json={"image_base64": base64.b64encode(b"text").decode()}).status_code == 400
    finally:
        config.get_settings.cache_clear()

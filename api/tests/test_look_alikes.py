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

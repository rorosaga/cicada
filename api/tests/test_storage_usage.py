"""Settings → Storage (owner 2026-12-05): what Cicada takes on this computer, measured off the loop, served at once.

Invented folders and sizes only.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from api.services import auth, storage_usage as su


def _put(root: Path, rel: str, size: int) -> Path:
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x" * size)
    return f


@pytest.fixture
def layout(tmp_path, monkeypatch):
    home = tmp_path / "cicada-home"
    root = tmp_path / "memory"
    monkeypatch.setenv("CICADA_HOME", str(home))
    monkeypatch.setenv("HOME", str(tmp_path / "person"))
    (tmp_path / "person" / "Library" / "Caches").mkdir(parents=True)
    _put(tmp_path / "person" / "Library" / "Caches", "big.bin", 400_000)
    # The legacy bank is the root itself; a second bank lives under banks/.
    _put(root, "entities/alpha-project.md", 40_000)
    _put(root, "entities/alpha-project.claims.jsonl", 20_000)
    _put(root, "hubs/topic-example.md", 8_000)
    _put(root, "episodes/ep_one.md", 30_000)
    _put(root, "assets/captures/shot.png", 16_000)
    _put(root, "inbox/q.yaml", 4_000)
    _put(root, ".git/objects/pack/p.pack", 50_000)
    _put(root, "search_index.db", 24_000)
    _put(root, "vector_index.db", 60_000)
    _put(root, ".trash/old-bank/entities/x.md", 12_000)
    (root / "banks.yaml").write_text(
        "active: second\nbanks:\n  first:\n    legacy: true\n    created: '2026-01-01'\n"
        "  second:\n    legacy: false\n    created: '2026-02-01'\n")
    second = root / "banks" / "second"
    _put(second, "entities/bob-example.md", 10_000)
    _put(second, "episodes/ep_two.md", 6_000)
    _put(second, ".git/objects/x", 9_000)
    _put(home, "logos/second/a.png", 5_000)
    (home / "logos" / "second" / "meta.lock").write_text("")
    (home / "logos" / "second" / ".rule").write_text("2")
    _put(home, "previews/second/b.jpg", 7_000)
    _put(home, "models/encoder/weights.bin", 300_000)
    _put(home, "traces/2026-12-01/sealed.bin", 11_000)
    _put(home, "pictures/second/contacts/c.jpg", 3_000)
    _put(home, "pictures/second/people/p.jpg", 2_000)
    _put(home, "logs/backend.log", 9_000)
    _put(home, "mystery/thing.bin", 4_000)
    # A link out of the home is never followed.
    (home / "outside").symlink_to(tmp_path / "person" / "Library")
    su.forget_cache()
    yield root, home, second
    su.forget_cache()


def _rows(body: dict) -> dict[str, int]:
    return {r["id"]: r["bytes"] for r in body["rows"]}


def test_every_category_is_measured_and_the_total_adds_up(layout):
    root, home, second = layout
    body = su.measure(root, home)
    rows = _rows(body)
    assert rows["logos"] >= 5_000 and rows["previews"] >= 7_000
    assert rows["search_model"] >= 300_000 and rows["traces"] >= 11_000
    assert rows["faces"] >= 3_000 and rows["people_pictures"] >= 2_000
    assert rows["word_index"] >= 24_000 and rows["meaning_index"] >= 50_000
    assert rows["backups"] >= 12_000 and rows["logs"] >= 9_000 and rows["other"] >= 4_000
    banks = {b["name"]: {r["id"]: r["bytes"] for r in b["rows"]} for b in body["banks"]}
    assert set(banks) == {"first", "second"}
    first = banks["first"]
    # The legacy bank is the root: the other bank, the put-aside banks and the registry are not its own.
    assert first["pages"] >= 48_000 and first["claims"] >= 20_000 and first["pages"] < 80_000
    assert first["conversations"] >= 30_000 and first["git"] >= 50_000 and first["bank_files"] >= 16_000
    assert banks["second"]["pages"] >= 10_000 and banks["second"]["git"] >= 9_000
    assert body["totalBytes"] == sum(g["bytes"] for g in body["groups"])
    # A bank's total is its own rows, each in its bar segment: the banks add up to those segments' bank shares.
    groups = {g["id"]: g["bytes"] for g in body["groups"]}
    bank_media = sum(r["bytes"] for b in body["banks"] for r in b["rows"] if r["group"] == "media")
    assert sum(b["bytes"] for b in body["banks"]) == groups["memory"] + groups["history"] + bank_media
    for b in body["banks"]:
        assert b["bytes"] == sum(r["bytes"] for r in b["rows"])
    assert [g["id"] for g in body["groups"]] == [g for g, _ in su.GROUPS]


def test_library_is_never_measured_and_no_name_leaves(layout, monkeypatch):
    root, home, _ = layout
    # Even a home that names ~/Library through a link never counts it.
    body = su.measure(root, home)
    assert body["totalBytes"] < 400_000 + 200_000 + 300_000
    text = json.dumps(body)
    for name in ("alpha-project", "bob-example", "ep_one", "weights.bin", "backend.log", "mystery", str(home), str(root)):
        assert name not in text
    # And a CICADA_HOME placed inside ~/Library would still not be walked into the person's other folders.
    assert su._size(Path(str(home)) / "outside") == 0  # noqa: SLF001


def test_the_snapshot_answers_at_once_then_in_place(layout):
    root, home, _ = layout
    first = su.snapshot(root, home=home)
    assert first["measuring"] is True or first["measuredAt"] is not None   # never waits on the walk
    if (worker := su._CACHE.worker) is not None:  # noqa: SLF001
        worker.join()   # no deadline of our own: a loaded Mac took longer than the old 10 s
    second = su.snapshot(root, home=home)
    assert second["measuredAt"] is not None and second["totalBytes"] > 0
    # Kept on disk: a fresh process opens on the last numbers.
    su.forget_cache()
    third = su.snapshot(root, home=home, fresh_seconds=3600)
    assert third["totalBytes"] == second["totalBytes"]


def test_clear_empties_only_a_disposable_cache_and_keeps_its_locks(layout):
    root, home, _ = layout
    freed = su.clear("logos", root, root / "banks" / "second", home=home)
    assert freed >= 5_000
    assert not (home / "logos" / "second" / "a.png").exists()
    assert (home / "logos" / "second" / "meta.lock").exists() and (home / "logos" / "second" / ".rule").exists()
    for kind in ("traces", "search_model", "faces", "media", "pages", "git", "meaning_index", "backups"):
        with pytest.raises(su.ClearRefused):
            su.clear(kind, root, root, home=home)
    assert (home / "traces" / "2026-12-01" / "sealed.bin").exists()


def test_the_word_index_clear_removes_every_banks_file(layout, monkeypatch):
    root, home, second = layout
    from api.services import search_index

    monkeypatch.setattr(search_index, "rebuild_fresh", lambda path: 0)
    _put(second, "search_index.db", 8_000)
    freed = su.clear("word_index", root, second, home=home)
    assert freed >= 32_000
    assert not (root / "search_index.db").exists() and not (second / "search_index.db").exists()
    assert (root / "vector_index.db").exists()


def test_the_apps_own_numbers_are_posted_never_measured(layout):
    root, home, _ = layout
    assert "app_caches" not in _rows(su.measure(root, home))
    su.set_app(1_000, 2_000, home=home)
    rows = _rows(su.measure(root, home))
    assert rows["app_caches"] == 1_000 and rows["app_support"] == 2_000


def test_the_route_serves_an_etag_and_a_304(layout, monkeypatch):
    from fastapi.testclient import TestClient

    from api import config, main

    root, home, _ = layout
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    config.get_settings.cache_clear()
    try:
        client = TestClient(main.app)
        su.forget_cache()
        su._run(root, home)  # noqa: SLF001 - measured before the read, so the answer is stable
        r = client.get("/storage")
        assert r.status_code == 200 and r.headers["ETag"]
        assert r.json()["totalBytes"] > 0
        again = client.get("/storage", headers={"If-None-Match": r.headers["ETag"]})
        assert again.status_code == 304
        assert client.post("/storage/clear", json={"kind": "traces"}).status_code == 422
        assert client.post("/storage/clear", json={"kind": "previews"}).json()["freedBytes"] >= 7_000
        assert client.put("/storage/app", json={"caches": 5, "support": 6}).json() == {"ok": True}
    finally:
        config.get_settings.cache_clear()


def test_only_the_servers_own_token_reads_it():
    for method in ("GET", "POST", "PUT"):
        assert auth._master_only("/storage", method)  # noqa: SLF001
        assert auth._master_only("/storage/clear", method)  # noqa: SLF001

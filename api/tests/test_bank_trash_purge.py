"""Ruling 98 (2) for a deleted bank (G139): `.trash/<name>-<stamp>` is kept 30 days from the move, listed in Recently
Deleted, emptied by the same daily pass, and at once by Delete All. A bank still in the registry is never touched.
Invented values only."""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_registry, bank_trash, hard_delete

MOVED = datetime(2026, 11, 1, 10, 0, 0, tzinfo=timezone.utc)
DAY_29 = date(2026, 11, 30)
DAY_30 = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path / "root"))
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


def _root(tmp_path):
    root = tmp_path / "root"
    bank_registry.scaffold_bank(root)
    bank_registry.create_bank(root, "Scratch")
    (root / "banks" / "scratch" / "entities" / "alpha-project.md").write_text("---\ntype: project\n---\nsome words", encoding="utf-8")
    return root


def _trashed(root, name="scratch"):
    dst = bank_registry.trash_bank(root, name, now=MOVED)
    (dst.parent / f"{dst.name}.numbers.json").write_text("{}", encoding="utf-8")
    return dst


def test_a_trashed_bank_is_listed_with_name_size_and_day(tmp_path):
    root = _root(tmp_path)
    dst = _trashed(root)
    [row] = bank_trash.rows(root, today=date(2026, 11, 10))
    assert row["id"] == "bank_" + dst.name and row["kind"] == "bank" and row["state"] == "deleted"
    assert row["title"] == "scratch" and row["day"] == "2026-11-01" and row["days_left"] == 21
    assert row["counts"]["bytes"] > 0
    assert str(tmp_path) not in repr(row), "no absolute path on the wire"


def test_not_purged_on_day_29_purged_on_day_30(tmp_path):
    root = _root(tmp_path)
    dst = _trashed(root)
    assert bank_trash.due(root, today=DAY_29) is False
    assert bank_trash.purge(root, expired=True, today=DAY_29) == 0 and dst.exists()
    assert bank_trash.due(root, today=DAY_30) is True
    assert bank_trash.purge(root, expired=True, today=DAY_30) == 1
    assert not dst.exists() and not (dst.parent / f"{dst.name}.numbers.json").exists(), "its parked number vault goes too"
    assert bank_trash.rows(root) == []


def test_only_the_expired_one_goes(tmp_path):
    root = _root(tmp_path)
    old = _trashed(root)
    bank_registry.create_bank(root, "Fresh")
    fresh = bank_registry.trash_bank(root, "fresh", now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    assert bank_trash.purge(root, expired=True, today=DAY_30) == 1
    assert not old.exists() and fresh.exists()


def test_never_touches_a_bank_in_the_registry_or_what_is_not_a_trashed_bank(tmp_path):
    root = _root(tmp_path)
    dst = _trashed(root)
    stray = root / ".trash" / "notes.txt"
    stray.write_text("x", encoding="utf-8")
    odd = root / ".trash" / "scratch-not-a-stamp"
    odd.mkdir()
    link = root / ".trash" / "scratch-20260101T000000Z"
    link.symlink_to(root / "banks")
    bank_trash.purge(root, today=DAY_30)
    assert not dst.exists() and stray.exists() and odd.exists()
    assert (root / "banks").is_dir() and (root / "banks.yaml").exists(), "a symlink is never followed"
    assert (root / "entities").is_dir(), "the legacy bank is untouched"


def test_a_registered_bank_whose_folder_is_a_trash_entry_is_skipped(tmp_path, monkeypatch):
    root = _root(tmp_path)
    dst = _trashed(root)
    monkeypatch.setattr(bank_registry, "load_registry", lambda r: {"banks": {"x": {}}})
    monkeypatch.setattr(bank_registry, "bank_dir", lambda r, n: dst)
    assert bank_trash.purge(root, today=DAY_30) == 0 and dst.exists()


def test_delete_all_empties_the_trash_at_once_and_the_daily_pass_only_the_expired(tmp_path, monkeypatch):
    root = _root(tmp_path)
    bank_registry.create_bank(root, "Fresh")
    old = _trashed(root)
    fresh = bank_registry.trash_bank(root, "fresh")        # moved just now
    mp = bank_registry.bank_dir(root, "default")
    monkeypatch.setattr(hard_delete, "_RUNNER", hard_delete.threading.Lock())
    # the daily pass: only what is past 30 days
    assert hard_delete.start(mp, None, expired=True, root=root)
    _wait()
    assert not old.exists() and fresh.exists()
    # Delete All: everything, now
    assert hard_delete.start(mp, None, root=root)
    _wait()
    assert not fresh.exists() and bank_trash.rows(root) == []


def _wait():
    for _ in range(100):
        if not hard_delete.running():
            return
        time.sleep(0.05)
    raise AssertionError("emptying did not finish")


def test_routes_list_a_trashed_bank_and_delete_all_and_delete_now_empty_it(tmp_path):
    root = _root(tmp_path)
    bank_registry.create_bank(root, "Fresh")
    client = TestClient(main.app)
    assert client.delete("/banks/scratch").status_code == 200
    assert client.delete("/banks/fresh").status_code == 200
    entries = client.get("/recently-deleted").json()["entries"]
    banks = [e for e in entries if e["kind"] == "bank"]
    assert {e["title"] for e in banks} == {"scratch", "fresh"} and all(e["days_left"] == 30 for e in banks)
    one = banks[0]
    assert client.post(f"/recently-deleted/{one['id']}/delete-now").status_code == 202
    _wait()
    left = [e for e in client.get("/recently-deleted").json()["entries"] if e["kind"] == "bank"]
    assert len(left) == 1 and left[0]["id"] != one["id"]
    assert client.post("/recently-deleted/bank_nope-20260101T000000Z/delete-now").status_code == 404
    assert client.post("/recently-deleted/empty").status_code == 202
    _wait()
    assert [e for e in client.get("/recently-deleted").json()["entries"] if e["kind"] == "bank"] == []
    assert not any((root / ".trash").iterdir())
    assert (root / "banks.yaml").exists() and (root / "entities").is_dir()

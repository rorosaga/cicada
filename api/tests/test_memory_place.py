"""G278: what Cicada keeps beside a memory follows it when its folder moves or is renamed; a copy takes nothing."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from api.services import (bank_registry, continuity_sessions, delete_tombstone, embedding_models, header_snapshot,
                          memory_place, recently_deleted, saved_join, sleep_local, source_edits, sync_publish)
from api.services.connectors import tier2

ACCOUNT_HOME = memory_place._account_home


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("CICADA_HOME", str(folder))
    return folder


@pytest.fixture
def root(tmp_path, home) -> Path:
    root = tmp_path / "checkout" / "memory"
    root.mkdir(parents=True)
    bank_registry.create_bank(root, "alpha")
    bank_registry.activate_bank(root, "alpha")
    bank_registry.ensure_bank_ids(root)
    return root


def _stores(bank: Path) -> dict[str, Path]:
    """Every kind of name a store gives a bank's file, asked of the stores themselves."""
    return {
        "tombstones": delete_tombstone._file(bank),
        "recently_deleted": recently_deleted._file(bank),
        "sync": sync_publish.bank_dir(bank, create=False) / "purged.json",
        "sleep": sleep_local.bank_dir(bank, create=False) / "run.json",
        "cursor": tier2._cursor_path("github", bank),
        "continuity": sleep_local.cicada_home() / "continuity" / f"{continuity_sessions.bank_file_id(bank)}.index.json",
    }


def _fill(bank: Path, word: str) -> None:
    for name, path in _stores(bank).items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({name: word}))


def _held(bank: Path) -> dict[str, str]:
    return {name: json.loads(path.read_text())[name] for name, path in _stores(bank).items() if path.exists()}


def test_everything_follows_a_memory_that_moved(root, home, tmp_path):
    bank = bank_registry.bank_dir(root, "alpha")
    _fill(bank, "kept")
    embedding_models.set_bank_choice(bank, "a-model")
    since = saved_join.since_for(bank, "2026-01-02T00:00:00Z")
    snapshot = header_snapshot.path_for(bank)
    snapshot.parent.mkdir(parents=True)
    snapshot.write_bytes(b"headers")
    assert memory_place.at_start(root) == 0
    new = tmp_path / "cicada" / "memory"
    new.parent.mkdir()
    root.rename(new)
    moved = bank_registry.bank_dir(new, "alpha")
    assert _held(moved) == {}                       # the bug: nothing Cicada kept was found at the new place
    assert memory_place.at_start(new) == len(_stores(moved)) + 2
    assert set(_held(moved).values()) == {"kept"} and len(_held(moved)) == len(_stores(moved))
    assert embedding_models.bank_choice(moved) == "a-model"
    assert saved_join.since_for(moved, "2026-05-05T00:00:00Z") == since
    assert not snapshot.exists()
    assert memory_place.at_start(new) == 0          # once
    root.parent.mkdir(exist_ok=True)
    new.rename(root)                                # and back again
    memory_place.at_start(root)
    assert set(_held(bank).values()) == {"kept"} and embedding_models.bank_choice(bank) == "a-model"


def test_a_link_left_at_the_old_place_is_still_a_move(root, tmp_path):
    _fill(bank_registry.bank_dir(root, "alpha"), "kept")
    memory_place.at_start(root)
    new = tmp_path / "elsewhere"
    root.rename(new)
    root.symlink_to(new)
    assert memory_place.at_start(new) > 0
    # A program still started with the old path finds the same files: every store resolves the link.
    assert _held(bank_registry.bank_dir(root, "alpha")) == _held(bank_registry.bank_dir(new, "alpha")) != {}


def test_a_copy_takes_nothing_from_the_memory_it_was_copied_from(root, tmp_path):
    bank = bank_registry.bank_dir(root, "alpha")
    _fill(bank, "kept")
    memory_place.at_start(root)
    copy = tmp_path / "copy"
    shutil.copytree(root, copy)
    assert memory_place.at_start(copy) == 0
    assert set(_held(bank).values()) == {"kept"} and _held(bank_registry.bank_dir(copy, "alpha")) == {}


def test_what_was_written_at_the_new_place_first_is_set_aside_never_lost(root, home, tmp_path):
    _fill(bank_registry.bank_dir(root, "alpha"), "history")
    memory_place.at_start(root)
    new = tmp_path / "elsewhere"
    root.rename(new)
    moved = bank_registry.bank_dir(new, "alpha")
    path = _stores(moved)["tombstones"]
    path.write_text(json.dumps({"tombstones": "early"}))
    memory_place.at_start(new)
    assert _held(moved)["tombstones"] == "history"
    assert json.loads(path.with_name(path.name + ".aside1").read_text()) == {"tombstones": "early"}


def test_another_banks_files_stay(root, home, tmp_path):
    bank_registry.create_bank(root, "alpha-two")
    _fill(bank_registry.bank_dir(root, "alpha-two"), "two")
    _fill(bank_registry.bank_dir(root, "alpha"), "one")
    before = set(_held(bank_registry.bank_dir(root, "alpha-two")).values())
    memory_place.carry(bank_registry.bank_dir(root, "alpha"), tmp_path / "alpha", home)
    assert set(_held(bank_registry.bank_dir(root, "alpha-two")).values()) == before == {"two"}
    assert _held(bank_registry.bank_dir(root, "alpha")) == {}


def test_a_rename_in_the_app_keeps_them_too(root, home):
    bank = bank_registry.bank_dir(root, "alpha")
    _fill(bank, "kept")
    slug = bank_registry.rename_bank(root, "alpha", "beta")
    memory_place.moved(root, bank, bank_registry.bank_dir(root, slug))
    assert set(_held(bank_registry.bank_dir(root, slug)).values()) == {"kept"}


def test_a_bank_with_no_id_is_found_by_its_path_digest(home, tmp_path, monkeypatch):
    from api.services import page_reads

    monkeypatch.setattr(page_reads, "bank_key", lambda _path: None)
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    path = source_edits.store_path(old)
    path.parent.mkdir(parents=True)
    path.write_text("{}")
    old.rename(new)
    assert memory_place.carry(old, new, home) == 1 and source_edits.store_path(new).exists()


def test_an_unreadable_home_never_stops_a_start(root, home, monkeypatch):
    monkeypatch.setattr(memory_place, "_write", lambda *_a: (_ for _ in ()).throw(OSError("full disk")))
    assert memory_place.at_start(root) == 0


def test_a_new_memory_is_noted_in_its_first_run(tmp_path, home, monkeypatch):
    """Its bank gets an id only during the first start: without a second look, a move before the next start carried
    nothing (found in a rehearsal of a real move)."""
    from fastapi.testclient import TestClient

    from api import config, main

    root = tmp_path / "fresh"
    root.mkdir()
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    config.get_settings.cache_clear()
    try:
        with TestClient(main.app):
            pass
    finally:
        config.get_settings.cache_clear()
    assert list(json.loads((home / memory_place.RECORD).read_text()).values()) == [str(root.resolve())]


# --- a scratch run never opens the account's own memory ---


@pytest.fixture
def account(tmp_path, monkeypatch, root) -> Path:
    """An account whose own Cicada knows ``root`` as its memory, and this process on a scratch home."""
    folder = tmp_path / "account"
    (folder / ".cicada").mkdir(parents=True)
    memory_place.at_start(root, folder / ".cicada")
    monkeypatch.setattr(memory_place, "_account_home", lambda: folder)
    monkeypatch.setenv("HOME", str(tmp_path / "scratch"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "scratch"))   # Windows' home (G187)
    return folder


def test_a_scratch_run_refuses_the_real_memory_by_path_or_link(account, root, tmp_path):
    link = tmp_path / "copy"
    link.symlink_to(root)                           # what `cp -R <old place>` leaves
    one_bank = tmp_path / "other" / "banks"
    one_bank.mkdir(parents=True)
    (one_bank / "alpha").symlink_to(bank_registry.bank_dir(root, "alpha"))
    shutil.copy(root / "banks.yaml", one_bank.parent / "banks.yaml")
    for memory in (root, link, one_bank.parent, bank_registry.bank_dir(root, "alpha")):
        with pytest.raises(memory_place.LiveMemory):
            memory_place.refuse_live(memory)


def test_a_scratch_run_on_a_real_copy_is_fine(account, root, tmp_path):
    shutil.copytree(root, tmp_path / "copy")
    memory_place.refuse_live(tmp_path / "copy")
    memory_place.refuse_live(tmp_path / "new")


def test_the_accounts_own_backend_is_never_refused(account, root, tmp_path, monkeypatch):
    memory_place.refuse_live(root, account / ".cicada")
    monkeypatch.setenv("HOME", str(account))        # a person who keeps Cicada's home elsewhere on purpose
    monkeypatch.setenv("USERPROFILE", str(account))   # Windows' home (G187)
    monkeypatch.setattr(memory_place.tempfile, "gettempdir", lambda: str(tmp_path / "nowhere"))
    monkeypatch.setattr(memory_place, "_within", lambda p, f, real=memory_place._within:
                        real(p, f) and not f.endswith(("/tmp", "/var/folders", "/var/tmp")))
    memory_place.refuse_live(root, tmp_path / "elsewhere")


def test_nothing_is_refused_where_the_system_does_not_tell_the_accounts_home(account, root, monkeypatch):
    """Windows: a run can't be told from the person's own there, so the person's own is never the one refused."""
    with pytest.raises(memory_place.LiveMemory):
        memory_place.refuse_live(root)
    monkeypatch.setattr(memory_place, "_account_home", ACCOUNT_HOME)
    monkeypatch.setitem(sys.modules, "pwd", None)     # as on Windows, where there is no such module
    assert memory_place._account_home() is None
    memory_place.refuse_live(root)


def test_a_backend_does_not_start_on_it(account, root, home, monkeypatch):
    from fastapi.testclient import TestClient

    from api import config, main

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    config.get_settings.cache_clear()
    before = sorted(p.as_posix() for p in root.rglob("*"))
    try:
        with pytest.raises(memory_place.LiveMemory), TestClient(main.app):
            pass
    finally:
        config.get_settings.cache_clear()
    assert sorted(p.as_posix() for p in root.rglob("*")) == before

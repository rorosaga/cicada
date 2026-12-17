"""G281 stage 2, slice 2: one door for what ``$CICADA_HOME`` holds. Nothing is sealed: every call does what the code it
replaced did, byte for byte; a private file there reached outside the door trips the wire; plain names, keys and lock
files never do. Made-up files only, in each test's own home."""
from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

from api.services import home_areas, private_store
from api.services.private_direct_home import HOME_STILL_DIRECT

ROOT = Path(private_store.__file__).resolve().parents[2]


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "cicada-home"
    h.mkdir()
    monkeypatch.setenv("CICADA_HOME", str(h))
    return h


def _run_as(rel: str, src: str, **names):
    code = compile(src, str(ROOT / rel), "exec")
    scope = dict(names)
    exec(code, scope)
    return scope


def test_home_is_where_cicada_home_says_and_makes_nothing(home):
    from api.services.auth import cicada_home

    assert private_store.home() == cicada_home()
    assert private_store.home("video_queue", "x.json") == home / "video_queue" / "x.json"
    assert not (home / "video_queue").exists()


@pytest.mark.parametrize("name, kind", [
    ("video_queue", "private"), ("saved_lists.json", "private"), (".saved_lists.json.4f2a.tmp", "private"),
    ("saved_join.tmp", "private"), ("reading-last.json", "private"), (".reading-last.json.123", "private"),
    ("models", "plain"), ("bin", "plain"), ("saved_lists.lock", "plain"), (".agent_folders.lock", "plain"),
    ("embedding-models.json7oprh9c2", "plain"),
    ("secrets.env", "keys"), (".secrets-01992jjo", "keys"), ("secrets-unopened-20261217-081749-887e.age", "keys"),
    ("api_token", "keys"), (".traces.key.123.4f2a.tmp", "keys"), ("traces", "private"), ("codex", "outside"),
    ("a-name-nobody-made", None),
])
def test_every_name_has_one_kind(name, kind):
    assert home_areas.kind(name) == kind


def test_a_file_written_and_read_through_the_door_is_the_same_bytes_and_private(home):
    p = home / "video_queue" / "queue.json"
    p.parent.mkdir()
    data = b'{"made": "up"}\n'
    private_store.write_bytes(p, data)
    assert p.read_bytes() == data == private_store.read_bytes(p)
    if os.name != "nt":
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
    private_store.write_text(p, "again\n")
    assert private_store.read_text(p) == "again\n"
    assert private_store.names(p.parent, "*") == ["queue.json"]          # no temp file left behind


def test_appending_adds_at_the_end(home):
    p = home / "telemetry" / "events-2026-12.jsonl"
    p.parent.mkdir()
    private_store.append_text(p, '{"a": 1}\n')
    with private_store.open_append(p) as fh:
        fh.write('{"b": 2}\n')
    assert p.read_text() == '{"a": 1}\n{"b": 2}\n'


def test_a_database_opens_through_the_door(home):
    p = home / "agents" / "seen.db"
    p.parent.mkdir()
    db = _run_as("api/services/_a_new_reader.py", "db = private_store.connect(path)",
                 private_store=private_store, path=p)["db"]
    db.execute("create table t (x)")
    db.close()
    assert private_store.take_hits() == []


def test_a_direct_read_of_a_private_file_from_cicadas_own_code_trips_the_wire(home):
    p = home / "video_queue" / "queue.json"
    p.parent.mkdir()
    p.write_text("{}")
    import sqlite3
    for src in ("open(path).read()", "os.listdir(folder)", "os.remove(path)", "sqlite3.connect(db)"):
        with pytest.raises(private_store.PrivateAccessError, match="Cicada's folder"):
            _run_as("api/services/_a_new_reader.py", src, os=os, path=p, folder=p.parent, sqlite3=sqlite3,
                    db=home / "agents" / "seen.db")
        if not p.exists():
            p.write_text("{}")
    hits = private_store.take_hits()
    assert {site.split(":")[0] for _e, site in hits} == {"api/services/_a_new_reader.py"}


def test_a_temp_file_beside_a_private_one_is_private_too(home):
    with pytest.raises(private_store.PrivateAccessError):
        _run_as("api/services/_a_new_reader.py", "open(path, 'w').write('x')", path=home / ".saved_lists.json.9a.tmp")
    private_store.take_hits()


def test_plain_names_keys_locks_and_listed_files_do_not_trip_it(home):
    for rel in ("models/m.bin", "bin/cicada-hook", "saved_lists.lock", "sleep/bank-1/admission.lock",
                "jobs/7b50ab8a76f2/proxy.sock",
                "secrets.env", "api_token", "codex/state.sqlite"):
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        _run_as("api/services/_a_new_reader.py", "open(path, 'w').write('x'); open(path).read()", path=p)
    _run_as("api/services/_a_new_reader.py", "os.listdir(home)", os=os, home=home)   # the names of the areas
    listed = sorted(HOME_STILL_DIRECT)[0]
    (home / "video_queue").mkdir()
    _run_as(listed, "open(path, 'w').write('x')", path=home / "video_queue" / "q.json")   # not moved yet
    assert private_store.take_hits() == []


def test_another_folder_with_a_private_name_is_not_cicadas(home, tmp_path):
    p = tmp_path / "elsewhere" / "video_queue" / "q.json"
    p.parent.mkdir(parents=True)
    _run_as("api/services/_a_new_reader.py", "open(path, 'w').write('x')", path=p)
    assert private_store.take_hits() == []


def test_the_app_notes_a_private_file_once_and_goes_on(home, caplog):
    p = home / "logs" / "recall.log"
    p.parent.mkdir()
    p.write_text("x")
    private_store._noted.clear()
    private_store.install("note")
    try:
        for _ in range(3):
            assert _run_as("api/services/_a_new_reader.py", "out = open(path).read()", path=p)["out"] == "x"
    finally:
        private_store.install("raise")
        private_store.take_hits()
    noted = [r.getMessage() for r in caplog.records if "reached directly" in r.getMessage()]
    assert noted == ["private_store: a private file in Cicada's folder was reached directly "
                     "(open at api/services/_a_new_reader.py:1)"]


@pytest.mark.skipif(sys.platform == "win32", reason="the default home is ~/.cicada on every system; HOME differs")
def test_with_no_cicada_home_set_the_default_is_watched(monkeypatch, tmp_path):
    monkeypatch.delenv("CICADA_HOME", raising=False)
    assert private_store.home("video_queue") == Path.home() / ".cicada" / "video_queue"

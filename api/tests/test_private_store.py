"""G281 stage 2, slice 1: one door for conversations (`private_store`). Nothing is sealed: every call does what the code
it replaced did, byte for byte; a memory in a format this Cicada does not know is refused in words, never read as empty;
and a conversation reached outside the door trips the wire. Made-up memories only."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from api.services import episode_ids, markdown_parser, private_store

ROOT = Path(private_store.__file__).resolve().parents[2]


@pytest.fixture
def memory(tmp_path):
    root = tmp_path / "bank"
    (root / "episodes").mkdir(parents=True)
    (root / "entities").mkdir()
    return root


def _run_as(rel: str, src: str, **names):
    """Run ``src`` as if it were code in ``rel`` (a file of Cicada's own), so the tripwire sees that file call."""
    code = compile(src, str(ROOT / rel), "exec")
    scope = dict(names)
    exec(code, scope)
    return scope


# --- the same bytes as before ---------------------------------------------------------------------------------------

def test_a_conversation_written_and_read_through_the_door_is_the_same_bytes(memory):
    path = private_store.path(memory, "ep_2026-12-11_001")
    markdown_parser.write_new(path, {"id": "ep_2026-12-11_001", "title": "alpha-project plan"}, "Hello, bob-example.")
    raw = path.read_bytes()
    assert raw.startswith(b"---\nid: ep_2026-12-11_001\n")
    assert private_store.read_bytes(path) == raw
    assert private_store.read_text(path) == raw.decode()
    parsed = markdown_parser.parse(path)
    assert parsed.frontmatter["title"] == "alpha-project plan" and parsed.body.strip() == "Hello, bob-example."
    with pytest.raises(FileExistsError):
        markdown_parser.write_new(path, {"id": "x"}, "never over a conversation")
    markdown_parser.write(path, {"id": "ep_2026-12-11_001", "title": "t"}, "rewritten")
    assert markdown_parser.parse(path).body.strip() == "rewritten"
    if os.name != "nt":   # Windows keeps no such mode bits
        assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert [p.name for p in memory.joinpath("episodes").iterdir()] == ["ep_2026-12-11_001.md"]   # no temp file left


def test_the_small_calls_answer_as_the_path_calls_did(memory):
    path = private_store.path(memory, "ep_2026-12-11_003")
    assert private_store.rel("ep_2026-12-11_003") == "episodes/ep_2026-12-11_003.md" == path.relative_to(memory).as_posix()
    assert not private_store.exists(path)
    path.write_text("x")
    assert private_store.exists(path) and private_store.exists(private_store.folder(memory))
    private_store.unlink(path)
    private_store.unlink(path, missing_ok=True)
    with pytest.raises(FileNotFoundError):
        private_store.unlink(path)


def test_listing_names_and_ids_answer_as_before(memory):
    for n in (1, 2, 7):
        (memory / "episodes" / f"ep_2026-12-11_{n:03d}.md").write_text(f"---\nid: {n}\n---\n\nbody {n}\n")
    folder = private_store.folder(memory)
    assert private_store.names(folder, "ep_*.md") == [f"ep_2026-12-11_{n:03d}.md" for n in (1, 2, 7)]
    assert set(private_store.listing(folder)) == set(private_store.names(folder))
    assert episode_ids.next_episode_id(folder, "2026-12-11") == "ep_2026-12-11_008"
    assert private_store.names(memory / "missing") == []


# --- the format check -----------------------------------------------------------------------------------------------

def test_a_memory_without_a_format_file_is_the_plain_one(memory):
    assert private_store.refusal(memory) is None
    (memory / "_format.json").write_text(json.dumps({"format": 1}))
    private_store.forget_checks()
    assert private_store.refusal(memory) is None


@pytest.mark.parametrize("marker", ['{"format": 2}', '{"format": "sealed-1"}', "not json", "[]"])
def test_a_format_this_cicada_does_not_know_is_refused_in_words_never_read_as_empty(memory, marker):
    ep = memory / "episodes" / "ep_2026-12-11_001.md"
    ep.write_text("---\nid: ep_2026-12-11_001\n---\n\nwords\n")
    (memory / "_format.json").write_text(marker)
    words = private_store.refusal(memory)
    assert words and "Cicada" in words and "nothing in it was changed" in words
    for call in (lambda: private_store.read_text(ep), lambda: private_store.names(ep.parent),
                 lambda: private_store.listing(ep.parent), lambda: markdown_parser.parse(ep),
                 lambda: markdown_parser.write_new(ep.with_name("ep_2026-12-11_002.md"), {"id": "x"}, "new")):
        with pytest.raises(private_store.UnknownFormat):
            call()
    assert not ep.with_name("ep_2026-12-11_002.md").exists()   # never written beside it


def test_conversations_stored_where_a_folder_was_expected_are_refused(memory, tmp_path):
    other = tmp_path / "sealed"
    (other / "conversations").mkdir(parents=True)
    (other / "episodes").write_text("conversations\n")   # the sealed layout of the design, section 3
    assert "can't read" in private_store.refusal(other)
    with pytest.raises(private_store.UnknownFormat):
        private_store.names(other / "episodes")
    with pytest.raises(private_store.UnknownFormat):
        markdown_parser.write_new(other / "episodes" / "ep_2026-12-11_001.md", {"id": "x"}, "new")


def test_the_backend_on_a_memory_it_can_not_read_answers_why_and_writes_nothing(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from api import config, main

    root = tmp_path / "newer"
    (root / "episodes").mkdir(parents=True)
    (root / "_format.json").write_text('{"format": 9}')
    before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    config.get_settings.cache_clear()
    try:
        with TestClient(main.app) as client:
            assert client.get("/healthz").status_code == 200
            r = client.get("/status")
            assert r.status_code == 409 and r.json()["code"] == "memory_format"
            assert "newer Cicada" in r.json()["detail"]
    finally:
        config.get_settings.cache_clear()
        main.app.state.memory_refused = None
    assert sorted(p.relative_to(root).as_posix() for p in root.rglob("*")) == before   # no scaffold, no git, no page


def test_a_switch_to_a_memory_this_cicada_can_not_read_is_refused(tmp_path):
    from api.services import bank_registry

    root = tmp_path / "root"
    bank_registry.create_bank(root, "other")
    (bank_registry.bank_dir(root, "other") / "_format.json").write_text('{"format": 2}')
    with pytest.raises(private_store.UnknownFormat):
        bank_registry.activate_bank(root, "other")


# --- the tripwire ---------------------------------------------------------------------------------------------------

def test_a_direct_read_from_cicadas_own_code_trips_the_wire(memory):
    ep = memory / "episodes" / "ep_2026-12-11_001.md"
    ep.write_text("x")
    for src in ("open(path).read()", "os.listdir(folder)", "list(folder.glob('*.md'))", "os.remove(path)"):
        with pytest.raises(private_store.PrivateAccessError, match="private_store"):
            _run_as("api/services/_a_new_reader.py", src, os=os, path=ep, folder=ep.parent)
    hits = private_store.take_hits()
    assert {site.split(":")[0] for _e, site in hits} == {"api/services/_a_new_reader.py"}
    assert ep.exists()


def test_a_wrapper_every_open_passes_through_is_looked_past(memory):
    """On Windows `winmode` wraps `open` for the whole process: the caller is whoever called the wrapper."""
    ep = memory / "episodes" / "ep_2026-12-11_001.md"
    ep.write_text("x")
    wrap = _run_as("api/services/winmode.py", "def wrapped(p):\n    return open(p).read()\n")["wrapped"]
    assert wrap(ep) == "x"                                                     # a test called it
    still = sorted(private_store.STILL_DIRECT)[0]
    assert _run_as(still, "out = wrap(path)", wrap=wrap, path=ep)["out"] == "x"
    with pytest.raises(private_store.PrivateAccessError, match="_a_new_reader.py"):
        _run_as("api/services/_a_new_reader.py", "wrap(path)", wrap=wrap, path=ep)
    private_store.take_hits()


def test_a_listing_asked_of_folder_list_is_the_askers(memory):
    """`folder_list` walks with `os.scandir` where a system has no bulk call (Windows): the asker is the one seen."""
    from api.services import folder_list

    ep = memory / "episodes" / "ep_2026-12-11_001.md"
    ep.write_text("x")
    assert set(folder_list.walked(str(ep.parent), (".md",))) == {ep.name}   # a test asked
    with pytest.raises(private_store.PrivateAccessError, match="_a_new_reader.py"):
        _run_as("api/services/_a_new_reader.py", "folder_list.walked(str(folder), ('.md',))",
                folder_list=folder_list, folder=ep.parent)
    assert set(private_store.listing(ep.parent)) == {ep.name}
    private_store.take_hits()


def test_removing_a_whole_memory_is_not_reading_it(memory):
    from api.services import osproc

    (memory / "episodes" / "ep_2026-12-11_001.md").write_text("x")
    _run_as("api/services/_a_new_reader.py", "osproc.rmtree(root)", osproc=osproc, root=memory)
    assert not memory.exists() and private_store.take_hits() == []


def test_a_swallowed_trip_is_still_seen(memory):
    ep = memory / "episodes" / "ep_2026-12-11_001.md"
    ep.write_text("x")
    _run_as("api/services/_a_new_reader.py", "try:\n    open(path).read()\nexcept Exception:\n    pass", path=ep)
    assert private_store.take_hits()


def test_the_door_a_listed_file_a_page_and_the_folder_itself_do_not_trip_it(memory):
    ep = memory / "episodes" / "ep_2026-12-11_001.md"
    ep.write_text("x")
    page = memory / "entities" / "alpha-project.md"
    page.write_text("y")
    still = sorted(private_store.STILL_DIRECT)[0]
    _run_as(still, "open(path).read()", path=ep)                              # not moved yet
    _run_as("api/services/_a_new_reader.py", "open(page).read()", page=page)  # a page is not private
    _run_as("api/services/_a_new_reader.py", "try:\n    os.close(os.open(folder, os.O_RDONLY))\nexcept PermissionError:\n    pass   # Windows will not open a folder", os=os, folder=ep.parent)
    _run_as("api/services/_a_new_reader.py", "private_store.read_text(path)", private_store=private_store, path=ep)
    assert private_store.take_hits() == []


def test_the_app_notes_a_trip_once_and_goes_on(memory, caplog):
    ep = memory / "episodes" / "ep_2026-12-11_001.md"
    ep.write_text("x")
    private_store._noted.clear()
    private_store.install("note")
    try:
        for _ in range(3):
            assert _run_as("api/services/_a_new_reader.py", "out = open(path).read()", path=ep)["out"] == "x"
    finally:
        private_store.install("raise")
        private_store.take_hits()
    noted = [r.getMessage() for r in caplog.records if "reached directly" in r.getMessage()]
    assert noted == ["private_store: a conversation was reached directly (open at api/services/_a_new_reader.py:1)"]


# --- what the orchestrator asked to see before PR A (2026-12-11) ----------------------------------------------------

def test_a_memory_with_no_format_file_opens_exactly_as_today_and_nothing_is_written_for_it(tmp_path, monkeypatch):
    """Every memory made so far has no `_format.json` (his included): it is format 1, nothing refuses it, and slice 1
    never writes the file (only a later slice's seal move would, inside the sealed memory's own first commit)."""
    from fastapi.testclient import TestClient

    from api import config, main

    root = tmp_path / "today"
    root.mkdir()
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    config.get_settings.cache_clear()
    try:
        with TestClient(main.app) as client:
            assert main.app.state.memory_refused is None
            assert client.get("/status").status_code == 200
            assert client.get("/healthz").status_code == 200
    finally:
        config.get_settings.cache_clear()
    assert not (root / private_store.FORMAT_FILE).exists()


def test_a_request_a_paired_device_sends_through_the_relay_or_the_door_is_refused_the_same_way(tmp_path, monkeypatch):
    """A phone or another computer reaches this memory only through the home's own app (`sync_inprocess`, the relay
    link and the home-network door): the same refusal, in the same words."""
    import asyncio

    from api.main import app
    from api.services import sync_inprocess

    monkeypatch.setattr(app.state, "memory_refused", "This memory was written by a newer Cicada.", raising=False)
    status, _h, body, _f = asyncio.run(sync_inprocess.run_in_process(
        app, sender=None, device_id=None, method="GET", path="/status", query="", headers={}, body=b""))
    assert status == 409 and json.loads(body)["code"] == "memory_format"


def test_the_apps_tripwire_only_notes_until_sealing(tmp_path, monkeypatch):
    """The backend arms the wire as a note, never a refusal: a reader nobody knew about still works for the person,
    and its place is in the log. Tests arm it to raise before the app starts, which the app leaves as it is."""
    from fastapi.testclient import TestClient

    from api import config, main

    root = tmp_path / "today"
    root.mkdir()
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    config.get_settings.cache_clear()
    private_store.disarm()
    try:
        with TestClient(main.app):
            assert private_store._mode == "note"
    finally:
        private_store.install("raise")
        config.get_settings.cache_clear()
    private_store.disarm()
    try:
        private_store.install("raise")
        with TestClient(main.app):
            assert private_store._mode == "raise"
    finally:
        private_store.install("raise")
        config.get_settings.cache_clear()

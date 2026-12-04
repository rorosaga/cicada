"""Speed 2026-12-04: the page headers, turn times and sensitive-hold offsets a backend computed are kept across a
restart (`header_snapshot`), and used only for a file still at the stamp they were computed for, by the same code.
Placeholder names only."""
from __future__ import annotations

import datetime as dt
import io
import pickle
import time
from pathlib import Path

import pytest

from api.services import bank_index, header_snapshot, markdown_parser


@pytest.fixture
def snap(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HEADER_SNAPSHOT", "1")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    header_snapshot.reset()
    bank_index.invalidate()
    yield
    header_snapshot.reset()
    bank_index.invalidate()


def _bank(tmp_path: Path, pages: int = 40) -> Path:
    bank = (tmp_path / "memory").resolve()
    (bank / "entities").mkdir(parents=True)
    for i in range(pages):
        markdown_parser.write(bank / "entities" / f"alpha-{i:03d}.md",
                              {"name": f"Alpha {i}", "type": "concept", "first_seen": dt.date(2026, 11, 1 + i % 20)},
                              "A synthetic page.")
    return bank


@pytest.fixture
def parses(monkeypatch):
    """How many headers were really parsed (``bank_index.parse_count`` counts entries stored, snapshot ones too)."""
    seen: list[str] = []
    real = markdown_parser.header
    monkeypatch.setattr(markdown_parser, "header", lambda path: seen.append(Path(path).name) or real(path))
    return seen


def _restart():
    """What a new process starts with: nothing parsed, nothing loaded."""
    bank_index.invalidate()
    header_snapshot.reset()


def test_a_restart_takes_unchanged_headers_from_the_snapshot_and_parses_only_what_moved(tmp_path, snap, parses):
    bank = _bank(tmp_path)
    before = {f.path.name: f.frontmatter for f in bank_index.files(bank, "entities")}
    assert header_snapshot.save(bank)
    _restart()
    time.sleep(0.01)
    markdown_parser.write(bank / "entities" / "alpha-007.md", {"name": "Alpha Seven", "type": "concept"}, "Changed.")
    parses.clear()
    after = {f.path.name: f.frontmatter for f in bank_index.files(bank, "entities")}
    assert parses == ["alpha-007.md"], "only the page that moved is parsed again"
    assert after["alpha-007.md"]["name"] == "Alpha Seven"
    assert {n: fm for n, fm in after.items() if n != "alpha-007.md"} == \
        {n: fm for n, fm in before.items() if n != "alpha-007.md"}


def test_nothing_is_saved_when_nothing_moved_and_the_file_is_private(tmp_path, snap):
    bank = _bank(tmp_path)
    bank_index.files(bank, "entities")
    assert header_snapshot.save(bank)
    assert not header_snapshot.save(bank), "the same headers are not written twice"
    target = header_snapshot.path_for(bank)
    assert oct(target.stat().st_mode & 0o777) == "0o600"
    assert oct(target.parent.stat().st_mode & 0o777) == "0o700"
    assert str(bank) not in target.name, "named by a hash, never the bank's path"


def test_a_parser_change_drops_the_snapshots_headers(tmp_path, snap, monkeypatch, parses):
    bank = _bank(tmp_path)
    bank_index.files(bank, "entities")
    header_snapshot.save(bank)
    _restart()
    header_snapshot._headers_mark.cache_clear()
    monkeypatch.setattr(header_snapshot, "_headers_mark", lambda: "another-parser")
    parses.clear()
    bank_index.files(bank, "entities")
    assert len(parses) == 40, "headers made by other code are parsed again"


def test_a_kept_cache_comes_back_only_under_the_code_that_made_it(tmp_path, snap):
    bank = _bank(tmp_path, pages=40)
    seeded: list = []
    header_snapshot.keep("test.cache", lambda b: {"x": 1}, lambda b, d: seeded.append(d), "mark-1")
    try:
        bank_index.files(bank, "entities")
        header_snapshot.save(bank)
        _restart()
        bank_index.files(bank, "entities")
        assert seeded == [{"x": 1}]
        header_snapshot.keep("test.cache", lambda b: {"x": 2}, lambda b, d: seeded.append(d), "mark-2")
        _restart()
        bank_index.files(bank, "entities")
        assert seeded == [{"x": 1}], "a cache saved by other code is not restored"
    finally:
        header_snapshot._KEPT.pop("test.cache", None)


def test_a_snapshot_holding_anything_but_plain_values_is_not_used(tmp_path, snap, parses):
    bank = _bank(tmp_path)
    target = header_snapshot.path_for(bank)
    target.parent.mkdir(parents=True)
    with target.open("wb") as fh:
        pickle.dump({"format": header_snapshot.FORMAT, "entries": {"entities": {"x.md": io.BytesIO()}}}, fh)
    parses.clear()
    assert len(bank_index.files(bank, "entities")) == 40
    assert len(parses) == 40, "a refused snapshot is a cold start, never an error"


def test_a_deleted_bank_takes_its_snapshot_with_it(tmp_path, snap):
    bank = _bank(tmp_path)
    bank_index.files(bank, "entities")
    header_snapshot.save(bank)
    assert header_snapshot.path_for(bank).exists()
    header_snapshot.forget(bank)
    assert not header_snapshot.path_for(bank).exists()


def test_off_under_pytest_unless_asked():
    assert header_snapshot.enabled({}) is False
    assert header_snapshot.enabled({"CICADA_HEADER_SNAPSHOT": "1"}) is True
    assert header_snapshot.enabled({"CICADA_HEADER_SNAPSHOT": "off"}) is False


def test_the_sensitive_hold_keeps_offsets_only_and_reads_a_moved_conversation_again(tmp_path, snap):
    from api.services import sensitive_hold

    bank = _bank(tmp_path, pages=1)
    (bank / "episodes").mkdir()
    for i in range(40):
        markdown_parser.write(bank / "episodes" / f"2026-11-01-{i:03d}.md",
                              {"id": f"2026-11-01-{i:03d}", "timestamp": "2026-11-01T10:00:00Z"}, "user: hello\n")
    sensitive_hold.forget()
    sensitive_hold.on_record(bank)
    kept = sensitive_hold._entries_of(str(bank))
    assert len(kept) == 40
    assert all(isinstance(stamp, tuple) and held == () and left == () for stamp, held, left in kept.values())
    header_snapshot.save(bank)
    _restart()
    sensitive_hold.forget()
    reads: list = []
    real = sensitive_hold._read
    sensitive_hold._read = lambda f: reads.append(f.path.name) or real(f)
    try:
        time.sleep(0.01)
        markdown_parser.write(bank / "episodes" / "2026-11-01-003.md",
                              {"id": "2026-11-01-003", "timestamp": "2026-11-01T10:00:00Z"}, "user: changed\n")
        sensitive_hold.on_record(bank)
    finally:
        sensitive_hold._read = real
    assert reads == ["2026-11-01-003.md"], "only the conversation that moved is read again"


def test_held_offsets_come_back_after_a_restart_for_this_banks_conversations_only(tmp_path, snap):
    from api.services import source_spans

    bank = _bank(tmp_path, pages=40)
    (bank / "episodes").mkdir()
    markdown_parser.write(bank / "episodes" / "2026-11-01-001.md", {"id": "2026-11-01-001"}, "user: hello\n")
    source_spans.forget()
    source_spans._HELD[("2026-11-01-001", "hash-a", "")] = ((3, 9),)
    source_spans._HELD[("2026-11-02-777", "hash-b", "")] = ((1, 2),)   # another bank's conversation
    bank_index.files(bank, "entities")
    assert header_snapshot.save(bank)
    _restart()
    source_spans.forget()
    bank_index.files(bank, "entities")
    assert dict(source_spans._HELD) == {("2026-11-01-001", "hash-a", ""): ((3, 9),)}
    source_spans.forget()


def test_a_forced_save_writes_what_filled_after_the_headers_settled(tmp_path, snap):
    seen: list = []
    header_snapshot.keep("test.late", lambda b: list(seen), lambda b, d: None, "m")
    try:
        bank = _bank(tmp_path)
        bank_index.files(bank, "entities")
        assert header_snapshot.save(bank)
        seen.append("late")
        assert not header_snapshot.save(bank), "nothing moved: a timed save skips"
        assert header_snapshot.save(bank, force=True)
    finally:
        header_snapshot._KEPT.pop("test.late", None)


def test_a_removed_page_or_conversation_is_never_written_out_again(tmp_path, snap):
    """Ruling 98 (2): an emptying deletes the snapshot; what the process still holds in memory about a page or a
    conversation the bank no longer has (or has at another version) must not come back on the next save."""
    import os

    from api.services import graph_builder, project_timeline, sensitive_hold

    bank = _bank(tmp_path, pages=2)
    (bank / "episodes").mkdir()
    markdown_parser.write(bank / "episodes" / "2026-11-01-001.md", {"id": "2026-11-01-001"}, "user: hello\n")
    bank_index.invalidate()
    kept, gone = bank / "entities" / "alpha-000.md", bank / "entities" / "zeta-removed.md"
    ep, ep_gone = bank / "episodes" / "2026-11-01-001.md", bank / "episodes" / "2026-11-01-002.md"
    st, st_ep = os.stat(kept), os.stat(ep)
    read = graph_builder._PageRead("s", "h", (), ())
    graph_builder._PAGE_READS.update({str(kept): (st.st_mtime_ns, st.st_size, read),
                                      str(gone): (1, 2, read),
                                      str(bank / "entities" / "alpha-001.md"): (1, 2, read)})   # an older version
    project_timeline._TURN_TIMES.update({str(ep): (st_ep.st_mtime_ns, st_ep.st_size, None), str(ep_gone): (1, 2, None)})
    sensitive_hold._banks[str(bank)] = {"2026-11-01-001.md": sensitive_hold._Entry((1, 2), (), ()),
                                        "2026-11-01-002.md": sensitive_hold._Entry((1, 2), (), ())}
    try:
        assert set(graph_builder._page_reads_of(str(bank))) == {str(kept)}
        assert set(project_timeline._turn_times_of(str(bank))) == {str(ep)}
        assert set(sensitive_hold._entries_of(str(bank))) == {"2026-11-01-001.md"}
    finally:
        for k in (str(kept), str(gone), str(bank / "entities" / "alpha-001.md")):
            graph_builder._PAGE_READS.pop(k, None)
        project_timeline._TURN_TIMES.pop(str(ep), None)
        project_timeline._TURN_TIMES.pop(str(ep_gone), None)
        sensitive_hold._banks.pop(str(bank), None)

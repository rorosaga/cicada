"""A poll that finds nothing changed costs almost nothing (event_loop, 2026-12-06).

The app polls ~20 routes every few seconds. On a copy of the owner's bank each poll stat-walked whole folders (12,000
conversations, 6,600 pages) and re-walked every waiting conversation's times for the Sleep debt, under the interpreter
lock, for folders that had not moved; the event loop starved for 17 s a minute. Two caches answer instead, each only
while nothing it was computed from has moved:

- a read request's folder listing, while the bank's watcher has reported no change since the walk began, this process
  wrote nothing, no Sleep run is under way and the walk is younger than the watcher's fallback (``bank_index``);
- the Sleep debt's queue walk, while the episodes' parsed list is the same object and the legacy reads the same
  (``sleep_debt``).
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from api.services import bank_index, bank_watch, local_writes, markdown_parser, sleep_debt


def _bank(tmp_path: Path) -> Path:
    bank = tmp_path / "bank"
    (bank / "episodes").mkdir(parents=True)
    for i in range(3):
        _episode(bank, i + 1)
    return bank


def _episode(bank: Path, n: int) -> None:
    markdown_parser.write(bank / "episodes" / f"ep_2026-12-01_{n:03d}.md",
                          {"id": f"ep_2026-12-01_{n:03d}", "processed": False,
                           "timestamp": f"2026-12-01T0{n}:00:00+00:00"}, "Synthetic.")


@pytest.fixture
def walks(monkeypatch):
    """Folders actually listed from disk."""
    seen: list[str] = []
    real = bank_index._scan_uncached

    def counting(directory):
        seen.append(Path(directory).name)
        return real(directory)

    monkeypatch.setattr(bank_index, "_scan_uncached", counting)
    monkeypatch.setattr(bank_index, "_WATCHED", {})
    return seen


@pytest.fixture
def watch(monkeypatch):
    """A healthy watcher over every folder, whose change count the test moves by hand (no OS events, no timing)."""
    fake = SimpleNamespace(generation=7, seq=0)
    monkeypatch.setattr(bank_watch, "covering", lambda directory: fake)
    return fake


def _read(directory: Path):
    token = bank_index.READS_MAY_REUSE.set(True)
    try:
        return bank_index._scan(directory)
    finally:
        bank_index.READS_MAY_REUSE.reset(token)


def test_a_read_answers_from_the_last_walk_while_the_watcher_saw_nothing(tmp_path, walks, watch):
    folder = _bank(tmp_path) / "episodes"
    first = _read(folder)
    assert [_read(folder) for _ in range(5)] == [first] * 5 and walks == ["episodes"]
    assert all(_read(folder) is first for _ in range(3))


def test_a_change_the_watcher_reports_walks_again(tmp_path, walks, watch):
    bank = _bank(tmp_path)
    _read(bank / "episodes")
    _episode(bank, 4)
    watch.seq += 1          # the watcher's report of that write
    assert len(_read(bank / "episodes")) == 4 and walks == ["episodes", "episodes"]


def test_this_processs_own_write_walks_again_before_the_watcher_reports_it(tmp_path, walks, watch):
    bank = _bank(tmp_path)
    _read(bank / "episodes")
    _episode(bank, 4)       # `markdown_parser.write` counts it (`local_writes`); the watcher has not reported it yet
    assert len(_read(bank / "episodes")) == 4 and len(walks) == 2


def test_outside_a_read_request_every_call_walks(tmp_path, walks, watch):
    folder = _bank(tmp_path) / "episodes"
    bank_index._scan(folder)
    bank_index._scan(folder)
    assert walks == ["episodes", "episodes"]


def test_a_write_request_beginning_walks_again(tmp_path, walks, watch):
    folder = _bank(tmp_path) / "episodes"
    _read(folder)
    local_writes.bump()                         # what `CountWrites` does as a POST arrives
    _read(folder)
    assert walks == ["episodes", "episodes"]


def test_no_reuse_while_sleep_runs(tmp_path, walks, watch, monkeypatch):
    import api.services.sleep_cycle as sleep_cycle

    folder = _bank(tmp_path) / "episodes"
    monkeypatch.setattr(sleep_cycle, "get_sleep_state", lambda: SimpleNamespace(status="running"))
    _read(folder)
    _read(folder)
    assert walks == ["episodes", "episodes"]


def test_a_walk_older_than_the_watchers_fallback_is_walked_again(tmp_path, walks, watch, monkeypatch):
    monkeypatch.setattr(bank_watch, "FALLBACK_S", 0.0)
    folder = _bank(tmp_path) / "episodes"
    _read(folder)
    _read(folder)
    assert walks == ["episodes", "episodes"]


def test_no_watcher_means_every_read_walks(tmp_path, walks, monkeypatch):
    monkeypatch.setattr(bank_watch, "covering", lambda directory: None)
    folder = _bank(tmp_path) / "episodes"
    _read(folder)
    _read(folder)
    assert walks == ["episodes", "episodes"]


def test_only_a_read_request_may_reuse():
    """`CountWrites` sets the flag for GET, HEAD and OPTIONS and never for a request that may write."""
    seen: dict[str, bool] = {}

    async def inner(scope, receive, send):
        seen[scope["method"]] = bank_index.READS_MAY_REUSE.get()

    app = local_writes.CountWrites(inner)
    for method in ("GET", "HEAD", "OPTIONS", "POST", "PUT", "DELETE"):
        asyncio.run(app({"type": "http", "method": method}, None, None))
    assert seen == {"GET": True, "HEAD": True, "OPTIONS": True, "POST": False, "PUT": False, "DELETE": False}
    assert bank_index.READS_MAY_REUSE.get() is False


def test_the_sleep_debts_queue_walk_runs_once_until_a_conversation_moves(tmp_path, monkeypatch):
    bank = _bank(tmp_path)
    monkeypatch.setattr(sleep_debt, "_queue_memo", {})
    calls: list[int] = []
    real = sleep_debt._walk_queue
    monkeypatch.setattr(sleep_debt, "_walk_queue", lambda *a: calls.append(1) or real(*a))
    now = datetime(2026, 12, 2, 12, 0)

    first = sleep_debt._count_and_oldest(bank, now=now)
    assert first[0] == 3 and first[1] is not None
    later = sleep_debt._count_and_oldest(bank, now=datetime(2026, 12, 2, 14, 0))
    assert len(calls) == 1
    assert later[0] == 3 and later[1] == pytest.approx(first[1] + 2)   # the age still moves with the clock

    _episode(bank, 4)
    assert sleep_debt._count_and_oldest(bank, now=now)[0] == 4 and len(calls) == 2
    assert sleep_debt._count_and_oldest(bank, now=now, parked={"ep_2026-12-01_004"})[0] == 4 and len(calls) == 3

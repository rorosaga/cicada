"""The SSE tick walks the bank only on a file-change event or every 10 s (2026-10-16 perf, owner decision 2).

Measured on the owner-scale synthetic bank (`benchmarks.scale.idle_tick`, ~8,800 files): 33 ms of CPU every second
with the app open, a full stat walk per tick. With the bank's watcher (`bank_watch`: FSEvents / inotify through
`watchfiles`) a tick between events answers from the last walk's listings. These tests pin what must still hold: an
outside editor's in-place write is seen, a change the OS never reported is seen by the fallback walk, what lives
outside the bank is read every tick, and without a working notifier every tick walks as before.

What the OS reports is played by :class:`_FakeNotify`: these tests pin what the watcher and the ticker do with a
report, and waiting for a report is waiting for its batch to be counted (``BankWatch.wait_batches``). Whether the OS
reports at all is one test of its own (:func:`test_the_os_reports_a_write_and_it_is_counted`): on 2026-12-09 fseventsd
sat at 21 GB and 140% CPU and delivered nothing for 20 s, not even to a bare native FSEvents client, and what it did
deliver came out of order across directories, so every test that waited on the real OS failed under that load.
"""
from __future__ import annotations

import asyncio
import os
import queue
import shutil
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from api.services import bank_index, bank_watch, markdown_parser, sync_ticker


def _bank(tmp_path: Path, name: str = "bank") -> Path:
    bank = tmp_path / name
    for sub in ("entities", "episodes", "hubs", "inbox"):
        (bank / sub).mkdir(parents=True)
    for i in range(4):
        markdown_parser.write(bank / "episodes" / f"ep_2026-10-05_{i + 1:03d}.md",
                              {"id": f"ep_2026-10-05_{i + 1:03d}", "processed": i % 2 == 0,
                               "timestamp": "2026-10-05T10:00:00+00:00"}, "Synthetic.")
    markdown_parser.write(bank / "entities" / "alpha-project.md", {"name": "Alpha", "type": "project"}, "Body.")
    return bank.resolve()


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.delenv("CICADA_SYNC_WATCH", raising=False)
    sync_ticker.reset()
    bank_index.invalidate()
    yield
    sync_ticker.reset()


class _FakeNotify:
    """Stands in for ``watchfiles``' notifier: reports exactly the batches a test hands it, when it hands them."""

    def __init__(self, paths, *args) -> None:
        self.paths = list(paths)
        self.batches: queue.Queue = queue.Queue()
        self.closed = False

    def watch(self, debounce_ms, step_ms, timeout_ms, stop_event):
        deadline = time.monotonic() + timeout_ms / 1000
        while not stop_event.is_set():
            try:
                return self.batches.get(timeout=0.02)
            except queue.Empty:
                if time.monotonic() >= deadline:
                    return "timeout"
        return "stop"

    def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def _fake_os(request, monkeypatch):
    if "real_os" not in request.fixturenames:
        import watchfiles._rust_notify as rust

        monkeypatch.setattr(rust, "RustNotify", _FakeNotify)


@pytest.fixture
def real_os():
    """This test watches through the OS's own notifier."""


def _report(watch: bank_watch.BankWatch, *paths: Path) -> None:
    """The OS reports ``paths`` in one batch; returns once the watcher has counted it."""
    done = watch.batches + 1
    watch._notify.batches.put({(2, str(p)) for p in paths})
    assert watch.wait_batches(done, EVENT_WAIT_S), "the watcher counted the batch"


@pytest.fixture
def walks(monkeypatch):
    """Directory listings actually read from disk, by directory name."""
    seen: list[str] = []
    real = bank_index._scan_uncached

    def counting(directory):
        seen.append(Path(directory).name)
        return real(directory)

    monkeypatch.setattr(bank_index, "_scan_uncached", counting)
    return seen


def _edit_in_place(page: Path, old: str, new: str) -> None:
    with page.open("r+", encoding="utf-8") as fh:   # an editor's write: same inode, no rename
        text = fh.read()
        fh.seek(0)
        fh.write(text.replace(old, new))
        fh.truncate()


#: A bound on a wait, never the property under test: how long a test waits for a batch to be counted, and for the OS
#: to report a write in the one test that watches the real OS (FSEvents took up to ~10 s with five suites beside each
#: other, 2026-10-18, and delivered nothing for 20 s with fseventsd backlogged, 2026-12-09).
EVENT_WAIT_S = 30.0


def test_between_events_a_tick_reads_no_bank_directory_and_answers_the_same(tmp_path, walks):
    bank = _bank(tmp_path)

    async def go():
        first = await sync_ticker.current(bank, None, max_age=0.0)
        walks.clear()
        later = [await sync_ticker.current(bank, None, max_age=0.0) for _ in range(5)]
        return first, later

    first, later = asyncio.run(go())
    assert bank_watch.for_bank(bank) is not None, "the notifier runs"
    assert not {"entities", "episodes", "hubs", "inbox"} & set(walks)
    assert all(t.info == first.info for t in later)
    assert all(t.debt.unprocessed_count == first.debt.unprocessed_count == 2 for t in later)
    assert all(t.walked_at == first.walked_at for t in later)


def test_an_outside_editors_in_place_write_is_seen_once_the_os_reports_it(tmp_path, walks):
    bank = _bank(tmp_path)
    page = bank / "entities" / "alpha-project.md"

    async def go():
        before = (await sync_ticker.current(bank, None, max_age=0.0)).info.version
        watch = bank_watch.for_bank(bank)
        seq = watch.seq
        _edit_in_place(page, "Body.", "Edited elsewhere.")
        unreported = (await sync_ticker.current(bank, None, max_age=0.0)).info.version
        walks.clear()
        await asyncio.to_thread(_report, watch, page)
        after = (await sync_ticker.current(bank, None, max_age=0.0)).info.version
        return seq, watch.seq, before, unreported, after

    seq_before, seq_after, before, unreported, after = asyncio.run(go())
    assert unreported == before, "not reported yet, and the last walk is young: answered from it"
    assert seq_after == seq_before + 1
    assert "entities" in walks, "the report made the tick walk"
    assert after != before


def test_a_new_episode_moves_the_debt_once_reported(tmp_path):
    bank = _bank(tmp_path)
    episode = bank / "episodes" / "ep_2026-10-06_001.md"

    async def go():
        first = await sync_ticker.current(bank, None, max_age=0.0)
        watch = bank_watch.for_bank(bank)
        markdown_parser.write(episode, {"id": "ep_2026-10-06_001", "processed": False,
                                        "timestamp": "2026-10-06T10:00:00+00:00"}, "Synthetic.")
        await asyncio.to_thread(_report, watch, episode.parent / f".{episode.name}.tmp", episode)
        return first, await sync_ticker.current(bank, None, max_age=0.0)

    first, second = asyncio.run(go())
    assert (first.debt.unprocessed_count, second.debt.unprocessed_count) == (2, 3)


def test_a_change_the_os_never_reported_is_seen_by_the_fallback_walk(tmp_path, monkeypatch):
    bank = _bank(tmp_path)
    page = bank / "entities" / "alpha-project.md"
    monkeypatch.setattr(bank_watch.BankWatch, "bump", lambda self: None)   # every event lost
    # The ticker's own clock, so "the last walk is young" and "the walk is FALLBACK_S old" are facts of the test, not
    # of how busy the machine is (a real 0.3 s sleep against a 0.6 s fallback lost under five suites at once).
    clock = [1_000.0]
    monkeypatch.setattr(sync_ticker, "time", SimpleNamespace(monotonic=lambda: clock[0]))

    async def go():
        before = (await sync_ticker.current(bank, None, max_age=0.0)).info.version
        _edit_in_place(page, "Body.", "Lost event.")
        clock[0] += bank_watch.FALLBACK_S / 2
        mid = (await sync_ticker.current(bank, None, max_age=0.0)).info.version
        clock[0] += bank_watch.FALLBACK_S
        after = (await sync_ticker.current(bank, None, max_age=0.0)).info.version
        return before, mid, after

    before, mid, after = asyncio.run(go())
    assert mid == before, "no event and the last walk is young: answered from it"
    assert after != before, "the walk is FALLBACK_S old: the bank is walked again"


def test_what_lives_outside_the_bank_directories_is_read_every_tick(tmp_path):
    bank = _bank(tmp_path)
    (bank / ".git" / "refs" / "heads").mkdir(parents=True)
    (bank / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    ref = bank / ".git" / "refs" / "heads" / "main"
    ref.write_text("a" * 40 + "\n")

    async def go():
        first = await sync_ticker.current(bank, None, max_age=0.0)
        watch = bank_watch.for_bank(bank)
        seq = watch.seq
        ref.write_text("b" * 40 + "\n")   # a commit: git's own files
        second = await sync_ticker.current(bank, None, max_age=0.0)
        await asyncio.to_thread(_report, watch, ref, bank / ".git")
        return first, second, seq, watch.seq

    first, second, seq_before, seq_after = asyncio.run(go())
    assert first.info.components["git_head"] == "a" * 40
    assert second.info.components["git_head"] == "b" * 40, "read before the OS reported anything"
    assert seq_after == seq_before, "git's bookkeeping is not a change to walk for"


def test_the_index_databases_at_the_root_do_not_count(tmp_path):
    bank = _bank(tmp_path)
    watch = bank_watch.for_bank(bank)
    seq = watch.seq
    _report(watch, bank / "vector_index.db", bank / "search_index.db-wal")
    assert watch.seq == seq
    _report(watch, bank / "entities" / "vector_index.db")   # the name counts anywhere but the root
    assert watch.seq == seq + 1
    _report(watch, bank / "inbox" / "inbox-0001.md")
    assert watch.seq == seq + 2


@pytest.mark.skipif(not bank_watch.enabled(), reason="file-change events turned off")
def test_the_os_reports_a_write_and_it_is_counted(tmp_path, real_os):
    """The real notifier, end to end: a write the OS reports is counted.

    Waits for the OS's report of each write itself, by path. On macOS a backlogged fseventsd (2026-12-09: 21 GB, 140%
    CPU) reports nothing for longer than any bound, so there a write never reported within :data:`EVENT_WAIT_S` is a
    skip that names it; on Linux (inotify, CI) it fails."""
    bank = _bank(tmp_path)
    watch = bank_watch.for_bank(bank)
    assert watch is not None and watch.healthy, "the notifier runs on this machine"
    real = watch._counts
    reported: dict[str, tuple[int, int]] = {}   # path -> (count before its batch, its batch number)

    def look(path: str) -> bool:
        reported.setdefault(path, (watch.seq, watch.batches + 1))
        return real(path)

    watch._counts = look
    try:
        def wait_for(path: Path) -> tuple[int, int]:
            deadline = time.monotonic() + EVENT_WAIT_S
            while str(path) not in reported and time.monotonic() < deadline:
                watch.wait_batches(watch.batches + 1, 0.5)
            if str(path) not in reported:
                if sys.platform == "darwin":
                    pytest.skip(f"the OS reported no write in {EVENT_WAIT_S:.0f} s (fseventsd backlogged)")
                pytest.fail("the OS reported the write")
            seq, batch = reported[str(path)]
            assert watch.wait_batches(batch, EVENT_WAIT_S)
            return seq, batch

        page = bank / "entities" / "beta.md"
        page.write_text("Written.")
        seq, _ = wait_for(page)
        assert watch.seq > seq, "the batch with the page's write was counted"
    finally:
        del watch._counts


def test_without_a_notifier_every_tick_walks(tmp_path, monkeypatch, walks):
    bank = _bank(tmp_path)
    import watchfiles._rust_notify as rust

    def broken(*args, **kwargs):
        raise OSError("no notifier here")

    monkeypatch.setattr(rust, "RustNotify", broken)

    async def go():
        for _ in range(3):
            await sync_ticker.current(bank, None, max_age=0.0)

    asyncio.run(go())
    assert bank_watch.for_bank(bank) is None
    assert walks.count("episodes") == 3


def test_turned_off_every_tick_walks(tmp_path, monkeypatch, walks):
    monkeypatch.setenv("CICADA_SYNC_WATCH", "off")
    bank = _bank(tmp_path)

    async def go():
        for _ in range(3):
            await sync_ticker.current(bank, None, max_age=0.0)

    asyncio.run(go())
    assert bank_watch.for_bank(bank) is None
    assert walks.count("episodes") == 3


def test_a_bank_deleted_and_made_again_gets_a_new_watcher(tmp_path):
    bank = _bank(tmp_path)
    first = bank_watch.for_bank(bank)
    shutil.rmtree(bank)
    _bank(tmp_path)
    second = bank_watch.for_bank(bank)
    assert second is not None and second is not first
    assert not first.healthy


def test_a_new_watcher_never_vouches_for_the_old_watchers_listings(tmp_path, walks):
    """A restarted notifier (or a bank directory made again) starts counting from zero: equal counts across two
    watchers say nothing, so the first tick on the new watcher walks."""
    bank = _bank(tmp_path)

    async def go():
        first = await sync_ticker.current(bank, None, max_age=0.0)
        old = bank_watch.for_bank(bank)
        old.stop()                                   # the notifier died; the next ask starts another
        new = bank_watch.for_bank(bank)
        assert new is not None and new is not old
        new.seq = first.seq                          # the same count, from another watcher
        walks.clear()
        return first, await sync_ticker.current(bank, None, max_age=0.0), new

    first, second, new = asyncio.run(go())
    assert "episodes" in walks, "the new watcher's first tick walked the bank"
    # `>=`: Windows' monotonic clock moves in 15.6 ms steps, so two quick walks can read the same instant
    assert second.walked_at >= first.walked_at and second.watch_gen == new.generation != first.watch_gen


def test_a_watcher_nobody_asks_about_is_stopped(tmp_path, monkeypatch):
    a, b = _bank(tmp_path, "a"), _bank(tmp_path, "b")
    wa = bank_watch.for_bank(a)
    monkeypatch.setattr(bank_watch, "IDLE_S", 0.0)
    time.sleep(0.05)            # more than one step of Windows' 15.6 ms clock, or no time has passed there
    bank_watch.for_bank(b)
    wa._thread.join(EVENT_WAIT_S)
    assert not wa.healthy and not wa._thread.is_alive()


def test_stop_all_leaves_no_watcher_thread(tmp_path):
    bank = _bank(tmp_path)
    w = bank_watch.for_bank(bank)
    bank_watch.stop_all()
    w._thread.join(EVENT_WAIT_S)
    assert not w._thread.is_alive()
    assert os.path.isdir(bank)

"""Speed 2026-12-04: reads that arrive together share one walk of the bank, one inbox build and one state refresh.

On 2026-12-04 the live backend (10,000 pages, 11,000 conversations) answered `GET /projects` in 28 s, then 153 s: ten
agents' hooks, the app and a second device each walked the whole bank themselves, side by side, and several rebuilt the
inbox at once. `fresh_flight` lets concurrent callers share a run that started after they arrived, which is exactly as
fresh as running alone. These tests fail when a read again walks the bank once per caller. Placeholder names only.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.services import bank_index, bank_watch, inbox_service, local_writes, markdown_parser, search_index
from api.services.fresh_flight import FreshFlight


def _together(n: int, fn) -> list:
    """Run ``fn`` on ``n`` threads released at the same instant; their results in thread order."""
    gate = threading.Barrier(n)
    out: list = [None] * n

    def one(i: int) -> None:
        gate.wait()
        out[i] = fn()

    threads = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return out


# --- the rule ------------------------------------------------------------------------------------------------------


def test_callers_that_arrive_together_share_one_run():
    flight: FreshFlight = FreshFlight()

    def slow():
        time.sleep(0.2)
        return "listing"

    results = _together(12, lambda: flight.run("entities", slow)[0])
    assert results == ["listing"] * 12
    assert flight.runs <= 2, f"{flight.runs} runs for 12 callers at once"


def test_a_caller_never_gets_a_run_that_started_before_it_arrived():
    """The rule that keeps sharing exact: a write made before asking is in what the caller gets."""
    flight: FreshFlight = FreshFlight()
    started, release = threading.Event(), threading.Event()
    counter = iter(range(100))

    def run():
        value = next(counter)
        started.set()
        release.wait(5)
        return value

    first: list = []
    t = threading.Thread(target=lambda: first.append(flight.run("k", run)[0]))
    t.start()
    started.wait(5)
    # Arrives while run 0 is in flight: it must wait for it and then get a run of its own.
    second: list = []
    t2 = threading.Thread(target=lambda: second.append(flight.run("k", run)[0]))
    t2.start()
    time.sleep(0.05)
    release.set()
    t.join(5)
    t2.join(5)
    assert first == [0]
    assert second == [1], "the later caller was handed a run that began before it asked"


def test_one_after_another_each_gets_its_own_run():
    flight: FreshFlight = FreshFlight()
    counter = iter(range(100))
    assert flight.run("k", lambda: next(counter)) == (0, False)
    assert flight.run("k", lambda: next(counter)) == (1, False), "a caller after a finished run sees a new one"


def test_a_clock_that_has_not_moved_never_hands_back_the_run_before(monkeypatch):
    """Windows' monotonic clock steps every 15.6 ms: two reads with a write between them can see one instant."""
    monkeypatch.setattr(time, "monotonic_ns", lambda: 1)
    flight: FreshFlight = FreshFlight()
    seen = iter(["before the write", "after the write"])
    assert flight.run("k", lambda: next(seen)) == ("before the write", False)
    assert flight.run("k", lambda: next(seen)) == ("after the write", False)


def test_a_failed_run_reaches_its_caller_and_the_waiters_try_again():
    flight: FreshFlight = FreshFlight()
    calls = []

    def flaky():
        calls.append(1)
        time.sleep(0.1)
        if len(calls) == 1:
            raise OSError("gone")
        return "ok"

    def ask():
        try:
            return flight.run("k", flaky)[0]
        except OSError:
            return "raised"

    results = _together(4, ask)
    assert results.count("raised") == 1
    assert results.count("ok") == 3


def test_a_run_that_asks_for_its_own_key_again_does_not_wait_on_itself():
    flight: FreshFlight = FreshFlight()
    assert flight.run("k", lambda: flight.run("k", lambda: "inner")[0])[0] == "inner"


# --- the folder walk -----------------------------------------------------------------------------------------------


def _bank(tmp_path: Path, pages: int = 30) -> Path:
    bank = tmp_path / "memory"
    for sub in ("entities", "episodes", "inbox"):
        (bank / sub).mkdir(parents=True)
    for i in range(pages):
        markdown_parser.write(bank / "entities" / f"alpha-{i:03d}.md", {"name": f"Alpha {i}", "type": "concept"},
                              "A synthetic page.")
    return bank.resolve()


#: How long each counted walk takes. Callers released together share a walk only while it runs, so on a Mac busy with
#: other runs (threads started tens of ms apart) a test that sends whole requests through the app lengthens it.
WALK_S = 0.05


@pytest.fixture
def walks(monkeypatch):
    """Every real walk of a folder, by folder name, each slowed so that callers released together overlap."""
    seen: list[str] = []
    real = bank_index._scan_uncached

    def counting(directory):
        seen.append(Path(directory).name)
        time.sleep(WALK_S)
        return real(directory)

    monkeypatch.setattr(bank_index, "_scan_uncached", counting)
    bank_index.invalidate()
    yield seen
    bank_index.invalidate()


def test_twelve_fingerprints_at_once_walk_the_folder_at_most_twice(tmp_path, walks):
    bank = _bank(tmp_path)
    prints = _together(12, lambda: bank_index.dir_fingerprint(bank / "entities"))
    assert len(set(prints)) == 1
    assert walks.count("entities") <= 2, f"{walks.count('entities')} walks for 12 callers at once"


def test_an_unchanged_folder_walked_again_is_the_same_listing_and_a_change_is_seen(tmp_path, walks):
    bank = _bank(tmp_path)
    first = bank_index.listing(bank, "entities")
    again = bank_index.listing(bank, "entities")
    assert again is first, "the same files: the same listing, so its fingerprint is not hashed again"
    markdown_parser.write(bank / "entities" / "beta-example.md", {"name": "Beta", "type": "concept"}, "New.")
    after = bank_index.listing(bank, "entities")
    assert "beta-example.md" in after, "a write made before asking is always in the answer"
    assert walks.count("entities") == 3, "one walk per call made one after another: sharing never skips a walk"


def test_concurrent_projects_reads_share_their_walks(tmp_path, monkeypatch, walks):
    """The regression the live backend hit: `GET /projects` x N walked `entities/` N times or more."""
    from api import config, main

    monkeypatch.setitem(globals(), "WALK_S", 0.5)   # a whole request takes tens of ms to start: the walk outlasts them
    bank = _bank(tmp_path)
    markdown_parser.write(bank / "entities" / "alpha-project.md",
                          {"name": "Alpha Project", "type": "project", "started_by": "person"}, "A project.")
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.setenv("CICADA_API_AUTH", "off")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    config.get_settings.cache_clear()
    search_index.reset()
    try:
        client = TestClient(main.app)
        assert client.get("/projects").status_code == 200   # warm: the index is built, caches filled
        walks.clear()
        assert client.get("/projects").status_code == 200
        alone = walks.count("entities")
        walks.clear()
        statuses = _together(10, lambda: client.get("/projects").status_code)
        assert statuses == [200] * 10
        together = walks.count("entities")
        assert together <= max(3, 3 * alone), (
            f"10 concurrent GET /projects walked entities/ {together} times (one alone walks it {alone} times)")
    finally:
        config.get_settings.cache_clear()
        search_index.reset()


# --- the search index's freshness check ----------------------------------------------------------------------------


def test_the_index_check_does_not_walk_the_bank_while_the_watcher_saw_nothing(tmp_path, monkeypatch):
    bank = _bank(tmp_path, pages=3)
    search_index.reset()
    try:
        search_index.rebuild(bank)
        watch = SimpleNamespace(generation=1, seq=5)
        monkeypatch.setattr(bank_watch, "running", lambda mp: watch)
        diffs = []
        real = search_index._diff
        monkeypatch.setattr(search_index, "_diff", lambda *a: diffs.append(1) or real(*a))
        assert search_index.ensure_fresh(bank, max_age_s=0) == "ready"
        assert diffs == [1], "the first check walks"
        assert search_index.ensure_fresh(bank, max_age_s=0) == "ready"
        assert diffs == [1], "nothing reported since: no second walk"
        watch.seq = 6                                            # the OS reported a change
        assert search_index.ensure_fresh(bank, max_age_s=0) == "ready"
        assert diffs == [1, 1]
        local_writes.bump()                                      # this process wrote
        assert search_index.ensure_fresh(bank, max_age_s=0) == "ready"
        assert diffs == [1, 1, 1]
    finally:
        search_index.reset()


def test_a_second_check_while_one_walks_serves_the_index_as_it_is(tmp_path, monkeypatch):
    bank = _bank(tmp_path, pages=3)
    search_index.reset()
    try:
        search_index.rebuild(bank)
        inside, release = threading.Event(), threading.Event()
        real = search_index._diff

        def slow_diff(*a):
            inside.set()
            release.wait(5)
            return real(*a)

        monkeypatch.setattr(search_index, "_diff", slow_diff)
        first: list = []
        t = threading.Thread(target=lambda: first.append(search_index.ensure_fresh(bank, max_age_s=0)))
        t.start()
        inside.wait(5)
        assert search_index.ensure_fresh(bank, max_age_s=0) == "stale", "never a second walk beside the first"
        release.set()
        t.join(5)
        assert first == ["ready"]
    finally:
        search_index.reset()


# --- the inbox -----------------------------------------------------------------------------------------------------


def test_inbox_reads_that_arrive_together_build_it_once(tmp_path, monkeypatch):
    bank = _bank(tmp_path, pages=3)
    inbox_service.reset_built()
    builds = []
    real = inbox_service._build_inbox

    def counting(*a, **k):
        builds.append(1)
        time.sleep(0.1)
        return real(*a, **k)

    monkeypatch.setattr(inbox_service, "_build_inbox", counting)
    try:
        lists = _together(8, lambda: inbox_service.load_inbox(bank))
        assert all(items == [] for items in lists)
        assert len(builds) <= 2, f"{len(builds)} inbox builds for 8 readers at once"
    finally:
        inbox_service.reset_built()

"""A folder listed in bulk (``folder_list``) answers exactly what the plain walk answers, is whole or not used, and does
not wait for the interpreter lock once a file (lookup_speed, 2026-12-11)."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

import pytest

from api.services import bank_index, folder_list

SUFFIXES = (".md", *bank_index.LEDGER_SUFFIXES)
bulk_only = pytest.mark.skipif(folder_list._BULK is None, reason="this system has no bulk listing")


def _plain(directory) -> dict[str, tuple[int, int]]:
    """The walk as it was, the reference."""
    out = {}
    with os.scandir(directory) as it:
        for entry in it:
            if entry.name.endswith(SUFFIXES) and entry.is_file():
                st = entry.stat()
                out[entry.name] = (st.st_mtime_ns, st.st_size)
    return out


def _odd_folder(root):
    folder = root / "entities"
    folder.mkdir()
    for i in range(700):
        path = folder / f"page-{i:04d}.md"
        path.write_text("x" * (i % 60))
        os.utime(path, ns=(1_700_000_000_000_000_000 + i * 1_000_000_007,) * 2)   # nanoseconds that round nowhere
    os.utime(folder / "page-0001.md", ns=(-1_500_000_000, -1_500_000_000))   # before 1970
    for name in ("página-é.md", "日本語.md", "😀.md", "a b 'c'.md", ".md", ".hidden.md", "n" * 240 + ".md",
                 f"page-0001{bank_index.LEDGER_SUFFIXES[1]}", "notes.txt", "page.md.tmp", "UPPER.MD"):
        (folder / name).write_text(name)
    (folder / "folder.md").mkdir()
    (folder / "folder.md" / "inside.md").write_text("not this folder's")
    (folder / "sub").mkdir()
    try:
        (folder / "link.md").symlink_to(folder / "page-0059.md")
        (folder / "link-to-folder.md").symlink_to(folder / "sub")
        (folder / "link-to-nothing.md").symlink_to(folder / "gone.md")
    except OSError:
        pass   # Windows without the right to make links
    return folder


def test_the_listing_is_the_walks_names_times_sizes_and_order(tmp_path):
    folder = _odd_folder(tmp_path)
    want = _plain(folder)
    assert len(want) > 700 and "folder.md" not in want and "link-to-nothing.md" not in want
    assert list(folder_list.listed(str(folder), SUFFIXES).items()) == list(want.items())
    assert list(folder_list.walked(str(folder), SUFFIXES).items()) == list(want.items())


@bulk_only
def test_the_bulk_call_itself_answered(tmp_path):
    folder = _odd_folder(tmp_path)
    assert folder_list._BULK(str(folder), SUFFIXES) == _plain(folder)


def test_an_empty_folder_a_missing_one_and_a_file(tmp_path):
    (tmp_path / "empty").mkdir()
    (tmp_path / "plain.md").write_text("x")
    assert folder_list.listed(str(tmp_path / "empty"), SUFFIXES) == {}
    for path in (tmp_path / "missing", tmp_path / "plain.md"):
        with pytest.raises(OSError):
            folder_list.listed(str(path), SUFFIXES)
        assert bank_index._scan_uncached(path) == {}


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS keeps some files compressed")
def test_a_compressed_files_size_is_its_own(tmp_path):
    plain = tmp_path / "plain.md"
    plain.write_text("the same words " * 4000)
    folder = tmp_path / "entities"
    folder.mkdir()
    subprocess.run(["ditto", "--hfsCompression", str(plain), str(folder / "page.md")], check=True)
    assert folder_list.listed(str(folder), SUFFIXES) == _plain(folder)
    assert folder_list.listed(str(folder), SUFFIXES)["page.md"][1] == plain.stat().st_size


@bulk_only
@pytest.mark.parametrize("broken", ["at-once", "half-way"])
def test_a_bulk_answer_in_doubt_is_dropped_whole_and_the_folder_walked(tmp_path, monkeypatch, broken):
    folder = _odd_folder(tmp_path)
    real, walks = folder_list._entries, []

    def doubtful(*args):
        for n, at in enumerate(real(*args)):
            if broken == "at-once" or n == 300:
                raise folder_list._Unsure
            yield at

    plain = folder_list.walked
    monkeypatch.setattr(folder_list, "_entries", doubtful)
    monkeypatch.setattr(folder_list, "walked", lambda *a: walks.append(1) or plain(*a))
    assert folder_list.listed(str(folder), SUFFIXES) == _plain(folder)
    assert walks == [1]


def test_entries_that_do_not_add_up_are_in_doubt():
    whole = (24).to_bytes(4, "little") + bytes(20)
    assert list(folder_list._entries(whole * 2, 48, 2, 0, "<I", 24)) == [0, 24]
    for buf, count in ((whole, 2), ((99).to_bytes(4, "little") + bytes(20), 1), (bytes(24), 1)):
        with pytest.raises(folder_list._Unsure):
            list(folder_list._entries(buf, len(buf), count, 0, "<I", 24))


def test_a_file_removed_during_the_walk_is_left_out_alone(tmp_path, monkeypatch):
    """The walk used to end at the first file that was gone, and the rest of the folder went missing with it."""
    for i in range(40):
        (tmp_path / f"page-{i:02d}.md").write_text("x")
    want, real, gone = _plain(tmp_path), os.scandir, []

    class Removing:
        def __init__(self, path):
            self.it, self.seen = real(path), 0

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.it.close()

        def __iter__(self):
            for entry in self.it:
                self.seen += 1
                if self.seen == 5:
                    os.unlink(entry.path)
                    want.pop(entry.name)
                    gone.append(entry.name)
                yield entry

    monkeypatch.setattr(folder_list.os, "scandir", Removing)
    got = folder_list.walked(str(tmp_path), SUFFIXES)
    if sys.platform == "win32":   # an entry there carries its time and size, so the removed one may still be listed
        got.pop(gone[0], None)
    assert got == want and len(got) == 39


def test_files_that_come_and_go_meanwhile_never_cost_the_others(tmp_path):
    for i in range(1500):
        (tmp_path / f"kept-{i:04d}.md").write_text("x" * (i % 9))
    kept, stop = _plain(tmp_path), threading.Event()

    def churn():
        n = 0
        while not stop.is_set():
            path = tmp_path / f"brief-{n % 50}.md"
            path.write_text("x")
            path.unlink()
            n += 1

    thread = threading.Thread(target=churn)
    thread.start()
    try:
        for _ in range(12):
            got = folder_list.listed(str(tmp_path), SUFFIXES)
            assert {k: v for k, v in got.items() if k.startswith("kept-")} == kept
            assert all(k.startswith(("kept-", "brief-")) for k in got)
    finally:
        stop.set()
        thread.join()


@bulk_only
def test_beside_a_busy_thread_a_listing_does_not_wait_once_a_file(tmp_path):
    """The growth this ends: the walk hands the interpreter lock over twice a file and waits a switch interval for it each
    time, so at 5 ms (Python's default) 2,000 files cost it 10 s or more beside one busy thread. In bulk the hand-offs do
    not grow with the files."""
    for i in range(2000):
        (tmp_path / f"page-{i:04d}.md").write_text("x")
    stop = threading.Event()

    def busy():
        while not stop.is_set():
            sum(i * i for i in range(500))

    thread = threading.Thread(target=busy)
    before = sys.getswitchinterval()
    sys.setswitchinterval(0.005)
    thread.start()
    try:
        began = time.perf_counter()
        assert len(folder_list.listed(str(tmp_path), SUFFIXES)) == 2000
        took = time.perf_counter() - began
    finally:
        stop.set()
        thread.join()
        sys.setswitchinterval(before)
    assert took < 2.0, f"{took:.1f} s for 2,000 files"

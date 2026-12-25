"""G149 (2026-12-25): what a note waits for beside its own work. The recall process's turn on a busy machine, one safety
check shared by notes that end together, the index's catch-up only once no answer is being built, the vector's lookup
inside its own time, and a note the check dropped counted as dropped. Synthetic bank."""
from __future__ import annotations

import asyncio
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from api import hook_server
from api.services import hook_recall, osproc, search_index, sensitive_hold, telemetry
from test_hook_context_route import URL, client  # noqa: F401
from test_hook_recall import bank  # noqa: F401 — the same synthetic bank

REPO = Path(__file__).resolve().parents[2]
ASK = {"event": "user_prompt_submit", "harness": "claude-code", "session_id": "s-1",
       "prompt": "How is the Alpha Project going?", "cwd": "/home/example"}


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS's own scheduling classes")
def test_every_thread_of_the_recall_process_gets_a_waiting_persons_turn():
    code = ("import ctypes, threading\nfrom concurrent.futures import ThreadPoolExecutor\nfrom api import hook_server\n"
            "q = ctypes.CDLL(None).qos_class_self\nseen = [q()]\nhook_server.every_thread_for_the_person()\nseen.append(q())\n"
            "t = threading.Thread(target=lambda: seen.append(q())); t.start(); t.join()\n"
            "seen.append(ThreadPoolExecutor(1).submit(q).result())\nprint(seen[0] != 0x21, seen[1:] == [0x21] * 3)")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=120)
    assert out.stdout.split() == ["True", "True"], out.stderr[-500:]


def test_elsewhere_the_turn_stays_as_it_was(monkeypatch):
    monkeypatch.setattr(osproc, "_RAISE", None)
    assert osproc.for_the_person() is False


def test_notes_that_end_together_share_one_look_and_a_later_one_looks_again(bank, monkeypatch):  # noqa: F811
    looks, go = [], threading.Event()

    def look(path):
        looks.append(path)
        if len(looks) == 1:
            go.wait(10)
        return {"value-%d" % len(looks): "mark"}

    monkeypatch.setattr(sensitive_hold, "_look", look)
    got: list = []
    ts = [threading.Thread(target=lambda: got.append(sensitive_hold._unchecked_marks(bank))) for _ in range(6)]
    ts[0].start()
    while not looks:
        time.sleep(0.01)
    for t in ts[1:]:
        t.start()
    until = time.monotonic() + 10
    while sensitive_hold._LOOKS._running[str(bank)].parked < 5 and time.monotonic() < until:
        time.sleep(0.01)
    go.set()
    for t in ts:
        t.join(10)
    # the five that came while the first looked share one look of their own: never one begun before they asked
    assert len(looks) == 2 and sorted(str(g) for g in got) == ["{'value-1': 'mark'}"] + ["{'value-2': 'mark'}"] * 5
    sensitive_hold._unchecked_marks(bank)
    assert len(looks) == 3


def test_the_catch_up_waits_until_no_answer_is_being_built(monkeypatch):
    monkeypatch.setattr(hook_server, "QUIET_S", 0.02)
    ran: list = []
    monkeypatch.setattr(search_index, "catch_up", lambda banks: ran.append(list(banks)))

    async def go():
        held = hook_server.CatchUp()
        held.answering = 1               # another session's note is still being built
        held.later(["bank"])
        held.later(["bank"])
        await asyncio.sleep(0.2)
        assert ran == []
        held.answering = 0
        await asyncio.sleep(0.2)
        assert ran == [["bank", "bank"]], "once, with all it was told"
        monkeypatch.setattr(hook_server, "CATCH_UP_WITHIN_S", 0.05)
        held.answering = 1               # messages that never pause
        held.later(["bank"])
        await asyncio.sleep(0.4)
        assert len(ran) == 2

    asyncio.run(go())


def test_a_slow_lookup_leaves_the_word_order_and_the_time_for_the_note(tmp_path):
    slow = threading.Event()
    by = time.monotonic() + hook_recall.RANKS_RESERVE_S + 0.1
    try:
        assert hook_recall._in_time(lambda *_a: slow.wait(5) and {"a": 0}, tmp_path, "x", by, time.monotonic) is None
        assert by - time.monotonic() > hook_recall.RANKS_RESERVE_S / 2
    finally:
        slow.set()
    assert hook_recall._in_time(lambda *_a: {"a": 0}, tmp_path, "x", time.monotonic() + 5, time.monotonic) == {"a": 0}
    assert hook_recall._in_time(lambda *_a: {"a": 0}, tmp_path, "x", None, time.monotonic) == {"a": 0}


def test_a_note_nobody_could_check_is_counted_as_dropped_and_shows_its_pages_next_time(client, monkeypatch):  # noqa: F811
    from api.routers import capture

    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 5.0)
    real = capture._held_note

    async def never(*_a, **_k):
        return None

    monkeypatch.setattr(capture, "_held_note", never)
    got = client.post(URL, json=ASK).json()
    assert got["additionalContext"] is None and got["injected"] == [] and got["shown"] is None
    monkeypatch.setattr(capture, "_held_note", real)
    again = client.post(URL, json={**ASK, "prompt": "alpha project budget?"}).json()
    assert again["reason"] == "injected" and again["injected"] == ["alpha-project"], "never 'recently shown': it was not"
    first, second = [e.refs for e in telemetry.read_events() if e.kind == telemetry.HOOK_RECALL_KIND]
    assert first["reason"] == "injected" and first["dropped"] is True and "dropped" not in second


def test_pages_already_built_go_out_when_the_open_question_is_late(client, monkeypatch):  # noqa: F811
    go = threading.Event()
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 1.0)
    monkeypatch.setattr(hook_recall, "_open_question", lambda *_a, **_k: (go.wait(2), (None, None))[1])
    try:
        got = client.post(URL, json={**ASK, "session_id": "s-question"}).json()
    finally:
        go.set()
    assert got["reason"] == "injected" and got["injected"] == ["alpha-project"] and "Alpha Project" in got["additionalContext"]


def test_a_far_deadline_is_a_wait_every_system_accepts(tmp_path, monkeypatch):
    """Windows refuses a wait of more than about 49 days (``OverflowError``); the Mac's limit is 292 years."""
    asked: list[float] = []

    class Pool:
        def submit(self, fn, *args):
            return self

        def result(self, timeout):
            asked.append(timeout)
            return {"alpha-project": 1}

    monkeypatch.setattr(hook_recall, "_RANKS", Pool())
    assert hook_recall._in_time(None, tmp_path, "alpha", 10**9, lambda: 0.0) == {"alpha-project": 1}
    assert asked == [60.0]

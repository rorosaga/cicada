"""G149 (2026-12-22): the ledger row of a note its budget cut off says which step was running and what the note came to
once its thread ended, so a day of rows tells a lost memory from a message there was nothing to say on. Names of steps
and numbers only. Synthetic bank."""
from __future__ import annotations

import json
import threading
import time

import pytest

from api.services import hook_recall, telemetry
from test_hook_context_route import URL, client  # noqa: F401
from test_hook_recall import bank  # noqa: F401 — the same synthetic bank


def _rows():
    return [e for e in telemetry.read_events() if e.kind == telemetry.HOOK_RECALL_KIND]


def _wait_for_row():
    until = time.monotonic() + 10
    while not _rows() and time.monotonic() < until:
        time.sleep(0.02)
    return _rows()


def _late(client, monkeypatch, step: str, prompt: str):  # noqa: F811
    """One message whose note stops at ``step`` until the route has answered."""
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 1.0)   # a loaded machine still reaches the held step
    go, real, late, before = threading.Event(), getattr(hook_recall, step), hook_recall.record_late, []

    def held(*a, **k):
        go.wait(10)
        return real(*a, **k)

    def cut_off(*a, **k):
        late(*a, **k)
        before.extend(_rows())   # the answer has gone, the note's thread is still held: no row yet
        go.set()

    monkeypatch.setattr(hook_recall, step, held)
    monkeypatch.setattr(hook_recall, "record_late", cut_off)
    got = client.post(URL, json={"event": "user_prompt_submit", "harness": "claude-code", "session_id": "s-late",
                                 "prompt": prompt, "cwd": "/home/example"}).json()
    return got, before, _wait_for_row()


@pytest.mark.parametrize("prompt,step,late_step,would,shows", [
    ("How is the Alpha Project going?", "_live_claim_rows", "pages", "injected", True),
    ("convert the zebra marmalade spreadsheet", "topic_lines", "topic", "no_match", False),
])
def test_a_late_row_says_where_and_whether_there_was_anything_to_say(client, monkeypatch, prompt, step, late_step,  # noqa: F811
                                                                     would, shows):
    got, before, rows = _late(client, monkeypatch, step, prompt)
    assert got["reason"] == "timeout" and got["additionalContext"] is None
    assert before == [] and len(rows) == 1, "one row, once the note's thread ended"
    refs = rows[0].refs
    assert refs["reason"] == "timeout" and refs["late_in"] == "note" and refs["late_step"] == late_step
    assert refs["would"] == would and (refs["would_show"] > 0) is shows
    assert refs["done_ms"] >= 900 and set(refs["steps"]) <= set(hook_recall.STEPS) and "names" in refs["steps"]
    raw = json.dumps(refs).lower()
    assert not any(w in raw for w in ("zebra", "marmalade", "going"))


def test_a_thread_that_never_ends_still_leaves_its_row_once(monkeypatch):
    monkeypatch.setattr(hook_recall, "LATE_ROW_S", 0.05)
    written: list = []
    ready = hook_recall.Ready()
    ready.when_finished(lambda: written.append(ready.whole))
    time.sleep(0.5)
    ready.finished("injected", 1)
    assert written == [None]
    done = hook_recall.Ready()
    done.finished("no_match", 0)
    done.when_finished(lambda: written.append(done.whole["would"]))
    assert written == [None, "no_match"]

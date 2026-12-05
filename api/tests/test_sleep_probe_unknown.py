"""A slow `/sleep/status` is "unknown", never "Sleep is running" (write_gate, 2026-12-05).

Sleep was idle and every stdio write was refused for minutes because the probe's 2 s timeout counted as "running"
while a loaded backend answered in 4-11 s. The probe now asks once more, patiently; an answer that never comes is
unknown: the stdio door still writes nothing (its only gate), but says "too busy to say", not "consolidating".
No test reaches a live backend: `urllib.request.urlopen` is replaced.
"""
from __future__ import annotations

import io
import json
import socket
import urllib.error
import urllib.request

import pytest

from _synthetic_bank import _bank
from api.services import mcp_tools

_REAL_PROBE = mcp_tools._backend_sleep_running   # conftest swaps it for every other test


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _status(body: dict) -> _Resp:
    return _Resp(json.dumps(body).encode())


@pytest.fixture
def asked(monkeypatch):
    """Script `urlopen`: a list of outcomes, one per call; the timeouts it was given are recorded."""
    monkeypatch.setattr(mcp_tools, "_backend_sleep_running", _REAL_PROBE)
    calls: list[float] = []
    script: list = []

    def fake(req, timeout=None):
        calls.append(timeout)
        outcome = script.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return calls, script


def test_a_slow_status_is_asked_again_patiently_and_idle_wins(asked):
    calls, script = asked
    script += [socket.timeout("slow"), _status({"status": "idle", "writing": False})]
    assert mcp_tools._backend_sleep_running("http://x", {}) is False
    assert calls == [mcp_tools.SLEEP_PROBE_TIMEOUT_S, mcp_tools.SLEEP_PROBE_PATIENT_S]
    assert mcp_tools.SLEEP_PROBE_PATIENT_S >= 12   # the live backend measured 4-11 s


def test_a_status_that_never_answers_is_unknown_not_running(asked):
    calls, script = asked
    script += [socket.timeout("slow"), TimeoutError("slower")]
    assert mcp_tools._backend_sleep_state("http://x", {}) == "unknown"


def test_a_backend_that_is_down_means_no_cycle(asked):
    _, script = asked
    script += [urllib.error.URLError(ConnectionRefusedError())]
    assert mcp_tools._backend_sleep_running("http://x", {}) is False


def test_sleep_really_running_is_running_without_a_second_ask(asked):
    calls, script = asked
    script += [_status({"status": "running", "writing": True})]
    assert mcp_tools._backend_sleep_state("http://x", {}) == "running"
    assert len(calls) == 1


def _ctx(tmp_path):
    memory = _bank(tmp_path)
    return mcp_tools.ToolContext(memory_path=lambda: memory, session_id="ses_2026-12-05_c0ffee00", harness="claude-code")


def test_an_unknown_write_says_too_busy_and_writes_nothing(tmp_path, asked):
    _, script = asked
    script += [socket.timeout("a"), socket.timeout("b")]
    ctx = _ctx(tmp_path)
    out = mcp_tools.write_claim(ctx, "alpha-project", "uses", "sqlite-vec", None, None, None, None)
    assert out == mcp_tools.SLEEP_UNKNOWN
    assert "too busy to say" in out
    page = ctx.memory_path() / "entities" / "alpha-project.md"
    assert not page.exists() or "sqlite-vec" not in page.read_text()


def test_a_slow_but_idle_status_lets_the_write_through(tmp_path, asked):
    _, script = asked
    script += [socket.timeout("slow"), _status({"status": "idle", "writing": False})]
    out = mcp_tools.write_claim(_ctx(tmp_path), "alpha-project", "uses", "sqlite-vec", None, None, None, None)
    assert out.startswith("Recorded")


def test_a_really_running_sleep_still_refuses_as_consolidating(tmp_path, asked):
    _, script = asked
    script += [_status({"status": "running", "writing": True})]
    out = mcp_tools.add_backlog_item(_ctx(tmp_path), "alpha-project", "An idea", "the reasoning")
    assert out == mcp_tools.BACKLOG_SLEEPING


def test_a_door_with_its_own_answer_never_probes_over_http(tmp_path, asked):
    calls, _ = asked
    ctx = _ctx(tmp_path)
    ctx.sleep_probe = lambda: False   # the /tool door asks Sleep in-process
    assert ctx.sleep_running() is False
    assert calls == []

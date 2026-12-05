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


# --- write_gate2 (2026-12-05): the probe asks the light question, so an idle Sleep is never "too busy to say" ----------


def test_every_probe_asks_the_brief_answer_never_the_full_status(asked):
    seen = []
    calls, script = asked

    def fake(req, timeout=None):
        seen.append(req.full_url)
        return _status({"status": "idle", "writing": False})

    urllib.request.urlopen = fake   # `asked` restores it
    assert mcp_tools._backend_sleep_running("http://x", {}) is False
    assert seen == ["http://x/sleep/status?brief=1"]


def test_the_full_status_being_slow_cannot_refuse_a_write_while_sleep_is_idle(monkeypatch, tmp_path):
    """The reproduction: idle Sleep, a backend whose FULL status takes 5 s (queue walk + git log under load). The
    brief answer comes from memory, so the write's probe never waits on it, and the write goes through."""
    from fastapi.testclient import TestClient

    from api import main
    from api.services import sleep_cycle, sleep_debt

    async def slow_debt(*a, **k):
        raise AssertionError("the brief answer must not walk the queue")

    monkeypatch.setattr(sleep_debt, "compute", slow_debt)
    state = sleep_cycle.get_sleep_state()
    state.status = "idle"
    body = TestClient(main.app).get("/sleep/status", params={"brief": 1}).json()
    assert body["status"] == "idle" and body["writing"] is False and set(body) == {"status", "writing", "cycle_id"}


def test_the_brief_answer_says_running_only_while_sleep_holds_the_pages(monkeypatch):
    from fastapi.testclient import TestClient

    from api import main
    from api.services import sleep_cycle

    state = sleep_cycle.get_sleep_state()
    client = TestClient(main.app)
    try:
        state.status, state.drain_run = "running", False
        assert client.get("/sleep/status?brief=1").json()["writing"] is True
        state.drain_run, state.writing = True, False   # a drain between batches: running, not writing
        brief = client.get("/sleep/status?brief=1").json()
        assert brief["status"] == "running" and brief["writing"] is False
    finally:
        state.status, state.drain_run, state.writing, state.cycle_id = "idle", False, False, None


def test_a_probe_that_errors_is_not_running_and_not_unknown(asked):
    from api.services import sleep_probe

    _, script = asked
    script += [urllib.error.HTTPError("http://x", 500, "boom", {}, None)]
    assert sleep_probe.ask("http://x", {}, 1) == sleep_probe.ERROR
    script += [urllib.error.HTTPError("http://x", 500, "boom", {}, None)]
    assert mcp_tools._backend_sleep_state("http://x", {}) == "idle"


def test_claim_recovery_asks_through_the_same_probe_and_fails_closed(monkeypatch):
    from api.services import claim_recovery, sleep_probe

    for answer, holding in ((sleep_probe.IDLE, False), (sleep_probe.RUNNING, True), (sleep_probe.UNKNOWN, True),
                            (sleep_probe.DOWN, True), (sleep_probe.ERROR, True)):
        monkeypatch.setattr(sleep_probe, "ask", lambda url, headers, timeout, need_writing=False, a=answer: a)
        assert claim_recovery.backend_sleep_holding() is holding

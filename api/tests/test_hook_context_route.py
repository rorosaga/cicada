"""G149 R-H1/R-H6/R-H7/R-H9/R-H16 — POST /capture/hook-context over a
synthetic bank: the shape, the session window, the budget, the demo rule and
the ledger row. No real bank, no network."""
from __future__ import annotations

import time

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_registry, handshake, hook_recall, recall_text, telemetry
from test_hook_recall import _index, _page, bank  # noqa: F401 — the same synthetic bank

URL = "/capture/hook-context"
ROOM_S = 20.0


def _body(prompt: str | None = "How is the Alpha Project going?", *, event="user_prompt_submit", session="s-1",
          harness="claude-code", model=None):
    return {"event": event, "harness": harness, "session_id": session, "cwd": "/home/example/alpha-project",
            "prompt": prompt, "model": model}


@pytest.fixture(autouse=True)
def _clean():
    hook_recall.reset()
    yield
    hook_recall.reset()
    config.get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _room_for_a_loaded_machine(monkeypatch):
    """Most tests here are about what comes back, not how fast: a note stalled past its 300 ms on a slow runner came back
    late and turned an unrelated PR red (2026-12-23, as in ``test_hook_recall_privacy``). A test about a limit sets it."""
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", ROOM_S)
    monkeypatch.setattr(hook_recall, "PRIMER_BUDGET_S", ROOM_S)


@pytest.fixture
def client(bank, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    config.get_settings.cache_clear()
    return TestClient(main.app)


def test_a_named_page_comes_back_as_the_note(client):
    r = client.post(URL, json=_body())
    assert r.status_code == 200, r.text
    data = r.json()
    assert set(data) == {"additionalContext", "injected", "reason", "latencyMs", "shown"}
    assert data["injected"] == ["alpha-project"] and data["reason"] == "injected"
    assert data["additionalContext"].startswith(recall_text.RECALL_HEADER)
    assert isinstance(data["latencyMs"], int) and data["latencyMs"] >= 0


def test_a_miss_is_null_and_says_why(client):
    data = client.post(URL, json=_body("fix the failing test in the parser")).json()
    assert (data["additionalContext"], data["injected"], data["reason"]) == (None, [], "no_match")


def test_the_window_holds_across_requests_and_session_start_resets_it(client):
    assert client.post(URL, json=_body()).json()["reason"] == "injected"
    assert client.post(URL, json=_body("alpha project budget?")).json()["reason"] == "recently_shown"
    assert client.post(URL, json=_body("alpha project?", session="s-2")).json()["reason"] == "injected"
    start = client.post(URL, json=_body(None, event="session_start")).json()
    assert start["reason"] == "primer" and start["injected"] == []
    assert start["additionalContext"].startswith(recall_text.PRIMER_HEADER)
    assert client.post(URL, json=_body("alpha project")).json()["reason"] == "injected"


def test_past_the_budget_nothing_is_injected_and_the_window_is_untouched(client, monkeypatch):
    real = hook_recall.prompt_context

    def slow(*a, **k):
        time.sleep(0.2)
        return real(*a, **k)

    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 0.05)
    monkeypatch.setattr(hook_recall, "prompt_context", slow)
    data = client.post(URL, json=_body()).json()
    assert (data["additionalContext"], data["reason"]) == (None, "timeout")
    time.sleep(0.25)  # the worker finishes; its answer must not have aged the window
    monkeypatch.setattr(hook_recall, "prompt_context", real)
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", ROOM_S)
    assert client.post(URL, json=_body()).json()["reason"] == "injected"


def test_past_the_budget_the_finished_pages_go_out(client, monkeypatch):
    """G149 (2026-12-08): a leg after the pages that overruns (the unread conversations on a long message) costs only
    itself; the pages already built are the note, and the session's window counts them as shown."""
    real = hook_recall._with_unread

    def slow(*a, **k):
        time.sleep(1.5)
        return real(*a, **k)

    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 1.0)   # the pages get a second on a slow machine
    monkeypatch.setattr(hook_recall, "_with_unread", slow)
    data = client.post(URL, json=_body()).json()
    assert data["reason"] == "injected" and data["injected"] == ["alpha-project"]
    assert data["additionalContext"].startswith(recall_text.RECALL_HEADER)
    assert data["latencyMs"] < 1500
    time.sleep(0.6)
    monkeypatch.setattr(hook_recall, "_with_unread", real)
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", ROOM_S)
    assert client.post(URL, json=_body("alpha project budget?")).json()["reason"] == "recently_shown"


def test_a_session_start_past_its_budget_still_gets_the_primer(client, monkeypatch):
    """G274 (2026-12-11): the walk for where the last session stopped overran on 60% of starts and took the primer with
    it. The primer is built first and goes out whole; only the pointer is missing."""
    real = hook_recall.continuity.assemble

    def slow(*a, **k):
        time.sleep(0.5)
        return real(*a, **k)

    monkeypatch.setattr(hook_recall.continuity, "assemble", slow)
    monkeypatch.setattr(hook_recall, "PRIMER_BUDGET_S", 0.25)
    body = {**_body(None, event="session_start"), "cwd": "/tmp/alpha-project", "source": "startup"}
    data = client.post(URL, json=body).json()
    assert data["reason"] == "primer" and data["latencyMs"] < 500
    assert data["additionalContext"].startswith(recall_text.PRIMER_HEADER)
    assert handshake.session_contract() in data["additionalContext"]


@pytest.fixture
def behind_utc(monkeypatch):
    """A zone twelve hours behind UTC, where the local date trails the ledger's UTC day for half of every day."""
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset unavailable on this platform")
    monkeypatch.setenv("TZ", "Etc/GMT+12")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_session_starts_that_got_nothing_are_counted_where_a_person_looks(bank, monkeypatch, tmp_path, behind_utc):  # noqa: F811
    """G274: 60% of the starts on one machine got nothing for two months and no surface said so. Counts per harness,
    from the ledger's enums; a prompt's row and an install with no bank are no session start."""
    from datetime import date

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    say = hook_recall.Injection
    whole = say("x" * 6000, (), "primer", continuity="latest")
    late = say("x" * 6000, (), "primer", continuity="deadline")
    bare = say("x" * 200, (), "primer", continuity="latest")
    for harness, event, note in [("claude-code", "session_start", whole), ("claude-code", "session_start", late),
                                 ("claude-code", "session_start", bare),
                                 ("claude-code", "session_start", say.none("timeout")),
                                 ("codex", "session_start", say.none("error")),
                                 ("claude-code", "session_start", say.none("no_bank")),
                                 ("claude-code", "user_prompt_submit", say.none("timeout"))]:
        hook_recall.record(event, harness, note, latency_ms=10, model=None, bank="b")
    assert hook_recall.session_starts() == {"claude-code": {"starts": 4, "empty": 1, "bare": 1, "late": 1},
                                            "codex": {"starts": 1, "empty": 1, "bare": 0, "late": 0}}
    assert hook_recall.session_starts(today=date(2020, 1, 1)) == {}
    assert hook_recall.session_start_lines()[0] == (
        "Session starts, last 7 days, Claude Code: 4, 1 with the whole note, 1 without where the last one stopped, "
        "1 with a line but no primer, 1 with nothing")
    hook_recall.record("session_start", "codex", whole, latency_ms=10, model=None, bank="b", dropped=True)
    assert hook_recall.session_starts()["codex"] == {"starts": 2, "empty": 2, "bare": 0, "late": 0}, "built, never sent"


def test_a_failure_is_an_empty_answer_never_a_500(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("anything")

    monkeypatch.setattr(hook_recall, "prompt_context", boom)
    r = client.post(URL, json=_body())
    assert r.status_code == 200 and r.json()["reason"] == "error" and r.json()["additionalContext"] is None


def test_the_body_is_validated(client):
    assert client.post(URL, json=_body(harness="cursor")).status_code == 422
    assert client.post(URL, json=_body(event="stop")).status_code == 422
    assert client.post(URL, json=_body("x" * (hook_recall.PROMPT_MAX_CHARS + 1))).status_code == 422
    assert client.post(URL, json={**_body(), "session_id": ""}).status_code == 422


def test_the_prompt_can_only_travel_in_the_body():
    (route,) = [r for r in main.app.routes if isinstance(r, APIRoute) and r.path == URL]
    assert route.methods == {"POST"} and route.dependant.query_params == []


def test_the_route_needs_the_bearer_token(bank, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(bank))
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    config.get_settings.cache_clear()
    assert TestClient(main.app).post(URL, json=_body()).status_code == 401


def test_the_demo_is_never_read_and_its_real_twin_is(tmp_path, monkeypatch):
    from test_demo_capture import _client, _demo, _open_demo_without_stamps, _root

    # What is read is under test, not the 300 ms budget: a loaded CI shard ran past it once and answered null.
    monkeypatch.setattr(hook_recall, "PROMPT_BUDGET_S", 10.0)
    root = _root(tmp_path)
    bank_registry.create_bank(root, "work")
    work = bank_registry.bank_dir(root, "work")
    demo = _demo(root)
    for memory, summary in ((work, "The real one."), (demo, "Made-up demo text.")):
        (memory / "entities").mkdir(parents=True, exist_ok=True)
        _page(memory, "alpha-project", "Alpha Project", "project", summary=summary)
        _index(memory)
    bank_registry.activate_bank(root, "work")
    bank_registry.activate_bank(root, "demo")
    data = _client(root, monkeypatch).post(URL, json=_body()).json()
    assert "The real one." in (data["additionalContext"] or ""), data["reason"]
    assert "Made-up" not in data["additionalContext"]

    other = tmp_path / "other"
    other.mkdir()
    root2 = _root(other)
    bank_registry.create_bank(root2, "work")
    _demo(root2)
    _open_demo_without_stamps(root2)
    data = _client(root2, monkeypatch).post(URL, json=_body()).json()
    assert (data["additionalContext"], data["reason"]) == (None, "no_bank")


def test_one_ledger_row_per_firing_ids_and_enums_only_filed_beside_reads(client, monkeypatch):
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    client.post(URL, json=_body(model="claude-example-1"))
    client.post(URL, json=_body(None, event="session_start", model="not a model id!"))
    rows = [e for e in telemetry.read_events() if e.kind == telemetry.HOOK_RECALL_KIND]
    assert len(rows) == 2
    first = rows[0]
    assert set(first.refs) == {"harness", "event", "reason", "injected", "entity_ids", "inbox", "tokens",
                               "latency", "model", "continuity", "rendering", "registry",   # G110: enums only
                               "stages", "late_in", "cpu_ms",   # the stage clock: numbers and stage names only
                               "steps", "late_step"}   # G149: the parts of the note stage, a prompt's row only
    assert set(first.refs["steps"]) <= set(hook_recall.STEPS) and first.refs["late_step"] is None
    assert all(type(v) is int and v >= 0 for v in first.refs["steps"].values())
    assert "steps" not in rows[1].refs, "a session start has no note stage"
    for row in rows:
        assert set(row.refs["stages"]) <= set(hook_recall.STAGES) and "queue" in row.refs["stages"]
        assert all(type(v) is int and v >= 0 for v in row.refs["stages"].values())
        assert row.refs["late_in"] is None and type(row.refs["cpu_ms"]) is int
    assert {"primer", "registry"} <= set(rows[1].refs["stages"]), "a start times its primer and its registry write"
    assert first.refs["entity_ids"] == ["alpha-project"] and first.refs["model"] == "claude-example-1"
    assert rows[1].refs["model"] is None, "only an id-shaped model string is kept"
    assert first.stage == "hook_recall" and first.billing == "free" and first.connection is None
    assert telemetry.HOOK_RECALL_KIND in telemetry.NON_SPEND_KINDS
    month = first.ts[:7]
    assert telemetry.HOOK_RECALL_KIND in telemetry.ledger_file(month, kind="read").read_text()
    events = telemetry.ledger_file(month)
    assert not events.exists() or telemetry.HOOK_RECALL_KIND not in events.read_text(), \
        "R-H9: a hook row must never tick the app's consumption domain (G124 M2)"


def test_a_prompt_then_an_interruption_moves_the_sessions_signal_there_and_back(client, bank, tmp_path, monkeypatch):  # noqa: F811
    """Ruling 119 (2): the open project page hears both through the change signal; the answer says nothing."""
    from api.services import continuity_sessions, sync_service

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "cicada-home"))
    sid = "11111111-2222-4333-8444-555555555555"
    sessions = lambda: sync_service.components(bank, keys=("sessions",))["sessions"]  # noqa: E731
    assert sessions() == "0"
    client.post(URL, json=_body(session=sid))
    assert sessions() != "0" and [r["session_id"] for r in continuity_sessions.working(bank)] == [sid]
    busy = sessions()
    r = client.post(URL, json={"event": "at_work", "harness": "claude-code", "session_id": sid})
    assert r.json()["reason"] == "at_work" and r.json()["additionalContext"] is None and sessions() == busy, \
        "still going: kept, and no page is asked to look again"
    r = client.post(URL, json={"event": "turn_interrupted", "harness": "claude-code", "session_id": sid})
    assert r.status_code == 200 and r.json()["additionalContext"] is None and r.json()["reason"] == "turn_over"
    assert sessions() == "0"


def test_a_stop_capture_ends_the_turn_and_a_flush_in_the_middle_does_not(client, bank, tmp_path, monkeypatch):  # noqa: F811
    from api.services import continuity_sessions

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "cicada-home"))
    sid = "11111111-2222-4333-8444-555555555555"
    client.post(URL, json=_body(session=sid))
    for event, left in (("PreCompact", 1), ("Stop", 0)):
        client.post("/capture/transcript", json={"harness": "claude-code", "session_id": sid, "hook_event": event,
                                                 "transcript_path": "/nowhere/x.jsonl", "cwd": "/home/example"})
        assert len(continuity_sessions.working(bank)) == left, event

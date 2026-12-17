"""G237, token run lever 2: Sleep's calls on a Claude key through the Message Batches API, off by default.

No network: `anthropic_stub` is the server, batches included. What is pinned: off means nothing changes; on, only a
Sleep call goes, beside the calls made with it, at half the price, with the request the live call would send; and a
call the batch did not answer goes live once, so a night never stops on a batch.
"""
from __future__ import annotations

import threading

import pytest

pytest.importorskip("anthropic")

import litellm

from api.config import Settings
from api.services import agent_engine, anthropic_batch, anthropic_engine, providers
from api.tests.anthropic_stub import StubAnthropic

MODEL = "anthropic/claude-haiku-5-5"
SYSTEM = "You extract facts. " * 200
SLEEP = "sleep:test-cycle"
ASK = "ask:test"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(anthropic_batch, "GATHER_S", 0.3)
    monkeypatch.setattr(anthropic_batch, "POLL_S", 0.01)
    for scope in (SLEEP, ASK):
        agent_engine.reset_breaker(scope=scope)
    yield
    for scope in (SLEEP, ASK):
        agent_engine.reset_breaker(scope=scope)
    anthropic_engine.reset_clients()


def _fn(events, *, scope=SLEEP, batch=True, **settings_kw):
    settings = Settings(llm_mode="byok", litellm_model=MODEL, sleep_batch_api=batch, **settings_kw)
    return providers.resolve_llm_fn(settings, model=MODEL, completion=litellm.completion, stage="extraction",
                                    sink=events.append, bank="b", scope=scope)


def _msgs(user):
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def _together(fn, n):
    """``n`` calls made at once, as a fanned-out stage makes them. Returns each caller's own answer, in order."""
    out: list = [None] * n

    def one(i):
        out[i] = fn(messages=_msgs(f"conversation {i}"), response_format={"type": "json_object"})
    threads = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return [r.choices[0].message.content for r in out]


def test_off_by_default_and_off_changes_nothing(monkeypatch):
    assert Settings().sleep_batch_api is False
    stub = StubAnthropic(answer=lambda b: '{"ok": 1}')
    stub.install(monkeypatch)
    _fn([], batch=False)(messages=_msgs("c"), response_format={"type": "json_object"})
    assert stub.batches == [] and stub.requests[0]["stream"] is True


def test_calls_made_together_go_as_one_batch_each_gets_its_own_answer(monkeypatch):
    stub = StubAnthropic(answer=lambda b: '{"said": "%s"}' % b["messages"][0]["content"])
    stub.install(monkeypatch)
    answers = _together(_fn([]), 5)
    assert len(stub.batches) == 1 and len(stub.batches[0]) == 5
    assert answers == ['{"said": "conversation %d"}' % i for i in range(5)]


def test_a_batched_request_is_the_live_one_without_the_stream(monkeypatch):
    live = StubAnthropic(answer=lambda b: "{}")
    live.install(monkeypatch)
    _fn([], batch=False)(messages=_msgs("c"), response_format={"type": "json_object"},
                         extra_body={"reasoning": {"enabled": False}})
    sent_live = {k: v for k, v in live.requests[0].items() if k != "stream"}
    batched = StubAnthropic(answer=lambda b: "{}")
    batched.install(monkeypatch)
    _fn([])(messages=_msgs("c"), response_format={"type": "json_object"},
            extra_body={"reasoning": {"enabled": False}})
    assert batched.batches[0] == [sent_live]


def test_a_batched_answer_costs_half_and_its_tokens_are_the_same(monkeypatch):
    live_events: list = []
    StubAnthropic(answer=lambda b: "{}").install(monkeypatch)
    _fn(live_events, batch=False)(messages=_msgs("c"))
    batch_events: list = []
    StubAnthropic(answer=lambda b: "{}").install(monkeypatch)
    _fn(batch_events)(messages=_msgs("c"))
    (live,), (batched,) = live_events, batch_events
    assert (batched.input_tokens, batched.output_tokens) == (live.input_tokens, live.output_tokens)
    assert batched.cost_usd == pytest.approx(live.cost_usd * anthropic_batch.PRICE_SHARE, abs=1e-6)


def test_only_sleep_goes_an_ask_stays_live(monkeypatch):
    stub = StubAnthropic(answer=lambda b: "{}")
    stub.install(monkeypatch)
    _fn([], scope=ASK)(messages=_msgs("c"))
    assert stub.batches == [] and stub.requests[0]["stream"] is True


def test_a_call_the_batch_did_not_answer_goes_live_once(monkeypatch):
    stub = StubAnthropic(answer=lambda b: '{"ok": 1}', batch_errored=1)
    stub.install(monkeypatch)
    events: list = []
    answers = _together(_fn(events), 3)
    assert answers == ['{"ok": 1}'] * 3
    live = [r for r in stub.requests if "_batch" not in r]
    assert len(live) == 1 and live[0]["stream"] is True
    assert sorted(e.cost_usd > 0 for e in events) == [True] * 3


def test_a_batch_that_cannot_be_sent_sends_its_calls_live(monkeypatch):
    stub = StubAnthropic(answer=lambda b: "{}", batch_create_status=429)
    stub.install(monkeypatch)
    assert _together(_fn([]), 3) == ["{}"] * 3
    assert stub.batches == [] and sum(r.get("stream") is True for r in stub.requests) == 3


def test_a_batch_still_open_at_the_bound_is_canceled_and_its_calls_go_live(monkeypatch):
    monkeypatch.setattr(anthropic_batch, "WAIT_S", 0.2)
    stub = StubAnthropic(answer=lambda b: "{}", batch_polls=10_000)
    stub.install(monkeypatch)
    assert _together(_fn([]), 2) == ["{}"] * 2
    assert stub.batches_canceled == ["msgbatch_stub1"]
    assert sum(r.get("stream") is True for r in stub.requests) == 2


def test_what_a_canceled_batch_had_answered_is_used_not_paid_twice(monkeypatch):
    monkeypatch.setattr(anthropic_batch, "WAIT_S", 0.2)
    stub = StubAnthropic(answer=lambda b: "{}", batch_polls=10_000, cancel_answers=True)
    stub.install(monkeypatch)
    assert _together(_fn([]), 2) == ["{}"] * 2
    assert stub.batches_canceled and not any(r.get("stream") for r in stub.requests)


def test_a_batched_call_takes_no_machine_permit(monkeypatch):
    """The permit bounds `claude` processes on this machine; a batched call is a thread waiting on a batch, so a
    limit of one would otherwise send one request a batch."""
    stub = StubAnthropic(answer=lambda b: "{}")
    stub.install(monkeypatch)
    _together(_fn([], agent_max_concurrency=1), 4)
    assert [len(b) for b in stub.batches] == [4]

"""The usage log keeps how many of a call's output tokens went to thinking, where the engine reports it: a number, never
the words, and empty (never 0) when the engine said nothing."""
from __future__ import annotations

import copy
import json

import pytest

from api.config import Settings
from api.services import agent_engine, cli_engines, codex_engine, providers, telemetry
from api.tests.anthropic_stub import StubAnthropic

MESSAGES = [{"role": "system", "content": "Read."}, {"role": "user", "content": "alpha-project shipped."}]


def _logged(shim) -> int | None:
    return telemetry.usage_from_response(shim)["thinking_tokens"]


@pytest.mark.parametrize("details, want", [
    ({"thinking_tokens": 163}, 163), ({"thinking_tokens": 0}, 0), (None, None), ({}, None), ({"thinking_tokens": None}, None),
    ({"thinking_tokens": "some words"}, None), ({"thinking_tokens": True}, None),
])
def test_claude_code_on_the_plan(agent_envelopes, details, want):
    envelope = copy.deepcopy(agent_envelopes["success"])
    envelope["usage"].pop("output_tokens_details", None)
    if details is not None:
        envelope["usage"]["output_tokens_details"] = details
    shim = agent_engine.response_shim(envelope, "sonnet")
    assert _logged(shim) == want
    assert telemetry.usage_from_response(shim)["output_tokens"] == 57   # a part of the output, never added to it


@pytest.mark.parametrize("reported", [163, 0, None])
def test_a_claude_key_writes_the_number_on_its_row(monkeypatch, reported):
    stub = StubAnthropic(answer=lambda b: "{}", thinking_tokens=reported)
    stub.install(monkeypatch)
    events: list[telemetry.UsageEvent] = []
    providers.resolve_llm_fn(Settings(_env_file=None, llm_mode="byok", litellm_model="anthropic/claude-haiku-5-5"),
                             stage="extraction", sink=events.append)(messages=MESSAGES)
    (row,) = events
    assert row.engine == "anthropic-api" and row.thinking_tokens == reported
    assert json.loads(row.to_json())["thinking_tokens"] == reported


def test_a_call_of_several_turns_adds_them_and_is_empty_when_one_did_not_say():
    from types import SimpleNamespace as NS

    from api.services.anthropic_engine import _Usage

    def turn(n):
        return NS(output_tokens=50, output_tokens_details=None if n is None else NS(thinking_tokens=n))

    for turns, want in (([10, 5], 15), ([0, 0], 0), ([10, None], None), ([None, 10], None), ([None, None, 3], None), ([], None)):
        usage = _Usage()
        for n in turns:
            usage.add(turn(n))
        assert usage.thinking == want, turns


def test_codex_and_antigravity_report_it_and_grok_does_not(codex_events):
    parsed = codex_engine.parse_events(codex_events["ok"])
    parsed.usage["reasoning_output_tokens"] = 7
    assert _logged(codex_engine.response_shim(parsed, "m")) == 7
    del parsed.usage["reasoning_output_tokens"]
    assert _logged(codex_engine.response_shim(parsed, "m")) is None
    agy = cli_engines.parse_antigravity(json.dumps({"status": "SUCCESS", "response": "{}", "usage": {
        "input_tokens": 50, "output_tokens": 9, "thinking_tokens": 4}}))
    assert _logged(cli_engines.response_shim(agy, "m")) == 4
    grok = cli_engines.parse_grok(json.dumps({"text": "{}", "stopReason": "end_turn",
                                              "usage": {"input_tokens": 30, "output_tokens": 6}}))
    assert _logged(cli_engines.response_shim(grok, "m")) is None


def test_the_openai_shape_and_a_response_with_no_usage():
    class Resp:
        usage = {"prompt_tokens": 9, "completion_tokens": 8, "completion_tokens_details": {"reasoning_tokens": 6}}

    assert _logged(Resp()) == 6 and _logged(None) is None


def test_a_row_written_before_the_field_reads_as_not_reported():
    old = {"kind": "llm_call", "ts": "2026-12-01T00:00:00.000Z", "output_tokens": 40}
    assert telemetry.UsageEvent.from_json(json.dumps(old)).thinking_tokens is None

"""G237 (owner 2026-12-22): *Half-price Sleep*, the Labs switch over the Message Batches API.

Pinned: off by default; a run on a Claude key with it on resolves to batches and every other run does not; an
operator's ``CICADA_SLEEP_BATCH_API`` outranks it; and ``GET /sleep/engine`` offers it only to someone charged on a
Claude key.
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import engine_select
from api.services.connections import registry as reg_mod
from api.services.connections import secrets

CLAUDE = "anthropic/claude-sonnet-5-6"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path / "memory"))
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CICADA_SLEEP_BATCH_API"):
        monkeypatch.delenv(name, raising=False)
    config.get_settings.cache_clear()
    reg_mod.reset_registry()
    yield TestClient(main.app)
    reg_mod.reset_registry()
    config.get_settings.cache_clear()


def _resolved(**kw):
    settings = config.Settings(**{"llm_mode": "byok", "litellm_model": CLAUDE, **kw})
    return asyncio.run(engine_select.resolve_settings(settings))[0]


def _status(client):
    return client.get("/sleep/engine").json()["batchApi"]


def test_it_is_off_until_the_person_turns_it_on_and_off_again(client):
    assert client.get("/sleep/run-options").json()["batchApi"] is False
    assert _resolved().sleep_batch_api is False
    assert client.put("/sleep/run-options", json={"batchApi": True}).json()["batchApi"] is True
    assert _resolved().sleep_batch_api is True
    assert client.put("/sleep/run-options", json={"batchApi": False}).json()["batchApi"] is False
    assert _resolved().sleep_batch_api is False
    assert client.put("/sleep/run-options", json={"batchApi": None}).status_code == 422


def test_a_run_that_is_not_on_a_key_never_batches(client):
    client.put("/sleep/run-options", json={"batchApi": True})
    assert _resolved(llm_mode="agent").sleep_batch_api is False


def test_an_operators_setting_outranks_the_switch(client):
    client.put("/sleep/run-options", json={"batchApi": True})
    assert _resolved(sleep_batch_api=False).sleep_batch_api is False


def test_only_someone_charged_on_a_claude_key_is_offered_it(client, monkeypatch):
    client.put("/sleep/engine", json={"mode": "byok", "model": CLAUDE})
    assert _status(client)["available"] is False, "no key yet"
    monkeypatch.setattr(secrets, "has_secret", lambda env: env == "ANTHROPIC_API_KEY")
    assert _status(client) == {"available": True, "on": False, "locked": False}
    client.put("/sleep/run-options", json={"batchApi": True})
    assert _status(client)["on"] is True
    client.put("/sleep/engine", json={"mode": "byok", "model": "openai/gpt-5.6-luna"})
    assert _status(client)["available"] is False, "another provider's key"


def test_a_pinned_switch_says_what_the_machine_decided(client, monkeypatch):
    monkeypatch.setenv("CICADA_SLEEP_BATCH_API", "true")
    config.get_settings.cache_clear()
    assert _status(client)["on"] is True and _status(client)["locked"] is True

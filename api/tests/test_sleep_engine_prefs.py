"""G122 — GET/PUT /sleep/engine: the engine & model picker's business logic.

Hermetic in exactly the shape `test_connections_api.py`/`test_engine_select.py`'s
own `api_client` fixture already established: a fake `run_cli` so no real
`claude`/`codex` CLI is ever spawned, and a patched `_ollama_fetch_tags` so no
real HTTP call reaches a local Ollama daemon. Ruling 4 (a scheduled cycle
never spends plan quota) and the G124 no-price/no-token rail are both
regression-tested here, not just asserted in prose.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services.connections import base, registry as reg_mod
from api.services.connections.base import CliResult
from api.tests._modes import has_mode


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path / "memory"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY",
              "XAI_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    config.get_settings.cache_clear()
    reg_mod.reset_registry()

    async def fake_run(argv):
        if argv[:3] == ["claude", "auth", "status"]:
            return CliResult(0, json.dumps({"loggedIn": True, "authMethod": "claude.ai",
                                            "email": "r@example.com", "subscriptionType": "max"}), "")
        if argv[:3] == ["codex", "login", "status"]:
            return CliResult(1, "", "Not logged in")
        return CliResult(0, "", "")

    monkeypatch.setattr(base, "run_cli", fake_run)
    monkeypatch.setattr(reg_mod.shutil, "which", lambda name: f"/usr/local/bin/{name}")

    async def no_tags(_url):
        raise ConnectionError("no ollama in tests")

    monkeypatch.setattr(reg_mod, "_ollama_fetch_tags", no_tags)
    test_client = TestClient(main.app)
    yield test_client
    reg_mod.reset_registry()
    config.get_settings.cache_clear()


def test_get_default_shape(client):
    resp = client.get("/sleep/engine")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "byok"
    assert body["source"] == "default"
    ids = {c["id"] for c in body["candidates"]}
    assert ids == {"auto", "agent", "codex", "cursor", "opencode", "grok", "antigravity", "openrouter", "local", "byok"}
    codex = next(c for c in body["candidates"] if c["id"] == "codex")
    # Track E Task 4: the ChatGPT plan is a live card now — the fixture's
    # `which` finds `codex`, and `codex login status` is rc 1 (signed out).
    assert codex["label"] == "ChatGPT plan" and codex["available"] is True and codex["connected"] is False
    assert "manual" in body["preview"] and "scheduled" in body["preview"]
    assert body["preview"]["manual"]["why"]
    assert body["preview"]["scheduled"]["why"]


def test_put_writes_prefs_and_get_reflects_them(client):
    resp = client.put("/sleep/engine", json={"mode": "local", "model": "llama3.1"})
    assert resp.status_code == 200, resp.text
    body = client.get("/sleep/engine").json()
    assert body["mode"] == "local"
    assert body["source"] == "prefs"
    assert body["model"] == "llama3.1"


def test_put_rejects_a_bogus_mode(client):
    assert client.put("/sleep/engine", json={"mode": "sonnet"}).status_code == 422


def test_put_accepts_codex_and_validates_its_model(client):
    assert client.put("/sleep/engine", json={"mode": "codex", "model": "gpt-5.6-luna"}).status_code == 200
    assert client.put("/sleep/engine", json={"mode": "codex", "model": "-oops"}).status_code == 422


def test_a_chosen_chatgpt_plan_previews_on_your_start_and_never_on_the_schedule(client):
    client.put("/sleep/engine", json={"mode": "codex", "model": "gpt-5.6-luna"})
    body = client.get("/sleep/engine").json()
    assert body["preview"]["manual"] == {"engine": "codex-cli", "model": "gpt-5.6-luna",
                                         "why": "Sleep engine set to 'codex' in Settings", "billing": "plan"}
    assert body["preview"]["scheduled"]["engine"] == "codex-cli", "ruling 4b, on by default since 2026-10-19"
    client.put("/sleep/run-options", json={"scheduledUsePlan": False})
    scheduled = client.get("/sleep/engine").json()["preview"]["scheduled"]
    assert (scheduled["engine"], scheduled["model"]) == ("none", ""), "switch off: no engine, never the key"


def test_a_signed_in_chatgpt_card_lists_the_plans_models_default_first(client, monkeypatch):
    from api.services import codex_app_server
    from api.services.codex_app_server import CodexSnapshot

    async def signed_in(argv):
        if argv[:3] == ["codex", "login", "status"]:
            return CliResult(0, "Logged in using ChatGPT", "")
        if argv[:3] == ["claude", "auth", "status"]:
            return CliResult(0, json.dumps({"loggedIn": False}), "")
        return CliResult(0, "", "")

    async def snap(**_kw):
        return CodexSnapshot(signed_in=True, account_type="chatgpt", plan="plus",
                             models=("gpt-6-astra", "gpt-5.6-luna"), default_model="gpt-6-astra")

    monkeypatch.setattr(base, "run_cli", signed_in)
    monkeypatch.setattr(codex_app_server, "snapshot", snap)
    reg_mod.reset_registry()
    codex = next(c for c in client.get("/sleep/engine").json()["candidates"] if c["id"] == "codex")
    assert codex["connected"] is True and codex["models"] == ["gpt-6-astra", "gpt-5.6-luna"]


def test_allow_overage_round_trips(client):
    assert client.get("/sleep/engine").json()["allowOverage"] is False
    assert client.put("/sleep/engine", json={"mode": "agent", "allowOverage": True}).status_code == 200
    assert client.get("/sleep/engine").json()["allowOverage"] is True
    client.put("/sleep/engine", json={"mode": "agent", "allowOverage": False})
    assert client.get("/sleep/engine").json()["allowOverage"] is False


def test_put_rejects_an_invalid_agent_model(client):
    resp = client.put("/sleep/engine", json={"mode": "agent", "model": "-oops"})
    assert resp.status_code == 422


def test_put_accepts_any_nonempty_ollama_tag(client):
    resp = client.put("/sleep/engine", json={"mode": "local", "model": "custom:latest"})
    assert resp.status_code == 200, resp.text


def test_switching_mode_clears_the_previous_modes_stale_model(client):
    client.put("/sleep/engine", json={"mode": "local", "model": "llama3.1"})
    resp = client.put("/sleep/engine", json={"mode": "agent"})
    assert resp.status_code == 200, resp.text
    body = client.get("/sleep/engine").json()
    # A Local-mode Ollama tag must never survive a mode switch and get
    # misread as an Agent-mode Claude alias — falls back to the
    # `agent_model` default ("sonnet") instead.
    assert body["model"] != "llama3.1"
    assert body["model"] == "sonnet"


def test_scheduled_preview_never_shows_the_plan_when_the_switch_is_off(client):
    # Claude probes connected in this fixture's fake_run (see module docstring).
    resp = client.put("/sleep/engine", json={"mode": "agent"})
    assert resp.status_code == 200, resp.text
    client.put("/sleep/run-options", json={"scheduledUsePlan": False})
    body = client.get("/sleep/engine").json()
    assert body["preview"]["manual"]["engine"] == "claude-cli"
    assert body["preview"]["scheduled"]["engine"] == "none"


@pytest.mark.parametrize("choice", [
    {"mode": "agent", "model": "opus", "disambiguationModel": "sonnet"},
    {"mode": "codex", "model": "gpt-5.6-luna"},
])
def test_a_plans_model_never_shows_on_a_schedule_the_switch_closes(client, choice):
    """Task 4 review round 1, amended 2026-10-19: with the switch off the schedule has no engine (never the key the
    person did not choose), and the preview names no model — never the plan model the person picked."""
    assert client.put("/sleep/engine", json=choice).status_code == 200
    client.put("/sleep/run-options", json={"scheduledUsePlan": False})
    scheduled = client.get("/sleep/engine").json()["preview"]["scheduled"]
    assert (scheduled["engine"], scheduled["model"]) == ("none", "")


def test_prefs_file_is_0600(client, tmp_path):
    resp = client.put("/sleep/engine", json={"mode": "local", "model": "llama3.1"})
    assert resp.status_code == 200, resp.text
    path = tmp_path / "home" / "connections.json"
    assert has_mode(path, 0o600)


def test_get_carries_prices_only_in_usage_fields_and_never_a_token_count(client):
    """2026-09-28 ruling: list prices ride `usage`/`modelPrices` (Sleep page only);
    no token count and no price anywhere else on the body."""
    resp = client.get("/sleep/engine")
    assert resp.status_code == 200
    body = resp.json()

    def walk(node, path=""):
        if isinstance(node, dict):
            for k, v in node.items():
                assert "token" not in k.lower(), k
                yield from walk(v, f"{path}.{k}")
        elif isinstance(node, list):
            for v in node:
                yield from walk(v, path)
        else:
            yield path

    paths = list(walk(body))
    priced = [p for p in paths if "price" in p.lower() or "cost" in p.lower() or "usd" in p.lower()]
    # The person's own spending limit is a figure for the engine menu, ruling 12's home, and never a price (ROR-102).
    assert all(".usage" in p or ".modelPrices" in p or p == ".spend.limitUsd" for p in priced), priced


# --- R-AG12 / R-AG13: the OpenRouter card, the key-provider list, the selected card ---


def test_openrouter_is_a_byok_card_that_needs_a_key(client):
    body = client.get("/sleep/engine").json()
    card = next(c for c in body["candidates"] if c["id"] == "openrouter")
    assert card["mode"] == "byok" and card["connected"] is False
    assert card["models"] == ["openrouter/openai/gpt-oss-120b"]
    assert [c["id"] for c in body["candidates"]] == ["auto", "agent", "codex", "cursor", "opencode", "grok", "antigravity", "openrouter",
                                                     "local", "byok"]
    assert body["selected"] == body["mode"] == "byok"


def test_the_picker_lists_its_providers_and_which_have_a_key(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk-EXAMPLE")   # has_secret reads the environment; undone after the test
    providers = client.get("/sleep/engine").json()["providers"]
    # Ruling 36 D1 added Fireworks, DeepInfra and Together (#425); the route serves `byok.PICKER` in its order.
    assert [p["id"] for p in providers] == ["anthropic", "openai", "gemini", "xai", "groq", "mistral",
                                            "fireworks", "deepinfra", "together"]
    groq = next(p for p in providers if p["id"] == "groq")
    assert (groq["hasKey"], groq["connectionId"], groq["defaultModel"]) == (True, "byok-groq", "groq/openai/gpt-oss-120b")
    assert all("EXAMPLE" not in str(p) for p in providers)


def test_choosing_openrouter_selects_its_card_pins_the_judge_and_runs_on_a_schedule(client):
    model = "openrouter/openai/gpt-oss-120b"
    body = client.put("/sleep/engine", json={"mode": "byok", "model": model}).json()
    assert (body["mode"], body["selected"], body["provider"]) == ("byok", "openrouter", "openrouter")
    assert body["disambiguationModel"] == model                               # R-AG13
    manual, scheduled = body["preview"]["manual"], body["preview"]["scheduled"]
    # ruling 4 untouched: a key is not a plan, so the schedule runs exactly what you would start
    assert (scheduled["engine"], scheduled["model"]) == (manual["engine"], manual["model"]) == ("litellm", model)


def test_openrouter_is_never_a_mode(client):
    from api.services import engine_select

    assert client.put("/sleep/engine", json={"mode": "openrouter"}).status_code == 422
    assert engine_select.SUBSCRIPTION_MODES == ("agent", "codex", "cursor", "opencode", "grok", "antigravity")


def test_a_provider_pick_writes_its_default_and_its_own_judge(client):
    body = client.put("/sleep/engine", json={"mode": "byok", "model": "anthropic/claude-haiku-4-5"}).json()
    assert (body["selected"], body["provider"], body["disambiguationModel"]) == \
        ("byok", "anthropic", "anthropic/claude-haiku-5-5")   # G237: a Claude key's judge is the small tier


def test_a_malformed_key_model_is_refused(client):
    for bad in (" gpt", "gpt 5", "-rm", "a" * 201, ""):
        assert client.put("/sleep/engine", json={"mode": "byok", "model": bad}).status_code == 422, bad


def test_from_openrouter_the_api_key_card_writes_a_key_model(client):
    """R-HS7: a tap writes the card's first model, and the app OMITS a nil model — so a bare
    `{mode: byok}` from the OpenRouter card would keep the `openrouter/` model and never leave it."""
    assert next(c for c in client.get("/sleep/engine").json()["candidates"] if c["id"] == "byok")["models"] == []
    client.put("/sleep/engine", json={"mode": "byok", "model": "openrouter/openai/gpt-oss-120b"})
    key = next(c for c in client.get("/sleep/engine").json()["candidates"] if c["id"] == "byok")
    assert key["models"] == ["anthropic/claude-sonnet-5-5"]     # no key stored: the picker's first provider
    assert client.put("/sleep/engine", json={"mode": "byok", "model": key["models"][0]}).json()["selected"] == "byok"


def test_auto_never_lands_on_a_key(client, monkeypatch):
    """2026-10-19: Auto with no plan and no local model has no engine — never the env's key by itself."""
    async def signed_out(argv):
        if argv[:3] == ["claude", "auth", "status"]:
            return CliResult(0, json.dumps({"loggedIn": False}), "")
        if argv[:3] == ["codex", "login", "status"]:
            return CliResult(1, "", "Not logged in")
        return CliResult(0, "", "")

    monkeypatch.setattr(base, "run_cli", signed_out)
    reg_mod.reset_registry()
    body = client.put("/sleep/engine", json={"mode": "auto"}).json()
    assert body["preview"]["manual"]["engine"] == "none"
    assert (body["selected"], body["provider"]) == ("auto", None)


def test_an_environment_pin_refuses_a_different_choice_in_words(client, monkeypatch):
    """CICADA_LLM_MODE outranks the stored choice: a write that would answer 200
    and change nothing is a 409 saying where the pin lives, and nothing is stored."""
    monkeypatch.setenv("CICADA_LLM_MODE", "auto")
    config.get_settings.cache_clear()
    got = client.get("/sleep/engine").json()
    assert got["mode"] == "auto" and got["source"] == "env"

    refused = client.put("/sleep/engine", json={"mode": "codex"})
    assert refused.status_code == 409
    assert "CICADA_LLM_MODE=auto" in refused.json()["detail"]
    assert "sleep-engine" not in reg_mod.get_registry(config.get_settings()).prefs()

    assert client.put("/sleep/engine", json={"mode": "auto"}).status_code == 200, "the pinned mode itself is fine"


# --- 2026-09-28 ruling: each card's caption source (Sleep page only) ---


def test_a_signed_in_chatgpt_card_carries_its_fullest_window_and_its_reading_time(client, monkeypatch):
    from api.services import codex_app_server
    from api.services.codex_app_server import CodexSnapshot

    async def signed_in(argv):
        if argv[:3] == ["codex", "login", "status"]:
            return CliResult(0, "Logged in using ChatGPT", "")
        if argv[:3] == ["claude", "auth", "status"]:
            return CliResult(0, json.dumps({"loggedIn": False}), "")
        return CliResult(0, "", "")

    async def snap(**_kw):
        return CodexSnapshot(signed_in=True, plan="plus", models=("gpt-6-astra",),
                             windows=(("primary", 31, 1790000000), ("secondary", 62, 1790500000)),
                             as_of="2026-09-29T10:20:00Z")

    monkeypatch.setattr(base, "run_cli", signed_in)
    monkeypatch.setattr(codex_app_server, "snapshot", snap)
    reg_mod.reset_registry()
    codex = next(c for c in client.get("/sleep/engine").json()["candidates"] if c["id"] == "codex")
    assert codex["usage"] == {
        "kind": "plan-window", "window": "secondary", "usedFraction": 0.62, "resetsAt": 1790500000,
        "asOf": "2026-09-29T10:20:00Z", "source": "codex-snapshot", "lastCycleCostUsd": None,
        "model": None, "inputPerMillionUsd": None, "outputPerMillionUsd": None,
        "lastRunShare": [], "lastRunEquivUsd": None,
    }


def test_the_claude_card_reads_its_window_from_the_last_recorded_cycle(client, monkeypatch):
    from api.services import cycle_usage

    monkeypatch.setattr(cycle_usage, "last_cycles", lambda events=None, bank=None: {
        "claude-plan": {"window": "five_hour", "used_fraction": 0.18, "resets_at": 1790000000,
                        "as_of": "2026-09-29T09:00:00Z"}})
    agent = next(c for c in client.get("/sleep/engine").json()["candidates"] if c["id"] == "agent")
    assert agent["usage"]["source"] == "last-cycle" and agent["usage"]["usedFraction"] == 0.18
    assert agent["usage"]["asOf"] == "2026-09-29T09:00:00Z"


def test_a_plan_card_carries_its_last_runs_share_and_list_price_equivalent(client, monkeypatch):
    """Owner 2026-10-16: a plan card leads with how much of the plan its last run used; the dollar figure is
    the secondary list-price equivalent, never a charge. A card with no recorded window still gets the share."""
    from api.models.schemas import CycleUsagePlanShare
    from api.services import cycle_usage

    share = [CycleUsagePlanShare(window="seven_day", basis="under", under=0.01)]
    monkeypatch.setattr(cycle_usage, "last_cycles", lambda events=None, bank=None: {
        "last-run": {"claude-plan": {"share": share, "equiv_usd": 0.49, "as_of": "2026-10-16T09:00:00Z"}}})
    cards = {c["id"]: c for c in client.get("/sleep/engine").json()["candidates"]}
    usage = cards["agent"]["usage"]
    assert usage["lastRunShare"] == [{"window": "seven_day", "basis": "under", "share": None, "under": 0.01,
                                      "samples": None}]
    assert usage["lastRunEquivUsd"] == 0.49 and usage["usedFraction"] is None
    assert usage["lastCycleCostUsd"] is None


def test_key_cards_carry_a_list_price_and_the_last_cycles_charge(client, monkeypatch):
    from api.services import cycle_usage

    monkeypatch.setattr(cycle_usage, "last_cycles", lambda events=None, bank=None: {
        "openrouter": {"cost_usd": 0.42, "as_of": "2026-09-29T09:00:00Z"}})
    monkeypatch.setattr(cycle_usage, "list_price_per_million", lambda m: (0.4, 1.6))
    cards = {c["id"]: c for c in client.get("/sleep/engine").json()["candidates"]}
    usage = cards["openrouter"]["usage"]
    assert usage["kind"] == "list-price" and usage["inputPerMillionUsd"] == 0.4
    assert usage["outputPerMillionUsd"] == 1.6 and usage["lastCycleCostUsd"] == 0.42
    assert cards["openrouter"]["modelPrices"] == {
        "openrouter/openai/gpt-oss-120b": {"inputPerMillionUsd": 0.4, "outputPerMillionUsd": 1.6, "basis": None}}
    assert cards["byok"]["usage"]["lastCycleCostUsd"] is None
    assert cards["local"]["usage"] is None and cards["auto"]["usage"] is None


def test_an_unpriced_model_leaves_the_caption_source_empty(client, monkeypatch):
    from api.services import cycle_usage

    monkeypatch.setattr(cycle_usage, "last_cycles", lambda events=None, bank=None: {})
    monkeypatch.setattr(cycle_usage, "list_price_per_million", lambda m: (None, None))
    cards = {c["id"]: c for c in client.get("/sleep/engine").json()["candidates"]}
    assert cards["openrouter"]["usage"] is None and cards["openrouter"]["modelPrices"] == {}


# --------------------------------------------------------------------------- #
# The Sleep page follows an engine change it did not make, and says when a run keeps its own
# --------------------------------------------------------------------------- #


@pytest.fixture
def idle_sleep_state():
    from api.services import sleep_cycle

    s = sleep_cycle.get_sleep_state()
    s.status, s.drain = "idle", None
    yield s
    s.status, s.drain = "idle", None


def test_a_put_from_outside_the_app_moves_the_engine_sync_component(client, idle_sleep_state):
    """`connections.json` sits outside every bank: before the `engine` component, a PUT from curl,
    an agent or the CLI moved nothing the app watches, and the Sleep page named the old engine."""
    before = client.get("/sync/version").json()["components"]["engine"]
    assert client.put("/sleep/engine", json={"mode": "local", "model": "llama3.1"}).status_code == 200
    after = client.get("/sync/version").json()["components"]["engine"]
    assert after != before


def test_the_engine_component_carries_a_reading_runs_pinned_engine(client, idle_sleep_state, tmp_path):
    from api.services import sleep_drain

    idle = client.get("/sync/version").json()["components"]["engine"]
    ds = sleep_drain.DrainState(drain_id="sleep_x", memory_path=config.get_settings().memory_path)
    ds.engine_label, ds.engine_shown = "claude-cli", "sonnet"
    idle_sleep_state.status, idle_sleep_state.drain = "running", ds
    running = client.get("/sync/version").json()["components"]["engine"]
    assert running != idle and running.endswith(":claude-cli/sonnet")
    ds.memory_path = tmp_path / "another-bank"   # a lingering run of another bank says nothing here
    assert client.get("/sync/version").json()["components"]["engine"] == idle


def test_run_keeps_engine_while_a_run_reads_on_another_engine(client, idle_sleep_state):
    from api.services import sleep_drain

    assert client.put("/sleep/engine", json={"mode": "local", "model": "llama3.1"}).status_code == 200
    body = client.get("/sleep/engine").json()
    assert body["runKeepsEngine"] is False, "nothing is running"
    manual, scheduled = body["preview"]["manual"], body["preview"]["scheduled"]

    ds = sleep_drain.DrainState(drain_id="sleep_x", memory_path=config.get_settings().memory_path)
    ds.engine_label, ds.engine_shown = "claude-cli", "sonnet"   # what the run resolved at its start
    idle_sleep_state.status, idle_sleep_state.drain = "running", ds
    assert client.get("/sleep/engine").json()["runKeepsEngine"] is True

    ds.engine_label, ds.engine_shown = manual["engine"], manual["model"]
    assert client.get("/sleep/engine").json()["runKeepsEngine"] is False, "the run already uses the choice"

    ds.started_by = "schedule"   # a scheduled run is compared with the scheduled line (ruling 4)
    differs = (scheduled["engine"], scheduled["model"]) != (manual["engine"], manual["model"])
    assert client.get("/sleep/engine").json()["runKeepsEngine"] is differs

    ds.engine_label = None   # reserved, not yet resolved
    assert client.get("/sleep/engine").json()["runKeepsEngine"] is False


def test_the_auto_local_record_is_said_only_while_the_kept_choice_stands():
    """Ruling 36 D1: the one-time step's line shows while the person still reads with the local model it kept."""
    from api.services import engine_select, sleep_engine_prefs

    class _Reg:
        def __init__(self, entry):
            self._entry = entry

        def prefs(self):
            return {"sleep-engine": self._entry}

    record = {engine_select.AUTO_LOCAL_RECORD_KEY: {"outcome": "kept_local", "on": "2026-10-22"}}
    assert sleep_engine_prefs._auto_local_kept_on(_Reg({"mode": "local", **record})) == "2026-10-22"
    assert sleep_engine_prefs._auto_local_kept_on(_Reg({"mode": "agent", **record})) is None
    checked = {engine_select.AUTO_LOCAL_RECORD_KEY: {"outcome": "checked", "on": "2026-10-22"}}
    assert sleep_engine_prefs._auto_local_kept_on(_Reg({"mode": "local", **checked})) is None
    assert sleep_engine_prefs._auto_local_kept_on(_Reg({})) is None


def test_the_signed_in_cli_engines_are_cards_after_the_plans_and_autos_line_names_the_ladder(client, monkeypatch):
    """G49/G50: Cursor, OpenCode and Grok are plan cards after the two plans, each saying how it is paid for, its
    live models, and the exact sign-in command when signed out. Auto's line names its ladder in order (ruling 46),
    never Grok."""
    from api.services import cli_engines

    def fake_status(spec, *, fresh=False, runner=None, stale_ok=False):
        if spec is cli_engines.GROK:
            return cli_engines.Status(True, False, "Grok is signed out — run `grok login`.")
        return cli_engines.Status(True, True, "Signed in.", ["auto", "sonnet-5"] if spec is cli_engines.CURSOR
                                  else ["github-copilot/gpt-5.5"], 1.0)

    monkeypatch.setattr(cli_engines, "status", fake_status)
    body = client.get("/sleep/engine").json()
    order = [c["id"] for c in body["candidates"]]
    assert order[:6] == ["auto", "agent", "codex", "cursor", "opencode", "grok"]
    cards = {c["id"]: c for c in body["candidates"]}
    assert cards["cursor"]["kind"] == "plan" and cards["cursor"]["engine"] == "cursor-cli"
    assert cards["cursor"]["mark"] == "cursor" and cards["cursor"]["models"] == ["auto", "sonnet-5"]
    assert "usage-based pricing" in cards["cursor"]["billingNote"]
    assert cards["grok"]["connected"] is False and "grok login" in cards["grok"]["detail"]
    assert cards["agent"]["kind"] == "plan" and cards["byok"]["kind"] == "key" and cards["local"]["kind"] == "local"
    auto = cards["auto"]["detail"]
    assert auto.index("Claude plan") < auto.index("ChatGPT plan") < auto.index("Cursor") < auto.index("OpenCode")
    assert "Grok" not in auto


@pytest.mark.shipped_engine_default
def test_the_page_names_cursor_when_auto_lands_on_it(client, monkeypatch):
    """Ruling 46: the Sleep page's line names Cursor and its billing note when Auto would land there, read from the
    tools' cache warmed by the cards — the page never waits on a tool."""
    import time as _time

    from api.services import cli_engines

    monkeypatch.setattr(cli_engines, "AUTO_SPECS", (cli_engines.CURSOR, cli_engines.OPENCODE))

    def fake_status(spec, *, fresh=False, runner=None, stale_ok=False):
        st = (cli_engines.Status(True, True, "Signed in to Cursor.", ["auto"], _time.time())
              if spec is cli_engines.CURSOR else cli_engines.Status(False, False, "not installed", as_of=_time.time()))
        cli_engines._CACHE[spec.mode] = st
        return st

    async def signed_out(argv):   # neither plan signed in, so Auto reaches the tools
        if argv[:3] == ["claude", "auth", "status"]:
            return CliResult(0, json.dumps({"loggedIn": False}), "")
        return CliResult(1, "", "Not logged in")

    monkeypatch.setattr(base, "run_cli", signed_out)
    monkeypatch.setattr(cli_engines, "status", fake_status)
    manual = client.get("/sleep/engine").json()["preview"]["manual"]
    assert manual["engine"] == "cursor-cli" and manual["billing"] == "plan"
    assert "Cursor plan" in manual["why"] and "usage-based pricing" in manual["why"]


def test_a_chosen_cli_engine_previews_its_plan_and_its_saved_model_never_vanishes(client, monkeypatch):
    from api.services import cli_engines

    monkeypatch.setattr(cli_engines, "status", lambda spec, **_kw: cli_engines.Status(
        True, True, "Signed in.", ["auto", "sonnet-5"], 1.0))
    assert client.put("/sleep/engine", json={"mode": "cursor", "model": "gone-1"}).status_code == 200
    body = client.get("/sleep/engine").json()
    assert (body["mode"], body["model"], body["selected"]) == ("cursor", "gone-1", "cursor")
    assert body["preview"]["manual"]["engine"] == "cursor-cli" and body["preview"]["manual"]["model"] == "gone-1"
    assert body["preview"]["manual"]["billing"] == "plan"
    assert body["preview"]["manual"]["why"] == "Sleep engine set to Cursor plan in Settings"
    cursor = next(c for c in body["candidates"] if c["id"] == "cursor")
    assert cursor["models"] == ["auto", "sonnet-5", "gone-1"] and "no longer lists gone-1" in cursor["modelNote"]
    # Ruling 4b: a scheduled run reaches the chosen plan only through the person's switch.
    client.put("/sleep/run-options", json={"scheduledUsePlan": False})
    scheduled = client.get("/sleep/engine").json()["preview"]["scheduled"]
    assert (scheduled["engine"], scheduled["model"]) == ("none", "")


def test_put_refuses_an_opencode_model_on_an_api_key(client):
    assert client.put("/sleep/engine", json={"mode": "opencode", "model": "github-copilot/gpt-5.5"}).status_code == 200
    resp = client.put("/sleep/engine", json={"mode": "opencode", "model": "anthropic/claude-sonnet-5"})
    assert resp.status_code == 422 and "API key" in resp.text
    assert client.put("/sleep/engine", json={"mode": "grok", "model": "-oops"}).status_code == 422


# ---- engine picker v2 (ruling 48 part 11): the catalogue on the wire, Refresh on the person's click only ----------


def test_every_listing_card_carries_its_catalogue(client):
    body = client.get("/sleep/engine").json()
    agent = next(c for c in body["candidates"] if c["id"] == "agent")
    assert agent["models"][0] == "sonnet", "a tap writes the card's first model (R-HS7)"
    assert agent["catalogue"]["engine"] == "claude-cli"
    assert all(m["familyLabel"] == "Claude" for m in agent["catalogue"]["models"])


def test_a_third_party_model_in_cursor_is_labelled_before_it_is_chosen(client, monkeypatch):
    """Ruling 46a (owner 2026-10-28): Cursor's own models carry no note; a third-party one says it is billed
    separately at list price, on the wire the picker reads."""
    from api.services import cli_engines

    status = cli_engines.Status(True, True, "Signed in to Cursor.", ["auto", "composer-2", "grok-4.7", "sonnet-5"],
                                1.0)

    async def fake_astatus(spec, **kw):
        return status if spec is cli_engines.CURSOR else cli_engines.Status(False, False, "not installed")

    monkeypatch.setattr(cli_engines, "astatus", fake_astatus)
    card = next(c for c in client.get("/sleep/engine").json()["candidates"] if c["id"] == "cursor")
    notes = {m["id"]: m.get("billingNote") for m in card["catalogue"]["models"]}
    assert notes["sonnet-5"] == cli_engines.CURSOR_SEPARATE_BILLING
    assert notes["auto"] is None and notes["composer-2"] is None and notes["grok-4.7"] is None
    assert "Auto and scheduled runs use only Cursor's own models" in card["billingNote"]


def test_refresh_reads_one_cards_harness_and_answers_like_a_get(client, monkeypatch):
    from api.services import model_catalogue

    seen = []
    monkeypatch.setattr(model_catalogue, "refresh_claude", lambda **kw: seen.append("claude") or {})
    resp = client.post("/sleep/engine/models/refresh", json={"id": "agent"})
    assert resp.status_code == 200 and seen == ["claude"]
    ids = {c["id"] for c in client.get("/sleep/engine").json()["candidates"]}
    assert {c["id"] for c in resp.json()["candidates"]} == ids
    assert client.post("/sleep/engine/models/refresh", json={"id": "auto"}).status_code == 422
    assert client.post("/sleep/engine/models/refresh", json={"id": ""}).status_code == 422


# ------------------------------------------------------------------------------------------- roles (ruling 85, step b)

def _rows(body):
    return {r["role"]: r for r in body["roles"]}


def test_roles_report_what_each_runs_on_and_a_stored_choice_round_trips(client, tmp_path):
    client.put("/sleep/engine", json={"mode": "agent", "model": "sonnet", "disambiguationModel": "haiku"})
    rows = _rows(client.get("/sleep/engine").json())
    assert [(r, rows[r]["model"], rows[r]["chosen"]) for r in ("reader", "writer", "judge")] == \
        [("reader", "sonnet", False), ("writer", "sonnet", False), ("judge", "haiku", False)]
    assert rows["researcher"]["model"] == config.get_settings().web_check_agent_model, "the plan's lookup tier"
    assert rows["writer"]["choosable"] and rows["researcher"]["choosable"]
    assert not rows["reader"]["choosable"] and not rows["judge"]["choosable"]
    before = json.loads((tmp_path / "home" / "connections.json").read_text())["sleep-engine"]
    assert "roles" not in before, "nothing chosen stores nothing"

    put = client.put("/sleep/engine", json={"mode": "agent", "roles": {"writer": {"model": "haiku"}}})
    assert put.status_code == 200, put.text
    rows = _rows(put.json())
    assert (rows["writer"]["model"], rows["writer"]["chosen"]) == ("haiku", True)
    assert (rows["reader"]["model"], rows["judge"]["model"]) == ("sonnet", "haiku"), "the two slots are untouched"
    stored = json.loads((tmp_path / "home" / "connections.json").read_text())["sleep-engine"]
    assert stored["roles"] == {"writer": {"model": "haiku"}} and stored["model"] == "sonnet"

    # A role not named is kept; a null goes back to following the Reader's model and leaves no empty key behind.
    client.put("/sleep/engine", json={"mode": "agent", "roles": {"researcher": {"model": "opus"}}})
    rows = _rows(client.get("/sleep/engine").json())
    assert (rows["writer"]["model"], rows["researcher"]["model"]) == ("haiku", "opus")
    client.put("/sleep/engine", json={"mode": "agent", "roles": {"writer": None, "researcher": {"model": None}}})
    stored = json.loads((tmp_path / "home" / "connections.json").read_text())["sleep-engine"]
    assert "roles" not in stored
    assert not _rows(client.get("/sleep/engine").json())["writer"]["chosen"]


def test_a_roles_model_does_not_outlive_its_engine_or_its_key(client):
    client.put("/sleep/engine", json={"mode": "agent", "model": "sonnet", "roles": {"writer": {"model": "haiku"}}})
    switched = client.put("/sleep/engine", json={"mode": "codex"})
    assert not any(r["chosen"] for r in switched.json()["roles"])
    back = client.put("/sleep/engine", json={"mode": "agent"})
    assert not any(r["chosen"] for r in back.json()["roles"]), "switching back does not bring it back"

    client.put("/sleep/engine", json={"mode": "byok", "model": "anthropic/claude-main",
                                      "roles": {"writer": {"model": "anthropic/claude-light"}}})
    assert _rows(client.get("/sleep/engine").json())["writer"]["chosen"]
    same_key = client.put("/sleep/engine", json={"mode": "byok", "model": "anthropic/claude-other"})
    assert _rows(same_key.json())["writer"]["model"] == "anthropic/claude-light", "the same key keeps it"
    other_key = client.put("/sleep/engine", json={"mode": "byok", "model": "gpt-5.4-mini"})
    assert not any(r["chosen"] for r in other_key.json()["roles"])


@pytest.mark.parametrize("body, status, says", [
    ({"mode": "agent", "roles": {"reader": {"model": "opus"}}}, 422, "`model`"),
    ({"mode": "agent", "roles": {"judge": {"model": "haiku"}}}, 422, "`disambiguationModel`"),
    ({"mode": "agent", "roles": {"editor": {"model": "haiku"}}}, 422, "roles must be among"),
    ({"mode": "agent", "roles": {"writer": {"model": "--dangerous"}}}, 422, "invalid model id"),
    ({"mode": "auto", "roles": {"writer": {"model": "haiku"}}}, 422, "Auto picks the engine"),
    ({"mode": "local", "model": "tiny", "roles": {"writer": {"model": "other"}}}, 422, "reads every step"),
    ({"mode": "byok", "model": "anthropic/claude-main", "roles": {"writer": {"model": "gpt-5.4-mini"}}}, 422, "same key"),
    ({"mode": "byok", "model": "anthropic/claude-main", "roles": {"writer": {"model": "bad id"}}}, 422, "invalid model id"),
])
def test_a_role_that_cannot_be_stored_is_refused_and_nothing_is_written(client, tmp_path, body, status, says):
    resp = client.put("/sleep/engine", json=body)
    assert resp.status_code == status and says in resp.text, resp.text
    path = tmp_path / "home" / "connections.json"
    stored = json.loads(path.read_text()).get("sleep-engine", {}) if path.exists() else {}
    assert "roles" not in stored and "mode" not in stored


def test_a_role_under_an_environment_pin_is_refused_in_words(client, monkeypatch):
    monkeypatch.setenv("CICADA_LLM_MODE", "agent")
    config.get_settings.cache_clear()
    resp = client.put("/sleep/engine", json={"mode": "agent", "roles": {"writer": {"model": "haiku"}}})
    assert resp.status_code == 409 and "CICADA_LLM_MODE" in resp.text
    cleared = client.put("/sleep/engine", json={"mode": "agent", "roles": {"writer": None}})
    assert cleared.status_code == 200, "clearing is never refused"

"""G122 — the business logic behind ``GET/PUT /sleep/engine``.

This is the Settings → Sleep page's engine-and-model picker: a read/write
surface over the ``sleep-engine`` pref ``engine_select.py`` already knows how
to resolve (see that module's rung 2). Kept as its own service, not folded
into ``engine_select.py`` itself, because that module is a hot, synchronous-
looking resolution path called from deep inside every Sleep stage (its own
docstring: "``resolve_llm_fn`` is synchronous ... can never probe the
connections registry") — this file is the opposite shape: an on-demand,
fully-probing read for one settings page, never called from a Sleep cycle.

A candidate carries enough to render a segmented control and, once selected,
a model list. Since the 2026-09-28 ruling (Sleep page only) it may also carry
one ``usage`` caption source: a plan window's state, or a model's list price
with the last cycle's charged cost — each with its basis, none of it estimated
by this module.
"""
from __future__ import annotations

import asyncio
import re

from fastapi import HTTPException

from api.config import Settings
from api.models.schemas import (
    ModelCatalogue,
    SleepEngineCandidate,
    SleepEngineChoice,
    SleepEngineModelPrice,
    SleepEngineUsage,
    SleepEnginePreview,
    SleepEnginePreviews,
    SleepEngineRole,
    SleepEngineProvider,
    SleepEngineResponse,
    SleepReserveStatus,
    SleepSpendStatus,
    SleepBatchApiStatus,
    SleepReserveWindow,
)
from api.services import (agent_engine, anthropic_credential, anthropic_models, cli_engines, codex_app_server,
                          codex_engine, cycle_usage, engine_select, model_catalogue, price_supplement, telemetry)
from api.services.connections import byok, secrets
from api.services.connections import registry as registry_module

PREF_KEY = engine_select.SLEEP_ENGINE_PREF_KEY
# One list with the resolver (Track E Task 4): a mode the picker may write is
# exactly a mode `engine_select._prefs_mode` will read back — two copies let
# `codex` be writable here yet silently ignored there, or the reverse.
VALID_MODES = engine_select._VALID_PREF_MODES

# The agent rung's model picker: Claude Code has no command that lists models outside its interactive `/model`, so
# its list is what `claude --help` names plus the documented aliases (`model_catalogue.claude_plan`, vision item 4) —
# each alias always the latest model of its family — plus whatever `agent_model` is configured, so an existing
# non-default choice never disappears from the list.

# R-AG12: a key model is handed to LiteLLM as-is, so the PUT checks its shape
# before it is stored — a leading letter or digit (never `-`, never a space),
# then the characters real provider ids use (`openrouter/~openai/…`,
# `groq/openai/gpt-oss-120b`, `…:free`, `…@latest`), at most 200 in all.
_LITELLM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/~@-]{0,199}")


def selected_card(mode: str, model: str | None) -> str:
    """R-AG12: the card a choice belongs to. OpenRouter is `byok` with an
    `openrouter/` model; every other card is its own mode."""
    return "openrouter" if mode == "byok" and (model or "").startswith("openrouter/") else mode


def phone_choice_refusal(body: SleepEngineChoice, current: SleepEngineResponse) -> str | None:
    """Phone parity slice 5 (owner 2026-12-06, DECISION 2): a paired phone may pick Auto or an engine that is already
    connected, and a model of it — never add a key or a plan, never turn on extra usage (it spends). The sentence when
    this choice is refused, else None. ``current`` is the answer a GET would give now."""
    if body.allow_overage:
        return "Extra usage is turned on at your Cicada, not from a phone."
    card = selected_card(body.mode, body.model)
    if card == "auto":
        return None
    row = next((c for c in current.candidates if c.id == card), None)
    if row is None or not (row.available and row.connected):
        return "That engine isn't connected. Connect it at your Cicada first."
    if card == "byok" and not any(secrets.has_secret(p.env) for p in byok.PICKER):
        return "That engine isn't connected. Connect it at your Cicada first."
    return None


def env_pin_sentence(mode: str) -> str:
    """What the app and a 409 say when ``CICADA_LLM_MODE`` pins the engine."""
    return (f"CICADA_LLM_MODE={mode} in Cicada's environment (api/.env) sets the engine, so a choice here "
            "changes nothing. Remove that line and restart Cicada to choose here.")


def configured_choice(settings: Settings, reg) -> tuple[str, str]:
    """Public name of :func:`_configured_choice` — the PUT's env-pin check reads it."""
    return _configured_choice(settings, reg)


def _configured_choice(settings: Settings, reg) -> tuple[str, str]:
    """The ``(mode, source)`` this GET reports, mirroring the env/prefs
    precedence ``engine_select.resolve_llm_mode`` applies (rungs 1-2) but
    WITHOUT its connectivity probe — a probe answers "what would actually
    run", which belongs to ``preview`` below; this answers "what is
    configured", a synchronous, side-effect-free read."""
    has_fields_set = hasattr(settings, "model_fields_set")
    env_explicit = has_fields_set and "llm_mode" in settings.model_fields_set
    configured = (getattr(settings, "llm_mode", None) or "byok").strip().lower()
    if env_explicit:
        return configured, "env"
    pref_mode = engine_select._prefs_mode(reg)
    if pref_mode is not None:
        return pref_mode, "prefs"
    return configured, "default"


def _resolved_model_pair(settings: Settings, reg, mode: str, source: str) -> tuple[str, str]:
    """The ``(model, disambiguation_model)`` this GET reports for the
    CONFIGURED mode — not necessarily what a probe would pick it to run on
    (that's ``preview``). An explicit env pin (source == "env") never
    consults a G122 override, mirroring ``resolve_settings``'s own R4 gate.
    """
    overrides = {} if source == "env" else engine_select._model_overrides(reg, mode)
    if mode == "agent":
        model = overrides.get("agent_model") or agent_engine.model_for_stage(settings, None)
        disambiguation = overrides.get("agent_disambiguation_model") or agent_engine.model_for_stage(
            settings, "disambiguation"
        )
        return model, disambiguation
    if mode == "codex":
        # R-E17: an empty `codex_model` means "the plan's current default" —
        # reported as "" here (no model id lives in code); a real cycle's
        # pre-flight resolves it from `model/list`.
        model = overrides.get("codex_model") or codex_engine.model_for_stage(settings, None)
        disambiguation = (overrides.get("codex_disambiguation_model")
                          or codex_engine.model_for_stage(settings, "disambiguation") or model)
        return model, disambiguation
    if mode in engine_select.CLI_ENGINE_MODES:
        # G49/G50: "" = the tool's own default (OpenCode's pre-flight picks the first plan model it lists).
        model = overrides.get("cli_engine_model") or cli_engines.model_for_stage(settings, None)
        disambiguation = (overrides.get("cli_engine_disambiguation_model")
                          or cli_engines.model_for_stage(settings, "disambiguation") or model)
        return model, disambiguation
    if mode == "local":
        # Ollama binds one model for every stage (providers.resolve_llm_fn
        # forces `ollama/<ollama_model>` regardless of the caller's
        # requested model once `mode == "local"`) — there is no separate
        # disambiguation model to report.
        model = overrides.get("ollama_model") or settings.ollama_model
        return model, model
    model = overrides.get("litellm_model") or settings.litellm_model
    disambiguation = (
        overrides.get("litellm_disambiguation_model")
        or (getattr(settings, "litellm_disambiguation_model", "") or "").strip()
        or settings.litellm_model
    )
    return model, disambiguation


async def _candidates(settings: Settings, reg, *, mode: str, model: str | None) -> list[SleepEngineCandidate]:
    """The picker's six cards (R-E4; OpenRouter joined in R-AG12). Probes the whole registry once
    (``statuses`` is 30 s cached, so this is usually free) rather than
    one-off probing each connection — the same shared-cache pattern every
    other read of the registry already uses. The ChatGPT roster comes from
    the app-server snapshot (30 s cached, no quota, R-E18) and only once that
    plan is signed in: a signed-out home has no roster worth offering."""
    statuses = {status.id: status for status in await reg.statuses(fresh=False)}
    claude = statuses.get(engine_select.CLAUDE_CONNECTION_ID)
    chatgpt = statuses.get(engine_select.CODEX_CONNECTION_ID)
    ollama = statuses.get(engine_select.OLLAMA_CONNECTION_ID)

    # Vision item 4 (2026-10-28): the Claude plan's aliases as `claude --help` names them (cached a day, refreshed in
    # the background — this read never waits on it), the documented ones beside them; a configured or saved choice
    # stays listed (never swapped).
    saved_agent = (model if mode == "agent" else None) or settings.agent_model or None
    agent_models, agent_catalogue = model_catalogue.claude_plan(saved_agent)
    if settings.agent_model and settings.agent_model not in agent_models:
        agent_models.append(settings.agent_model)

    # R-E17: never a model id in code — the roster is whatever the plan's
    # own `model/list` says today (default first), plus a configured choice
    # so an existing pick never disappears from the list.
    codex_models: list[str] = []
    snap = None
    if chatgpt and chatgpt.connected:
        snap = await codex_app_server.snapshot()
        codex_models = list(snap.models) if snap else []
    configured_codex = (settings.codex_model or "").strip()
    if configured_codex and configured_codex not in codex_models:
        codex_models.append(configured_codex)

    try:
        ollama_models = list(await registry_module._ollama_fetch_tags(settings.ollama_base_url))
    except Exception:
        ollama_models = []

    # R-AG12: OpenRouter is a `byok` card with its own key. Its models are the
    # stored `openrouter/` model while that card is chosen (so a pick never
    # disappears), then its default — a tap writes the first (R-HS7).
    openrouter = byok.provider("openrouter")
    or_models = [model] if selected_card(mode, model) == "openrouter" and model else []
    if openrouter.default_model not in or_models:
        or_models.append(openrouter.default_model)
    or_connected = secrets.has_secret(openrouter.env)

    # R-AG12 + R-HS7: a tap writes the card's first model, and the app omits a nil one. From the
    # OpenRouter card (or when the env default itself is an `openrouter/` id) a bare `{mode: byok}`
    # would keep an `openrouter/` model and the API-key card could never be chosen — so it carries a
    # key model then: the first picker provider with a key, else the picker's first. Otherwise `[]`,
    # exactly as before (a tap keeps the stored or env model).
    key_models: list[str] = []
    if selected_card(mode, model) == "openrouter" or (settings.litellm_model or "").startswith("openrouter/"):
        with_key = [p for p in byok.PICKER if secrets.has_secret(p.env)]
        key_models = [_provider_default((with_key or list(byok.PICKER))[0])]
    # G237: a chosen Claude key lists what that key can use (the saved model first, so a tap keeps it), read from the
    # key's own list, the documented floor before one. No read here: a list is read on a click, a save or a run.
    claude_model = model if mode == "byok" and anthropic_models.is_claude(model) else None
    claude_catalogue = None
    if claude_model:
        key_models, claude_catalogue = anthropic_models.card(claude_model)

    cards = [
        SleepEngineCandidate(
            id="auto", label="Auto", available=True,
            # Ruling 46 (2026-10-28): the ladder in the order `engine_select._AUTO_LADDER` walks it.
            detail=("Your Claude plan if you're signed in, else your ChatGPT plan, else Cursor, else OpenCode on a "
                    "subscription. Never an API key unless you choose it."),
        ),
        SleepEngineCandidate(
            id="agent", label="Claude plan",
            available=bool(claude and claude.available), connected=bool(claude and claude.connected),
            models=agent_models, detail=claude.detail if claude else None,
            next_command=claude.next_command if claude else None,
        ),
        SleepEngineCandidate(
            id="codex", label="ChatGPT plan",
            available=bool(chatgpt and chatgpt.available), connected=bool(chatgpt and chatgpt.connected),
            models=codex_models,
            detail=((chatgpt.plan_label or "Signed in to ChatGPT.") if chatgpt and chatgpt.connected
                    else (chatgpt.detail if chatgpt else None)),
            next_command=chatgpt.next_command if chatgpt else None,
        ),
        SleepEngineCandidate(
            id="openrouter", label="OpenRouter", mode="byok", available=True, connected=or_connected,
            models=or_models,
            detail="Signed in to OpenRouter." if or_connected else "Sign in with OpenRouter, or paste a key.",
        ),
        SleepEngineCandidate(
            id="local", label="Ollama",
            available=bool(ollama and ollama.available), connected=bool(ollama and ollama.connected),
            models=ollama_models, detail=ollama.detail if ollama else None,
        ),
        SleepEngineCandidate(
            id="byok", label="API key", available=True, connected=True, models=key_models,
            detail="Your own key from Anthropic, OpenAI, Gemini, xAI, Groq or Mistral.",
        ),
    ]
    for card in cards:
        card.kind = {"auto": "auto", "agent": "plan", "codex": "plan", "local": "local"}.get(card.id, "key")
        card.engine = {"agent": "claude-cli", "codex": "codex-cli", "local": "ollama", "openrouter": "litellm",
                       "byok": "litellm"}.get(card.id)
    # G49/G50: the person's own signed-in Cursor, OpenCode and Grok, after the two plans — all choosable; Cursor and
    # OpenCode are also Auto's last two rungs (ruling 46), Grok never. Each probe is cached for 30 s, and this read
    # warms the cache the previews below resolve Auto against.
    statuses_cli = await asyncio.gather(*(cli_engines.astatus(spec, stale_ok=True)
                                          for spec in cli_engines.SPECS.values()))
    at = next(i for i, c in enumerate(cards) if c.id == "codex") + 1
    for offset, (spec, st) in enumerate(zip(cli_engines.SPECS.values(), statuses_cli)):
        saved = (model if mode == spec.mode else None) or None
        cards.insert(at + offset, SleepEngineCandidate(
            id=spec.mode, label=spec.name, kind="plan", engine=spec.label, mark=spec.mode,
            available=st.available, connected=st.connected,
            models=cli_engines.model_choices(spec, st, saved),
            detail=st.detail, billing_note=spec.billing_note, sign_in=st.sign_in or spec.sign_in,
            not_ready=st.not_ready, next_command=st.next_command,
            model_note=cli_engines.stale_model_sentence(spec, st, saved),
        ))
    _attach_catalogues(cards, agent_catalogue=agent_catalogue, snap=snap, configured_codex=configured_codex,
                       ollama_models=ollama_models, cli_statuses=dict(zip(cli_engines.SPECS, statuses_cli)),
                       mode=mode, model=model, claude_catalogue=claude_catalogue)
    key_model = (model if mode == "byok" and model and selected_card(mode, model) != "openrouter" else None) \
        or (key_models[0] if key_models else None) or settings.litellm_model
    await _attach_usage(cards, snap, or_models=or_models, key_model=key_model,
                        bank=telemetry.bank_name(settings), key_models=key_models if claude_model else None)
    if claude_model:
        card = next(c for c in cards if c.id == "byok")
        card.model_note = anthropic_models.forwarded_sentence(claude_model)
    return cards


def _provider_default(provider) -> str:
    """The model a provider's key starts on: for Claude, the standard tier of the key's own list (G237), the table's
    default for every other provider."""
    return anthropic_models.default_model() if provider.id == "anthropic" else provider.default_model


async def refresh_models(settings: Settings, card_id: str) -> bool:
    """The person's Refresh on one card: re-read its model list from its own harness now, through the same cached
    probe the page reads (so the GET that follows serves the new answer). ``False`` for a card with no list to read
    (Auto, the key cards). A probe that fails keeps the last answer — never an empty list."""
    if card_id == "agent":
        await asyncio.to_thread(model_catalogue.refresh_claude)
        return True
    if card_id == "codex":
        await codex_app_server.snapshot(fresh=True)
        return True
    if card_id in cli_engines.SPECS:
        await asyncio.to_thread(cli_engines.status, cli_engines.SPECS[card_id], fresh=True)
        return True
    if card_id == "local":
        return True   # Ollama's tags are read live on every GET already
    if card_id == "byok" and anthropic_models.has_key():
        # G237: the one key card with a list of its own: a read that bills nothing, on the person's click.
        await asyncio.to_thread(anthropic_models.refresh)
        return True
    return False


def _attach_catalogues(cards, *, agent_catalogue: dict, snap, configured_codex: str, ollama_models: list[str],
                       cli_statuses: dict, mode: str, model: str | None, claude_catalogue: dict | None = None) -> None:
    """Vision item 4: each card's ``models`` described — where each came from and when — from the reads this request
    already made (no probe of its own). The key cards list one default, said as ``default``."""
    import time as _time

    by_id = {c.id: c for c in cards}
    if (c := by_id.get("agent")) is not None:
        c.catalogue = ModelCatalogue(**agent_catalogue)
    if (c := by_id.get("codex")) is not None:
        roster = [(m, "harness") for m in (snap.models if snap else ())]
        c.catalogue = ModelCatalogue(**model_catalogue.catalogue(
            "codex-cli", roster, as_of=snap.as_of if snap else None, source="model/list",
            drift=bool(snap and snap.models_drift), saved=configured_codex or None))
    if (c := by_id.get("local")) is not None:
        c.catalogue = ModelCatalogue(**model_catalogue.catalogue(
            "ollama", [(m, "harness") for m in ollama_models], as_of=_time.time() if ollama_models else None,
            source="ollama tags", saved=model if mode == "local" else None))
    for card_id in ("openrouter", "byok"):
        if (c := by_id.get(card_id)) is not None:
            if card_id == "byok" and claude_catalogue is not None:
                c.catalogue = ModelCatalogue(**claude_catalogue)
                continue
            c.catalogue = ModelCatalogue(**model_catalogue.catalogue(
                "litellm", [(m, "default") for m in c.models], as_of=None, source="default"))
    for spec_mode, st in cli_statuses.items():
        spec, c = cli_engines.SPECS[spec_mode], by_id.get(spec_mode)
        if c is None:
            continue
        listed = set(st.models or ())
        rows = [(m, "harness" if m in listed else ("default" if m in spec.default_models else "saved"))
                for m in c.models]
        cat = model_catalogue.catalogue(
            spec.label, [r for r in rows if r[1] != "saved"], as_of=st.as_of or None,
            source=f"{spec.binaries[0]} models", drift=st.drift, tool=spec.name,
            saved=next((m for m, how in rows if how == "saved"), None))
        if spec is cli_engines.CURSOR:
            # Ruling 46a: a third-party model in Cursor says how it is billed before it is chosen.
            for row in cat["models"]:
                if not cli_engines.cursor_own_model(row["id"]):
                    row["billingNote"] = cli_engines.CURSOR_SEPARATE_BILLING
        c.catalogue = ModelCatalogue(**cat)


def _plan_window_usage(snap) -> SleepEngineUsage | None:
    """The ChatGPT plan's fullest window from the app-server snapshot."""
    if snap is None or not getattr(snap, "windows", ()):
        return None
    name, pct, resets = max(snap.windows, key=lambda w: w[1])
    return SleepEngineUsage(kind="plan-window", window=name, used_fraction=pct / 100.0,
                            resets_at=resets, as_of=snap.as_of, source="codex-snapshot")


async def _attach_usage(cards, snap, *, or_models: list[str], key_model: str, bank: str | None = None,
                        key_models: list[str] | None = None) -> None:
    """Fill each card's caption source. The ledger read and litellm's price
    table are off the event loop (the table's import is slow and cached)."""
    by_id = {c.id: c for c in cards}
    last = await asyncio.to_thread(cycle_usage.last_cycles, None, bank)
    wanted = list(dict.fromkeys([*or_models, key_model, *(key_models or [])]))
    prices = await asyncio.to_thread(lambda: {m: cycle_usage.list_price_per_million(m) for m in wanted})

    def _price(m: str) -> SleepEngineModelPrice:
        i, o = prices[m]
        return SleepEngineModelPrice(input_per_million_usd=i, output_per_million_usd=o,
                                     basis=price_supplement.price_basis(m))

    if (c := by_id.get("codex")) is not None:
        c.usage = _plan_window_usage(snap)
    if (c := by_id.get("agent")) is not None and last.get("claude-plan"):
        w = last["claude-plan"]
        c.usage = SleepEngineUsage(kind="plan-window", window=w["window"], used_fraction=w["used_fraction"],
                                   resets_at=w["resets_at"], as_of=w["as_of"], source="last-cycle")
    # Owner 2026-10-16: a plan card says how much of the plan its newest run used, not dollars; the list-price
    # equivalent rides beside it as the secondary "would have cost" figure.
    for card_id, connection in (("agent", "claude-plan"), ("codex", "chatgpt-plan")):
        run = (last.get("last-run") or {}).get(connection)
        if (c := by_id.get(card_id)) is None or not run:
            continue
        if c.usage is None:
            c.usage = SleepEngineUsage(kind="plan-window", source="last-cycle", as_of=run.get("as_of"))
        c.usage.last_run_share = list(run.get("share") or [])
        c.usage.last_run_equiv_usd = run.get("equiv_usd")
    for card_id, model_id, models in (("openrouter", or_models[0] if or_models else None, or_models),
                                      ("byok", key_model, key_models or [key_model])):
        card = by_id.get(card_id)
        if card is None or not model_id:
            continue
        i, o = prices[model_id]
        card.model_prices = {m: _price(m) for m in models if prices[m] != (None, None)}
        cost = (last.get(card_id) or {}).get("cost_usd")
        if i is not None or o is not None or cost is not None:
            card.usage = SleepEngineUsage(kind="list-price", model=model_id, input_per_million_usd=i,
                                          output_per_million_usd=o, last_cycle_cost_usd=cost)


def _preview(resolved: Settings, why: str) -> SleepEnginePreview:
    """One preview line for an already-resolved ``Settings`` copy (from
    ``engine_select.resolve_settings``) — the model each engine label reads
    off of is exactly what ``sleep_cycle``/``providers`` would use, so this
    can never drift from what actually runs."""
    engine = engine_select.engine_label(resolved)
    # R-E17: an unpicked ChatGPT-plan model reads as the plan's own default, named in words — the id
    # is only known once a cycle's pre-flight asks. One rule with a run's pinned pair (`run_keeps_engine`).
    model = engine_select.shown_model(resolved)
    return SleepEnginePreview(engine=engine, model=model, why=why, billing=billing_for(engine))


def run_keeps_engine(settings: Settings, previews: SleepEnginePreviews) -> bool:
    """A run of this bank is reading on an engine other than the one it would resolve now.

    A run resolves its engine once, at its start or Continue, and keeps it ("Auto" must not land on
    another, paid, engine at batch 9), so a choice written while it reads applies from the next start or
    Continue. The page says so rather than showing the new engine beside a run that is not using it.
    Compared against the preview of the run's own kind: a scheduled run against the scheduled line."""
    from api.services.sleep_cycle import get_sleep_state

    state = get_sleep_state()
    if state.status != "running":
        return False
    from api.services import sleep_queue

    ds = sleep_queue.active_drain(state, settings.memory_path)
    if ds is None:
        return False
    if not getattr(ds, "engine_label", None):
        return False   # reserved, not yet resolved
    now = previews.scheduled if getattr(ds, "started_by", "user") == "schedule" else previews.manual
    return (ds.engine_label, getattr(ds, "engine_shown", None)) != (now.engine, now.model)


#: How a run on an engine is billed, from its id alone (Sleep page v5). No provider is named:
#: the app words it from this enum and the engine label the person already chose.
_BILLING = {"claude-cli": "plan", "codex-cli": "plan", "litellm": "charged", "ollama": "local",
            "cursor-cli": "plan", "opencode-cli": "plan", "grok-cli": "plan", "antigravity-cli": "plan"}


def billing_for(engine: str | None) -> str:
    return _BILLING.get(engine or "", "unknown")


def _reserve_status(settings: Settings, reg, manual_engine: str) -> SleepReserveStatus:
    """The reserve line ("Leave room in my plan"): what is set, whether it applies to the
    engine a run you start would use, and which windows the last run saw the engine report."""
    from api.services import sleep_cycle, sleep_run_prefs

    opts = sleep_run_prefs.load(reg)
    applies = manual_engine in engine_select.RESERVE_ENGINES
    windows: list[SleepReserveWindow] = []
    from api.services import sleep_queue

    ds = sleep_queue.active_drain(sleep_cycle.get_sleep_state(), settings.memory_path)
    guard = getattr(ds, "guard", None) if ds is not None else None
    if guard is not None:
        windows = [SleepReserveWindow(**w) for w in guard.wire()["windows"]]
    elif applies and manual_engine == "claude-cli":
        windows = [SleepReserveWindow(window="five_hour"), SleepReserveWindow(window="seven_day")]
    return SleepReserveStatus(pct=opts.reserve_pct, choices=list(sleep_run_prefs.RESERVE_CHOICES),
                              applies=applies, windows=windows)


def _batch_api_status(settings: Settings, reg, previews: SleepEnginePreviews) -> SleepBatchApiStatus:
    """The Labs switch: there only for someone whose runs are charged on a Claude API key (or its sign-in)."""
    from api.services import anthropic_credential, direct_engines, sleep_run_prefs

    env = byok.provider("anthropic").env
    on_claude_key = any(p.billing == "charged" and direct_engines.for_model(p.model) is direct_engines.ANTHROPIC
                        for p in (previews.manual, previews.scheduled))
    pinned = "sleep_batch_api" in getattr(settings, "model_fields_set", ())
    return SleepBatchApiStatus(
        available=on_claude_key and (anthropic_credential.uses_signin() or secrets.has_secret(env)),
        on=bool(settings.sleep_batch_api) if pinned else sleep_run_prefs.load(reg).batch_api,
        locked=pinned)


def _spend_status(reg, manual_billing: str | None) -> SleepSpendStatus:
    """The spending limit (ROR-102): what is set, and whether a run you start would be charged per use."""
    from api.services import sleep_run_prefs, sleep_spend

    return SleepSpendStatus(limit_usd=sleep_run_prefs.load(reg).spend_limit_usd, choices=list(sleep_spend.CHOICES),
                            applies=manual_billing == "charged")


async def build_response(settings: Settings, reg) -> SleepEngineResponse:
    """Assembles the full GET/PUT /sleep/engine body. Called by both routes:
    PUT writes the pref first, then re-reads through this same function so
    the response it hands back is exactly what a subsequent GET would say —
    never a hand-built echo of the request body that could drift from what
    was actually persisted."""
    mode, source = _configured_choice(settings, reg)
    model, disambiguation_model = _resolved_model_pair(settings, reg, mode, source)
    # Kept BEFORE the two `resolve_settings` calls: it warms the registry's
    # status cache their cheap probes read (a cold cache falls back to a CLI spawn).
    candidates = await _candidates(settings, reg, mode=mode, model=model)

    # Ruling 46: the page never waits on a tool's status (`cli_wait=0`) — the read above already warmed it, and a
    # refresh still running reads as the last known answer.
    manual_settings, manual_why = await engine_select.resolve_settings(settings, reg, user_triggered=True, cli_wait=0)
    scheduled_settings, scheduled_why = await engine_select.resolve_settings(
        settings, reg, user_triggered=False, cli_wait=0
    )
    preview = SleepEnginePreviews(
        manual=_preview(manual_settings, manual_why),
        scheduled=_preview(scheduled_settings, scheduled_why),
    )

    # R-E13: the stored opt-in, or an env-pinned CICADA_AGENT_ALLOW_OVERAGE —
    # either one is what a cycle would honour, so the card shows it on.
    allow_overage = (bool((reg.prefs().get(PREF_KEY) or {}).get("allow_overage"))
                     or bool(settings.agent_allow_overage))
    # R-AG12 / R-AG14: the key provider the chosen card reads through — the stored key model's for
    # `byok` (the picker's selection), or, for Auto, the model Auto resolved to when that runs on a key.
    if mode == "byok":
        provider = byok.provider_for_model(model)
    elif mode == "auto" and preview.manual.engine == "litellm":
        provider = byok.provider_for_model(preview.manual.model)
    else:
        provider = None
    # R-AG11: the picker — ids, names and key PRESENCE only, never a value.
    providers = [
        SleepEngineProvider(id=p.id, label=p.brand, connection_id=p.connection_id,
                            has_key=secrets.has_secret(p.env), default_model=_provider_default(p),
                            key_url=p.key_url)
        for p in byok.PICKER
    ]
    roles = _roles(settings, reg, mode, source, model, disambiguation_model)
    return SleepEngineResponse(
        roles=roles,
        mode=mode, model=model, disambiguation_model=disambiguation_model,
        source=source, candidates=candidates, preview=preview, allow_overage=allow_overage,
        selected=selected_card(mode, model), provider=provider, providers=providers,
        anthropic_credential=anthropic_credential.choice(),
        reserve=_reserve_status(settings, reg, preview.manual.engine),
        spend=_spend_status(reg, preview.manual.billing),
        batch_api=_batch_api_status(settings, reg, preview),
        run_keeps_engine=run_keeps_engine(settings, preview),
        auto_local_kept_on=_auto_local_kept_on(reg),
    )


def _roles(settings: Settings, reg, mode: str, source: str, model: str, disambiguation_model: str) -> list[SleepEngineRole]:
    """The four rows (ruling 85). A role with a stored model of its own reports it (``chosen``); any other reports the
    engine slot it follows. With nothing chosen the Researcher on the Claude plan runs the lookup tier
    (``web_check_agent_model``), which is what its calls have always been sent on there."""
    from api.services import engine_roles

    own = (engine_roles.chosen(settings) if source == "env"
           else engine_select._model_overrides(reg, mode).get("role_models") or {})
    slots = {"main": model, "small": disambiguation_model or model}
    rows = []
    for role in engine_roles.ROLES:
        slot = engine_roles.SLOT_TODAY[role]
        follows = slots[slot] or ""
        if role == engine_roles.RESEARCHER and mode == "agent":
            follows = str(getattr(settings, "web_check_agent_model", "") or "").strip() or follows
        rows.append(SleepEngineRole(role=role, slot=slot, model=own.get(role) or follows, chosen=role in own,
                                    choosable=role in engine_roles.CHOOSABLE and mode not in ("auto", "local")))
    return rows


def _validated_roles(body: SleepEngineChoice, reg) -> dict[str, str | None] | None:
    """A PUT's ``roles`` as ``{role: model or None}``, or ``None`` when the body names none. 422 before anything is
    stored: a role that has no slot of its own, a mode with nothing for a role to attach to, a model id the engine would
    refuse, or (on a key) a model billed to another key than the main model's."""
    from api.services import engine_roles

    if body.roles is None:
        return None
    out: dict[str, str | None] = {}
    for role, choice in body.roles.items():
        if role in engine_roles.SLOT_FIELD:
            field = "model" if role == engine_roles.READER else "disambiguationModel"
            raise HTTPException(status_code=422, detail=f"the {role}'s model is `{field}`, not a role of its own")
        if role not in engine_roles.CHOOSABLE:
            raise HTTPException(status_code=422, detail=f"roles must be among {engine_roles.CHOOSABLE}")
        value = choice.model if choice is not None else None
        out[role] = value.strip() if isinstance(value, str) and value.strip() else None
    chosen = {role: value for role, value in out.items() if value}
    if not chosen:
        return out
    if body.mode in ("auto", "local"):
        why = ("Auto picks the engine when a run starts" if body.mode == "auto"
               else "a model on this computer reads every step")
        raise HTTPException(status_code=422, detail=f"a role cannot have its own model here: {why}")
    if body.mode in ("agent", "codex", *engine_select.CLI_ENGINE_MODES):
        for value in chosen.values():
            if not agent_engine.is_valid_model_id(value):
                raise HTTPException(status_code=422, detail="invalid model id for this engine")
            if body.mode == "opencode" and cli_engines.metered_refusal(cli_engines.OPENCODE, value):
                raise HTTPException(status_code=422, detail=cli_engines.metered_refusal(cli_engines.OPENCODE, value))
    else:
        entry = reg.prefs().get(PREF_KEY) or {}
        main = body.model if "model" in body.model_fields_set else (
            entry.get("model") if entry.get("mode") == "byok" else None)
        for value in chosen.values():
            if not _LITELLM_ID.fullmatch(value):
                raise HTTPException(status_code=422, detail="invalid model id for this engine")
            # With no main model stored the environment's reads, and the resolver applies the same rule there.
            if main and not engine_roles.same_source(main, value):
                raise HTTPException(status_code=422,
                                    detail="a role's model must be on the same key as the main model for now")
    return out


def _write_roles(body: SleepEngineChoice, reg, roles: dict[str, str | None] | None, previous: dict) -> None:
    """Stores ``roles`` beside the mode that owns them. A switch of mode, or of the key a byok model bills, drops every
    stored role unless this PUT names roles itself: a role's model never outlives the engine it was chosen on."""
    from api.services import engine_roles

    stored = previous.get("roles") if isinstance(previous.get("roles"), dict) else {}
    kept = dict(stored)
    mode_changed = previous.get("mode") is not None and previous.get("mode") != body.mode
    key_changed = (body.mode == "byok" and "model" in body.model_fields_set and body.model
                   and previous.get("model") and not engine_roles.same_source(str(previous["model"]), body.model))
    if mode_changed or key_changed:
        kept = {}
    for role, value in (roles or {}).items():
        if value:
            kept[role] = {"model": value}
        else:
            kept.pop(role, None)
    if kept != stored:
        reg.set_pref(PREF_KEY, "roles", kept or None)


def _auto_local_kept_on(reg) -> str | None:
    """The day ruling 36 D1's one-time step kept this person's local model as their explicit choice, while it still is
    (`engine_select.retire_auto_local_rung`) — the app says so in one line; ``None`` otherwise."""
    entry = reg.prefs().get(PREF_KEY) or {}
    record = entry.get(engine_select.AUTO_LOCAL_RECORD_KEY) or {}
    if isinstance(record, dict) and record.get("outcome") == "kept_local" and entry.get("mode") == "local":
        return record.get("on")
    return None


def validate_and_write(body: SleepEngineChoice, reg) -> None:
    """Validates a PUT body and, only if it passes, persists it. Raises
    ``HTTPException(422)`` — never writes a half-valid choice."""
    if body.mode not in VALID_MODES:
        raise HTTPException(status_code=422, detail=f"mode must be one of {VALID_MODES}")

    if body.mode in ("agent", "codex", *engine_select.CLI_ENGINE_MODES):
        # Both plan engines pass the id to a CLI as `--model`/`-m`: the same
        # charset `build_argv` enforces before any spawn (a leading `-` must
        # never become a flag) is checked here, before it is ever stored.
        if body.model is not None and not agent_engine.is_valid_model_id(body.model):
            raise HTTPException(status_code=422, detail="invalid model id for this engine")
        if body.disambiguation_model is not None and not agent_engine.is_valid_model_id(
            body.disambiguation_model
        ):
            raise HTTPException(
                status_code=422, detail="invalid disambiguation model id for this engine"
            )
        # Rail 2: an OpenCode model on an API key is refused here too, before it is stored.
        if body.mode == "opencode":
            for value in (body.model, body.disambiguation_model):
                if value and cli_engines.metered_refusal(cli_engines.OPENCODE, value):
                    raise HTTPException(status_code=422, detail=cli_engines.metered_refusal(cli_engines.OPENCODE, value))
    elif body.mode == "local":
        if body.model is not None and not body.model.strip():
            raise HTTPException(status_code=422, detail="model must not be blank")
        if body.disambiguation_model is not None and not body.disambiguation_model.strip():
            raise HTTPException(status_code=422, detail="disambiguation model must not be blank")
    elif body.mode == "byok":
        # R-AG12: LiteLLM routes on the id's prefix, so a key model is
        # checked for shape before it is stored; an explicit null still clears.
        if body.model is not None and not _LITELLM_ID.fullmatch(body.model):
            raise HTTPException(status_code=422, detail="invalid model id for this engine")
        if body.disambiguation_model is not None and not _LITELLM_ID.fullmatch(body.disambiguation_model):
            raise HTTPException(
                status_code=422, detail="invalid disambiguation model id for this engine"
            )

    roles = _validated_roles(body, reg)

    # Cross-mode staleness guard: `model`/`disambiguation_model` share ONE
    # untyped string slot per `sleep-engine` pref entry, tagged only by the
    # entry's own `mode` — `engine_select._model_overrides` applies it only
    # when the resolved mode equals that stored mode (Task 4 review round 1),
    # so the slot must never outlive a mode switch either. Clear a
    # field on a mode switch unless this same PUT also supplies a fresh
    # value for it, so a Local-mode Ollama tag can never survive a switch to
    # Agent mode and get misread as a Claude alias (or vice versa).
    previous = dict(reg.prefs().get(PREF_KEY) or {})
    previous_mode = previous.get("mode")
    mode_changed = previous_mode is not None and previous_mode != body.mode
    if mode_changed and "model" not in body.model_fields_set:
        reg.set_pref(PREF_KEY, "model", None)
    if mode_changed and "disambiguation_model" not in body.model_fields_set:
        reg.set_pref(PREF_KEY, "disambiguation_model", None)

    # `mode` is always written — the one required field. `model`/
    # `disambiguation_model` use the same "omitted vs explicitly null"
    # idiom `routers/connections.py::PrefsBody` already uses for `tier`.
    reg.set_pref(PREF_KEY, "mode", body.mode)
    if "model" in body.model_fields_set:
        reg.set_pref(PREF_KEY, "model", body.model)
    if "disambiguation_model" in body.model_fields_set:
        reg.set_pref(PREF_KEY, "disambiguation_model", body.disambiguation_model)
    _write_roles(body, reg, roles, previous)
    # R-E13: the opt-in is stored only while it is on; `None` removes the key
    # so an opted-out bank's prefs file reads exactly as one that never chose.
    if "allow_overage" in body.model_fields_set:
        reg.set_pref(PREF_KEY, "allow_overage", True if body.allow_overage else None)
    # R-AG13: a key's model pins its judge — the env default judge (`gpt-5.4-nano`)
    # is an OpenAI model and cannot run on an Anthropic, Groq or OpenRouter key.
    if (body.mode == "byok" and "model" in body.model_fields_set and body.model
            and "disambiguation_model" not in body.model_fields_set):
        # G237: on a Claude key the judge is the small tier, as on the plan, whatever the main model is.
        judge = anthropic_models.default_judge() if anthropic_models.is_claude(body.model) else body.model
        reg.set_pref(PREF_KEY, "disambiguation_model", judge)

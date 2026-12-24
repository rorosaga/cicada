import os
from functools import lru_cache
from pathlib import Path

from loguru import logger
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings

from api import settings_file
from api.services.bank_registry import resolve_active_bank_path

# Key-backed embedding modes -> the env var whose presence keeps them from
# degrading to local. Module-level so pydantic doesn't treat it as a field.
_EMBEDDING_MODE_KEYS = {"openai": "OPENAI_API_KEY", "openrouter": "OPENROUTER_API_KEY"}


class Settings(BaseSettings):
    # Memory storage.
    #
    # ``memory_root`` is the *container* for the whole memory system: the legacy
    # in-place files (``<root>/entities``, ``<root>/episodes``, ``<root>/.git``)
    # that are the synthetic ``default`` bank, the ``<root>/banks.yaml`` registry,
    # and ``<root>/banks/<name>/`` for every non-legacy bank.
    #
    # ``memory_path`` (below) is the *resolved active bank* — a computed property
    # so a bank switch (which mutates ``banks.yaml``, not this object) takes effect
    # without a restart even though ``get_settings()`` is ``@lru_cache``d.
    #
    # The raw field accepts both ``CICADA_MEMORY_ROOT`` and the legacy
    # ``CICADA_MEMORY_PATH`` env var (via ``validation_alias``) so existing
    # installs + the test suite (which set ``CICADA_MEMORY_PATH``) keep working
    # verbatim. With no ``banks.yaml`` on disk, ``memory_path`` returns the root
    # unchanged — identical to pre-banks behavior.
    memory_root: Path = Field(
        default=Path.home() / "cicada" / "memory",
        validation_alias=AliasChoices("CICADA_MEMORY_PATH", "CICADA_MEMORY_ROOT"),
    )

    @property
    def memory_path(self) -> Path:
        """The active memory bank's on-disk dir (resolved per-access)."""
        return resolve_active_bank_path(self.memory_root)

    # Embedding backend for the vector index.
    #   "local"  -> sentence-transformers on-device (no API key, offline). Default.
    #               EmbeddingGemma-300M (768-dim) — Google DeepMind, gated on HF
    #               (accept the license + set HF_TOKEN to download).
    #   "openai" -> text-embedding-3-small via OpenAI (needs OPENAI_API_KEY)
    # The mode requested here is the *configured* mode; the *resolved* mode
    # (see ``resolved_embedding_mode``) auto-degrades openai -> local when no
    # OPENAI_API_KEY is present so a key-less install still gets semantic search.
    # Default is "local" so Cicada runs fully on-device with no API/quota
    # dependency (the thesis's zero-infra goal); set CICADA_EMBEDDING_MODE=openai
    # to use OpenAI. Note: local and openai produce different-dimension vectors,
    # so switching modes requires a full index rebuild.
    #   "openrouter" -> OpenRouter /embeddings (needs OPENROUTER_API_KEY).
    #                   Default model google/gemini-embedding-2 (~3072-dim, the
    #                   real dim is recorded live from the first response). Like
    #                   openai it auto-degrades to local when the key is missing.
    embedding_mode: str = "local"             # CICADA_EMBEDDING_MODE
    embedding_model: str = "text-embedding-3-small"  # CICADA_EMBEDDING_MODEL (openai)
    # Local-mode model name (used when the resolved mode is "local").
    embedding_model_local: str = "google/embeddinggemma-300m"
    # OpenRouter-mode embedding model (used when the resolved mode is "openrouter").
    # CICADA_EMBEDDING_MODEL maps to this when mode=openrouter; we keep a separate
    # field so swapping mode doesn't clobber the openai model name and vice-versa.
    embedding_model_openrouter: str = "google/gemini-embedding-2"
    # What an entity page's search vector is made from (2026-10-16 perf, owner decision 4) — CICADA_ENTITY_EMBED_TEXT:
    #   "full"  -> name, type, aliases and the whole body, its claims fence included. Today's behaviour, the default.
    #   "prose" -> the same without the claims fence (claims have their own vectors), capped at
    #              `vector_index.ENTITY_EMBED_MAX_CHARS`. Flipped only after `benchmarks.recall_ab` shows search no
    #              worse on the person's own queries. A change re-embeds every page once (the text hash moves).
    entity_embed_text: str = "full"

    # LiteLLM model (format: provider/model-name)
    # Examples: gpt-5.4-mini, anthropic/claude-sonnet-4-20250514, gemini/gemini-2.0-flash
    # LiteLLM reads OPENAI_API_KEY, ANTHROPIC_API_KEY, GEMINI_API_KEY from env automatically
    litellm_model: str = "gpt-5.4-mini"

    # Dedicated model for Stage 2 same/different/unsure disambiguation judge.
    # This call fires once per token-overlap candidate pair and does not need
    # the full reasoning depth of the main sleep-cycle model, so by default we
    # point it at a cheaper/faster model. Set CICADA_LITELLM_DISAMBIGUATION_MODEL
    # to override. An empty value falls back to ``litellm_model``.
    litellm_disambiguation_model: str = "gpt-5.4-nano"

    # Dedicated model for the sleep/consolidation path. Empty (the default)
    # means "use litellm_model", so an unconfigured install behaves identically
    # to today. Set CICADA_CONSOLIDATION_MODEL to point consolidation at any
    # provider litellm can route (e.g. openrouter/z-ai/glm-5.2) without changing
    # the default litellm_model used everywhere else. Read via
    # ``effective_consolidation_model``.
    consolidation_model: str = ""             # CICADA_CONSOLIDATION_MODEL

    # G194: opt-in until the owner reviews the synthetic call/timing results.
    summary_synthesis_enabled: bool = False  # CICADA_SUMMARY_SYNTHESIS_ENABLED
    # G194 articles (owner 2026-10-09): a page resting on 2+ conversations is rewritten as an article — a lead and
    # prose sections compiled from its record — each time it gains material (`entity_article`). Opt-in until the
    # owner reviews the before/after and the call/size numbers, like the synthesis switch above; on, it replaces
    # that call for those pages. Since 2026-10-17 ("uncap what the agents can write to") a page on one conversation,
    # a new page included, gets the writer too when its record holds `page_article_min_material` inputs (facts,
    # dated lines, claims, questions, what the conversation said); below that it is a stub: the deterministic merge,
    # no call.
    page_articles_enabled: bool = False      # CICADA_PAGE_ARTICLES_ENABLED
    # G256 step 3 (ruling 70 amended, owner 2026-12-09): with articles on, a page no one has read lately keeps the merge and
    # its `prose_owed` stamp instead of a writer call; a read brings it back to the next Sleep (`lazy_articles`).
    # Off writes every page as before (benchmarks that judge the prose turn it off).
    page_articles_lazy: bool = True          # CICADA_PAGE_ARTICLES_LAZY
    # G237, step 1 (2026-12-22): the steps that ran after every batch of a Sleep run (page text, the check for repeated
    # facts, habits, open questions) run once, when the run has read everything, over all it touched (`run_finish`). Off until the benchmark shows
    # answers no worse over three runs; then it goes on for everybody. No screen.
    sleep_finish_once: bool = False          # CICADA_SLEEP_FINISH_ONCE
    page_article_min_material: int = 4       # CICADA_PAGE_ARTICLE_MIN_MATERIAL (1 = every page with anything to say)
    # The writer's prompt is never clipped; a page whose inputs are larger keeps the deterministic merge.
    page_article_max_input_chars: int = 60000  # CICADA_PAGE_ARTICLE_MAX_INPUT_CHARS

    # Optional OpenRouter attribution headers, attached by the provider factory
    # ONLY when the resolved model id starts with "openrouter/". Both empty (the
    # default) => no headers attached, so the default path is untouched.
    openrouter_referer: str = ""              # CICADA_OPENROUTER_REFERER (HTTP-Referer)
    openrouter_title: str = "Cicada"          # CICADA_OPENROUTER_TITLE (X-OpenRouter-Title)

    # LLM consolidation mode — how ``resolve_llm_fn`` routes the sleep-cycle
    # model. ``"auto"`` (the default since 2026-10-19, owner: "the defaults now are either the Claude plan or the
    # Codex/ChatGPT plan") resolves to the Claude plan when it probes connected, else the ChatGPT plan when it is
    # signed in, else Ollama when it is running — and NEVER to a metered API key by itself: with none of them there is
    # no engine, said in words (``engine_select.NO_ENGINE``). ``"byok"`` is the person's choice of an API key —
    # whatever ``litellm_model`` (or ``effective_consolidation_model``) resolves to, routed through litellm's provider
    # prefixes (openai/anthropic/openrouter/...) with the matching *_API_KEY — set here or by the Settings → Sleep
    # picker. "local" routes to an on-device Ollama server — no API key required, fully offline — by binding the
    # model to ``ollama/<ollama_model>`` and pointing litellm's api_base at ``ollama_base_url``. ``"agent"`` runs
    # every call through the user's own ``claude`` CLI on their subscription (G74(a)); ``"codex"`` runs every
    # call through Cicada's own ``codex exec`` sign-in on the person's ChatGPT plan (G49, Track E). Resolution
    # happens once per Sleep cycle in ``engine_select``; ``resolve_llm_fn`` treats an unresolved ``"auto"`` as
    # ``"byok"`` and never shells out synchronously — a RESOLVED auto that found no engine carries
    # ``no_engine_reason`` and refuses every call before it is made.
    llm_mode: str = "auto"                    # CICADA_LLM_MODE (agent|auto|byok|codex|local|cursor|opencode|grok|antigravity)
    # Set only on a resolved copy (``engine_select.resolve_settings``) whose engine selection found nothing it may use:
    # the sentence saying why. Every engine call built from that copy refuses with it (``providers.resolve_llm_fn``).
    no_engine_reason: str = ""
    # Model name passed to Ollama when llm_mode="local" (litellm bind:
    # "ollama/<ollama_model>"). Does NOT include the "ollama/" prefix itself.
    ollama_model: str = "llama3.1"             # CICADA_OLLAMA_MODEL
    # Base URL of the local Ollama server, forwarded to litellm as api_base.
    ollama_base_url: str = "http://localhost:11434"  # CICADA_OLLAMA_BASE_URL

    # G74(a) — the agent rung (llm_mode="agent"): Sleep runs through the
    # user's own `claude` CLI on their plan. `litellm_model` ids
    # ("gpt-5.4-mini", "openrouter/z-ai/glm-5.2") are meaningless to
    # `claude --model`, so the rung has its own two-model pair mirroring the
    # main/disambiguation split: an alias or a full Claude model id.
    agent_model: str = "sonnet"                     # CICADA_AGENT_MODEL
    agent_disambiguation_model: str = "haiku"       # CICADA_AGENT_DISAMBIGUATION_MODEL
    # Concurrent `claude -p` subprocesses. Stage 1 fans out at MAX_CONCURRENCY
    # (10) and each fan-out slot would otherwise be one more process; 3 keeps
    # the machine usable and the plan's own rate limit further away.
    agent_max_concurrency: int = 3                  # CICADA_AGENT_MAX_CONCURRENCY
    # R-E1/R-E11–R-E14 (2026-09-23) — the claude-cli rung, hardened the
    # Hermes way. `--effort` for a call whose caller asked for reasoning OFF
    # (Stage 1 and Stage 2's judge pass extra_body.reasoning.enabled=False,
    # which the CLI has no other form for). `claude --help` 2.1.280:
    # low|medium|high|xhigh|max. "" = the CLI's own default.
    agent_low_effort: str = "low"                   # CICADA_AGENT_LOW_EFFORT
    # CLAUDE_CODE_MAX_RETRIES for Cicada's spawns. The CLI default (10) can
    # retry a plan 429 until the 300 s wall clock turns it into a timeout
    # (R1 gap B); 2 still rides out a transient 5xx.
    agent_cli_max_retries: int = 2                  # CICADA_AGENT_CLI_MAX_RETRIES
    # Stop a cycle once the CLI reports the 5-hour window at or past this
    # fraction, leaving the person room to work (R-E12).
    agent_stop_utilization: float = 0.9             # CICADA_AGENT_STOP_UTILIZATION
    # Let Sleep keep going on Claude extra usage (Anthropic bills it
    # separately). Off unless chosen (G117); Settings → Sleep's pref
    # promotes it when CICADA_LLM_MODE is not pinned (R-E13).
    agent_allow_overage: bool = False               # CICADA_AGENT_ALLOW_OVERAGE
    # Ruling 121 (2026-12-22): Sleep's step for two names of one person or thing (`two_names`). Off by default. On one
    # computer it is turned on and off with `python -m api.scripts.two_names on|off`, no restart; this turns it on too.
    two_names: bool = False                         # CICADA_TWO_NAMES
    # Stage 1 through `--json-schema`. OFF until the demo-bank comparison is
    # recorded in G49 (R-E14, R1 §5.4).
    agent_extraction_schema: bool = False           # CICADA_AGENT_EXTRACTION_SCHEMA

    # R-E2/R-E17 — the codex rung (llm_mode="codex"): `codex exec` in
    # Cicada's own Codex home. No model id is pinned in code: "" means the
    # plan's current default (resolved from `model/list` at a cycle's
    # pre-flight; no `-m` elsewhere). Every model on the live roster lists
    # `low` effort (2026-09-23).
    codex_model: str = ""                           # CICADA_CODEX_MODEL
    codex_disambiguation_model: str = ""            # CICADA_CODEX_DISAMBIGUATION_MODEL
    codex_reasoning_effort: str = "low"             # CICADA_CODEX_REASONING_EFFORT

    # G49 — the person's own signed-in agent CLIs as Sleep engines (llm_mode="cursor"|"opencode"|"grok"|"antigravity",
    # `cli_engines`). Only one is ever the engine, so one model pair serves whichever it is; "" = the tool's
    # own default (no model flag), except OpenCode, whose pre-flight picks the first plan model it lists.
    cli_engine_model: str = ""                      # CICADA_CLI_ENGINE_MODEL
    cli_engine_disambiguation_model: str = ""       # CICADA_CLI_ENGINE_DISAMBIGUATION_MODEL

    # Ruling 80 (G246, ``light_reads``): set only on the copy a batch of old bulk saves runs on, never by the environment —
    # the person's own main model per field (``agent_model`` / ``litellm_model``), which the same-name second look
    # (``same_name_tend.main_tier``) still reads with: accuracy on people over price on a bookmark.
    kept_main_models: dict[str, str] = {}

    # Ruling 85 (``engine_roles``): the model the person chose for a role with a slot of its own (``writer``,
    # ``researcher``), read by the provider door for that role's routed stages. Set on the resolved copy from the stored
    # ``sleep-engine`` pref, for the mode that wrote it; empty (the default) routes nothing, so every stage reads the
    # model it read before roles. The Reader's and the Judge's choices are the engine's own main and light model fields.
    role_models: dict[str, str] = {}              # CICADA_ROLE_MODELS (JSON), an operator's pin
    # Ruling 85a (owner 2026-12-01, ``writer_tier.Live``): a page only saves touched is written on the engine's light
    # model, checked by code and redone on the main model when the check fails. On by default; an operator's off switch.
    sleep_writer_light_tier: bool = True          # CICADA_SLEEP_WRITER_LIGHT_TIER
    # G237, token run lever 2 (2026-12-07): Sleep's calls on a Claude key through the Message Batches API, half the
    # price, minutes per answer instead of seconds, so a night may take hours (``anthropic_batch``). Off; the person turns
    # it on in Settings → Sleep → Labs (pref ``batch_api``, read by ``engine_select``); setting this pins it.
    sleep_batch_api: bool = False                 # CICADA_SLEEP_BATCH_API

    # Server
    host: str = "127.0.0.1"
    port: int = 8000

    # G15 — the user's GitHub handle, used to render their profile picture
    # (https://github.com/<handle>.png) as the avatar for `user`-authored
    # commits on the Contributors page. Optional: set CICADA_GITHUB_USER to
    # override; otherwise it's derived from the repo's `origin` remote.
    github_user: str = ""  # CICADA_GITHUB_USER

    # Sleep cycle thresholds
    sleep_promotion_threshold: int = 2
    # Stage 2's judge calls in flight at once (a batch's names judged against the
    # pages on disk, ahead of the per-name loop; every decision is still made in
    # order). 1 = one call after another. A plan engine is further capped,
    # process-wide, by `agent_max_concurrency`, which Stage 1 already runs under.
    sleep_resolve_concurrency: int = 3              # CICADA_SLEEP_RESOLVE_CONCURRENCY
    # Stage 2 leaves out of the judge's list the pages that share only a common word with a new name
    # (`services/candidate_filter.py`). Off until a benchmark shows no loss.
    sleep_fewer_name_questions: bool = False                 # CICADA_SLEEP_FEWER_NAME_QUESTIONS
    decay_nudge_threshold: float = 0.4
    archive_threshold: float = 0.2

    # G147 — spacing-aware decay. A page's weekly rate is its class's (or its
    # explicit `decay_rate:`) x max(floor, 1 / (1 + alpha·ln w)), w = the
    # distinct ISO weeks it came up in — fifty mentions in one afternoon are one
    # week. 0.6 / 0.25 is the ruled curve (plan R-FD1: floor reached near 148
    # weeks); `decay_policy.spacing_params` clamps both so a mis-set value can
    # never freeze decay.
    decay_spacing_alpha: float = 0.6     # CICADA_DECAY_SPACING_ALPHA
    decay_spacing_floor: float = 0.25    # CICADA_DECAY_SPACING_FLOOR

    # HOW OFTEN PROGRESS IS SAVED (owner, 2026-09-29: "i dont want to cap the max
    # episodes per sleep ... its just progress that cicada has to go through").
    # A person-started run (Consolidate) reads EVERYTHING that was waiting when it
    # began, in batches of this many conversations; each batch is a whole pipeline
    # that Stage 5 files and commits, so a cancel or a plan stop loses at most the
    # batch in progress. A scheduled cycle (TODO ruling 4: it runs on an API key)
    # still reads exactly one batch — draining unattended would be real money. Keep
    # it <= 50: a commit records at most `MAX_SESSION_TRAILERS` conversations. It
    # still doubles as the Sleep-debt volume reference (`sleep_debt.py`), i.e. a
    # saved batch's worth of waiting episodes reads as "fully behind".
    #
    # Sleep-control episode cap — one cycle spawns roughly one LLM call chain
    # per episode across Stages 1-4 (the agent rung's own measurement is
    # ~200-350 subprocess calls for a 20-episode cycle, ~90% serialized on
    # Stage 2's per-name judge loop), so an unbounded queue on a first run
    # (or after days offline) can run for hours with no way to stop it short
    # of killing the backend. 25 keeps one cycle's worst-case wall-clock in
    # the same known, bounded order of magnitude as that 20-episode
    # measurement rather than scaling with however large the backlog is (a
    # first-run backlog of ~1,200 episodes then drains over ~48 cycles
    # instead of one multi-hour run); a typical day's capture volume is well
    # under this, so the cap is invisible in normal operation. Episodes
    # beyond the cap stay `processed: false` and are picked up by the next
    # cycle — the queue is already resumable by design, so a capped cycle
    # costs nothing but time. `POST /sleep/cancel` covers wanting to stop a
    # single (possibly still-capped) cycle early.
    sleep_max_episodes_per_cycle: int = 25   # CICADA_SLEEP_MAX_EPISODES_PER_CYCLE

    # G60 — open-question re-scoring. An open conflict every one of whose
    # options has been silent for this many days is escalated (question
    # rewritten, a "Neither anymore" option inserted, priority dropped).
    inbox_stale_after_days: int = 90     # CICADA_INBOX_STALE_AFTER_DAYS
    # Most NEW decay items ("Still tracking X?") one Sleep cycle may open. An
    # entity already holding an open decay item is refreshed, never duplicated,
    # and does not count; what a cycle cannot open waits for the next (the page
    # is still below the threshold) and is counted in the cycle's report.
    decay_inbox_cap_per_cycle: int = 10  # CICADA_DECAY_INBOX_CAP_PER_CYCLE
    # How far out a "Not sure — remind me later" pushes `remind_after` when the
    # request does not name a number of days.
    inbox_defer_days: int = 30           # CICADA_INBOX_DEFER_DAYS

    # Stage 5.57 link-enrichment (M5f) — bounded, offline-safe media-link
    # description enrichment into CPCG `describes`/`recommends` claims.
    link_enrich_enabled: bool = True          # CICADA_LINK_ENRICH_ENABLED kill switch
    link_enrich_max_per_cycle: int = 20       # hard cap on LLM summarize calls/cycle
    link_enrich_min_desc_len: int = 120       # chars; shorter OG desc => trigger summarize
    link_enrich_excerpt_chars: int = 2000     # chars of visible body text fed to the LLM
    # G102 cheap slice + backfill (2026-09-02). `link_enrich_max_per_cycle`
    # above caps the IN-CYCLE Stage 5.57 pass; this caps the Sleep-tail
    # BACKFILL over the whole bank's pre-existing media pages, which runs on
    # idle nights too (`sleep_cycle._backfill_links_safely`) and drains the
    # bank oldest-first until nothing is left. 20/night keeps a 600-link
    # bank draining in about a month with at most 20 fetches + 20 summaries
    # + ~5 extraction calls per night.
    link_enrich_backfill_per_cycle: int = 20   # CICADA_LINK_ENRICH_BACKFILL_PER_CYCLE
    # Owner ruling 2026-10-16 (G61): the web lookup on Sleep's tail settles at most this many public-thing
    # questions a run (one search call each); 0 turns the step off. `web_lookup`.
    web_check_per_run: int = 8                 # CICADA_WEB_CHECK_PER_RUN
    # 2026-10-19: the plan tier a web lookup runs on, for that one call only — same plan, same switch and limits as the
    # person's own Sleep engine. A cheap Sleep tier answered "not sure" on what its own search plainly said. Empty = the
    # person's Sleep model. Never applied to a metered key (that spend is the person's own choice of model).
    web_check_agent_model: str = "sonnet"      # CICADA_WEB_CHECK_AGENT_MODEL
    # Ruling 84 (owner 2026-11-25): Cicada's own agent works open questions with the person's files, the web and their browser,
    # as Claude Code sessions on their plan whatever engine Sleep reads with. The one switch; `harness_agent`, `harness_questions`.
    harness_agent: bool = True                 # CICADA_HARNESS_AGENT
    # The agent's third compartment alone (reading through the person's signed-in browser, `harness_browse`): this device's own switch,
    # read fresh by `harness_browse.signed_in_switch`, so the person can turn it off without turning the agent off. On by default (ruling 84).
    harness_signed_in: bool = True             # CICADA_HARNESS_SIGNED_IN
    # Owner ruling 44 (2026-10-27, G121): light web context for public pages on Sleep's tail — at most this many
    # lookups a run (one plan web-search call each, plus at most `web_context.WIKIDATA_BUDGET` public-test lookups);
    # 0 turns the step off. Plan only: a metered key is never spent here. `web_context`.
    web_context_per_run: int = 6               # CICADA_WEB_CONTEXT_PER_RUN
    # Ruling 48 part 5 (2026-10-29): "In short" lines Sleep's tail writes for long pages the person talks about often —
    # at most this many pages a run, on the engine's small tier; 0 turns the step off. `in_short`.
    in_short_per_run: int = 10                 # CICADA_IN_SHORT_PER_RUN
    # ROR-117 / ruling 68: recordings and files whose words Sleep reads once for a summary — at most this many a run,
    # on the engine's small tier; 0 turns the step off. `media_read`.
    media_read_per_run: int = 5                # CICADA_MEDIA_READ_PER_RUN
    look_read_per_run: int = 6                 # CICADA_LOOK_READ_PER_RUN: saved looks read for why they work (G196)
    # Track C: reuse (zero-LLM) and fetch+summarize shared that one budget with
    # reuse spent first, so a night with 20 reuse candidates read no new page.
    # This many of the cap are reserved for fetches while any wait (the in-cycle
    # pass reserves the same for summaries); unset = half the cap, rounded up.
    link_enrich_fetch_min_per_cycle: int | None = None   # CICADA_LINK_ENRICH_FETCH_MIN_PER_CYCLE
    # A failed/blocked page fetch is recorded on the page (`fetch_status`,
    # `fetch_attempted_at`) and not retried before this many days — so a
    # dead link costs one fetch a month, not one a night. A page its site
    # refused is never asked for again, nor is the rest of a site that
    # refuses (`link_enrichment.SiteRecord`, the ToS rail).
    link_enrich_fetch_retry_days: int = 30     # CICADA_LINK_ENRICH_FETCH_RETRY_DAYS
    # G102 recon: links per Stage-1 extraction call (8 x ~400 tokens of
    # title+description under the ~1.1k-token prompt stays a small call),
    # and links related per run.
    link_recon_batch_size: int = 8             # CICADA_LINK_RECON_BATCH_SIZE
    link_recon_max_per_cycle: int = 40         # CICADA_LINK_RECON_MAX_PER_CYCLE

    # Hub tier (small-LLM traversal)
    hub_tag_min_members: int = 5     # min entities sharing a tag to spawn a topic hub
    hub_tag_max_hubs: int = 30       # cap on tag-cluster hubs
    hub_member_cap: int = 150        # max members listed per hub file

    # G53 — live state dictionary (`<bank>/_state.md`): how many of each
    # list the cursor carries. Small on purpose: the file is a pointer into
    # the graph (ids + one-liners), never a copy of it, and is capped at
    # `state_dictionary.MAX_BYTES` regardless of these.
    state_projects: int = 7           # CICADA_STATE_PROJECTS
    state_people: int = 7             # CICADA_STATE_PEOPLE
    state_preferences: int = 5        # CICADA_STATE_PREFERENCES
    state_conversations: int = 5      # CICADA_STATE_CONVERSATIONS
    state_standing: int = 5           # CICADA_STATE_STANDING
    state_focus: int = 5              # CICADA_STATE_FOCUS
    # G53 — the owner's own entity id (e.g. `bob-example`), so `_state.md` can
    # point an agent at "the person's page" without a name in code (the
    # portability rail: no owner name anywhere). Empty = unset; the builder
    # additionally requires `entities/<id>.md` to exist before it writes
    # `owner_id`. Distinct from the claim layer's `observer=` seam in
    # `agentic_write` — that names who asserted a claim, not whose bank it is.
    observer_owner: str = ""          # CICADA_OBSERVER_OWNER

    # Telegram capture connector (Wave B ingestion) — a message forwarded/sent
    # to the user's own bot, POSTed by Telegram to `POST /capture/telegram`,
    # becomes a staged episode or media item (see
    # `api/services/telegram_capture.py`). Empty (the default) keeps the
    # connector fully inert: the endpoint 503s and no webhook traffic is
    # accepted, so an unconfigured install gets zero added surface area. Set
    # CICADA_TELEGRAM_BOT_TOKEN to the token from @BotFather to activate.
    telegram_bot_token: str = ""  # CICADA_TELEGRAM_BOT_TOKEN

    # G105 R7 — the one switch on hook-driven capture. True keeps the person's
    # turns AND the agent's final reply per turn; false keeps only the
    # person's turns (the owner's stated fallback if the assistant half
    # proves noisy). Read by POST /capture/transcript, so flipping it needs
    # no hook re-registration.
    capture_assistant_replies: bool = True  # CICADA_CAPTURE_ASSISTANT_REPLIES

    # The developer checkout's `api/.env`, as an absolute path found from this package's folder — never a `.env` in the
    # working directory, which for an MCP server or a hook is an agent's project folder. None in a release
    # (`api/settings_file.py`). The environment always wins over the file.
    model_config = {"env_prefix": "CICADA_", "env_file": settings_file.path(), "extra": "ignore"}

    @property
    def telegram_enabled(self) -> bool:
        """Whether the Telegram capture connector is configured (token present)."""
        return bool((self.telegram_bot_token or "").strip())

    @property
    def effective_consolidation_model(self) -> str:
        """The model id the sleep/consolidation path should use.

        Returns ``consolidation_model`` when set, else ``litellm_model``. Empty
        default => identical to today's behavior (everything on litellm_model).
        """
        return (self.consolidation_model or "").strip() or self.litellm_model

    @property
    def resolved_embedding_mode(self) -> str:
        """Effective embedding mode after auto-degrade.

        If a key-backed mode (``openai`` / ``openrouter``) is requested but its
        API key is unset/empty in the environment, fall back to ``"local"`` so a
        key-less install still produces a usable (offline) index instead of
        silently going stale. Any explicit ``"local"`` is returned unchanged.
        """
        mode = (self.embedding_mode or "openai").strip().lower()
        key_env = _EMBEDDING_MODE_KEYS.get(mode)
        if key_env and not (os.environ.get(key_env) or "").strip():
            from api.services.connections import secrets

            # G281: a key that is kept but can't be opened tonight is not "no key": another model would rebuild the index.
            return mode if secrets.sealed_away(key_env) else "local"
        return mode

    @property
    def resolved_embedding_model(self) -> str:
        """Embedding model name matching the resolved mode."""
        mode = self.resolved_embedding_mode
        if mode == "openai":
            return self.embedding_model
        if mode == "openrouter":
            return self.embedding_model_openrouter
        if "embedding_model_local" not in self.model_fields_set:
            # G182 — a release app bundles a small ONNX model (no torch) and a fresh
            # bank is built with it; EmbeddingGemma 2 on the Neural Engine outranks it
            # once downloaded on a Mac that runs it (owner 2026-10-09). A checkout with
            # neither keeps the default below. An explicit CICADA_EMBEDDING_MODEL_LOCAL
            # always wins.
            from api.services import onnx_embedder

            bundled = onnx_embedder.default_model()
            if bundled is not None:
                return bundled.id
        return self.embedding_model_local

    def warn_if_degraded(self) -> None:
        """Log a one-line warning when a key-backed mode silently degraded to local."""
        configured = (self.embedding_mode or "openai").strip().lower()
        if (
            configured in _EMBEDDING_MODE_KEYS
            and self.resolved_embedding_mode == "local"
        ):
            key_env = _EMBEDDING_MODE_KEYS[configured]
            logger.warning(
                f"CICADA_EMBEDDING_MODE={configured} but {key_env} is unset/empty, "
                "falling back to local sentence-transformers embeddings. Set "
                f"{key_env} to use {configured}, or set CICADA_EMBEDDING_MODE=local "
                "to silence this warning."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def disable_dotenv() -> None:
    """G180: build every later ``Settings`` from the environment alone. The ``cicada`` command
    runs in an agent's project folder, and ``env_file: ".env"`` is relative to the cwd, so that
    project's own ``.env`` (or one in ``CICADA_HOME``) would otherwise steer the memory root and
    the engine. The command publishes its one resolved root into the environment first
    (``api/cli.py``'s bootstrap), then calls this."""
    Settings.model_config["env_file"] = None
    settings_file.disable()
    get_settings.cache_clear()

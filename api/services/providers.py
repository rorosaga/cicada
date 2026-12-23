"""Provider factory — one seam for resolving LLM + embedding backends.

Cicada talks to LLMs through **litellm**, which already routes by the model-id
prefix (``openrouter/<id>``, ``openai/...``, ``anthropic/...``, ``gemini/...``)
reading the matching ``*_API_KEY`` from the environment. So "add a provider"
mostly means "point a model id at it" — OpenRouter needs **zero** special
casing on the LLM side beyond optional attribution headers.

This module is the *preferred* seam going forward (the model-comparison harness
uses it, and services may opt in later), but it is **additive**: the existing
services still call ``litellm.[a]completion`` inline on ``settings.litellm_model``
and the index still records ``{model, dim}`` exactly as before, so the default
path — and the unit-test suite — is byte-identical.

Everything here is hermetically testable: ``resolve_llm_fn`` takes an injectable
``completion`` and ``resolve_embed_fn`` takes injectable transports/factories, so
**no unit test touches the network**.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import inspect
import os
import threading
import time
from typing import Any, Callable

import numpy as np
from loguru import logger

from api.config import Settings
from api.services import engine_errors, pricing, sleep_spend, telemetry, training_record

# ``embed_fn(texts, *, is_query=False) -> np.ndarray`` (float32, 2-D). The same
# contract the sqlite-vec index has always expected.
EmbedFn = Callable[..., np.ndarray]
LlmFn = Callable[..., Any]

OPENROUTER_EMBEDDINGS_URL = "https://openrouter.ai/api/v1/embeddings"
_EMBED_BATCH = 100

# Memoised (embed_fn, model_id) per recorded model id — the query-time path
# (``resolve_embed_fn_for_model`` with no injected factories) used to
# construct a fresh SentenceTransformer (a multi-second model load, not
# inference) on every call. Loaded once per process and reused.
_EMBED_CACHE: dict[str, tuple[EmbedFn, str]] = {}
_EMBED_LOCK = threading.Lock()
# Per-model in-flight build guard: while one thread is constructing the model
# for a given id, any other caller waits on its Event instead of racing it
# into building (and paying for) a second SentenceTransformer load.
_EMBED_INFLIGHT: dict[str, threading.Event] = {}


def _default_sentence_transformer_factory():
    """sentence-transformers, imported only when a model is actually built with it:
    a release app has no torch (G182), and a bank on the bundled ONNX model must
    never need the import."""
    def factory(*args, **kwargs):
        from api.services import coreml_embedder

        return coreml_embedder.import_sentence_transformer()(*args, **kwargs)

    return factory


# Sentence-transformers document embeds (index-oom-1207). A full build sent a bank's pages in one ``encode``: its
# batches of 32 texts at the model's whole window (2,048 tokens for EmbeddingGemma 300m) took 8-22 GB of MPS
# memory, and a 9-million-character page went whole through the tokenizer although the model reads its first
# 2,048 tokens. The model now runs on the CPU (:func:`_load_st`) and these bound one call's working set.
#: A batch holds at most this many token² (attention memory grows with the batch times its length squared): one
#: text at a 2,048-token window, sixteen at 512, the usual 32 below 362.
ST_BATCH_AREA = 2048 * 2048
ST_MAX_BATCH = 32
#: Texts between two releases of the GPU allocator's cache.
ST_RELEASE_EVERY = 256
#: A text longer than this many characters per window token is cut before tokenizing, once its cut tokenizes to
#: more than the window (so the model reads the same tokens).
ST_CLIP_CHARS_PER_TOKEN = 8
_ST_CLIP_MARGIN = 16


def _load_st(factory, source: str):
    """A sentence-transformers model on the CPU (index-oom-1207). On Apple's GPU (MPS) memory grew with every new
    batch shape and emptying the allocator's cache gave none of it back: a full build passed 22 GB of footprint, a
    1,000-page embed 8.9 GB, and a backend that embeds a few hundred pages each Sleep batch kept growing until MPS
    ran out. The CPU holds one bounded working set (measured 3.5 GB peak on the longest pages) for about 1.6x the
    time on long pages; the vectors are the same. A factory that takes no ``device`` (a test's) gets the name."""
    try:
        return factory(source, device="cpu")
    except TypeError:
        return factory(source)


def _st_window(st_model) -> int:
    try:
        return int(getattr(st_model, "max_seq_length", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _st_clip(text: str, tokenizer, window: int) -> str:
    """``text`` cut to a prefix that still holds more than ``window`` tokens: the model truncates to its window, so
    it reads the same tokens, and the tokenizer never walks megabytes it then throws away."""
    if not window or tokenizer is None or len(text) <= window * ST_CLIP_CHARS_PER_TOKEN:
        return text
    cut = window * ST_CLIP_CHARS_PER_TOKEN
    while cut < len(text):
        ids = tokenizer(text[:cut], add_special_tokens=False, verbose=False)["input_ids"]
        if len(ids) > window + _ST_CLIP_MARGIN:
            return text[:cut]
        cut *= 4
    return text


def _st_lengths(texts: list[str], tokenizer, window: int) -> list[int]:
    """Each text's token count as the model will see it (at most ``window``); a character estimate without a
    tokenizer."""
    if tokenizer is not None:
        try:
            kwargs = {"truncation": True, "max_length": window} if window else {}
            return [len(ids) for ids in tokenizer(texts, add_special_tokens=True, **kwargs)["input_ids"]]
        except Exception:  # noqa: BLE001 — a tokenizer that can't count: the estimate below
            pass
    est = [len(t) // 4 + 2 for t in texts]
    return [min(n, window) for n in est] if window else est


def _st_release(st_model) -> None:
    """Give the GPU allocator's cached blocks back to the system (MPS keeps freed memory until told)."""
    kind = getattr(getattr(st_model, "device", None), "type", None)
    if kind not in ("mps", "cuda"):
        return
    try:
        import torch

        (torch.mps if kind == "mps" else torch.cuda).empty_cache()
    except Exception:  # noqa: BLE001 — releasing is best effort
        pass


def _st_documents(st_model, texts: list[str]) -> np.ndarray:
    """Documents through sentence-transformers with a bounded working set: giant texts clipped to what the model
    reads, longest first in batches of at most :data:`ST_BATCH_AREA` token², the GPU cache released every
    :data:`ST_RELEASE_EVERY` texts and at the end. Same model, same vectors, in the caller's order."""
    if not texts:
        return np.asarray(st_model.encode_document(texts), dtype=np.float32)
    window = _st_window(st_model)
    tokenizer = getattr(st_model, "tokenizer", None)
    if not callable(tokenizer):
        tokenizer = None
    clipped = [_st_clip(t, tokenizer, window) for t in texts]
    lengths = _st_lengths(clipped, tokenizer, window)
    order = sorted(range(len(texts)), key=lambda i: -lengths[i])
    out: list[np.ndarray | None] = [None] * len(texts)
    done = since_release = 0
    try:
        while done < len(order):
            longest = max(1, lengths[order[done]])
            size = max(1, min(ST_MAX_BATCH, ST_BATCH_AREA // (longest * longest)))
            batch = order[done : done + size]
            vectors = np.asarray(st_model.encode_document([clipped[i] for i in batch]), dtype=np.float32)
            if vectors.ndim != 2 or vectors.shape[0] != len(batch):
                raise ValueError(f"encode_document returned shape {vectors.shape} for {len(batch)} texts")
            for i, vector in zip(batch, vectors):
                out[i] = vector
            done += len(batch)
            since_release += len(batch)
            if since_release >= ST_RELEASE_EVERY:
                _st_release(st_model)
                since_release = 0
    finally:
        _st_release(st_model)
    return np.stack(out)


def clear_embed_cache() -> None:
    with _EMBED_LOCK:
        _EMBED_CACHE.clear()
        _EMBED_INFLIGHT.clear()


def warm_local_embed_fn(model_id: str | None) -> EmbedFn | None:
    """The query embedder for ``model_id`` only when it runs ON THIS MAC and is
    ALREADY loaded in this process; ``None`` otherwise. Never a build.

    G149 R-H4: the recall hook may re-order pages with the stored vectors, but
    it fires on every prompt. It must never pay a multi-second model load inside
    a 300 ms budget (``cached_embed_fn_for_model`` builds on a miss), and it
    must never send the person's words to a hosted embedding API (OpenAI,
    OpenRouter). The palette's opt-in hybrid search has that data flow; an
    automatic per-prompt hook must not."""
    mid = (model_id or "").strip()
    if not mid or mid == "unknown" or _model_is_openai(mid) or _model_is_openrouter(mid):
        return None
    with _EMBED_LOCK:
        hit = _EMBED_CACHE.get(mid)
    if not hit:
        return None
    # A Core ML model loads per function: here it never loads one inside the hook's budget (it answers "not
    # yet" at once and the lexical order stands).
    loaded_only = getattr(hit[0], "loaded_only", None)
    return loaded_only() if callable(loaded_only) else hit[0]


def cached_embed_fn_for_model(model_id: str, settings: Settings | None = None) -> tuple[EmbedFn, str]:
    """Memoised :func:`resolve_embed_fn_for_model` — the model is loaded once per process.

    Concurrent misses for the same ``model_id`` (e.g. the lifespan warm-up
    thread racing the first live query) don't each build their own model:
    the first caller becomes the builder, every other caller waits on that
    build's :class:`threading.Event` and then re-checks the cache.
    """
    mid = (model_id or "").strip()
    while True:
        with _EMBED_LOCK:
            hit = _EMBED_CACHE.get(mid)
            if hit is not None:
                return hit
            event = _EMBED_INFLIGHT.get(mid)
            if event is None:
                event = threading.Event()
                _EMBED_INFLIGHT[mid] = event
                own_build = True
            else:
                own_build = False

        if not own_build:
            event.wait()
            continue  # loop back around: check the cache the builder filled

        try:
            built = resolve_embed_fn_for_model(
                mid, settings, sentence_transformer_factory=_default_sentence_transformer_factory(), _skip_cache=True
            )
            with _EMBED_LOCK:
                _EMBED_CACHE[mid] = built
            return built
        finally:
            with _EMBED_LOCK:
                _EMBED_INFLIGHT.pop(mid, None)
            event.set()


def warm_query_embedder(memory_path) -> None:
    """Preload the query embedder recorded in the bank's index (background, best effort)."""
    try:
        from api.services.vector_index import SqliteVecIndexer

        idx = SqliteVecIndexer(memory_path)
        # Every model a table was built with — after a partial switch, two (audit 2026-10-05 P2-4).
        for recorded in dict.fromkeys(idx.kind_model(k) for k in ("entities", "claims", "episodes", "pending")):
            if recorded and recorded != "unknown":
                embed_fn, _mid = cached_embed_fn_for_model(recorded)
                warm = getattr(embed_fn, "warm", None)
                if callable(warm):
                    # A Core ML model loads per function; the backend loads all seven (≈ 5 s in the background,
                    # ≈ 13 MB more than the query ones): its recall hook embeds prompts of any length and never
                    # loads one inside its budget, and its builds need them anyway.
                    warm()
                logger.info(f"Warmed query embedder: {recorded}")
    except Exception as exc:  # never fatal
        logger.warning(f"embedder warm-up skipped: {exc}")


# --------------------------------------------------------------------------- #
# LLM factory
# --------------------------------------------------------------------------- #


def _openrouter_headers(settings: Settings) -> dict[str, str] | None:
    """Optional OpenRouter attribution headers, or ``None`` when unconfigured."""
    headers: dict[str, str] = {}
    referer = (settings.openrouter_referer or "").strip()
    title = (settings.openrouter_title or "").strip()
    if referer:
        headers["HTTP-Referer"] = referer
    if title:
        headers["X-OpenRouter-Title"] = title
    return headers or None


#: Wall-clock default for an agent call when the caller passes no ``timeout``.
#: Matches ``entity_extractor.EXTRACTION_TIMEOUT_S`` — the only guard Stage 1 has.
AGENT_DEFAULT_TIMEOUT_S = 300.0

# One process-wide cap on concurrent `claude -p` subprocesses. Stage 1 fans out
# at MAX_CONCURRENCY (10) and Stage 2 is sequential, so without this the rung
# would put 10 CLI processes on the machine at once and walk straight into the
# plan's own rate limit.
#
# Devin PR #25 round 1, finding 2: fix round 1 gave the sync and async
# branches TWO INDEPENDENT pools — a ``threading.BoundedSemaphore`` for sync,
# a per-loop ``asyncio.Semaphore`` for async — so a Sleep cycle (async) and a
# concurrent synchronous Ask could each hold a full ``agent_max_concurrency``
# worth of permits AT THE SAME TIME, doubling the one machine-wide limit this
# cap exists to enforce (ten `claude` processes are ten Node runtimes). Both
# call styles now acquire the SAME ``threading.BoundedSemaphore`` — the one
# real capacity limiter, keyed by the requested limit (fix round 1, L2) so a
# caller passing a different ``agent_max_concurrency`` gets its own
# persistent semaphore instead of replacing the shared one out from under a
# caller that already holds a permit on it.
#
# The async branch still never blocks the event loop: the acquire, the call,
# and the release all happen inside ONE ``asyncio.to_thread`` dispatch, so a
# waiting async caller parks a worker thread, never the loop itself. And
# because nothing asyncio-native is created here at all, the "cannot bind to
# a dead loop" property the old per-loop ``asyncio.Semaphore`` existed to
# protect is preserved for free — a ``threading.BoundedSemaphore`` was never
# loop-bound to begin with.
_AGENT_SEM_LOCK = threading.Lock()
_AGENT_SEMS: dict[int, threading.BoundedSemaphore] = {}


def _agent_semaphore(limit: int) -> threading.BoundedSemaphore:
    limit = max(1, int(limit or 1))
    with _AGENT_SEM_LOCK:
        sem = _AGENT_SEMS.get(limit)
        if sem is None:
            sem = threading.BoundedSemaphore(limit)
            _AGENT_SEMS[limit] = sem
        return sem


def _reasoning_off(extra_body) -> bool:
    """The caller's "no reasoning" intent (Stage 1, Stage 2's judge). The
    Claude CLI expresses it as `--effort` (R-E11); it used to be dropped."""
    reasoning = extra_body.get("reasoning") if isinstance(extra_body, dict) else None
    return isinstance(reasoning, dict) and reasoning.get("enabled") is False


_EFFORT_WORDS = frozenset({"low", "medium", "high"})


def _reasoning_effort(extra_body) -> str | None:
    """A level the caller named (``{"reasoning": {"effort": "medium"}}``, OpenRouter's own shape, so a key's call
    carries it as is): the plan's ``--effort`` and a provider SDK's effort. Only ``low``/``medium``/``high``; anything
    else is ignored. G257: Ask's loop steps ask for ``medium``, the level the retrieval bench measured."""
    reasoning = extra_body.get("reasoning") if isinstance(extra_body, dict) else None
    level = reasoning.get("effort") if isinstance(reasoning, dict) else None
    return level if isinstance(level, str) and level in _EFFORT_WORDS else None


def _claude_refs(envelope: dict, stream) -> dict:
    """R1 gap G: one spawn can be several upstream requests (Hermes' finding),
    so `num_turns` makes that visible; `api_key_source` is the CLI's own enum
    for which credential answered. Enums and counts only (telemetry rail)."""
    refs: dict = {}
    turns = envelope.get("num_turns")
    if isinstance(turns, int) and not isinstance(turns, bool):
        refs["num_turns"] = turns
    source = getattr(stream, "api_key_source", None)
    if source:
        refs["api_key_source"] = source
    return refs


def _throttle_refs(stream) -> dict:
    """The last rate-limit signal as enums: window, state, a coarse bucket,
    overage. Never a number finer than the bucket, never text."""
    signals = list(getattr(stream, "rate_limits", None) or [])
    if not signals:
        return {}
    last = signals[-1]
    refs = {"rate_limit_type": last.limit_type or "unknown", "status": last.status,
            "overage": bool(last.using_overage)}
    if last.utilization is not None:
        u = last.utilization
        refs["utilization_bucket"] = "<50" if u < 0.5 else "50-80" if u < 0.8 else "80-95" if u < 0.95 else ">95"
    return refs


def _is_real_litellm(completion) -> bool:
    """``completion`` is litellm's own entry point, not a caller's or a test's stand-in. By its defining module: a
    test that patches ``litellm.acompletion`` hands in its fake, which is defined elsewhere."""
    return str(getattr(completion, "__module__", "") or "").startswith("litellm")


def _held_back(call: LlmFn, settings, is_async: bool) -> LlmFn:
    """G235, ruling 60: the one door to every engine (`sensitive_hold`). Every callable :func:`resolve_llm_fn` returns is
    this one, so no caller can reach a model without it. Off the event loop on an awaited call: its first look at a bank
    reads the bank."""
    from api.services import sensitive_hold

    def _bank():
        return getattr(settings, "memory_path", None)

    def held(*, messages, **kw):
        if not is_async:
            return call(messages=sensitive_hold.hold_back(messages, _bank()), **kw)

        async def _sent():
            safe = await asyncio.to_thread(sensitive_hold.hold_back, messages, _bank())
            result = call(messages=safe, **kw)
            return (await result) if inspect.isawaitable(result) else result

        return _sent()

    return held


def _held_texts(embed, settings, memory_path=None):
    """The same door for a hosted embedding model. A model on this Mac sends nothing anywhere and is not wrapped."""
    from api.services import sensitive_hold

    def held(texts, *, is_query: bool = False):
        bank = memory_path if memory_path is not None else getattr(settings, "memory_path", None)
        return embed(sensitive_hold.hold_texts(texts, bank), is_query=is_query)

    return held


def resolve_llm_fn(
    settings: Settings,
    *,
    model: str | None = None,
    completion: LlmFn | None = None,
    stage: str | None = None,
    sink: Callable[[telemetry.UsageEvent], None] | None = None,
    bank: str | None = None,
    is_async: bool | None = None,
    runner: Callable[..., Any] | None = None,
    scope: str | None = None,
    shape: str | None = None,
) -> LlmFn:
    """Resolve a model spec -> a callable bound to that model.

    Args:
        settings: source of the default model (``litellm_model``) and the
            optional OpenRouter attribution config.
        model: explicit model id; defaults to ``settings.litellm_model``. A model the person chose for the role
            ``stage`` plays (``engine_roles.model_for``) wins over it. Pass
            ``settings.effective_consolidation_model`` to target the
            consolidation override, or any ``openrouter/<id>`` to route through
            OpenRouter (litellm handles the routing from the prefix).
        completion: the underlying completion callable; defaults to
            ``litellm.completion``. Injected as a fake in tests so no network
            is touched.
        stage: label recorded on every emitted ``UsageEvent`` (e.g. ``"ask"``,
            ``"extraction"``); defaults to ``"unknown"`` when not supplied. It also picks the model tier and what the
            call is metered against, and nothing else: it never makes an engine force an answer shape.
        shape: the answer shape the caller parses, when a plan engine can be told it (``engine_schemas.SHAPES``:
            ``"pair"``, ``"extraction"``, ``"quick_read"``). ``None`` (the default): the engine is only told to answer
            JSON. A shape the caller does not state is never forced on it (2026-11-24: the same-name judge shared the
            pair judge's label and was forced into the pair judge's answer on a plan).
        sink: ``Callable[[UsageEvent], None]`` receiving one event per call;
            defaults to ``telemetry.record`` (the on-disk ledger).
        bank: label recorded on the event; defaults to
            ``telemetry.bank_name(settings)``.
        is_async: force the AGENT rung's returned callable to be awaitable
            (``True``) or blocking (``False``). Outside ``llm_mode="agent"``
            (or ``"codex"``)
            this is a no-op (fix round 1, L4) — the byok/local ``_call``
            always branches on ``inspect.isawaitable(completion(...))`` at
            call time, exactly as before this parameter existed. Defaults to
            ``inspect.iscoroutinefunction(completion)``: verified sound
            (``litellm.acompletion`` is a coroutine function,
            ``litellm.completion`` is not), but in ``llm_mode="agent"`` (or
            ``"codex"``) the
            injected ``completion`` is never called, so the override exists
            for callers that pass neither.
        runner: injected subprocess runner for ``llm_mode="agent"`` or ``"codex"``
            (``runner(argv, *, stdin, timeout, cwd) -> CliResult``). Tests
            always pass one; production leaves it ``None`` and gets
            ``connections.base.run_cli_sync``.
        scope: the ``agent_engine`` throttle-breaker bucket this call's
            AGENT-rung requests check/trip — only meaningful when
            ``llm_mode == "agent"`` or ``"codex"`` (one breaker for both plans,
            R-E19). Defaults to ``agent_engine.current_scope()``
            (a Sleep cycle wraps its whole run in ``agent_engine.use_scope(...)``,
            so every stage's ``resolve_llm_fn`` call inherits that cycle's
            scope with no explicit passing needed); pass an explicit value to
            isolate a one-off caller (Ask, dedup-sweep, source-rewrite) from
            the shared default bucket instead.

    Returns:
        ``fn(messages, *, response_format=None, **kw)`` forwarding to
        ``completion`` with ``model=`` bound and — only for ``openrouter/`` models
        with attribution configured — ``extra_headers`` attached. When
        ``settings.llm_mode == "local"`` (or the resolved model already starts
        with ``ollama/``), the model is bound to ``ollama/<settings.ollama_model>``
        (litellm's Ollama routing prefix) and ``api_base`` is set to
        ``settings.ollama_base_url`` — no API key required. This leaves the
        byok/openrouter path byte-identical when ``llm_mode != "local"``.
        When ``settings.llm_mode == "agent"``, the call is routed through
        ``agent_engine.complete`` (a ``claude -p`` subprocess on the user's own
        subscription) instead — see the module docstring for the seam contract.
        When it is ``"codex"``, the call is one ``codex exec`` in Cicada's own
        Codex home on the person's ChatGPT plan (``codex_engine``, R-E2),
        behind the same semaphore, breaker, telemetry and models ledger.

        Every call is timed and reported as one ``UsageEvent`` to ``sink``
        (default: the telemetry ledger) tagged with ``stage`` — the single
        interception point for the consumption dashboard.
    """
    from api.services import engine_schemas

    shape = engine_schemas.check_shape(shape)   # a typo at a call site fails here, never as a silent "no schema"
    no_engine_reason = str(getattr(settings, "no_engine_reason", "") or "").strip()
    if not no_engine_reason and str(getattr(settings, "llm_mode", "") or "").strip().lower() == "auto":
        # An UNRESOLVED Auto (a caller that never asked ``engine_select.resolve_settings``) used to read as byok here
        # and bill the configured API model nobody chose (review of #360): it refuses instead, saying how to fix it.
        from api.services import engine_select

        no_engine_reason = engine_select.UNRESOLVED_AUTO
    if no_engine_reason:
        # Ruling 2026-10-19: a resolved Auto that found no plan and no local model never falls to a metered key by
        # itself — every call refuses, before anything is sent anywhere, with the sentence saying why.
        from api.services.engine_errors import EngineUnavailable

        def _refuse_sync(*_a, **_kw):
            raise EngineUnavailable(no_engine_reason)

        async def _refuse_async(*_a, **_kw):
            raise EngineUnavailable(no_engine_reason)

        wants_async = is_async if is_async is not None else (
            completion is not None and inspect.iscoroutinefunction(completion))
        return _refuse_async if wants_async else _refuse_sync

    # "auto" is resolved ONCE per Sleep cycle by ``engine_select`` (it has to
    # probe the connections registry, which is async and shells out). An
    # unresolved "auto" reaching this synchronous seam degrades to byok rather
    # than blocking a request thread on a subprocess probe.
    mode = (settings.llm_mode or "byok").strip().lower()
    # Ruling 85: the model the person chose for the role this stage plays wins over the call site's own pick, on every
    # engine family, here and nowhere else. "" (no choice, or a stage no choice routes) leaves every pick as it was. A
    # local engine binds one model for every stage, so it has no roles.
    from api.services import engine_roles

    role_model = "" if mode == "local" else engine_roles.model_for(settings, stage)
    resolved_model = (role_model or model or settings.litellm_model).strip()
    # R-E2: both plan engines are CLI rungs behind one seam — the Claude plan
    # (`claude -p`) and the ChatGPT plan (`codex exec`).
    # G49/G50: the person's own signed-in Cursor, OpenCode and Grok CLIs ride the same seam (`cli_engines`).
    from api.services.engine_select import CLI_MODES

    is_cli = mode in CLI_MODES
    if completion is None and not is_cli:
        # Fix round 1, N2: never imported on the agent rung — a multi-second
        # import for a callable that branch is built specifically to avoid
        # calling. `iscoroutinefunction(None)` below is False, same as
        # `iscoroutinefunction(litellm.completion)` would have been, so
        # leaving `completion` unset here changes no inferred behavior.
        from api.services.price_supplement import load_litellm
        litellm = load_litellm()

        completion = litellm.completion
    if sink is None:
        sink = telemetry.record
    bank_label = bank or telemetry.bank_name(settings)

    if is_async is None:
        is_async = inspect.iscoroutinefunction(completion)

    is_local = (not is_cli) and (mode == "local" or resolved_model.startswith("ollama/"))
    if is_local and not resolved_model.startswith("ollama/"):
        resolved_model = f"ollama/{settings.ollama_model}"

    is_openrouter = resolved_model.startswith("openrouter/")
    headers = _openrouter_headers(settings) if is_openrouter else None

    # G237, ruling 63: a key whose provider has its own SDK row is served by it, behind the same seam as a plan (the
    # semaphore, the breaker, the drain's retry, the ledger). An injected fake is a test's answer and stays one.
    direct = None
    if not is_cli and not is_local and _is_real_litellm(completion):
        from api.services import direct_engines

        direct = direct_engines.for_model(resolved_model)

    if is_cli or direct is not None:
        from api.services import agent_engine

    if is_cli:

        # A plan call is not money and does not belong to the disconnected
        # BYOK API-key card. `connection` must EQUAL the adapter id —
        # consumption_stats.per_connection joins strictly on it.
        if mode == "agent":
            engine_label, connection, billing = "claude-cli", "claude-plan", "subscription"
            # `litellm_model` ids mean nothing to `claude --model`; the rung has
            # its own model pair (settings.agent_model / agent_disambiguation_model).
            argv_model = role_model or agent_engine.model_for_stage(settings, stage)
        elif mode == "codex":
            from api.services import codex_engine

            # R-E2: the ChatGPT plan's own card and model pair. "" = no `-m`
            # (the plan's default, R-E17).
            engine_label, connection, billing = "codex-cli", "chatgpt-plan", "subscription"
            argv_model = role_model or codex_engine.model_for_stage(settings, stage)
        else:
            from api.services import cli_engines, engine_select

            engine_label = engine_select.ENGINE_LABELS[mode]
            connection, billing = engine_select.PLAN_ENGINES[engine_label]
            argv_model = role_model or cli_engines.model_for_stage(settings, stage)
    else:
        engine_label = direct.label if direct is not None else "litellm"
        connection, billing = telemetry.connection_for_model(resolved_model)
        argv_model = resolved_model

    def agent_engine_cycle_id() -> str | None:
        from api.services import agent_engine

        return agent_engine.cycle_id_from_scope(scope or agent_engine.current_scope())

    def _batched() -> bool:
        """A Sleep call on a key, when the person chose batches (``anthropic_batch``). It waits on a batch, not on a
        process of this machine, so it takes no permit of ``agent_max_concurrency``: the stage's own gate bounds it."""
        return (direct is not None and bool(getattr(settings, "sleep_batch_api", False))
                and agent_engine_cycle_id() is not None)

    def _permit():
        if _batched():
            return contextlib.nullcontext()
        return _agent_semaphore(getattr(settings, "agent_max_concurrency", 3))

    def _with_cycle(refs: dict | None) -> dict:
        """Tag a call with the Sleep cycle whose scope it runs in (contextvar,
        so it survives `to_thread`/`gather`); calls outside a cycle stay untagged."""
        from api.services import agent_engine

        from api.services import sleep_drain

        out = dict(refs or {})
        cycle_id = agent_engine.cycle_id_from_scope(scope or agent_engine.current_scope())
        if cycle_id:
            out["cycle_id"] = cycle_id
            # A batch of a drain: the id that groups its calls (paused and discarded
            # batches included) into one run at read (`cycle_usage.usage_for_drain`).
            drain_id = sleep_drain.drain_id_for(cycle_id)
            if drain_id:
                out["drain_id"] = drain_id
        return out

    def _spend_line():
        """The limit this call answers to: a read or a paid step of a drain on a key with one, else ``None``."""
        from api.services import sleep_drain

        if billing != "usage":
            return None
        cycle_id = agent_engine_cycle_id()
        # The tail's question steps carry labels the batches' filing shares (never refused there): their scope is held instead.
        if stage not in sleep_spend.LINE_STAGES and not str(cycle_id or "").endswith(sleep_spend.QUESTIONS_SCOPE):
            return None
        return getattr(sleep_drain.drain_for(cycle_id), "spend", None)

    def _emit(resp, started: float, ok: bool, *, model_used: str | None = None,
              equiv_override: float | None = None, refs: dict | None = None,
              sent: dict | None = None, error: str | None = None) -> None:
        counted = False
        kept: dict = {}
        try:
            # One call that spawned, for a drain's "N calls made" (never decreases).
            from api.services import sleep_drain

            sleep_drain.note_call(agent_engine_cycle_id())
        except Exception:  # a counter must never break an LLM call
            pass
        try:
            usage = telemetry.usage_from_response(resp)   # a failure holds a response only when it was charged
            event_model = model_used or (argv_model if is_cli else resolved_model)
            if is_cli:
                # `costBasis: "list"` says the envelope's figure is metering,
                # not money charged — so it is an equivalent, never a spend.
                cost = None
                equiv = equiv_override
                # `codex exec` reports no metering, and estimating would
                # import litellm on the one rung built to avoid it (N2).
                if equiv is None and mode == "agent":
                    equiv = pricing.estimate_cost(
                        event_model, usage["input_tokens"], usage["output_tokens"],
                        usage["cache_read_tokens"], usage["cache_write_tokens"])
            else:
                cost = None if billing == "free" else usage["cost_usd"]
                if cost is not None:
                    _source = telemetry.cost_from_response(resp)[1]
                    if _source:
                        refs = {**(refs or {}), "cost_source": _source}
                equiv = cost if direct is not None else pricing.estimate_cost(
                    resolved_model, usage["input_tokens"], usage["output_tokens"],
                    usage["cache_read_tokens"], usage["cache_write_tokens"])
                if equiv is None:
                    equiv = cost
                if resp is not None and billing == "usage":   # ROR-102: a failure with no response was never charged
                    from api.services import sleep_drain

                    sleep_drain.note_spend(agent_engine_cycle_id(), cost if cost is not None else equiv)
                    counted = True
            kept = {"model": event_model, "tokens": {k: v for k, v in usage.items() if k.endswith("_tokens") and v is not None},
                    "cost_usd": cost, "equiv_cost_usd": equiv}
            sink(telemetry.UsageEvent(
                kind="llm_call", stage=stage or "unknown", connection=connection,
                engine=engine_label, model=event_model, bank=bank_label, billing=billing,
                input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"],
                cache_read_tokens=usage["cache_read_tokens"],
                cache_write_tokens=usage["cache_write_tokens"],
                thinking_tokens=usage["thinking_tokens"],
                cost_usd=cost, equiv_cost_usd=equiv,
                duration_ms=int((time.perf_counter() - started) * 1000), ok=ok,
                refs=_with_cycle(refs),
            ))
        except Exception as exc:  # a sink must never break an LLM call
            logger.warning(f"telemetry sink failed: {exc}")
            if not counted and resp is not None and billing == "usage":
                # A charged call whose cost cannot be read: the limit cannot hold on it, so it fails closed.
                from api.services import sleep_drain

                sleep_drain.note_spend(agent_engine_cycle_id(), None)
        if sent is not None:
            # G283: the words of the call, only on this computer and only with the person's switch on. Never raises.
            training_record.note(
                getattr(settings, "memory_path", None), sent=sent, resp=resp, error=error, stage=stage or "unknown",
                shape=shape, engine=engine_label, connection=connection, billing=billing,
                asked_model=argv_model or kept.get("model"), duration_ms=int((time.perf_counter() - started) * 1000),
                run=_with_cycle({}) or None,
                # Who wrote the answer is what the answer says, when it says: a gateway may send a call to another model.
                **{**kept, "model": getattr(resp, "model", None) or kept.get("model")})

    def _emit_throttle(reason, stream=None) -> None:
        """The first ``kind="throttle"`` event this codebase has ever written.

        ``telemetry.KINDS`` has listed it and ``consumption_stats:249`` has
        counted ``throttle_events`` since G51; nothing produced one. R-E12:
        the last rate-limit signal rides along as enums (``_throttle_refs``).
        """
        try:
            sink(telemetry.UsageEvent(
                kind="throttle", stage=stage or "unknown", connection=connection,
                engine=engine_label, model=argv_model, bank=bank_label, billing=billing,
                invocations=0, throttled=True, ok=False,
                refs={"detail": str(reason)[:300], **_throttle_refs(stream)},
            ))
        except Exception as sink_exc:
            logger.warning(f"telemetry sink failed: {sink_exc}")

    def _agent_invoke(messages, response_format, timeout: float, reasoning_off: bool = False,
                      web_search: bool = False, max_tokens: int | None = None):
        """One plan-CLI call (`claude -p` or `codex exec`), the response shim,
        and telemetry.

        Fix round 1, M1: the shim and cost extraction now sit INSIDE the
        guarded region, and the catch is widened from
        ``engine_errors.EngineError`` to ``Exception`` — a bare runner
        exception, or a ``response_shim``/``equiv_cost_from_envelope``
        failure, must still emit exactly one event rather than vanishing on
        the one path whose entire job is making failures visible.

        Callers own their own concurrency gate (the ONE shared
        ``threading.BoundedSemaphore``, round 2 finding 2) — this function
        never acquires it itself. The breaker check/trip is scoped (round 2
        finding 1): ``resolved_scope`` is captured ONCE so the check inside
        ``agent_engine.complete`` and the trip below always agree, even
        though ``agent_engine.current_scope()`` is re-readable at any point.

        R-E12 — ``EngineExhausted`` trips the breaker like a throttle (every
        remaining episode would otherwise spawn once and fail), and a stop
        the engine saw on a SUCCESSFUL call (``on_signals``) trips it after
        the answer is recorded. Both new trips apply only inside a workload
        scope: the ``_unscoped`` bucket is never reset (``use_scope`` purges
        only its own), so a trip there would outlive the window it measured,
        until the backend restarts. Final review H1: a plain throttle still
        trips in any scope, so every caller that resolves a plan through
        Settings → Sleep runs in its own purging scope — Sleep
        (``sleep:<id>``), each Ask call (``ask:<uuid>``) and each link
        backfill, tail or on-demand (``links:<uuid>``). What still lands in
        ``_unscoped`` reaches a plan only through an explicit
        ``CICADA_LLM_MODE`` (e.g. the dedup sweep) — the pre-R-E23 status quo.
        """
        resolved_scope = scope or agent_engine.current_scope()
        in_workload = resolved_scope != agent_engine.DEFAULT_SCOPE
        started = time.perf_counter()
        seen: dict = {}
        sent = {"messages": messages, "options": {
            "response_format": response_format, "timeout": timeout, "web_search": web_search, "max_tokens": max_tokens,
            "effort": reasoning_off if isinstance(reasoning_off, str) else "off" if reasoning_off else None}}
        try:
            if direct is not None:
                # Reasoning off is the plan's `--effort <agent_low_effort>`: one setting, one meaning on both paths.
                low = str(getattr(settings, "agent_low_effort", "low") or "").strip()
                resp = direct.complete(
                    messages=messages, model=argv_model, stage=stage, want_json=response_format is not None,
                    timeout=timeout, scope=resolved_scope,
                    effort=reasoning_off if isinstance(reasoning_off, str) else (low if reasoning_off and low else None),
                    max_tokens=max_tokens, web_search=web_search,
                    schema=engine_schemas.API_SCHEMA_BY_SHAPE.get(shape or "") if response_format is not None
                    else None, **({"batch": True} if _batched() else {}))
                used = resp["model"]
                equiv = None
                refs = {}
            elif mode == "agent":
                envelope = agent_engine.complete(
                    messages=messages, model=argv_model, stage=stage, shape=shape,
                    want_json=response_format is not None, timeout=timeout, runner=runner,
                    scope=resolved_scope,
                    policy=dataclasses.replace(
                        agent_engine.CallPolicy.from_settings(settings, reasoning_off=reasoning_off is True),
                        web_search=web_search,
                        **({"effort": reasoning_off} if isinstance(reasoning_off, str) else {})),
                    on_signals=lambda stream, stop: seen.update(stream=stream, stop=stop),
                )
                resp = agent_engine.response_shim(envelope, argv_model)
                if web_search:
                    # The searches the call made (the web lookup holds them to its pinned query).
                    resp["tool_uses"] = envelope.get("_tool_uses") or []
                    resp["tool_results"] = envelope.get("_tool_results") or []
                    resp["search_results"] = envelope.get("_search_results") or []
                    # Every model the call used, with its output tokens (the dry run's --trace-raw): the search's own
                    # side-call is one of them.
                    resp["model_usage"] = {str(k): int((v or {}).get("outputTokens") or 0)
                                           for k, v in (envelope.get("modelUsage") or {}).items()}
                used = resp["model"]
                equiv = agent_engine.equiv_cost_from_envelope(envelope)
                refs = _claude_refs(envelope, seen.get("stream"))
            elif mode in ("cursor", "opencode", "grok", "antigravity"):
                from api.services import cli_engines

                # G49/G50: one headless call on the person's own signed-in tool, through the same breaker scope,
                # semaphore and ledger. The model is the one the tool REPORTED serving, else the one asked for,
                # else nothing — never a guess.
                parsed = cli_engines.complete(
                    cli_engines.SPECS[mode], messages=messages, model=argv_model, stage=stage,
                    want_json=response_format is not None, timeout=timeout, runner=runner, scope=resolved_scope,
                )
                resp = cli_engines.response_shim(parsed, argv_model)
                used = parsed.model or argv_model or None
                equiv = None
                refs = {}
            else:
                from api.services import codex_engine

                # R-E2/R-E19: the ChatGPT plan through the same breaker scope,
                # semaphore and ledger. Effort is every stage's `low`
                # (R-E17), so `reasoning_off` has nothing further to lower.
                parsed = codex_engine.complete(
                    messages=messages, model=argv_model, stage=stage, shape=shape,
                    want_json=response_format is not None, timeout=timeout, runner=runner,
                    scope=resolved_scope, effort=codex_engine.effort_for(settings),
                )
                resp = codex_engine.response_shim(parsed, argv_model)
                # exec does not echo the served model: record the one asked
                # for, or nothing when the plan's default ran (R-E17).
                used = argv_model or None
                equiv = None
                # A count, never the warning text (telemetry is ids and enums).
                refs = {"warnings": len(parsed.warnings)} if parsed.warnings else {}
            agent_engine.record_model_used(used)
        except (engine_errors.EngineThrottled, engine_errors.EngineExhausted) as exc:
            _note_plan_signals(mode, resolved_scope, seen)
            # R-E12: a throttle trips in any scope (unchanged). An exhaustion
            # trips only inside a workload scope. Trip BEFORE emitting so a
            # concurrent caller cannot also trip.
            trips = isinstance(exc, engine_errors.EngineThrottled) or in_workload
            newly_tripped = agent_engine.trip_breaker(
                str(exc), scope=resolved_scope, resets_at=getattr(exc, "resets_at", None),
                kind=agent_engine.limit_kind_of(exc)) if trips else False
            # Fix round 1, L1: a fail-fast call (the breaker was ALREADY
            # tripped before this call — `agent_engine.complete` tags it
            # `.spawned = False`) never touched the runner, so it is not a
            # real call attempt and must not become a phantom `llm_call`
            # row — 11 of them per throttled 12-episode cycle would read as
            # 11 real failures on the consumption dashboard. A call that
            # genuinely spawned and discovered the throttle in its own
            # response (``spawned`` unset, defaults True) still gets
            # recorded, same as any other failed call.
            if getattr(exc, "spawned", True):
                _emit(getattr(exc, "paid", None), started, ok=False, sent=sent, error=type(exc).__name__)
            if newly_tripped:
                _emit_throttle(str(exc), seen.get("stream"))
            raise
        except Exception as exc:
            _note_plan_signals(mode, resolved_scope, seen)
            _emit(getattr(exc, "paid", None), started, ok=False, sent=sent, error=type(exc).__name__)
            raise
        _emit(resp, started, ok=True, model_used=used, equiv_override=equiv, refs=refs, sent=sent)
        _note_plan_signals(mode, resolved_scope, seen)
        stop = seen.get("stop")
        if (stop is not None and in_workload
                and agent_engine.trip_breaker(stop.sentence, scope=resolved_scope, resets_at=stop.resets_at,
                                              kind=agent_engine.limit_kind_of(None, stop.limit_type))):
            _emit_throttle(stop.sentence, seen.get("stream"))
        return resp

    def _note_plan_signals(mode_: str, scope_: str, seen_: dict) -> None:
        # A cycle that ends on a rate limit is the one whose final window matters most.
        if mode_ == "agent" and seen_.get("stream") is not None:
            from api.services import cycle_usage

            cid = agent_engine.cycle_id_from_scope(scope_)
            cycle_usage.note_signals(cid, seen_["stream"].rate_limits)
            # The reserve line (Sleep page v5): this drain's guard sees every window the call reported.
            from api.services import sleep_drain

            ds = sleep_drain.drain_for(cid)
            guard = getattr(ds, "guard", None) if ds is not None else None
            if guard is not None:
                guard.observe_signals(seen_["stream"].rate_limits)

    def _agent_invoke_sync(messages, response_format, timeout: float, reasoning_off: bool = False,
                           web_search: bool = False, max_tokens: int | None = None):
        for attempt in range(2):
            try:
                with _permit(), sleep_spend.turn(_spend_line()):
                    return _agent_invoke(messages, response_format, timeout, reasoning_off, web_search, max_tokens)
            except engine_errors.RETRYABLE as exc:
                delay = _drain_retry_delay(attempt, exc)
                if delay is None:
                    raise
                time.sleep(delay)

    def _drain_retry_delay(attempt: int, exc: Exception) -> int | None:
        from api.services import sleep_drain

        # Extraction already owns exactly one retry per chunk. Later calls in
        # a drain retry here, rather than replaying the whole paid batch. Other
        # workloads retain their existing retry policy. Every actual attempt
        # passes through _agent_invoke's ledger and call counter separately.
        if (attempt or stage == "extraction" or not isinstance(exc, engine_errors.TRANSIENT)
                or sleep_drain.drain_for(agent_engine_cycle_id()) is None):
            return None
        delay = 10 if isinstance(exc, engine_errors.EngineTimeout) else 2
        logger.warning(f"Sleep engine call timed out or failed; retrying once in {delay}s")
        return delay

    async def _agent_invoke_async(messages, response_format, timeout: float, reasoning_off: bool = False,
                                  web_search: bool = False, max_tokens: int | None = None):
        # Round 2 finding 2: the acquire, the call, and the release all
        # happen INSIDE this one `asyncio.to_thread` dispatch, sharing the
        # exact same `threading.BoundedSemaphore` a sync caller blocks on —
        # so a waiting async caller parks a worker thread, never the event
        # loop, while still drawing from the ONE process-wide capacity pool.
        def _run_with_permit():
            with _permit(), sleep_spend.turn(_spend_line()):
                return _agent_invoke(messages, response_format, timeout, reasoning_off, web_search, max_tokens)

        for attempt in range(2):
            try:
                return await asyncio.to_thread(_run_with_permit)
            except engine_errors.RETRYABLE as exc:
                delay = _drain_retry_delay(attempt, exc)
                if delay is None:
                    raise
                await asyncio.sleep(delay)

    def _agent_call(*, messages, response_format=None, **kw):
        # Accept-and-drop every unknown kwarg (`temperature`, `max_tokens`,
        # `api_base`, ...) — none of them have an argv form. Two are read:
        # `timeout`, the only wall-clock guard Stage 1 has
        # (entity_extractor.py:138), and `extra_body.reasoning` — "enabled:
        # False" becomes `--effort low` (R-E11), where it used to be dropped.
        # `timeout` is coerced defensively (fix round 1, L3): a non-numeric
        # or non-positive value falls back to the default rather than raising
        # out of the seam before any telemetry is emitted for the call.
        timeout = AGENT_DEFAULT_TIMEOUT_S
        raw_timeout = kw.get("timeout")
        if raw_timeout is not None:
            try:
                parsed = float(raw_timeout)
            except (TypeError, ValueError):
                parsed = None
            if parsed is not None and parsed > 0:
                timeout = parsed
        # A named level (`_reasoning_effort`) rides the same argument as a word; "off" stays the bool it was.
        reasoning_off = _reasoning_effort(kw.get("extra_body")) or _reasoning_off(kw.get("extra_body"))
        # The web lookup (owner ruling 2026-10-16): the plan's own search as the call's one tool. Only the
        # Claude plan has it here; the ChatGPT rung never gets a tool.
        web_search = bool(kw.get("web_search")) and (mode == "agent" or direct is not None)
        # A caller's output cap reaches only a key's SDK (a spend guard there); a plan has no such flag.
        cap = kw.get("max_tokens") if direct is not None else None
        cap = cap if isinstance(cap, int) and not isinstance(cap, bool) and cap > 0 else None
        if is_async:
            return _agent_invoke_async(messages, response_format, timeout, reasoning_off, web_search, cap)
        return _agent_invoke_sync(messages, response_format, timeout, reasoning_off, web_search, cap)

    if is_cli or direct is not None:
        return _held_back(_agent_call, settings, is_async)

    def _call(*, messages, response_format=None, **kw):
        line = _spend_line()
        if line is None:
            return _send(messages=messages, response_format=response_format, **kw)
        if not inspect.iscoroutinefunction(completion):
            with sleep_spend.turn(line):
                return _send(messages=messages, response_format=response_format, **kw)

        async def _when_there_is_room():
            while not line.try_admit():
                await asyncio.sleep(sleep_spend.POLL_S)
            try:
                return await _send(messages=messages, response_format=response_format, **kw)
            finally:
                line.release()

        return _when_there_is_room()

    def _send(*, messages, response_format=None, **kw):
        # The web lookup on a metered engine: the provider's own search, one search per call
        # (litellm's `search_context_size: low` is Anthropic's `max_uses: 1`), at its price (ruling 12).
        web_search = bool(kw.pop("web_search", False))
        call_kw: dict[str, Any] = {"model": resolved_model, "messages": messages, **kw}
        if web_search:
            call_kw["web_search_options"] = {"search_context_size": "low"}
        if response_format is not None:
            call_kw["response_format"] = response_format
        if headers is not None and "extra_headers" not in call_kw:
            call_kw["extra_headers"] = headers
        if is_local and "api_base" not in call_kw:
            call_kw["api_base"] = settings.ollama_base_url
        started = time.perf_counter()
        sent = {"messages": messages, "options": {k: v for k, v in call_kw.items()
                                                  if k not in ("model", "messages", "api_base", "extra_headers", "api_key")}}
        try:
            result = completion(**call_kw)
        except Exception as exc:
            _emit(None, started, ok=False, sent=sent, error=type(exc).__name__)
            raise
        if inspect.isawaitable(result):
            async def _awaited():
                try:
                    resp = await result
                except Exception as exc:
                    _emit(None, started, ok=False, sent=sent, error=type(exc).__name__)
                    raise
                _emit(resp, started, ok=True, sent=sent)
                return resp

            return _awaited()
        _emit(result, started, ok=True, sent=sent)
        return result

    return _held_back(_call, settings, is_async)


# --------------------------------------------------------------------------- #
# Embedding factory
# --------------------------------------------------------------------------- #


def _openrouter_embed_fn(
    settings: Settings,
    *,
    transport: Callable[..., Any] | None = None,
) -> tuple[EmbedFn, str]:
    """Build an OpenRouter /embeddings embed_fn (symmetric; is_query ignored)."""
    model = settings.embedding_model_openrouter
    api_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if transport is None:
        import requests

        transport = requests.post

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    # Best-effort attribution (harmless if unset).
    attribution = _openrouter_headers(settings)
    if attribution:
        headers.update(attribution)

    def _embed(texts: list[str], *, is_query: bool = False) -> np.ndarray:
        out: list[list[float]] = []
        for start in range(0, len(texts), _EMBED_BATCH):
            batch = texts[start : start + _EMBED_BATCH]
            resp = transport(
                OPENROUTER_EMBEDDINGS_URL,
                headers=headers,
                json={"model": model, "input": batch},
            )
            resp.raise_for_status()
            data = resp.json().get("data", [])
            out.extend(d["embedding"] for d in data)
        return np.asarray(out, dtype=np.float32)

    return _embed, model


def resolve_embed_fn(
    settings: Settings | None = None,
    *,
    transport: Callable[..., Any] | None = None,
    openai_client_factory: Callable[..., Any] | None = None,
    sentence_transformer_factory: Callable[..., Any] | None = None,
    memory_path=None,
) -> tuple[EmbedFn, str]:
    """Build the production embedding fn + its model name from Settings.

    With ``memory_path`` (the build side of a bank's index) the model is that
    bank's own (``embedding_models.build_model``: the person's choice, else what
    the index already records, else the configured default — G182), routed
    through :func:`resolve_embed_fn_for_model` so the build and the query side
    of one bank can never disagree.

    Returns ``(embed_fn, model_name)`` where
    ``embed_fn(texts, *, is_query=False) -> np.ndarray`` (float32, 2-D).

    Modes (after ``resolved_embedding_mode`` auto-degrade):
      - ``openai``     -> OpenAI ``embeddings.create`` (symmetric, is_query ignored).
      - ``openrouter`` -> POST ``/embeddings`` with ``google/gemini-embedding-2``;
                          dim is whatever the response returns (recorded live by
                          the index). Symmetric.
      - ``local``      -> sentence-transformers asymmetric encode_query/document.

    The injectable factories/transport keep this hermetic in tests; production
    uses the real OpenAI client / ``requests.post`` / SentenceTransformer.
    """
    if settings is None:
        from api.config import get_settings

        settings = get_settings()
    settings.warn_if_degraded()
    if memory_path is not None and transport is None and openai_client_factory is None \
            and sentence_transformer_factory is None:
        from api.services import embedding_models

        return resolve_embed_fn_for_model(embedding_models.build_model(memory_path, settings), settings)
    mode = settings.resolved_embedding_mode
    model = settings.resolved_embedding_model

    if mode == "openrouter":
        embed, name = _openrouter_embed_fn(settings, transport=transport)
        return _held_texts(embed, settings), name

    if mode == "openai":
        if openai_client_factory is None:
            from openai import OpenAI

            openai_client_factory = OpenAI
        client = openai_client_factory()

        def _openai_embed(texts: list[str], *, is_query: bool = False) -> np.ndarray:
            out: list[list[float]] = []
            for start in range(0, len(texts), _EMBED_BATCH):
                batch = texts[start : start + _EMBED_BATCH]
                resp = client.embeddings.create(model=model, input=batch)
                out.extend(d.embedding for d in resp.data)
            return np.asarray(out, dtype=np.float32)

        return _held_texts(_openai_embed, settings), model

    # G182 — a bundled ONNX model (a release app's default) runs without torch.
    from api.services import onnx_embedder

    spec = onnx_embedder.find(model)
    if spec is not None:
        return onnx_embedder.embedder_for(spec), spec.id
    _refuse_missing_on_device(model)

    # Local sentence-transformers (default: google/embeddinggemma-300m).
    if sentence_transformer_factory is None:
        from api.services import coreml_embedder

        sentence_transformer_factory = coreml_embedder.import_sentence_transformer()
    st_model = _load_st(sentence_transformer_factory, _local_source(model))

    def _local_embed(texts: list[str], *, is_query: bool = False) -> np.ndarray:
        if is_query:
            return np.asarray(st_model.encode_query(texts), dtype=np.float32)
        return _st_documents(st_model, texts)

    return _local_embed, model


# --------------------------------------------------------------------------- #
# Per-bank embedding resolution (query-time)
# --------------------------------------------------------------------------- #
#
# A memory bank records the embedding model it was BUILT with in its sqlite
# ``index_meta`` table. The query path must embed with THAT model — not the
# global ``Settings`` mode — so two banks built with different embedders
# (e.g. ``original-v1`` on embeddinggemma-300m/768 and ``claude-chats`` on
# gemini-embedding-2/3072) each query correctly at the same time. The build
# path still uses the global configured model, so a *fresh* bank indexes with
# whatever ``CICADA_EMBEDDING_MODE`` says.

# Recorded model ids that map to the OpenRouter ``/embeddings`` route. Gemini
# embedding models are served via OpenRouter in Cicada.
_OPENROUTER_EMBED_MODELS = ("gemini",)


def _refuse_missing_on_device(model_id: str) -> None:
    """EmbeddingGemma 2 runs only from its downloaded Core ML folder on a Mac that can run it: never through
    sentence-transformers, which would try to fetch an id that names no Hugging Face repository."""
    from api.services import coreml_embedder, onnx_embedder

    if onnx_embedder.base_id(model_id).lower() == onnx_embedder.PREFERRED_BASE:
        raise coreml_embedder.EmbedderUnavailable(f"{model_id} isn't installed or can't run on this Mac")


def _local_source(model_id: str) -> str:
    """Where sentence-transformers loads ``model_id`` from: the folder the optional
    download saved it to (G182 — a gated model then needs no token), else the id."""
    from api.services import embedding_models

    return embedding_models.local_model_path(model_id) or model_id


def _model_is_openai(model_id: str) -> bool:
    m = model_id.lower()
    return m.startswith("text-embedding-") or m.startswith("openai/")


def _model_is_openrouter(model_id: str) -> bool:
    m = model_id.lower()
    if m.startswith("openrouter/"):
        return True
    return any(tok in m for tok in _OPENROUTER_EMBED_MODELS)


def resolve_embed_fn_for_model(
    model_id: str,
    settings: Settings | None = None,
    *,
    transport: Callable[..., Any] | None = None,
    openai_client_factory: Callable[..., Any] | None = None,
    sentence_transformer_factory: Callable[..., Any] | None = None,
    _skip_cache: bool = False,
) -> tuple[EmbedFn, str]:
    """Build an embed_fn for a SPECIFIC recorded model id (query-time path).

    Unlike :func:`resolve_embed_fn` (which reads the global mode from Settings),
    this maps a concrete recorded ``model_id`` back to the right provider so a
    bank queries with the model it was built with:

      - ``text-embedding-*`` / ``openai/*``       -> OpenAI ``embeddings.create``
      - ids containing ``gemini`` (or ``openrouter/*``) -> OpenRouter ``/embeddings``
      - anything else (e.g. ``google/embeddinggemma-300m``) -> local
        sentence-transformers, asymmetric query/document encode.

    Returns ``(embed_fn, model_id)``. Injectable factories/transport keep this
    hermetic; production uses the real OpenAI client / ``requests.post`` /
    SentenceTransformer. Callers fall back to the global :func:`resolve_embed_fn`
    when the bank's index is unbuilt (no recorded model).
    """
    if (
        not _skip_cache
        and transport is None
        and openai_client_factory is None
        and sentence_transformer_factory is None
    ):
        return cached_embed_fn_for_model(model_id, settings)

    if settings is None:
        from api.config import get_settings

        settings = get_settings()

    mid = (model_id or "").strip()

    if _model_is_openai(mid):
        openai_model = mid.removeprefix("openai/")
        if openai_client_factory is None:
            from openai import OpenAI

            openai_client_factory = OpenAI
        client = openai_client_factory()

        def _openai_embed(texts: list[str], *, is_query: bool = False) -> np.ndarray:
            out: list[list[float]] = []
            for start in range(0, len(texts), _EMBED_BATCH):
                batch = texts[start : start + _EMBED_BATCH]
                resp = client.embeddings.create(model=openai_model, input=batch)
                out.extend(d.embedding for d in resp.data)
            return np.asarray(out, dtype=np.float32)

        return _held_texts(_openai_embed, settings), mid

    if _model_is_openrouter(mid):
        api_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
        if transport is None:
            import requests

            transport = requests.post
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        attribution = _openrouter_headers(settings)
        if attribution:
            headers.update(attribution)

        def _or_embed(texts: list[str], *, is_query: bool = False) -> np.ndarray:
            out: list[list[float]] = []
            for start in range(0, len(texts), _EMBED_BATCH):
                batch = texts[start : start + _EMBED_BATCH]
                resp = transport(
                    OPENROUTER_EMBEDDINGS_URL,
                    headers=headers,
                    json={"model": mid, "input": batch},
                )
                resp.raise_for_status()
                data = resp.json().get("data", [])
                out.extend(d["embedding"] for d in data)
            return np.asarray(out, dtype=np.float32)

        return _held_texts(_or_embed, settings), mid

    # A bank built with a bundled ONNX model queries with it (G182) — whatever factory a
    # caller passed: `cached_embed_fn_for_model` always passes one.
    from api.services import onnx_embedder

    spec = onnx_embedder.find(mid)
    if spec is not None:
        return onnx_embedder.embedder_for(spec), spec.id
    _refuse_missing_on_device(mid)

    # Local sentence-transformers (the recorded id is the ST model name).
    if sentence_transformer_factory is None:
        from api.services import coreml_embedder

        sentence_transformer_factory = coreml_embedder.import_sentence_transformer()
    st_model = _load_st(sentence_transformer_factory, _local_source(mid))

    def _local_for_model(texts: list[str], *, is_query: bool = False) -> np.ndarray:
        if is_query:
            return np.asarray(st_model.encode_query(texts), dtype=np.float32)
        return _st_documents(st_model, texts)

    return _local_for_model, mid

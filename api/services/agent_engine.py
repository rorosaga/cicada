"""G74(a) — the Claude Code CLI as a Sleep engine.

One `claude -p` process per LLM call, on the user's own subscription, with
zero API credits. This module owns everything subprocess-shaped: the pinned
argv, stdin marshalling from OpenAI-shaped messages, the envelope parse and
its failure classification, the dual-access response shim, per-stage model and
schema selection, the throttle circuit breaker, and the pre-flight probe.

Four invariants, all load-bearing:

1. **The spawned engine can never write back into memory.** ``--safe-mode``
   disables CLAUDE.md, skills, plugins, hooks and MCP servers;
   ``--strict-mcp-config`` with no ``--mcp-config`` is the independent second
   lock. Together they guarantee the engine cannot call Cicada's own MCP tools
   and consolidate its own consolidation turns.
2. **Never ``--bare``.** It forces ``ANTHROPIC_API_KEY``/``apiKeyHelper`` and
   never reads OAuth — the exact wrong mode for a subscription. The env is
   scrubbed of provider keys (``base.scrubbed_env``) for the same reason.
3. **Prefix-ordered prompts.** Prompt caching persists across separate ``-p``
   processes (spec §4, verified 5.4x on a 58 KB prompt, 1-hour TTL), so the
   stable system text goes to ``--system-prompt`` (argv, constant for a whole
   cycle) and ``marshal_prompt`` NEVER reorders the caller's messages.
4. **No text attaches a file.** The CLI adds the content of any local file a prompt names as ``@<path>``, even with
   no tools; ``base.NO_FILE_MENTIONS_ENV`` turns that off for every child, so the words themselves stay as written.
   Nor a command: text that starts with ``/`` runs one of the CLI's own commands, so every ``claude -p`` child gets
   ``--disable-slash-commands`` and such a text a newline first (``base.guard_claude_print``, ``base.plain_slash``).

The core is synchronous. The async seam wraps it in ``asyncio.to_thread``
rather than the other way around, because sync call sites (``dedup_sweep``,
``source_rewrite``, ``ask_service``) may already be inside a running loop,
where ``asyncio.run`` raises.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from loguru import logger

from api.services import agent_stream, engine_cause, engine_errors, engine_identity, engine_schemas, plan_limits
from api.services.entity_relations import RELATIONS as _RELATIONS
from api.services.auth import cicada_home
from api.services.connections import install_hints
from api.services.connections.base import CliResult, plain_slash

#: ``runner(argv, *, stdin=None, timeout=None, cwd=None, env_overrides=None)
#: -> CliResult``. ``env_overrides`` carries per-call variables
#: (``CLAUDE_CODE_MAX_RETRIES``) on top of the scrubbed env (R-E5).
Runner = Callable[..., CliResult]

#: Every flag verified present and accepted together against `claude` 2.1.252
#: (spec §3/§9 V1); the two added 2026-09-23 against `claude --help` 2.1.280
#: (R-E10): `--verbose` (print mode requires it with stream-json) and
#: `--setting-sources ""` — no user/project/local settings, the third lock on
#: the G105 Stop hook beside `--safe-mode` and CICADA_CAPTURE=off. `--tools ""`
#: and `--setting-sources ""` are flag/value pairs, hence the empty strings.
PINNED_FLAGS: tuple[str, ...] = (
    "-p", "--output-format", "stream-json", "--verbose", "--safe-mode", "--disable-slash-commands",
    "--strict-mcp-config", "--tools", "", "--setting-sources", "",
    "--no-session-persistence",
)

#: The only tools a Cicada call may ever be given (the web lookup's search, owner ruling 2026-10-16). Never a tool
#: that reads files, runs code or fetches a page: the call answers from search results alone.
ALLOWED_TOOLS: frozenset[str] = frozenset({"WebSearch"})

DEFAULT_CLI_MAX_RETRIES = 2
DEFAULT_STOP_UTILIZATION = 0.9
#: An `--effort` value is one lowercase word (low|medium|high|xhigh|max on
#: 2.1.280) — anything else, a leading `-` above all, never reaches argv.
_EFFORT_RE = re.compile(r"^[a-z]+$")
#: `system/api_retry.error` values that mean "the plan pushed back": a call
#: that ran out its clock while retrying one was throttled, not slow (R-E9).
_THROTTLE_RETRY_ERRORS = ("rate_limit", "overloaded")

DEFAULT_AGENT_MODEL = "sonnet"
#: Matches ``entity_extractor.EXTRACTION_TIMEOUT_S`` — the only wall-clock
#: guard Stage 1 has. Call sites that pass ``timeout=`` always win.
DEFAULT_TIMEOUT_S = 300.0

JSON_ONLY_SUFFIX = (
    "Respond with a single JSON object and nothing else, no prose, "
    "no explanation, no markdown fences."
)

#: Every call replaces the CLI's own system prompt (perf report 2026-10-24, items 1 and 3). ``--system-prompt``
#: replaces Claude Code's default coding-agent prompt (~2.3k tokens a call); ``--append-system-prompt`` would keep it.
#: A caller with no system message of its own gets this one line, never the default.
DEFAULT_SYSTEM_PROMPT = "Answer the request below directly and completely, from the text it gives you."

#: Appended to every call's system prompt. The CLI still attaches context of its own beside the request, whatever
#: ``--system-prompt`` says: the signed-in account's email address, the working directory, the platform and shell
#: (measured on `claude` 2.1.310: no flag or variable removes the email while the plan sign-in is used). Sleep once
#: wrote that email onto the owner page as three key facts. This tells the model it is not part of the request;
#: ``engine_identity`` is the floor under it.
CONTEXT_GUARD = (
    "The tool that runs you may attach context of its own before the request: an account email address, a working "
    "directory, the platform or shell. None of it is part of the request or of the text you were given. Never state "
    "it, extract it, put it in a search query, or treat it as a fact about anyone."
)


def system_prompt_for(system_prompt: str | None) -> str:
    """The text every call sends as ``--system-prompt``: the caller's own (or :data:`DEFAULT_SYSTEM_PROMPT`), then
    :data:`CONTEXT_GUARD`. Constant per stage, so the engine's prompt cache still serves it."""
    own = (system_prompt or "").strip() or DEFAULT_SYSTEM_PROMPT
    return own if CONTEXT_GUARD in own else f"{own}\n\n{CONTEXT_GUARD}"

#: Per-shape ``--json-schema`` payloads (2026-11-24: by the shape a call STATES, never by its stage label: see
#: ``engine_schemas.SHAPES``). ONLY shapes whose output is
#: fully specifiable ship one: a structured-output mode that drops unlisted
#: keys would silently gut entity extraction, and V1b verified the flag only
#: against a trivial schema. Every other stage gets ``JSON_ONLY_SUFFIX`` plus
#: the shared lenient parser (``json_parse``), which is belt-and-braces the
#: spec asks for regardless. Widen this map once a live cycle proves no
#: field-stripping.
#: Disambiguation answers one pair (``decision``) or, since 2026-10-20, several candidates in one call
#: (``decisions``, `entity_resolver._llm_judge_batch`): both shapes are declared, neither required — the prompt asks
#: for the one it needs and the parser reads a missing decision as ``unsure``. ``related`` with its ``relation``
#: (2026-10-29, `entity_relations`): two things, one a part, product, alternative or version of the other.
_JUDGE_WORDS = ["same", "different", "unsure", "related"]
_RELATION_WORDS = list(_RELATIONS)
SCHEMA_BY_SHAPE: dict[str, dict] = {
    "pair": {
        "type": "object",
        "properties": {
            "decision": {"type": "string", "enum": _JUDGE_WORDS},
            "relation": {"type": "string", "enum": _RELATION_WORDS},
            "reason": {"type": "string"},
            "decisions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "entry": {"type": "integer"},
                        "decision": {"type": "string", "enum": _JUDGE_WORDS},
                        "relation": {"type": "string", "enum": _RELATION_WORDS},
                        "reason": {"type": "string"},
                    },
                    "required": ["entry", "decision"],
                },
            },
        },
    },
}


@dataclass(frozen=True)
class CallPolicy:
    """Per-call knobs the seam derives from ``Settings`` (R-E11–R-E14) — a
    frozen value, so ``complete`` stays a function of its arguments."""

    effort: str | None = None
    extraction_schema: bool = False
    max_retries: int = DEFAULT_CLI_MAX_RETRIES
    allow_overage: bool = False
    stop_utilization: float = DEFAULT_STOP_UTILIZATION
    #: The web lookup (owner ruling 2026-10-16): the plan's own web search is the ONE tool the call gets
    #: (``--tools WebSearch``), never set by ``from_settings`` — only ``web_lookup`` asks for it, per call.
    web_search: bool = False

    @classmethod
    def from_settings(cls, settings, *, reasoning_off: bool = False) -> "CallPolicy":
        """R-E11: a caller's "reasoning off" becomes ``--effort <agent_low_effort>``;
        an empty setting restores the CLI's own default without a code change."""
        low = str(getattr(settings, "agent_low_effort", "low") or "").strip()
        return cls(
            effort=low if (reasoning_off and low) else None,
            extraction_schema=bool(getattr(settings, "agent_extraction_schema", False)),
            max_retries=int(getattr(settings, "agent_cli_max_retries", DEFAULT_CLI_MAX_RETRIES)),
            allow_overage=bool(getattr(settings, "agent_allow_overage", False)),
            stop_utilization=float(getattr(settings, "agent_stop_utilization", DEFAULT_STOP_UTILIZATION)),
        )


def schema_for_shape(shape: str | None, policy: CallPolicy) -> dict | None:
    """R-E14: Stage 1's schema only behind its flag; the pair judge's V1b one whenever a call states it. A call that
    states no shape gets none: a stage label is never enough to be told one (see ``engine_schemas.SHAPES``)."""
    if (shape or "") in ("extraction", "quick_read") and policy.extraction_schema:
        return engine_schemas.extraction_schema(strict=False)
    return SCHEMA_BY_SHAPE.get(shape or "")

_RATE_LIMIT_MARKERS = ("rate limit", "rate_limit", "too many requests", "overloaded", "429")
_LOGGED_OUT_MARKERS = (
    "not logged in", "not authenticated", "claude auth login",
    "invalid api key", "oauth token has expired", "session expired",
    "authentication_error", "please run /login", "api error: 401",
)
_NOT_FOUND_MARKERS = ("model not found", "unknown model", "no such model")
_BILLING_MARKERS = ("billing_error", "credit balance", "api error: 402")

_STATE_LOCK = threading.Lock()
_BREAKER: dict[str, str | None] = {"reason": None}
# L3 (Task 6 review, fix round 1): process-global, not cycle-scoped. The
# previous-cycle leak is handled — `reset_models_used()` runs at the top of
# every Sleep cycle (`sleep_cycle.run`) — but a concurrent `/ask` or MCP call
# that also routes through the agent rung WHILE a cycle is running (e.g.
# `ask_service` on `llm_mode="agent"`) records its model into this same set,
# and that call's model then rides along in the cycle's `Cicada-Author:`
# trailers even though it never touched the Sleep pipeline. In practice this
# is a same-alias false alarm, not a wrong one — every model reachable this
# way is the same Claude account's own model roster — so it is disclosed
# here rather than fixed with a cycle-scoped ledger (e.g. a contextvar keyed
# by cycle id), which would be the real fix if this ever needs to be exact.
_MODELS_USED: set[str] = set()


# --------------------------------------------------------------------------- #
# Dual-access response shim (spec §3.1 non-negotiable 1)
# --------------------------------------------------------------------------- #


class _D(dict):
    """A dict whose values are reachable by attribute AND by key.

    Seven Sleep call sites read ``resp.choices[0].message.content``; two
    (``dedup_sweep.py:120``, ``source_rewrite.py:57``) read
    ``resp["choices"][0]["message"]["content"]``. A ``SimpleNamespace`` breaks
    the second; a bare dict breaks the first.
    """

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:  # so getattr(resp, "_hidden_params", None) works
            raise AttributeError(name) from exc


def _wrap(value: Any) -> Any:
    if isinstance(value, dict):
        return _D({k: _wrap(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_wrap(v) for v in value]
    return value


_FAMILY_ALIASES = frozenset({"sonnet", "haiku", "opus"})


def _bare_model(model: str) -> str:
    return (model or "").strip().split("/")[-1].lower()


def model_from_envelope(envelope: dict, requested_model: str) -> str:
    """The model that actually did the work.

    ``modelUsage`` is multi-model (V1d: one call reported ``claude-haiku-4-5``
    for an internal side-call *and* the requested ``claude-sonnet-5``), so
    never assume one key. Prefer the entry whose ``canonicalModel`` matches
    what we asked for; when we asked by alias ("sonnet"), fall back to the
    entry that emitted the most output tokens.

    Why the heaviest-output-tokens fallback specifically (review nit 3): when
    the request named an alias, nothing in ``modelUsage`` identifies *which*
    key answered that alias — the envelope carries no "this is the one you
    asked for" flag, only a bag of ``{canonical_model: usage}`` entries. Most
    output tokens is the best available proxy (the requested main-model turn
    is normally the substantive one; a side-call is normally a short internal
    check), and it is exactly correct for the real recorded V1d shape (sonnet:
    57 output tokens, haiku side-call: 8). It is still a heuristic, not exact
    matching: a verbose internal side-call could in principle out-output a
    terse main-model turn and get mis-attributed — pinned as a known,
    accepted limitation by
    ``test_model_from_envelope_alias_heuristic_can_misattribute_a_verbose_side_call``.
    """
    per_model = envelope.get("modelUsage")
    if not isinstance(per_model, dict) or not per_model:
        return requested_model
    want = _bare_model(requested_model)
    for key, info in per_model.items():
        canonical = (info or {}).get("canonicalModel") or key
        if want and (_bare_model(canonical) == want or _bare_model(key) == want):
            return key
    # Asked by a family alias ("sonnet"): the one key of that family answered it. 2026-10-19: a web lookup's search
    # side-call out-output the main turn and a sonnet lookup was recorded as the side-call's model.
    if want in _FAMILY_ALIASES or want.isalpha():   # any bare alias the harness accepts ("fable"), not only these
        family = [key for key, info in per_model.items()
                  if want in re.split(r"[^a-z]+", _bare_model((info or {}).get("canonicalModel") or key))]
        if len(family) == 1:
            return family[0]
    return max(
        per_model.items(),
        key=lambda kv: int((kv[1] or {}).get("outputTokens") or 0),
    )[0]


def equiv_cost_from_envelope(envelope: dict) -> float | None:
    """List-price metering for this call, summed across every model it used.

    ``costBasis: "list"`` says this is metering, not money charged — which is
    exactly why it lands in ``equiv_cost_usd`` and never in ``cost_usd``.
    """
    total = envelope.get("total_cost_usd")
    if isinstance(total, (int, float)) and not isinstance(total, bool):
        return float(total)
    per_model = envelope.get("modelUsage")
    if not isinstance(per_model, dict):
        return None
    costs = [
        float(v["costUSD"]) for v in per_model.values()
        if isinstance(v, dict) and isinstance(v.get("costUSD"), (int, float))
        and not isinstance(v.get("costUSD"), bool)
    ]
    return round(sum(costs), 6) if costs else None


def response_shim(envelope: dict, requested_model: str) -> _D:
    """The envelope, wearing an OpenAI response's clothes.

    ``prompt_tokens`` is the GROSS prompt with the cache counters carried
    alongside as a breakdown of it — the contract
    ``telemetry.usage_from_response`` documents and ``pricing.estimate_cost``
    depends on. Verified necessary: a 58 KB prompt reported ``input_tokens: 2``
    with ``cache_creation_input_tokens: 19631``, so reading ``input_tokens``
    alone would record a 20k-token prompt as 2 (V2b).
    """
    from api.services import telemetry

    usage = envelope.get("usage") or {}
    cache_read = int(usage.get("cache_read_input_tokens") or 0)
    cache_write = int(usage.get("cache_creation_input_tokens") or 0)
    raw_input = int(usage.get("input_tokens") or 0)
    output = int(usage.get("output_tokens") or 0)

    # R-E14: the schema-validated copy wins when present — `result` can be
    # prose around it on a --json-schema call.
    structured = envelope.get("structured_output")
    content = json.dumps(structured, ensure_ascii=False) if structured is not None else envelope.get("result")
    served = model_from_envelope(envelope, requested_model)
    # Vision item 4: what an alias resolved to on this run, for the picker's catalogue (ids only, written on change).
    from api.services import model_catalogue

    model_catalogue.note_resolved("claude-cli", requested_model, served)

    return _wrap({
        "choices": [{
            "message": {"role": "assistant", "content": content or ""},
            "finish_reason": envelope.get("stop_reason"),
        }],
        "model": served,
        "usage": {
            "prompt_tokens": raw_input + cache_read + cache_write,
            "completion_tokens": output,
            "cache_read_input_tokens": cache_read,
            "cache_creation_input_tokens": cache_write,
            "prompt_tokens_details": {"cached_tokens": cache_read},
            "completion_tokens_details": {"reasoning_tokens": telemetry.thinking_of(usage)},
        },
    })


# --------------------------------------------------------------------------- #
# argv + prompt
# --------------------------------------------------------------------------- #

#: Conservative charset for a `--model` value: alphanumerics, dash, dot,
#: slash, colon — and NEVER a leading `-` (review fix round 1, M1). A model
#: id/alias is always drawn from a small known set (an alias like "sonnet" or
#: a canonical id like "claude-sonnet-5"); nothing legitimate needs any other
#: character, so a value that fails this is rejected here, before any
#: subprocess spawns, rather than shipped as a raw argv token.
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:-]*$")


def is_valid_model_id(model: str) -> bool:
    """Public wrapper around ``_MODEL_ID_RE`` — the same charset ``build_argv``
    enforces before any subprocess spawns, exposed so `sleep_engine_prefs`
    (G122's PUT /sleep/engine validation) can check a model id without
    reaching into a private module-level name."""
    return bool(model) and bool(_MODEL_ID_RE.match(model))


def build_argv(
    *,
    model: str,
    system_prompt: str,
    json_schema: dict | None = None,
    binary: str = "claude",
    effort: str | None = None,
    tools: tuple[str, ...] = (),
) -> list[str]:
    """The pinned invocation. Never grows a ``--bare``, never a ``--mcp-config``.

    ``tools`` (the web lookup, owner ruling 2026-10-16): the built-in tools this one call may use, replacing the
    pinned ``--tools ""`` and pre-approved with ``--allowedTools`` (print mode cannot ask). Only names in
    :data:`ALLOWED_TOOLS` — today ``WebSearch`` alone; every other call keeps no tools at all.

    Argv hardening (review fix round 1, M1): a `--model`/`--system-prompt`
    value beginning with ``-`` would otherwise be appended as a bare argv
    token right after its flag, with no ``--`` end-of-options sentinel and no
    validation — not shell injection (list-form ``subprocess.run``/
    ``create_subprocess_exec``, never a shell), but a value that could be
    misread as a flag by the CLI's own parser. Two different fixes, chosen
    per field:

    - ``model`` is validated against :data:`_MODEL_ID_RE` and rejected with
      :class:`engine_errors.EngineModelNotFound` before any subprocess spawns.
      A model id is always drawn from a small known set, so this never fires
      on a legitimate value.
    - ``system_prompt`` is joined into a single ``--system-prompt=<value>``
      token instead of two. Verified live against `claude` 2.1.252:
      ``--flag=value`` is accepted as one token, and a leading ``-`` in
      ``value`` is never read as a new option — confirmed with
      ``--model=-oops --output-format bogus``, which failed on the *forced*
      ``--output-format`` error and never on ``-oops``. This makes the whole
      prompt structurally safe regardless of its first character, with no
      content rejected (the system prompt is free-form template text, not a
      value from a small known set, so validate-and-reject would be the wrong
      tool here).

    ``system_prompt`` is ALWAYS sent (perf report 2026-10-24): :func:`system_prompt_for` puts the default line in
    place of an empty one and appends :data:`CONTEXT_GUARD`, so no call ever carries the CLI's own default prompt.

    ``effort`` (R-E11) is validated the ``model`` way — one lowercase word —
    and appended as ``--effort <level>`` only when set; ``None`` leaves the
    CLI's own default.
    """
    if model and not _MODEL_ID_RE.match(model):
        raise engine_errors.EngineModelNotFound(
            f"invalid model id/alias: {model!r}; expected alphanumerics, "
            "'.', '-', '/', ':' only, and never a leading '-'"
        )
    if effort is not None and not _EFFORT_RE.match(effort):
        raise engine_errors.EngineModelNotFound(
            f"invalid effort level: {effort!r}; expected a lowercase word such as 'low'"
        )
    unknown = [t for t in tools if t not in ALLOWED_TOOLS]
    if unknown:
        raise ValueError(f"tool not allowed for a Cicada call: {unknown[0]!r}")
    flags = list(PINNED_FLAGS)
    if tools:
        at = flags.index("--tools")
        flags[at + 1] = ",".join(tools)
        flags += ["--allowedTools", ",".join(tools)]
    argv = [binary, *flags]
    if model:
        argv += ["--model", model]
    # Always: with no `--system-prompt` the CLI sends its own default system prompt (items 1 and 3 above).
    argv += [f"--system-prompt={system_prompt_for(system_prompt)}"]
    if effort:
        argv += ["--effort", effort]
    if json_schema is not None:
        argv += ["--json-schema", json.dumps(json_schema, separators=(",", ":"))]
    return argv


_DATA_URL = re.compile(r"^data:(image/(?:png|jpeg));base64,([A-Za-z0-9+/=]+)$")


def _typed_parts(content) -> bool:
    """An OpenAI-shaped content list of typed parts (``text`` / ``image_url``), as a picture's call sends it."""
    return isinstance(content, list) and bool(content) and all(
        isinstance(p, dict) and p.get("type") in ("text", "image_url") for p in content)


def picture_blocks(messages: list[dict] | None) -> list[dict]:
    """The pictures a call carries, as Anthropic image blocks (``{"type": "image", "source": {base64}}``), in order:
    only ``image_url`` parts holding a PNG or JPEG data URL (never a URL to fetch). Empty for every text call."""
    out: list[dict] = []
    for message in messages or []:
        content = message.get("content") if isinstance(message, dict) else None
        if not _typed_parts(content):
            continue
        for part in content:
            if part.get("type") != "image_url":
                continue
            url = str((part.get("image_url") or {}).get("url") or "")
            m = _DATA_URL.match(url)
            if m:
                out.append({"type": "image", "source": {"type": "base64", "media_type": m.group(1), "data": m.group(2)}})
    return out


def stream_input(body: str, pictures: list[dict]) -> str:
    """The stdin of a call with pictures: one stream-json user message, the pictures then the words
    (``--input-format stream-json``)."""
    content = [*pictures, {"type": "text", "text": body or " "}]
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}}, ensure_ascii=False) + "\n"


def marshal_prompt(messages: list[dict] | None) -> tuple[str, str]:
    """Split OpenAI-shaped messages into ``(--system-prompt text, stdin body)``.

    Order is PRESERVED and never rewritten. Prompt-cache affinity (spec §4)
    depends on the caller putting stable content first; reordering here would
    break that contract *and* change meaning.
    """
    system_parts: list[str] = []
    turns: list[tuple[str, str]] = []
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "user").strip().lower()
        content = message.get("content")
        if _typed_parts(content):
            # A picture's call (`picture_blocks`): its text parts are the turn's words; its pictures travel apart.
            content = "\n\n".join(p["text"] for p in content if p.get("type") == "text" and isinstance(p.get("text"), str))
        elif not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        if not content.strip():
            continue
        if role == "system":
            system_parts.append(content)
        else:
            turns.append((role, content))
    if len(turns) <= 1:
        body = turns[0][1] if turns else ""
    else:
        body = "\n\n".join(f"{role.upper()}: {text}" for role, text in turns)
    return "\n\n".join(system_parts), body


def scratch_dir() -> Path:
    """The engine's cwd: a scratch dir under ``$CICADA_HOME``.

    Never a memory bank (a stray write must not land in versioned memory) and
    never the repo (``--safe-mode`` already disables CLAUDE.md, but running
    somewhere with nothing to read is the belt).
    """
    path = cicada_home() / "engine-scratch"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def is_runtime_path(name: str) -> bool:
    """True when ``name`` is an absolute or ``~`` path that is ``$CICADA_HOME`` or lies under it.

    The engine's scratch dir is one such path. The vendor CLI still tells the model its
    working directory, platform and shell despite ``--system-prompt``; Stage 2 uses this
    to drop an entity the extractor made of it. Pure string/``realpath`` work: reads no
    file and never creates the scratch dir.
    """
    text = (name or "").strip()
    if not (text.startswith(("/", "~")) or os.path.isabs(text)):   # `C:\\...` on Windows (G187)
        return False
    try:
        path = os.path.normcase(os.path.realpath(os.path.expanduser(text)))
        home = os.path.normcase(os.path.realpath(cicada_home()))
    except (OSError, RuntimeError, ValueError):
        return False
    return path == home or path.startswith(home.rstrip(os.sep) + os.sep)


def model_for_stage(settings, stage: str | None) -> str:
    """The Claude model id/alias for a stage — mirrors the litellm main/judge split."""
    if (stage or "") == "disambiguation":
        return (getattr(settings, "agent_disambiguation_model", "") or "").strip() or DEFAULT_AGENT_MODEL
    return (getattr(settings, "agent_model", "") or "").strip() or DEFAULT_AGENT_MODEL


# --------------------------------------------------------------------------- #
# Envelope parsing + classification (spec §5 detection order)
# --------------------------------------------------------------------------- #


def _classify_error(
    envelope: dict, result: CliResult, stream: agent_stream.StreamResult | None = None,
) -> engine_errors.EngineError:
    reason = str(envelope.get("terminal_reason") or envelope.get("subtype") or "").strip().lower()
    detail = " ".join(
        str(envelope.get(key) or "") for key in ("result", "error", "message")
    ).strip()
    blob = f"{detail} {result.stderr or ''}".lower()
    status = envelope.get("api_error_status")
    # The exact shape of a real 429/quota envelope could not be produced on
    # demand (spec §9). Log the whole envelope on every failure so the first
    # real one captured in the wild can tighten the markers below. The
    # envelope carries no credential — argv, stdin and env are never logged.
    logger.warning(f"claude engine error envelope: {json.dumps(envelope, default=str)[:2000]}")

    if reason == "budget_exhausted":
        return engine_errors.EngineExhausted(
            "Claude plan budget is exhausted for this window. Sleep stopped with the queue intact."
        )
    # Before the signed-out markers: the CLI ends a region or VPN block with "Please run /login".
    if engine_cause.classify(blob) == "network_blocked":
        return engine_errors.EngineBlocked(engine_cause.sentence("network_blocked"))
    if status == 401 or any(marker in blob for marker in _LOGGED_OUT_MARKERS):
        return engine_errors.EngineUnavailable(
            "Claude Code is signed out. Run `claude auth login`, then trigger Sleep again."
        )
    if status == 404 or any(marker in blob for marker in _NOT_FOUND_MARKERS):
        return engine_errors.EngineModelNotFound(
            f"the Claude CLI rejected the model id: {detail[:200]}"
        )
    # R-E9: the CLI's own `system/api_retry` reasons outrank the prose
    # markers — a billing retry means the plan is spent (not a transient),
    # a rate-limit/overloaded retry means throttled whatever the prose says.
    retried = {r.error for r in (stream.retries if stream is not None else [])}
    if status == 402 or "billing_error" in retried or any(marker in blob for marker in _BILLING_MARKERS):
        return engine_errors.EngineExhausted(
            "Claude plan usage is used up for now. Sleep stopped with the queue intact."
        )
    if retried & set(_THROTTLE_RETRY_ERRORS) or status == 429 or any(
            marker in blob for marker in _RATE_LIMIT_MARKERS):
        return engine_errors.EngineThrottled(f"Claude plan throttled: {detail[:200]}")
    transport = f"{blob} {' '.join(r for r in retried if r)}"
    if engine_errors.is_connectivity_error(transport):
        return engine_errors.EngineConnectionLost(
            f"`claude -p` lost the connection: {detail or (result.stderr or '').strip() or 'connection error'}"
        )
    return engine_errors.EngineFailed(
        f"`claude -p` failed ({reason or 'unknown reason'}): {detail[:200]}"
    )


def parse_envelope(result: CliResult, stream: agent_stream.StreamResult | None = None) -> dict:
    """``CliResult`` -> the parsed envelope, or the right ``EngineError``.

    Detection order (spec §5, R-E9): rc 127 -> binary missing; rc 124 ->
    throttled if the CLI was retrying a rate limit, connection loss if diagnosed,
    else a timeout. Other failed transport paths classify before missing-JSON
    fallbacks, with auth/model/quota taking precedence. No JSON without such a
    diagnosis -> unavailable; JSON but no result -> truncated stream (protocol,
    one retry); ``is_error`` -> classify.
    ``stream`` is the already-parsed stdout when the caller has one
    (``complete``), so the NDJSON is read once.
    """
    if result.rc == 127:
        return _raise(engine_errors.EngineUnavailable(
            install_hints.CLAUDE_INSTALL_SENTENCE
        ))
    stream = stream if stream is not None else agent_stream.parse_stream(result.stdout)
    # No envelope/non-JSON transport failures used to look like a missing or
    # signed-out binary. Only inspect failure paths, never completed reply text.
    transport = " ".join([result.stderr or "", result.stdout or "" if stream.json_lines == 0 else "",
                          *(r.error or "" for r in stream.retries)])
    connection_lost = engine_errors.is_connectivity_error(transport)
    account_failure = any(marker in transport.lower() for marker in (*_LOGGED_OUT_MARKERS, *_BILLING_MARKERS))
    if result.rc == 124:
        if any(r.error in _THROTTLE_RETRY_ERRORS for r in stream.retries):
            return _raise(engine_errors.EngineThrottled(
                "Claude plan throttled: the CLI was still retrying a rate limit when Sleep's "
                "time limit for the call ran out."
            ))
        if connection_lost or account_failure:
            return _raise(_classify_error({"result": transport.strip()}, result, stream))
        return _raise(engine_errors.EngineTimeout(
            f"`claude -p` timed out: {(result.stderr or '').strip()[:200]}"
        ))
    text = (result.stdout or "").strip()
    if (connection_lost or account_failure) and (not text or stream.json_lines == 0 or stream.envelope is None):
        return _raise(_classify_error({"result": transport.strip()}, result, stream))
    if not text and result.rc == 0:
        # The CLI ran and exited cleanly and said nothing: an empty answer, not a
        # signed-out engine (that one exits non-zero) — so a drain counts it against
        # the conversation, never as "the engine is gone".
        return _raise(engine_errors.EngineProtocolError("`claude -p` finished without an answer"))
    if not text:
        return _raise(engine_errors.EngineUnavailable(
            f"`claude -p` produced no output (rc {result.rc}): "
            f"{(result.stderr or '').strip()[:200] or 'no stderr'}"
        ))
    if stream.json_lines == 0:
        return _raise(engine_errors.EngineUnavailable(
            f"`claude -p` did not return the JSON envelope (rc {result.rc}): {text[:200]}"
        ))
    envelope = stream.envelope
    if envelope is None:
        return _raise(engine_errors.EngineProtocolError(
            f"the stream ended without a result line (rc {result.rc})"
        ))
    if envelope.get("is_error"):
        return _raise(_classify_error(envelope, result, stream))
    if envelope.get("result") is None and envelope.get("structured_output") is None:
        return _raise(engine_errors.EngineProtocolError(
            f"envelope carries neither result nor structured_output: {text[:300]}"
        ))
    return envelope


def _raise(exc: engine_errors.EngineError):
    raise exc


# --------------------------------------------------------------------------- #
# Circuit breaker (scoped per workload — Devin PR #25 round 1, finding 1) +
# models-used ledger (process-global, reset per Sleep cycle)
# --------------------------------------------------------------------------- #

#: The breaker used to be one process-global reason shared across Sleep, Ask,
#: MCP and every other agent call — a throttle discovered by a CONCURRENT Ask
#: request tripped the SAME breaker Sleep's Stage 1 was checking, aborting an
#: unrelated Sleep cycle for a throttle it never itself hit. `_BREAKER` is now
#: keyed by an opaque ``scope`` string, one bucket per active workload
#: (a Sleep cycle scopes to ``f"sleep:{cycle_id}"``; anything that never opts
#: in shares `_DEFAULT_SCOPE`, exactly the old single-bucket behavior for
#: those callers). ``_CURRENT_SCOPE`` is a contextvar rather than a plain
#: global so the "current" scope is per-asyncio-Task: FastAPI hands each
#: request its own Task with its own copy of the ambient context, and
#: `asyncio.to_thread`/`asyncio.gather` COPY that context into the child
#: task/thread they spawn — so a scope `use_scope` sets inside a Sleep cycle's
#: background task is visible to every stage that cycle awaits (Stage 1's
#: fan-out included), but invisible to a sibling Task handling a concurrent
#: Ask or MCP call, with no explicit `scope=` plumbing required through
#: entity_extractor/entity_resolver/conflict_resolver/skill_extractor/
#: link_enrichment. `trip_breaker`/`breaker_reason`/`reset_breaker`/`complete`
#: all accept an explicit ``scope`` override for a caller that wants one
#: (tests, and any future caller that wants real isolation from the shared
#: default bucket) and fall back to the ambient scope otherwise.
_DEFAULT_SCOPE = "_unscoped"
#: Public alias: providers tells a workload scope from the shared one (R-E12).
DEFAULT_SCOPE = _DEFAULT_SCOPE
_CURRENT_SCOPE: contextvars.ContextVar[str] = contextvars.ContextVar(
    "cicada_agent_engine_scope", default=_DEFAULT_SCOPE
)
_BREAKER: dict[str, str] = {}
#: The vendor's own reset time (unix seconds) for a scope's trip, when its signal
#: carried one — kept beside the reason so a drain's stop can say when the plan
#: is back without parsing a sentence. Measured, never estimated; purged with the
#: trip.
_BREAKER_RESETS: dict[str, int] = {}
#: Which limit a scope's trip was (``LIMIT_KINDS``): a drain's paused record and
#: the opt-in continue-after-reset both need to tell a 5-hour window (back in
#: hours) from a weekly one (back in days) and from extra usage. Enums only.
_BREAKER_KIND: dict[str, str] = {}
#: ``key_limit`` (G237): a key's rate or spending limit, never the person's plan; nothing automatic arms on it.
LIMIT_KINDS = ("five_hour", "seven_day", "overage", "key_limit", "unknown")


def limit_kind_of(exc: BaseException | None = None, limit_type: str | None = None) -> str:
    """The limit an error or a rate-limit window names, as a ``LIMIT_KINDS`` enum.
    An unrecognised source is ``unknown`` and never arms anything automatic."""
    if isinstance(exc, engine_errors.EngineOverage):
        return "overage"
    lt = (limit_type or getattr(exc, "limit_type", None) or "").lower()
    if lt == "key_limit":
        return "key_limit"
    if lt == "five_hour":
        return "five_hour"
    if lt.startswith("seven_day") or lt in ("weekly", "week"):
        return "seven_day"
    if lt == "overage":
        return "overage"
    return "unknown"


def current_scope() -> str:
    """The ambient breaker scope for whatever is executing right now."""
    return _CURRENT_SCOPE.get()


def cycle_id_from_scope(scope: str | None) -> str | None:
    """The Sleep cycle a scope names (``sleep:<id>``), else ``None`` — the
    shared, ``ask:``, ``links:`` and any other scope belong to no cycle."""
    if isinstance(scope, str) and scope.startswith("sleep:") and len(scope) > len("sleep:"):
        return scope[len("sleep:"):]
    return None


@contextlib.contextmanager
def use_scope(name: str):
    """Make ``name`` the ambient scope for the duration of the ``with`` block
    (and everything it awaits/gathers/dispatches to a thread — contextvars
    propagate to child tasks and `asyncio.to_thread` workers, never to
    siblings). Purges any breaker trip recorded under ``name`` on exit, so a
    workload's throttle can never outlive the workload that discovered it —
    ``_BREAKER`` stays bounded by "workloads in flight", not by "every
    workload that ever ran".
    """
    token = _CURRENT_SCOPE.set(name)
    try:
        yield name
    finally:
        _CURRENT_SCOPE.reset(token)
        reset_breaker(scope=name)


def trip_breaker(reason: str, *, scope: str | None = None, resets_at: int | None = None,
                 kind: str | None = None) -> bool:
    """Trip the throttle breaker for ``scope``. Returns ``True`` only for the
    call that tripped it.

    Stage 1 fans out per-episode with no batch abort, so one throttle would be
    re-hit once per remaining episode. After the first, every subsequent call
    IN THE SAME SCOPE fails fast WITHOUT spawning and that workload stops
    cleanly, leaving ``processed: false`` to do the rest — a concurrent call
    in a DIFFERENT scope is untouched.
    """
    scope = scope or current_scope()
    with _STATE_LOCK:
        if _BREAKER.get(scope):
            return False
        _BREAKER[scope] = reason or "Claude plan throttled"
        if isinstance(resets_at, int) and not isinstance(resets_at, bool):
            _BREAKER_RESETS[scope] = resets_at
        _BREAKER_KIND[scope] = kind if kind in LIMIT_KINDS else "unknown"
        return True


def breaker_reason(*, scope: str | None = None) -> str | None:
    scope = scope or current_scope()
    with _STATE_LOCK:
        return _BREAKER.get(scope)


def breaker_resets_at(*, scope: str | None = None) -> int | None:
    scope = scope or current_scope()
    with _STATE_LOCK:
        return _BREAKER_RESETS.get(scope)


def breaker_kind(*, scope: str | None = None) -> str | None:
    """Which limit tripped the scope's breaker, or ``None`` when it is not tripped."""
    scope = scope or current_scope()
    with _STATE_LOCK:
        return _BREAKER_KIND.get(scope) if scope in _BREAKER else None


def reset_breaker(*, scope: str | None = None) -> None:
    scope = scope or current_scope()
    with _STATE_LOCK:
        _BREAKER.pop(scope, None)
        _BREAKER_RESETS.pop(scope, None)
        _BREAKER_KIND.pop(scope, None)


def record_model_used(model: str | None) -> None:
    """Remember a model the engine actually reported, for the commit trailers."""
    if not model:
        return
    with _STATE_LOCK:
        _MODELS_USED.add(str(model))


def models_used() -> list[str]:
    with _STATE_LOCK:
        return sorted(_MODELS_USED)


def reset_models_used() -> None:
    with _STATE_LOCK:
        _MODELS_USED.clear()


# --------------------------------------------------------------------------- #
# The call
# --------------------------------------------------------------------------- #


def _default_runner() -> Runner:
    from api.services.connections import base

    return base.run_cli_sync


def _stop_error(stop: plan_limits.PlanStop) -> engine_errors.EngineError:
    """R-E12: a stop seen on a FAILED call, as the error the layers above
    already branch on — overage and a weekly rejection need a human (or the
    reset), a 5-hour stop is a throttle the breaker handles."""
    if stop.kind == "overage":
        err: engine_errors.EngineError = engine_errors.EngineOverage(stop.sentence, resets_at=stop.resets_at)
    elif stop.kind == "rejected" and (stop.limit_type or "").startswith("seven_day"):
        err = engine_errors.EngineExhausted(stop.sentence, resets_at=stop.resets_at)
    else:
        err = engine_errors.EngineThrottled(stop.sentence, resets_at=stop.resets_at)
    err.limit_type = stop.limit_type   # the window that named it, for `limit_kind_of`
    return err


def complete(
    *,
    messages: list[dict],
    model: str,
    stage: str | None = None,
    want_json: bool = False,
    timeout: float = DEFAULT_TIMEOUT_S,
    runner: Runner | None = None,
    binary: str = "claude",
    scope: str | None = None,
    policy: CallPolicy | None = None,
    shape: str | None = None,
    on_signals: Callable[[agent_stream.StreamResult, plan_limits.PlanStop | None], None] | None = None,
) -> dict:
    """One `claude -p` call. Returns the parsed envelope; raises ``EngineError``.

    Synchronous by design — see the module docstring. ``scope``: the breaker
    bucket this call checks — defaults to :func:`current_scope`, so a Sleep
    cycle's ``use_scope`` wrapper covers every call made underneath it with
    no explicit threading required at this call site. ``policy``
    (R-E11–R-E14): effort, the Stage-1 schema flag, the retry cap and the
    stop rules. ``on_signals(stream, stop)`` runs on every call that spawned,
    before any raise — the seam turns a stop seen on a SUCCESSFUL call into a
    breaker trip (the answer is kept; everything after it fails fast) and
    reads its telemetry refs. A stop seen on a FAILED call is raised here as
    its own error (R-E12). ``shape``: the answer shape the caller parses and states (``engine_schemas.SHAPES``); only
    it can make the engine force a schema, never ``stage``.
    """
    policy = policy or CallPolicy()
    scope = scope or current_scope()
    tripped = breaker_reason(scope=scope)
    if tripped:
        # Fix round 1, L1: tagged ``.spawned = False`` so the seam can tell
        # this fail-fast (no subprocess ever touched) apart from a call that
        # genuinely spawned and discovered the throttle in its own response —
        # the former is not a real call attempt and must not become a
        # phantom `llm_call` telemetry row; the single `throttle` event
        # already recorded the incident once.
        exc = engine_errors.EngineThrottled(tripped)
        exc.spawned = False
        raise exc

    system_prompt, body = marshal_prompt(messages)
    system_prompt = system_prompt_for(system_prompt)
    schema = schema_for_shape(engine_schemas.check_shape(shape), policy) if want_json else None
    if want_json and schema is None:
        system_prompt = f"{system_prompt}\n\n{JSON_ONLY_SUFFIX}"

    argv = build_argv(model=model, system_prompt=system_prompt, json_schema=schema,
                      binary=binary, effort=policy.effort, tools=("WebSearch",) if policy.web_search else ())
    pictures = picture_blocks(messages)
    stdin = body
    if pictures:
        # A saved look's screenshot (`design_reading`): the CLI takes pictures only as a stream-json user message.
        argv[1:1] = ["--input-format", "stream-json"]
        stdin = stream_input(plain_slash(body), pictures)
    run = runner or _default_runner()
    # R1 gap B: the CLI's default of 10 retries can ride a plan 429 until the
    # wall clock turns it into a retryable timeout that never trips the breaker.
    result = run(argv, stdin=stdin, timeout=timeout, cwd=str(scratch_dir()),
                 env_overrides={"CLAUDE_CODE_MAX_RETRIES": str(max(0, policy.max_retries))})
    stream = agent_stream.parse_stream(result.stdout)
    stop = plan_limits.claude_stop(stream.rate_limits, allow_overage=policy.allow_overage,
                                   stop_utilization=policy.stop_utilization)
    if on_signals is not None:
        on_signals(stream, stop)
    failed = result.rc != 0 or stream.envelope is None or bool(stream.envelope.get("is_error"))
    # Final review H1: only a stop the plan actually ENFORCED (overage, a
    # rejection) explains a failed call. A ``near_limit`` stop is Cicada's own
    # 90%-of-window caution: raising it here turned every unrelated failure
    # (a bad model id, a timeout) into EngineThrottled once the window passed
    # 90%, tripping the breaker for a throttle that never happened. Such a
    # failure keeps its real class; the near-limit stop still reaches the
    # seam through ``on_signals``.
    if (stop is not None and stop.kind in ("overage", "rejected")
            and failed and result.rc != 127):
        raise _stop_error(stop)
    envelope = parse_envelope(result, stream)
    # The floor under CONTEXT_GUARD, at the one door every child run passes (ROR-139): a reply or a tool input (a web
    # search's query) that says the signed-in account when the request did not is no answer. One retry, no value kept.
    if engine_identity.call_leaks(f"{system_prompt}\n{body}",
                                  [envelope.get("result"), envelope.get("structured_output"),
                                   *(inp for _name, inp in stream.tool_uses)]):
        raise engine_errors.EngineProtocolError("the call's output carried the signed-in account; discarded")
    if policy.web_search:
        # What the call searched for, so the caller can hold it to the pinned query (never logged).
        envelope["_tool_uses"] = [[name, dict(inp)] for name, inp in stream.tool_uses]
        envelope["_tool_results"] = list(stream.tool_results)
        envelope["_search_results"] = list(stream.search_results)
    return envelope


def probe(*, runner: Runner | None = None, binary: str = "claude", timeout: float = 20.0) -> tuple[bool, str]:
    """Pre-flight: is the agent rung usable right now? Returns ``(ok, sentence)``.

    The sentence is what the Sleep page shows, so it always names the fix.
    """
    run = runner or _default_runner()
    result = run([binary, "auth", "status", "--json"], stdin=None, timeout=timeout, cwd=None)
    if result.rc == 127:
        return False, (
            install_hints.CLAUDE_INSTALL_SENTENCE
        )
    try:
        info = json.loads((result.stdout or "").strip() or "{}")
    except ValueError:
        return False, "Could not read `claude auth status`. Run `claude` once in a terminal."
    if not isinstance(info, dict) or not info.get("loggedIn"):
        return False, "Claude Code is signed out. Run `claude auth login`, then trigger Sleep again."
    if info.get("authMethod") not in (None, "claude.ai"):
        # Fix round 1, M2: "unset ANTHROPIC_API_KEY so Sleep runs on the
        # subscription" was verified empirically wrong on two counts — with
        # the key SET, `claude auth status --json` still reports
        # `authMethod: "claude.ai"`, and every Cicada spawn already runs
        # under `scrubbed_env()` (connections/base.py), which strips the key
        # before the child ever sees it. So a stray env var can never trigger
        # this branch, and the old remedy was a no-op for every Cicada call.
        # This branch actually fires for `apiKeyHelper`/`setup-token`/Bedrock/
        # Vertex auth persisted in the CLI's OWN config — the real fix is
        # re-authing the CLI onto the plan, not touching an environment
        # variable Cicada never lets through.
        return False, (
            "Claude Code is signed in, but not on your plan (auth method: "
            f"{info.get('authMethod') or 'unknown'}). Run `claude auth login` "
            "to switch it to your Claude subscription."
        )
    email = info.get("email")
    sentence = f"Claude Code signed in as {email}." if email else "Claude Code signed in on this Mac."
    # R-E6: `auth status` cannot see an env override (it still says
    # `claude.ai`), so the pre-flight names any that is set — and that Cicada
    # strips it for its own calls.
    from api.services.connections.base import override_note

    override = override_note("claude")
    return True, f"{sentence} {override}" if override else sentence

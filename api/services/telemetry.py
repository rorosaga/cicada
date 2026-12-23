"""Consumption ledger (G51) — one JSONL line per unit of LLM/memory work.

Append-only, machine-global (``$CICADA_HOME/telemetry/events-YYYY-MM.jsonl``,
plus the sibling ``reads-YYYY-MM.jsonl`` for the ``read`` kind — see
``ledger_file``; 0600), never in a memory bank or git. ``record`` never raises:
telemetry must not be able to break a Sleep cycle. Costs follow the honesty rules in the
spec: ``cost_usd`` is real money (usage-based rungs only), ``equiv_cost_usd``
is the API list-price estimate for whatever tokens are known.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from loguru import logger

from api.services.auth import cicada_home

KINDS = (
    "llm_call", "sleep_run", "agentic_write", "ask", "import", "throttle",
    "resolution", "audit", "dedup_verdict", "capture", "handshake", "read",
    "remote_call", "connector_auth", "hook_recall", "read_agent", "video_queue", "check_agent", "web_check",
    "sync_route",
)
# G132 ruling 51f: one row when a device's route to its home changes (or it starts queueing), and once an hour per
# device and route at the door it reached — ``side`` (device | door), ``route`` (node | lan | tailnet | configured
# | mapped | ipv6 | relay | none), ``event`` (moved | queued | served), ``before``. Never an address, a host, a port or a name.
SYNC_ROUTE_KIND = "sync_route"
# G149: one row per recall-hook firing — harness, event, reason enum, the page
# ids shown and their count, token and latency buckets, the model id when the
# harness sent one (D7: an id is an enum). Never the prompt (R-H9, R-H10).
HOOK_RECALL_KIND = "hook_recall"
# G162: one row per video-queue claim, release or completion — `action`, `count`, `code`
# (a closed fail-code enum), the harness label and the connector id. Never a link, a
# title or a reason. A per-call receipt like `capture` and `hook_recall`: filed beside
# `read` and kept out of every Usage view.
VIDEO_QUEUE_KIND = "video_queue"
# G166: one row per `cicada_record_read` call — the entity id (when a page is
# involved), an `outcome` enum, a `host_class` enum (`walled` | `public`), the
# harness label and the connector id. Never a URL, the tool the agent says it
# used, a note or an excerpt. A per-call receipt like `capture` and
# `hook_recall`: filed beside `read` and kept out of every Usage view.
READ_AGENT_KIND = "read_agent"
# G61 S3: one row per `cicada_record_check` call — the inbox item id, the entity id, an `outcome` enum, a `host_class`
# enum, an `effect` enum (`noted` | `recommended`), the harness label and the connector id. Never the source, its host, a
# quote or a proposed value. A per-call receipt filed beside `read_agent`, out of every Usage view.
CHECK_AGENT_KIND = "check_agent"
# Owner ruling 2026-10-16: one row per web lookup that settled, skipped or was undone — `action`
# (`settle | skip | undo`), the inbox item id, the entity id, `by` (`sleep | agent | person`), a `reason` enum, the
# harness label. Never the query, the link, its host, the quote or the answer. The lookup's own engine call is an
# `llm_call` (stage `web_check`) with its price and basis. A receipt filed beside `read_agent`, out of every Usage view.
WEB_CHECK_KIND = "web_check"
# G166 exploring: one row per explore start, claim, release or recorded capture — `action`, `count`, an `outcome` or
# release-code enum, a `depth` enum, the shot kinds, the harness label. Never a link, a title, a site or a reason.
# A per-call receipt filed beside `read_agent`, out of every Usage view.
EXPLORE_KIND = "explore"
# G113: grounded-feedback rows — a user's verdict on an inbox item, a reconcile
# supersede/reject, a dedup judgement. Ids/enums/numbers only, never claim text
# or an answer string (the ledger is machine-global and outside the bank).
# Excluded from connection/cost rollups (``consumption_stats.stats``) because
# they carry no spend: a ``resolution`` has ``connection=None`` and would
# otherwise surface as an "unknown" connection.
FEEDBACK_KINDS = ("resolution", "audit", "dedup_verdict")
# G105 R10: a `capture` row (hook-driven transcript capture) is counts only
# and carries no spend or connection. G75: a `handshake` row (whether an agent
# ever RECEIVED the primer — ids/enums only) likewise carries no spend. G124
# R12: a `read` row (an entity page opened by the app or served to an agent by
# cicada_recall/recall_detail) is the same class. All join the feedback kinds
# in being excluded from connection/cost rollups so they never surface as an
# "unknown" connection. G135: a remote call and a connector
# create/rotate/revoke/deny event are ids and enums with no spend and no
# connection, the same class. G149: a ``hook_recall`` row is a per-prompt
# receipt with no spend and no connection.
NON_SPEND_KINDS = FEEDBACK_KINDS + ("capture", "handshake", "read", "remote_call", "connector_auth",
                                    HOOK_RECALL_KIND, READ_AGENT_KIND, VIDEO_QUEUE_KIND, CHECK_AGENT_KIND, EXPLORE_KIND,
                                    WEB_CHECK_KIND, SYNC_ROUTE_KIND)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class UsageEvent:
    kind: str
    ts: str = field(default_factory=now_iso)
    stage: str | None = None
    connection: str | None = None
    engine: str | None = None
    model: str | None = None
    bank: str | None = None
    invocations: int = 1
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    #: The part of ``output_tokens`` that went to thinking, as the engine reported it; ``None`` when it said nothing. A 0 is
    #: a reported 0. Never the thinking's words.
    thinking_tokens: int | None = None
    cost_usd: float | None = None
    equiv_cost_usd: float | None = None
    billing: str = "usage"  # subscription | usage | free
    duration_ms: int | None = None
    refs: dict = field(default_factory=dict)
    throttled: bool = False
    ok: bool = True

    @property
    def tokens(self) -> int:
        """Total tokens for this unit of work.

        ``input_tokens`` is the **gross** prompt, following litellm's
        ``Usage.prompt_tokens`` semantics (see :func:`usage_from_response`):
        ``cache_read_tokens`` and ``cache_write_tokens`` are a *breakdown of*
        it, not extra tokens beside it. OpenAI/Codex report
        ``prompt_tokens_details.cached_tokens`` as a subset of
        ``prompt_tokens``; litellm folds Anthropic's separate cache counters
        into ``prompt_tokens`` the same way. So adding them here counted the
        same tokens twice on every cached call.
        """
        return self.input_tokens + self.output_tokens

    def to_json(self) -> str:
        return json.dumps(asdict(self), separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def from_json(cls, line: str) -> "UsageEvent":
        data = json.loads(line)
        if not isinstance(data, dict):
            # A valid-JSON but non-object line (a bare string, number, or list)
            # is corruption like any other: ``read_events`` counts and skips it.
            # Without this it reached ``.items()`` and raised AttributeError,
            # which nothing catches — one stray line broke every /consumption/*.
            raise ValueError(f"telemetry line is not a JSON object (got {type(data).__name__})")
        known = {f.name for f in fields(cls)}
        event = cls(**{k: v for k, v in data.items() if k in known})
        # A `ts` that isn't a plain ISO string (null, a number, a nested
        # object...) survives dataclass construction with no error, and then
        # crashes ``read_events``'s ``ev.ts[:10]`` slice — OUTSIDE the
        # try/except that guards the parse itself, so one bad line 500s every
        # /consumption/* endpoint instead of being counted+skipped like every
        # other corrupt line. Reject it here, at parse time, same as a
        # malformed numeric counter (a string, null, list, or object where an
        # int belongs) — both are shapes no writer of this ledger ever emits.
        if not isinstance(event.ts, str) or not event.ts:
            raise ValueError(f"telemetry event has a non-string/empty ts: {event.ts!r}")
        for counter in (
            "invocations", "input_tokens", "output_tokens",
            "cache_read_tokens", "cache_write_tokens",
        ):
            value = getattr(event, counter)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"telemetry event field {counter!r} is not numeric: {value!r}")
        for optional in ("duration_ms", "thinking_tokens"):
            value = getattr(event, optional)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise ValueError(f"telemetry event field {optional!r} is not numeric: {value!r}")
        return event


def enabled() -> bool:
    """``CICADA_TELEMETRY`` and the person's switch for the usage ledger in Settings → Privacy & data (``outbound``)."""
    from api.services import outbound

    return outbound.allowed(outbound.USAGE)


def telemetry_dir() -> Path:
    path = cicada_home() / "telemetry"
    path.mkdir(mode=0o700, exist_ok=True)
    return path


# G124 final review M2: the ``read`` kind lives in a SIBLING file. The app's
# sync engine maps `sync_service.components["telemetry"]` — the mtime of the
# current month's ``events-*.jsonl`` — onto its `.consumption` domain, and a
# tick there refetches every `/consumption/*` endpoint (`/harness` walks
# `~/.codex/sessions`, `/connections` re-probes vendor CLIs when its cache is
# cold). Appending a read to the events file made every entity-card open cost
# five GETs on the SSE loop. Reads go to ``reads-YYYY-MM.jsonl`` instead, which
# no sync component stats; the one endpoint that reports them
# (`/contributors/top-entities`) is fetched on demand and folds the reads
# file's mtime into its own ETag.
READS_KIND = "read"
# G135 R-R36: a `remote_call` row is written on EVERY remote tool call, reads
# included, so it is filed beside `read` for the reason above (G124 M2): a row
# in the events file ticks the app's consumption domain and refetches every
# `/consumption/*` endpoint. G149 R-H9: a hook row fires on every prompt, so
# it is filed here for the same reason.
SIBLING_KINDS = frozenset({READS_KIND, "remote_call", HOOK_RECALL_KIND, READ_AGENT_KIND, VIDEO_QUEUE_KIND,
                           CHECK_AGENT_KIND, EXPLORE_KIND, WEB_CHECK_KIND, SYNC_ROUTE_KIND})
_PREFIX_EVENTS = "events"
_PREFIX_READS = "reads"


def ledger_file(month: str, *, kind: str = "") -> Path:
    """The ledger file a ``kind`` lands in for ``month`` (``YYYY-MM``)."""
    prefix = _PREFIX_READS if kind in SIBLING_KINDS else _PREFIX_EVENTS
    return telemetry_dir() / f"{prefix}-{month}.jsonl"


def _file_for(ts: str, kind: str = "") -> Path:
    return ledger_file(ts[:7], kind=kind)


def record(event: UsageEvent) -> None:
    if not enabled():
        return
    try:
        line = (event.to_json() + "\n").encode("utf-8")
        fd = os.open(_file_for(event.ts, event.kind), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except Exception as exc:  # never let telemetry break the caller
        logger.warning(f"telemetry write failed: {type(exc).__name__}: {exc}")


def record_audit(
    entries, *, subject_hint: str | None, bank: str | None, stage: str = "reconcile"
) -> None:
    """One ``audit`` event per ``reconcile_stage3`` audit entry. Never raises.

    G113: a trust-gated supersede or reject is the reconciler passing judgement
    on an extractor's claim — the same kind of signal as a user's inbox answer,
    just automated — and until now it lived only in a return value nothing
    persisted. ``refs`` carries claim ids and the subject slug only. An entry
    whose ``action`` is neither ``supersede``, ``replaced``, ``revised`` (an edited
    conversation's own re-read replacing one of its claims, G104, with its
    reason as an enum) nor ``rejected`` is skipped, not guessed at.
    """
    for entry in entries or ():
        try:
            action = entry.get("action")
            if action in ("supersede", "replaced"):   # G289: `replaced`, a change the words said (every answer yes)
                refs = {
                    "action": action, "subject": subject_hint,
                    "closed": entry.get("closed"), "by": entry.get("by"),
                }
            elif action == "revised":
                # G104: an edited conversation's own re-read replaced one of its claims (the reason is an enum).
                refs = {
                    "action": "revised", "subject": subject_hint,
                    "closed": entry.get("closed"), "by": entry.get("by"), "why": str(entry.get("why") or "revision"),
                    # A claim held under a name with no page yet, dropped from its line (its only record: a promotion
                    # deletes the line).
                    **({"held": True} if entry.get("held") else {}),
                }
            elif action == "rejected":
                refs = {
                    "action": "rejected", "subject": subject_hint,
                    "kept": entry.get("kept"), "dropped": entry.get("dropped"),
                }
            else:
                continue
            record(UsageEvent(kind="audit", stage=stage, bank=bank, invocations=0, billing="free", refs=refs))
        except Exception:  # noqa: BLE001 — a ledger failure never blocks a write
            continue


def record_read(entity_id: str, *, surface: str, bank: str | None, memory_path=None) -> None:
    """One ``read`` event: an entity page was looked at (G124 R11).

    ``refs`` carries the entity id and a surface enum (``app`` — a card opened
    in the companion app; ``mcp`` — ``cicada_recall_detail`` served the page;
    ``mcp-recall`` — ``cicada_recall`` suggested it) and NOTHING else: never
    the query, never the page. The ledger is machine-global and outside the
    bank, so this is the same privacy line the G113 feedback rows draw. An
    empty id is ignored; nothing here can raise into a recall or a card open.

    This is also the one choke point of the read counter (``page_reads``, ruling 70): when the caller names the
    ``memory_path`` the read is counted there too, by the surface's suffix (``-recall`` shown; plain, ``-project`` and
    the app's opened; ``-backlog`` not counted). The counter is a separate store with its own gates - the ledger's
    rail ("nothing learned from it is auto-applied") is untouched.
    """
    if not (entity_id or "").strip():
        return
    record(UsageEvent(
        kind="read", stage="recall", bank=bank, invocations=0, billing="free",
        refs={"entity_id": entity_id, "surface": surface},
    ))
    if memory_path is not None:
        from api.services import page_reads

        page_reads.count(memory_path, entity_id, surface)


#: path -> the ledger file's parsed lines so far. Ledgers are append-only, so a call reads only the bytes added since
#: the last one (a 27 MB ledger was re-parsed whole by every `/consumption/*` read, ~1 s each, 2026-11-09). A file that
#: shrank or whose first bytes changed is parsed again from the top. Process-local and disposable; the events are
#: shared between callers, who only read them.
_PARSED: dict[str, "_ParsedLedger"] = {}
_HEAD_BYTES = 256


class _ParsedLedger:
    __slots__ = ("offset", "head", "events")

    def __init__(self) -> None:
        self.offset = 0
        self.head = b""
        self.events: list[tuple[str, UsageEvent]] = []


_PARSED_LOCK = threading.Lock()


def _parse_lines(raw: bytes, out: list) -> int:
    """Parse ``raw``'s lines into ``out`` as ``(day, event)``; returns the corrupt-line count."""
    bad = 0
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            # Everything that touches a per-event field — not just the
            # parse itself — stays inside this boundary: a validated-but-
            # still-unexpected shape (or a future field access added here)
            # must be counted+skipped like any other corrupt line, never
            # propagate out and 500 every /consumption/* endpoint.
            ev = UsageEvent.from_json(line.decode("utf-8", errors="replace"))
            out.append((ev.ts[:10], ev))
        except (ValueError, TypeError):
            bad += 1
    return bad


def _ledger_events(path: Path) -> list[tuple[str, UsageEvent]]:
    with _PARSED_LOCK:
        try:
            with open(path, "rb") as fh:
                head = fh.read(_HEAD_BYTES)
                size = fh.seek(0, os.SEEK_END)
                slot = _PARSED.get(str(path))
                if slot is None or size < slot.offset or head[:len(slot.head)] != slot.head:
                    slot = _ParsedLedger()
                fh.seek(slot.offset)
                raw = fh.read()
        except OSError:
            return []
        # Only whole lines are kept: a last line another process is still writing is read again once it ends.
        whole = raw[: raw.rfind(b"\n") + 1]
        bad = _parse_lines(whole, slot.events)
        if bad:
            logger.warning(f"telemetry: skipped {bad} corrupt line(s) in {path.name}")
        slot.offset += len(whole)
        slot.head = head
        _PARSED[str(path)] = slot
        tail: list[tuple[str, UsageEvent]] = []
        if raw[len(whole):].strip():
            _parse_lines(raw[len(whole):], tail)   # an unterminated last line still counts (a hand-written ledger)
        return slot.events + tail if tail else list(slot.events)


def read_events(start: date | None = None, end: date | None = None) -> list[UsageEvent]:
    out: list[UsageEvent] = []
    if not enabled():
        return out
    # Both prefixes, month-ordered: a reader sees one ledger even though the
    # `read` kind is filed apart (see ``ledger_file``).
    ledger_dir = telemetry_dir()
    paths = list(ledger_dir.glob(f"{_PREFIX_EVENTS}-*.jsonl")) + list(ledger_dir.glob(f"{_PREFIX_READS}-*.jsonl"))
    lo = start.isoformat() if start else None
    hi = end.isoformat() if end else None
    for path in sorted(paths, key=lambda p: (p.stem.split("-", 1)[1], p.name)):
        month = path.stem.split("-", 1)[1]
        if start and month < start.strftime("%Y-%m"):
            continue
        if end and month > end.strftime("%Y-%m"):
            continue
        for day, ev in _ledger_events(path):
            if (lo and day < lo) or (hi and day > hi):
                continue
            out.append(ev)
    return out


def own_moment(ts: str) -> tuple[str, int | None]:
    """A row's stamp as the person's own day and hour. An unreadable stamp keeps its first ten characters and no hour."""
    try:
        at = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    except (ValueError, OverflowError, OSError):
        return ts[:10], None
    return at.date().isoformat(), at.hour


def read_own_days(start: date | None = None, end: date | None = None) -> list[tuple[str, UsageEvent]]:
    """:func:`read_events` bounded by the person's own days, each row with its day. The files and :func:`read_events` stay
    on the UTC day, so this reads one more on each side; every figure a person reads by day comes through here."""
    rows = read_events(start - timedelta(days=1) if start else None, end + timedelta(days=1) if end else None)
    lo, hi = start.isoformat() if start else "", end.isoformat() if end else "9999"
    return [(day, e) for day, e in ((own_moment(e.ts)[0], e) for e in rows) if lo <= day <= hi]


def _get(obj, key: str, default=0):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def thinking_of(usage) -> int | None:
    """How many of a call's output tokens went to thinking, or ``None`` when the engine did not say: never a 0 of ours.

    ``output_tokens_details.thinking_tokens`` is the Claude API's and Claude Code's own field;
    ``completion_tokens_details.reasoning_tokens`` is the OpenAI shape litellm and every shim here answer in."""
    for details, count in (("output_tokens_details", "thinking_tokens"), ("completion_tokens_details", "reasoning_tokens")):
        value = _get(_get(usage, details, None), count, None)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def usage_from_response(resp) -> dict:
    """Normalize a provider response's ``usage`` to the ledger's four buckets.

    **The rule: ``input_tokens`` is always GROSS** — the whole prompt, with
    ``cache_read_tokens``/``cache_write_tokens`` recorded as a breakdown *of*
    it, never as tokens beside it. That is litellm's own ``Usage`` contract:
    OpenAI/Codex report ``prompt_tokens_details.cached_tokens`` as a subset of
    ``prompt_tokens``, and litellm's Anthropic transformation adds
    ``cache_read_input_tokens`` + ``cache_creation_input_tokens`` *into*
    ``prompt_tokens`` so both shapes agree. ``pricing.estimate_cost`` depends
    on it too: ``litellm.cost_per_token`` subtracts the cache buckets out of
    ``prompt_tokens`` itself, and handing it a pre-netted prompt yields a
    negative input cost.

    Only a *raw* Anthropic SDK usage object (``input_tokens`` with no
    ``prompt_tokens``) genuinely excludes the cache buckets, so that shape —
    and only that shape — is grossed up here.
    """
    usage = getattr(resp, "usage", None)
    details = _get(usage, "prompt_tokens_details", None)
    cost, _source = cost_from_response(resp)
    cache_read = int(_get(details, "cached_tokens", 0) or _get(usage, "cache_read_input_tokens", 0) or 0)
    cache_write = int(_get(usage, "cache_creation_input_tokens", 0) or 0)
    prompt = int(_get(usage, "prompt_tokens", 0) or 0)
    input_tokens = prompt or (int(_get(usage, "input_tokens", 0) or 0) + cache_read + cache_write)
    return {
        "input_tokens": input_tokens,
        "output_tokens": int(_get(usage, "completion_tokens", 0) or _get(usage, "output_tokens", 0) or 0),
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "thinking_tokens": thinking_of(usage),
        "cost_usd": cost,
    }


#: Where an ``llm_call``'s ``cost_usd`` came from, filed as ``refs["cost_source"]`` (an enum, never a figure's text):
#: ``provider`` — the charge the provider reported for this call (OpenRouter's ``usage.cost``, which litellm asks for
#: with ``usage: {"include": true}`` on every OpenRouter request); ``table`` — litellm's estimate from its bundled
#: price table. No source means no figure: unknown, never zero.
COST_SOURCES = ("provider", "table")
_PROVIDER_COST_HEADER = "llm_provider-x-litellm-response-cost"


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def cost_from_response(resp) -> tuple[float | None, str | None]:
    """A call's real cost and its source (``COST_SOURCES``), or ``(None, None)``.

    The provider's own reported charge wins over the table's estimate: it is the money actually billed, and it exists
    for a model litellm's bundled table does not list (an OpenRouter model newer than the installed litellm), where the
    estimate is ``None``. Read from ``usage.cost`` first, then the header litellm files it under."""
    usage = getattr(resp, "usage", None)
    hidden = getattr(resp, "_hidden_params", None) or {}
    reported = _number(_get(usage, "cost", None))
    if reported is None:
        reported = _number(_get(_get(hidden, "additional_headers", None) or {}, _PROVIDER_COST_HEADER, None))
    if reported is not None:
        return reported, "provider"
    estimated = _number(_get(hidden, "response_cost", None))
    if estimated is not None:
        return estimated, "table"
    return None, None


def connection_for_model(model: str) -> tuple[str, str]:
    """Which connection card a model's spend belongs to. The key half is
    ``byok.provider_for_model`` (R-AG11) — one rule with the engine card, so an
    ``xai/…``, ``groq/…`` or ``mistral/…`` call is never billed to OpenAI."""
    m = (model or "").lower()
    if m.startswith("ollama/"):
        return "ollama-local", "free"
    from api.services.connections import byok   # lazy: byok → secrets → auth, and telemetry is imported early

    return f"byok-{byok.provider_for_model(m)}", "usage"


def bank_name(settings) -> str:
    try:
        return settings.memory_path.name
    except Exception:
        return "unknown"

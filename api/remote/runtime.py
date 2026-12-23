"""What one remote tool call does (G135 R-R5, R-R22..R-R29) — transport-free.

`RemoteRuntime.call(connector, tool, arguments)` is the whole behaviour of the
remote connector short of HTTP: the scope check, the Sleep and daily-`ask`
gates, the conversation handle, the ToolContext the shared tool bodies run
under (`api/services/mcp_tools.py` — one implementation for both servers,
R-R2), reply hygiene, and the `remote_call` ledger row. It is sync and blocking
on purpose: `api/remote/app.py` runs it in a worker thread behind a small
limiter, so a burst from a cloud app never starves the backend's event loop,
and a test drives it with no HTTP at all.

The bank is resolved on EVERY call through `get_settings().memory_path`, which
asks `bank_registry` each time — the split-brain rule the stdio server's
`get_memory_path` keeps: never cache a path.

Writes are serialised in this process (R-R28): the worker threads run tool
bodies in parallel, and two concurrent saves would mint the same
`episode_ids.next_episode_id` (max+1 is read-then-write; `markdown_parser.write`
overwrites on a collision) and fight over git's `index.lock`. Reads stay
parallel. The lock covers remote writers only: the app's paste
(`POST /sources/save`) runs in this same process on a different thread, and a
stdio agent in another process — either can still race one of these, e.g. two
load-then-save passes over `sources/url_index.json` losing one update (Task 5
review r1; sharing a lock with the save path is Task 6's). G114's rule, unchanged.
"""
from __future__ import annotations

import contextlib
import re
import secrets
import threading
import time
from collections import OrderedDict
from datetime import date
from pathlib import Path
from urllib.parse import quote
from typing import Callable

from loguru import logger

from api.remote import catalog
from api.services import (bank_binding, demo_guard, handshake, mcp_tools, sensitive_hold, telemetry, tool_contract,
                          write_admission)

HANDLE_RE = re.compile(r"^rc_([a-z0-9]{8})_(\d{4}-\d{2}-\d{2})(?:_([0-9a-f]{8}))?$")
REFERENCE_HEADER = mcp_tools.REFERENCE_HEADER
FENCE_OPEN = mcp_tools.FENCE_OPEN
FENCE_CLOSE = mcp_tools.FENCE_CLOSE
MAX_RESULT_CHARS = 24_000
SOURCES_LIMIT = (3, 1000)
ASK_PER_DAY = 20
CONVERSATION_TTL_S = 24 * 3600
MAX_CONVERSATIONS = 2000

# ``cicada_video_claim`` is a write whose reply carries a provider's titles and channels: it is not
# fenced here as a whole (that would tell the agent to discount Cicada's own instructions in it);
# ``mcp_tools.video_claim`` fences only the per-video lines (G162, M2).

BUSY_TEXT = "Cicada is consolidating memory right now. Nothing was saved. Try again in a few minutes."
DENIED_TEXT = "This connection isn't allowed to do that. The person chooses what it may do in Cicada's settings."
CAPPED_TEXT = "This connection has used today's questions. Try again tomorrow."


def mint_handle(connector_id: str, today: str) -> str:
    """R-R24: a fresh conversation, never resumable."""
    return f"rc_{connector_id}_{today}_{secrets.token_hex(4)}"


def resolve_handle(connector_id: str, raw, today: str) -> str:
    """The caller's own handle, or this connector's day bucket. Another
    connector's handle is never accepted: a caller cannot write into someone
    else's conversation."""
    match = HANDLE_RE.match(str(raw or "").strip())
    if match and match.group(1) == connector_id:
        return match.group(0)
    return f"rc_{connector_id}_{today}"


def strip_unavailable(text: str, available: frozenset[str]) -> str:
    """R12 for replies (R-R22): only the inbox renderers name a tool that is not
    in the caller's own scope — `cicada_resolve_inbox`, and its `skip=true`
    clause. Every other tool name a reply carries is gated at its source."""
    if "cicada_resolve_inbox" in available:
        return text
    kept = [line for line in text.splitlines() if "cicada_resolve_inbox" not in line]
    return "\n".join(kept).replace("; skip=true if unanswered", "")


def cap(text: str, limit: int = MAX_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[… cut here: Cicada sends at most {limit:,} characters per reply]"


#: R-R29: read replies are inert reference data — the one rule both doors keep (G200 A9).
fence = tool_contract.reference


def _fenced(reply: str, available: frozenset[str]) -> mcp_tools.Reply:
    """A read reply fenced whatever its code (fix round, #419: a refusal can carry stored words), its own directions
    outside the markers when the body kept them apart, the whole cut to the reply cap."""
    code, data = getattr(reply, "code", None), getattr(reply, "data", None)
    segments = [(kind, strip_unavailable(part, available)) for kind, part in (getattr(reply, "segments", None) or [])]
    text = fence(strip_unavailable(str(reply), available), segments or None)
    if len(text) > MAX_RESULT_CHARS:
        text = fence(cap(strip_unavailable(str(reply), available)))
    return mcp_tools.Reply(text, code=code, data=data)


class ConversationState:
    """Per-handle skip set and once-per-conversation now-view (R-R24) — what the
    stdio server keeps in two process globals. 24 h TTL, bounded, thread-safe."""

    def __init__(self, *, ttl_s: float = CONVERSATION_TTL_S, cap_items: int = MAX_CONVERSATIONS,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._items: OrderedDict[str, list] = OrderedDict()
        self._ttl, self._cap, self._clock = ttl_s, cap_items, clock
        self._lock = threading.Lock()

    def _entry(self, handle: str) -> list:
        now = self._clock()
        with self._lock:
            for key in [k for k, v in self._items.items() if now - v[0] > self._ttl]:
                del self._items[key]
            entry = self._items.pop(handle, None) or [now, set(), False]
            entry[0] = now
            self._items[handle] = entry
            while len(self._items) > self._cap:
                self._items.popitem(last=False)
            return entry

    def skipped(self, handle: str) -> set[str]:
        return self._entry(handle)[1]

    def hint_sent(self, handle: str) -> bool:
        return self._entry(handle)[2]

    def set_hint_sent(self, handle: str, value: bool) -> None:
        self._entry(handle)[2] = bool(value)


#: Write tools that fetch before they write (a link's metadata): they take the bank's write admission themselves,
#: around the write only, and re-ask the Sleep gate inside it (G183 round 1).
SELF_ADMITTED = frozenset({"cicada_save_url", "cicada_record_watch", "cicada_add_book"})


def _sleep_running() -> bool:
    """Asked inside the bank's write admission for a write (`RemoteRuntime.call`, G183); for a queue-only tool's lease
    judgement (`ToolContext.pages_held`) an answer that may be stale is enough."""
    from api.services import write_admission

    return write_admission.holding()


def _memory_path() -> Path:
    from api.config import get_settings

    return get_settings().memory_path


def _backend_url() -> str:
    from api.config import get_settings

    return f"http://127.0.0.1:{get_settings().port}"


def _backend_headers() -> dict[str, str]:
    from api.services.auth import auth_enabled, get_token

    headers = {"Content-Type": "application/json"}
    if auth_enabled():
        headers["Authorization"] = f"Bearer {get_token()}"
    return headers


ASK_TOP_K_MAX = 12


def _ask_top_k(raw) -> int:
    """Task 5 review r1: the backend's AskRequest 422s a top_k above 50 and
    `mcp_tools.ask` then falls back to `ask_service` with the raw value, so one
    counted ask could pull unbounded context onto the person's plan. Clamp to
    1..12, 6 when it is not a number."""
    try:
        value = int(raw) if raw is not None else 6
    except (TypeError, ValueError, OverflowError):
        value = 6
    return max(1, min(value, ASK_TOP_K_MAX))


def _continue(ctx: mcp_tools.ToolContext, args: dict):
    """G110 slice 4 (owner 2026-12-01): a captured agent session, by id or by topic, with no folder to match."""
    from api.config import get_settings
    from api.services import conversation_find

    return conversation_find.read_text(ctx.memory_path(), root=Path(get_settings().memory_root),
                                       session=args.get("session"), before=args.get("before"),
                                       query=args.get("query"))


_DISPATCH: dict[str, Callable[[mcp_tools.ToolContext, dict], str]] = {
    "cicada_recall": lambda c, a: mcp_tools.recall(c, str(a.get("query") or "")),
    "cicada_open_hub": lambda c, a: mcp_tools.open_hub(c, str(a.get("hub") or "")),
    "cicada_recall_detail": lambda c, a: mcp_tools.recall_detail(c, str(a.get("entity_id") or ""),
                                                                 start=mcp_tools.line_number(a.get("start")),
                                                                 include=a.get("include")),
    "cicada_get_perspective": lambda c, a: mcp_tools.get_perspective(
        c, str(a.get("subject") or ""), a.get("observer"), a.get("context"), bool(a.get("history", False))),
    "cicada_check_nudges": lambda c, a: mcp_tools.check_nudges(c, a.get("topic"), a.get("entity_ids"), a.get("mode")),
    "cicada_sources": lambda c, a: mcp_tools.sources(c, str(a.get("entity_id") or ""), a.get("from_turn"),
                                                     a.get("to_turn")),
    "cicada_search_conversations": lambda c, a: mcp_tools.search_conversations(
        c, str(a.get("query") or ""), a.get("since"), a.get("until"), a.get("source"), a.get("speaker"),
        a.get("limit")),
    "cicada_continue": lambda c, a: _continue(c, a),
    "cicada_timeline": lambda c, a: mcp_tools.timeline(c, a.get("since")),
    "cicada_project": lambda c, a: mcp_tools.project(c, str(a.get("project") or ""), a.get("since"), a.get("tz")),
    "cicada_save_episode": lambda c, a: mcp_tools.save_episode(c, str(a.get("content") or ""), a.get("title")),
    "cicada_write_claim": lambda c, a: mcp_tools.write_claim(
        c, str(a.get("subject") or ""), str(a.get("predicate") or ""), str(a.get("object") or ""),
        a.get("observer") or "agent", a.get("confidence"), a.get("context"), a.get("source_episode"),
        bool(a.get("force_new_entity", False)), a.get("sources"), a.get("evidence"),
        expected_end=a.get("expected_end")),
    "cicada_retract_claim": lambda c, a: mcp_tools.retract_claim(
        c, str(a.get("subject") or ""), str(a.get("claim_id") or ""), str(a.get("reason") or ""),
        a.get("evidence")),
    "cicada_add_source": lambda c, a: mcp_tools.add_source(
        c, str(a.get("subject") or ""), str(a.get("ref") or ""), a.get("predicate"), a.get("access"),
        a.get("kind"), a.get("entity"), bool(a.get("inferred", False)), a.get("evidence")),
    "cicada_change_source": lambda c, a: mcp_tools.change_source(
        c, str(a.get("subject") or ""), str(a.get("ref") or ""), a.get("predicate"), str(a.get("action") or ""),
        a.get("reason"), a.get("new_ref"), a.get("new_predicate"), a.get("access"), a.get("entity")),
    "cicada_save_url": lambda c, a: mcp_tools.save_url(c, str(a.get("url") or ""), a.get("note")),
    "cicada_add_book": lambda c, a: mcp_tools.add_book(c, str(a.get("isbn") or ""), bool(a.get("preview", False))),
    "cicada_note_progress": lambda c, a: mcp_tools.note_progress(
        c, str(a.get("project") or ""), str(a.get("kind") or ""), str(a.get("summary") or ""),
        str(a.get("status") or ""), when=a.get("when"), target=a.get("target"), milestone=a.get("milestone"),
        settles=a.get("settles"), participants=a.get("participants"), evidence=a.get("evidence")),
    "cicada_reminders": lambda c, a: mcp_tools.reminders_today(c, a.get("include"), a.get("you")),
    "cicada_remind": lambda c, a: mcp_tools.remind(
        c, a.get("what"), a.get("when"), a.get("quote"), a.get("repeat"), a.get("held_by"), a.get("close"),
        a.get("outcome"), a.get("move"), every=a.get("every"), until=a.get("until"), count=a.get("count"),
        anchor=a.get("anchor"), ends_on_done=a.get("ends_on_done"), at=a.get("at"),
        before=a.get("before"), about=a.get("about")),
    "cicada_backlog": lambda c, a: mcp_tools.backlog(c, str(a.get("project") or ""), a.get("status"), a.get("item")),
    "cicada_add_backlog_item": lambda c, a: mcp_tools.add_backlog_item(
        c, str(a.get("project") or ""), str(a.get("title") or ""), str(a.get("description") or ""),
        a.get("triage"), a.get("paid")),
    "cicada_add_backlog_note": lambda c, a: mcp_tools.add_backlog_note(
        c, str(a.get("item") or ""), str(a.get("note") or ""), a.get("status")),
    "cicada_create_project": lambda c, a: mcp_tools.create_project(
        c, str(a.get("project") or ""), a.get("description"), a.get("evidence"), a.get("repo"), a.get("reason")),
    "cicada_link_conversation": lambda c, a: mcp_tools.link_conversation(
        c, str(a.get("project") or ""), a.get("episode"), a.get("session"), bool(a.get("remove", False)),
        a.get("reason")),
    "cicada_link_entity": lambda c, a: mcp_tools.link_entity(
        c, str(a.get("project") or ""), str(a.get("entity") or ""), bool(a.get("remove", False)), a.get("reason")),
    "cicada_add_influence": lambda c, a: mcp_tools.add_influence(
        c, str(a.get("project") or ""), a.get("what"), a.get("url"), a.get("how"), a.get("evidence")),
    "cicada_merge_pages": lambda c, a: mcp_tools.merge_pages(
        c, str(a.get("page") or ""), str(a.get("into") or ""), str(a.get("reason") or "")),
    "cicada_undo_join": lambda c, a: mcp_tools.undo_join(c, str(a.get("page") or ""), str(a.get("reason") or "")),
    "cicada_split_page": lambda c, a: mcp_tools.split_page(
        c, str(a.get("page") or ""), str(a.get("reason") or ""), a.get("sentences"), a.get("claims"), None,
        a.get("episodes"), None, a.get("name"), None, bool(a.get("preview", False))),
    "cicada_record_watch": lambda c, a: mcp_tools.record_watch(
        c, str(a.get("url") or ""), str(a.get("summary") or ""), a.get("excerpts"), a.get("chapters"),
        basis=a.get("basis"), engine=a.get("engine"), duration=a.get("duration"), lease_token=a.get("lease_token")),
    "cicada_video_queue": lambda c, a: mcp_tools.video_queue_list(c, a.get("limit")),
    "cicada_video_claim": lambda c, a: mcp_tools.video_claim(c, a.get("limit"), a.get("release")),
    "cicada_reading_queue": lambda c, a: mcp_tools.reading_queue(c, a.get("limit")),
    "cicada_record_read": lambda c, a: mcp_tools.record_read(
        c, str(a.get("url") or ""), str(a.get("outcome") or ""), a.get("summary"), a.get("excerpts"),
        a.get("via"), a.get("note"), a.get("title"), a.get("facts")),
    "cicada_record_check": lambda c, a: mcp_tools.record_check(
        c, str(a.get("item_id") or ""), str(a.get("source") or ""), str(a.get("outcome") or ""),
        a.get("option_key"), a.get("proposed_value"), a.get("quotes"), a.get("summary"), a.get("via")),
    "cicada_resolve_inbox": lambda c, a: mcp_tools.resolve_inbox(
        c, str(a.get("id") or ""), a.get("option_key"), a.get("answer"), bool(a.get("defer", False)), a.get("remind_days"),
        skip=bool(a.get("skip", False)), reject=bool(a.get("reject", False))),
    "cicada_ask_decision": lambda c, a: mcp_tools.ask_decision(
        c, a.get("question"), a.get("options"), a.get("recommend"), a.get("why"), a.get("expires_in_hours"),
        a.get("close"), a.get("outcome")),
    "cicada_ask": lambda c, a: mcp_tools.ask(c, str(a.get("query") or ""), _ask_top_k(a.get("top_k"))),
}


def _writes_bank(tool: str, arguments=None) -> bool:
    """Whether a write tool's call touches a bank file — what the Sleep gate guards.

    Every write tool does, except three. ``cicada_capture_turns`` (ruling 32) is capture,
    the hook's writer: no commit and no Sleep gate. ``cicada_video_claim`` (G162) writes only the
    person's video queue (``$CICADA_HOME``, outside every bank), so a long drain does
    not stall an agent working the queue (a lapsed lease is judged only when Sleep is
    not holding the pages, ``ToolContext.pages_held``). And ``cicada_record_read`` with
    an outcome other than ``read`` (G166): ``needs_login``, ``blocked``, ``not_found``
    and ``failed`` land only in the machine-wide ask store, so a login wall reaches the
    person's app at once even while a cycle runs; a ``read`` writes a page and an
    episode and waits like any other write. The demo gate and the write lock still
    apply to all of them."""
    if tool in ("cicada_video_claim", "cicada_capture_turns"):
        # Ruling 32: a relayed turn is capture, the hook's writer — no commit and no Sleep gate, like a Stop hook.
        return False
    if tool not in ("cicada_record_read", "cicada_record_check"):
        return True
    outcome = str((arguments or {}).get("outcome") or "").strip().lower()
    return outcome == "read" or outcome not in ("needs_login", "blocked", "not_found", "failed")


_SHARED: "RemoteRuntime | None" = None
_SHARED_GUARD = threading.Lock()


def shared() -> "RemoteRuntime":
    """The one runtime this process runs remote calls through — the listener's `/mcp` and `/v1`, and the backend's own
    `/v1` (G213) — so R-R28's one-write-at-a-time lock and the daily `ask` count hold across every door."""
    global _SHARED
    with _SHARED_GUARD:
        if _SHARED is None:
            _SHARED = RemoteRuntime()
        return _SHARED


class RemoteRuntime:
    def __init__(self, *, memory_path: Callable[[], Path] | None = None, backend_url: str | None = None,
                 post: Callable[[str, dict], dict] | None = None,
                 headers: Callable[[], dict[str, str]] | None = None,
                 today: Callable[[], str] | None = None,
                 sleep_running: Callable[[], bool] | None = None) -> None:
        self._memory_path = memory_path or _memory_path
        self._backend_url = backend_url
        self._post = post
        self._headers = headers or _backend_headers
        self._today = today or (lambda: date.today().isoformat())
        self._sleep_running = sleep_running or _sleep_running
        self.conversations = ConversationState()
        self._ask_counts: dict[tuple[str, str], int] = {}
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()  # R-R28: one remote write at a time

    def today(self) -> str:
        """The day a call is bucketed in (injectable for tests); `/v1` mints a relayed conversation's handle with it."""
        return self._today()

    def tool_context(self, connector: catalog.Connector, handle: str,
                     memory_path: Path | None = None, bank_name: str | None = None) -> mcp_tools.ToolContext:
        """``memory_path`` pins the bank for the whole call (G183 round 1): admission, the gate, every write and the
        commit name ONE bank, so a bank switched mid-call is never written. ``bank_name`` is that bank's name: a
        backend POST the call makes (an inbox answer) names it in ``X-Cicada-Bank``, so the backend refuses it —
        nothing written — if the active bank moved meanwhile, rather than answer in the other bank (G183 round 2)."""
        headers = self._headers
        if bank_name is not None:
            def headers() -> dict[str, str]:
                return {**self._headers(), bank_binding.HEADER: quote(bank_name, safe="")}
        return mcp_tools.ToolContext(
            memory_path=(lambda: memory_path) if memory_path is not None else self._memory_path,
            session_id=handle, harness=connector.harness,
            client_name=connector.last_client, skipped_inbox_ids=self.conversations.skipped(handle),
            state_hint_sent=self.conversations.hint_sent(handle), post=self._post, headers=headers,
            backend_url=self._backend_url or _backend_url(), read_surface="remote",
            connector_id=connector.id, available=catalog.tool_names_for(connector.scopes),
            raw_excerpts="sources" in connector.scopes, sources_limit=SOURCES_LIMIT,
            sleep_holding=self._sleep_running, author_override=connector.author,
        )

    def call(self, connector: catalog.Connector, tool: str, arguments: dict | None, *,
             utc_offset_minutes: int | None = None, call_id: str | None = None) -> tuple[str, str]:
        """``utc_offset_minutes`` (ruling 34) is the person's UTC offset when the calling app sent a zone hint with the
        request (``relay_capture.offset_from_meta``); only ``cicada_capture_turns`` reads it."""
        started = time.monotonic()
        writes = tool in catalog.WRITE_TOOLS and _writes_bank(tool, arguments)
        # Resolved ONCE: admitted, gated, written, committed and named to the backend (G183 rounds 1–2).
        memory_path, bank_name = self._resolve_bank()
        # G183: a write holds the bank's write admission from its "busy" answer through its commit, so a Sleep
        # window cannot open in between (R-R27's refusal is then the whole truth for the call). A tool that fetches
        # first (`SELF_ADMITTED`) is gated here on a stale answer and takes the hold itself around its write,
        # asking again there: no admission spans a fetch.
        held = writes and tool not in SELF_ADMITTED
        if writes:
            from api.services import home_move

            if home_move.writes_closed():
                # G132 phase 2 (review of #569): this home is moving (or moved) — no write is admitted here.
                text = mcp_tools.Reply(home_move.closed_text(), code="refused")
                self._record(connector, tool, "busy", text, memory_path, started=started)
                return text, "busy"
        try:
            from api.services import admitted_log

            from api.services import write_trace

            with write_admission.shared(memory_path) if held else contextlib.nullcontext(), \
                    write_trace.calling(call_id), \
                    admitted_log.tracking(memory_path) if writes else contextlib.nullcontext() as track:
                text, status = self._call(connector, tool, arguments, writes, memory_path, bank_name,
                                          utc_offset_minutes=utc_offset_minutes, started=started)
            if writes and status == "ok" and not tool_contract.is_error(getattr(text, "code", None)):
                # G132 phase 2: kept as unofferable — a remote app's write is never replayed through another door.
                admitted_log.record_tool(memory_path, tool=tool, arguments={}, caller={"connector": connector.id},
                                         surface="remote", offerable=False, track=track)
            return text, status
        except write_admission.SleepHolding:
            self._record(connector, tool, "busy", BUSY_TEXT, memory_path, started=started)
            return BUSY_TEXT, "busy"

    def _call(self, connector: catalog.Connector, tool: str, arguments: dict | None,
              writes: bool, memory_path: Path, bank_name: str | None = None, *,
              utc_offset_minutes: int | None = None, started: float | None = None) -> tuple[str, str]:
        today = self._today()
        checked = None
        if tool in catalog.tool_names_for(connector.scopes):
            from api.remote import tools as remote_tools

            # G199: checked once against the schema this connection was shown, as the stdio door does.
            checked = tool_contract.check(tool, remote_tools.REMOTE_TOOLS[tool]["inputSchema"], arguments)
            arguments = checked.arguments
        if checked is None:
            text, status = DENIED_TEXT, "denied"
        elif checked.error:
            text, status = mcp_tools.Reply(checked.error, code="invalid_arguments"), "invalid"
        elif writes and self._sleep_running():
            text, status = BUSY_TEXT, "busy"
        elif tool in catalog.WRITE_TOOLS and demo_guard.is_demo(memory_path):
            # R-CS13: its own status, so the `remote_call` row says why nothing was written.
            text, status = demo_guard.AGENT_REFUSAL, "demo"
        elif tool == "cicada_ask" and not self._take_ask(connector.id, today):
            text, status = CAPPED_TEXT, "capped"
        else:
            try:
                text, status = self._run(connector, tool, dict(arguments or {}), today, memory_path, bank_name,
                                         utc_offset_minutes=utc_offset_minutes), "ok"
            except write_admission.SleepHolding:
                raise   # the window opened during a self-admitted tool's fetch: `call` answers busy
            except Exception as exc:  # noqa: BLE001 — never a stack trace to a cloud app
                logger.warning(f"remote tool {tool} failed for connector {connector.id}: {tool_contract.where(exc)}")
                text, status = tool_contract.failure_text(exc), "error"
        if checked is not None and checked.warnings:
            text = mcp_tools.Reply(tool_contract.with_warnings(str(text), checked.warnings),
                                   code=getattr(text, "code", None), data=getattr(text, "data", None))
        self._record(connector, tool, status, text, memory_path, started=started)
        return text, status

    def _run(self, connector: catalog.Connector, tool: str, args: dict, today: str, memory_path: Path,
             bank_name: str | None = None, *, utc_offset_minutes: int | None = None) -> str:
        if tool == "cicada_handshake":
            primer, meta = handshake.load_or_build(
                memory_path, variant=handshake.REMOTE_VARIANT, tools=catalog.tool_names_for(connector.scopes))
            handshake.record("remote", meta, bank=memory_path.name, harness=connector.harness,
                             client_name=connector.last_client)
            text = primer.replace(handshake.CONVERSATION_SLOT, mint_handle(connector.id, today))
            return sensitive_hold.for_agent(text + self._reading_note(memory_path, connector), memory_path)
        handle = resolve_handle(connector.id, args.get("conversation"), today)
        ctx = self.tool_context(connector, handle, memory_path, bank_name)
        if tool == "cicada_capture_turns":
            from api.services import relay_capture

            with self._write_lock:
                text = relay_capture.capture_turns(ctx, args.get("message"), args.get("previous_reply"),
                                                   app=connector.app, utc_offset_minutes=utc_offset_minutes,
                                                   project=args.get("project"), earlier=args.get("earlier"))
        elif tool in catalog.WRITE_TOOLS:
            with self._write_lock:
                text = _DISPATCH[tool](ctx, args)
        else:
            text = _DISPATCH[tool](ctx, args)
        self.conversations.set_hint_sent(handle, ctx.state_hint_sent)
        text = sensitive_hold.for_agent(text, memory_path)      # before the fence and the reply cap cut it
        if tool in catalog.READ_TOOLS:
            text = _fenced(text, ctx.available or frozenset())
        return text

    def _resolve_bank(self) -> tuple[Path, str | None]:
        """The call's bank and its name, from ONE registry read — the active bank (or this context's pin), the way a
        request is pinned. A runtime given its own ``memory_path`` (a test's) has no name to send."""
        if self._memory_path is not _memory_path:
            return self._memory_path(), None
        from api.config import get_settings
        from api.services import bank_registry

        root = get_settings().memory_root
        pin = bank_registry.pinned_bank()
        if pin is not None and pin.root == Path(root):
            return pin.path, pin.name
        name, path = bank_registry.current_active(root)
        return path, name

    def _reading_note(self, memory_path: Path, connector: catalog.Connector) -> str:
        """G166: one per-request sentence after the primer when links wait for an
        agent — only for a connection that can read the queue, only while agent
        reading is on, never cached with the primer. It names the record tool only
        where the connection holds it (R12)."""
        tools = catalog.tool_names_for(connector.scopes)
        if "cicada_reading_queue" not in tools:
            return ""
        try:
            from api.services import hook_recall, recall_text

            waiting = hook_recall.waiting_links(memory_path, include_words_origin="cicada_sources" in tools)
            if waiting <= 0:
                return ""
            return "\n\n" + recall_text.reading_line(waiting, record="cicada_record_read" in tools)
        except Exception:  # noqa: BLE001 — a primer is never worth a failed connect
            return ""

    def _take_ask(self, connector_id: str, today: str) -> bool:
        with self._lock:
            self._ask_counts = {k: v for k, v in self._ask_counts.items() if k[1] == today}
            used = self._ask_counts.get((connector_id, today), 0)
            if used >= ASK_PER_DAY:
                return False
            self._ask_counts[(connector_id, today)] = used + 1
            return True

    def _record(self, connector: catalog.Connector, tool: str, status: str, text: str,
                memory_path: Path | None = None, *, started: float | None = None) -> None:
        """One `remote_call` ledger row — ids and enums only (the telemetry
        rule): never the arguments, never the reply. A tool name the client
        made up is recorded as `unknown`, not echoed."""
        try:
            telemetry.record(telemetry.UsageEvent(
                kind="remote_call", stage="remote", connection=None, engine=None, model=None,
                bank=(memory_path or self._memory_path()).name, billing="free", invocations=0,
                # mcp_speed (2026-12-02): how long the call took in Cicada, the client's own steps not included.
                duration_ms=round((time.monotonic() - started) * 1000) if started is not None else None,
                refs={"connector_id": connector.id, "harness": connector.harness,
                      "tool": tool if tool in catalog.TOOL_SCOPE else "unknown",
                      "status": status, "bytes_out": len(text.encode("utf-8"))},
            ))
        except Exception:  # noqa: BLE001 — the ledger never blocks a call
            pass

"""Inbound capture connectors — webhooks that stage episodes/media without
going through MCP or the companion app's own upload flow.

Four today: the Telegram webhook (parse+route logic in
``api/services/telegram_capture.py``; this router is only the token gate +
HTTP surface), the G105 session-capture endpoint the harness's Stop hook
posts to (``api/services/transcript_capture.py`` does the validation, the
extraction and the write), the per-turn capture endpoint Cursor's and Gemini
CLI's hooks post to (``POST /capture/turn``, ``api/services/turn_capture.py``),
and the G149 recall hooks' read,
``POST /capture/hook-context`` (``api/services/hook_recall.py``).
"""

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import os
import re
import secrets as _secrets_mod
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from loguru import logger
from pydantic import BaseModel, Field, model_validator

from api.config import Settings, get_settings
from api.services import (
    agent_memory_notes, awake_read, bank_registry, continuity_sessions, demo_guard, episode_ids, harness_integrations,
    hook_recall, search_index, write_admission,
)
from api.services.telegram_capture import (
    TELEGRAM_WEBHOOK_SECRET_ENV,
    ensure_webhook_secret,
    ingest_telegram_update,
)
from api.services import turn_capture as turn_capture_mod, private_store
from api.services.transcript_capture import capture_posted, capture_transcript
from api.services import reminder_hook, reminder_heard, window_capture
from api.services import sensitive_hold, sensitive_titles

router = APIRouter()


def refuse_capture_into_demo(settings: Settings = Depends(get_settings)) -> None:
    """G141 capture-side track (R-CS15): a route dependency that answers ``409``
    with :data:`demo_guard.REFUSAL` while the ACTIVE bank is a demo bank.

    Route-level, so FastAPI solves it before the body is validated and before
    the handler runs (checked on 0.135.3): FastAPI has already read the body,
    but a folder batch or an upload is refused before any of it is staged.
    Every POST/PUT under ``/capture/`` and ``/sources/`` carries it unless
    ``test_demo_capture_routes.HANDLED_ELSEWHERE`` names why not — the Stop
    hook redirects, Telegram replies, the intake checks its target bank."""
    if demo_guard.is_demo(settings.memory_path):
        raise HTTPException(status_code=409, detail=demo_guard.REFUSAL)


# "attempt once" — this endpoint is hit on every message forwarded to the
# bot; an unconfigured secret must not retry auto-provisioning (or spam a
# fallback warning) on every single request.
_attempted_webhook_secret_setup = False


def _configured_webhook_secret() -> str:
    return (os.environ.get(TELEGRAM_WEBHOOK_SECRET_ENV) or "").strip()


@router.post("/capture/telegram")
async def capture_telegram(
    update: dict,
    settings: Settings = Depends(get_settings),
    x_telegram_bot_api_secret_token: str | None = Header(
        default=None, alias="X-Telegram-Bot-Api-Secret-Token"
    ),
):
    """Telegram Bot API webhook target.

    To activate:

    1. Create a bot via `@BotFather` on Telegram (`/newbot`), copy the token
       it gives you.
    2. Set ``CICADA_TELEGRAM_BOT_TOKEN=<token>`` (e.g. in ``api/.env``) and
       restart the backend — until it's set this endpoint always 503s.
    3. Point that bot's webhook at this endpoint (needs a public HTTPS URL
       reaching this backend, e.g. a tunnel — Cicada does not manage the
       tunnel or poll Telegram itself, only this webhook receiver):

       ``curl "https://api.telegram.org/bot<token>/setWebhook?url=<your-public-url>/capture/telegram"``

    That's it — **the secure path is automatic (G57), not opt-in.** The
    first request that arrives with no ``CICADA_TELEGRAM_WEBHOOK_SECRET``
    configured triggers ``telegram_capture.ensure_webhook_secret``: it
    generates a random secret, asks Telegram (via ``getWebhookInfo``) what
    URL is currently registered, and RE-registers that same URL with the new
    ``secret_token`` via ``setWebhook`` — from the NEXT request on, every
    call is verified against Telegram's ``X-Telegram-Bot-Api-Secret-Token``
    header (constant-time compare) and rejected with 403 otherwise. Only on
    success is the secret persisted; this is the only unauthenticated write
    path into memory (Telegram's own servers can't send our bearer header),
    so "bot token configured" alone was never proof the caller really is
    Telegram. If auto-provisioning fails for any reason (no webhook
    registered yet, no network, a Telegram API error), the endpoint falls
    back to today's behavior — gated only by the bot token being configured
    — with a loud one-time warning naming the risk, so a working bot is
    never locked out by this.

    Then forward or send any message to the bot: a message containing a URL
    is saved as media (``origin: telegram``); anything else is staged as an
    episode (``origin: telegram``, ``processed: false``) for the next Sleep
    cycle.

    The response doubles as the bot's reply: when there is something to
    acknowledge it carries ``method: sendMessage`` so Telegram echoes
    "Saved with note: …" back into the chat.
    """
    if not settings.telegram_enabled:
        raise HTTPException(status_code=503, detail="telegram not configured")

    configured_secret = _configured_webhook_secret()
    if configured_secret:
        supplied = (x_telegram_bot_api_secret_token or "").strip()
        if not supplied or not _secrets_mod.compare_digest(
            supplied.encode("utf-8"), configured_secret.encode("utf-8")
        ):
            raise HTTPException(status_code=403, detail="invalid telegram webhook secret")
    else:
        # No secret configured yet — try ONCE to make the secure path the
        # default automatically (G57 / Devin PR #24 finding 5) rather than
        # silently keeping an unauthenticated endpoint as the happy path.
        # Either way, THIS request (which necessarily predates any
        # provisioning that just happened — Telegram doesn't know about the
        # secret yet for a call already in flight) is still processed
        # normally: enforcement begins on the next request, so a working bot
        # is never locked out mid-conversation.
        global _attempted_webhook_secret_setup
        if not _attempted_webhook_secret_setup:
            _attempted_webhook_secret_setup = True
            provisioned, detail = await ensure_webhook_secret(settings.telegram_bot_token)
            if provisioned:
                logger.info(
                    f"Auto-provisioned {TELEGRAM_WEBHOOK_SECRET_ENV} and registered it with "
                    "Telegram's setWebhook: every request from here on is verified."
                )
            else:
                logger.warning(
                    f"POST /capture/telegram has no {TELEGRAM_WEBHOOK_SECRET_ENV} configured, "
                    f"and auto-provisioning it failed ({detail}): any caller who can reach "
                    "this URL can write to memory until a secret_token is registered."
                )

    result = await ingest_telegram_update(settings.memory_path, update)

    # Telegram executes a `method` returned in the webhook RESPONSE body, so the
    # bot can answer without an outgoing HTTP call and without the bot token
    # ever entering this process's request path (G71 §1).
    ack = result.get("ack")
    chat_id = result.get("chat_id")
    if ack and chat_id is not None:
        return {**result, "method": "sendMessage", "chat_id": chat_id, "text": ack}
    return result


#: How long a session-capture route waits for its writer before it answers ``202 accepted`` and lets the write finish
#: on its own (2026-10-29). The Stop hook gives up after ``TIMEOUT_S`` (3 s); a capture is usually done in well under a
#: second, but a long transcript read while other sessions, a notes sweep or Sleep share the process took 3-9 s, and
#: the hook then logged an error for a capture that landed a moment later. The writer is the same either way — same
#: lock, same find-or-create, same refusals — only the answer stops waiting for it.
CAPTURE_ANSWER_S = 2.0
#: Writes that outlived their answer, held so the event loop keeps a reference until they finish.
_LATE_WRITES: set = set()


async def answer_within(work, landed, budget: float | None = None):
    """Run ``work`` (blocking) off the event loop; its result when it finishes within ``budget`` seconds, else ``None``
    — and then, when it does finish, ``landed(result)`` runs on the loop for a write that was not refused (the step a
    route takes after a write: the awake read's queue). Never cancels the write: a request the client dropped still
    finishes, and so does one that answered ``accepted``."""
    budget = CAPTURE_ANSWER_S if budget is None else budget
    task = asyncio.ensure_future(asyncio.to_thread(work))

    def late(t: asyncio.Task) -> None:
        _LATE_WRITES.discard(t)
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            logger.warning(f"capture: a write that answered accepted failed: {type(exc).__name__}")
            return
        result = t.result()
        if result.status == "refused":
            logger.info(f"capture: a write that answered accepted was refused: {result.reason}")
            return
        try:
            landed(result)
        except Exception as e:  # noqa: BLE001 - the write is done; what follows it never takes it back
            logger.warning(f"capture: after a late write: {type(e).__name__}")

    try:
        done, _ = await asyncio.wait({task}, timeout=budget)
    except asyncio.CancelledError:
        _LATE_WRITES.add(task)
        task.add_done_callback(late)
        raise
    if task in done:
        return task.result()
    _LATE_WRITES.add(task)
    task.add_done_callback(late)
    return None


def _after_write(memory_path, target, req, settings):
    """What a session-capture route does once its writer returned a write that was not refused — at once, or later
    for one that answered ``accepted``: name a demo redirect in the log and queue the awake read."""
    def landed(result) -> None:
        if target is not None and target.redirected_from:
            logger.info(f"capture: the demo bank is open: saved the {req.harness} session into '{target.name}'")
        awake_read.after_capture(memory_path, result.episode_id, status=result.status, settings=settings,
                                 hook_event=req.hook_event)
        awake_read.queue_follow(memory_path, result.episode_id, status=result.status)   # G251
    return landed


def accepted(*, bank: str | None, redirected_from: str | None, bank_id: str | None = None):
    """``202``: the capture is being written and was not done within :data:`CAPTURE_ANSWER_S`. Nothing is lost by not
    waiting — the next Stop re-sends the whole session and is idempotent."""
    from fastapi.responses import JSONResponse

    body = {"status": "accepted", "episodeId": None, "turnsUser": None, "turnsAssistant": None, "summary": None,
            "bank": bank, "redirectedFrom": redirected_from}
    if bank_id is not None:
        body["bankId"] = bank_id
    return JSONResponse(status_code=202, content=body)


class TranscriptCaptureRequest(BaseModel):
    """What the Stop hook forwards — harness stdin plus D2's git observation.
    Snake_case on purpose: the sender is a stdlib
    script, not the app."""

    harness: Literal["claude-code", "codex", "antigravity"]
    session_id: str
    transcript_path: str
    cwd: str | None = None
    # Stop, or a PreCompact/SessionEnd flush (G110 gate A); free text on the
    # wire (never refused: a capture must not fail on it), an enum in the ledger.
    hook_event: str | None = None
    # Round 4 C1: the Stop hook's `effort.level` for the reply it fired after —
    # validated by the capture writer (`agent_turns.clean_effort`), unknown dropped.
    effort: str | None = Field(default=None, max_length=32)
    # D2: plain hook-observed git values; only parsed/hashed, never opened.
    workspace: Any = None
    # G228, additive: the app that launched the harness (T3 Code), read by the hook from its own ancestors. Free text
    # on the wire — an unknown value is dropped by the writer, never a refused capture.
    host: str | None = Field(default=None, max_length=32)


def transcript_job(req: "TranscriptCaptureRequest", settings: Settings):
    """The one writer of a ``/capture/transcript`` request, as ``(target, memory_path, work, landed)``: the bank a capture
    goes to now (the demo is never one, R-CS12), the blocking write (``work()`` returns a ``CaptureResult``) and the step
    after a write that was not refused (``landed(result)``). The route runs it behind :func:`answer_within`; the
    backend's own spool drain (``local_spool``) runs it in a worker thread, so a session the hook kept while this backend
    was away is written by the same function the live request is, not a second way to open a transcript."""
    target = bank_registry.capture_bank(settings.memory_root)
    # No real bank to fall back to: the service is handed the demo path and
    # refuses it unread, so the refusal lands in the ledger like any other.
    memory_path = target.path if target is not None else settings.memory_path

    def _capture():
        return capture_transcript(
            memory_path,
            harness=req.harness,
            session_id=req.session_id,
            transcript_path=req.transcript_path,
            cwd=req.cwd,
            keep_assistant=settings.capture_assistant_replies,
            bank=memory_path.name,
            effort=req.effort,
            hook_event=req.hook_event,
            workspace=req.workspace,
            host=req.host,
            # G110: the continuity registry's every-bank guard needs the root and
            # every configured bank — resolved once, off the event loop.
            bank_paths=continuity_sessions.bank_paths_for(settings.memory_root),
        )

    return target, memory_path, _capture, _after_write(memory_path, target, req, settings)


def _turn_time(memory_root, harness: str, session_id: str, events: dict) -> None:
    """Ruling 119 (2): keep when a session's turn ended, or when it was last seen going, so a project's page says it is at
    work only while it is. A time only; a failure costs nothing (`continuity_sessions.apply` never raises)."""
    target = bank_registry.capture_bank(memory_root)
    if target is not None:
        continuity_sessions.apply(target.path, bank_paths=continuity_sessions.bank_paths_for(memory_root), harness=harness,
                                  session_id=session_id, events=events, deadline=None)


def _ending(work, req, settings: Settings):
    """``work`` with the turn's end kept first, when this capture is one: before the transcript is read, so a new
    prompt sent meanwhile is newer than the end. A resend (``bank_id``) is of a turn long over and says nothing."""
    if req.hook_event not in continuity_sessions.TURN_END_EVENTS or getattr(req, "bank_id", None):
        return work
    at = episode_ids.utc_now_iso()

    def run():
        _turn_time(settings.memory_root, req.harness, req.session_id, {"ended_at": at})
        return work()
    return run


@router.post("/capture/transcript")
async def capture_transcript_endpoint(
    req: TranscriptCaptureRequest,
    settings: Settings = Depends(get_settings),
):
    """G105: deterministic session capture from the harness's Stop hook.

    Bearer-authed like every other write path — the hook reads
    ``~/.cicada/api_token`` (the file the app and MCP server already use), so
    nothing is added to ``auth._STATIC_OPEN_PATHS``. The backend, not the
    hook, opens the transcript (R2): the path is validated against the
    harness root before a byte is read, and a refusal is a 400 carrying the
    enum reason plus a ledger row, never a partial write. One episode per
    session, updated in place on every later firing (R3); ``status`` says
    which of ``created | updated | unchanged | metadata | superseded | empty`` happened. Runs the
    read + parse off the event loop — an 85 MB transcript takes real time
    and must not stall SSE or the app.

    G141 capture-side track (R-CS12): the demo bank is never the target. While
    it is open, the session is saved into the real bank left most recently
    (``bank_registry.capture_bank``) and the response names it — ``bank`` and
    ``redirectedFrom`` — so the hook's log says where it went; with no real
    bank to choose, ``409`` and nothing is read. Every Stop re-captures the
    whole session, so the first reply after switching back saves it in full.
    """
    target, memory_path, _capture, _landed = transcript_job(req, settings)
    result = await answer_within(_ending(_capture, req, settings), _landed)
    if result is None:
        return accepted(bank=target.name if target is not None else None,
                        redirected_from=target.redirected_from if target is not None else None)
    if target is None or result.status == "refused":
        if target is None or result.reason == "demo_bank":
            raise HTTPException(status_code=409, detail=demo_guard.HOOK_REFUSAL)
        raise HTTPException(status_code=400, detail=result.reason)
    _landed(result)
    return {
        "status": result.status,
        "episodeId": result.episode_id,
        "turnsUser": result.turns_user,
        "turnsAssistant": result.turns_assistant,
        "summary": result.summary,
        "bank": target.name,
        "redirectedFrom": target.redirected_from,
    }


class SessionCaptureRequest(BaseModel):
    """A harness session read on the machine where it lives, by Cicada's own extractor (G181 phase 2, owner ruling
    2): what the extractor kept, never a path. Snake_case: the sender is the Stop hook."""

    harness: Literal["claude-code", "codex", "antigravity"]
    session_id: str = Field(..., min_length=1, max_length=200)
    conversation: dict
    transcript_bytes: int = Field(..., ge=0)
    transcript_size: int = Field(..., ge=0)
    cwd: str | None = Field(None, max_length=4096)
    hook_event: str | None = Field(None, max_length=64)
    effort: str | None = Field(default=None, max_length=32)
    workspace: Any = None
    #: Ruling 34 (2026-10-22), additive: the client's UTC offset in minutes at the conversation's first turn (east
    #: positive), so a new episode's id carries the person's day, not this server's. Absent: this server's zone.
    utc_offset_minutes: int | None = Field(None, ge=-episode_ids.MAX_UTC_OFFSET_MINUTES,
                                           le=episode_ids.MAX_UTC_OFFSET_MINUTES)
    #: G202 (D1), additive: a spooled resend names the bank it was captured for (the ``bankId`` an earlier answer
    #: gave); when no bank of this server's memory has that id it is refused (409 ``bank_mismatch``) and the client
    #: holds it for its own memory. Absent (every live post): filed where a capture goes now, as before.
    bank_id: str | None = Field(None, max_length=128)
    #: G228, additive: the app that launched the harness on the client (an unknown value is dropped).
    host: str | None = Field(None, max_length=32)
    #: B3, additive: what else this device still holds and has not sent (``{waiting, held, rejected}``, counts only),
    #: said with every post it makes so the home can tell a quiet machine from one that cannot reach it.
    unsent: dict | None = None


def _filed_in(settings: Settings, target, claimed: str | None) -> str | None:
    """The id of the bank a capture is filed in (the demo redirect counts: the id is the bank written).

    A resend names the bank its client last heard this address file in (G202, D1). It is refused —
    ``bank_binding.BankMismatch``, 409 ``bank_mismatch``, nothing read or written — only when that id is no bank of
    this server's memory: the address now leads to another memory. A bank switch on this server is the person's own
    move, and the resend is filed where a live capture of the same session goes now, so a session is never split
    between the bank it started in and the one it continues in (G104; review of #408)."""
    from api.services import bank_binding

    filed = bank_registry.bank_id(settings.memory_root, target.name) if target is not None else None
    if claimed and claimed != filed and claimed not in bank_registry.bank_ids(settings.memory_root):
        raise bank_binding.BankMismatch()
    return filed

@router.post("/capture/session")
async def capture_session_endpoint(req: SessionCaptureRequest, request: Request,
                                   settings: Settings = Depends(get_settings)):
    """G181 phase 2: a Claude Code or Codex session from another machine. The transcript was read there, by Cicada's
    own extractor (the transcript rail, amended by owner ruling 2, 2026-10-16); the backend opens nothing, re-checks
    what arrived and writes it with ``/capture/transcript``'s writer (``transcript_capture.capture_posted``): one
    episode per session, ids minted here, the same demo redirect and answers. The device that signed the post
    (its token, ``request.state.device``) is recorded on the episode."""
    target = bank_registry.capture_bank(settings.memory_root)
    filed = _filed_in(settings, target, req.bank_id)
    memory_path = target.path if target is not None else settings.memory_path
    device = getattr(request.state, "device", None)
    if device is not None and req.unsent is not None:
        from api.services import device_unsent

        try:
            await asyncio.to_thread(device_unsent.record, device.id, req.unsent)
        except Exception as exc:  # noqa: BLE001 — a count is never worth a refused capture
            logger.info(f"capture: unsent counts not kept ({type(exc).__name__})")

    def _capture():
        return capture_posted(
            memory_path, harness=req.harness, session_id=req.session_id, conversation=req.conversation,
            transcript_bytes=req.transcript_bytes, transcript_size=req.transcript_size, cwd=req.cwd,
            keep_assistant=settings.capture_assistant_replies, bank=memory_path.name, effort=req.effort,
            hook_event=req.hook_event, workspace=req.workspace,
            bank_paths=continuity_sessions.bank_paths_for(settings.memory_root),
            device=device.id if device is not None else None, utc_offset_minutes=req.utc_offset_minutes,
            host=req.host)

    _landed = _after_write(memory_path, target, req, settings)
    result = await answer_within(_ending(_capture, req, settings), _landed)
    if result is None:
        return accepted(bank=target.name if target is not None else None, bank_id=filed,
                        redirected_from=target.redirected_from if target is not None else None)
    if target is None or result.status == "refused":
        if target is None or result.reason == "demo_bank":
            raise HTTPException(status_code=409, detail=demo_guard.HOOK_REFUSAL)
        raise HTTPException(status_code=400, detail=result.reason)
    _landed(result)
    return {"status": result.status, "episodeId": result.episode_id, "turnsUser": result.turns_user,
            "turnsAssistant": result.turns_assistant, "summary": result.summary, "bank": target.name,
            "bankId": filed, "redirectedFrom": target.redirected_from}


class PostedTurn(BaseModel):
    speaker: Literal["user", "assistant"]
    # The hook trims to this before posting; the writer keeps ≤16k/≤2k after cleaning.
    text: str = Field(..., max_length=turn_capture_mod.TEXT_MAX_CHARS)


class TurnCaptureRequest(BaseModel):
    """What a per-turn capture hook forwards (Cursor's ``beforeSubmitPrompt`` /
    ``afterAgentResponse``, Gemini CLI's ``AfterAgent``): the turn's own words
    from the harness's stdin, never a path. Snake_case: the sender is a stdlib
    script."""

    harness: Literal[*turn_capture_mod.HARNESSES]
    session_id: str = Field(..., min_length=1, max_length=200)
    messages: list[PostedTurn] = Field(..., min_length=1, max_length=2)
    turn_id: str | None = Field(None, max_length=128)
    retry: bool = False
    model: str | None = Field(None, max_length=200)
    cwd: str | None = Field(None, max_length=4096)
    hook_event: str | None = Field(None, max_length=64)
    #: Ruling 34 (2026-10-22), additive: the client's UTC offset in minutes at the conversation's first turn (east
    #: positive), so a new episode's id carries the person's day, not this server's. Absent: this server's zone.
    utc_offset_minutes: int | None = Field(None, ge=-episode_ids.MAX_UTC_OFFSET_MINUTES,
                                           le=episode_ids.MAX_UTC_OFFSET_MINUTES)
    #: G202 (D1), additive: a spooled resend names the bank it was captured for (the ``bankId`` an earlier answer
    #: gave); when no bank of this server's memory has that id it is refused (409 ``bank_mismatch``) and the client
    #: holds it for its own memory. Absent (every live post): filed where a capture goes now, as before.
    bank_id: str | None = Field(None, max_length=128)
    #: G228, additive: the app that launched the harness (T3 Code driving Cursor); an unknown value is dropped.
    host: str | None = Field(None, max_length=32)


@router.post("/capture/turn")
async def capture_turn_endpoint(req: TurnCaptureRequest, request: Request,
                                settings: Settings = Depends(get_settings)):
    """Capture-everywhere: a harness whose hook carries each turn's text (Cursor,
    Gemini CLI) instead of a transcript path. Bearer-authed like
    ``/capture/transcript``, the same one-episode-per-session write
    (``turn_capture``), and the same demo rule: while the demo bank is open the
    turn is saved into the real bank left most recently and the response names
    it; with no real bank, ``409`` and nothing is written."""
    target = bank_registry.capture_bank(settings.memory_root)
    filed = _filed_in(settings, target, req.bank_id)
    memory_path = target.path if target is not None else settings.memory_path

    def _capture():
        return turn_capture_mod.capture_turns(
            memory_path, harness=req.harness, session_id=req.session_id,
            turns=[turn_capture_mod.Posted(t.speaker, t.text) for t in req.messages],
            turn_id=req.turn_id, retry=req.retry, model=req.model, cwd=req.cwd,
            keep_assistant=settings.capture_assistant_replies, bank=memory_path.name,
            bank_paths=continuity_sessions.bank_paths_for(settings.memory_root), hook_event=req.hook_event,
            utc_offset_minutes=req.utc_offset_minutes, host=req.host,
            device=getattr(getattr(request.state, "device", None), "id", None))

    result = await asyncio.to_thread(_capture)
    if target is None or result.status == "refused":
        if target is None or result.reason == "demo_bank":
            raise HTTPException(status_code=409, detail=demo_guard.HOOK_REFUSAL)
        raise HTTPException(status_code=400, detail=result.reason)
    if target.redirected_from:
        logger.info(f"capture: the demo bank is open: saved the {req.harness} turn into '{target.name}'")
    awake_read.after_capture(memory_path, result.episode_id, status=result.status, settings=settings,
                             hook_event=req.hook_event)
    awake_read.queue_follow(memory_path, result.episode_id, status=result.status)   # G251
    if result.status in ("created", "updated") and window_capture.app_of(req.harness) is not None:
        # G272 slice d: a "remind me" typed into an AI app's window, where no hook runs: the same no-model rule, filed
        # as the turn lands; its commit runs after the answer.
        heard = await asyncio.to_thread(reminder_heard.from_window, memory_path, harness=req.harness,
                                        session_id=req.session_id, turns=req.messages, turn_id=req.turn_id)
        if heard:
            asyncio.get_running_loop().run_in_executor(
                None, lambda: reminder_heard.commit(memory_path, heard, trigger=f"capture/{req.harness}",
                                                    session=req.session_id))
    return {"status": result.status, "episodeId": result.episode_id, "turnsUser": result.turns_user,
            "turnsAssistant": result.turns_assistant, "bank": target.name, "bankId": filed,
            "redirectedFrom": target.redirected_from}


class HookContextRequest(BaseModel):
    """What the recall hook forwards (G149): the harness's own stdin fields.
    Snake_case like ``TranscriptCaptureRequest``, because the sender is a stdlib
    script. The prompt rides in this JSON body and nowhere else, never a query
    string, so uvicorn's access line can never hold it (G136 R22, R-H1).

    G110 slice 1a: ``cwd`` is now the folder a continuity block is matched on —
    an exact string, never logged, never stored (the registry keeps its hash).
    ``source`` is the harness's SessionStart kind; it is ``Any`` so a value a
    newer harness invents still answers 200 (normalized in the handler)."""

    #: Ruling 119 (2): ``turn_interrupted``, ``turn_failed`` and ``at_work`` carry the harness and the session id and
    #: nothing else; the time is when they arrive.
    event: Literal["session_start", "user_prompt_submit", "turn_interrupted", "turn_failed", "at_work"]
    harness: Literal[*continuity_sessions.HARNESSES]
    session_id: str = Field(..., min_length=1, max_length=200)
    cwd: str | None = Field(None, max_length=4096)
    prompt: str | None = Field(None, max_length=hook_recall.PROMPT_MAX_CHARS)
    model: str | None = Field(None, max_length=200)
    source: Any = None
    workspace: Any = None

    @model_validator(mode="after")
    def supported_event(self):
        adapter = harness_integrations.LOCAL.get(self.harness)
        if adapter and self.event not in adapter.EVENTS:
            raise ValueError("Event unsupported by this startup integration")
        return self


@router.post("/capture/hook-context")
async def hook_context_endpoint(req: HookContextRequest, settings: Settings = Depends(get_settings)):
    """G149: what a harness's SessionStart / UserPromptSubmit hook puts in front
    of the model. Engine-free and read-only; ``additionalContext: null`` when
    there is nothing worth saying, so a miss costs zero tokens.

    Bearer-authed like ``/capture/transcript``. Never gated by
    ``refuse_capture_into_demo``: it writes nothing, and it reads the bank a
    capture would write into (``bank_registry.capture_bank``), the real bank
    left most recently while the demo is open, nothing when there is none
    (R-H16). One write rides it (G272): a "remind me" the person typed is filed
    by a no-model rule into that same capture bank after the note is built,
    and committed after the answer (``reminder_hook``). The work runs off the event loop under a hard budget, 300 ms for a
    prompt and 800 ms for the primer; past it the answer is ``timeout`` with no
    note (R-H6). The session's window is updated only when an answer actually
    came back (R-H7). Nothing here logs the prompt: a failure is logged by its
    class name alone (K9, R-H10).

    A hook on this machine asks the backend's own recall process first (``hook_server``, its own interpreter and event
    loop, so the app's polling and the captures never eat the budget); this route is the door it falls back to, and the
    one a hook on another machine uses."""
    return await hook_context_answer(req, settings.memory_root)


#: When a finished note must have been checked, counted from the event's arrival: just before the hook's own client stops
#: waiting (0.9 s, `api/hooks/recall.py`), so a slow machine loses no note it would have got. Past it the note is dropped,
#: never sent unchecked.
HOLD_NOTE_BY_S = 0.85


async def _held_note(note: str, memory_root, bank: str | None, *, spent_s: float = 0.0) -> str | None:
    """The finished note as an agent may read it (``sensitive_hold.for_agent``): the one place every part of it, a late
    note's kept part and a reminder's line included, passes on its way out."""
    def held() -> str | None:
        path = bank_registry.bank_dir(memory_root, bank) if bank else None
        if path is None:
            target = bank_registry.capture_bank(memory_root)
            path = target.path if target is not None else None
        return sensitive_hold.for_agent(note, path) if path is not None else note

    try:
        return await asyncio.wait_for(asyncio.to_thread(held), timeout=max(0.05, HOLD_NOTE_BY_S - spent_s))
    except Exception as exc:  # noqa: BLE001 - closed: a note nobody could check is not sent
        logger.warning(f"hook-context: a note was not checked in time ({type(exc).__name__})")
        return None


async def hook_context_answer(req: HookContextRequest, memory_root, *, catch_up_later=None) -> dict:
    """The body of ``POST /capture/hook-context``, shared by the backend's route and the recall process
    (``api.hook_server``). ``catch_up_later``: takes the banks whose index the note found stale, once the answer is built, never beside
    it (the recall process, whose one job is this answer)."""
    started = time.perf_counter()
    arrived = episode_ids.utc_now_iso()   # G110: the event's own time, before any work
    if req.event in ("turn_interrupted", "turn_failed", "at_work"):
        going = req.event == "at_work"
        await asyncio.to_thread(_turn_time, memory_root, req.harness, req.session_id,
                                {"seen_at" if going else "ended_at": arrived})
        return {"additionalContext": None, "injected": [], "reason": "at_work" if going else "turn_over", "shown": None,
                "latencyMs": int((time.perf_counter() - started) * 1000)}
    source = req.source if isinstance(req.source, str) and req.source in hook_recall.SESSION_SOURCES else None
    budget = hook_recall.PRIMER_BUDGET_S if req.event == "session_start" else hook_recall.PROMPT_BUDGET_S
    # The note aims a little before the wait gives up: its answer still has to come back from the thread to this loop.
    deadline = time.monotonic() + budget - hook_recall.HANDOFF_S
    bank = None
    deferred: list = []
    ready = hook_recall.Ready()
    sent, late = False, False
    try:
        with (search_index.deferring_catch_up() if catch_up_later is not None else contextlib.nullcontext([])) as deferred:
            result, bank = await asyncio.wait_for(asyncio.to_thread(
                hook_recall.respond, memory_root, event=req.event, harness=req.harness,
                session_id=req.session_id, prompt=req.prompt or "", deadline=deadline, cwd=req.cwd, source=source,
                start=arrived, workspace=req.workspace, ready=ready), timeout=budget)
        sent = True
    except TimeoutError:
        # The budget ran out: the part of the note already whole goes out (its pages, or a session's primer), else nothing.
        late = True
        held = ready.note
        result, bank = (held, ready.bank) if held is not None else (hook_recall.Injection.none("timeout"), bank)
        if ready.registry is not None:
            result = dataclasses.replace(result, registry=ready.registry)
        sent = held is not None
    except Exception as exc:  # noqa: BLE001 — K9: the class, never the message or a traceback
        logger.warning(f"hook-context: failed ({type(exc).__name__})")
        result = hook_recall.Injection.none("error")
    latency_ms = int((time.perf_counter() - started) * 1000)
    note = result.text
    if req.event == "user_prompt_submit" and reminder_hook.maybe_ask(req.prompt or ""):
        # G272: the person's "remind me" in the message they typed, filed by the rule with no model; the note says it
        # back so the agent can. Its commit runs after the answer, never inside the budget.
        filed = await asyncio.to_thread(reminder_hook.file_from_prompt, memory_root, req.prompt or "",
                                        harness=req.harness, session_id=req.session_id)
        if filed is not None:
            note = f"{note}\n\n{filed.note}" if note else filed.note
            asyncio.get_running_loop().run_in_executor(None, reminder_hook.commit, filed)
    if req.event == "user_prompt_submit" and sent:
        # Ruling 108 (3), amended 2026-12-15: a reminder made in this harness that is due and not marked done gets one
        # line, once per occurrence, so the agent can log it when the person says they did it. Never an alert.
        due = await asyncio.to_thread(reminder_hook.due_line, memory_root, req.prompt or "", harness=req.harness,
                                      session_id=req.session_id)
        if due:
            note = f"{note}\n\n{due}" if note else due
    if note:
        note = await _held_note(note, memory_root, bank, spent_s=time.perf_counter() - started)
    # A note nobody could check in time never reaches the session: nothing in it counts as shown, and its row says so.
    dropped = bool(result.text) and not note
    if sent and not dropped and req.event == "user_prompt_submit":
        hook_recall.RECENT.remember(req.session_id, result.injected)
        # Ruling 86 (f): a question counts as carried only once the note reached the session, within the budget.
        hook_recall.ASKED.remember(req.session_id, result.inbox_id)
        if result.rule:
            hook_recall.RULES_TOLD.remember(req.session_id, result.rule)
    (hook_recall.record_late if late else hook_recall.record)(
        req.event, req.harness, result, latency_ms=latency_ms, model=req.model, bank=bank, ready=ready, dropped=dropped)
    if bank and sent and not dropped and result.inbox_id and req.event == "user_prompt_submit":
        from api.services import question_seen   # which question this note carried: its id and the day

        await asyncio.to_thread(question_seen.note, bank_registry.bank_dir(memory_root, bank), [result.inbox_id],
                                question_seen.CARRIED)
    if bank and result.injected and not dropped:
        # The Writer shadow (`lazy_articles`): a page the hook put in a prompt, its own column (ids only).
        from api.services import lazy_articles

        await asyncio.to_thread(lazy_articles.note_hook, bank_registry.bank_dir(memory_root, bank),
                                list(result.injected))
    if deferred:
        catch_up_later(list(deferred))
    return {"additionalContext": note, "injected": [] if dropped else list(result.injected),
            "reason": result.reason, "latencyMs": latency_ms, "shown": None if dropped else hook_recall.shown_line(result)}


class HookEmbedRequest(BaseModel):
    model: str = Field(..., min_length=1, max_length=200)
    texts: list[str] = Field(..., min_length=1, max_length=64)
    is_query: bool = False


@router.post("/capture/hook-embed")
async def hook_embed_endpoint(req: HookEmbedRequest, authorization: str | None = Header(None)):
    """The recall process's meaning (``api.hook_server``): vectors for a prompt (R-H4's page order, the topic leg,
    ruling 86 (d)'s questions) or for the open questions it keeps, from the search model this backend already holds.
    Never a model load and never a hosted embedding API (``providers.warm_local_embed_fn``): ``vectors: null`` then, and
    the recall process keeps its word order. The backend's own token only; the texts are never logged or kept."""
    import hmac

    import numpy as np

    from api.services import auth, providers

    if auth.auth_enabled() and not hmac.compare_digest(auth.credential(authorization), auth.get_token()):
        raise HTTPException(status_code=403, detail="The backend's own token only.")
    texts = [str(t)[:2000] for t in req.texts]

    def work():
        embed = providers.warm_local_embed_fn(req.model)
        if embed is None:
            return None
        return np.asarray(embed(texts, is_query=req.is_query), dtype=np.float32).tolist()

    try:
        vectors = await asyncio.to_thread(work)
    except Exception as exc:  # noqa: BLE001 — K9: the class only; the caller keeps its word order
        logger.warning(f"hook-embed: failed ({type(exc).__name__})")
        vectors = None
    return {"vectors": vectors}


# ── Ruling 43 (owner 2026-10-27): an agent's own memory notes ──────────────────────────────────────────────────────
# The harness's hook reads `~/.claude/projects/*/memory/*.md` on the machine where they live and posts their bytes;
# the backend opens nothing (`agent_memory_notes`). One switch per memory, on by default.


class AgentMemoryNote(BaseModel):
    project: str = Field(..., min_length=1, max_length=255)
    file: str = Field(..., min_length=1, max_length=255)
    text: str = Field(..., max_length=agent_memory_notes.MAX_NOTE_CHARS)
    #: The file's modification time, aware ISO-8601 — the note's own date when its head names none.
    modified_at: str | None = Field(None, max_length=64)


class AgentMemoryRequest(BaseModel):
    """Every note under the harness root, read by its hook. Snake_case: the sender is a stdlib script."""

    harness: Literal[*agent_memory_notes.HARNESSES]
    notes: list[AgentMemoryNote] = Field(..., max_length=agent_memory_notes.MAX_NOTES)
    #: True when ``notes`` is everything the root holds — only then is a note missing from it tombstoned.
    complete: bool = False


class AgentMemorySettings(BaseModel):
    enabled: bool


@router.get("/capture/agent-memory/settings", response_model=AgentMemorySettings)
async def get_agent_memory_settings(settings: Settings = Depends(get_settings)):
    return AgentMemorySettings(**agent_memory_notes.load_settings(settings.memory_path))


@router.put("/capture/agent-memory/settings", response_model=AgentMemorySettings,
            dependencies=[Depends(refuse_capture_into_demo)])
@write_admission.route()
async def put_agent_memory_settings(req: AgentMemorySettings, settings: Settings = Depends(get_settings)):
    from api.services import folder_source

    saved = agent_memory_notes.save_settings(settings.memory_path, enabled=req.enabled)
    await folder_source.commit_paths_for(
        settings.memory_path, [f"sources/{agent_memory_notes.SETTINGS_FILENAME}"],
        subject="Agent memory notes setting", trigger="user/companion_app")
    return AgentMemorySettings(**saved)


@router.post("/capture/agent-memory", dependencies=[Depends(refuse_capture_into_demo)])
@write_admission.route()   # held, never refused: notes stage while Sleep runs, as a session does
async def capture_agent_memory(req: AgentMemoryRequest, request: Request, settings: Settings = Depends(get_settings)):
    """Ruling 43: one episode per note, the agent's words (``evidence_kind: assistant``), dated when the note was last
    written; an edit updates in place, a note gone from a complete post is tombstoned. ``{"status": "off"}`` when the
    person turned the source off for this memory — nothing is read. 409 in a demo bank. The device that signed the
    post files its own notes, so two machines never tombstone each other's."""
    from api.services import folder_source

    memory_path = settings.memory_path
    if not agent_memory_notes.load_settings(memory_path)["enabled"]:
        return {"status": "off", "bank": memory_path.name}
    device = getattr(request.state, "device", None)
    report = await asyncio.to_thread(
        agent_memory_notes.ingest, memory_path, [n.model_dump() for n in req.notes], harness=req.harness,
        device=device.id if device is not None else None, complete=req.complete)
    paths = report.pop("paths")
    if paths:
        await folder_source.commit_paths_for(memory_path, paths, subject="Agent memory notes",
                                             trigger="capture/agent_memory", author=req.harness)
    return {"status": "ok", "bank": memory_path.name, **report}


class SourceEditRequest(BaseModel):
    """G244 (ruling 76): an agent edited a file of a watched folder. What the agent's own process observed — the folder it
    matched (``GET /sources/folders``), the file's relative path, the sha256 of the bytes it left, who it is — never the
    file's words, and a path the backend never opens. Snake_case: the sender is a stdlib hook (or ``cicada source-edit``).
    Every value is checked by ``source_edits.clean``; a bad one is a ``refused`` answer with an enum reason, not a 422."""

    folder_id: str = Field(..., max_length=128)
    relpath: str = Field(..., max_length=1024)
    sha256: str = Field(..., max_length=128)
    harness: str = Field(..., max_length=64)
    session_id: str | None = Field(None, max_length=256)
    #: The harness's own transcript for this session, to read the model and effort of its last turn from — only one
    #: ``transcript_capture.validate_transcript_path`` accepts is opened; any other is ignored, never an error.
    transcript_path: str | None = Field(None, max_length=4096)
    #: The tool that made the edit (``Edit``, ``Write``, ``cli``): a short label, dropped when it is not one.
    tool: str | None = Field(None, max_length=64)
    #: When the edit was made (UTC ISO); absent, unreadable or in the future is now.
    at: str | None = Field(None, max_length=64)


@router.post("/capture/source-edit", dependencies=[Depends(refuse_capture_into_demo)])
@write_admission.route()   # held, never refused: a record is a few labels, the attach is frontmatter only
async def capture_source_edit(req: SourceEditRequest, settings: Settings = Depends(get_settings)):
    """G244 (ruling 76): record that an agent edited a source file, so the words it changed are marked as its
    contribution — its harness, model and effort, session and time — instead of reading as the recorder's.

    Matched by content, in either order (`source_edits`): the folder's episodes that already hold ``sha256`` carry the
    contribution at once, in one commit under the agent as ``Cicada-Author`` and its session as ``Cicada-Session`` (a split
    note's untouched sections excepted); otherwise the record waits seven days for the sync that stages those bytes.

    ``200`` always, with ``{"status": "attached" | "held" | "refused", "episodes": [ids], "reason"?}``; ``reason`` is an
    enum (``unknown_folder``, ``bad_sha``, ``bad_harness``, ``bad_session``, ``bad_relpath``, ``replica``; ``no_change``
    on an ``attached`` that had no word to mark). 409 while a demo bank is open. The backend never opens ``relpath``."""
    from api.services import folder_source, runtime_layout, source_edits

    memory_path = settings.memory_path
    if runtime_layout.is_replica():
        return {"status": "refused", "episodes": [], "reason": "replica"}
    try:
        edit = source_edits.clean(memory_path, folder_id=req.folder_id, relpath=req.relpath, sha256=req.sha256,
                                  harness=req.harness, session_id=req.session_id, tool=req.tool, at=req.at)
    except source_edits.Refused as refusal:
        logger.info(f"capture: a source edit was refused: {refusal.reason}")
        return {"status": "refused", "episodes": [], "reason": refusal.reason}
    out = await asyncio.to_thread(source_edits.receive, memory_path, edit, req.transcript_path)
    if out.paths:
        await folder_source.commit_paths_for(memory_path, out.paths, subject="Agent edit of a source",
                                             trigger="folder/source-edit", author=edit.harness, session=edit.session)
    logger.info(f"capture: a source edit by {edit.harness} {out.status} ({len(out.episodes)} episode(s))")
    body = {"status": out.status, "episodes": out.episodes}
    if out.reason:
        body["reason"] = out.reason
    return body


# ── G212 (owner 2026-10-22): a paired phone's captures ─────────────────────────────────────────────────────────────
# A phone paired as `capture` (`device_tokens.KINDS`) reaches only `/sources/save` (a link and its note), the note and
# file routes below, and its own recent captures (`auth.CAPTURE_ROUTES`). The writes take any token; the list is a
# device's.


NOTE_MAX_CHARS = 16_000
MINE_LIMIT = 20
MINE_SCAN = 500


class NoteCaptureRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=NOTE_MAX_CHARS)
    title: str | None = Field(None, max_length=200)
    #: The client's own id for this note. A resend with the same id (or the same ``Idempotency-Key``) is the same note:
    #: one episode, staged by ``source_id``. With neither, the words themselves are the identity (the same words twice
    #: are kept once).
    id: str | None = Field(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    #: G91 (ruling 38): ``voice`` when the person spoke the note and their phone transcribed it on the device (no audio
    #: is ever sent); recorded as ``note_kind: voice`` so a reader knows the words are a transcript. ``text`` (the
    #: default) records nothing, so a typed note's episode is unchanged.
    kind: Literal["text", "voice"] = "text"
    #: When a paired phone wrote the note (aware ISO): its outbox may hold the note for days, and "decay counts from when
    #: it was said". Bounded by ``saved_at.capture_instant``: a time that is naive, in the future or before the phone was
    #: paired is ignored and the arrival time stands. An older Mac ignores the field.
    at: str | None = Field(None, max_length=64)


@router.post("/capture/note", dependencies=[Depends(refuse_capture_into_demo)])
async def capture_note(req: NoteCaptureRequest, request: Request, settings: Settings = Depends(get_settings)):
    """A thought the person typed or shared on another of their devices: **their own words** (a ``user:`` turn, never
    an agent's ``origin: mcp``), one episode per note, scrubbed and staged like every source-keyed writer
    (``episode_staging``), queued for Sleep. Capture (Awake): no Sleep gate, no model. The device that sent it is
    stamped by ``device_context``; a capture-only phone's note is ``origin: phone``, any other ``origin: note``.
    ``Idempotency-Key`` makes a resend the first answer (``idempotency``)."""
    import hashlib
    from datetime import datetime, timezone
    from pathlib import Path

    from api.services import episode_staging, idempotency, saved_at, when as when_mod

    if not req.text.strip():
        raise HTTPException(status_code=400, detail="The note is empty.")
    device = getattr(request.state, "device", None)
    who = device.id if device is not None else "server"
    key = idempotency.clean_key(request.headers.get(idempotency.HEADER))
    ident = req.id or (hashlib.sha256(key.encode()).hexdigest()[:24] if key else
                       "words-" + hashlib.sha256(req.text.strip().encode()).hexdigest()[:24])
    memory_path = Path(settings.memory_path)

    async def work():
        now = datetime.now(timezone.utc)
        said = saved_at.capture_instant(req.at, not_before=getattr(device, "created_at", None), now=now)
        if said:   # the phone's own time: the turn, the timestamp and the id day all say when it was said
            now = datetime.fromisoformat(said)
        instant = when_mod.utc_z(now)
        origin = "phone" if device is not None and device.kind == "capture" else "note"
        draft = episode_staging.EpisodeDraft(
            title=(req.title or "").strip() or ("Voice note" if req.kind == "voice" else "Note"), source_id=f"note:{who}:{ident}", timestamp=instant,
            original_date=episode_ids.id_day(now), source=origin, origin=origin,
            turns=[episode_staging.Turn(text=req.text, speaker="user", ts=instant)], writer="note",
            extra={"note_kind": "voice"} if req.kind == "voice" else {})
        result = await asyncio.to_thread(
            lambda: episode_staging.stage([draft], private_store.folder(memory_path), bank=memory_path.name))
        status = "created" if result.created else ("updated" if result.updated else "unchanged")
        return 200, {"status": status, "episodeId": result.episode_ids.get(draft.source_id)}

    _, body, _ = await idempotency.run_once(idempotency.scope_of(request), "/capture/note", key, work)
    return body


@router.post("/capture/file", dependencies=[Depends(refuse_capture_into_demo)])
async def capture_file(
    request: Request,
    file: UploadFile = File(...),
    caption: str | None = Form(None, max_length=16_000),
    title: str | None = Form(None, max_length=200),
    id: str | None = Form(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$"),
    why: str | None = Form(None, max_length=4_000),
    text: str | None = Form(None, max_length=64_000),
    text_by: str | None = Form(None, max_length=40),
    preview: UploadFile | None = File(None),
    settings: Settings = Depends(get_settings),
):
    """A photo (JPEG, PNG, HEIC), a PDF or a plain-text file the person shared from another of their devices, with an
    optional caption in **their own words** (G91, ruling 38). Multipart: ``file``, ``caption?``, ``title?``, ``id?``.

    The bytes are kept outside every bank, content-addressed (``capture_files``: ``$CICADA_HOME/files/<bank>/``) and
    never served back; the bank gets one episode — a ``user:`` turn with the caption and the file's name, plus a plain
    text file's words — staged like every source-keyed capture (``episode_staging``: scrub, one id rule, queued for
    Sleep). The type is read from the bytes, never the client's word (415 otherwise); past 25 MB is 413. Capture
    (Awake): no Sleep gate, no model reads the file. ``device`` stamped; ``origin: phone`` from a capture-only phone,
    ``device-file`` from any other token. Identity: ``id``, else the ``Idempotency-Key``, else the file's own bytes
    (the same file twice is kept once); ``Idempotency-Key`` makes a resend the first answer.

    **A picture is a save** (owner 2026-12-01, ``saved_images``): its episode is a saved item's (``origin:
    saved-image``), read by Sleep like every save. A picture may also carry ``why`` (JSON ``{reasons?, text?, at?}``,
    the link save's reason), ``text`` (the words the phone read from it on the device; the picture's words, never the
    person's), ``text_by`` (who read them, a short key) and ``preview`` (a JPEG the phone made, kept beside the bytes
    outside every bank). A PDF or a text file is as before."""
    import hashlib
    from datetime import datetime, timezone
    from pathlib import Path

    from api.services import capture_files, episode_staging, idempotency, saved_images, when as when_mod

    data = await file.read(capture_files.MAX_BYTES + 1)
    try:
        accepted = capture_files.accept(data, file.content_type, file.filename)
    except capture_files.Refused as refused:
        raise HTTPException(status_code=refused.status, detail=str(refused)) from None
    name = capture_files.clean_name(file.filename, accepted)
    picture = accepted.kind == "image"
    reason = picture_words = preview_bytes = None
    if picture:
        try:
            reason = saved_images.parse_why(Path(settings.memory_path), why)
            preview_bytes = saved_images.accept_preview(
                await preview.read(saved_images.PREVIEW_MAX_BYTES + 1) if preview is not None else None)
        except saved_images.PictureRefused as refused:
            raise HTTPException(status_code=refused.status, detail=str(refused)) from None
        picture_words = saved_images.clean_text(text)
    device = getattr(request.state, "device", None)
    who = device.id if device is not None else "server"
    key = idempotency.clean_key(request.headers.get(idempotency.HEADER))
    ident = id or (hashlib.sha256(key.encode()).hexdigest()[:24] if key else "bytes-" + accepted.sha256[:24])
    memory_path = Path(settings.memory_path)
    file_record = capture_files.record(accepted, name)

    async def work():
        now = datetime.now(timezone.utc)
        instant = when_mod.utc_z(now)
        origin = "phone" if device is not None and device.kind == "capture" else "device-file"
        if picture:
            return await _save_picture(origin, now, instant)
        texts = capture_files.turn_texts(accepted, name, caption)
        attachment = {"kind": accepted.kind, "name": name, "size": accepted.size, "mime": accepted.mime}
        turns = [episode_staging.Turn(text=texts[0], speaker="user", ts=instant, extras={"attachments": [attachment]})]
        turns += [episode_staging.Turn(text=t, speaker="user", ts=instant) for t in texts[1:]]
        draft = episode_staging.EpisodeDraft(
            title=(title or "").strip() or capture_files.default_title(accepted, name),
            source_id=f"file:{who}:{ident}", timestamp=instant, original_date=episode_ids.id_day(now),
            source=origin, origin=origin, turns=turns, writer="file", extra={"file": file_record})

        def write():
            capture_files.keep(memory_path, data, accepted)   # the bytes first: an episode never names a missing file
            return episode_staging.stage([draft], private_store.folder(memory_path), bank=memory_path.name)

        result = await asyncio.to_thread(write)
        status = "created" if result.created else ("updated" if result.updated else "unchanged")
        return 200, {"status": status, "episodeId": result.episode_ids.get(draft.source_id),
                     "file": {"kind": file_record["kind"], "size": accepted.size, "sha256": accepted.sha256}}

    async def _save_picture(origin: str, now, instant: str):
        from api.services import saved_why

        via = saved_why.VIA_PHONE if origin == "phone" else None
        day = episode_ids.id_day(now)
        heading = (title or "").strip() or saved_images.default_title(accepted)
        draft = episode_staging.EpisodeDraft(
            title=heading, source_id=f"file:{who}:{ident}", timestamp=instant, original_date=day,
            source=origin, origin=saved_images.ORIGIN, writer=saved_images.WRITER, save_entry="waiting",
            body=saved_images.body(title=heading, name=name, saved_day=day, why=reason, said_at=instant,
                                   caption=caption, text=picture_words or ""),
            extra=saved_images.frontmatter(accepted=accepted, name=name, saved_day=day, why=reason, said_at=instant,
                                           via=via, caption=caption, text=picture_words or "",
                                           text_by=saved_images.text_reader(text_by),
                                           preview=preview_bytes is not None))

        def write():
            capture_files.keep(memory_path, data, accepted)   # the bytes first: an episode never names a missing file
            if preview_bytes is not None:
                saved_images.keep_preview(memory_path, accepted.sha256, preview_bytes)
            return episode_staging.stage([draft], private_store.folder(memory_path), bank=memory_path.name)

        result = await asyncio.to_thread(write)
        status = "created" if result.created else ("updated" if result.updated else "unchanged")
        from api.services import image_index

        image_index.start_refresh(memory_path, delay_s=image_index.SETTLE_S)   # found by meaning soon, never now
        return 200, {"status": status, "episodeId": result.episode_ids.get(draft.source_id),
                     "file": {"kind": file_record["kind"], "size": accepted.size, "sha256": accepted.sha256},
                     "message": "Saved for the next Sleep" if status != "unchanged" else "Already saved"}

    _, body, _ = await idempotency.run_once(idempotency.scope_of(request), "/capture/file", key, work)
    return body


@router.get("/capture/pictures/{episode_id}")
async def saved_picture(episode_id: str, full: bool = Query(False), settings: Settings = Depends(get_settings)):
    """A saved picture for the app to draw (``saved_images``): its preview, else the picture as sent; ``full`` asks for
    the picture as sent. Read from the episode's own record (a hash and a type, never a path a request names), served
    from the store outside every bank. 404 when the episode is no saved picture or its bytes are not on this Mac."""
    from pathlib import Path

    from fastapi.responses import FileResponse

    from api.services import bank_index, saved_images

    if not episode_ids.EPISODE_STEM_RE.fullmatch(episode_id or ""):
        raise HTTPException(status_code=404, detail="No such picture")
    memory_path = Path(settings.memory_path)
    entry = bank_index.file(memory_path, "episodes", f"{episode_id}.md")
    fm = dict(entry.frontmatter or {}) if entry is not None else {}
    if not saved_images.is_saved_image(fm):
        raise HTTPException(status_code=404, detail="No such picture")
    path = (None if full else saved_images.stored_preview(memory_path, fm)) or saved_images.stored_original(memory_path, fm)
    if path is None:
        raise HTTPException(status_code=404, detail="This picture is not on this Mac")
    mime = "image/jpeg" if path.name.endswith(saved_images.PREVIEW_EXT) else str((fm.get("file") or {}).get("mime") or "")
    return FileResponse(path, media_type=mime or "application/octet-stream",
                        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.get("/capture/mine")
async def my_captures(request: Request, settings: Settings = Depends(get_settings)):
    """The newest captures the asking device sent (at most 20 of the newest 500 episodes): ids, titles, times,
    whether Sleep has read each, and a saved link's URL — never another device's, never the body. A device token
    only: the server's own token has no captures of its own here."""
    from pathlib import Path

    from api.services import markdown_parser

    device = getattr(request.state, "device", None)
    if device is None:
        raise HTTPException(status_code=400, detail="Only a device's own token has captures to list.")
    episodes_dir = private_store.folder(settings.memory_path)

    def scan() -> list[dict]:
        files = sorted(private_store.paths(episodes_dir, "ep_*.md"), key=lambda p: p.name, reverse=True)[:MINE_SCAN]
        mine: list[dict] = []
        for path in files:
            try:
                fm = markdown_parser.parse(path).frontmatter or {}
            except Exception:  # noqa: BLE001 — one unreadable file never hides the rest
                continue
            if fm.get("device") != device.id:
                continue
            mine.append({"id": fm.get("id") or path.stem, "title": sensitive_titles.title_shown(fm.get("title"), fm),
                         "timestamp": str(fm.get("timestamp") or ""), "processed": bool(fm.get("processed")),
                         "url": fm.get("url") or fm.get("source_url")})
            if len(mine) >= MINE_LIMIT:
                break
        mine.sort(key=lambda e: e["timestamp"], reverse=True)
        return mine

    return {"captures": await asyncio.to_thread(scan)}


#: What the phone's detail of its own capture carries of the capture's words (the person's own, sent from that phone).
MINE_TEXT_MAX = 4_000
#: The beliefs a capture taught, at most this many on the phone (current ones, newest pages first).
MINE_CLAIMS_MAX = 30


def _own_words(body: str) -> str:
    """The person's own lines of a capture's body (``user:`` turns), never an assistant's or a fetched page's."""
    out: list[str] = []
    for line in (body or "").splitlines():
        if line.startswith("user:"):
            out.append(line[5:].strip())
        elif out and line and not re.match(r"^[a-z_]+:", line):
            out.append(line)
    text = "\n".join(out).strip()
    return text if len(text) <= MINE_TEXT_MAX else text[: MINE_TEXT_MAX - 1].rstrip() + "…"


@router.delete("/capture/mine/{episode_id}", dependencies=[Depends(refuse_capture_into_demo)])
@write_admission.route(refuse=lambda: HTTPException(409, "Sleep is reading the memory; try again in a minute."))
async def delete_my_capture(episode_id: str, request: Request, settings: Settings = Depends(get_settings)):
    """Ruling 97 (owner 2026-12-03, "also in sleep queue"): the phone's Delete of a capture it sent, after one confirm.
    Its words leave the bank (git keeps the older version); waiting, it is never read; read, what Sleep taught stays.
    **Only the asking device's own capture**: any other answers 404, as in :func:`my_capture`. Counts only."""
    from pathlib import Path

    from api.services import bank_index, episode_delete

    device = getattr(request.state, "device", None)
    if device is None:
        raise HTTPException(status_code=400, detail="Only a device's own token has captures to delete.")
    if not episode_ids.EPISODE_STEM_RE.fullmatch(episode_id or ""):
        raise HTTPException(status_code=404, detail="No such capture")
    memory_path = Path(settings.memory_path)
    entry = bank_index.file(memory_path, "episodes", f"{episode_id}.md")
    fm = dict(entry.frontmatter or {}) if entry is not None else {}
    if not fm or fm.get("device") != device.id or fm.get("deleted"):
        raise HTTPException(status_code=404, detail="No such capture")
    try:
        from api.services import recently_deleted

        out = await asyncio.to_thread(recently_deleted.delete, memory_path, [episode_id], forget=False,
                                      by=f"device:{device.id}")
    except episode_delete.DeleteRefused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": episode_id, **out}


@router.get("/capture/mine/{episode_id}")
async def my_capture(episode_id: str, request: Request, settings: Settings = Depends(get_settings)):
    """One capture the asking device sent, in detail, for the phone's own detail view (2026-12-02): what it is, its
    words, its reason, when and from which device, and where it stands: ``waiting`` for Sleep, ``read`` by Sleep, or
    ``consolidated`` into pages, with those pages by name and the beliefs this capture taught them. **Only the asking
    device's own capture**: any other episode answers 404, the same as one that does not exist, so a capture-only
    token still reads nothing it did not send. Engine-free, writes nothing."""
    from pathlib import Path

    from api.services import bank_index, markdown_parser, picture_check, provenance, saved_images, saved_why

    device = getattr(request.state, "device", None)
    if device is None:
        raise HTTPException(status_code=400, detail="Only a device's own token has captures to list.")
    if not episode_ids.EPISODE_STEM_RE.fullmatch(episode_id or ""):
        raise HTTPException(status_code=404, detail="No such capture")
    memory_path = Path(settings.memory_path)

    def read() -> dict | None:
        entry = bank_index.file(memory_path, "episodes", f"{episode_id}.md")
        fm = dict(entry.frontmatter or {}) if entry is not None else {}
        if not fm or fm.get("device") != device.id or fm.get("deleted"):
            return None
        try:
            body = markdown_parser.parse(private_store.path(memory_path, episode_id), ledger=False).body or ""
        except Exception:  # noqa: BLE001 - the header alone still answers
            body = ""
        records = saved_why.records_of(fm)
        why = saved_why.wire(records[-1], added_at=None) if records else None
        taught = provenance.episode_citations(memory_path, episode_id)
        pages = [{"id": e.entity_id, "name": e.name, "type": e.type} for e in (taught.entities if taught else [])]
        claims, seen = [], set()
        for c in (taught.citations if taught else []):
            if not getattr(c, "current", True) or c.claim_id in seen or not c.text:
                continue
            seen.add(c.claim_id)
            claims.append({"id": c.claim_id, "text": c.text, "pageId": c.subject_id, "pageName": c.subject_name})
            if len(claims) >= MINE_CLAIMS_MAX:
                break
        processed = bool(fm.get("processed"))
        state = "consolidated" if processed and pages else ("read" if processed else "waiting")
        return {"id": fm.get("id") or episode_id, "title": sensitive_titles.title_shown(fm.get("title"), fm),
                "url": fm.get("url") or fm.get("source_url"), "origin": fm.get("origin") or fm.get("source"),
                "kind": fm.get("note_kind") or ("picture" if saved_images.is_saved_image(fm) else None),
                "timestamp": str(fm.get("timestamp") or ""), "deviceName": device.name,
                "text": _own_words(body), "why": why, "state": state, "pages": pages, "claims": claims,
                "look": picture_check.look_of(memory_path, episode_id) if saved_images.is_saved_image(fm) else None}

    found = await asyncio.to_thread(read)
    if found is None:
        raise HTTPException(status_code=404, detail="No such capture")
    return found


#: Ruling 95 (owner 2026-12-02, "FULL READ"): a paired phone reads every page as the Mac does, read-only. These bound
#: what one page carries to a phone.
PAGE_PROSE_MAX = 6_000
#: ``?whole=1`` (2026-12-22): a phone app that draws the page as an article asks for all of it, within this.
PAGE_PROSE_WHOLE_MAX = 200_000
PAGE_LINKS_MAX = 400
#: No bracket inside and a bounded length: a long run of ``[`` that never closes is passed over in one go.
_PAGE_LINK = re.compile(r"\[\[([^\[\]|#\n]{1,300})(?:[|#][^\[\]\n]{0,300})?\]\]")


def _page_links(memory_path, texts) -> dict[str, dict]:
    """What the page's ``[[links]]`` open: the target as written -> ``{id, name}``, so a phone shows a name for a
    page id and opens the right page. A target no page answers to, or two share, is left out: it reads as words."""
    from api.services import bank_index
    from api.services.id_utils import build_name_index, link_targets

    refs = list(dict.fromkeys(m.group(1).strip() for t in texts for m in _PAGE_LINK.finditer(t or "")))[:PAGE_LINKS_MAX]
    if not refs:
        return {}
    entities = memory_path / "entities"
    names = bank_index.derived(memory_path, "entities", "phone-page-links", lambda _e: build_name_index(entities))
    out: dict[str, dict] = {}
    for ref in refs:
        found = link_targets(entities, ref, names)
        entry = bank_index.file(memory_path, "entities", f"{found[0]}.md") if len(found) == 1 else None
        if entry is not None:
            out[ref] = {"id": found[0], "name": str((entry.frontmatter or {}).get("name") or found[0])}
    return out

PAGE_CLAIMS_MAX = 200
PAGE_RELATED_MAX = 40


def _phone_page(memory_path: Path, entity_id: str, whole: bool) -> dict | None:
    """What :func:`phone_page` answers, or None when there is no such page."""
    from api.routers.claims import _claims_response
    from api.routers.entities import _sources_payload
    from api.services import bank_index, facts_ledger, markdown_parser
    from api.services.claims import served_prose
    from api.services.id_utils import resolve_entity_file

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,200}", entity_id or "") or entity_id.startswith("."):
        return None
    page = resolve_entity_file(memory_path, entity_id)
    if page is None or not page.exists():
        from api.services import page_redirects

        moved = page_redirects.resolve(memory_path, entity_id)
        page = resolve_entity_file(memory_path, moved) if moved else None
        if page is None or not page.exists():
            return None
    parsed = markdown_parser.parse(page, facts=False)
    fm = parsed.frontmatter or {}
    pid = page.stem
    prose = (served_prose(parsed.body)[0] or "").strip()
    if whole and (older := facts_ledger.read_facts(page)):   # last and newest first, so the size limit cuts the oldest
        prose += "\n\n## Older facts\n" + "\n".join(f"- {f.text}" for f in reversed(older))
    # The page's own "# Name" heading is the title the phone already draws.
    prose = re.sub(r"\A#[ \t]+[^\n]*\n*", "", prose).strip()
    limit = PAGE_PROSE_WHOLE_MAX if whole else PAGE_PROSE_MAX
    if len(prose) > limit:
        prose = prose[: limit - 1].rstrip() + "…"
    beliefs = _claims_response(memory_path, pid, False, False, None).claims[:PAGE_CLAIMS_MAX]
    sources = _sources_payload(memory_path, pid).sources
    related = []
    for rid in [str(r) for r in (fm.get("related") or []) if r][:PAGE_RELATED_MAX]:
        entry = bank_index.file(memory_path, "entities", f"{rid}.md")
        rfm = dict(entry.frontmatter or {}) if entry is not None else {}
        if rfm:
            related.append({"id": rid, "name": str(rfm.get("name") or rid), "type": rfm.get("type")})
    page_ = {
        "id": pid, "name": str(fm.get("name") or pid), "type": fm.get("type"), "status": fm.get("status"),
        "prose": prose,
        "claims": [{"id": c.id, "text": c.text, "predicate": c.predicate or None, "context": c.context or None,
                    "observer": c.observer, "validFrom": c.valid_from or None} for c in beliefs],
        "whereToCheck": [{"ref": s.ref, "kind": s.kind, "label": getattr(s, "label", None) or s.ref,
                          "linkKind": getattr(s, "link_kind", None), "proposed": bool(getattr(s, "proposed", False)),
                          "entity": s.entity} for s in sources],
        "related": related,
        "links": _page_links(memory_path, [prose, *(c.text for c in beliefs)]),
    }
    # What the phone compares a kept copy by (ruling 117): any change to what it would show is another version.
    page_["version"] = hashlib.sha256(json.dumps(page_, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return page_


@router.get("/capture/pages/{entity_id}")
async def phone_page(entity_id: str, request: Request, whole: bool = False, settings: Settings = Depends(get_settings)):
    """One page of the person's memory for a paired phone, read-only (ruling 95, 2026-12-02, which supersedes the
    capture-only line of ruling 38 / G212 for reads): its name, type and prose, its current beliefs, Where to check
    (the page's declared sources, as the Mac's card lists them), its related pages by name and what its links open.
    ``whole`` asks for a long page to its end; without it the text stops at :data:`PAGE_PROSE_MAX`, as a phone app from
    before it expects. A merged-away id answers
    the page it became. Writes nothing; a revoked phone's token is refused before this runs (``auth.require_token``),
    so revoking the phone on the Mac ends its reading at once."""
    found = await asyncio.to_thread(_phone_page, Path(settings.memory_path), entity_id, whole)
    if found is None:
        raise HTTPException(status_code=404, detail="No such page")
    return found


#: How many opened pages a phone keeps, so how many it may name at once, and how many of them it may have compared in one
#: request (ruling 117). A big page takes up to half a second to compare, and a phone waits 15 seconds.
KEPT_PAGES_MAX = 60
KEPT_COMPARED_MAX = 5
_checking: set[str] = set()


class KeptPagesRequest(BaseModel):
    """``held``: every page the phone keeps, by id. ``pages``: a few of them, id -> the ``version`` it holds."""

    held: list[str] = Field(default_factory=list, max_length=KEPT_PAGES_MAX)
    pages: dict[str, str] = Field(default_factory=dict, max_length=KEPT_COMPARED_MAX)


def _phone_page_stands(memory_path: Path, page_id: str) -> bool:
    """Whether the page is there under this id, by looking for its file alone (a merged one answers under another)."""
    from api.services.id_utils import resolve_entity_file

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,200}", page_id or "") or page_id.startswith("."):
        return False
    page = resolve_entity_file(memory_path, page_id)
    return page is not None and page.exists() and page.stem == page_id


@router.post("/capture/pages/check")
async def phone_pages_check(req: KeptPagesRequest, request: Request, settings: Settings = Depends(get_settings)):
    """Which of the pages a phone keeps are no longer what this memory holds (ruling 117): ``gone`` (removed, or merged
    into another) and ``changed``. The phone sends every id as ``held`` first, which is quick and gets the deleted ones
    off it, then a few ``pages`` at a time by version, dropping after each answer, so a slow one never keeps deleted words
    there. A page that can't be read counts as ``changed``. One at a time per phone (429). Reads only, and says nothing about a page the phone did not name."""
    memory_path = Path(settings.memory_path)
    device = getattr(request.state, "device", None)
    who = device.id if device is not None else "this computer"
    if who in _checking:
        raise HTTPException(status_code=429, detail="The last check is still running.")

    def check() -> dict:
        out: dict[str, list[str]] = {"gone": [], "changed": []}
        try:
            for page_id in dict.fromkeys([*req.held, *req.pages]):
                if not _phone_page_stands(memory_path, page_id):
                    out["gone"].append(page_id)
            for page_id, version in req.pages.items():
                if page_id in out["gone"]:
                    continue
                try:
                    now = _phone_page(memory_path, page_id, True)
                except Exception as exc:  # noqa: BLE001 — one page this can't read says nothing about the others
                    logger.warning(f"phone_pages_check: a page can't be read ({type(exc).__name__})")
                    out["changed"].append(page_id)   # what the phone holds can't be vouched for, so it leaves
                    continue
                if now is not None and now["version"] != version:
                    out["changed"].append(page_id)
            return out
        finally:
            _checking.discard(who)   # when the work ends, not when the phone stops waiting

    _checking.add(who)
    return await asyncio.to_thread(check)


#: What the phone's Devices screen shows of each device: who it is and whether it is there. Never its keys, its setup,
#: what it is reading or what it holds (`device_status` sends those to a full device).
CAPTURE_DEVICE_FIELDS = ("id", "name", "icon", "role", "kind", "current", "connected", "linkState", "how",
                         "lastSeenAt", "home", "keepsCopy", "revoked", "queue")


@router.get("/capture/devices")
async def capture_devices(request: Request, settings: Settings = Depends(get_settings)):
    """The person's devices for a paired phone's read-only Devices screen (2026-12-02): this server, then each device
    by the name the person gave it, with its dot, how it connects and when it was last seen; ``current`` marks the
    asking phone. The same rows as ``GET /devices/status`` (one rule for connected), cut to
    :data:`CAPTURE_DEVICE_FIELDS`. Revoking stays on the Mac."""
    from api.services import device_status

    device = getattr(request.state, "device", None)
    snap = await asyncio.to_thread(device_status.snapshot, settings.memory_path,
                                   asking_device=device.id if device is not None else None)
    rows = [{k: row.get(k) for k in CAPTURE_DEVICE_FIELDS} for row in snap.get("devices") or []]
    return {"devices": rows}


@router.get("/capture/save-options")
async def capture_save_options(settings: Settings = Depends(get_settings)):
    """The save sheet's choices for a paired phone (2026-12-05, the taste ladder): the same body as
    ``GET /sources/saved-why/options`` (the four reasons, the bank, and ``taste``: his own chips, ranked by code).
    Read-only; the phone keeps it in its App Group so the share sheet never waits on the network."""
    from api.services import saved_why

    return await asyncio.to_thread(saved_why.options, settings.memory_path)


def _device_names() -> dict[str | None, str]:
    """Device id -> the name the person gave it; ``None`` is this computer (Settings > Devices name, else Computer Name)."""
    from api.services import device_status, device_tokens

    names: dict[str | None, str] = {None: device_status.machine_name()}
    own = device_tokens.store().own()
    if own is not None:
        names[own.id] = names[None]
    for d in device_tokens.store().list():
        names[d.id] = d.name
    return names


#: A source key on the phone's wire is a short word (`phone`, `claude_code`, `hex`); anything longer is cut, never echoed whole.
QUEUE_ORIGIN_MAX = 40


@router.get("/capture/queue")
async def capture_queue(request: Request, settings: Settings = Depends(get_settings)):
    """What waits for tonight's Sleep, for a paired phone's read-only view (2026-11-30): the SAME rows and rules as
    ``GET /sleep/queue`` (one selection, ``sleep_queue.collect``), told as counts per source — each with how many are
    the asking device's own — plus the asking device's own waiting items (id, title, link, time, state), EVERY waiting
    item by title (``items``: source, state, change marker, age, the sending device's name; ruling 101, owner 2026-12-06,
    which supersedes the 30 Nov "counts only") and the older saves' count. **Another device's or source's item never
    appears with a link, a preview or its text, and only the asking device's own opens by id.** Only what really waits: a row the run filed is done (`sleep_queue.waiting`), and each item's age is its
    oldest unread part (`waitingSince`). Frontmatter only, never a body. A device token only: the server's own token has no captures of its own here."""
    from api.models.schemas import CaptureQueueItem, CaptureQueueResponse, CaptureQueueSource, CaptureQueueWaiting
    from api.services import saved_words, sleep_queue

    device = getattr(request.state, "device", None)
    if device is None:
        raise HTTPException(status_code=400, detail="Only a device's own token has captures to list.")
    rows, kept = await asyncio.to_thread(sleep_queue.collect, settings.memory_path)
    # 2026-12-02: only what really waits (`sleep_queue.waiting`), the Mac's own rule: a finished run's filed rows linger
    # with its drain state and were counted here ("59 waiting" beside the Mac's "9 to read").
    rows = sleep_queue.waiting(rows)
    names = await asyncio.to_thread(_device_names)
    counts: dict[str, list[int]] = {}
    mine: list[CaptureQueueItem] = []
    items: list[CaptureQueueWaiting] = []
    for row in rows:
        origin = (row.item.origin or "unknown")[:QUEUE_ORIGIN_MAX]
        items.append(CaptureQueueWaiting(
            id=row.item.id, title=row.item.title, origin=origin, state=row.item.state, reason=row.item.reason,
            attempts=row.item.attempts, change=row.change, waiting_since=row.item.waiting_since,
            device=names.get(row.device_id, "Another device") if row.device_id else names[None]))
        tally = counts.setdefault(origin, [0, 0])
        tally[0] += 1
        if row.device_id == device.id:
            tally[1] += 1
            mine.append(CaptureQueueItem(id=row.item.id, title=row.item.title, url=row.url,
                                         timestamp=row.item.timestamp, state=row.item.state, origin=origin,
                                         waiting_since=row.item.waiting_since))
    sources = [CaptureQueueSource(origin=o, count=c, mine=m)
               for o, (c, m) in sorted(counts.items(), key=lambda kv: (-kv[1][0], kv[0]))]
    mine.sort(key=lambda i: i.timestamp, reverse=True)
    items.reverse()   # newest first, as the Mac's card lists them
    return CaptureQueueResponse(total=len(rows), sources=sources, mine=mine, items=items, kept=kept,
                                kept_per_night=saved_words.per_night())


class OfferedEpisodeRequest(BaseModel):
    """G132 phase 2: one episode an old home set aside after a take-over, offered back (``home_move.reconcile``)."""

    episode: str = Field(..., min_length=1, max_length=2_000_000)
    #: The offering device's id and the take-over's term — recorded on the episode, never trusted for anything else.
    from_: str | None = Field(None, alias="from", max_length=16)
    term: int | None = Field(None, ge=0)


@router.post("/capture/offered", dependencies=[Depends(refuse_capture_into_demo)])
async def capture_offered(req: OfferedEpisodeRequest, settings: Settings = Depends(get_settings)):
    """Write an offered episode through this home's own writer (``offered_episode``): scrubbed, its id minted here,
    waiting for Sleep — or ``already`` when its conversation or its words are here. Capture-shaped, like every Awake
    writer: no admission, the episode lock only. One write by its own content (a resend answers ``already``)."""
    from api.services import offered_episode

    result = await asyncio.to_thread(offered_episode.write, settings.memory_path, req.episode,
                                     from_device=req.from_, term=req.term)
    if result.get("status") == "refused":
        raise HTTPException(status_code=422, detail=result.get("reason"))
    return result


@router.get("/capture/privacy")
async def capture_privacy():
    """Settings › Privacy & data for a paired phone (phone parity slice 5, ruling 95: reads): the three outbound gates
    (reaching connectors, feeds and logos) and whether the usage ledger is on, each from the function that enforces it
    (``env_overrides.gates``, ``telemetry.enabled``). Booleans only: not ``/status``, which also counts the inbox and
    names the connections, and never a path, a key or an environment name."""
    from api.services import env_overrides, telemetry

    gates = env_overrides.gates()
    return {"connectorFetch": gates["connector_fetch"], "feedFetch": gates["feed_fetch"],
            "logoFetch": gates["logo_fetch"], "telemetry": telemetry.enabled()}


@router.get("/capture/sleep")
async def capture_sleep(settings: Settings = Depends(get_settings)):
    """Sleep's state for a paired phone's room and Queue (phone parity, 6 Dec; ruling 95: reads): whether it runs, its
    stage, a paused, cancelled or failed run, the run's counts (read and total, per source, while it runs), when the
    last cycle finished, whether the schedule is on (the lamp), what waits, Rested, and the worm's ``mood`` and the
    window's ``sky`` worked out here (``sleep_mood``), so the phone never derives Sleep's state itself. Counts and
    words only: no title, no item, no engine detail, no error text (``error`` is only whether the last cycle failed)."""
    from api.services import last_cycle, sleep_debt, sleep_mood, sleep_paused, sleep_queue, sleep_scheduler
    from api.services.sleep_cycle import cancelled_is_visible, get_sleep_state

    state = get_sleep_state()
    running = state.status == "running"
    debt = await sleep_debt.compute(settings.memory_path, settings)
    ds = sleep_queue.active_drain(state, settings.memory_path)
    pause = sleep_paused.to_wire(sleep_queue.paused_run(state, settings.memory_path))
    paused = bool(pause)
    cancelled = cancelled_is_visible(state)
    failed = bool(state.error)
    finished = getattr(state, "finished_monotonic", None)
    mood = sleep_mood.derive(
        status=state.status, paused=paused, error=state.error, cancelled=cancelled,
        run_stopped=ds is not None and ds.stop is not None,
        finished_ago_s=None if finished is None else time.monotonic() - finished,
        unprocessed=debt.unprocessed_count, rested_pct=debt.rested_pct,
        hours_since_last_cycle=debt.hours_since_last_cycle)
    run = None
    if running:
        per = [{"origin": (o or "unknown")[:QUEUE_ORIGIN_MAX], "read": min(int(state.read_by_origin.get(o, 0)), int(n)),
                "total": int(n)}
               for o, n in sorted(state.queue_by_origin.items(), key=lambda kv: (-kv[1], kv[0]))]
        run = {"read": sum(p["read"] for p in per), "total": sum(p["total"] for p in per), "perSource": per}
    latest = await last_cycle.latest(settings.memory_path)
    schedule = await asyncio.to_thread(sleep_scheduler.load_schedule, settings.memory_path)
    return {
        "status": state.status,
        "stage": sleep_mood.active_stage(state.stage) if running else None,
        "paused": paused,
        "cancelled": cancelled,
        "error": failed,
        "run": run,
        "lastCycleAt": latest.date if latest is not None else None,
        "scheduleOn": bool(schedule.enabled),
        "unprocessed": debt.unprocessed_count,
        "restedPercent": debt.rested_pct,
        "mood": mood,
        "sky": sleep_mood.sky(mood),
        # 2026-12-06 (phone parity slice 3, ruling 102): what the phone's run buttons need, as the Mac's page reads it.
        # `drain`: the running cycle reads everything waiting in batches (its one control is Pause, else Cancel);
        # `cancelling`: a stop is already asked and waits for the next safe point; `canContinue`: a paused run can be
        # continued (false for an engine that needs a fix).
        "drain": running and bool(getattr(state, "drain_run", False)),
        "cancelling": running and bool(getattr(state, "cancel_requested", False)),
        "canContinue": paused and bool(pause.get("can_continue", True)),
        # `continueWaits`: a weekly plan limit's reset is still ahead, so Continue waits for it (the Mac's same rule).
        "continueWaits": paused and pause.get("reason") == "plan_weekly"
        and isinstance(pause.get("resets_at"), (int, float)) and float(pause["resets_at"]) > time.time(),
    }

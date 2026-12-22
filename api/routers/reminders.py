"""G272 (ruling 108) — reminders over HTTP, for the phone app that alerts on them.

One read and three of the person's writes over the ONE writer (``services/reminders.py``):

* ``GET /reminders`` — every open reminder and those closed in the last 7 days, each with ``alerts``: whether the phone
  schedules a local notification for it (Cicada holds it, it is open, it has a time, and the rule did not file it from
  another agent's message). The phone schedules from this list; nothing here runs at a reminder's time. Not a Store
  domain on the Mac (no app surface reads it), so its ETag pairs with the phone's own cache: the item files' stamp,
  ``_state.md``'s (the quiet ``noticed`` list, decision 2), ``REMINDERS_SHAPE``, the zone's name, today's local
  date (an item turns overdue with nothing written), and what a row reads from its conversation (its title, and whether
  an agent wrote the ask): both change with no item file touched, when that conversation is captured, named or deleted.
* ``POST /reminders/{id}/done`` · ``/drop`` · ``/later`` — the person's own tap on the phone's notification or list:
  ``Cicada-Author: user``, trigger ``user/companion_app``, one commit each. Like every page writer they answer 409
  while Sleep writes (Sleep stages with ``git add -A``; a file written inside its window would ride its commit).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from loguru import logger
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import CamelModel
from api.services import agent_name, git_service, handshake, reminders, sync_service, write_admission
from api.services.sleep_refusal import SleepWriting

router = APIRouter()

_write_lock = write_admission.TransactionLock()
BUSY = "Sleep is writing memory right now, try again in a moment"
TRIGGER = "user/companion_app"
CLOSED_DAYS = 7


def _tz() -> str:
    return handshake.local_timezone() or "UTC"


def _now() -> datetime:
    """The one clock every route here reads — a seam so tests pin a moment."""
    return datetime.now(timezone.utc)


def _busy() -> SleepWriting:
    return SleepWriting(BUSY)


_admitted = write_admission.route(refuse=_busy)


class ReminderModel(CamelModel):
    id: str
    what: str
    quote: str
    due: str | None = None
    state: str
    repeat: str | None = None
    holder: str
    alerts: bool
    held_back: bool = False
    via: str
    asked_in: str | None = None
    asked_at: str | None = None
    session: str | None = None
    closed_at: str | None = None
    updated_at: str | None = None
    #: The schedule (ruling 108, amended 2026-12-15): an interval, its end, its count, which clock the next follows.
    every_minutes: int | None = None
    until: str | None = None
    count: int | None = None
    done_count: int = 0
    anchor: str | None = None
    ends_on_done: bool = False
    last_done_at: str | None = None
    #: The next occurrences within 48 h (at most 8), for the phone to schedule ahead; empty when it does not alert.
    upcoming: list[str] = []
    #: Slice e: the thing's own time (a deadline, a renewal) and how long before it each alert comes, in minutes.
    on: str | None = None
    lead_minutes: list[int] = []
    #: What "this" was, never as the person's words: a few words from the assistant they asked and that assistant's name,
    #: and the title of the conversation it was asked in (read now, never stored; null when it would add nothing).
    about: str | None = None
    about_by: str | None = None
    conversation_title: str | None = None


class NoticedModel(CamelModel):
    project: str
    project_name: str
    what: str
    day: str


class LaterModel(CamelModel):
    """A save the weekly pick brings back (slice c): quiet, never alerted."""
    id: str
    title: str
    url: str
    day: str
    folder: str | None = None
    kind: str


class ReminderListResponse(CamelModel):
    reminders: list[ReminderModel]
    #: Read/watch-later: a few recent saves a week (``later_pick``), shown quietly, never scheduled.
    later: list[LaterModel] = []
    #: Decision 2: what Sleep noticed (a project's next dated milestone), shown quietly, never alerted.
    noticed: list[NoticedModel] = []
    tz: str


class DoneRequest(CamelModel):
    at: str | None = Field(None, max_length=64, description="When it was really done, ISO 8601 with its offset.")


class LaterRequest(CamelModel):
    due: str = Field(..., max_length=64, description="The new time, ISO 8601 with its offset.")


def _asked_in(item: reminders.Reminder) -> str | None:
    """Where the words were said: the harness's name, Cicada's own app, or a texted agent's name (``client``)."""
    if item.via == "app":
        return "Cicada"
    if item.via == "capture" and item.client:
        return item.client
    return agent_name.label(item.harness)


def _model(item: reminders.Reminder, held: bool, title: str | None = None) -> ReminderModel:
    due = reminders.next_alert(item, _now()) if item.state == "open" else item.due
    # A schedule past its end has no next time: listed, never alerted.
    alerts = (item.state == "open" and due is not None and item.holder == reminders.CICADA and not held)
    return ReminderModel(id=item.id, what=item.what, quote=item.quote, due=due, state=item.state,
                         repeat=item.repeat, holder=item.holder, alerts=alerts, held_back=held, via=item.via,
                         asked_in=_asked_in(item),
                         asked_at=item.created_at or None, session=item.session, closed_at=item.closed_at,
                         updated_at=item.updated_at or None, every_minutes=item.every_minutes, until=item.until,
                         count=item.count, done_count=item.done_count, anchor=reminders.anchor_of(item) if item.repeat
                         else None, ends_on_done=item.ends_on_done, last_done_at=item.last_done_at,
                         upcoming=reminders.upcoming(item, _now()) if alerts else [],
                         on=reminders.current_on(item, _now()), lead_minutes=item.lead_minutes, about=item.about,
                         about_by=agent_name.label(item.about_by) if item.about else None, conversation_title=title)


def _listed(memory_path, now: datetime) -> list[tuple[reminders.Reminder, bool, str | None]]:
    """Every row the list shows, with whether it is held back and its conversation's title."""
    from api.services import chat_list

    items = reminders.list_items(memory_path)
    chats = chat_list.index(memory_path) if any(r.session for r in items) else {}
    out = []
    for r in items:
        if r.state != "open":
            closed = reminders.parse_when(r.closed_at)
            if closed is None or now - closed > timedelta(days=CLOSED_DAYS):
                continue
        elif reminders.lapsed_elsewhere(r, now):
            continue
        held = False
        if r.via == "hook" and r.state == "open":
            held = reminders.held_back(memory_path, r, chats)
        out.append((r, held, reminders.conversation_title(memory_path, r, chats)))
    return out


def _etag(memory_path) -> str:
    tz = _tz()
    day = _now().astimezone(reminders.zone(tz)).date().isoformat()
    from api.services import state_dictionary

    state = state_dictionary.state_path(memory_path)
    cursor = str(state.stat().st_mtime_ns) if state.exists() else "-"
    read = repr([(r.id, held, title) for r, held, title in _listed(memory_path, _now())])
    raw = "|".join([reminders.stamp(memory_path), cursor, reminders.REMINDERS_SHAPE, tz, day, read])
    return '"' + hashlib.sha256(raw.encode()).hexdigest()[:32] + '"'


def _listing(memory_path) -> ReminderListResponse:
    now = _now()
    out = [_model(r, held, title) for r, held, title in _listed(memory_path, now)]
    quiet = [NoticedModel(project=n["project"], project_name=n["projectName"], what=n["what"], day=n["day"])
             for n in reminders.noticed(memory_path, now=now, tz=_tz())]
    from api.services import later_pick

    local = now.astimezone(reminders.zone(_tz()))
    later = [LaterModel(**row) for row in later_pick.pick(memory_path, today=local.date(), now=now)]
    return ReminderListResponse(reminders=out, noticed=quiet, later=later, tz=_tz())


@router.get("/reminders", response_model=ReminderListResponse)
async def list_reminders(request: Request, response: Response, settings: Settings = Depends(get_settings)):
    mp = settings.memory_path
    etag = await run_in_threadpool(_etag, mp)
    if (hit := sync_service.conditional(request, response, etag)) is not None:
        return hit
    return await run_in_threadpool(_listing, mp)


async def _commit(memory_path, paths: list[str], action: str) -> None:
    if not paths:
        return
    message = git_service.build_commit_message(
        f"Reminder {_now().date().isoformat()}",
        [f"{p}: {action} (source: n/a, trigger: {TRIGGER})" for p in dict.fromkeys(paths)], authors=[reminders.USER])
    try:
        await git_service.commit_paths(memory_path, message, sorted(set(paths)))
    except Exception as exc:  # noqa: BLE001 — the write stands
        logger.warning(f"reminder commit skipped: {type(exc).__name__}")


def _raise_for(result: dict) -> None:
    action = result.get("action")
    if action == "not_found":
        raise HTTPException(404, "No such reminder")
    if action == "error":
        raise HTTPException(400, result.get("error") or "That couldn't be saved")


async def _write(memory_path, call, action: str) -> ReminderModel:
    async with _write_lock:
        result = await run_in_threadpool(call)
        _raise_for(result)
        await _commit(memory_path, result.get("paths") or [], action)
    title = await run_in_threadpool(reminders.conversation_title, memory_path, result["item"])
    return _model(result["item"], False, title)


@router.post("/reminders/{item_id}/done", response_model=ReminderModel)
@_admitted
async def done_reminder(item_id: str, body: DoneRequest | None = None, settings: Settings = Depends(get_settings)):
    mp = settings.memory_path
    done_at = reminders.parse_when(body.at) if body is not None and body.at else None
    if body is not None and body.at and done_at is None:
        raise HTTPException(422, "at is an ISO 8601 time")
    return await _write(mp, lambda: reminders.close(mp, item_id, outcome="done", by=reminders.USER, now=_now(),
                                                    done_at=done_at), "done")


@router.post("/reminders/{item_id}/drop", response_model=ReminderModel)
@_admitted
async def drop_reminder(item_id: str, settings: Settings = Depends(get_settings)):
    mp = settings.memory_path
    return await _write(mp, lambda: reminders.close(mp, item_id, outcome="dropped", by=reminders.USER, now=_now()),
                        "dropped")


@router.post("/reminders/{item_id}/later", response_model=ReminderModel)
@_admitted
async def later_reminder(item_id: str, body: LaterRequest, settings: Settings = Depends(get_settings)):
    mp = settings.memory_path
    due = reminders.parse_when(body.due)
    if due is None:
        raise HTTPException(422, "due is an ISO 8601 time")
    return await _write(mp, lambda: reminders.move(mp, item_id, due=due, by=reminders.USER, now=_now()), "moved")


@router.post("/reminders/later/{save_id}/{action}")
@_admitted
async def later_tap(save_id: str, action: str, settings: Settings = Depends(get_settings)):
    """The person's tap on a save the pick offered: ``done`` (read or watched it), ``skip`` (not this week), ``drop``
    (stop offering it). The save itself is never touched."""
    mp = settings.memory_path
    if action not in reminders.LATER_ACTIONS:
        raise HTTPException(404, "No such action")
    async with _write_lock:
        result = await run_in_threadpool(lambda: reminders.later_mark(mp, save_id, action, now=_now()))
        _raise_for(result)
        await _commit(mp, result.get("paths") or [], f"later {action}")
    return {"ok": True}

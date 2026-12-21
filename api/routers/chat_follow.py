"""G251: the chats Cicada follows on the person's yes. Routes over :mod:`api.services.chat_follow`.

The app holds every chat list, so the app does the finding. ``GET /sources/chat-follow`` lists each request with the
names of the person it is about, and what a conversation only named (``noticed``): the app says whether that chat had a
message in the last two weeks (``…/live``) and only a live one is asked about. For an approved one the app matches those names (and that person's Contacts card)
against its own list and posts the one chat it found (``…/chat``), or says it found none or several (``…/unmatched``).
The person can then pick the chat on the Followed list. ``…/stop`` ends a follow and keeps what was read.

``…/earlier`` opens a followed chat back to its first message, on the person's click.
``…/extend`` gives a follow a new end (the question's lengths: today, 1 week, 1 month, a date, always).

Every write is demo-gated, held under the bank's write admission and committed as the person's.
"""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import CamelModel
from api.routers.capture import refuse_capture_into_demo
from api.services import chat_follow, folder_source, telegram_account, write_admission

router = APIRouter()
_DEMO_GATE = [Depends(refuse_capture_into_demo)]
#: The states whose chat the app still has to find in its own list.
NAMED = ("noticed", "asked", "approved", "no_chat")


class FollowRow(CamelModel):
    key: str
    source: str
    label: str
    page: str
    name: str | None = None
    #: The page's title and aliases, for the app's own match against its chat list (:data:`NAMED` states only).
    names: list[str] = []
    state: str
    why: str | None = None
    reason: str | None = None
    episode: str | None = None
    raised_at: str | None = None
    decided_at: str | None = None
    decided_by: str | None = None
    conversation: str | None = None
    since: str | None = None
    reads_from: str | None = None
    last_mentioned: str | None = None
    last_message_at: str | None = None
    messages: int | None = None
    stopped_at: str | None = None
    stopped_why: str | None = None
    #: How long the person granted (``today`` | ``week`` | ``month`` | ``until`` | ``always``) and when it ends (ISO,
    #: null for always); on a request that is following, approved or waiting for its chat.
    duration: str | None = None
    until: str | None = None
    #: The inbox question waiting for the person (``asked`` only), e.g. ``inbox/inbox-012.md``.
    item: str | None = None
    by: str | None = None


class FollowList(CamelModel):
    allow_all: dict[str, bool]
    follows: list[FollowRow]
    #: Conversations that named a chat, before anything is asked: the app looks whether each chat is live and answers
    #: with ``…/live`` (2026-12-21). Apart from ``follows``, so a list of what is followed never shows one.
    noticed: list[FollowRow] = []


class FollowLive(CamelModel):
    #: Whether that person's chat had a message in the last two weeks. No date: only the app sees the chat list.
    live: bool


class FollowChat(CamelModel):
    id: str = Field(min_length=16, max_length=64)
    name: str | None = Field(None, max_length=200)


class Extend(CamelModel):
    #: ``today`` | ``week`` | ``month`` | ``until`` | ``always`` (the question's own lengths). ``until`` is the end the
    #: app sends for ``today`` and ``until``: ISO 8601 with an offset.
    duration: str
    until: str | None = Field(None, max_length=64)


class AllowAll(CamelModel):
    source: str
    on: bool


def _list(memory_path) -> FollowList:
    data = chat_follow.load(memory_path)
    rows, noticed = [], []
    for row in chat_follow.rows(memory_path):
        state = row["state"]
        if state == "quiet" or (state == "noticed" and not chat_follow.notice_waits(row)):
            continue
        names = chat_follow.names_for(memory_path, row["page"]) if state in NAMED else []
        (noticed if state == "noticed" else rows).append(
            FollowRow(**{k: v for k, v in row.items() if v is not None}, names=names))
    return FollowList(allow_all=data["allow_all"], follows=rows, noticed=noticed)


async def _commit(memory_path, paths: list[str], subject: str) -> None:
    await folder_source.commit_paths_for(memory_path, paths, subject=subject, trigger=chat_follow.TRIGGER_FOLLOW)


@router.get("/sources/chat-follow", response_model=FollowList)
async def list_follows(settings: Settings = Depends(get_settings)):
    return await run_in_threadpool(_list, settings.memory_path)


@router.post("/sources/chat-follow/{key}/chat", response_model=FollowList, dependencies=_DEMO_GATE)
@write_admission.route()
async def follow_chat(key: str, req: FollowChat, background: BackgroundTasks,
                      settings: Settings = Depends(get_settings)):
    """The app found the person's chat for an approved request (or the person picked it): tick it and read back two
    weeks. A Telegram chat must be one-to-one, and the person's Yes carried their confirmation that the other person
    agreed (ruling 47a), kept with its date outside the bank, as the Telegram tick keeps it."""
    rec = chat_follow.load(settings.memory_path)["follows"].get(key)
    if rec is None:
        raise HTTPException(404, "No such chat request.")
    if rec["source"] == "telegram":
        if not await telegram_account.ACCOUNT.one_to_one(req.id):
            raise HTTPException(422, "Only a one-to-one Telegram chat with a person can be read.")
        if rec.get("decided_by") != "person":
            raise HTTPException(409, "Telegram needs the person's own yes, with the other person's agreement.")
    try:
        paths = await run_in_threadpool(chat_follow.follow_chat, settings.memory_path, key, req.id, req.name or "")
    except chat_follow.FollowError as exc:
        raise HTTPException(409, str(exc)) from exc
    if rec["source"] == "telegram":
        telegram_account.set_consent(req.id, True)
        # Telegram is read by this backend, not the app: the two weeks come from its history read, oldest first (at
        # most `HISTORY_CAP`), and the tick's `reads_from` drops everything older (`chat_live.ingest`).
        from api.routers.chat_sources import _read_history

        background.add_task(_read_history, req.id)
    await _commit(settings.memory_path, paths, "Chat follow started")
    return await run_in_threadpool(_list, settings.memory_path)


@router.post("/sources/chat-follow/{key}/live", response_model=FollowList, dependencies=_DEMO_GATE)
@write_admission.route()
async def look(key: str, req: FollowLive, settings: Settings = Depends(get_settings)):
    """The app looked at its chat list for a noticed chat, or one asked about: a live one is offered, a quiet one is
    dropped without asking. Cicada's own commit; the person has said nothing."""
    try:
        paths = await run_in_threadpool(chat_follow.settle_notice, settings.memory_path, key, req.live)
    except chat_follow.FollowError as exc:
        raise HTTPException(409, str(exc)) from exc
    await run_in_threadpool(chat_follow.commit_notice, settings.memory_path, paths)
    return await run_in_threadpool(_list, settings.memory_path)


@router.post("/sources/chat-follow/{key}/earlier", response_model=FollowList, dependencies=_DEMO_GATE)
@write_admission.route()
async def earlier(key: str, settings: Settings = Depends(get_settings)):
    """The person's ask: read this followed chat back to its first message (WhatsApp and Messages)."""
    try:
        paths = await run_in_threadpool(chat_follow.read_earlier, settings.memory_path, key)
    except chat_follow.FollowError as exc:
        raise HTTPException(409, str(exc)) from exc
    await _commit(settings.memory_path, paths, "Chat follow: earlier messages")
    return await run_in_threadpool(_list, settings.memory_path)


@router.post("/sources/chat-follow/{key}/unmatched", response_model=FollowList, dependencies=_DEMO_GATE)
@write_admission.route()
async def unmatched(key: str, settings: Settings = Depends(get_settings)):
    try:
        paths = await run_in_threadpool(chat_follow.mark_unmatched, settings.memory_path, key)
    except chat_follow.FollowError as exc:
        raise HTTPException(409, str(exc)) from exc
    await _commit(settings.memory_path, paths, "Chat follow: no single chat found")
    return await run_in_threadpool(_list, settings.memory_path)


@router.post("/sources/chat-follow/{key}/stop", response_model=FollowList, dependencies=_DEMO_GATE)
@write_admission.route()
async def stop(key: str, settings: Settings = Depends(get_settings)):
    """The person's Stop: no more reads; what was read stays (owner 2026-11-30)."""
    try:
        paths, rec = await run_in_threadpool(chat_follow.stop, settings.memory_path, key)
    except chat_follow.FollowError as exc:
        raise HTTPException(409, str(exc)) from exc
    if rec.get("source") == "telegram" and rec.get("conversation") and not rec.get("ticked_before"):
        telegram_account.set_consent(rec["conversation"], False)
    await _commit(settings.memory_path, paths, "Chat follow stopped")
    return await run_in_threadpool(_list, settings.memory_path)


@router.post("/sources/chat-follow/{key}/extend", response_model=FollowList, dependencies=_DEMO_GATE)
@write_admission.route()
async def extend(key: str, req: Extend, settings: Settings = Depends(get_settings)):
    """Give a follow a new end, by the question's own lengths. For a request that is following, approved or waiting for
    its chat; ``until`` without a future end time is refused (400)."""
    try:
        paths = await run_in_threadpool(chat_follow.extend, settings.memory_path, key, req.duration, req.until)
    except chat_follow.FollowError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await _commit(settings.memory_path, paths, "Chat follow extended")
    return await run_in_threadpool(_list, settings.memory_path)


@router.put("/sources/chat-follow/allow-all", response_model=FollowList, dependencies=_DEMO_GATE)
@write_admission.route()
async def allow_all(req: AllowAll, settings: Settings = Depends(get_settings)):
    """The person's per-source "allow all" switch (off by default, said in the app to read other people's messages
    without asking). Not for Telegram."""
    try:
        paths = await run_in_threadpool(chat_follow.set_allow_all, settings.memory_path, req.source, req.on)
    except chat_follow.FollowError as exc:
        raise HTTPException(422, str(exc)) from exc
    await _commit(settings.memory_path, paths, "Chat follow: allow all " + ("on" if req.on else "off"))
    return await run_in_threadpool(_list, settings.memory_path)

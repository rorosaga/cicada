"""The phone's Ask, its search and its Memory tab (ruling 117, owner 2026-12-21): `phone_memory` with a device's own token.

Words travel in a body, never in an address, so no access log holds what a person looked for.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from api.config import Settings, get_settings
from api.services import phone_memory

router = APIRouter()
_running: set[asyncio.Task] = set()


class FindRequest(BaseModel):
    query: str = Field(max_length=phone_memory.QUERY_MAX)
    whole: bool = False


class PhoneAskRequest(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")
    query: str = Field(min_length=1, max_length=phone_memory.QUERY_MAX)
    # Ruling 120: this phone shows an open question under the answer; the ids are the ones the conversation has shown.
    withQuestion: bool = False
    skipQuestions: list[str] = Field(default_factory=list, max_length=200)


def _device(request: Request):
    device = getattr(request.state, "device", None)
    if device is None:
        raise HTTPException(status_code=400, detail="Only a device's own token asks here.")
    return device


@router.get("/capture/memory")
async def memory_groups(settings: Settings = Depends(get_settings)):
    """The Memory tab: each group of pages with its count and its most recently heard pages by name."""
    return {"groups": await asyncio.to_thread(phone_memory.groups, Path(settings.memory_path))}


@router.get("/capture/memory/{group}")
async def memory_group(group: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=phone_memory.PAGE_MAX),
                       settings: Settings = Depends(get_settings)):
    """One group's pages by name, most recently heard first, a stretch at a time."""
    got = await asyncio.to_thread(phone_memory.group, Path(settings.memory_path), group, offset=offset, limit=limit)
    if got is None:
        raise HTTPException(status_code=404, detail="No such group")
    return got


@router.post("/capture/find")
async def find_pages(body: FindRequest, settings: Settings = Depends(get_settings)):
    """Pages for the words the phone's box holds: ``[{id, name, type}]``. Writes nothing, keeps nothing."""
    return {"pages": await asyncio.to_thread(phone_memory.find, Path(settings.memory_path), body.query, whole=body.whole)}


@router.post("/capture/ask", status_code=202)
async def phone_ask(body: PhoneAskRequest, request: Request, settings: Settings = Depends(get_settings)):
    """Ask the memory a question. Answers at once with its id; the answer is read at ``GET /capture/ask/{id}``, so it
    is waiting when the person comes back to the app. The same id sent twice is one question."""
    from api.services import engine_select

    device, memory = _device(request), str(settings.memory_path)
    try:
        new = phone_memory.asks.start(device.id, body.id, memory)
    except phone_memory.TooMany as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None
    if new:
        async def run() -> None:
            try:
                resolved, _why = await engine_select.resolve_settings(settings, user_triggered=True)
                got = await asyncio.to_thread(phone_memory.answer, Path(memory), body.query, resolved=resolved,
                                              skip=body.skipQuestions if body.withQuestion else None)
            except Exception:  # noqa: BLE001 - no engine to resolve: said as any other fault
                got = phone_memory.failed()
            phone_memory.asks.finish(device.id, body.id, got)

        task = asyncio.create_task(run())
        _running.add(task)
        task.add_done_callback(_running.discard)
    return phone_memory.asks.get(device.id, body.id, memory)


@router.get("/capture/ask/{ask_id}")
async def phone_answer(ask_id: str, request: Request, settings: Settings = Depends(get_settings)):
    """The asking device's own question as it stands: ``working``, or ``done`` with the answer. 404 once it is gone."""
    got = phone_memory.asks.get(_device(request).id, ask_id, str(settings.memory_path))
    if got is None:
        raise HTTPException(status_code=404, detail="No such question")
    return got

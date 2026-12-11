"""The sealed door's three posts (``api/services/carried_door.py`` says what they are and what bounds them)."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse

from api.config import Settings, get_settings
from api.services import agent_seen, carried_door, sync_door

router = APIRouter()
SEALED = "application/octet-stream"


def _refused(exc: carried_door.Refused) -> HTTPException:
    return HTTPException(status_code=exc.status, detail="Not found" if exc.status == 404 else "Try again in a minute")


@router.post("/door/keys")
async def door_keys(request: Request, settings: Settings = Depends(get_settings)):
    carried = carried_door.get(request.app, settings.memory_path)
    who = carried_door.source(request)
    try:
        carried.admit(who)
    except carried_door.Refused as exc:
        raise _refused(exc) from None
    raw = b""
    try:
        async with asyncio.timeout(sync_door.HELLO_TIMEOUT_S):
            async for chunk in request.stream():
                raw += chunk
                if len(raw) > 256:
                    break
    except TimeoutError:
        raw = b""
    found = await run_in_threadpool(carried_door.keys_for, carried_door.parse_keys_ask(raw)) if len(raw) <= 256 else None
    carried.settle(who, found is not None)
    if found is None:
        raise _refused(carried_door.Refused())
    return found


@router.post("/door/hello")
async def door_hello(request: Request, settings: Settings = Depends(get_settings)):
    carried = carried_door.get(request.app, settings.memory_path)
    how = agent_seen.how_from_request(peer=request.client.host if request.client else None, headers=request.headers,
                                      device=True)
    try:
        return Response(await carried.hello(request.stream(), carried_door.source(request), how), media_type=SEALED)
    except carried_door.Refused as exc:
        raise _refused(exc) from None


@router.post("/door/frames/{session}")
async def door_frames(session: str, request: Request, settings: Settings = Depends(get_settings)):
    try:
        answer = await carried_door.get(request.app, settings.memory_path).frames(session, request.stream())
    except carried_door.Refused as exc:
        raise _refused(exc) from None
    return StreamingResponse(answer, media_type=SEALED)

"""Settings → Storage (owner 2026-12-05): how much room Cicada takes on this computer, and where (``storage_usage``).

``GET /storage`` answers at once with the last numbers (an ETag; a 304 when the app holds them) and starts a new measure
in the background when they are over a minute old; ``measuring`` says one is running, and the app reads again until it
ends. ``POST /storage/refresh`` starts one now. ``POST /storage/clear`` clears one disposable row. ``PUT /storage/app``
is the app's own totals, which it measures itself (the backend never reads ``~/Library``). The server's own token only
(``auth.MASTER_ONLY_PREFIXES``).
"""
from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.config import Settings, get_settings
from api.services import storage_usage

router = APIRouter()


class ClearBody(BaseModel):
    kind: Literal["word_index", "logos", "previews", "working"]


class AppBody(BaseModel):
    caches: int = Field(..., ge=0, le=1 << 50)
    support: int = Field(..., ge=0, le=1 << 50)


@router.get("/storage")
async def get_storage(request: Request, settings: Settings = Depends(get_settings)):
    body = await asyncio.to_thread(storage_usage.snapshot, settings.memory_root)
    etag = storage_usage.etag(body)
    headers = {"ETag": etag, "Cache-Control": "no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=_dumps(body), media_type="application/json", headers=headers)


@router.post("/storage/refresh", status_code=202)
async def refresh_storage(settings: Settings = Depends(get_settings)) -> dict:
    started = storage_usage.refresh(settings.memory_root)
    return {"measuring": True, "started": started}


@router.post("/storage/clear")
async def clear_storage(body: ClearBody, settings: Settings = Depends(get_settings)) -> dict:
    try:
        freed = await asyncio.to_thread(storage_usage.clear, body.kind, settings.memory_root, settings.memory_path)
    except storage_usage.ClearRefused as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"kind": body.kind, "freedBytes": freed, "measuring": True}


@router.put("/storage/app")
async def put_app_storage(body: AppBody) -> dict:
    await asyncio.to_thread(storage_usage.set_app, body.caches, body.support)
    return {"ok": True}


def _dumps(body: dict) -> bytes:
    import json

    return json.dumps(body, separators=(",", ":")).encode()

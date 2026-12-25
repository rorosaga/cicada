"""Bringing a second home in (G132 slice "bring-in" 4 and 5, ruling 109): the routes.

On the home (A), behind the bearer like every route: plan from a paired device, read the review, apply with the ticks,
cancel, undo, and the History rows. The work runs in this backend's thread (Sleep's state is per process).

On the second home (B), under ``/sync/bring-in/source/``: an open path like ``/sync/peer`` that checks the caller
itself (``home_move.peer_caller``: a device of the group, by its token, relay key or door), and serves a bring-in only
to the device it sealed for. Answers ids, shas and counts; the bundle and the stores travel only on the group's path.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings

router = APIRouter(prefix="/sync/bring-in")
SOURCE_PREFIX = "/sync/bring-in/source/"


def _refused(exc) -> JSONResponse:
    return JSONResponse(status_code=getattr(exc, "status", 409), content={"code": exc.code, "detail": str(exc)})


# --------------------------------------------------------------------------------------------------- on the home (A)

class PlanBody(BaseModel):
    device: str = Field(..., max_length=64)


class ApplyBody(BaseModel):
    #: B page id → the A page to join it into, or null for none. Absent: the plan's pre-ticked pairs.
    ticks: dict[str, str | None] | None = None
    #: The bring-in of an earlier file of the same pages, taken back first (G279).
    replace: str | None = Field(None, max_length=64)


@router.post("/plan")
async def post_plan(body: PlanBody, settings: Settings = Depends(get_settings)):
    """The person's "Bring it in" on a paired device: B seals and sends; A plans (no write, no model). 202; the sheet
    follows ``GET /sync/bring-in``."""
    from api.services import bring_in_remote

    try:
        out = bring_in_remote.start("plan", settings.memory_path, device=body.device.strip())
    except bring_in_remote.RemoteRefused as exc:
        return _refused(exc)
    return JSONResponse(status_code=202, content=out)


@router.get("")
async def get_job():
    """The running or last job: ``{kind, mergeId, running, step, state, result | code + detail}``."""
    from api.services import bring_in_remote

    return bring_in_remote.status()


@router.get("/history")
async def get_history():
    """The Sleep page's History rows: one per bring-in, with Undo while its 30 days last."""
    from api.services import bring_in_remote

    return {"rows": await run_in_threadpool(bring_in_remote.history_rows)}


@router.get("/kept")
async def get_kept():
    """This computer's own memories that were brought into another one, kept for the undo (and removable after it)."""
    from api.services import bring_in_source

    return {"kept": await run_in_threadpool(bring_in_source.kept)}


@router.post("/kept/{name}/remove")
async def post_remove_kept(name: str):
    """The person removed a kept memory once its undo window is over: moved to the trash."""
    from api.services import bring_in_source

    try:
        await run_in_threadpool(bring_in_source.remove_kept, name)
    except bring_in_source.SourceRefused as exc:
        return _refused(exc)
    return {"removed": True}


@router.get("/offer")
async def get_offer(device: str = Query(..., max_length=64), settings: Settings = Depends(get_settings)):
    """Whether that paired computer holds a memory of its own, and how many conversations."""
    from api.services import bring_in_remote

    try:
        return await run_in_threadpool(bring_in_remote.offer, settings.memory_path, device.strip())
    except bring_in_remote.RemoteRefused as exc:
        return _refused(exc)


@router.get("/{merge_id}")
async def get_review(merge_id: str, settings: Settings = Depends(get_settings)):
    from api.services import bring_in, bring_in_remote

    if not bring_in.MERGE_ID_RE.match(merge_id):
        raise HTTPException(status_code=404)
    try:
        return await run_in_threadpool(bring_in_remote.review, settings.memory_path, merge_id)
    except bring_in_remote.RemoteRefused as exc:
        return _refused(exc)


@router.post("/{merge_id}/apply")
async def post_apply(merge_id: str, body: ApplyBody, settings: Settings = Depends(get_settings)):
    from api.services import bring_in, bring_in_remote

    if not bring_in.MERGE_ID_RE.match(merge_id):
        raise HTTPException(status_code=404)
    try:
        out = bring_in_remote.start("apply", settings.memory_path, merge_id=merge_id, ticks=body.ticks,
                                     replace=body.replace)
    except bring_in_remote.RemoteRefused as exc:
        return _refused(exc)
    return JSONResponse(status_code=202, content=out)


@router.post("/{merge_id}/cancel")
async def post_cancel(merge_id: str, settings: Settings = Depends(get_settings)):
    from api.services import bring_in, bring_in_remote

    if not bring_in.MERGE_ID_RE.match(merge_id):
        raise HTTPException(status_code=404)
    try:
        return await run_in_threadpool(bring_in_remote.cancel, settings.memory_path, merge_id)
    except bring_in_remote.RemoteRefused as exc:
        return _refused(exc)


@router.post("/{merge_id}/undo")
async def post_undo(merge_id: str, settings: Settings = Depends(get_settings)):
    """The whole bring-in taken back (30 days), then the other computer a home again. 202; refused with the pages
    that changed since (``changed``) comes back on ``GET /sync/bring-in``."""
    from api.services import bring_in, bring_in_remote

    if not bring_in.MERGE_ID_RE.match(merge_id):
        raise HTTPException(status_code=404)
    try:
        out = bring_in_remote.start("undo", settings.memory_path, merge_id=merge_id)
    except bring_in_remote.RemoteRefused as exc:
        return _refused(exc)
    return JSONResponse(status_code=202, content=out)


# --------------------------------------------------------------------------------------------------- on the source (B)

class SourceBody(BaseModel):
    mergeId: str = Field(..., max_length=64)
    outcome: str | None = Field(None, max_length=16)
    token: str | None = Field(None, max_length=256)


async def _caller(request: Request, settings: Settings) -> dict:
    """The calling device's registry row, or 401. B's own memory only: never a demo bank."""
    from api.services import auth, home_move

    token = auth.credential(request.headers.get("authorization"))
    relay_ed = request.scope.get(auth.RELAY_SENDER_SCOPE)
    door = request.scope.get(auth.DOOR_DEVICE_SCOPE)
    device = await run_in_threadpool(home_move.peer_caller, settings.memory_path, token, relay_ed, door)
    if device is None:
        raise HTTPException(status_code=401, detail="missing or invalid bearer token")
    r = await run_in_threadpool(lambda: home_move.row(home_move.registry_rows_for_door(settings.memory_path), device))
    return r or {"id": device}


def _sealed_for_caller(settings: Settings, merge_id: str, caller: dict) -> Path:
    """The memory sealed for ``caller`` under ``merge_id`` (this computer's own: `bring_in_source.source_path`)."""
    from api.services import bring_in_source

    try:
        memory_path = bring_in_source.source_path(settings.memory_path)
    except bring_in_source.SourceRefused:
        raise HTTPException(status_code=404) from None
    state = bring_in_source.sealed_for(memory_path)
    if state is None or state.get("mergeId") != merge_id or (state.get("to") or {}).get("id") != caller.get("id"):
        raise HTTPException(status_code=404)
    return memory_path


@router.get("/source/offer")
async def get_source_offer(request: Request, settings: Settings = Depends(get_settings)):
    from api.services import bring_in_source

    await _caller(request, settings)
    return await run_in_threadpool(bring_in_source.offer, settings.memory_path)


@router.post("/source/seal")
async def post_source_seal(body: SourceBody, request: Request, settings: Settings = Depends(get_settings)):
    from api.services import bring_in, bring_in_source

    caller = await _caller(request, settings)
    if not bring_in.MERGE_ID_RE.match(body.mergeId):
        raise HTTPException(status_code=404)
    to = {k: caller.get(k) for k in ("id", "name", "address")}

    def seal() -> dict:
        return bring_in_source.seal(bring_in_source.source_path(settings.memory_path), to, body.mergeId)

    try:
        return await run_in_threadpool(seal)
    except bring_in_source.SourceRefused as exc:
        return _refused(exc)


@router.get("/source/bundle")
async def get_source_bundle(request: Request, mergeId: str = Query(..., max_length=64),
                            settings: Settings = Depends(get_settings)):
    from api.services import bring_in_source

    caller = await _caller(request, settings)
    memory_path = await run_in_threadpool(_sealed_for_caller, settings, mergeId, caller)
    tmp = Path(tempfile.mkdtemp(prefix="cicada-bring-in-"))
    out = tmp / "b.bundle"
    try:
        sha = await run_in_threadpool(bring_in_source.bundle, memory_path, out)
    except bring_in_source.SourceRefused as exc:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)
        return _refused(exc)

    def cleanup() -> None:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)

    return FileResponse(out, media_type="application/x-git-bundle", headers={"X-Cicada-Head": sha},
                        background=BackgroundTask(cleanup))


@router.get("/source/stores")
async def get_source_stores(request: Request, mergeId: str = Query(..., max_length=64),
                            settings: Settings = Depends(get_settings)):
    from api.services import bring_in_source

    caller = await _caller(request, settings)
    memory_path = await run_in_threadpool(_sealed_for_caller, settings, mergeId, caller)
    try:
        return await run_in_threadpool(bring_in_source.stores, memory_path)
    except bring_in_source.SourceRefused as exc:
        return _refused(exc)


@router.post("/source/finish")
async def post_source_finish(body: SourceBody, request: Request, settings: Settings = Depends(get_settings)):
    """``done``: this computer follows the caller as a device (restarts in a moment); ``aborted``: it is a home
    again."""
    from api.services import bring_in_source

    caller = await _caller(request, settings)
    outcome = "done" if body.outcome == "done" else "aborted"
    if outcome == "done" and await run_in_threadpool(bring_in_source.done_for, body.mergeId, caller.get("id")):
        return {"outcome": "done"}
    memory_path = await run_in_threadpool(_sealed_for_caller, settings, body.mergeId, caller)
    into = {k: caller.get(k) for k in ("id", "name", "address")}
    try:
        return await run_in_threadpool(lambda: bring_in_source.finish(memory_path, outcome, into=into,
                                                                      token=body.token))
    except bring_in_source.SourceRefused as exc:
        return _refused(exc)


@router.post("/source/restore")
async def post_source_restore(body: SourceBody, request: Request, settings: Settings = Depends(get_settings)):
    """The home undid the bring-in: this computer is a home again from its kept memory (restarts in a moment)."""
    from api.services import bring_in_source

    caller = await _caller(request, settings)
    try:
        return await run_in_threadpool(bring_in_source.restore_for, settings.memory_path, body.mergeId,
                                       caller.get("id"))
    except bring_in_source.SourceRefused as exc:
        return _refused(exc)

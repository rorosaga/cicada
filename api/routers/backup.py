"""Backup to one of the person's own computers (G282; ``backup``, ``backup_store``).

The person's routes (this computer's own token for every write, ``auth.MASTER_ONLY_WRITE_PREFIXES``):
``GET /backup`` (what the Devices page shows), ``PUT /backup/place`` (the computer chosen, or off), ``POST /backup/now``,
``POST /backup/restore`` (on the home: a version becomes a new memory; on the backup computer: a plain memory folder at
``to``), ``DELETE /backup/restore/{id}`` (the finished line goes).

The backup computer's routes, on the home, with its own device token and only that computer's
(``backup.check_device``): ``GET /backup/device/plan``, ``GET /backup/device/pack``, ``GET /backup/device/purge``,
``POST /backup/device/report``, ``PUT /backup/device/restore/{id}/part/{n}``, ``POST /backup/device/restore/{id}/done``
and ``.../failed``. None of them changes or removes a version on the backup computer: there is no such route.
"""
from __future__ import annotations

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from api.services import auth, backup, runtime_layout

router = APIRouter()


def _refused(exc: backup.Refused) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"code": exc.code, "detail": exc.sentence})


class PlaceBody(BaseModel):
    device: str | None = Field(None, max_length=80)


class RestoreBody(BaseModel):
    bank: str = Field(..., max_length=64)
    version: str = Field(..., max_length=16)
    to: str | None = Field(None, max_length=1024)


@router.get("/backup")
async def get_backup():
    return await run_in_threadpool(backup.status_body)


@router.put("/backup/place")
async def put_place(body: PlaceBody):
    if runtime_layout.is_replica():
        return _refused(backup.Refused("Choose the backup computer on the computer that holds your memory."))
    try:
        return await run_in_threadpool(backup.set_place, body.device)
    except backup.Refused as exc:
        return _refused(exc)


@router.post("/backup/now")
async def post_now():
    if runtime_layout.is_replica():
        out = await run_in_threadpool(lambda: backup.run_once(force=True))
        return {**out, **backup.local_status()}
    try:
        return await run_in_threadpool(backup.request_now)
    except backup.Refused as exc:
        return _refused(exc)


@router.post("/backup/restore")
async def post_restore(body: RestoreBody):
    try:
        if runtime_layout.is_replica():
            if not body.to:
                raise backup.Refused("Name a folder to restore into (`--to`).", 400, "no_folder")
            return await run_in_threadpool(backup.local_restore, body.bank, body.version, body.to)
        return await run_in_threadpool(backup.ask_restore, body.bank, body.version)
    except backup.Refused as exc:
        return _refused(exc)


@router.delete("/backup/restore/{rid}")
async def delete_restore(rid: str):
    await run_in_threadpool(backup.dismiss_restore, rid)
    return {"ok": True}


# --- the backup computer's own routes (its device token) -----------------------------------------------------------

def _device(request: Request):
    device = auth.request_device(request)
    backup.check_device(device)
    return device


@router.get("/backup/device/plan")
async def device_plan(request: Request):
    return await run_in_threadpool(backup.plan, auth.request_device(request))


@router.get("/backup/device/pack")
async def device_pack(request: Request, bank: str = Query(..., max_length=64), have: str = Query("", max_length=9000)):
    try:
        _device(request)
        bundle, folder = await run_in_threadpool(backup.build_pack, bank, [s for s in have.split(",") if s])
    except backup.Refused as exc:
        return _refused(exc)
    if bundle is None:
        return Response(status_code=204)
    import shutil

    return FileResponse(bundle, media_type="application/x-git-bundle",
                        background=BackgroundTask(shutil.rmtree, folder, True))


@router.get("/backup/device/purge")
async def device_purge(request: Request, bank: str = Query(..., max_length=64), gen: int = Query(..., ge=1)):
    try:
        _device(request)
        record = await run_in_threadpool(backup.purge_record, bank, gen)
    except backup.Refused as exc:
        return _refused(exc)
    if record is None:
        return JSONResponse(status_code=404, content={"code": "no_map", "detail": "No map was kept for that delete."})
    return record


@router.post("/backup/device/report")
async def device_report(request: Request):
    try:
        device = _device(request)
        body = await request.json()
        await run_in_threadpool(backup.take_report, device, body if isinstance(body, dict) else {})
    except backup.Refused as exc:
        return _refused(exc)
    except ValueError:
        return JSONResponse(status_code=400, content={"code": "bad_request", "detail": "Not a report."})
    return {"ok": True}


@router.put("/backup/device/restore/{rid}/part/{n}")
async def device_restore_part(request: Request, rid: str, n: int):
    try:
        device = _device(request)
        data = await request.body()
        return await run_in_threadpool(backup.take_part, device, rid, n, data)
    except backup.Refused as exc:
        return _refused(exc)


class DoneBody(BaseModel):
    sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    size: int = Field(..., ge=1)


@router.post("/backup/device/restore/{rid}/done")
async def device_restore_done(request: Request, rid: str, body: DoneBody):
    try:
        device = _device(request)
        return await run_in_threadpool(backup.finish_restore, device, rid, body.sha256, body.size)
    except backup.Refused as exc:
        return _refused(exc)


class FailedBody(BaseModel):
    problem: str = Field("", max_length=300)


@router.post("/backup/device/restore/{rid}/failed")
async def device_restore_failed(request: Request, rid: str, body: FailedBody):
    try:
        device = _device(request)
        return await run_in_threadpool(backup.fail_restore, device, rid, body.problem)
    except backup.Refused as exc:
        return _refused(exc)

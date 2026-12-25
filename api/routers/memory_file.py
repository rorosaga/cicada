"""A memory as one file, for the person's other Mac (G279, `memory_file`): the routes.

Making it: ``POST /banks/{name}/export/for-my-mac``. Opening one takes three steps, so the person sees what a file is
before anything of theirs is touched: the bytes arrive (``POST /memory-files``), its password opens it
(``…/open``), and they say what to do with it (``…/use``). Every step is asked for on this computer only: a password
never crosses a network. Bodies with a password are read by hand, because a model's 422 answer repeats what it was sent.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.routers.banks import EXPORT_WAITS, _activated, _refuse_switch_during_drain, only_here
from api.services import bank_registry, for_someone, memory_file, private_store, sealed_export

router = APIRouter()
HERE = "Do this on the computer that keeps this memory."
SLEEPING = "A Sleep cycle is running. Open this when it finishes."


def _refused(exc: memory_file.FileRefused) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"code": exc.code, "detail": str(exc)})


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    return body if isinstance(body, dict) else {}


def _sleeping() -> bool:
    from api.services import sleep_cycle

    return sleep_cycle.get_sleep_state().status == "running"


@router.post("/banks/{name}/export/for-my-mac")
async def export_for_my_mac(name: str, request: Request, settings: Settings = Depends(get_settings)):
    """``{"password": "…", "numbers": true, "recentlyDeleted": true}`` in, the ``.cicada`` file out: everything in the
    memory, with its history. ``false`` leaves the hidden phone numbers or Recently Deleted out. 409 while Sleep runs."""
    only_here(request, HERE)
    body = await _body(request)
    try:
        password = sealed_export.clean_password(body.get("password"))
    except sealed_export.SealError as exc:
        raise HTTPException(400, str(exc)) from None
    if _sleeping():
        raise HTTPException(409, EXPORT_WAITS)
    try:
        path = await run_in_threadpool(lambda: memory_file.make(
            settings.memory_root, name, password, numbers=body.get("numbers") is not False,
            deleted=body.get("recentlyDeleted") is not False))
    except bank_registry.UnknownBank as exc:
        raise HTTPException(404, str(exc))
    except memory_file.FileRefused as exc:
        return _refused(exc)
    except sealed_export.SealError as exc:
        raise HTTPException(500, memory_file.FAILED if str(exc) == sealed_export.FAILED else str(exc)) from None
    return FileResponse(path, media_type="application/octet-stream", filename=path.name,
                        background=BackgroundTask(private_store.unlink, path, missing_ok=True))


@router.post("/banks/{name}/export/for-someone/look")
async def look_for_someone(name: str, request: Request, settings: Settings = Depends(get_settings)):
    """``{"pages": ["<id>", …]}`` in, a project standing for its pages; every line they would give out, each saying
    whether it goes, waits for a tick or never goes (`for_someone.look`). Nothing is written."""
    only_here(request, HERE)
    body = await _body(request)
    pages = body.get("pages")
    if not isinstance(pages, list) or not all(isinstance(p, str) for p in pages):
        raise HTTPException(400, "Say which pages.")
    try:
        return await run_in_threadpool(lambda: for_someone.look(settings.memory_root, name, pages))
    except bank_registry.UnknownBank as exc:
        raise HTTPException(404, str(exc))
    except memory_file.FileRefused as exc:
        return _refused(exc)


@router.post("/banks/{name}/export/for-someone")
async def export_for_someone(name: str, request: Request, settings: Settings = Depends(get_settings)):
    """``{"to": "…", "lines": {"<page>": ["<line id>", …]}, "password": "…" | null}`` in, the ``.cicada`` file out:
    those lines and nothing else. ``"of"``: the pages the look was asked about, which name the file. 409 while Sleep runs, or when one of them changed since it was looked at."""
    only_here(request, HERE)
    body = await _body(request)
    lines = body.get("lines")
    if not isinstance(lines, dict) or not all(isinstance(v, list) and all(isinstance(i, str) for i in v)
                                              for v in lines.values()):
        raise HTTPException(400, "Say which lines.")
    of = body.get("of")
    if of is not None and not (isinstance(of, list) and all(isinstance(p, str) for p in of)):
        raise HTTPException(400, "Say which pages.")
    if "password" not in body:      # a file with no password is asked for, never what a missing word gives
        raise HTTPException(400, "Say the password, or that there is none.")
    if _sleeping():
        raise HTTPException(409, EXPORT_WAITS)
    try:
        path = await run_in_threadpool(lambda: for_someone.make(
            settings.memory_root, name, body.get("to"), lines, body["password"], of=of))
    except bank_registry.UnknownBank as exc:
        raise HTTPException(404, str(exc))
    except memory_file.FileRefused as exc:
        return _refused(exc)
    except sealed_export.SealError as exc:
        status = 500 if str(exc) in (sealed_export.FAILED, sealed_export.MISSING) else 400
        raise HTTPException(status, memory_file.FAILED if str(exc) == sealed_export.FAILED else str(exc)) from None
    return FileResponse(path, media_type="application/octet-stream", filename=path.name,
                        background=BackgroundTask(private_store.unlink, path, missing_ok=True))


@router.post("/memory-files")
async def take_file(request: Request):
    """The file's bytes as the body. Answers what it is, before any password: ``{id, kind, sealed, made, cicada}``."""
    only_here(request, HERE)
    size = request.headers.get("content-length") or ""
    if not size.isdigit():
        raise HTTPException(411, "The file's size is missing.")
    if not await run_in_threadpool(memory_file.room_for, int(size)):
        raise HTTPException(507, memory_file.TOO_BIG)
    file_id, path = await run_in_threadpool(memory_file.begin)
    try:
        got = 0
        with private_store.open_write(path, exclusive=True) as fh:
            async for block in request.stream():
                got += len(block)
                if got > int(size):
                    break
                await run_in_threadpool(fh.write, block)
        if got != int(size):
            raise memory_file.FileRefused(memory_file.DAMAGED, "damaged", 422)
        return await run_in_threadpool(memory_file.look, file_id)
    except memory_file.FileRefused as exc:
        await run_in_threadpool(memory_file.drop, file_id)
        return _refused(exc)
    except BaseException:
        memory_file.drop(file_id)
        raise


@router.post("/memory-files/{file_id}/open")
async def open_file(file_id: str, request: Request, settings: Settings = Depends(get_settings)):
    """``{"password": "…"}`` in; what the file holds out, and what can be done with it here (``can``: ``open``,
    ``bring_in`` or ``beside``, with ``why``). Nothing of the open memory changes."""
    only_here(request, HERE)
    password = (await _body(request)).get("password")
    try:
        return await run_in_threadpool(memory_file.open_, file_id, password if isinstance(password, str) else None,
                                       settings.memory_path)
    except memory_file.FileRefused as exc:
        return _refused(exc)


@router.post("/memory-files/{file_id}/use")
async def use_file(file_id: str, request: Request, settings: Settings = Depends(get_settings)):
    """``{"as": "memory"}``: a memory of its own, and it opens (the memories, as ``GET /banks`` lists them).
    ``{"as": "bring_in"}``: the bring-in's review of it (202, followed on ``GET /sync/bring-in``). Somebody else's pages
    also need ``"from"``: ``{"page": "<their page here>"}`` or ``{"name": "…"}``, the person's own answer."""
    from api.services import bring_in_remote

    only_here(request, HERE)
    body = await _body(request)
    how, sender = body.get("as"), body.get("from")
    if how not in ("memory", "bring_in"):
        raise HTTPException(400, "Say what to do with the file: memory or bring_in.")
    if _sleeping():
        raise HTTPException(409, SLEEPING)
    try:
        if how == "bring_in":
            await run_in_threadpool(memory_file._opened, file_id)   # noqa: SLF001 - refused here, not in the job
            who = await run_in_threadpool(memory_file.sender, settings.memory_path, sender) if sender is not None else None
            return JSONResponse(status_code=202, content=bring_in_remote.start("plan", settings.memory_path,
                                                                              file_id=file_id, sender=who))
        _refuse_switch_during_drain()
        name = await run_in_threadpool(memory_file.as_memory, settings.memory_root, file_id)
    except memory_file.FileRefused as exc:
        return _refused(exc)
    except bring_in_remote.RemoteRefused as exc:
        return JSONResponse(status_code=exc.status, content={"code": exc.code, "detail": str(exc)})
    return await _activated(settings.memory_root, name, request, settings)


@router.delete("/memory-files/{file_id}")
async def drop_file(file_id: str, request: Request):
    """The person closed the sheet: the waiting file goes."""
    only_here(request, HERE)
    await run_in_threadpool(memory_file.drop, file_id)
    return {"removed": True}

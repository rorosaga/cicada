"""Recently Deleted (ruling 98 (2), (D)): the list, Restore, and an agent's request the person confirms or dismisses.

``GET /recently-deleted`` lists requests waiting for the person's OK first, then deletions newest first, each with the
days left. ``POST /recently-deleted/{id}/restore`` puts a deletion back; ``POST .../confirm`` does what an agent asked;
``POST .../dismiss`` drops the request. Every write holds the bank's write admission and refuses a demo bank. Counts and
ids only, plus each conversation's title.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.routers.capture import refuse_capture_into_demo
from api.services import private_store, recently_deleted as recently_deleted_service, write_admission

router = APIRouter()
_EPISODE = recently_deleted_service.EPISODE_STEM


class DeleteBody(BaseModel):
    episodes: list[str] = Field(..., min_length=1, max_length=200)
    forget: bool = False


def _episodes(settings: Settings, ids: list[str]) -> list[str]:
    out = [e for e in dict.fromkeys(ids) if _EPISODE.fullmatch(e or "")
           and private_store.exists(private_store.path(settings.memory_path, e))]
    if not out:
        raise HTTPException(404, "No such conversation.")
    return out


@router.post("/recently-deleted/preview")
async def preview(body: DeleteBody, settings: Settings = Depends(get_settings)) -> dict:
    """What "Delete and forget what it taught" would also remove for any conversations, wherever the app shows one (a
    page's sources, a fact's citation, a search result): counts only, nothing written."""
    from api.services import episode_forget, given_away

    eps = _episodes(settings, body.episodes)

    def read() -> dict:
        out = episode_forget.summary(settings.memory_path, episode_forget.plan(settings.memory_path, eps))
        return {**out, "given": given_away.of_conversations(settings.memory_path, eps)}   # G279: their copy stays

    return await run_in_threadpool(read)


@router.post("/recently-deleted", dependencies=[Depends(refuse_capture_into_demo)])
@write_admission.route(refuse=lambda: HTTPException(409, "Sleep is reading the memory; try again in a minute."))
async def delete(body: DeleteBody, settings: Settings = Depends(get_settings)) -> dict:
    """The person's Delete of any conversations, read or waiting, from wherever the app shows them (rulings 97, 98)."""
    from api.services import episode_delete, recently_deleted

    eps = _episodes(settings, body.episodes)
    try:
        return await run_in_threadpool(lambda: recently_deleted.delete(settings.memory_path, eps, forget=body.forget))
    except episode_delete.DeleteRefused as exc:
        raise HTTPException(409, str(exc)) from exc


def _busy() -> HTTPException:
    return HTTPException(409, "Sleep is reading the memory; try again in a minute.")


@router.get("/recently-deleted")
async def list_recently_deleted(settings: Settings = Depends(get_settings)) -> dict:
    from api.services import bank_trash, hard_delete, recently_deleted

    def read() -> list[dict]:
        # A deleted bank is one more deletion: its name, size and day, never a page (no Restore: a bank returns by hand).
        banks = bank_trash.rows(settings.memory_root)
        mine = recently_deleted.rows(settings.memory_path)
        waiting = [r for r in mine if r["state"] == "requested"]
        done = [r for r in mine if r["state"] != "requested"] + banks
        return waiting + sorted(done, key=lambda r: str(r.get("at") or ""), reverse=True)

    rows = await run_in_threadpool(read)
    return {"entries": rows, "days": recently_deleted.DAYS, "emptying": hard_delete.state(settings.memory_path),
            "problem": hard_delete.last_problem(settings.memory_path)}


def _start_emptying(settings: Settings, ids: list[str] | None) -> dict:
    from api.services import bank_trash, hard_delete, recently_deleted

    if write_admission.probe():
        raise _busy()
    if ids is not None:
        known = {e.get("id") for e in recently_deleted.load(settings.memory_path) if e.get("state") == "deleted"}
        known |= bank_trash.ids(settings.memory_root)
        if not set(ids) & known:
            raise HTTPException(404, "It is no longer in Recently Deleted.")
    if not hard_delete.start(settings.memory_path, ids, root=settings.memory_root):
        raise HTTPException(409, "Recently Deleted is already being emptied.")
    return {"emptying": True}


@router.post("/recently-deleted/{entry_id}/delete-now", status_code=202,
             dependencies=[Depends(refuse_capture_into_demo)])
async def delete_now(entry_id: str, settings: Settings = Depends(get_settings)) -> dict:
    """The person's Delete Now: this entry leaves everywhere Cicada keeps a copy, its history included (ruling 98
    (2)). Runs in the background; ``GET /recently-deleted`` shows its step."""
    return _start_emptying(settings, [entry_id])


@router.post("/recently-deleted/empty", status_code=202, dependencies=[Depends(refuse_capture_into_demo)])
async def delete_all(settings: Settings = Depends(get_settings)) -> dict:
    """The person's Delete All: every deletion in Recently Deleted (never an agent's waiting request)."""
    return _start_emptying(settings, None)


@router.post("/recently-deleted/{entry_id}/restore", dependencies=[Depends(refuse_capture_into_demo)])
@write_admission.route(refuse=_busy)
async def restore(entry_id: str, settings: Settings = Depends(get_settings)) -> dict:
    from api.services import recently_deleted

    try:
        out = await run_in_threadpool(recently_deleted.restore, settings.memory_path, entry_id)
    except recently_deleted.RestoreRefused as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": entry_id, **out}


@router.post("/recently-deleted/{entry_id}/confirm", dependencies=[Depends(refuse_capture_into_demo)])
@write_admission.route(refuse=_busy)
async def confirm(entry_id: str, settings: Settings = Depends(get_settings)) -> dict:
    from api.services import episode_delete, recently_deleted

    try:
        out = await run_in_threadpool(recently_deleted.confirm, settings.memory_path, entry_id)
    except KeyError as exc:
        raise HTTPException(404, "No such request.") from exc
    except episode_delete.DeleteRefused as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": entry_id, **out}


@router.post("/recently-deleted/{entry_id}/dismiss", dependencies=[Depends(refuse_capture_into_demo)])
async def dismiss(entry_id: str, settings: Settings = Depends(get_settings)) -> dict:
    from api.services import recently_deleted

    try:
        await run_in_threadpool(recently_deleted.dismiss, settings.memory_path, entry_id)
    except KeyError as exc:
        raise HTTPException(404, "No such request.") from exc
    return {"id": entry_id, "dismissed": True}

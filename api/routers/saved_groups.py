"""G260 S5 — his groups of saves: list, create, rename, merge, split, delete, move saves, undo.

Every write is the person's own click (the groups column of Graph › Grid, the Group menu of Sources › Saved,
the Group row of a save's card), runs inside the bank's write admission, and commits ``groups/`` alone as the person.
The store and its rules are `api/services/saved_groups.py`; no model is called anywhere here.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import CamelModel
from api.services import demo_guard, group_suggest, saved_groups, sync_service, write_admission
from api.services.sleep_refusal import SleepWriting

router = APIRouter()

BUSY = "Sleep is writing memory right now. Try again in a moment."
_write_lock = write_admission.TransactionLock()


@router.get("/saved/groups")
async def list_groups(request: Request, response: Response, settings: Settings = Depends(get_settings)):
    """His live groups in the order he made them (id, name, named_by, technique, description), Other's id, and what
    Undo would take back (``undo``: op, action, label; null when nothing). Counts ride `GET /saved/items` (``groups``),
    under its filter. ETag'd on the two files."""
    mp = settings.memory_path
    etag = await sync_service.etag_for_async(mp, extra=f"saved-groups-2|{saved_groups.stamp(mp)}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    return await run_in_threadpool(saved_groups.listing, mp)


@router.get("/saved/groups/of/{save_id}")
async def group_of_save(save_id: str, settings: Settings = Depends(get_settings)):
    """One save's group, for its card's Group row: ``{"group": <id, "other" or null>, "by": person|sleep|look|null}``."""
    placed = await run_in_threadpool(saved_groups.placements, settings.memory_path)
    st = placed.get(save_id) or {}
    return {"group": st.get("group"), "by": st.get("by")}


class CreateBody(CamelModel):
    name: str = Field("", max_length=200)
    description: str = Field("", max_length=400)
    #: An ingredient's key (`design/techniques/<key>.md`): "Make a group from this ingredient".
    technique: str | None = Field(None, max_length=120)


class RenameBody(CamelModel):
    name: str = Field(..., max_length=200)
    description: str | None = Field(None, max_length=400)


class MergeBody(CamelModel):
    into: str = Field(..., max_length=80)


class SplitBody(CamelModel):
    name: str = Field(..., max_length=200)
    saves: list[str] = Field(..., max_length=saved_groups.MOVE_MAX)


class MoveBody(CamelModel):
    saves: list[str] = Field(..., max_length=saved_groups.MOVE_MAX)
    #: A group id, ``other``, or null / ``none`` to take the saves out of any group.
    group: str | None = Field(None, max_length=80)


class UndoBody(CamelModel):
    #: The op the app showed; refused when something newer changed the groups since.
    op: str | None = Field(None, max_length=80)


async def _run(settings: Settings, fn, *args, **kwargs) -> dict:
    mp = settings.memory_path
    if demo_guard.is_demo(mp):
        raise HTTPException(409, demo_guard.REFUSAL)
    async with _write_lock:
        try:
            out = await asyncio.to_thread(fn, mp, *args, **kwargs)
        except saved_groups.GroupError as exc:
            detail = {"message": str(exc)}
            if exc.existing:
                detail["existing"] = exc.existing
            raise HTTPException(exc.status, detail) from None
    out["undo"] = saved_groups.last_op(mp)
    return out


@router.post("/saved/groups")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def create_group(body: CreateBody, settings: Settings = Depends(get_settings)):
    """A group he makes. A name that is an ingredient's makes a group pointing at it (409 when another group holds the
    name; ``existing`` names it)."""
    return await _run(settings, saved_groups.create, body.name, description=body.description,
                      technique=body.technique)


@router.patch("/saved/groups/{group_id}")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def rename_group(group_id: str, body: RenameBody, settings: Settings = Depends(get_settings)):
    return await _run(settings, saved_groups.rename, group_id, body.name, description=body.description)


@router.post("/saved/groups/{group_id}/merge")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def merge_group(group_id: str, body: MergeBody, settings: Settings = Depends(get_settings)):
    return await _run(settings, saved_groups.merge, group_id, body.into)


@router.post("/saved/groups/{group_id}/split")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def split_group(group_id: str, body: SplitBody, settings: Settings = Depends(get_settings)):
    return await _run(settings, saved_groups.split, group_id, body.name, body.saves)


@router.delete("/saved/groups/{group_id}")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def delete_group(group_id: str, settings: Settings = Depends(get_settings)):
    return await _run(settings, saved_groups.delete, group_id)


@router.put("/saved/groups/placements")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def move_saves(body: MoveBody, settings: Settings = Depends(get_settings)):
    """He puts saves in a group, or Other, or takes them out of any; his line always wins over Sleep's."""
    return await _run(settings, saved_groups.move, body.saves, body.group)


@router.post("/saved/groups/undo")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def undo_groups(body: UndoBody, settings: Settings = Depends(get_settings)):
    return await _run(settings, saved_groups.undo, body.op)


@router.post("/saved/groups/undo-sort")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def undo_sorting(body: UndoBody, settings: Settings = Depends(get_settings)):
    """G260 S7: take Sleep's newest sorting back (``sorted`` in the listing names it): every save it placed returns to the
    place it had, unless he has moved it since (his line stays). 409 when Sleep sorted again meanwhile."""
    return await _run(settings, saved_groups.undo_sort, body.op)


# --------------------------------------------------------------------------- G260 S6: Sleep's suggested groups


@router.get("/saved/groups/suggestion")
async def get_suggestion(request: Request, response: Response, settings: Settings = Depends(get_settings)):
    """Sleep's suggestion for his groups, when one waits: ``{"suggestion": {id, made, basis, total, groups: [{key, name,
    description, count, examples: [{id, title}]}]} | null, "asked": bool}``. Nothing here is his until
    ``POST .../accept``. ETag'd on the stored suggestion."""
    mp = settings.memory_path
    etag = await sync_service.etag_for_async(mp, extra=f"saved-group-suggestion-1|{group_suggest.stamp(mp)}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    return await run_in_threadpool(group_suggest.wire, mp)


@router.post("/saved/groups/suggestion/ask")
async def ask_suggestion(settings: Settings = Depends(get_settings)):
    """He asks Sleep to look again: its next run makes a suggestion (one that waits stands). No model runs here."""
    if demo_guard.is_demo(settings.memory_path):
        raise HTTPException(409, demo_guard.REFUSAL)
    return await run_in_threadpool(group_suggest.ask, settings.memory_path)


class SuggestionBody(CamelModel):
    id: str = Field(..., max_length=80)


class GroupSpec(CamelModel):
    name: str = Field("", max_length=200)
    description: str = Field("", max_length=400)


class AcceptBody(CamelModel):
    id: str = Field(..., max_length=80)
    #: His final list: the sheet's groups as he left them (renamed, merged, removed or added).
    groups: list[GroupSpec] = Field(..., max_length=40)


@router.post("/saved/groups/suggestion/dismiss")
async def dismiss_suggestion(body: SuggestionBody, settings: Settings = Depends(get_settings)):
    """"Not now": the suggestion closes and Sleep does not suggest again until he asks."""
    done = await run_in_threadpool(group_suggest.dismiss, settings.memory_path, body.id)
    if not done:
        raise HTTPException(404, {"message": "That suggestion is no longer there."})
    return {"status": "dismissed"}


@router.post("/saved/groups/suggestion/accept")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def accept_suggestion(body: AcceptBody, settings: Settings = Depends(get_settings)):
    """"Make these mine": the groups he left on the sheet become his, in one action (one Undo). Names an ingredient or
    another group already holds are skipped and named in ``skipped``. Nothing is sorted into them here."""
    return await _run(settings, group_suggest.accept, body.id,
                      [{"name": g.name, "description": g.description} for g in body.groups])

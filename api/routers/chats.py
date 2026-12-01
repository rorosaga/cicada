"""The Chats page (G253, ruling 92): the person's chats from every provider, and their own marks on them.

``GET /chats`` lists them (``days``, ``role`` = ``person`` | ``agent``, ``archived``), with ``counts`` for the folded
line. ``POST /chats/{id}`` sets the person's marks: ``pinned``, ``archived``, ``title``, ``role`` — committed as theirs,
held under the bank's write admission, never into a demo bank. An empty ``title`` or ``role`` clears that mark.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import CamelModel
from api.routers.capture import refuse_capture_into_demo
from api.services import chat_list, chat_shelf, write_admission

router = APIRouter()


class ShelfBody(CamelModel):
    pinned: bool | None = None
    archived: bool | None = None
    title: str | None = Field(None, max_length=400)
    role: str | None = Field(None, max_length=10)


_BACKFILLED: set[str] = set()


def _backfill_once(memory_path) -> None:
    """The sessions captured before marks existed are marked once per bank, off the request (`chat_marks.backfill`)."""
    import threading

    from api.services import chat_marks, demo_guard

    key = str(memory_path)
    if key in _BACKFILLED or demo_guard.is_demo(memory_path):
        return
    _BACKFILLED.add(key)
    threading.Thread(target=chat_marks.backfill, args=(memory_path,), name="cicada-chat-marks", daemon=True).start()


def _busy() -> HTTPException:
    return HTTPException(409, "Sleep is reading the memory; try again in a minute.")


@router.get("/chats")
async def list_chats(days: int | None = Query(None, ge=1, le=3650), role: str | None = Query(None),
                     archived: bool = False, limit: int = Query(200, ge=1, le=1000),
                     kind: str | None = Query(None), settings: Settings = Depends(get_settings)) -> dict:
    if role not in (None, *chat_shelf.ROLES):
        raise HTTPException(422, f"role is one of {', '.join(chat_shelf.ROLES)}")
    if kind not in (None, "ai", "people"):
        raise HTTPException(422, "kind is ai or people")

    def read() -> dict:
        _backfill_once(settings.memory_path)
        return {"chats": chat_list.rows(settings.memory_path, days=days, role=role, archived=archived, limit=limit,
                                        kind=kind),
                "counts": chat_list.counts(settings.memory_path)}

    return await run_in_threadpool(read)


@router.post("/chats/{chat_id}", dependencies=[Depends(refuse_capture_into_demo)])
@write_admission.route(refuse=_busy)
async def mark_chat(chat_id: str, body: ShelfBody, settings: Settings = Depends(get_settings)) -> dict:
    memory_path = settings.memory_path
    if chat_id not in chat_list.index(memory_path)["chats"]:
        raise HTTPException(404, "No such chat.")

    def work() -> bool:
        from api.services import git_service
        from api.services.chat_follow import commit

        changed = chat_shelf.set_marks(memory_path, chat_id, pinned=body.pinned, archived=body.archived,
                                       title=body.title, role=body.role)
        if changed:
            message = git_service.build_commit_message(
                "Chats marked", [f"{chat_shelf.FILE}: updated (trigger: user/chats)"], authors=["user"])
            commit(memory_path, message, [chat_shelf.FILE])
        return changed

    try:
        changed = await run_in_threadpool(work)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": chat_id, "changed": changed}

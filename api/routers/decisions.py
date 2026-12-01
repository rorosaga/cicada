"""Open decisions (owner 2026-12-01): routes over :mod:`api.services.decisions`.

``GET /decisions`` lists what waits on the person and what was decided lately; ``POST /decisions`` asks one from a
local process that is not an MCP client (a script that relays another agent's question; the bench's coordinator
bridge); ``POST /decisions/{id}/close`` is the asker going ahead or withdrawing it. The person answers through the
inbox's own resolver (``POST /inbox/{id}/resolve``). Every write is demo-gated, held under the bank's write admission
and committed: an ask and a close under the asker, an expiry as Cicada.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import CamelModel
from api.routers.capture import refuse_capture_into_demo
from api.services import agent_commits, decisions, write_admission

router = APIRouter()
_DEMO_GATE = [Depends(refuse_capture_into_demo)]
#: What a REST asker may call itself: a short id, stored as the commit's author.
_AUTHOR = "api"


def _busy() -> HTTPException:
    return HTTPException(409, "Sleep is reading the memory; try again in a minute.")


class AskBody(CamelModel):
    question: str = Field(..., max_length=2000)
    options: list[str] = Field(default_factory=list, max_length=decisions.MAX_OPTIONS)
    recommend: str | None = Field(None, max_length=200)
    why: str | None = Field(None, max_length=2000)
    expires_in_hours: float | None = Field(None, ge=decisions.MIN_HOURS, le=decisions.MAX_HOURS)
    #: Who is asking, in words the card shows ("connectors"), and the key it closes and reads its answers by.
    asker: str | None = Field(None, max_length=80)
    ref: str | None = Field(None, max_length=80)


class CloseBody(CamelModel):
    outcome: str
    ref: str | None = Field(None, max_length=80)
    note: str | None = Field(None, max_length=500)


@router.get("/decisions")
async def list_decisions(days: int = Query(7, ge=0, le=90), settings: Settings = Depends(get_settings)) -> dict:
    """``{open: [...], closed: [...]}``: the open ones the soonest to end first, then those closed in the last ``days``
    days, newest first. A decision past its expiry reads as closed before the hourly job moves it."""
    def read() -> dict:
        now = datetime.now(timezone.utc)
        return {"open": decisions.open_decisions(settings.memory_path, now),
                "closed": decisions.closed_decisions(settings.memory_path, since=now - timedelta(days=days), now=now)}

    return await run_in_threadpool(read)


@router.post("/decisions", status_code=201, dependencies=_DEMO_GATE)
@write_admission.route(refuse=_busy)
async def ask_decision(body: AskBody, settings: Settings = Depends(get_settings)) -> dict:
    memory_path = settings.memory_path
    asker = " ".join((body.asker or "").split())[:80] or None

    def work() -> tuple[str, bool]:
        rel, created = decisions.ask(memory_path, question=body.question, options=body.options,
                                     recommend=body.recommend, why=body.why, expires_in_hours=body.expires_in_hours,
                                     asked_by={"author": _AUTHOR, "title": asker}, ref=body.ref)
        if created:
            agent_commits.commit_write(memory_path, subject="Decision asked",
                                       lines=[f"{rel}: created (trigger: {decisions.TRIGGER_ASK})"],
                                       paths=[rel], author=_AUTHOR, session=None)
        return rel, created

    try:
        rel, created = await run_in_threadpool(work)
    except decisions.DecisionError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": rel.rsplit("/", 1)[-1].removesuffix(".md"), "created": created}


@router.post("/decisions/{item_id}/close", dependencies=_DEMO_GATE)
@write_admission.route(refuse=_busy)
async def close_decision(item_id: str, body: CloseBody, settings: Settings = Depends(get_settings)) -> dict:
    memory_path = settings.memory_path

    def work() -> list[str]:
        paths = decisions.close(memory_path, item_id, body.outcome, ref=body.ref, note=body.note)
        agent_commits.commit_write(
            memory_path, subject="Decision closed",
            lines=[f"{p}: {'removed' if p.startswith('inbox/inbox-') else 'created'} "
                   f"(trigger: {decisions.TRIGGER_CLOSE}:{body.outcome})" for p in paths],
            paths=paths, author=_AUTHOR, session=None)
        return paths

    try:
        await run_in_threadpool(work)
    except decisions.DecisionError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": item_id, "state": body.outcome}

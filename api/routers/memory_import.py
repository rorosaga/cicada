"""Bring another AI app's memory in (owner 2026-12-01; `api.services.memory_import`).

``GET /memory-import/providers`` — each provider's prompt and where to open it. ``POST /memory-import/preview`` — what a
pasted answer holds and what is new, writing nothing. ``POST /memory-import`` — add it as one episode.
``GET /memory-import`` — the imports that stand. ``DELETE /memory-import/{episode_id}`` — take one back.

No model runs here (capture is file I/O). The pasted text crosses loopback to the panel that asked, and is never
logged.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.routers import intake
from api.services import memory_import, write_admission

router = APIRouter()


class MemoryProvider(BaseModel):
    id: str
    name: str
    chat_url: str | None = None
    memory_url: str | None = None
    prompt: str


class MemoryImportRequest(BaseModel):
    provider: str = Field(..., max_length=32)
    answer: str = Field(..., max_length=memory_import.MAX_CHARS)
    #: The preview's "Include guesses" — off leaves the provider's ``[inferred]`` lines out.
    include_inferred: bool = True


class MemoryImportItem(BaseModel):
    text: str
    basis: Literal["stated", "inferred", "unmarked"]
    date: str | None = None
    known: bool = False


class MemoryImportSection(BaseModel):
    kind: str
    title: str
    page: str | None = None
    items: list[MemoryImportItem]


class MemoryImportCounts(BaseModel):
    facts: int
    new: int
    known: int
    repeated: int = 0
    inferred: int
    people: int
    projects: int
    topics: int


class MemoryImportPreview(BaseModel):
    provider: str
    sections: list[MemoryImportSection]
    counts: MemoryImportCounts
    truncated: bool = False
    dropped: int = 0


class MemoryImportAdded(BaseModel):
    episode_id: str | None
    facts: int
    counts: MemoryImportCounts


class MemoryImportEntry(BaseModel):
    episode_id: str
    provider: str
    facts: int
    at: str | None = None
    read: bool


class MemoryImportUndone(BaseModel):
    episode_id: str
    #: ``unread``: Sleep never read it, nothing stays. ``read``: what it taught stays, marked (ruling 75).
    was: Literal["unread", "read"]


def _provider(provider_id: str) -> memory_import.Provider:
    p = memory_import.provider(provider_id)
    if p is None:
        raise HTTPException(422, "Unknown provider")
    return p


def _counts(c: memory_import.Counts) -> MemoryImportCounts:
    return MemoryImportCounts(**c.__dict__)


@router.get("/memory-import/providers", response_model=list[MemoryProvider])
async def providers() -> list[MemoryProvider]:
    return [MemoryProvider(id=p.id, name=p.name, chat_url=p.chat_url, memory_url=p.memory_url, prompt=p.prompt)
            for p in memory_import.PROVIDERS.values()]


@router.post("/memory-import/preview", response_model=MemoryImportPreview)
async def preview(req: MemoryImportRequest, settings: Settings = Depends(get_settings)) -> MemoryImportPreview:
    p = _provider(req.provider)
    _, target, _ = intake.resolve_target(settings, None, scaffold=False)

    def run():
        parsed = memory_import.mark_known(memory_import.parse(req.answer), target)
        return parsed, memory_import.counts(parsed)

    parsed, tally = await run_in_threadpool(run)
    return MemoryImportPreview(
        provider=p.id,
        sections=[MemoryImportSection(kind=s.kind, title=s.title, page=s.page,
                                      items=[MemoryImportItem(text=i.text, basis=i.basis, date=i.date, known=i.known)
                                             for i in s.items])
                  for s in parsed.sections],
        counts=_counts(tally), truncated=parsed.truncated, dropped=parsed.dropped)


@router.post("/memory-import", response_model=MemoryImportAdded)
@write_admission.route()   # held, never refused: an import stages an episode, as a capture does
async def add(req: MemoryImportRequest, settings: Settings = Depends(get_settings)) -> MemoryImportAdded:
    p = _provider(req.provider)
    _, target, _ = intake.resolve_target(settings, None)   # 409 for a demo bank, before anything is written
    parsed = memory_import.parse(req.answer)
    added = await run_in_threadpool(memory_import.add, target, p, parsed, include_inferred=req.include_inferred)
    if added.episode_id:
        from api.services import awake_read

        awake_read.after_import(target, [added.episode_id], settings=settings)
    logger.info(f"Memory import ({p.id}): {added.facts} new facts")
    return MemoryImportAdded(episode_id=added.episode_id, facts=added.facts, counts=_counts(added.counts))


@router.get("/memory-import", response_model=list[MemoryImportEntry])
async def list_imports(settings: Settings = Depends(get_settings)) -> list[MemoryImportEntry]:
    _, target, _ = intake.resolve_target(settings, None, scaffold=False)
    rows = await run_in_threadpool(memory_import.imports, target)
    return [MemoryImportEntry(**r) for r in rows]


@router.delete("/memory-import/{episode_id}", response_model=MemoryImportUndone)
@write_admission.route()
async def undo(episode_id: str, settings: Settings = Depends(get_settings)) -> MemoryImportUndone:
    _, target, _ = intake.resolve_target(settings, None)
    was = await run_in_threadpool(memory_import.undo, target, episode_id)
    if was is None:
        raise HTTPException(404, "No such import")
    return MemoryImportUndone(episode_id=episode_id, was=was)

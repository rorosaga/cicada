"""POST /ask — auditable natural-language synthesis over the knowledge graph.

The thesis-novel retrieval front door (decision D3 = BOTH): an answer that
**cites its sources** and **admits what it does not know**. Direct file
traversal (the graph/search endpoints) stays available alongside this.

Thin wrapper over :func:`api.services.ask_loop.ask` (G257: the loop over Cicada's read tools, else
:func:`api.services.ask_service.answer_query`'s single prompt) — the service
holds the retrieval + grounded-synthesis + gap-analysis logic and is unit-tested
with injected retrieval/LLM. This router resolves the live defaults (sqlite-vec
+ the engine chosen in Settings → Sleep, R-E23) and adapts the service dict
onto the wire schema.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import AskCitation, AskConversation, AskQuestion, AskRequest, AskResponse
from api.services import ask_loop, ask_question, engine_readiness, engine_select

router = APIRouter()


@router.post("/ask", response_model=AskResponse)
async def ask(
    request: AskRequest,
    settings: Settings = Depends(get_settings),
) -> AskResponse:
    # R-E23: Ask follows the engine chosen in Settings → Sleep (or an explicit
    # CICADA_LLM_MODE), resolved like a Sleep you start yourself — a person
    # asking is a person present. The engine is built lazily, on the first
    # prompt: the honest-gap fast path must still spend nothing.
    resolved, _why = await engine_select.resolve_settings(settings, user_triggered=True)

    # G257 (2026-12-05): Ask loops over Cicada's own read tools on an engine that can (`ask_loop`), else the single
    # prompt. Synchronous (sqlite-vec lookups + blocking engine calls), so it runs off the event loop.
    result = await run_in_threadpool(
        ask_loop.ask,
        resolved.memory_path,
        request.query,
        request.top_k,
        resolved=resolved,
        no_engine=engine_readiness.key_missing(resolved),
        source_words=request.source_words,
    )
    question = await run_in_threadpool(ask_question.for_answer, resolved.memory_path, request.query, result,
                                       skip=request.skip_questions) if request.with_question else None
    return AskResponse(
        answer=result["answer"],
        confidence=float(result["confidence"]),
        citations=[AskCitation(**c) for c in result["citations"]],
        gaps=result["gaps"],
        used_entities=result["used_entities"],
        conversations=[AskConversation(**c) for c in result.get("conversations", [])],
        failure=result.get("failure"),
        resets_at=result.get("resets_at"),
        question=AskQuestion(**question) if question else None,
    )

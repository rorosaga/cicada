"""``GET /episodes/{id}/span`` — slice a stored document back out (G118 s1).

The read half of evidence spans: a claim points at ``(episode, start, end,
hash)``; this endpoint returns those characters with context so a viewer
(slice 2) can highlight them inside the raw source. Engine-free by
construction — one ``markdown_parser.parse`` and string slicing (G80) —
and honest about drift: ``stale`` is set when the caller's ``hash`` matches
neither the current evidence text (R2) nor, for an episode, any
turn-boundary prefix of it — that case is ``grown`` (slice 2 / A7: the
conversation continued and the offsets are still exact). The slice is
returned either way so the viewer can show *something* while saying it may
have moved.

``{id}`` is a source-document id (R3): ``ep_*`` resolves under ``episodes/``,
anything else under ``entities/`` — the same resolver the writers use, so a
``page`` span on a media entity opens exactly what recon cited. Bearer-gated
like every route; no ETag (R9) — the response validates itself.

``GET /episodes/{id}/text`` (G118 slice 2) returns the WHOLE document with its
turns for the Reader — see ``provenance.episode_document``. It carries an
ETag for the client's in-memory cache only: it is fetched on demand and is
not a Store domain, so there is no ``VersionVector`` mapping (R-PB11).
``GET /episodes/{id}/citations`` lists every belief the document contributed
— see ``provenance.episode_citations`` (same ETag rule).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import EpisodeCitations, EpisodeSpan, EpisodeText, SourceSpans
from api.services import (
    ask_sources, authorship, episode_ids, evidence, git_service, provenance, source_spans, sync_service, video_state,
)

router = APIRouter()

# A viewer never needs more than a screen of context; 2,000 chars on each
# side keeps the response bounded regardless of the episode's size.
MAX_CONTEXT = 2000
DEFAULT_CONTEXT = 240


def _said_day(fm: dict, turn: dict | None, episode_id: str) -> str | None:
    """The day Ask gives the same words (``ask_sources``): the turn's, else the conversation's, else its id's."""
    said = episode_ids.local_day((turn or {}).get("ts") or fm.get("timestamp"))
    return said.isoformat() if said is not None else ask_sources.episode_day(episode_id) or None


@router.get("/episodes/{episode_id}/span", response_model=EpisodeSpan)
async def get_episode_span(
    episode_id: str,
    start: int = Query(..., ge=0),
    end: int = Query(..., ge=1),
    context: int = Query(DEFAULT_CONTEXT, ge=0, le=MAX_CONTEXT),
    hash: str | None = Query(None, max_length=64),  # noqa: A002 - the field's own name
    settings: Settings = Depends(get_settings),
):
    """The evidence text at ``[start, end)`` with ``context`` chars either side."""
    doc = evidence.source_document(settings.memory_path, episode_id)
    if doc is None:
        raise HTTPException(404, f"No stored document {episode_id!r}")
    fm, text = doc
    if end <= start or end > len(text):
        raise HTTPException(422, f"span [{start}, {end}) is outside the document (length {len(text)})")
    # A7: one freshness rule for every reader (R-PB1) — a Stop-hook episode
    # that took another turn is `grown`, not `stale`; a page never grows.
    is_episode = evidence.is_episode_id(episode_id)
    status = evidence.span_status(text, end=end, hash=hash, appendable=is_episode)
    # R-LS7: a folder file's declared authorship; R-LS2: which turn, from the
    # episode's `turns` sidecar (R-PB4) — both read from the one parse above.
    override = authorship.of(fm)
    gaps = evidence.gap_ranges(fm, text) if is_episode else ()   # gate B2: from the episode's own record
    # ROR-16 (G235): the words a hover preview shows. Held, or beside what is held, they stay out of it.
    # Off the loop: the sensitive scan behind `held` takes about a second on a 1.5M-character source.
    held = (await run_in_threadpool(source_spans.Source.of, episode_id, fm, text)).held
    before, after = text[max(0, start - context):start], text[end:end + context]
    is_held = source_spans.overlaps_held(start, end, held)
    if source_spans.overlaps_held(max(0, start - context), start, held):
        before = ""
    if source_spans.overlaps_held(end, end + context, held):
        after = ""
    kind = evidence.kind_for(episode_id, text, start, override, gaps)
    turn = evidence.turn_at(text, start, evidence.turn_stamps(fm), gaps) if is_episode else None
    return EpisodeSpan(
        episode=episode_id,
        text="" if is_held else text[start:end],
        before="" if is_held else before,
        after="" if is_held else after,
        held=is_held,
        start=start,
        end=end,
        length=len(text),
        stale=status == evidence.SPAN_STALE,
        grown=status == evidence.SPAN_GROWN,
        kind=kind,
        # G140 Q-R9: seconds into the video for a span on a timed `video [m:ss]:`
        # line — the same marker grammar and override as `kind`, so `t` is set
        # exactly where `kind` is `media`.
        t=evidence.media_time(text, start, override) if is_episode else None,
        turn_number=turn["number"] if turn else None,
        turn_count=turn["of"] if turn else None,
        turn_ts=turn["ts"] if turn else None,
        turn_speaker=turn["speaker"] if turn else None,
        day=_said_day(fm, turn, episode_id) if is_episode else None,
        **provenance.speaker_header(fm, is_episode),
        typed_by_agent=kind == "assistant" and isinstance(override, evidence.AgentTurns)
        and evidence.kind_for(episode_id, text, start, None, gaps) == "user",
    )


@router.get("/episodes/{episode_id}/text", response_model=EpisodeText)
async def get_episode_text(
    episode_id: str,
    request: Request,
    response: Response,
    start: int | None = Query(None, ge=0),
    end: int | None = Query(None, ge=1),
    hash: str | None = Query(None, max_length=64),  # noqa: A002 - the field's own name
    focus: str | None = Query(None, max_length=200),
    settings: Settings = Depends(get_settings),
):
    """The whole evidence text of one document, with its turns (G118 s2).

    ``start``/``end`` (+ ``hash``) ask for an asserted focus; ``focus=<entity>``
    for a derived one. 404 for an unknown or non-bare id (the ``source_path``
    rail), 422 for a half or out-of-range pair. Engine-free: one parse.
    """
    memory_path = settings.memory_path
    etag = await sync_service.etag_for_async(
        memory_path, "episodes", "entities",
        extra=f"text|{episode_id}|{start}|{end}|{hash or ''}|{focus or ''}|{git_service.AUTHOR_SHAPE}|meeting1|src1|device1|site2|chg1|extras1|recv1|note1|post1|typed1|{video_state.VIDEO_SHAPE}|{source_spans.SHAPE}",
    )
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    try:
        doc = await run_in_threadpool(
            provenance.episode_document, memory_path, episode_id,
            start=start, end=end, hash=hash, focus=focus,
        )
    except provenance.SpanOutOfRange as exc:
        raise HTTPException(422, str(exc))
    if doc is None:
        raise HTTPException(404, f"No stored document {episode_id!r}")
    return doc


@router.get("/episodes/{episode_id}/citations", response_model=EpisodeCitations)
async def get_episode_citations(
    episode_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
):
    """What this conversation taught Cicada (G118 s2, §4.8.3; G106 (ii)).

    Spans in document order, then rows without offsets; ``partial`` when more
    pages named the document than one call parses. Engine-free, nothing
    written. 404 for an unknown or non-bare id.
    """
    memory_path = settings.memory_path
    from api.services import claims
    etag = await sync_service.etag_for_async(
        memory_path, "episodes", "entities",
        extra=f"citations|{episode_id}|{git_service.AUTHOR_SHAPE}|{video_state.VIDEO_SHAPE}|validity2|{claims.current_day()}|{source_spans.SHAPE}",
    )
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    result = await run_in_threadpool(provenance.episode_citations, memory_path, episode_id)
    if result is None:
        raise HTTPException(404, f"No stored document {episode_id!r}")
    return result


@router.get("/episodes/{episode_id}/spans", response_model=SourceSpans)
async def get_source_spans(
    episode_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
):
    """Every span pointing into this source, grouped by page (ROR-16): which part of a note is about which page. Offsets
    and ids, no words: the words are ``/text``'s. Engine-free, nothing written. 404 for an unknown, non-bare or locked
    document. Not a Store domain (the app keeps it in ``ProvenanceCache``, revalidated by this ETag)."""
    from api.services import claims

    memory_path = settings.memory_path
    etag = await sync_service.etag_for_async(memory_path, "episodes", "entities",
                                             extra=f"spans|{episode_id}|{source_spans.SHAPE}|{claims.current_day()}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    result = await run_in_threadpool(source_spans.for_source, memory_path, episode_id)
    if result is None:
        raise HTTPException(404, f"No stored document {episode_id!r}")
    return result

import asyncio
import logging
import re
from datetime import date, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from loguru import logger as loguru_logger
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import (
    EpisodeChat,
    EpisodeMeetingBrief,
    EpisodePostBrief,
    EpisodeQueueItem,
    ScheduleConfig,
    ScheduleResponse,
    SleepCancelResponse,
    SleepConsolidated,
    SleepCycleDetail,
    SleepDay,
    SleepDays,
    SleepKept,
    SleepKeptSource,
    SleepDebtResponse,
    SleepDrain,
    SleepPageChange,
    SleepEndRunResponse,
    SleepEngineChoice,
    SleepEngineModelsRefresh,
    SleepEngineResponse,
    SleepHistoryEntry,
    SleepPaused,
    SleepParkedRetryBody,
    SleepQueueItem,
    SleepQueueResponse,
    SleepRunDetail,
    CaffeinateManualBody,
    CaffeinateManualScreen,
    CaffeinateStatus,
    SleepRunOptions,
    SleepRunOptionsUpdate,
    SleepStatusResponse,
    SleepTriggerBody,
    SleepTriggerResponse,
    SleepUpdateAnswer,
    SleepUpdateAsk,
)
from api.services import (
    auth,
    authorship,
    post_card,
    bank_index,
    channel_items,
    commit_changes,
    episode_copy,
    episode_revision,
    episode_waiting,
    folder_source,
    git_service,
    handshake,
    history_index,
    last_cycle,
    meeting_transcripts,
    reading_hosts,
    saved_words,
    sleep_autocontinue,
    sleep_consolidated,
    sleep_cycle,
    sleep_days,
    sleep_page_change,
    sleep_debt,
    sleep_drain,
    sleep_engine_prefs,
    sleep_paused,
    sleep_parked,
    sleep_run_detail,
    sleep_run_prefs,
    sleep_spend,
    sleep_runs,
    sleep_scheduler,
    sleep_update,
    sync_service,
    telemetry,
    when,
)
from api.services import private_store
from api.services import sleep_queue as sleep_queue_service
from api.services import write_admission
from api.routers.capture import refuse_capture_into_demo as _refuse_in_demo
from api.services.connections.registry import get_registry
from api.services.sleep_cycle import (
    queue_origin,
    _episode_sort_key,
    cancelled_is_visible,
    configured_batch_size,
    get_sleep_state,
    is_writing,
    episode_headers,
    episode_rows,
    progress_pct,
    request_cancel,
    reserve_cycle,
    run,
)
from api.services import sensitive_titles

logger = logging.getLogger(__name__)
router = APIRouter()


def sleep_phone_stamp(request: Request, what: str) -> None:
    """Ruling 102 (owner 2026-12-06): a paired phone may press Sleep's run buttons (`auth.CAPTURE_ROUTES`), and the run's
    log says it did, with the phone's device id: the Mac's own handlers run unchanged, so this line is the stamp. Nothing
    for the master token or a full device."""
    from api.services.auth import request_device

    device = request_device(request) if request is not None else None
    if device is not None and getattr(device, "kind", None) == "capture":
        loguru_logger.info("Sleep: {} from the phone (device {})", what, device.id)


def active_drain(state, settings):
    """The run's state for the active bank (``sleep_queue.active_drain``)."""
    return sleep_queue_service.active_drain(state, settings.memory_path)


def paused_block(state, settings):
    """The paused run of the active bank from its sidecar (a ``stat``-keyed cache), or ``None``."""
    wire = sleep_paused.to_wire(sleep_queue_service.paused_run(state, settings.memory_path))
    return SleepPaused(**wire) if wire else None


@router.post("/sleep/trigger", response_model=SleepTriggerResponse)
async def trigger_sleep(
    background_tasks: BackgroundTasks,
    body: SleepTriggerBody | None = None,
    settings: Settings = Depends(get_settings),
    request: Request = None,   # the phone's stamp reads it; direct callers (tests) may leave it out
):
    """Start a run that reads everything waiting (TODO ruling 13).

    No body — the documented curl — is a fresh run, and it clears any paused one.
    ``{"continue": true}`` resumes the paused run for the active bank (same run id, its
    counters carried); with no paused run it is a fresh run. The app's doors all route
    to the Sleep page while a run is paused; only the page's Continue sends this body."""
    state = get_sleep_state()
    sleep_phone_stamp(request, "continue" if (body and body.continue_run) else "read now")
    if state.status == "running":
        return SleepTriggerResponse(
            status="already_running",
            message="A sleep cycle is already in progress",
            cycle_id=state.cycle_id,
        )
    from api.services import home_move

    if home_move.sleep_closed():
        # G132 phase 2: Sleep runs on the home only, and this computer's memory is moving (or moved) away.
        raise HTTPException(status_code=409, detail=home_move.closed_text())

    cycle_id = sleep_cycle.new_cycle_id()
    record = sleep_paused.get_paused(settings.memory_path) if (body and body.continue_run) else None
    # Devin PR #27 round 1, finding 2: reserve the slot SYNCHRONOUSLY,
    # before scheduling the background task — a FastAPI background task
    # only starts running once this response has been sent, so without this
    # an immediate `POST /sleep/cancel` would see `status == "idle"` and
    # report "not_running", silently losing the cancel. `run()` (below)
    # detects the reservation and preserves whatever got requested in the
    # window between this call and its own first line.
    reserve_cycle(cycle_id, drain=True)
    sleep_autocontinue.disarm(settings.memory_path)   # a person's trigger replaces any armed automatic continue
    sleep_update.end_wait()
    # Fix round 1, H1: explicit, not just the default — this IS the
    # human-pressed-Run path spec §7 scopes the toggle/auto engine
    # selection to. `drain=True` (owner, 2026-09-29): a person pressing
    # Consolidate reads everything that is waiting, in batches.
    if record is not None:
        background_tasks.add_task(run, settings, cycle_id, user_triggered=True, drain=True, continue_from=record)
        return SleepTriggerResponse(status="started", message="Sleep run resumed", cycle_id=cycle_id)
    background_tasks.add_task(run, settings, cycle_id, user_triggered=True, drain=True)
    return SleepTriggerResponse(
        status="started",
        message="Sleep cycle initiated",
        cycle_id=cycle_id,
    )


@router.post("/sleep/run/end", response_model=SleepEndRunResponse)
async def end_run(settings: Settings = Depends(get_settings), request: Request = None):
    """End this run: forget the paused record. The queue is untouched — every conversation is
    still waiting, and a fresh Consolidate reads them. 409 while a run is reading."""
    if get_sleep_state().status == "running":
        raise HTTPException(status_code=409, detail="A run is reading right now. Pause it first.")
    sleep_phone_stamp(request, "end this run")
    record = sleep_paused.load(settings.memory_path)
    if not record:
        return SleepEndRunResponse(status="none", message="There is no paused run.")
    sleep_autocontinue.disarm(settings.memory_path)
    sleep_update.end_wait()
    sleep_paused.clear(settings.memory_path)
    sleep_runs.close_open_pause(settings.memory_path, str(record.get("run_id")))
    return SleepEndRunResponse(status="ended", message="The paused run was ended. Nothing waiting was changed.")


@router.post("/sleep/parked/retry", response_model=SleepTriggerResponse)
async def retry_parked(
    background_tasks: BackgroundTasks,
    body: SleepParkedRetryBody | None = None,
    settings: Settings = Depends(get_settings),
    request: Request = None,
):
    """Retry conversations that could not be read: unpark them and read exactly those in a
    run of their own (each gets its one more try, then parks again if it fails again). No ids
    means every parked one. 409 while a run is reading or paused — continue or end that first."""
    state = get_sleep_state()
    sleep_phone_stamp(request, "retry")
    if state.status == "running":
        raise HTTPException(status_code=409, detail="A sleep run is already in progress.")
    if sleep_paused.exists(settings.memory_path):
        raise HTTPException(status_code=409, detail="Continue or end the paused run first.")
    parked = sleep_parked.valid(settings.memory_path)
    want = [i for i in (body.ids if body and body.ids is not None else list(parked)) if i in parked]
    if not want:
        return SleepTriggerResponse(status="nothing_parked", message="No conversation is parked.", cycle_id=None)
    sleep_parked.unpark(settings.memory_path, want)
    cycle_id = sleep_cycle.new_cycle_id()
    reserve_cycle(cycle_id, drain=True)
    background_tasks.add_task(run, settings, cycle_id, user_triggered=True, drain=True, only_ids=want)
    return SleepTriggerResponse(status="started", message="Retrying parked conversations", cycle_id=cycle_id)


@router.post("/sleep/cancel", response_model=SleepCancelResponse)
async def cancel_sleep(request: Request = None, settings: Settings = Depends(get_settings)):
    """Cooperative-cancel whatever cycle is currently running.

    Same "no 404/409, an honest 200 body" convention as ``/sleep/trigger``'s
    own ``already_running`` status: ``status`` is ``"not_running"`` when there
    was nothing to cancel (idempotent — calling this twice, or calling it
    when nothing is running, is always safe), else ``"cancelling"``. The
    cancel itself is cooperative: it takes effect at the pipeline's next safe
    point (see ``sleep_cycle.request_cancel``), never mid-write or mid-commit,
    so nothing already filed is ever lost. Episodes not yet consolidated
    stay queued for the next cycle. In a Consolidate drain, the batch that is
    still reading when the cancel lands is dropped before it is filed and is
    read again next time (its reads were paid for and are lost); batches
    already filed stay filed.
    """
    sleep_phone_stamp(request, "pause or cancel")
    was_running, cycle_id = request_cancel()
    if not was_running:
        if hasattr(settings, "memory_path") and sleep_update.keep_paused(settings.memory_path):
            return SleepCancelResponse(status="paused", message="The run stays paused after the update.", cycle_id=None)
        return SleepCancelResponse(
            status="not_running",
            message="No sleep cycle is currently running",
            cycle_id=None,
        )
    if get_sleep_state().drain_run:
        return SleepCancelResponse(
            status="cancelling",
            message=(
                "Cancellation requested. The batch in progress stops at its next "
                "safe point, never mid-write. Batches already filed stay filed; "
                "the batch still reading is dropped and read again next time, "
                "and everything not yet read stays queued for the next Consolidate."
            ),
            cycle_id=cycle_id,
        )
    return SleepCancelResponse(
        status="cancelling",
        message=(
            "Cancellation requested. The cycle stops at its next safe "
            "point, never mid-write. Nothing already captured is lost: any "
            "episodes not yet consolidated stay queued for the next cycle."
        ),
        cycle_id=cycle_id,
    )


@router.post("/sleep/update/ask", response_model=SleepUpdateAnswer)
async def ask_for_an_update(body: SleepUpdateAsk, settings: Settings = Depends(get_settings)):
    """An updater on this computer wants to restart Cicada. ``go``: nothing of Sleep runs. ``soon``: the run stops at its
    next step and goes on by itself afterwards; ask again. ``wait``: not in this run, for ``why``. Asked again right
    before anything moves, ``go`` also holds the stopped run a while longer. The server's own token only."""
    return SleepUpdateAnswer(**sleep_update.ask(settings, body.version))


@router.post("/sleep/update/done", response_model=SleepUpdateAnswer)
async def update_done(settings: Settings = Depends(get_settings)):
    """The updater finished, or gave up, and restarted nothing: a run it stopped goes on now."""
    return SleepUpdateAnswer(state="going_on" if sleep_update.release(settings) else "none")


def _remembered_embedding_problem(state, settings: Settings) -> str | None:
    """After a restart the last cycle's warning is gone from memory; an embedder that was
    failing still is (out of credits does not heal itself), so its sentence stands in."""
    if state.status == "running":
        return None
    from api.services import embedding_health

    problem = embedding_health.problem(settings.memory_path)
    return embedding_health.sentence(problem["kind"]) if problem else None


def _facts_owed(state, settings: Settings) -> str | None:
    """What Sleep read and could not write yet (G286), read from its file so a restart still says it."""
    from api.services import facts_owed

    return None if state.status == "running" else facts_owed.sentence(settings.memory_path)


def _remembered_refusal(state, settings: Settings) -> dict | None:
    """A scheduled run the write window refused before it read, said as a calm `notice` until a run reads — never as
    `error`: nothing was read or used. It lives in the machine-local schedule stamps, so it survives a restart and an
    idle morning (`sleep_catch_up.refusal`). A live run and a real error both come first."""
    if state.status == "running" or state.error:
        return None
    from api.services import sleep_catch_up

    return sleep_catch_up.refusal(settings.memory_path)


def _tidy_running() -> bool:
    """The tidy (ruling 29) or the web-check sweep (2026-10-19) settling questions: an updater waits for either."""
    from api.services import inbox_tend, web_lookup

    return inbox_tend.tidy_running() or web_lookup.sweep_running()


@router.get("/sleep/status", response_model=SleepStatusResponse)
async def sleep_status(brief: bool = Query(False), settings: Settings = Depends(get_settings)):
    state = get_sleep_state()
    if brief is True:   # a direct call (the suite) leaves the Query default object here
        # The write gate's question ("does Sleep hold the pages?", `sleep_probe`) is the in-memory flag and nothing else.
        # The full answer below walks the queue and reads git for the Sleep page's meters: ~1 s on a quiet machine and
        # seconds under load, so a probe that waited on it read "too busy to say" while Sleep was idle (2026-12-05).
        return JSONResponse({"status": state.status, "writing": is_writing(), "cycle_id": state.cycle_id})
    debt = await sleep_debt.compute(settings.memory_path, settings)
    last_finished = await last_cycle.latest(settings.memory_path)
    # The rest reads the drain's summary, the remembered refusal and index problem, and the pause record: small files,
    # read in a worker thread, as the app asks this every few seconds and a read on the loop holds every other request.
    return await run_in_threadpool(_sleep_status_body, state, settings, debt, last_finished)


def _sleep_status_body(state, settings: Settings, debt, last_finished) -> SleepStatusResponse:
    ds = active_drain(state, settings)

    def counter(name: str) -> int:
        # Batch-local in the state; a person-started run reports its running sum.
        live = getattr(state, name)
        return sleep_drain.merged(ds, name, live) if ds is not None else live

    return SleepStatusResponse(
        status=state.status,
        cycle_id=state.cycle_id,
        started_at=state.started_at,
        progress=state.progress,
        error=state.error,
        notice=_remembered_refusal(state, settings),
        index_warning=state.index_warning or _facts_owed(state, settings) or _remembered_embedding_problem(state, settings),
        stage=state.stage,
        total_stages=state.total_stages,
        episodes_total=state.episodes_total,
        entities_created=counter("entities_created"),
        entities_updated=counter("entities_updated"),
        relationships_created=counter("relationships_created"),
        skills_detected=counter("skills_detected"),
        episodes_processed=counter("episodes_processed"),
        episodes_requeued=counter("episodes_requeued"),
        questions_refreshed=counter("questions_refreshed"),
        organic_resolutions=counter("organic_resolutions"),
        inbox_settled=counter("inbox_settled"),
        last_engine=state.last_engine,
        engine_detail=state.engine_detail,
        episode_cap=state.episode_cap,
        batch_size=configured_batch_size(settings),
        episodes_queued=state.episodes_queued,
        cancel_requested=state.cancel_requested,
        cancelled=cancelled_is_visible(state),
        writing=is_writing(),
        inbox_tidy=_tidy_running(),
        update_waiting=state.status == "running" and sleep_update.asked(),
        progress_pct=progress_pct(state),
        queue_by_origin=dict(state.queue_by_origin),
        read_by_origin=dict(state.read_by_origin),
        drain=SleepDrain(**sleep_drain.to_wire(
            ds, completed=state.stage, running=state.status == "running",
            unprocessed=debt.unprocessed_count)) if ds is not None else None,
        paused=paused_block(state, settings),
        last_finished_cycle=last_finished,
        debt=SleepDebtResponse(
            unprocessed_count=debt.unprocessed_count,
            oldest_unprocessed_age_hours=debt.oldest_unprocessed_age_hours,
            hours_since_last_cycle=debt.hours_since_last_cycle,
            has_run_before=debt.has_run_before,
            volume_pct=debt.volume_pct,
            age_pct=debt.age_pct,
            rested_pct=debt.rested_pct,
            parked_count=debt.parked_count,
            readable_count=debt.readable_count,
        ),
    )


@router.get("/sleep/history", response_model=list[SleepHistoryEntry])
async def sleep_history(limit: int = Query(15, ge=1, le=100), settings: Settings = Depends(get_settings)):
    return await git_service.get_sleep_history(settings.memory_path, limit=limit)


@router.get("/sleep/history/{commit}", response_model=SleepCycleDetail)
async def sleep_cycle_detail(commit: str, settings: Settings = Depends(get_settings)):
    detail = await git_service.get_sleep_cycle_detail(settings.memory_path, commit)
    if detail is None:
        raise HTTPException(status_code=404, detail="Not a Sleep cycle commit")
    return detail


@router.get("/sleep/runs/{drain_id}", response_model=SleepRunDetail)
async def sleep_run_detail_route(drain_id: str, request: Request, response: Response,
                                 settings: Settings = Depends(get_settings)):
    """One whole run: its batches, pauses, models and cost (summed by ``drain_id`` over every
    call, a discarded batch's included), and the pages it touched. Engine-free; ids, counts and
    enums only. Not a Store domain — the app keeps it in memory and revalidates with the ETag."""
    if not drain_id.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(status_code=404, detail="Not a run")
    runs_stamp = ""
    try:
        st = (sleep_runs._path(settings.memory_path)).stat()
        runs_stamp = f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        pass
    etag = await sync_service.etag_for_async(settings.memory_path, "telemetry", "git_head", "sleep",
                                             extra=f"run|{sleep_run_detail.SHAPE}|{drain_id}|{runs_stamp}")
    not_modified = sync_service.conditional(request, response, etag)
    if not_modified is not None:
        return not_modified
    detail = await sleep_run_detail.build(settings.memory_path, drain_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Not a run")
    return detail


#: A page id is a filename stem: no path, no flag, nothing git could read as an option.
_PAGE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,200}")


def _items_etag(memory_path, key: str) -> str:
    """The items read git (the commits) and the bank's names (episodes, pages, questions), so all four move the tag."""
    return sync_service.etag_for(memory_path, "git_head", "entities", "episodes", "inbox", "telemetry",
                                 extra=f"items|{sleep_consolidated.SHAPE}|{commit_changes.VERSION}|{key}")


@router.get("/sleep/runs/{drain_id}/items", response_model=SleepConsolidated)
async def sleep_run_items_route(drain_id: str, request: Request, response: Response,
                                settings: Settings = Depends(get_settings)):
    """What a run consolidated, item by item (owner 2026-10-26): the conversations it read, the pages it made and
    changed, the questions it raised and settled — from its batch commits' own file lists. Not a Store domain: the
    app keeps it in memory beside the run's detail and revalidates with the ETag."""
    if not drain_id.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(status_code=404, detail="Not a run")
    etag = await run_in_threadpool(_items_etag, settings.memory_path, f"run|{drain_id}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    commits = sleep_consolidated.run_commits(settings.memory_path, drain_id,
                                             (await sleep_days.sleep_commits(settings.memory_path))[0])
    if not commits:
        raise HTTPException(status_code=404, detail="Not a run")
    start, end = sleep_consolidated.run_window(settings.memory_path, drain_id)
    settles, steps = await sleep_consolidated.window(settings.memory_path, start, end)
    return await sleep_consolidated.build(settings.memory_path, commits, settles, steps)


@router.get("/sleep/runs/{drain_id}/pages/{entity_id}/change", response_model=SleepPageChange)
async def sleep_run_page_change_route(drain_id: str, entity_id: str, request: Request, response: Response,
                                      settings: Settings = Depends(get_settings)):
    """What a run did to one page, ready to render (owner 2026-11-24): why it changed (the conversations that fed it,
    else the step), its facts added, withdrawn and changed, its prose as the page's own blocks, the other changes in
    words. 404 for a page no commit of the run touched — a page with only bookkeeping included in no list but reachable
    by id (its `change` says `bookkeeping`). Not a Store domain; ETag with the items'."""
    if not drain_id.replace("_", "").replace("-", "").isalnum() or not _PAGE_ID.fullmatch(entity_id):
        raise HTTPException(status_code=404, detail="Not a run page")
    etag = _items_etag(settings.memory_path, f"run|{drain_id}|page|{entity_id}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    commits = sleep_consolidated.run_commits(settings.memory_path, drain_id,
                                             (await sleep_days.sleep_commits(settings.memory_path))[0])
    if not commits:
        raise HTTPException(status_code=404, detail="Not a run")
    start, end = sleep_consolidated.run_window(settings.memory_path, drain_id)
    settles, steps = await sleep_consolidated.window(settings.memory_path, start, end)
    found = await sleep_page_change.build(settings.memory_path, commits, settles, steps, entity_id)
    if found is None:
        raise HTTPException(status_code=404, detail="The run did not touch that page")
    return found


@router.get("/sleep/history/{commit}/items", response_model=SleepConsolidated)
async def sleep_cycle_items_route(commit: str, request: Request, response: Response,
                                  settings: Settings = Depends(get_settings)):
    """What one plain cycle consolidated — the same items as a run's, from its one commit."""
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit or ""):
        raise HTTPException(status_code=404, detail="Not a Sleep cycle commit")
    etag = await run_in_threadpool(_items_etag, settings.memory_path, f"commit|{commit}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    detail = await git_service.get_sleep_cycle_detail(settings.memory_path, commit)
    if detail is None or detail.kind != "sleep":
        raise HTTPException(status_code=404, detail="Not a Sleep cycle commit")
    # The cycle's window: from when it began reading (its commit less its duration) to its commit, plus the grace.
    start, end = sleep_consolidated.cycle_window(detail.date, detail.duration_ms)
    settles, steps = await sleep_consolidated.window(settings.memory_path, start, end)
    return await sleep_consolidated.build(settings.memory_path, [detail.commit_hash], settles, steps)


@router.get("/sleep/history/{commit}/pages/{entity_id}/change", response_model=SleepPageChange)
async def sleep_cycle_page_change_route(commit: str, entity_id: str, request: Request, response: Response,
                                        settings: Settings = Depends(get_settings)):
    """What one plain cycle did to one page — the same change as a run's, from its one commit."""
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit or "") or not _PAGE_ID.fullmatch(entity_id):
        raise HTTPException(status_code=404, detail="Not a Sleep cycle commit")
    etag = _items_etag(settings.memory_path, f"commit|{commit}|page|{entity_id}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    detail = await git_service.get_sleep_cycle_detail(settings.memory_path, commit)
    if detail is None or detail.kind != "sleep":
        raise HTTPException(status_code=404, detail="Not a Sleep cycle commit")
    start, end = sleep_consolidated.cycle_window(detail.date, detail.duration_ms)
    settles, steps = await sleep_consolidated.window(settings.memory_path, start, end)
    found = await sleep_page_change.build(settings.memory_path, [detail.commit_hash], settles, steps, entity_id)
    if found is None:
        raise HTTPException(status_code=404, detail="The cycle did not touch that page")
    return found


def _day_zone():
    """The machine's zone and its name: a day here is the person's own, as on a project's page."""
    name = handshake.local_timezone() or "UTC"
    return when.zone(name), name


def _a_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, "a day is YYYY-MM-DD")


@router.get("/sleep/days", response_model=SleepDays)
async def sleep_days_route(request: Request, response: Response, end: str | None = Query(None),
                           weeks: int = Query(53, ge=1, le=54), settings: Settings = Depends(get_settings)):
    """The Sleep page's year (owner 2026-12-22): per day, how much came in, from where, and whether Sleep ran. Ends today
    unless ``end`` names another day. Engine-free; counts only."""
    mp = settings.memory_path
    tz, name = _day_zone()
    last = _a_day(end) if end else datetime.now(tz).date()
    etag = await sync_service.etag_for_async(mp, "episodes", "git_head", extra=f"{sleep_days.SHAPE}|{last}|{weeks}|{name}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    sleep_days.start_warm(mp)
    return await sleep_days.year(mp, end=last, weeks=weeks, tz=tz)


@router.get("/sleep/days/{day}", response_model=SleepDay)
async def sleep_day_route(day: str, request: Request, response: Response, settings: Settings = Depends(get_settings)):
    """One day of it: what came in by source, the consolidations that wrote that day (the history's own entries) and what
    Sleep's calls cost that day."""
    mp, at = settings.memory_path, _a_day(day)
    tz, name = _day_zone()
    etag = await sync_service.etag_for_async(mp, "episodes", "git_head", "telemetry", "sleep",
                                             extra=f"{sleep_days.SHAPE}|{at}|{name}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    return await sleep_days.one(mp, at, tz, telemetry.bank_name(settings))


@router.get("/sleep/days/{day}/items", response_model=list[EpisodeQueueItem])
async def sleep_day_items_route(day: str, request: Request, response: Response,
                                origin: list[str] = Query(..., min_length=1), offset: int = Query(0, ge=0),
                                limit: int = Query(20, ge=1, le=200),
                                settings: Settings = Depends(get_settings)):
    """What one source (its one or more origins) brought in that day, newest first, as the Sleep page's own rows; only
    the rows sent are read. ``X-Total-Count`` is the total."""
    mp, at = settings.memory_path, _a_day(day)
    tz, name = _day_zone()
    etag = await sync_service.etag_for_async(mp, "episodes",
                                             extra=f"{sleep_days.SHAPE}|{EPISODES_SHAPE}|{at}|{sorted(origin)}|{offset}|{limit}|{name}")
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early

    def build() -> tuple[int, list[EpisodeQueueItem]]:
        found = sleep_days.episodes_on(mp, at, tz, frozenset(origin))
        return len(found), _episode_items(mp, found[offset:offset + limit])

    total, rows = await run_in_threadpool(build)
    response.headers["X-Total-Count"] = str(total)
    return rows


@router.get("/sleep/queue", response_model=SleepQueueResponse)
async def sleep_queue(
    origin: str | None = Query(None),
    state: str | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    settings: Settings = Depends(get_settings),
):
    """What is waiting, one row per conversation, with where it stands in the running run —
    ``waiting | reading | read | filed | could_not_be_read | parked`` and, for a failure, a
    reason enum and how many tries it has had. Frontmatter only (the bank index, never a body),
    bounded (``limit`` ≤ 200); the app refetches it when the run's counts move, not per tick."""
    found, kept = await run_in_threadpool(sleep_queue_service.collect, settings.memory_path, origin=origin, state=state)
    rows = [r.item for r in found]   # the one selection, shared with the phone's `GET /capture/queue`
    return SleepQueueResponse(total=len(rows), waiting=len(sleep_queue_service.waiting(found)), offset=offset,
                              items=rows[offset:offset + limit], kept=kept,
                              kept_per_night=saved_words.per_night())


#: Bumped when a row of `GET /sleep/episodes` gains a field or changes for the same files (folded into its ETag).
#: episodes-5: `site` is the link's own host, not its registrable domain (owner 2026-11-23).
#: episodes-6: `openKind` / `openValue` — where the original opens (owner 2026-11-23).
#: episodes-12: `unsavedAt` — the save was taken off its list after saving (notch_posts, ruling 87).
#: episodes-11: `post` — a saved post's compact card (G249, owner 2026-11-30).
#: episodes-10: `device` is `null` for a conversation stamped with this computer's own id (it was a copy, then the home).
#: episodes-9: `meeting` (call app, length, invitees) and a meeting's preview as its summary's plain words (owner
#: 2026-11-23).
#: episodes-7: `change` — new, updated or removed at its source (owner 2026-11-23).
#: episodes-8: `chat` — the chat a sitting belongs to (owner 2026-11-23).
EPISODES_SHAPE = "episodes-13"   # episodes-13: `waitingSince` (2026-12-02); episodes-4: a recorder's meetings group under it (`queue_origin`); episodes-3: `device` (G212); episodes-2: `site` (owner 2026-10-20)


@router.get("/sleep/episodes", response_model=list[EpisodeQueueItem])
async def sleep_episodes(
    request: Request,
    response: Response,
    processed: bool | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int | None = Query(None, ge=1, le=1000),
    settings: Settings = Depends(get_settings),
):
    """Episodes in the cycle's chronology, one row each. With no query, every episode (queued + processed) — the
    original shape, kept for any client that still asks for it. ``processed=false`` is what the Sleep page shows (its
    Waiting rows and a source's queue strip): only the waiting ones, chosen from the cached headers, so a bank of
    thousands read episodes costs one directory scan, not a body read each (2026-10-19: 8,237 rows, 4.5 MB, 2.4–3.5 s
    on every Sleep page load). ``processed=true`` with ``offset``/``limit`` pages the read ones. ``X-Total-Count`` is
    the filtered total. ETag over ``episodes`` (+ the folder registry a folder file's copy path reads, the query and
    :data:`EPISODES_SHAPE`); not a Store domain — the app holds the rows and the tag in memory."""
    mp = settings.memory_path
    folders = sync_service.file_mtime(folder_source.registry_path(mp))
    etag = await sync_service.etag_for_async(mp, "episodes",
                                             extra=f"{EPISODES_SHAPE}|{processed}|{offset}|{limit}|{folders:.6f}")
    not_modified = sync_service.conditional(request, response, etag)
    if not_modified is not None:
        return not_modified

    def build() -> tuple[int, list[EpisodeQueueItem]]:
        headers = episode_headers(mp, processed)
        window = headers[offset:offset + limit] if limit is not None else headers[offset:]
        return len(headers), _episode_items(mp, window)   # a body read for every row sent: 200 ms for 3,500 (G238)

    total, rows = await run_in_threadpool(build)
    response.headers["X-Total-Count"] = str(total)
    return rows


def _episode_items(mp, window) -> list[EpisodeQueueItem]:
    """One row per episode file in ``window`` (cached headers): the Waiting list's rows and the kept list's."""
    roots = episode_copy.folder_roots(mp)
    own_device = episode_copy.own_device_id()
    legacy = episode_waiting.legacy_reads(mp)
    items: list[EpisodeQueueItem] = []
    for ep in episode_rows(window):   # a file gone since the listing is skipped, never a 500
        body = ep["body"]
        fm = ep["frontmatter"]
        kind, value = episode_copy.copy_target(fm, body, roots)
        opens = episode_copy.open_target(fm, body, roots)
        facets = episode_copy.row_facets(fm, own_device)
        items.append(
            EpisodeQueueItem(
                id=ep["id"],
                timestamp=ep["timestamp"],
                source=ep["source"],
                origin=ep["origin"],
                title=sensitive_titles.title_shown(ep["title"], fm),
                preview=sensitive_titles.title_shown(meeting_transcripts.summary_plain(body) or body.lstrip()[:200].strip(), fm),
                chars=len(body),
                processed=ep["processed"],
                processed_by=ep["processed_by"],
                waiting_since=episode_waiting.waiting_since(
                    fm, legacy, full=lambda i=ep["id"]: bank_index.with_turns(bank_index.file(mp, "episodes", f"{i}.md"))),
                copy_kind=kind,
                copy_value=value or ep["id"],
                changed_at=episode_copy.changed_at(fm) or ep["timestamp"],
                site=facets["site"],
                device=facets["device"],
                open_kind=opens[0] if opens else None,
                open_value=opens[1] if opens else None,
                change=episode_revision.waiting_state(fm),
                chat=EpisodeChat(**chat) if (chat := episode_copy.chat_of(fm)) else None,
                meeting=EpisodeMeetingBrief(**facets["meeting"]) if facets["meeting"] else None,
                post=_post_brief(mp, ep["id"], fm, body),
                unsaved_at=history_index.unsaved_wire(fm),
            )
        )
    return items


def _post_brief(mp, episode_id: str, fm: dict, body: str) -> EpisodePostBrief | None:
    """G249: a saved post's compact card; None for every other episode, and never a failed row."""
    if not authorship.is_saved(fm):
        return None
    try:
        got = post_card.brief(mp, episode_id, fm, body)
    except Exception:  # noqa: BLE001 - a row is drawn without its card rather than not at all
        return None
    return EpisodePostBrief(**got) if got else None


#: Bumped when `GET /sleep/kept` changes shape for the same files (folded into its ETag).
KEPT_SHAPE = "kept-1"


@router.get("/sleep/kept", response_model=SleepKept)
async def sleep_kept(
    request: Request,
    response: Response,
    origin: str | None = Query(None, max_length=80),
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    settings: Settings = Depends(get_settings),
):
    """The older saves Sleep has not read yet (ruling 80), in order (owner 2026-11-23: "it would be nice to see what was
    kept ... in a nice orderly manner"): every save waiting its turn in the pile — Sleep reads about ``keptPerNight`` of
    them a night, newest first, and one first when the person talks about it. ``sources`` is the whole breakdown, most
    first, each with its newest item's time; with ``origin``, ``items`` is that source's page, newest first (``limit`` ≤
    100) — the same rows the Waiting list draws. The same predicate as ``/sleep/queue``'s ``kept`` count, so the two
    never disagree. Cached headers; a body is read only for the rows sent. Not a Store domain: ETag over ``episodes``."""
    mp = settings.memory_path
    folders = sync_service.file_mtime(folder_source.registry_path(mp))
    etag = await sync_service.etag_for_async(
        mp, "episodes", extra=f"{KEPT_SHAPE}|{EPISODES_SHAPE}|{origin}|{offset}|{limit}|{folders:.6f}")
    not_modified = sync_service.conditional(request, response, etag)
    if not_modified is not None:
        return not_modified

    def build() -> SleepKept:
        by_origin: dict[str, list] = {}
        for f in bank_index.files(mp, "episodes"):
            fm = f.frontmatter
            if history_index.save_state(fm) == "pile" and not fm.get("source_deleted_at"):
                by_origin.setdefault(queue_origin(fm), []).append(f)

        def stamp(f) -> tuple[str, str]:
            return str(f.frontmatter.get("timestamp", "") or ""), str(f.frontmatter.get("id", f.stem))

        sources = sorted((SleepKeptSource(origin=o, count=len(files), newest=max(stamp(f) for f in files)[0] or None)
                          for o, files in by_origin.items()), key=lambda s: (-s.count, s.origin))
        items: list[EpisodeQueueItem] = []
        if origin:
            files = sorted(by_origin.get(origin, []), key=stamp, reverse=True)
            items = _episode_items(mp, files[offset:offset + limit])
        return SleepKept(total=sum(s.count for s in sources), sources=sources, origin=origin or None, offset=offset,
                         items=items)

    return await run_in_threadpool(build)


def _run_options_response(settings: Settings) -> SleepRunOptions:
    opts = sleep_run_prefs.load(get_registry(settings))
    return SleepRunOptions(
        batch_size=sleep_run_prefs.effective_batch_size(opts, settings),
        batch_size_choices=list(sleep_run_prefs.BATCH_CHOICES),
        continue_after_reset=opts.continue_after_reset,
        reserve_pct=opts.reserve_pct,
        reserve_choices=list(sleep_run_prefs.RESERVE_CHOICES),
        scheduled_use_plan=opts.scheduled_use_plan,
        spend_limit_usd=opts.spend_limit_usd,
        spend_limit_choices=list(sleep_spend.CHOICES),
        keep_awake=opts.keep_awake,
        light_old_saves=opts.light_old_saves,
        keep_awake_screen_off=opts.keep_awake_screen_off,
        batch_api=opts.batch_api,
    )


@router.get("/sleep/run-options", response_model=SleepRunOptions)
async def get_run_options(settings: Settings = Depends(get_settings)):
    """Reading options: how often progress is saved, the opt-in continue-after-reset switch
    (TODO ruling 15, off) and the reserve line (off). Not a Store domain — no ETag."""
    return _run_options_response(settings)


@router.get("/sleep/caffeinate", response_model=CaffeinateStatus)
async def get_caffeinate(settings: Settings = Depends(get_settings)):
    """G243, Caffeinate: is this machine kept awake for Sleep, and if not, why. Read-only; the switch is ``keepAwake``
    on ``/sleep/run-options``. Not a Store domain — no ETag. Reads the machine's power off the event loop."""
    from api.services import keep_awake

    return await asyncio.to_thread(keep_awake.snapshot, settings)


@router.post("/caffeinate/manual", response_model=CaffeinateStatus)
async def start_manual_keep_awake(body: CaffeinateManualBody, settings: Settings = Depends(get_settings)):
    """The person's own keep-awake on THIS machine (owner 2026-11-30, from the menu bar): until turned off, 1 h, 4 h or
    until tomorrow morning, the screen kept on or let turn off. Its own lease beside the Sleep hold. Local on a copy:
    it keeps the machine it was asked on awake."""
    from api.services import keep_awake

    if body.for_ not in keep_awake.MANUAL_CHOICES:
        raise HTTPException(status_code=422, detail=f"for must be one of {list(keep_awake.MANUAL_CHOICES)}")
    if not keep_awake.available():
        raise HTTPException(status_code=409, detail="This machine can't be kept awake")
    await asyncio.to_thread(keep_awake.manual_start, body.for_, body.screen_on)
    return await asyncio.to_thread(keep_awake.snapshot, settings)


@router.put("/caffeinate/manual", response_model=CaffeinateStatus)
async def change_manual_keep_awake(body: CaffeinateManualScreen, settings: Settings = Depends(get_settings)):
    """Keep the screen on, or let it turn off, for the manual keep-awake already on (its end stays). 409 when off."""
    from api.services import keep_awake

    if await asyncio.to_thread(keep_awake.manual_set_screen, body.screen_on) is None:
        raise HTTPException(status_code=409, detail="The keep-awake is off")
    return await asyncio.to_thread(keep_awake.snapshot, settings)


@router.delete("/caffeinate/manual", response_model=CaffeinateStatus)
async def stop_manual_keep_awake(settings: Settings = Depends(get_settings)):
    """Turn the manual keep-awake off now. Idempotent; the Sleep hold is left alone."""
    from api.services import keep_awake

    await asyncio.to_thread(keep_awake.manual_stop)
    return await asyncio.to_thread(keep_awake.snapshot, settings)


@router.put("/sleep/run-options", response_model=SleepRunOptions)
async def put_run_options(body: SleepRunOptionsUpdate, request: Request, settings: Settings = Depends(get_settings)):
    """Merge the fields sent; validate against the choice lists (422 otherwise). Never 409s: a
    run snapshots its options when it starts, so a change applies to the next start or Continue."""
    sent = body.model_fields_set
    changes: dict = {}
    if "batch_size" in sent:
        if body.batch_size not in sleep_run_prefs.BATCH_CHOICES:
            raise HTTPException(status_code=422, detail=f"batchSize must be one of {list(sleep_run_prefs.BATCH_CHOICES)}")
        changes["batch_size"] = body.batch_size
    if "continue_after_reset" in sent:
        if body.continue_after_reset is None:
            raise HTTPException(status_code=422, detail="continueAfterReset must be true or false")
        changes["continue_after_reset"] = body.continue_after_reset
    if "reserve_pct" in sent:
        if body.reserve_pct is not None and body.reserve_pct not in sleep_run_prefs.RESERVE_CHOICES:
            raise HTTPException(status_code=422, detail=f"reservePct must be null or one of {list(sleep_run_prefs.RESERVE_CHOICES)}")
        changes["reserve_pct"] = body.reserve_pct
    if "scheduled_use_plan" in sent:
        # Ruling 4b: the machine's "Scheduled runs may use my plan" switch — the one door a plan has on a schedule.
        if body.scheduled_use_plan is None:
            raise HTTPException(status_code=422, detail="scheduledUsePlan must be true or false")
        changes["scheduled_use_plan"] = body.scheduled_use_plan
    if "spend_limit_usd" in sent:
        if body.spend_limit_usd is not None and not sleep_spend.valid(body.spend_limit_usd):
            raise HTTPException(status_code=422, detail=f"spendLimitUsd must be null or above 0, up to {sleep_spend.MAX_USD:g}")
        changes["spend_limit_usd"] = body.spend_limit_usd
    if "keep_awake" in sent:
        if body.keep_awake is None:
            raise HTTPException(status_code=422, detail="keepAwake must be true or false")
        changes["keep_awake"] = body.keep_awake
    if "light_old_saves" in sent:
        if body.light_old_saves is None:
            raise HTTPException(status_code=422, detail="lightOldSaves must be true or false")
        changes["light_old_saves"] = body.light_old_saves
    if "keep_awake_screen_off" in sent:
        if body.keep_awake_screen_off is None:
            raise HTTPException(status_code=422, detail="keepAwakeScreenOff must be true or false")
        changes["keep_awake_screen_off"] = body.keep_awake_screen_off
    if "batch_api" in sent:
        if body.batch_api is None:
            raise HTTPException(status_code=422, detail="batchApi must be true or false")
        if body.batch_api and auth.phone_device(request) is not None:
            # The Mac says what it costs in time and retention before it is turned on; the phone has no such screen.
            raise HTTPException(status_code=403, detail="Turn this on from your Mac.")
        changes["batch_api"] = body.batch_api
    if changes:
        sleep_run_prefs.write(get_registry(settings), **changes)
        phone = auth.phone_device(request)
        if phone is not None:
            logger.info("sleep run options %s changed via phone %s", sorted(changes), phone.id)
    if "keep_awake" in changes:
        # Caffeinate: the switch takes effect now — off lets go at once, on holds if a run is reading or close.
        from api.services import keep_awake

        await asyncio.create_task(keep_awake.watch(settings))   # its own context: the watch unpins the bank
    return _run_options_response(settings)


async def _schedule_response(settings: Settings, cfg: ScheduleConfig) -> ScheduleResponse:
    """The schedule, plus — while it runs on its own — why a scheduled run would have no engine it may use (owner
    decision 2, 2026-10-16). A readiness check that fails never fails the schedule: it just says nothing."""
    from api.services import engine_readiness

    out = ScheduleResponse(**cfg.model_dump())
    if cfg.mode == "manual":
        return out
    try:
        problem = await engine_readiness.scheduled_problem(settings, get_registry(settings))
    except Exception:  # noqa: BLE001
        problem = None
    if problem is not None:
        out.warning, out.warning_code = problem.sentence, problem.code
    return out


@router.get("/sleep/schedule", response_model=ScheduleResponse)
async def get_schedule(settings: Settings = Depends(get_settings)):
    return await _schedule_response(settings, sleep_scheduler.load_schedule(settings.memory_path))


@router.put("/sleep/schedule", response_model=ScheduleResponse)
async def put_schedule(
    cfg: ScheduleConfig,
    request: Request,
    settings: Settings = Depends(get_settings),
):
    sleep_scheduler.save_schedule(settings.memory_path, cfg)
    phone = auth.phone_device(request)
    if phone is not None:
        logger.info("sleep schedule set to %s via phone %s", cfg.mode, phone.id)
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        sleep_scheduler.register_job(scheduler, settings, cfg)
    return await _schedule_response(settings, cfg)


@router.get("/sleep/engine", response_model=SleepEngineResponse)
async def get_sleep_engine(settings: Settings = Depends(get_settings)):
    """G122 — Settings → Sleep's engine & model picker: what's configured
    now, every candidate's live state, and both trigger-source previews
    (ruling 4 made visible, not hidden — see `SleepEnginePreviews`)."""
    return await sleep_engine_prefs.build_response(settings, get_registry(settings))


@router.post("/sleep/engine/models/refresh", response_model=SleepEngineResponse)
async def refresh_sleep_engine_models(body: SleepEngineModelsRefresh, settings: Settings = Depends(get_settings)):
    """Engine picker v2 (ruling 48 part 11): the person's Refresh — re-read ONE card's model list from its own harness
    now (`claude --help`, the tool's `models`, the ChatGPT plan's `model/list`, Ollama's tags), then answer what a GET
    would. Only ever on the person's click: the page itself never probes (ruling 46), and nothing here spends."""
    reg = get_registry(settings)
    if not await sleep_engine_prefs.refresh_models(settings, body.id):
        raise HTTPException(status_code=422, detail="That engine has no model list to refresh.")
    return await sleep_engine_prefs.build_response(settings, reg)


@router.put("/sleep/engine", response_model=SleepEngineResponse)
async def put_sleep_engine(body: SleepEngineChoice, request: Request, settings: Settings = Depends(get_settings)):
    """Validates and persists the choice, then re-reads through the same
    `build_response` a GET would use — the echoed body can never drift from
    what a follow-up GET reports."""
    reg = get_registry(settings)
    phone = auth.phone_device(request)
    if phone is not None:
        # Phone parity slice 5 (DECISION 2): an engine already connected only; nothing that adds a key, a plan or spend.
        refusal = sleep_engine_prefs.phone_choice_refusal(body, await sleep_engine_prefs.build_response(settings, reg))
        if refusal:
            raise HTTPException(status_code=403, detail=refusal)
        logger.info("sleep engine set to %s via phone %s", body.mode, phone.id)
    pinned, source = sleep_engine_prefs.configured_choice(settings, reg)
    if source == "env" and body.mode != pinned:
        # CICADA_LLM_MODE in the environment outranks the stored choice, so a
        # write here would answer 200 and change nothing the person can see.
        raise HTTPException(status_code=409, detail=sleep_engine_prefs.env_pin_sentence(pinned))
    if source == "env" and any(choice is not None and choice.model for choice in (body.roles or {}).values()):
        # A role's model stored under an environment pin would be read by nothing: refused, never stored and ignored.
        raise HTTPException(status_code=409, detail=sleep_engine_prefs.env_pin_sentence(pinned))
    sleep_engine_prefs.validate_and_write(body, reg)
    return await sleep_engine_prefs.build_response(settings, reg)



def _sleep_busy() -> HTTPException:
    return HTTPException(409, "Sleep is reading the memory; try again in a minute.")


@router.get("/sleep/episodes/{episode_id}/forget")
async def forget_waiting_preview(episode_id: str, settings: Settings = Depends(get_settings)) -> dict:
    """Ruling 98: what Delete's second choice would also remove for this conversation — counts only, nothing written."""
    from api.services import episode_forget

    if "/" in episode_id or not private_store.exists(private_store.path(settings.memory_path, episode_id)):
        raise HTTPException(404, "No such conversation.")

    def read() -> dict:
        return episode_forget.summary(settings.memory_path, episode_forget.plan(settings.memory_path, [episode_id]))

    return {"id": episode_id, **(await run_in_threadpool(read))}


@router.delete("/sleep/episodes/{episode_id}", dependencies=[Depends(_refuse_in_demo)])
@write_admission.route(refuse=_sleep_busy)
async def delete_waiting_episode(episode_id: str, forget: bool = False,
                                 settings: Settings = Depends(get_settings)) -> dict:
    """Ruling 97 (owner 2026-12-03, "also in sleep queue"): the person's Delete of a conversation waiting in Sleep's
    queue, after one confirm. Its words leave the bank (git keeps the older version) and it is never read.
    ``forget=true`` (ruling 98) also removes what only it taught: one read before and waiting again taught something.
    Counts only."""
    from api.services import episode_delete

    if "/" in episode_id or not private_store.exists(private_store.path(settings.memory_path, episode_id)):
        raise HTTPException(404, "No such conversation.")
    def work() -> dict:
        from api.services import recently_deleted

        return recently_deleted.delete(settings.memory_path, [episode_id], forget=forget)

    try:
        out = await run_in_threadpool(work)
    except episode_delete.DeleteRefused as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": episode_id, **out}

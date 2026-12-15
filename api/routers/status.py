import asyncio
import time
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from api import settings_file
from api.config import Settings, get_settings
from api.models.schemas import (
    HealthResponse,
    StatusConnections,
    StatusEpisodes,
    StatusGates,
    StatusInbox,
    StatusResponse,
    StatusSettings,
    StatusSettingsEffective,
    StatusSleep,
)
from api.services import (
    folder_list,
    bank_index,
    bank_registry,
    embedding_health,
    env_overrides,
    git_service,
    inbox_service,
    sleep_catch_up,
    sleep_cycle,
    sleep_debt,
    sleep_scheduler,
    sync_service,
    sync_ticker,
    telemetry,
)
from api.services import private_store
from api.services.sleep_cycle import get_sleep_state

router = APIRouter()

# module-level cache: git_head(memory_path) -> last_sleep_at, so /status only
# shells out to `git log` when HEAD actually moved (a Sleep-cycle commit).
_last_sleep_cache: dict[str, str | None] = {}


@router.get("/healthz", response_model=HealthResponse, response_model_exclude_none=True)
async def healthz(request: Request, settings: Settings = Depends(get_settings)):
    """Auth-free liveness probe for the installer / doctor.

    Reports counts, the *resolved* embedding mode (post auto-degrade), and
    whether any vector index has been built so doctor can verify the offline
    path is active and the indexes exist without parsing logs.

    Every read happens off the event loop: two directory listings and two
    index connections are thousands of system calls on a large bank, and a
    probe that stalled on them stalled every other request with it.
    """
    from api.services import auth

    full = auth.bearer_admits(request.headers.get("authorization"), request)
    return await run_in_threadpool(_health, request.app.version, settings, full)


def _health(version: str, settings: Settings, full: bool = True) -> HealthResponse:
    """``full`` False (no token, owner decision 3, 2026-10-16): liveness, version and bank ids only — no path, no
    count, nothing that names the person's account or memory. ``exclude_none`` on the route drops the rest."""
    if not full:
        return HealthResponse(status="ok", version=version, bank_id=_active_bank_id(settings),
                              bank_ids=bank_registry.bank_ids(settings.memory_root))
    memory_path = settings.memory_path
    return HealthResponse(
        status="ok",
        version=version,
        entity_count=_count_md(memory_path / "entities"),
        episode_count=_count_md(private_store.folder(memory_path)),
        embedding_mode=settings.resolved_embedding_mode,
        memory_path=str(memory_path),
        memory_root=str(settings.memory_root),
        bank_id=_active_bank_id(settings),
        bank_ids=bank_registry.bank_ids(settings.memory_root),
        leann_present=_vector_index_present(memory_path),
        embedding_model=_embedding_model(memory_path, settings),
        embedding_problem=(embedding_health.problem(memory_path) or {}).get("kind"),
    )


def _active_bank_id(settings: Settings) -> str | None:
    """The request's pinned bank's id (G183(d) pins it before the handler), else the active one's."""
    pin = bank_registry.pinned_bank()
    if pin is not None and pin.root == Path(settings.memory_root):
        return pin.id
    return bank_registry.bank_id(settings.memory_root, bank_registry.active_bank_name(settings.memory_root))


def _embedding_model(memory_path: Path, settings: Settings) -> str | None:
    try:
        from api.services import embedding_models

        return embedding_models.recorded_model(memory_path) or embedding_models.build_model(memory_path, settings)
    except Exception:  # noqa: BLE001 — a liveness probe never fails over a label
        return None


#: folder -> ((its inode, its modified time), its count of ``*.md``): a name added, removed or renamed moves both.
_counts: dict[str, tuple[tuple[int, int], int]] = {}
#: A folder changed this recently may change again within the same clock tick: its count is answered, not remembered.
_SETTLED_NS = 2_000_000_000


def _count_md(directory: Path) -> int:
    """The folder's count of ``*.md``, listed again only after the folder changed: counting 31,000 names on every ask
    took 92% of ``/healthz``'s time beside Sleep's threads (G238). One bulk listing (`folder_list`) when it is needed,
    since ``os.listdir`` gives the interpreter lock up around every name."""
    key = str(directory)
    try:
        at = directory.stat()   # before the listing: a change during it shows as a newer time on the next ask
        stamp = (at.st_ino, at.st_mtime_ns)
        hit = _counts.get(key)
        if hit is not None and hit[0] == stamp:
            return hit[1]
        with private_store.raw("a count of names for /healthz, which also answers on a memory it can not read"):
            count = len(folder_list.listed(key, (".md",)))
    except OSError:
        return 0
    if time.time_ns() - at.st_mtime_ns > _SETTLED_NS:
        _counts[key] = (stamp, count)
    return count


def _vector_index_present(memory_path: Path) -> bool:
    """True if a vector index has been built.

    Checks the sqlite-vec index first (``vector_index.db`` with recorded
    ``index_meta``); falls back to detecting legacy LEANN ``*.meta.json``
    sidecars so a not-yet-reindexed install still reports an index as present.
    (Field name kept as ``leann_present`` in the API response for now to avoid
    a coordinated Swift-side rename.)
    """
    if (memory_path / "vector_index.db").exists():
        try:
            from api.services.vector_index import SqliteVecIndexer

            if SqliteVecIndexer(memory_path).index_info():
                return True
        except Exception:
            pass
    leann_dir = memory_path / "leann"
    return leann_dir.exists() and any(leann_dir.glob("*.meta.json"))


@router.get("/status", response_model=StatusResponse)
async def get_status(settings: Settings = Depends(get_settings)):
    # Speed 2026-10-29: one listing per directory for the whole answer — the inbox count, the episode scan and the
    # debt read each listed `episodes/` (and the count `entities/`) again; the worker threads copy this context.
    with sync_ticker.request_scans(settings.memory_path):
        return await _status(settings)


async def _status(settings: Settings) -> StatusResponse:
    state = get_sleep_state()
    total, by_kind, unprocessed, last_ingested = await run_in_threadpool(
        _scan_bank, settings.memory_path
    )

    last_sleep = await _last_sleep_at(settings.memory_path)

    # G125 (4): `next_sleep_at` must be calibrated to the mode, not just the
    # daily HH:MM — an `interval` schedule needs the last real cycle's time
    # as its anchor, and `after_import` needs the newest unprocessed
    # episode's. Both already live on `SleepDebt`, so one `compute()` call
    # (itself cached — see its own docstring) covers both without a second
    # bank scan. `last_cycle_at` is derived from `hours_since_last_cycle`
    # rather than exposing `sleep_debt`'s private cached datetime.
    debt = await sleep_debt.compute(settings.memory_path, settings)
    # The rest reads small files (the schedule, the connections' prefs, the catch-up refusal): a worker thread, since
    # the app asks this every few seconds and a read on the loop holds every other request (event_loop, 2026-12-06).
    return await run_in_threadpool(_status_body, settings, state, (total, by_kind, unprocessed, last_ingested),
                                   last_sleep, debt)


def _status_body(settings: Settings, state, scan: tuple, last_sleep: str | None, debt) -> StatusResponse:
    total, by_kind, unprocessed, last_ingested = scan
    last_cycle_at = (
        datetime.now() - timedelta(hours=debt.hours_since_last_cycle)
        if debt.hours_since_last_cycle is not None else None
    )
    next_sleep = _next_sleep_at(
        settings.memory_path, last_cycle_at=last_cycle_at,
        newest_unprocessed_at=debt.newest_unprocessed_at,
    )

    from api.services.connections.registry import get_registry

    reg = get_registry(settings)
    conn_statuses = reg.cached_statuses()
    connected_ids = [c.id for c in conn_statuses if c.connected]
    # R-E24: the engine is what a Sleep you start would run on — the same
    # answer the POWERS line shows — not the first connected card.
    engine_id = reg.engine_connection_id(conn_statuses)
    engine = next((c.engine_role for c in conn_statuses if c.id == engine_id), None)

    return StatusResponse(
        sleep=StatusSleep(
            status=state.status,
            stage=state.stage,
            total_stages=state.total_stages,
            cycle_id=state.cycle_id,
            error=state.error,
            notice=(None if state.status == "running" or state.error
                    else sleep_catch_up.refusal(settings.memory_path)),
            writing=sleep_cycle.writing_of(state),
        ),
        inbox=StatusInbox(total=total, by_kind=by_kind),
        episodes=StatusEpisodes(
            unprocessed=unprocessed,
            last_ingested_at=last_ingested,
            readable=debt.readable_count,
        ),
        last_sleep_at=last_sleep,
        next_sleep_at=next_sleep,
        connections=StatusConnections(connected=connected_ids, engine=engine),
        # G139 (R-O21/R-O22): Privacy & data and Advanced read these; each
        # gate comes from the function that enforces it, and env switches
        # travel by NAME only — a value can be a secret or an owner's path.
        telemetry="on" if telemetry.enabled() else "off",
        gates=StatusGates(**env_overrides.gates()),
        env_overrides=env_overrides.present(settings.model_fields_set),
        settings=_settings_sources(settings),
    )


def _settings_sources(settings: Settings) -> StatusSettings:
    """Names only, from what the backend's entry recorded when it read the settings file — never a value but the four
    `effective` ones."""
    src = settings_file.sources()
    return StatusSettings(
        file=src.file,
        from_file=list(src.from_file),
        from_environment=list(src.from_environment),
        replaced_by_environment=list(src.replaced_by_environment),
        effective=StatusSettingsEffective(
            agent_max_concurrency=settings.agent_max_concurrency,
            sleep_resolve_concurrency=settings.sleep_resolve_concurrency,
            summary_synthesis_enabled=settings.summary_synthesis_enabled,
            page_articles_enabled=settings.page_articles_enabled,
        ),
    )


def _scan_bank(memory_path: Path) -> tuple[int, dict[str, int], int, str | None]:
    """Sync helper for the blocking file-scanning pieces of ``/status``.

    The inbox count is what the inbox serves (``inbox_service.served_counts``),
    never a count of files on disk; it and the episode scan share one
    threadpool hop so the event loop isn't blocked by filesystem/YAML work.
    """
    total, by_kind = inbox_service.served_counts(memory_path)
    unprocessed, last_ingested = _episode_counts(memory_path)
    return total, by_kind, unprocessed, last_ingested


#: bank -> (episodes fingerprint, (waiting for a model read, newest timestamp)). Both are read from the episodes'
#: headers alone, so they hold while the folder does (speed 2026-10-29: two passes over 8.5k headers a call).
_EPISODE_COUNTS: dict[str, tuple[str, tuple[int, str | None]]] = {}


def _episode_counts(memory_path: Path) -> tuple[int, str | None]:
    from api.services import history_index

    stamp = bank_index.dir_fingerprint(private_store.folder(Path(memory_path)))
    hit = _EPISODE_COUNTS.get(str(memory_path))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    unprocessed, newest = 0, ""
    for f in bank_index.files(memory_path, "episodes"):
        if history_index.waits_for_model(f.frontmatter):   # index-only episodes never wait (2026-10-18)
            unprocessed += 1
        ts = str(f.frontmatter.get("timestamp") or "")
        if ts > newest:
            newest = ts
    out = (unprocessed, newest or None)
    _EPISODE_COUNTS[str(memory_path)] = (stamp, out)
    return out


def _last_ingested_at(memory_path: Path) -> str | None:
    """Latest episode timestamp across all episodes, or None."""
    return _episode_counts(memory_path)[1]


async def _last_sleep_at(memory_path: Path) -> str | None:
    """Date of the most recent Sleep cycle commit, or None.

    Cached per HEAD (read from ``.git/HEAD``, no subprocess — see
    ``sync_service.git_head``) so ``git log`` only runs again once HEAD
    actually moves, instead of on every ``/status`` call.
    """
    head = await asyncio.to_thread(sync_service.git_head, memory_path)   # a file read: off the loop
    cache_key = f"{memory_path}:{head}"
    if cache_key in _last_sleep_cache:
        return _last_sleep_cache[cache_key]

    # Only the subject and date are read here: no figures, no ledger join (loop_rest, 2026-12-07).
    history = await git_service.get_sleep_history(memory_path, limit=50, entries_only=True)
    result = None
    for entry in history:
        if entry.message.lower().startswith("sleep cycle"):
            result = entry.date
            break

    _last_sleep_cache[cache_key] = result
    return result


def _next_sleep_at(
    memory_path: Path, *, last_cycle_at: datetime | None = None,
    newest_unprocessed_at: datetime | None = None,
) -> str | None:
    """Next occurrence of the persisted schedule, or None per mode (G125 (4)).

    Delegates to ``sleep_scheduler.next_run_at`` (moved there for G53 so the
    state dictionary can share it without a service importing a router);
    kept as a function because the status route and its tests call it.
    """
    return sleep_scheduler.next_run_at(
        memory_path, last_cycle_at=last_cycle_at, newest_unprocessed_at=newest_unprocessed_at,
    )

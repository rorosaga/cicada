# The settings file first, before any other import (`api/settings_file.py`): a developer checkout's `api/.env` fills
# the environment (the environment wins), and litellm's own walk-up `.env` load is turned off for good.
from api import settings_file

settings_file.load()

import asyncio  # noqa: E402
import logging  # noqa: E402
import sys  # noqa: E402
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from api.config import get_settings
from api.routers import (
    agent_api,
    agent_methods,
    agents,
    ask,
    backlog,
    banks,
    books,
    capture,
    chat_follow as chat_follow_routes,
    chats as chats_routes,
    recently_deleted as recently_deleted_routes,
    backup as backup_routes,
    reminders as reminders_routes,
    storage as storage_routes,
    chat_sources,
    claims,
    clarifications,
    connections,
    connectors,
    consumption,
    contributors,
    conversations,
    decisions as decisions_routes,
    design,
    devices,
    door,
    diagnostics,
    embeddings,
    explore,
    export_requests,
    files,
    entities,
    github_repos,
    episodes,
    graph,
    inbox,
    intake,
    local_sources,
    maintenance,
    memory,
    memory_import,
    nudges,
    origins,
    page_joins,
    phone_memory,
    projects,
    reading,
    remote,
    rules,
    search,
    settings as settings_router,
    skills,
    videos,
    sleep,
    save_keep,
    saved_groups,
    sources,
    state,
    status,
    sync,
    bring_in as bring_in_routes,
    memory_file as memory_file_routes,
    sync_net as sync_net_routes,
    tools,
    traces,
    ways_in as ways_in_router,
    web_ui,
)
from api.services import bank_binding, bank_registry, response_compression, search_index, sleep_refusal, sleep_scheduler
from api.services import off_loop

# loop_rest 2026-12-07: a big response is validated and encoded in a thread, never on the loop (`off_loop`).
off_loop.install()
from api.services import question_order, sensitive_hold
from api.services import bank_index
from api.services.providers import warm_query_embedder
from api.services.auth import auth_enabled, get_token, require_token
from api.services.bank_migrations import run_bank_migrations
from api.services.connections import sealed_keys
from api.services import private_store
from api.version import __version__

# --- Logging setup ---
# Remove loguru default handler and add our own format
logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <7}</level> | <cyan>{name}</cyan>: <level>{message}</level>",
    level="INFO",
)

# Suppress litellm's verbose output and "Provider List" spam
logging.getLogger("LiteLLM").setLevel(logging.ERROR)
logging.getLogger("LiteLLM Proxy").setLevel(logging.ERROR)
logging.getLogger("LiteLLM Router").setLevel(logging.ERROR)
logging.getLogger("litellm").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)


# G136 / K9: the person's search words are never logged. uvicorn's access log
# writes every request line WITH its query string (to `logs/backend.*.log`
# under launchd, and both the plist and the app's spawn leave it on), and
# `/search?q=` fires on every keystroke of the palette; `/conversations/recent`
# carries a title filter the same way. Strip the query string of those paths
# at the logger, so the rail holds whatever flags uvicorn was started with.
# uvicorn configures its loggers before it imports this module, so the
# filter attached here is never replaced.
_QUERY_PATHS = frozenset({"/search", "/conversations/recent"})
#: source-page-v3 review (#561): the class, not a list of paths — ANY request whose query names a parameter that
#: carries the person's words (`q`/`query`: a search, a source page's search; `focus`: the Reader's quote to land on)
#: or a credential (`code`: an OAuth landing's authorization code) is logged with its query cut, whatever route took
#: it. A new route that takes a person's words names its parameter one of these (`test_main_access_log`'s gate walks
#: every route's query parameters and refuses another word-like name).
_REDACTED_PARAMS = frozenset({"q", "query", "focus", "code", "folder", "author"})


def _redacts(path: str, query: str) -> bool:
    """Whether an access-log line's query string is cut: a word or credential parameter anywhere in it, a search
    path, or an OAuth landing."""
    names = {part.split("=", 1)[0].strip().lower() for part in query.split("&") if part}
    return bool(names & _REDACTED_PARAMS) or path in _QUERY_PATHS or _is_callback(path)


def _is_callback(path: str) -> bool:
    """An OAuth sign-in's landing (``/sources/connectors/<id>/callback``, ``/connections/<id>/callback/<nonce>``): its
    query carries the authorization code, a credential — never logged (the credentials rail)."""
    parts = path.split("/")
    return (len(parts) == 5 and parts[1] == "sources" and parts[2] == "connectors" and parts[4] == "callback") or \
        (len(parts) == 5 and parts[1] == "connections" and parts[3] == "callback")


class _RedactQueryString(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        # uvicorn's access record: (client, method, path?query, http_version, status)
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
            path, sep, query = args[2].partition("?")
            if sep and _redacts(path, query):
                record.args = (args[0], args[1], f"{path}?…", args[3], args[4])
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactQueryString())

# LiteLLM is loaded lazily on first metered/non-Claude-SDK call (`price_supplement.load_litellm`), saving ~150 MB
# and ~3-5 s of start-up footprint on idle backends and plan-only installs.
def __getattr__(name: str):
    if name == "litellm":
        from api.services import price_supplement

        mod = price_supplement.load_litellm()
        globals()["litellm"] = mod
        return mod
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


#: How long shutdown waits for admitted writes still in flight (G183).
SHUTDOWN_DRAIN_S = 30.0


def _warm_page_headers(memory_path) -> None:
    """The page and conversation headers, read once and alone (``bank_index``); never raises."""
    try:
        for subdir in ("entities", "episodes"):
            bank_index.files(memory_path, subdir)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"start-up warm: page headers skipped ({type(exc).__name__})")


async def _staged_warm(memory_path) -> None:
    """Speed 2026-11-06: the launch warm-ups ran together and the app's first requests with them, every one wanting the
    page headers (9,000-page memory, backend just started: first `/status` 22 s, first `/graph` 45 s, past the app's
    30 s refresh timeout). The headers are read first, alone; then the rest start: the search model and index (G136),
    the sensitive hold (G235, the door to every engine) and the question order (ruling 70: the first hook after launch
    finds its tables warm). The app's own first requests wait on the same read (``bank_index``'s per-folder guard)."""
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _warm_page_headers, memory_path)
    loop.run_in_executor(None, warm_query_embedder, memory_path)
    search_index.warm_in_background(memory_path)
    loop.run_in_executor(None, sensitive_hold.warm, memory_path)
    loop.run_in_executor(None, question_order.warm, memory_path)


@asynccontextmanager
async def _replica_lifespan(app: FastAPI, settings):
    """A replica's start and stop (G132 phase 1 B): the follower (first copy, then fast-forwards) and nothing that
    writes a bank. ``app.state.scheduler`` stays None: a replica never schedules Sleep (ruling 4 runs at the home)."""
    from api.services import replica

    logger.info("This computer keeps a copy of a memory held elsewhere (replica mode)")
    app.state.scheduler = None
    asyncio.get_running_loop().create_task(_staged_warm(settings.memory_path))
    from api.services import private_folder   # G276: a copy holds the same words as its home

    private_folder.close(settings.memory_path)
    asyncio.get_running_loop().create_task(private_folder.at_start(settings.memory_path))
    # G132 phase 3b: the relay link (when the person set a relay) before the follower, so its first ask can take
    # either path; the direct listener when CICADA_DEVICE_URL names this computer's private address.
    from api.services import sync_net

    await sync_net.on_start(app, settings)
    replica.start()
    # G282: the one schedule a copy runs, and only while the home names this computer its backup place.
    from api.services import backup

    backup.start()
    # B3 (2026-11-25): a session this computer's own hook kept while this backend was away goes on to the home without
    # waiting for another session to end here.
    from api.services import local_spool

    local_spool.start()
    # Ruling 51g g2: a copy runs its own tailnet node too, when the person turned it on here, so it reaches its home
    # through the tailnet with no Tailscale app on either side (`sync_routes`' `node` route).
    from api.services import tailnet_node

    await asyncio.to_thread(tailnet_node.start, settings.port)
    try:
        yield
    finally:
        await asyncio.to_thread(tailnet_node.stop)
        await asyncio.to_thread(local_spool.stop)
        await asyncio.to_thread(backup.stop)
        await asyncio.to_thread(replica.stop)
        await sync_net.on_stop()
        from api.services import bank_watch

        bank_watch.stop_all()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # loop_rest 2026-12-07: a thread parsing the bank hands the interpreter lock over every 1 ms, not every 5, so the
    # loop is not starved while the restart's cold reads run side by side (`off_loop`).
    off_loop.share_the_lock()
    # The same day: a full garbage collection holds the lock 50 to 180 ms; while the caches fill they ran every few
    # seconds and found nothing to free (`gc_tuning`).
    from api.services import gc_tuning

    gc_tuning.spread_full_collections()
    # G278: a run on a scratch home never opens the account's own memory. Before anything is written.
    from api.services import memory_place

    memory_place.refuse_live(get_settings().memory_root)
    # G281 slice 1: a memory in a format this Cicada doesn't know is never read nor written; every request but /healthz
    # is answered with why (`private_store.refusal`, `MemoryRefused`). Before anything below reads or writes it.
    if not private_store.armed():
        private_store.install("note")   # a conversation reached outside the door is noted, by file and line
    app.state.memory_refused = private_store.refusal(get_settings().memory_path)
    if app.state.memory_refused:
        logger.error(app.state.memory_refused)
        yield
        return
    # G273: this backend's own log file (launchd's or the app's) keeps its last 2 MB once past 20 MB.
    from api.services import agent_wiring, diagnostics, log_trim
    from api.services.auth import cicada_home

    trimmed = log_trim.trim_own_logs(diagnostics.log_dirs(cicada_home(), agent_wiring.REPO_ROOT))
    if trimmed:
        logger.info(f"Log trimmed at start: {', '.join(trimmed)} (last 2 MB kept beside it as .1)")
    settings = get_settings()
    settings_file.log_summary()
    if auth_enabled():
        get_token()  # generate the token file on first boot so clients can read it
    else:
        logger.warning("CICADA_API_AUTH=off: the local API is UNAUTHENTICATED (dev/test only)")

    from api.services.connections import secrets as connection_secrets

    connection_secrets.settle()      # G281: a switch a crash cut short, or a secrets.env written beside the sealed file
    from api.services.connectors import reddit as reddit_connector

    reddit_connector.retire_form()   # ruling 128: a Reddit password an old form kept goes before anything reads the keys
    loaded = connection_secrets.load_secrets()
    if loaded:
        logger.info(f"Loaded {len(loaded)} provider key(s) from {connection_secrets.location()}")
    if connection_secrets.locked():
        logger.warning("The saved keys are sealed and can't be opened yet; trying again in the background")
        connection_secrets.keep_trying(then=reddit_connector.retire_form)

    from api.services import replica_guard, runtime_layout

    # G278: a memory whose folder moved since the last start keeps what Cicada keeps beside it (what was deleted, what
    # each device was sent, where each source was read up to). Before anything below reads or writes one of those.
    memory_place.at_start(settings.memory_root)

    # G132 phase 2: a hand-off cut short is finished (or a move that never committed its record undone) before this
    # backend reads which part it plays — the home or a replica — so it never starts half one and half the other.
    from api.services import home_move

    home_move.finish_at_start()
    # G132 bring-in: a merge a crash cut short is finished (or taken back) before the doors open; its window keeps
    # them closed meanwhile, so it runs beside the start.
    from api.services import bring_in_apply

    if bring_in_apply.window() is not None:
        import threading

        threading.Thread(target=bring_in_apply.resume_at_start, name="bring-in-resume", daemon=True).start()
    if runtime_layout.mode_conflict():
        logger.warning(runtime_layout.mode_conflict())
    # The mode this backend runs in is the one it started in: `replica_of` written or removed while it runs changes
    # nothing until it starts again (review of #567 — never a half-switched backend).
    if replica_guard.freeze():
        # G132 phase 1 B (ruling 51e2): this computer keeps a read-only copy. No scaffold, migration, seed, schedule,
        # catch-up, poll, listener or reindex job — only the follower, the words index and the query embedder.
        try:
            async with _replica_lifespan(app, settings):
                yield
        finally:
            replica_guard.thaw()
        return
    # Not a copy (any more): a copy left active from when it was one is never opened here (review of #567) — this
    # computer's own memory is active again before anything is scaffolded, scheduled or captured.
    from api.services import replica as _replica

    _replica.leave_copy(settings.memory_root)
    # Ruling 84: a harness session a backend that is gone left running dies with this start (recorded by process group).
    from api.services import harness_agent

    asyncio.get_running_loop().run_in_executor(None, harness_agent.reap_orphans)

    # The query embedder is preloaded (so the first /search request doesn't pay the model-load cost) by `_staged_warm`,
    # after the page headers: never awaited here, and `warm_query_embedder` swallows its own errors.
    # A search-model change that hasn't reached every table yet (a download that landed while the backend was
    # down, an interrupted re-embed) resumes in the background; it never runs while Sleep does.
    from api.services import embedding_models

    asyncio.get_running_loop().run_in_executor(
        None, embedding_models.start_reindex_if_needed, settings.memory_path, settings)
    # Pictures already on this Mac that the meaning index lacks (vision item 3): in the background, a little after
    # the start, only where the person installed the image encoder, never while Sleep runs.
    from api.services import image_index

    image_index.start_refresh(settings.memory_path, delay_s=image_index.SETTLE_S)
    # Added recordings, videos and photos that have no page yet (items added before pages existed, or while Sleep ran):
    # made once, in batches, in the background (ROR-117, `media_pages`).
    from api.services import media_pages

    media_pages.start_sync(settings.memory_path, delay_s=media_pages.SETTLE_S)
    # The small page of each list of saved posts (G246, ruling 81): made once a list holds something, in the background;
    # a no-op until `saved_posts.HIDE_POSTS` is on, on a replica and on a demo bank.
    from api.services import list_pages

    list_pages.start_sync(settings.memory_path, delay_s=list_pages.SETTLE_S)
    # A save named by its words that is still held outside the bank (noticed while Sleep held the pages, or by a build
    # that kept such saves out until their list was read) is written as the save it is (G221, ruling 77e).
    sources.land_held_saves_soon(settings, delay_s=20.0)
    logger.info(f"Memory path: {settings.memory_path}")
    logger.info(f"LLM model: {settings.litellm_model}")

    # Ensure the active bank's memory directories + seed files + git repo exist.
    # ``scaffold_bank`` is the single shared scaffolder used by both this lifespan
    # (legacy/default bank, in place at the root) and ``bank_registry.create_bank``
    # so every bank — including the legacy one — has identical structure:
    # ``nudges``/``clarifications`` for the shim/migration read path; ``inbox`` as
    # the write target; ``hubs`` for the regenerated hub tier (Stage 5.6);
    # ``sources`` for the media URL dedup index; ``candidates``/``_procedures``
    # for the M5 claim-layer milestones; plus the human-authored
    # ``_predicates.yaml`` / ``_preferences.md`` seeds (created if missing,
    # never clobbered).
    git_existed = (settings.memory_path / ".git").exists()
    bank_registry.scaffold_bank(settings.memory_path)
    # G276: the whole memory root (every bank, the registry, the trash) is the person's alone. The top folder now, what
    # is inside it in the background: a memory made before this is upgraded here, never by hand.
    from api.services import private_folder

    private_folder.close(settings.memory_root)
    asyncio.get_running_loop().create_task(private_folder.at_start(settings.memory_root))
    if not git_existed and (settings.memory_path / ".git").exists():
        logger.info("Initialized git repo in memory directory")

    # G181 phase 2: every bank gets its identity in banks.yaml (what a client on another machine compares, never a
    # path). Resolution is unchanged; never raises into boot. After the scaffold, so a legacy root's fresh git repo
    # already exists to keep banks.yaml out of the bank's history.
    bank_registry.ensure_bank_ids(settings.memory_root)
    memory_place.at_start(settings.memory_root)   # G278: a bank that had no id until now is noted too

    # The one-shot per-bank migrations (legacy nudges -> inbox/, duplicate open
    # question collapse, decay-class backfill). Each is marker-guarded and never
    # raises, so boot continues on failure. The SAME set runs from
    # `POST /banks/{name}/activate`, so a bank switched to at runtime is
    # migrated too — see api/services/bank_migrations.py.
    run_bank_migrations(settings.memory_path)

    # The first-boot default bank is scaffolded here, never through ``create_bank``,
    # so it gets the owner page every new bank starts with. The app's first-run gate
    # and empty states read an owner-only graph as empty, so this does not hide the
    # Welcome. Never raises.
    from api.services import owner_identity

    seeded = owner_identity.seed_owner_if_brand_new(settings.memory_path)
    # Owner 2026-10-22: a new install consolidates nightly by default; an existing bank keeps whatever it had (a bank
    # with no schedule file still reads as `manual`). Only a bank this boot just seeded is new.
    if seeded is not None:
        sleep_scheduler.seed_new_bank_schedule(settings.memory_path)
    # Ruling 36 D1, once per install: Auto loses its local rung; a person reading through one keeps it as a choice.
    from api.services import engine_select
    from api.services.connections.registry import get_registry

    # A bank seeded this boot is a new install of this build: it never had a local rung, so it is only recorded.
    asyncio.get_running_loop().create_task(engine_select.retire_auto_local_rung(
        settings, get_registry(settings), new_install=seeded is not None))

    # G136: build or catch up the derived search index in the background, so
    # the first keystroke after launch finds it warm. Never blocks startup,
    # never raises (a cold build takes a few seconds; until it lands, /search
    # serves the frontmatter fallback and says `indexState: building`).
    # G235 (sensitive hold) and ruling 70 (question order) warm in the same staged pass.
    asyncio.get_running_loop().create_task(_staged_warm(settings.memory_path))
    # Ruling 98 (2): Recently Deleted empties by itself 30 days after a deletion (and an emptying a stop cut short
    # carries on), outside Sleep's window.
    from api.services import hard_delete

    asyncio.get_running_loop().create_task(hard_delete.schedule(lambda: get_settings().memory_path,
                                                                         lambda: get_settings().memory_root))

    entities_count = len(list((settings.memory_path / "entities").glob("*.md")))
    episodes_count = len(list((settings.memory_path / "episodes").glob("*.md")))
    logger.info(f"Loaded {entities_count} entities, {episodes_count} unprocessed episodes")

    # Start the in-process scheduler and register the persisted sleep job if
    # the user has enabled one. The scheduler is stashed on app.state so the
    # /sleep/schedule endpoint can re-register when the user updates it.
    scheduler = AsyncIOScheduler()
    scheduler.start()
    cfg = sleep_scheduler.load_schedule(settings.memory_path)
    sleep_scheduler.register_job(scheduler, settings, cfg)
    app.state.scheduler = scheduler
    # G243, Caffeinate: once a minute, and only while the person's switch is on, hold this machine awake for a Sleep
    # that is reading, close or owed. Every hold expires by itself.
    from api.services import keep_awake

    keep_awake.register(scheduler, settings)
    # G283 — a delete the training record had not finished when the backend stopped. Nothing where there is no record.
    from api.services import training_record

    asyncio.get_running_loop().run_in_executor(None, training_record.finish_if_present)
    # G218 — activity traces' retention (30 days for the timeline, 7 for screenshots) holds even while traces are off
    # and nothing syncs: once now, then hourly. Creates nothing when traces were never on; never raises.
    from api.services import trace_store

    asyncio.get_running_loop().run_in_executor(None, trace_store.sweep_if_present)
    # A memory opened from a file and left unanswered is a whole memory in the clear: gone within a day (G279).
    from api.services import memory_file

    asyncio.get_running_loop().run_in_executor(None, memory_file.sweep)
    scheduler.add_job(memory_file.sweep, "interval", hours=1, id="memory-file-sweep", replace_existing=True)
    scheduler.add_job(trace_store.sweep_if_present, "interval", hours=1, id="traces-sweep", replace_existing=True)
    # G76 (2026-12-05): every update brings Cicada's agent skill up to this version, in the agents' folders where
    # Cicada already put it (never a new copy, never one it did not write). Off the event loop; never raises.
    from api.services import agent_skill

    asyncio.get_running_loop().run_in_executor(None, agent_skill.refresh_at_start)
    # Ruling 47 tier 2: the connected official-API sources (Notion) sync on their own, every few hours —
    # behind CICADA_ALLOW_CONNECTOR_FETCH, never while Sleep holds the pages, nothing at all until one is connected.
    from api.services.connectors import tier2

    scheduler.add_job(tier2.scheduled_sync, "interval", hours=tier2.SCHEDULE_HOURS, id="connectors-tier2",
                      replace_existing=True)
    # G245 (track C1): RSS feeds, calendar feeds and the saved-content connectors (Reddit, Pinterest, X) used to be polled
    # only at the end of a Sleep run — never with Sleep on manual. Their own job, every few hours, behind the same
    # gates as before, yielding to a Sleep that is writing (`source_polls`).
    from api.services import source_polls

    scheduler.add_job(source_polls.scheduled_poll, "interval", hours=source_polls.SCHEDULE_HOURS, id="source-polls",
                      replace_existing=True)
    # G251: a followed chat ends when the time the person granted has passed, or once they unticked it elsewhere; hourly.
    from api.services import chat_follow

    scheduler.add_job(chat_follow.scheduled_tend, "interval", hours=1, id="chat-follow-tend", replace_existing=True)
    # Owner 2026-12-01: an agent's open decision closes when its time is up; hourly.
    from api.services import decisions

    scheduler.add_job(decisions.scheduled_tend, "interval", hours=1, id="decisions-tend", replace_existing=True)
    # Sleep page v5: the opt-in continue-after-reset (TODO ruling 15) needs the scheduler, and a
    # paused run that had armed it re-arms after a restart (its sidecar says when).
    from api.services import sleep_autocontinue

    sleep_autocontinue.bind(scheduler)
    sleep_autocontinue.rearm_after_restart(settings.memory_path)
    # A run that stopped to let an update in goes on by itself, on the version that is running now.
    from api.services import sleep_update

    sleep_update.bind(scheduler)
    if sleep_update.at_start(settings):
        asyncio.get_running_loop().run_in_executor(None, sleep_update.hold_awake, settings, settings.memory_path)

    # G135 — the remote connector's own listener (127.0.0.1:8765), started only
    # when the person turned "From anywhere" on. Never raises into boot (R-R21).
    from api.remote import listener as remote_listener

    await remote_listener.start_if_enabled()
    asyncio.get_running_loop().create_task(remote_listener.warn_if_exposed())

    # Ruling 47a: a Telegram session the person connected resumes listening; with none kept, nothing at all happens
    # (no import of the client, no socket). Never raises into boot.
    from api.services import telegram_account

    asyncio.get_running_loop().create_task(telegram_account.ACCOUNT.resume())

    # Speed 2026-10-29: everything start-up made lives as long as the process; freeze it out of the cyclic collector
    # once, so a full collection in a request never walks the app itself (`gc_tuning`).
    # G132 phase 2: a home that shares its memory asks the group, at its start and every minute, whether another device
    # took over while it was away; a home closed by a move it already recorded goes on handing off. Nothing at all
    # while it shares nothing.
    await asyncio.to_thread(home_move.at_start, settings.memory_path)
    # G132 phase 3b: the relay link and the direct listener — nothing at all while this memory is not shared.
    from api.services import sync_net

    await sync_net.on_start(app, settings)

    # B3 (2026-11-25): a session this computer's own hook kept while this backend was away (a restart) is written now, a
    # few seconds after the start and then every minute while one waits — not when another session happens to end. Last,
    # so the bank is scaffolded and migrated before anything is written into it.
    from api.services import local_spool

    local_spool.start()

    # G149, ruling 86 (a): a prompt's note is built in a process of its own, so the backend's other work never eats its
    # 300 ms (`hook_worker`). The hook falls back to this backend's route while it is not there.
    from api.services import hook_worker

    hook_worker.start()

    from api.services import gc_tuning, stack_dump

    # `kill -USR1 <pid>` writes every thread's Python stack to this log, even while the event loop spins (`stack_dump`).
    stack_dump.install()
    # 2026-12-04: a loop that stops answering for 90 s writes its stacks and exits, so launchd starts it again
    # (`loop_watchdog`; the live backend once listened for 47 minutes and answered nothing).
    from api.services import loop_watchdog

    loop_watchdog.start()

    # Speed 2026-12-04: the parsed page headers are kept across a restart (`header_snapshot`).
    from api.services import header_snapshot

    header_snapshot.start_saver()

    gc_tuning.freeze_after_start()

    # Ruling 51g: Cicada's own tailnet node, when the person turned it on (never started unasked).
    from api.services import tailnet_node

    await asyncio.to_thread(tailnet_node.start, settings.port)

    try:
        yield
    finally:
        await hook_worker.stop()
        await asyncio.to_thread(tailnet_node.stop)
        loop_watchdog.stop()
        header_snapshot.stop_saver()
        await asyncio.to_thread(header_snapshot.save_all, force=True)
        await asyncio.to_thread(local_spool.stop)
        home_move.stop_peer_watch()
        replica_guard.thaw()
        await sync_net.on_stop()
        await remote_listener.LISTENER.stop()
        await telegram_account.ACCOUNT.stop()
        scheduler.shutdown(wait=False)
        from api.services import bank_watch

        bank_watch.stop_all()   # the SSE tick's file-change watchers
        # G183: an admitted write still in flight finishes (its workers and its commit) before the process goes.
        from api.services import write_admission

        if not await asyncio.to_thread(write_admission.drain, SHUTDOWN_DRAIN_S):
            logger.warning("shutdown: an admitted write was still running after the drain")


app = FastAPI(
    title="Cicada API",
    version=__version__,
    lifespan=lifespan,
    # G183(d): a write the app made in one bank never lands in another (`bank_binding`).
    dependencies=[Depends(require_token), Depends(bank_binding.require_same_bank)],
)

# This backend is a LOCAL service: the only legitimate browser origins are the
# companion app's WKWebView and local tooling on loopback (any port). A wildcard
# meant any page the user happened to have open could script requests at
# localhost:8000 — and while every route but /healthz and the Telegram webhook
# needs a bearer token, the provider-key, logout and memory-write routes are not
# doors to leave open. Native clients (URLSession, the MCP server, curl) send no
# Origin at all and are unaffected; the bearer scheme is untouched.
LOCAL_ORIGIN_REGEX = r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"

# G177 — every "Sleep holds the pages" refusal carries a stable `code` beside its sentence (`sleep_refusal`).
app.add_exception_handler(sleep_refusal.SleepWriting, sleep_refusal.handler)
app.add_exception_handler(bank_binding.BankMismatch, bank_binding.handler)


@app.exception_handler(RequestValidationError)
async def not_understood(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """What was wrong with a request and where, never what it said. The framework's own answer repeats the input, so a
    question or a note came back in it, and one that is not whole text (half an emoji) broke the answer and put all of
    it in the log (ruling 117's review)."""
    def whole(value):
        return value.encode("utf-8", "replace").decode() if isinstance(value, str) else value

    return JSONResponse(status_code=422, content={"detail": [
        {"type": e.get("type"), "loc": [whole(part) for part in e.get("loc") or ()], "msg": whole(e.get("msg") or "")}
        for e in exc.errors()]})


@app.exception_handler(sealed_keys.KeysLocked)
@app.exception_handler(sealed_keys.CantSeal)
async def keys_sealed(_request: Request, exc: Exception) -> JSONResponse:
    """G281: a key that could not be saved, or a switch that did not happen, in the sentence the store gave."""
    return JSONResponse(status_code=409, content={"code": "keys_sealed", "detail": str(exc)})


@app.exception_handler(private_store.UnknownFormat)
async def memory_format(_request: Request, exc: Exception) -> JSONResponse:
    """G281 slice 1: a memory this Cicada can't read is never read as empty; the sentence the door gave."""
    return JSONResponse(status_code=409, content={"code": private_store.UnknownFormat.code, "detail": str(exc)})


class MemoryRefused:
    """G281 slice 1: a backend that started on a memory it can't read answers every request but ``/healthz`` with
    why, pages too: nothing in that memory is read or written by this version."""

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send) -> None:
        words = getattr(scope["app"].state, "memory_refused", None) if scope["type"] == "http" else None
        if words and scope.get("path") != "/healthz":
            body = {"code": private_store.UnknownFormat.code, "detail": words}
            await JSONResponse(status_code=409, content=body)(scope, receive, send)
            return
        await self.inner(scope, receive, send)


app.add_middleware(MemoryRefused)

# Backend hunt (2026-10-16): a path segment longer than any file name is a 404, and the two routes that took a whole
# body before bounding it refuse one past their ceiling as it arrives (`request_limits`).
from api.services.request_limits import RequestLimits  # noqa: E402

app.add_middleware(RequestLimits)

# G132 phase 1 B: a replica's route table (forward / capture / refuse / local) and a publishing home's `X-Cicada-Seq`
# on its writes; inert otherwise (`replica_forward`).
from api.services.replica_forward import ReplicaRouting  # noqa: E402

app.add_middleware(ReplicaRouting)

# Speed 2026-10-29: count this process's writes, the gate on an ETag reusing the SSE tick's listings (`local_writes`).
from api.services.local_writes import CountWrites  # noqa: E402

app.add_middleware(CountWrites)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=LOCAL_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# 2026-10-16 perf: gzip level 1 for a client on another machine only (a headless server's client); loopback is
# answered exactly as before (`response_compression`).
app.add_middleware(response_compression.RemoteGZipMiddleware)

app.include_router(graph.router, tags=["graph"])
app.include_router(search.router, tags=["search"])
app.include_router(ask.router, tags=["ask"])
app.include_router(inbox.router, tags=["inbox"])
app.include_router(status.router, tags=["status"])
app.include_router(nudges.router, tags=["nudges"])
app.include_router(clarifications.router, tags=["clarifications"])
app.include_router(entities.router, tags=["entities"])
app.include_router(page_joins.router, tags=["entities"])
app.include_router(claims.router, tags=["claims"])
app.include_router(projects.router, tags=["projects"])
app.include_router(backlog.router, tags=["backlog"])
app.include_router(reminders_routes.router, tags=["reminders"])   # G272: the phone app alerts from this list
app.include_router(design.router, tags=["design"])
app.include_router(files.router, tags=["files"])
app.include_router(episodes.router, tags=["episodes"])
app.include_router(contributors.router, tags=["contributors"])
app.include_router(origins.router, tags=["origins"])
app.include_router(sleep.router, tags=["sleep"])
app.include_router(conversations.router, tags=["conversations"])
app.include_router(intake.router, tags=["intake"])
app.include_router(memory_import.router, tags=["memory-import"])
app.include_router(agents.router, tags=["agents"])
app.include_router(agent_methods.router, tags=["agent-methods"])
app.include_router(sources.router, tags=["sources"])
app.include_router(save_keep.router, tags=["sources"])
app.include_router(saved_groups.router, tags=["sources"])
app.include_router(rules.router, tags=["memory"])
app.include_router(state.router, tags=["state"])
app.include_router(banks.router, tags=["banks"])
app.include_router(settings_router.router, tags=["settings"])
app.include_router(local_sources.router, tags=["local-sources"])
app.include_router(chat_sources.router, tags=["chat-sources"])
app.include_router(chat_follow_routes.router, tags=["chat-follow"])
app.include_router(decisions_routes.router, tags=["decisions"])
app.include_router(chats_routes.router, tags=["chats"])
app.include_router(recently_deleted_routes.router, tags=["recently-deleted"])
app.include_router(backup_routes.router, tags=["backup"])
app.include_router(storage_routes.router, tags=["storage"])
app.include_router(traces.router, tags=["traces"])
app.include_router(capture.router, tags=["capture"])
app.include_router(phone_memory.router, tags=["capture"])
app.include_router(books.router, tags=["books"])
app.include_router(connectors.router, tags=["connectors"])
app.include_router(github_repos.router, tags=["github"])
app.include_router(ways_in_router.router, tags=["connectors"])
app.include_router(maintenance.router, tags=["maintenance"])
app.include_router(memory.router, tags=["memory"])
app.include_router(connections.router, tags=["connections"])
app.include_router(sync.router, tags=["sync"])
app.include_router(bring_in_routes.router, tags=["sync"])
app.include_router(memory_file_routes.router, tags=["banks"])
app.include_router(sync_net_routes.router, tags=["sync"])
app.include_router(consumption.router, tags=["consumption"])
app.include_router(reading.router, tags=["reading"])
app.include_router(remote.router, tags=["remote"])
app.include_router(skills.router, tags=["skills"])
app.include_router(videos.router, tags=["videos"])
app.include_router(explore.router, tags=["explore"])
app.include_router(export_requests.router, tags=["export-requests"])
app.include_router(embeddings.router, tags=["embeddings"])
app.include_router(devices.router, tags=["devices"])
app.include_router(door.router, tags=["devices"])   # G279: the sealed door inside HTTPS, for a paired phone
app.include_router(diagnostics.router, tags=["diagnostics"])
app.include_router(tools.router, tags=["tools"])
app.include_router(agent_api.router, tags=["agent-api"])
# G187: the web UI (chat, search, pages) for a machine with no Mac app; static files, open paths (`routers/web_ui`).
app.include_router(web_ui.router, tags=["web-ui"])

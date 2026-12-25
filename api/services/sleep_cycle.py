import asyncio
import contextlib
import dataclasses
import inspect
import math
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from loguru import logger

from api.config import Settings
from api.services import authorship, bank_index, episode_ids, episode_revision, episode_scrub, evidence, git_service, machine_state, markdown_parser
from api.services import corrections_record, grouped_save_read, question_steps, sleep_drain, sleep_reserve, sleep_spend, source_edits
from api.services import claim_reads, facts_owed, private_store, run_finish, save_dates, sleep_update, tail_reads


@dataclass
class SleepState:
    status: str = "idle"
    cycle_id: str | None = None
    started_at: str | None = None
    # Monotonic start time for this cycle, used to compute the ``sleep_run``
    # telemetry event's ``duration_ms`` without being affected by wall-clock
    # adjustments (NTP, DST). Distinct from ``started_at``, which is the
    # human-readable timestamp shown in the Sleep dashboard.
    started_monotonic: float | None = None
    progress: str | None = None
    # Set to a string when the most recent run hit an exception. The benchmark
    # harness reads this to distinguish a real success from a swallowed
    # exception, since ``run`` deliberately catches everything internally so
    # the FastAPI background task doesn't crash the API process.
    error: str | None = None
    # Non-fatal warning surfaced to the Sleep page when the main entity writes
    # + commit succeeded but a post-cycle step (e.g. vector index rebuild) did
    # not. Makes "completed but indexes stale" visible instead of reporting it
    # as a clean success.
    index_warning: str | None = None
    #: What the run's full pass found that its batches had taken as unchanged (`_audit_touched_safely`): 0, or a miss.
    #: ``None`` when the pass had nothing to check.
    touched_differences: int | None = None
    #: The same for the pages its edges and hubs were drawn from (`_audit_edges_safely`).
    edge_differences: int | None = None
    # Structured progress metrics for the Sleep dashboard. ``stage`` is the
    # index of the *completed* stage (0 = not started, 5 = all done). Counters
    # are populated at each stage boundary and ticked live into ``/sleep/status``
    # so the UI can animate a real progress bar instead of a text tooltip.
    stage: int = 0
    total_stages: int = 5
    episodes_total: int = 0
    entities_created: int = 0
    entities_updated: int = 0
    relationships_created: int = 0
    skills_detected: int = 0
    # Resumable queue (robust partial runs): how many episodes this cycle
    # actually consolidated vs. how many failed Stage-1 extraction and were
    # left ``processed: false`` for the next trigger to retry. ``requeued`` > 0
    # means "completed, but re-run Sleep to finish the rest".
    episodes_processed: int = 0
    episodes_requeued: int = 0
    # G60 — open-question re-scoring (Stage 5.56). ``questions_refreshed`` counts
    # items whose options were bumped or escalated; ``organic_resolutions`` counts
    # questions answered by later conversation and closed without the user acting.
    questions_refreshed: int = 0
    organic_resolutions: int = 0
    # Ruling 29: inbox questions Sleep settled this batch (answered in conversation, or assumed).
    inbox_settled: int = 0
    # G104 slice 3 (T3): the latest batch's `revision_cascade.Report.as_dict()` (ids, enums and counts only), for the
    # run record T4 folds; ``None`` when no revision removed words.
    revision_cascade: dict | None = None
    # G104 slice 3 (T4): this batch's Corrections record (`corrections_record.batch_entry`), folded into the drain when
    # the batch commits; ``None`` when no conversation was revised.
    corrections_batch: dict | None = None
    # T6: held prose items dropped before Stage 2 this batch (carried into the cascade report's ``held.prose_dropped``).
    held_prose_dropped: int = 0
    # Cost lever 1: pages this batch merged and left owed their prose (`prose_owed`), for the drain's finishing pass.
    prose_deferred: int = 0
    # G141 PJ-0 (R-CS3): claims Stage 5.56 could neither write nor hold (PJ-0b)
    # because their subject has no page, and how many page-less subjects there
    # were. Counts only — G141's M3 measure, carried into the `sleep_run`
    # ledger row; never on `/sleep/status`.
    claims_page_less: int = 0
    subjects_page_less: int = 0
    # G141 PJ-0b (R-HP12): the hold, per cycle — claims newly held for a
    # pending name, held claims released onto their page, claims the per-name
    # cap refused, and what still waits in the store after the cycle. Counts
    # only, internal, never on `/sleep/status`.
    claims_held: int = 0
    claims_released: int = 0
    claims_hold_capped: int = 0
    claims_waiting: int = 0
    # G245 (ruling 80, Track 2c) — what a save's words were kept to (`saves_bounded`): claims folded into the same fact
    # another author said, older ones closed past a page's twelve, claims a name only saves named was refused past its
    # three, and names met only in saves held with no page (Stage 2's exact-name rule). Counts only, carried into the
    # `sleep_run` ledger row.
    saves_folded: int = 0
    saves_closed: int = 0
    saves_held_capped: int = 0
    saves_names_held: int = 0
    # Decay inbox items (Stage 5): the cycle's cap on NEW "Still tracking X?"
    # questions turned this many entities away (they raise again next cycle),
    # and this many open ones were refreshed instead of duplicated. Counts
    # only, internal, carried into the `sleep_run` ledger row.
    decay_nudges_deferred: int = 0
    decay_nudges_refreshed: int = 0
    # G74(a) — which engine this cycle actually ran on ("claude-cli" |
    # "codex-cli" | "ollama" | "litellm"), and one sentence about its state. The Sleep page
    # showed "check model id / API credits" on a Max plan that has no credits
    # to check; these two make the real answer visible.
    last_engine: str | None = None
    engine_detail: str | None = None
    # Fix round 1, M3: internal-only (never exposed via SleepStatusResponse) —
    # did this cycle reach Stage 5's first real disk write (entity/inbox
    # pages)? Idle cycles, a pre-flight probe abort, and a Stage-1-total-
    # failure abort never write anything, so the tail's connector poll must
    # stay unconditional for them exactly as it always was — only a cycle
    # that started writing and then never reached `_finalize`'s commit is a
    # genuine risk the `_tree_is_clean` check needs to guard.
    write_started: bool = False
    # Sleep control (cancel + episode cap). ``cancel_requested`` is the INPUT
    # flag ``request_cancel()`` sets and every safe-point check in
    # `_run_stages` reads; ``cancelled`` is the OUTPUT flag set true only
    # when a cycle actually stopped early because of it (never when a cancel
    # arrived too late — after Stage 5 started writing — in which case the
    # cycle finishes and commits normally; see ``_cycle_cancelled`` and the
    # end-of-cycle handling in `_run_stages`). Both reset at the top of
    # every `run()`, exactly like every other per-cycle counter here.
    cancel_requested: bool = False
    cancelled: bool = False
    # Devin PR #27 round 1, finding 3: the monotonic timestamp `cancelled`
    # was set `True` at (by `_cycle_cancelled()`). `cancelled` alone used to
    # stay `True` forever once set — nothing ever cleared it, so every
    # `GET /sleep/status` kept reporting it indefinitely and the Sleep
    # page's cancelled banner never went away. Paired with this timestamp,
    # `cancelled_is_visible()` computes a bounded-time-windowed answer
    # instead — see that function's docstring for why a true read-and-clear
    # would race across concurrent readers instead.
    cancelled_at_monotonic: float | None = None
    # Phone parity (6 Dec): when the last cycle ended (any way), monotonic. The phone's room reads "just finished"
    # from it (`sleep_mood.derive`), as the Mac stamps its own running -> idle edge.
    finished_monotonic: float | None = None
    # Settings-driven episode cap for this cycle (`Settings.
    # sleep_max_episodes_per_cycle`) and the FULL unprocessed count found
    # before capping — see `SleepStatusResponse` for the field contract.
    episode_cap: int = 0
    episodes_queued: int = 0
    # Sleep debt (G106 amendment) — LIVE Stage-1 progress. Ticks up by one
    # every time `entity_extractor.extract`'s fan-out finishes an episode
    # (success, failure, empty-content fast path, or cancelled-skip all
    # count — mirrors its own tqdm bar). This is the ONLY stage with a
    # natural per-episode unit of work, so "Progress %" is deliberately
    # scoped to it — see `progress_pct()` below — rather than inventing a
    # blended cross-stage metric stages 2-5 have no honest way to report.
    stage1_progress: int = 0
    # G125 (the study desk) — the same per-episode unit as `stage1_progress`,
    # split by source so the Sleep page's study list can count each source
    # down while Stage 1 reads (R3). `queue_by_origin` is this cycle's
    # SELECTED episodes (after the cap slice) grouped by `origin`;
    # `read_by_origin` ticks per finished episode. Both reset with every
    # other per-cycle counter at the top of `run()`.
    queue_by_origin: dict[str, int] = field(default_factory=dict)
    read_by_origin: dict[str, int] = field(default_factory=dict)
    # "Consolidate reads everything" (owner, 2026-09-29) — see `sleep_drain`.
    # A person-started run drains the queue that was waiting when it started, in
    # batches of `episode_cap`; every field above except the origin dicts,
    # `episodes_queued` and `episode_cap` is then BATCH-LOCAL (each batch's own
    # `sleep_run` ledger row carries its own numbers) and the status route adds
    # the finished batches back in (`sleep_drain.merged`). `batch_total` is the
    # running batch's own episode count — Stage 1's denominator; `drain` is the
    # run's state (None for a plain cycle); `drain_run` is true for the whole of
    # a person-started run, reservation to idle, tail included, so the routes
    # that must not move the bank mid-run can ask one question.
    batch_total: int = 0
    batch_started_monotonic: float | None = None
    drain: "sleep_drain.DrainState | None" = None
    drain_run: bool = False
    # A drain's write window (`is_writing`): true from a batch's Stage 2 (which
    # loads the pages Stage 5 rewrites) through its commit, and through the run's
    # start and tail. False while a batch is only reading episodes and calling the
    # engine, and between batches — the app's and an agent's writes are safe then.
    writing: bool = False
    # Only the engine-free tail is running (the schedule's upkeep while a run is paused):
    # the paused record stays on the wire, and no episode is read.
    tail_only: bool = False


_state = SleepState()
_lock = asyncio.Lock()

# Default episode cap when `settings` doesn't carry
# `sleep_max_episodes_per_cycle` (e.g. a `SimpleNamespace` stand-in in an
# older test). Review fix (L5): reflected off `Settings`'s own field default
# rather than a THIRD hardcoded `25` (the other two: `Settings.
# sleep_max_episodes_per_cycle` itself in api/config.py, and `sleep_debt.
# DEFAULT_VOLUME_REFERENCE`, the same fallback for the same reason) — one
# literal, defined once, so changing the real cap can never silently desync
# a fallback used elsewhere from it. See api/config.py for the rationale.
DEFAULT_EPISODE_CAP: int = Settings.model_fields["sleep_max_episodes_per_cycle"].default


def configured_batch_size(settings) -> int:
    """The batch size a cycle would use — what a scheduled run reads and a drain's batch holds."""
    return max(1, int(getattr(settings, "sleep_max_episodes_per_cycle", DEFAULT_EPISODE_CAP) or DEFAULT_EPISODE_CAP))

# Devin PR #27 round 1, finding 3: how long `cancelled` reads `True` after a
# cycle stops because of one, before `cancelled_is_visible()` starts
# reporting it as cleared. Generous — long enough that walking away from the
# app for a few minutes and coming back still shows the confirmation — but
# bounded, so it can never stick around indefinitely the way the un-cleared
# flag used to.
CANCELLED_DISPLAY_WINDOW_SECONDS = 300.0


def new_cycle_id(now: datetime | None = None) -> str:
    """The one way a Sleep run's id is minted (``sleep_YYYY-MM-DD_HHMMSS``, local time): the trigger route, the
    scheduler, catch-up and auto-continue all start runs, and the Sleep page, run records and trailers read this
    shape. ``test_one_owner_lint`` keeps a second spelling out."""
    return f"sleep_{(now or datetime.now()).strftime('%Y-%m-%d_%H%M%S')}"


def get_sleep_state() -> SleepState:
    return _state


def cancelled_is_visible(state: SleepState | None = None, *, now: float | None = None) -> bool:
    """Whether ``cancelled`` should currently read ``True`` to a caller.

    Devin PR #27 round 1, finding 3: ``SleepState.cancelled`` is set once by
    ``_cycle_cancelled()`` and was documented as "true on the FIRST status
    read after a cycle actually stopped early" — but nothing ever cleared
    it, so every ``GET /sleep/status`` kept reporting ``True`` indefinitely
    once a single cycle had ever been cancelled, and the Sleep page's
    cancelled banner never went away.

    A true read-and-clear was rejected: it would race across every
    concurrent reader of the SAME ``_state`` (this endpoint polled from
    more than one client, a future SSE exposure, …) — whichever read lands
    first "uses up" the one display and every other reader never sees it at
    all. This instead computes a bounded TIME window fresh on every call
    from the same stored timestamp (``cancelled_at_monotonic``): every
    reader agrees on the same answer, there is no mutation-on-read and
    therefore no race, and the flag still genuinely clears rather than
    sticking forever — see ``CANCELLED_DISPLAY_WINDOW_SECONDS``.
    """
    s = state or _state
    if not s.cancelled or s.cancelled_at_monotonic is None:
        return False
    elapsed = (now if now is not None else time.monotonic()) - s.cancelled_at_monotonic
    return elapsed < CANCELLED_DISPLAY_WINDOW_SECONDS


def progress_pct(state: SleepState | None = None) -> int | None:
    """Live "episodes processed / episodes in this cycle" — G106 amendment's
    literal Progress % definition, scoped to Stage 1 (the only stage with a
    natural per-episode unit; see `SleepState.stage1_progress`).

    ``None`` — not 0, not a stale leftover — whenever there is no honest
    live number to show: idle, or Stage 1 has already finished (``stage``
    already advanced past 0) and stages 2-5 don't have a per-episode count
    to report. The Sleep page falls back to the coarse ``stage``/``progress``
    text in that gap rather than a placeholder.
    """
    s = state or _state
    # A drain's batch is Stage 1's unit: 3 of this batch's 25, not 3 of 287.
    denominator = s.batch_total if (s.drain is not None and s.batch_total) else s.episodes_total
    if s.status != "running" or s.stage != 0 or denominator <= 0:
        return None
    return round(100 * min(1.0, s.stage1_progress / denominator))


def request_cancel() -> tuple[bool, str | None]:
    """Cooperative-cancel whatever cycle is currently running, if any.

    Idempotent: calling this while a cancel is already pending, or while
    nothing is running, is always safe and returns the same shape — it never
    raises and never wedges ``_state.status``. The flag is only ever read at
    the SAFE POINTS `_run_stages` checks (between stages, plus the internal
    checks inside Stage 1's fan-out and Stage 2's per-name judging loop) —
    never mid-write, mid-commit, or between a file write and its commit — so
    a requested cancel takes effect either "nothing has been written to disk
    yet" (the common case: abort clean, queue untouched) or, once Stage 5 has
    started writing, not at all for THIS cycle — it finishes its own commit
    first, exactly like an uninterrupted run, so the bank is never left dirty.

    Returns ``(was_running, cycle_id)``. ``was_running`` is False when there
    was nothing to cancel — mirrors ``/sleep/trigger``'s own "already_running"
    200-body convention (no 404/409) rather than treating "nothing running"
    as an error.
    """
    if _state.status != "running":
        return False, None
    _state.cancel_requested = True
    return True, _state.cycle_id


def reserve_cycle(cycle_id: str, *, drain: bool = False) -> None:
    """Synchronously claim `_state` for `cycle_id` — called by ``POST
    /sleep/trigger`` BEFORE it schedules ``run`` as a FastAPI background
    task (Devin PR #27 round 1, finding 2).

    A ``BackgroundTasks`` task only starts running after the HTTP response
    is sent — there is a real window, between "the trigger response left
    the process" and "``run()`` actually begins executing", during which
    ``_state.status`` was still ``"idle"``. A ``POST /sleep/cancel`` landing
    in that window used to see nothing running and report ``"not_running"``,
    silently losing a cancel the user believed they'd just sent — the user
    presses Run, immediately thinks better of it, and the long cycle
    proceeds unstoppably anyway.

    Reserving the slot here closes that window: from the instant this
    returns, ``_state.status == "running"`` and ``request_cancel()`` works
    correctly even though ``run()`` itself hasn't started a single line of
    work yet. ``run()`` detects its own reservation (matching ``cycle_id``
    + ``status == "running"``) and PRESERVES whatever ``cancel_requested``
    this window accepted, instead of wiping it the way every other
    per-cycle field gets a fresh reset — see ``run``'s own comment.
    """
    _state.status = "running"
    _state.cycle_id = cycle_id
    _state.cancel_requested = False
    _state.cancelled = False
    _state.cancelled_at_monotonic = None
    _state.drain = None
    _state.drain_run = drain
    _state.tail_only = False
    _state.writing = True   # until `_drain` is reading episodes (a plain cycle ignores it)


def is_writing() -> bool:
    """Is Sleep holding the bank's pages right now? The one predicate every
    "Sleep is running" refusal shares (G177), and what ``GET /sleep/status``
    reports as ``writing`` for the MCP probe.

    A plain or scheduled cycle holds the bank for its whole run, exactly as
    before. A person-started drain runs for hours on a first import, but only a
    batch's Stage 2 through its commit (plus the run's start and its tail) reads
    pages it will rewrite or commits with ``git add -A`` — Stage 1's engine calls
    and the gaps between batches touch no page, so the app's writes and an
    agent's claim commit alone under their own author there, never swept into a
    batch commit under the Sleep model's."""
    return writing_of(get_sleep_state())   # through the accessor: the route guards' tests substitute it


def writing_of(state) -> bool:
    """``is_writing`` for a state already in hand — the sync version and the SSE tick read the one they were given,
    so ``/status``, the `sleep` component and the event never disagree with the refusals (G177)."""
    return state.status == "running" and (not getattr(state, "drain_run", False) or getattr(state, "writing", False))


#: Why a run stopped before reading a page: a writer admitted before the window still held the bank (G183).
WINDOW_BUSY = ("A write was still in progress, so Sleep paused before reading your pages. What was filed stays "
               "filed; continue when you like.")


def _note_scheduled_refusal(memory_path, catch_up_for: str | None) -> str | None:
    """A scheduled run the window refused before it read anything: record it where the probe retries it and the status
    says it as a calm notice (`sleep_catch_up`, 2026-11-25/26), and return its full sentence for the run's progress
    line — never for ``error``: nothing was read or used. ``None`` when the bank's schedule has no due times to retry
    on (``after_import`` probes again by itself; ``manual`` has no scheduled run) — the plain refusal stands. Never
    raises."""
    try:
        from api.services import sleep_catch_up, sleep_scheduler

        if sleep_catch_up.fingerprint(sleep_scheduler.load_schedule(Path(memory_path))) is None:
            return None
        sleep_catch_up.note_refused(memory_path, catch_up_for or sleep_catch_up._iso(sleep_catch_up._now()))
        return sleep_catch_up.refusal_notice(memory_path)
    except Exception as e:  # noqa: BLE001 - never a reason for a run to fail
        logger.debug(f"scheduled refusal not recorded: {type(e).__name__}")
        return None


#: Seconds beyond ``write_admission.WAIT_MAX_S`` that Sleep waits for the wait itself to START and report: it runs in
#: the event loop's default thread pool, where a pool kept busy by other work queues it (2026-11-25).
WINDOW_START_SLACK_S = 30.0


async def _open_window(memory_path) -> bool:
    """Open the write window (G183): the flag first, then wait — off the event loop — until no writer still holds
    the bank's admission (``write_admission``). A writer that saw the window shut took its hold before the flag was
    set, so it finishes its write and its own commit before Sleep reads a page; every later one sees the flag and
    refuses. Never called holding the page or git lock (admission comes first in the order). Closing needs nothing.

    False when the wait timed out or could not be confirmed: the window did NOT open, and the caller reads and
    writes nothing — it pauses (fix round 1). The flag stays set until the caller's exit path clears it."""
    from api.services import write_admission

    _state.writing = True
    try:
        # ``wait_for_writers`` bounds its own wait (``WAIT_MAX_S``) but only from the moment its thread runs; a default
        # pool kept busy queues it for as long as the pool is busy, and this coroutine — a scheduled run's probe — with
        # it. A wall-clock bound over the whole: a wait that has not answered by then is a refusal, exactly as a
        # timed-out one (its thread, if it ever starts, finds the answer unused and lets go at once).
        return bool(await asyncio.wait_for(
            asyncio.to_thread(write_admission.wait_for_writers, memory_path),
            timeout=write_admission.WAIT_MAX_S + WINDOW_START_SLACK_S))
    except asyncio.TimeoutError:
        logger.warning("Sleep's wait for writers did not answer in time (the thread pool was busy); the window stays shut")
        return False


def _cancel_requested() -> bool:
    """Cooperative-cancel predicate threaded into `entity_extractor.extract`
    and `entity_resolver.resolve` as `cancel_check` — kept as a bare module
    function (not a bound method / closure over `_state`) so those modules
    never need to import `sleep_cycle` back."""
    return _state.cancel_requested


def _cycle_cancelled() -> "_StageOutcome":
    """The cancel abort point: reached with `_state.write_started` still
    False (a stage boundary in Stages 1-4, or an early exit from Stage 1's
    fan-out / Stage 2's per-name loop) — so NOTHING has been written to disk
    this cycle. Nothing to commit, nothing to clean up: the queue is
    untouched (no episode is marked processed until Stage 5), so this costs
    the user only the time already spent on the in-memory Stage 1-4 work
    discarded here. The next trigger resumes the exact same queue.
    """
    _state.cancelled = True
    _state.cancelled_at_monotonic = time.monotonic()
    _state.cancel_requested = False
    _state.progress = (
        f"Cancelled: stopped cleanly before any writes; "
        f"{_state.episodes_queued} episode(s) remain queued for the next cycle"
    )
    logger.info(
        f"Sleep cycle {_state.cycle_id} cancelled before Stage 5, "
        f"nothing written, queue untouched"
    )
    return _StageOutcome()


async def _commit_graph_safely(memory_path: Path) -> None:
    """Keep git's commit-graph (with changed-path filters) current after the run's last commit, so the History tab
    and every per-page history read skip the commits that never touched their page (`git_service.
    write_commit_graph_sync`). A git-internal derived file, written under the bank's git lock — never a commit, never
    a page. On every exit path; never raises (git simply reads without it)."""
    import time

    try:
        started = time.perf_counter()
        wrote = await asyncio.to_thread(git_service.write_commit_graph_sync, memory_path)
        if wrote:
            logger.info(f"Commit graph refreshed in {(time.perf_counter() - started) * 1000:.0f} ms")
    except Exception as exc:  # noqa: BLE001 — a derived index never fails a run
        logger.warning(f"Commit graph not refreshed: {type(exc).__name__}")


async def _warm_logos_safely(memory_path: Path) -> None:
    """G59: warm the logo cache for the busiest company/tool pages so the
    common marks are on disk before the user opens the graph. Bounded,
    keyless, and never fatal — a CDN outage (or a cycle with zero new
    episodes) must not fail a cycle. Called both on the zero-unprocessed-
    episodes early return and at the tail of a full run, so logos still warm
    on an otherwise-empty cycle.
    """
    try:
        from api.services.logo_service import warm_logos

        warmed = await warm_logos(memory_path, limit=50)
        if warmed:
            logger.info(f"Warmed {warmed} entity logo(s)")
    except Exception as e:
        logger.warning(f"Logo warm-up failed: {type(e).__name__}: {e}")


async def _warm_previews_safely(memory_path: Path) -> None:
    """G260 S1: a bounded share of the saves' own pictures, fetched before any card asks (``media_preview
    .warm_previews``: both gates, the preview rail, newest first, never the covers host). Never fatal."""
    try:
        from api.services.media_preview import warm_previews

        counts = await warm_previews(memory_path)
        if counts["asked"]:
            logger.info(f"Preview warm-up: {counts['stored']} stored, {counts['missed']} missed")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Preview warm-up failed: {type(e).__name__}")


async def _poll_connectors_safely(memory_path: Path) -> None:
    """G71 §2 (+ Task 14): pull new Pinterest pins, Reddit saves, and X
    bookmarks on the nightly cycle.

    Same contract as ``_warm_logos_safely``: bounded, credential-gated,
    never fatal — an expired token or a rate limit must not fail a Sleep
    cycle. This IS the "unattended background call" ``CICADA_ALLOW_CONNECTOR_FETCH``
    exists to gate (opt-OUT, on by default — final-review H2); a poll the gate
    skips is recorded through ``sync_state.record_skip``, distinctly from a
    real failure (``sync_state.record_error``), and surfaces on the Capture
    page either way.

    Called from ``_run_engine_independent_tail`` (``run``'s ``finally``, on
    EVERY exit path) — final-review H1: specifically AFTER ``_finalize`` has
    already committed the cycle's own entity/inbox writes, so a connector
    that ingests reaches ``media_ingestor.ingest_batch`` -> ``_commit_media``
    -> a ``git add -A`` commit that finds a CLEAN tree and sweeps only the
    files it just wrote, instead of also absorbing the Sleep cycle's
    still-uncommitted work into a commit with no session provenance.

    Runs UNCONDITIONALLY on every path that never wrote anything to disk —
    idle, a pre-flight probe abort, a total Stage-1 failure, or an exception
    in Stages 1-4 — exactly as the old idle-only early return always did, so
    anything pulled tonight is consolidated by tomorrow's cycle regardless
    (the same "it joins the graph after the next Sleep cycle" contract every
    other capture path already states). The caller only withholds this call
    (via ``_tree_is_clean``) for the one genuine risk window: Stage 5 started
    writing entity/inbox pages and the cycle never reached ``_finalize``'s
    commit (fix round 1, M3 — this must NOT be the default gate, or a
    completely unrelated dirty file in the bank, e.g. a direct Obsidian
    edit, silently stops connectors from polling on every idle night).
    """
    try:
        from api.services import source_polls
        from api.services.connectors import ADAPTERS
    except Exception as e:
        logger.warning(f"connector poll unavailable: {type(e).__name__}: {e}")
        return
    if source_polls.polled_lately(memory_path, source_polls.CONNECTORS):
        logger.info("connector poll skipped: the backend's own poll job ran lately")   # G245
        return

    for adapter in ADAPTERS.values():
        if getattr(adapter, "TIER", 1) == 2:
            continue    # ruling 47 tier 2 runs on its own schedule and yields to Sleep; never inside a Sleep run
        try:
            if not source_polls.poll_floor_open(memory_path, adapter):
                continue    # a billed API (X) is not polled twice inside its floor, by the job and the tail alike
            result = await adapter.sync(memory_path)
            if result.get("status") == "ok" and result.get("new"):
                logger.info(f"{adapter.LABEL}: pulled {result['new']} new saved item(s)")
        except Exception as e:
            logger.warning(
                f"{adapter.LABEL} poll failed: {type(e).__name__}: {e}"
            )


async def _poll_feeds_and_calendars_safely(memory_path: Path) -> None:
    """G114 R5: refresh the subscribed RSS feeds and ICS calendars on the
    nightly cycle.

    Before this slot existed, ``feed_registry.poll_feeds`` and
    ``calendar_registry.poll_calendars`` were only ever reached through the
    two user-initiated routes (``POST /sources/poll-feeds`` /
    ``POST /sources/poll-calendars``) — an installed backend's subscriptions
    never refreshed unless someone pressed the button, which makes a
    "subscription" a lie by construction.

    Same contract as ``_poll_connectors_safely``: bounded, never fatal — a
    dead feed host must not fail a Sleep cycle — and each registry runs in
    its own ``try/except`` so a raising feed poll never stops the calendar
    poll (or vice versa). With zero subscriptions in a registry the slot
    logs nothing at all, so a bank with no feeds sees no noise.

    Network gate: the EXISTING opt-in ``CICADA_ALLOW_FEED_FETCH=1`` — the
    registries consult it themselves and answer ``skipped_no_network`` when
    it is closed. Opt-IN, unlike the connectors' opt-OUT
    ``CICADA_ALLOW_CONNECTOR_FETCH``: its semantics are deliberately left
    unchanged (the test suite never sets it, so the gate stays closed there;
    ``install.sh``'s LaunchAgent plist sets it, so an installed backend's
    nightly refresh actually happens). A gate-closed poll is logged as a skip
    rather than silently reported as "0 new", so the log never pretends a
    subscription was refreshed when nothing was fetched.

    MUST run in the same guarded branch as ``_poll_connectors_safely`` and
    never on a tree with uncommitted Sleep writes: both registries commit
    their ingest through ``_commit_poll`` -> ``git_service.commit_changes``,
    which is ``git add -A`` — the exact sweep final-review H1 exists to keep
    away from a half-written cycle.
    """
    try:
        from api.services import calendar_registry, feed_registry, source_polls
    except Exception as e:
        logger.warning(f"feed/calendar poll unavailable: {type(e).__name__}: {e}")
        return

    slots = (
        ("Feed", "feed", "item", feed_registry.list_feeds, feed_registry.poll_feeds, source_polls.FEEDS),
        (
            "Calendar", "calendar", "event",
            calendar_registry.list_calendars, calendar_registry.poll_calendars, source_polls.CALENDARS,
        ),
    )
    for label, noun, unit, list_fn, poll_fn, kind in slots:
        try:
            if not list_fn(memory_path):
                continue
            if source_polls.polled_lately(memory_path, kind):
                logger.info(f"{label} poll skipped: the backend's own poll job ran lately")   # G245
                continue
            result = await poll_fn(memory_path)
            if result.get("skipped_no_network"):
                logger.info(f'{label} poll skipped: CICADA_ALLOW_FEED_FETCH is not "1"')
                continue
            logger.info(
                f"{label} poll: {result.get('new', 0)} new {unit}(s) "
                f"from {result.get('polled', 0)} {noun}(s)"
            )
        except Exception as e:
            logger.warning(f"{label} poll failed: {type(e).__name__}: {e}")


def _link_summarizer():
    """Stage 5.57's page summarizer, or ``None`` when Sleep may not read pages.

    G61 phase 2 S0 (spec §2, plan R-AC18): the in-cycle pass read a web page on
    every cycle with no gate at all, while its tail twin
    (``_backfill_links_safely``) has been behind ``CICADA_ALLOW_CONNECTOR_FETCH``
    since G102. Same gate, same reason — a fetch Cicada starts on its own — and
    regardless of ``user_triggered``, exactly like the tail; the person's way to
    read pages on demand is ``POST /maintenance/enrich-links``, never gated.
    With ``None`` the pass still runs its zero-network §2a reuse; a thin page is
    stamped ``no_description`` as in any hermetic run, which retires nothing:
    ``scan_backfill`` never reads ``enrichment_attempted``.
    """
    from api.services.connectors.base import lookups_allowed
    from api.services.link_enrichment import default_summarize

    if lookups_allowed():
        return default_summarize
    logger.info("Stage 5.57: page read skipped, CICADA_ALLOW_CONNECTOR_FETCH is off (reuse still runs)")
    return None


async def _backfill_links_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """G102 cheap slice: describe + relate ``link_enrich_backfill_per_cycle``
    saved links a night, oldest-imported first, until the bank is drained.

    Lives on the engine-independent tail — idle nights included — because
    the in-cycle Stage 5.57 pass (``enrich_media_links``, above in
    ``_run_stages``) only runs after Stage 5 on a night with episodes and
    takes the 20 MOST RECENT pages, which is why a bulk-imported bank had
    hundreds of media pages and zero ``describes`` claims (2026-09-02).
    Same contract as its neighbours: bounded, never fatal; and it MUST sit in
    the clean-tree-guarded branch — its own commit is scoped
    (``commit_paths``), but its writes on a half-written cycle would still be
    swept by the next ``_finalize``'s ``git add -A`` under that cycle's model.

    Engine (R10 + TODO.md ruling 4): the scan runs first; when it finds only
    zero-LLM work (§2a reuse, junk) nothing is resolved and the run is
    authored ``cicada`` (fix round 1, M1: an idle cycle must not touch the
    connections registry for nothing). Only with a fetch or recon candidate
    is ``engine_select.resolve_settings`` consulted, with ``user_triggered``
    passed through: a scheduled cycle reaches a plan (a cache-first sign-in
    check, never a model call) only through the person's "Scheduled runs may
    use my plan" switch — on unless they turned it off (ruling 4c) — and
    otherwise gets the key they chose, the local model, or no engine, never a
    metered key by itself (ruling 31). ``CICADA_ALLOW_CONNECTOR_FETCH`` gates ONLY this unattended
    step's default fetch (opt-out, the connector contract — G71 final review
    H2); reuse and recon are never gated; the maintenance endpoint is never
    gated at all.
    """
    try:
        from api.services import agent_engine, engine_select, link_enrichment
        from api.services.connectors.base import lookups_allowed
        from api.services.link_recon import scan_recon

        if not bool(getattr(settings, "link_enrich_enabled", True)):
            return
        per_cycle = int(getattr(settings, "link_enrich_backfill_per_cycle", 20) or 0)
        if per_cycle <= 0:
            return
        # Both read every saved page (9,700 on the owner's memory): off the event loop.
        scan = await asyncio.to_thread(link_enrichment.scan_backfill, memory_path, settings)
        recon_cards = await asyncio.to_thread(scan_recon, memory_path, settings)
        reason = getattr(scan, "reason", [])   # described pages the person has since given a reason for
        if not (scan.junk or scan.reuse or scan.fetch or reason or recon_cards):
            # Nothing owed: no write, no commit, and — deliberately — no
            # progress marker. `conftest.py` isolates the fetch/telemetry
            # gates but NOT `CICADA_HOME`, and several existing tail tests
            # run this step with a stand-in Settings that predates
            # `link_enrich_enabled`; on their empty tmp banks this return is
            # what keeps a `$CICADA_HOME/link_enrich/<bank>.json` from being
            # written into the developer's real ~/.cicada.
            return
        needs_llm = bool(scan.fetch) or bool(reason) or bool(recon_cards)
        resolved, engine = settings, None
        if needs_llm:
            resolved, why = await engine_select.resolve_settings(settings, user_triggered=user_triggered)
            engine = engine_select.engine_label(resolved)
            logger.info(f"Link backfill engine: {engine} ({why})")
        # `lookups_allowed()` reads CICADA_ALLOW_CONNECTOR_FETCH as the connector poll
        # does, and the person's Lookups switch: this is the unattended transport both exist for.
        fetch_ok = needs_llm and lookups_allowed()
        if needs_llm and not fetch_ok:
            logger.info(
                "Link backfill: page fetch skipped, CICADA_ALLOW_CONNECTOR_FETCH is off "
                "(reuse + recon still run)"
            )
        # Final review H1: the tail runs after the cycle's own `sleep:<id>`
        # scope has closed, so without this it would share the never-reset
        # ``_unscoped`` bucket with Ask — one throttle there would block every
        # later backfill until a restart. Its own scope purges on exit. On a drain
        # its calls are the run's, like the web check's: counted, and held to the limit.
        drain, batch_id = _state.drain, f"{_state.cycle_id}-links"
        in_drain = drain is not None and bool(_state.cycle_id)
        scope = f"sleep:{batch_id}" if in_drain else f"links:{uuid.uuid4().hex}"
        if in_drain:
            sleep_drain.register_batch(batch_id, drain)
        try:
            with agent_engine.use_scope(scope):
                report = await link_enrichment.backfill(
                    memory_path, resolved, limit=per_cycle,
                    summarize_fn=link_enrichment._summarize_excerpt if fetch_ok else None,
                    fetch_fn=link_enrichment.default_fetch if fetch_ok else None,
                    engine=engine,
                )
        finally:
            if in_drain:
                sleep_drain.unregister_batch(batch_id)
        if report.selected or report.related or report.skipped:
            logger.info(
                f"Link backfill: {report.reused} reused, {report.summarized} summarized, "
                f"{report.related} related, {report.failed} failed, {report.remaining} remaining"
            )
    except Exception as e:
        logger.warning(f"Link backfill failed: {type(e).__name__}: {e}")


async def _resolve_papers_safely(memory_path: Path) -> None:
    """G133: finish the paper parses a running cycle deferred (R-LS17), then fetch
    paper details from the arXiv and Crossref APIs (R-LS18).

    Same contract as its neighbours: bounded (``TAIL_ARXIV_IDS`` /
    ``TAIL_CROSSREF_DOIS`` per cycle), never fatal, and in the clean-tree-guarded
    branch — both halves write entity pages, and on a half-written cycle those
    would ride the next ``git add -A``. The deterministic half runs regardless of
    the network gate; the fetch is the "unattended background call"
    ``CICADA_ALLOW_CONNECTOR_FETCH`` exists to gate, and a gated skip is recorded
    (``record_skip``) so it never reads as "nothing to fetch". No LLM, so no
    engine is resolved (TODO.md ruling 4 is untouched)."""
    try:
        from api.services import folder_source, paper_metadata, papers, sync_state
        from api.services.connectors.base import lookups_allowed

        deferred = await asyncio.to_thread(papers.reconcile_pending, memory_path)
        if deferred["folders"]:
            await folder_source.commit_paths_for(memory_path, deferred["paths"], subject="Folder papers",
                                                 trigger="folder/papers", author="cicada",
                                                 channel="papers")
        if not await asyncio.to_thread(paper_metadata.has_pending, memory_path):
            return
        if not lookups_allowed():
            sync_state.record_skip(memory_path, "papers", "network fetch disabled")
            logger.info("Paper details skipped: CICADA_ALLOW_CONNECTOR_FETCH is off")
            return
        report = await paper_metadata.run_locked(
            memory_path, max_arxiv=paper_metadata.TAIL_ARXIV_IDS, max_crossref=paper_metadata.TAIL_CROSSREF_DOIS)
        if report:
            logger.info(f"Paper details: {report['resolved']} resolved, {report['failed']} not found, "
                        f"{report['remaining']} remaining")
    except Exception as e:
        logger.warning(f"Paper details failed: {type(e).__name__}: {e}")


async def _resolve_books_safely(memory_path: Path, settings: Settings | None = None, *,
                                user_triggered: bool = False) -> None:
    """G233/G39: the book episodes a door staged while this cycle held the pages, and the scans whose ISBN waited for
    its lookup, made pages. The lookup (Open Library, then Google Books) is the unattended background call
    ``CICADA_ALLOW_CONNECTOR_FETCH`` gates (``book_jobs.lookup_waiting`` records a gated skip); the apply is
    deterministic and runs regardless — a book from Apple Books or Goodreads needs no lookup. Bounded
    (``book_lookup.RUN_MAX`` numbers, ``books.MAX_APPLY`` episodes), never fatal, in the clean-tree-guarded branch for
    the paper step's reason, committing only its own paths under ``cicada``. No LLM but ``book_why``'s one short read a
    described book, on the engine the person's choice resolves to (``user_triggered`` decides whether a plan may run)."""
    try:
        from api.services import book_jobs, books, folder_source

        # Ruling 61: every tail, with or without a new episode: a status a conversation said may have its page by now
        # (a merge, an alias), a cover the app posted during the window waits for its stamp.
        await book_jobs.lookup_waiting(memory_path)
        report = await asyncio.to_thread(books.apply_pending, memory_path)
        # Ruling 71 (a): one bounded read of each described book's public description (`book_why`), after the apply.
        if settings is not None:
            from api.services import book_why
            report["cicada_paths"] = list(report["cicada_paths"]) + await book_why.run(
                memory_path, settings, today=date.today().isoformat(), user_triggered=user_triggered)
        if report["paths"] or report["cicada_paths"]:
            await folder_source.commit_paths_for(memory_path, report["paths"] + report["cicada_paths"],
                                                 subject="Books", trigger="books/apply",
                                                 author="cicada", channel=book_jobs.CHANNEL)
        if report["applied"] or report["waiting"]:
            logger.info(f"Books: {report['applied']} applied, {report['pages_created']} new pages, "
                        f"{report['waiting']} waiting for a lookup")
    except Exception as e:
        logger.warning(f"Books failed: {type(e).__name__}")


async def _replay_wispr_todos_safely(memory_path: Path) -> None:
    """G134: write the Wispr Flow to-do claims a sync deferred because this cycle
    was running (L final review, finding 5 — the owner's page is Stage 5's to
    rewrite). Deterministic, no LLM; its commit is scoped to what it wrote, in
    the clean-tree-guarded branch for the same reason as the paper step. The
    claims are Wispr Flow's, not the cycle model's, so the author is
    ``cicada``. Never fatal."""
    try:
        from api.services import folder_source, wispr_flow

        report = await asyncio.to_thread(wispr_flow.replay_pending_todos, memory_path)
        if report["paths"]:
            await folder_source.commit_paths_for(memory_path, report["paths"], subject="Wispr Flow to-dos",
                                                 trigger="wispr-flow/todos", author="cicada",
                                                 channel=wispr_flow.CHANNEL_ID)
    except Exception as e:
        logger.warning(f"Wispr Flow to-dos failed: {type(e).__name__}: {e}")


async def _refresh_questions_safely(memory_path: Path, settings: Settings) -> None:
    """G60 §2.3 on an IDLE cycle: keep open questions honest during quiet weeks.

    Staleness is measured in wall-clock days, not in episodes — a question every
    option of which has gone silent for ``inbox_stale_after_days`` must gain its
    "Neither anymore" escalation whether or not anything new was captured. The
    full cycle runs this inside Stage 5.56 (against the claims it just wrote);
    this is the zero-episode twin, hooked exactly like ``_warm_logos_safely``.

    Deterministic (no LLM), so the resulting inbox writes are committed here as
    system maintenance — author ``cicada`` — rather than left dirty for the next
    real cycle to sweep in under a model's name. Never fatal.
    """
    try:
        from api.services import inbox_questions
        from api.services.claim_pipeline import claims_on_demand

        today = str(datetime.now().date())
        from api.services import inbox_service

        refresh = await asyncio.to_thread(
            inbox_questions.refresh_open_questions,
            memory_path,
            claims_on_demand(memory_path),
            today,
            stale_after_days=settings.inbox_stale_after_days,
            keep_values=lambda item: inbox_service.keep_values_of_closed_question(settings, item),
        )
        _state.questions_refreshed = refresh["bumped"] + refresh["escalated"]
        _state.organic_resolutions = refresh["organic_resolutions"]
        touched = refresh["bumped"] + refresh["escalated"] + refresh["organic_resolutions"]
        if not touched:
            return
        logger.info(
            f"Idle cycle: refreshed {refresh['bumped']} question(s), "
            f"escalated {refresh['escalated']}, "
            f"organically resolved {refresh['organic_resolutions']}"
        )
        resolved = set(refresh.get("resolved_paths") or [])
        rewritten = set(refresh.get("rewritten_paths") or [])
        # Scoped to EXACTLY the files this sweep touched — never the whole
        # `inbox` directory, which would sweep an unrelated dirty file under
        # `inbox/` into this `cicada`-authored commit (mirrors the H2 pattern
        # in `decay_migration._commit_backfill`).
        written = set(refresh.get("written_paths") or [])   # a value only the question held, kept closed (G98)
        touched_paths = sorted(resolved | rewritten | written)
        lines = [f"{p}: updated (trigger: inbox/organic_resolution)" for p in sorted(written)]
        lines += [f"{p}: resolved (trigger: inbox/organic_resolution)" for p in sorted(resolved)]
        lines += [
            f"{p}: refreshed (trigger: inbox/stale_refresh)"
            for p in sorted(rewritten - resolved)
        ]
        if not lines:
            return
        message = git_service.build_commit_message(
            f"Inbox question refresh {today}", lines, authors=["cicada"]
        )
        try:
            await git_service.commit_paths(memory_path, message, touched_paths)
        except Exception as exc:  # pragma: no cover - non-git workspace
            logger.warning(f"Idle question-refresh commit skipped: {exc}")
    except Exception as e:
        logger.warning(f"Idle question refresh failed: {type(e).__name__}: {e}")


@dataclass
class _StageOutcome:
    """What the LLM-dependent pipeline achieved, for the tail to react to.

    ``committed``: ``_finalize`` ran, so the working tree is clean and the
    connector poll's own ``git add -A`` can safely sweep only its own files.
    ``questions_refreshed``: Stage 5.56 already re-scored the open questions,
    so the tail must not do it a second time.
    """
    committed: bool = False
    questions_refreshed: bool = False
    # A drain's batch (`sleep_drain`): why it ended early, if it did; the
    # exception that escaped it; the plan breaker its scope had tripped (read
    # before the scope's exit purges it — a batch can commit AND have tripped
    # the plan limit, which stops the drain one batch sooner than discovering it
    # again); and whether the tail should skip the link backfill (it would meet
    # the same limit). A plain cycle never sets any of these.
    stop: "sleep_drain.DrainStop | None" = None
    raised: BaseException | None = None
    breaker: str | None = None
    breaker_resets_at: int | None = None
    breaker_kind: str | None = None
    skip_links: bool = False
    # 2026-11-27: the drain stopped reading at its reading line on a key, leaving the question steps their part of the figure:
    # they run in the tail although ``skip_links`` is set, each call held to the whole figure (`sleep_spend.QUESTIONS_SHARE`).
    questions: bool = False
    # The run stopped for an update and goes on by itself (`sleep_update`): it is not over, so its end is not run yet.
    for_update: bool = False
    # Ruling 80: the released saves a night that ended at a line the person set had not reached (back to the pile in the tail).
    unread_saves: list = field(default_factory=list)
    # Sleep page v5 — what happened to each conversation of a drain's batch.
    # ``filed_ids``: marked processed by this batch's commit. ``unread``: failed for
    # their own reasons (id -> reason enum) — they get one more try, then park.
    # ``pause_class``: some conversation failed because of the ENGINE (signed out,
    # throttled): the batch commits what it read, then the run stops and nothing is
    # counted against those conversations. ``pause_sentence``: the engine's words.
    filed_ids: set = field(default_factory=set)
    unread: dict = field(default_factory=dict)
    pause_class: bool = False
    pause_sentence: str | None = None


@dataclass
class BatchPlan:
    """What makes ``_run_stages`` one batch of a drain rather than a whole cycle.

    ``only_ids``: the frozen ids this batch reads. ``resolved``: the engine
    settings and its reason, resolved ONCE for the drain ("Auto" must not flip to
    another, paid, engine at batch 9). ``decay`` / ``links``: the once-per-drain
    work, true only for the batch that empties the queue. ``keep_cancel``: a
    cancel that arrives after this batch began writing survives it, so the drain
    loop sees it. ``label``: the ``Batch k of n · `` prefix of the progress
    sentence. ``decay_only``: no episodes at all — the fallback pass when the
    last planned batch's ids were all read elsewhere first.
    """
    only_ids: list[str]
    resolved: tuple
    decay: bool = False
    links: bool = False
    keep_cancel: bool = True
    label: str = ""
    index: int = 1
    of: int = 1
    drain_id: str = ""
    decay_only: bool = False
    #: The drain this batch belongs to (its live counters, attempts and reserve guard).
    ds: "sleep_drain.DrainState | None" = None
    #: Ruling 80 (G246): this batch is old bulk material read on the engine's lighter model (``resolved`` is its copy). A batch
    #: is read by one model, so it is all of one kind (``sleep_drain.next_batch_retrying``).
    lighter: bool = False
    #: Cost lever 1 (`prose_owed`): when Stage 3 calls the article writer. ``defer`` for a drain's batch on the
    #: person's model (merged now, written once when the run finishes), ``own`` on the lighter model (its own pages
    #: only), ``all`` for the last batch and the finishing pass (every page still owed too).
    prose: str = "all"
    #: One slice of the finishing pass (`run_finish`, behind ``sleep_finish_once``): the pages it may take, and took.
    finish: "run_finish.Slice | None" = None


def _words_taken(rev) -> frozenset[str]:
    """The words a revision's edit took away (G104 slice 2, `revision_prose.changes_of`); empty for none."""
    from api.services import revision_prose

    return frozenset().union(*(c.gone for c in revision_prose.changes_of(rev)))


def _accepting(fn, **kw) -> dict:
    """The optional keyword arguments ``fn`` accepts. Tests stub the pipeline's
    seams with fixed signatures; a new progress or stop hook is offered only to a
    callable that can take it, so no stub has to learn about it."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {}
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return kw
    return {k: v for k, v in kw.items() if k in params}


def _engine_label(settings: Settings) -> str:
    """Which engine a resolved mode means. (Task 7 routes "auto" here too.)

    Delegates to ``engine_select.engine_label`` — kept as a thin wrapper so
    every other call site in this module doesn't need the import. That
    function itself ``getattr``s rather than reading the attribute directly:
    several hermetic Sleep tests pass a ``SimpleNamespace`` stand-in for
    ``Settings`` that predates ``llm_mode`` and never sets it — those must
    still resolve to the "byok"/"litellm" default rather than raising
    ``AttributeError`` before Stage 1 even starts.
    """
    from api.services import engine_select

    return engine_select.engine_label(settings)


async def _load_model_client(settings) -> None:
    """The model client's import is about a second of the interpreter, once a process: on a worker thread before Stage
    1, or the first stage to want it imports it on the event loop (G238). A plan's engine never loads it."""
    from api.services import engine_select, price_supplement

    if engine_select.no_engine(settings) or str(getattr(settings, "llm_mode", "") or "").lower() in engine_select.CLI_MODES:
        return
    await asyncio.to_thread(price_supplement.load_litellm)


def _requeue_note(requeued: int, breaker: str | None) -> str:
    """R-E12: when a plan stop is why episodes stayed queued, the completion
    sentence says so in the plan's own words — "re-run to continue" was true
    but hid the one fact that mattered (wait for the reset)."""
    if not requeued:
        return ""
    return f", {requeued} episode(s) requeued ({breaker or 're-run to continue'})"


def _stage1_failure_message(engine: str, engine_detail: str | None = None, *,
                            cause: str | None = None, scheduled: bool = False) -> str:
    """The user-visible reason Stage 1 produced nothing — per engine.

    L3 (Task 4 review, handed to Task 5): Stage 1 swallows ``EngineThrottled``
    per-episode so the circuit breaker can fail every remaining call fast
    without spawning — which means the only throttle signal left at THIS
    boundary is ``agent_engine.breaker_reason()``, not the ``engine`` string.
    Keyed on the breaker FIRST: a total failure caused by a throttle gets the
    spec's exact sentence ("Claude plan throttled — stopped cleanly, N
    episodes left queued") instead of the generic per-engine message below,
    which would be true but would bury the one fact that matters — retry
    later, don't reconfigure anything.

    The old single string ("check model id / API credits") is a lie on a Max
    plan: a subscription has no credits to check, and the real fixes are
    completely different per rung.
    """
    from api.services import agent_engine, engine_select

    breaker = agent_engine.breaker_reason()
    if breaker:
        n = _state.episodes_total
        # R-E22: name the plan that actually ran — the breaker is shared by
        # both plan engines (R-E19). G237: a key's limit is the key's; its sentence says so, no plan named.
        plan = engine_select.PLAN_NAMES.get(engine)
        if plan is None:
            return f"Stopped cleanly, {n} episode(s) left queued. {breaker}"
        return f"{plan} throttled: stopped cleanly, {n} episode(s) left queued. ({breaker})"
    if engine == "claude-cli":
        return (
            "Stage 1 extracted nothing: every episode failed on the Claude Code engine. "
            "Run `claude auth status` to check the plan is signed in. "
            "The queue is intact; trigger Sleep again once it is."
        )
    if engine == "codex-cli":
        return (
            "Stage 1 extracted nothing: every episode failed on the ChatGPT plan engine. "
            "Check ChatGPT is still signed in on Settings → Sleep. "
            "The queue is intact; trigger Sleep again once it is."
        )
    if engine in engine_select.CLI_ENGINE_LABELS:
        from api.services import cli_engines

        spec = cli_engines.BY_LABEL[engine]
        return (
            f"Stage 1 extracted nothing: every episode failed on {spec.name}. "
            f"Check it is still signed in (`{spec.sign_in}`). "
            "The queue is intact; trigger Sleep again once it is."
        )
    if engine == "ollama":
        return (
            "Stage 1 extracted nothing: every episode failed on the local Ollama engine. "
            "Check the Ollama server is running and the model is pulled. "
            "The queue is intact for retry."
        )
    # G117 — a plain byok install that never chose an engine (rung 4's
    # "nobody chose" default) gets an honest reason instead of a diagnosis
    # of a key that was never entered. `engine_detail` already carries this
    # exact signal (engine_select.py:246,271) — reuse it rather than adding
    # a second "was anything configured" probe (R8). This branch must sit
    # AFTER the claude-cli/ollama checks above (unaffected by it) and BEFORE
    # the generic byok return below (the one it replaces for this one case).
    from api.services import engine_cause

    def said(c: str) -> str:
        # What the provider said, in plain words, with the fix (2026-10-17: a key that reached its own spending
        # cap read as "check the model id" and the real cause never reached the person).
        words = engine_cause.sentence(c, plan_hint=_plan_hint(scheduled))
        return (f"Sleep stopped: {words[0].lower()}{words[1:]} "
                "What was waiting is still waiting; Continue once it is fixed.")

    nothing_chosen = bool(engine_detail and ("no sleep engine chosen" in engine_detail.lower()
                                             or engine_detail.startswith(engine_select.NO_ENGINE)))
    if cause in engine_cause.CAUSES:
        # The provider's own answer outranks G117's guess below; a key it refused on an install that never chose
        # an engine names both doors.
        msg = said(cause)
        if cause == "auth" and nothing_chosen:
            msg += " Or pick another engine in Settings → Sleep."
        return msg
    if nothing_chosen:
        return "Stage 1 extracted nothing: no engine chosen. Pick one in Settings → Sleep."
    return (
        "Stage 1 extracted nothing: every episode failed on the API engine "
        "(check the model id, and that the key still has credit). "
        "Queue left intact for retry."
    )


async def _probe_engine_cheaply(settings: Settings) -> tuple[bool, str]:
    """Fix round 1, M1: is claude-plan usable, resolved from config/registry
    state FIRST — never a subprocess spawn "just to check availability".

    Ruling 2 was violated by the original implementation, which always
    called ``agent_engine.probe()`` (``claude auth status --json``) with a
    20 s timeout on every agent-mode cycle with a non-empty queue. Delegates
    to ``engine_select.probe_claude_cheaply`` (Task 7 fix round 1, M1 round
    2) — the cache-first + bounded-fallback pattern this docstring
    describes now lives in exactly one place, shared with
    ``engine_select.resolve_llm_mode``'s own Claude-plan probe, rather than
    two copies that could drift apart again.
    """
    from api.services import engine_select
    from api.services.connections import registry as connections_registry

    reg = connections_registry.get_registry(settings)
    return await engine_select.probe_claude_cheaply(reg)


async def _tree_is_clean(memory_path: Path) -> bool:
    try:
        return not (await git_service.porcelain_status(memory_path)).strip()
    except Exception:  # not a git workspace: there is nothing to protect
        return True


async def _refresh_state_safely(memory_path: Path, settings: Settings) -> None:
    """G53 — regenerate `_state.md` and commit it alone as `cicada`.

    FIRST step of the engine-independent tail, on every exit path — an idle
    night, a cancelled cycle and an engine outage all still get a fresh
    now-view. Runs BEFORE the connector/feed/calendar polls: their commits
    are `git add -A`, so a projection left dirty for any reason (a failed
    read-side commit, an older build) would otherwise be swept into a
    `Sources ingest` / `Feed poll` commit under the wrong trigger and author
    (R2 — the H1 guard does not cover this: it only consults the tree once
    `_state.write_started` is set). `force=True`: Sleep always rebuilds, picking up
    the app's latest repo observations (``repo_observations`` — never a git
    run in a declared folder). The write+commit is
    `state_dictionary.refresh_and_commit` — the same helper `GET /state` and
    an inbox resolution use, so every regeneration lands in the same
    `State snapshot` / `Cicada-Author: cicada` shape via `commit_paths`,
    never `git add -A`; on a half-written cycle only the projection lands
    here and the dirty entity pages stay untouched. No engine trailer — no
    LLM ran — exactly like the G85 decay commit. Unchanged content writes
    nothing and commits nothing (R1); the helper never raises.
    """
    from api.services import state_dictionary

    try:
        result = await state_dictionary.refresh_and_commit(memory_path, settings, lock=_lock, force=True)
    except Exception as exc:
        logger.warning(f"State snapshot failed: {type(exc).__name__}: {exc}")
        return
    if result.get("committed"):
        logger.info("State snapshot: _state.md regenerated and committed")
    else:
        logger.info(f"State snapshot: {result.get('reason', 'unchanged')}")


async def _dirty_paths(memory_path: Path) -> frozenset[str]:
    """Every path `git status` reports as changed or untracked (`git_service.dirty_paths`)."""
    return await git_service.dirty_paths(memory_path)


async def _expire_claims_safely(memory_path: Path) -> None:
    """G140 Q-R7 (R3 P8) — close facts whose stated end has passed, in one
    `cicada` commit. Time-driven, not episode-driven, so it lives on the tail
    and runs on idle nights too. Only in the guarded branch: `commit_paths`
    stages whole files, and on a half-written cycle it would take Sleep's
    uncommitted hunks on the same page. A failed commit restores the pages
    (see `claim_expiry.restore`). Never raises.

    Pages already dirty before expiry are skipped (Task 4 review round 1): the
    guarded branch also runs on an idle night with a dirty tree, so a page can
    carry an uncommitted Obsidian or app edit. Rewriting it would let
    `restore`'s `git checkout` delete that edit on a failed commit (the stdio
    MCP process commits outside `_lock`, so index.lock contention is real), or
    commit it as `cicada` on a good one. If the tree cannot be read, nothing
    is expired tonight — an end is re-derived, a lost edit is not."""
    from api.services import claim_expiry

    today = date.today()
    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Claim expiry skipped: tree status unreadable ({type(exc).__name__})")
            return
    try:
        report = await asyncio.to_thread(claim_expiry.expire, memory_path, today, skip=skip)
    except Exception as exc:
        logger.warning(f"Claim expiry failed: {type(exc).__name__}: {exc}")
        return
    if not report.paths:
        return
    if not (memory_path / ".git").exists():
        logger.info(f"Claim expiry: {len(report.claims)} fact(s) closed (no git, not committed)")
        return
    try:
        async with _lock:
            await git_service.commit_paths(memory_path, claim_expiry.commit_message(report, today), report.paths)
        logger.info(f"Claim expiry: {len(report.claims)} fact(s) reached their stated end")
    except Exception as exc:
        logger.warning(f"Claim expiry commit failed, restoring {len(report.paths)} page(s): "
                       f"{type(exc).__name__}: {exc}")
        await asyncio.to_thread(claim_expiry.restore, memory_path, report.paths)


async def _propose_followups_safely(memory_path: Path) -> None:
    """G141 PJ-6 — the engine-free follow-up proposer, in its own `cicada`
    commit (R-PJB23). Same rules as expiry: pages dirty before it ran are
    skipped (a person's uncommitted edit is never asked about or smeared), an
    unreadable tree means nothing tonight, a failed commit undoes what it wrote.
    Never raises."""
    from api.services import followups

    today = date.today()
    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Follow-ups skipped: tree status unreadable ({type(exc).__name__})")
            return
    try:
        report = await asyncio.to_thread(followups.propose, memory_path, today, skip=skip)
    except Exception as exc:
        logger.warning(f"Follow-ups failed: {type(exc).__name__}: {exc}")
        return
    paths = report.written + report.removed
    if not paths or not (memory_path / ".git").exists():
        return
    try:
        async with _lock:
            await git_service.commit_paths(memory_path, followups.commit_message(report, today), paths)
        logger.info(f"Follow-ups: {len(report.written)} asked, {len(report.removed)} cleared")
    except Exception as exc:
        logger.warning(f"Follow-ups commit failed, undoing: {type(exc).__name__}: {exc}")
        await asyncio.to_thread(followups.restore, memory_path, report)


async def _same_name_review_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """2026-11-23 (`same_name_tend`): the people who share a first name that Stage 2 flagged (a page that may hold two, two
    held in doubt that may be one) looked at again by the engine's main model once the batches have committed; a located
    contrast splits a page as one undoable commit or keeps a pair apart for good, a located link two reads agree on joins
    two (ruling 74a), and a doubt nothing settles waits apart or, when it reads like one person, is asked once. A split
    or join of Sleep's the person took back is theirs for good, read with no engine. Nothing flagged: no engine and no
    commit. Counts only. Never raises."""
    from api.services import same_name_doubts, same_name_tend

    try:
        pages, pairs = await asyncio.to_thread(same_name_doubts.flagged, memory_path)
        own = bool(same_name_doubts.splits(memory_path) or same_name_doubts.joins(memory_path))
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Same-name review skipped: {type(exc).__name__}")
        return
    if not pages and not pairs and not own:
        return   # nothing flagged, and no join of Sleep's own the person could have taken back
    if not (memory_path / ".git").exists():
        return
    try:
        report = await same_name_tend.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Same-name review failed: {type(exc).__name__}")
        return
    _count_question_settled(report.split + report.merged)
    logger.info(f"Same-name review: {report.looked} looked at, {report.split} page(s) split, {report.merged} joined, "
                f"{report.apart} kept apart, {report.asked} asked" + (f", skipped {report.skipped}" if report.skipped else ""))


async def _full_name_join_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """Ruling 74b (2026-11-24, `full_name_join`): a name held in full that the person's own words name together with a
    short-name page as one person, read twice by the engine's main model, is joined to that page as one undoable Sleep
    settle ("Settled by Sleep"). Nothing of the shape open: no engine and no commit. Counts only. Never raises."""
    from api.services import full_name_join

    if not (memory_path / ".git").exists():
        return
    try:
        report = await full_name_join.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Full-name join failed: {type(exc).__name__}")
        return
    _count_question_settled(report.joined)
    if report.looked or report.joined:
        logger.info(f"Full-name join: {report.looked} read, {report.joined} joined"
                    + (f", skipped {report.skipped}" if report.skipped else ""))


async def _typo_join_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """Ruling 74c (2026-11-24, `typo_join`): a name that is plainly one person's page written two ways, whose two sides
    state the same fact (located, read twice by the engine's main model), is joined as one undoable Sleep settle. Nothing
    of the shape open: no engine and no commit. Counts only. Never raises."""
    from api.services import typo_join

    if not (memory_path / ".git").exists():
        return
    try:
        report = await typo_join.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Typo join failed: {type(exc).__name__}")
        return
    _count_question_settled(report.joined)
    if report.looked or report.joined:
        logger.info(f"Typo join: {report.looked} read, {report.joined} joined"
                    + (f", skipped {report.skipped}" if report.skipped else ""))


async def _two_names_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """G209 (2026-12-22, `two_names`): the names that changed tonight, looked at for another name of the same person or
    thing: joined when the record shows it (one undoable settle), held in doubt when it does not. Counts only. Never raises."""
    from api.services import two_names

    if not (memory_path / ".git").exists():
        return
    try:
        report = await two_names.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Two names failed: {type(exc).__name__}")
        return
    _count_question_settled(report.joined + report.apart)
    if report.looked or report.skipped:
        logger.info(f"Two names: {report.looked} looked at, {report.held} new in doubt, {report.read} read, "
                    f"{report.joined} joined, {report.apart} two, {report.asked} asked, {report.calls} call(s)"
                    + (f", skipped {report.skipped}" if report.skipped else ""))


async def _question_revisit_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """Ruling 82 (2026-11-24, `question_revisit`): the open questions the lanes above left are read again by the engine's
    main model against the whole record, a fixed few per run in the inbox's order; two people the record shows are one
    (a located line, or two kinds of evidence, read twice) are joined, and a conflict, clarification or follow-up the
    person's own newest words answer is settled, each as one undoable Sleep settle ("Settled by Sleep"). Nothing of the
    shape open, a demo bank, or no engine: no read and no commit. Counts only. Never raises."""
    from api.services import question_revisit

    if not (memory_path / ".git").exists():
        return
    try:
        report = await question_revisit.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Question revisit failed: {type(exc).__name__}")
        return
    _count_question_settled(report.settled)
    if report.read or report.settled:
        logger.info(f"Question revisit: {report.looked} looked at, {report.read} read, {report.settled} settled"
                    + (f", skipped {sum(report.skipped.values())}" if report.skipped else ""))


async def _which_one_read_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """Ruling 83 (2026-11-26, `which_one_reader`): a mention that could be two or more known pages, asked as "were you talking about A
    or B?", is filed under the one its own conversation points to when the main model reads it twice and the code's checks hold —
    one undoable Sleep settle a question ("Settled by Sleep"). No such question: no engine and no commit. Counts only. Never raises."""
    from api.services import which_one_reader

    if not (memory_path / ".git").exists():
        return
    try:
        report = await which_one_reader.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Which-one read failed: {type(exc).__name__}")
        return
    _count_question_settled(report.settled)
    if report.read or report.settled:
        logger.info(f"Which-one read: {report.read} question(s) read, {report.settled} filed"
                    + (f", skipped {sum(report.skipped.values())}" if report.skipped else ""))


async def _described_landing_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """G148 (2026-11-25, `described_landing`): what the person said in a sentence naming one of their pages, about a part of it,
    held under a label nobody said, is written on that page — code gates first, then the main model twice — one undoable
    Sleep settle a page ("Settled by Sleep"). Nothing of the shape held: no engine and no commit. Counts only. Never raises."""
    from api.services import described_landing

    if not (memory_path / ".git").exists():
        return
    try:
        report = await described_landing.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Described landing failed: {type(exc).__name__}")
        return
    _count_question_settled(report.landed)
    if report.read or report.landed:
        logger.info(f"Described landing: {report.read} pair(s) read, {report.landed} fact(s) landed on {report.pages} page(s)"
                    + (f", skipped {sum(report.skipped.values())}" if report.skipped else ""))


async def _alias_collisions_safely(memory_path: Path, settings: Settings, *, user_triggered: bool, no_model: bool) -> None:
    """G21 (2026-11-24, `alias_collisions`): two pages that go by one name — one lists the other's title among its aliases —
    settled by what the record says (a saved link is quiet, a pair held as two things loses the alias), else read by the
    engine's main model (at most a few pairs a run, twice each): two things lose the alias as one undoable Sleep settle, one
    thing is asked ONCE, anything else is held quietly. People are never read (ruling 74). No pair of the shape: no engine
    and no commit. Counts only. Never raises."""
    from api.services import alias_collisions

    if not (memory_path / ".git").exists():
        return
    try:
        if no_model:
            report = await alias_collisions.tend(memory_path, settings, None, no_model=True)
        else:
            report = await alias_collisions.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Alias collisions failed: {type(exc).__name__}")
        return
    if report.looked or report.removed or report.asked or report.held or report.quiet:
        logger.info(f"Alias collisions: {report.looked} read, {report.removed} alias(es) removed, {report.asked} asked, "
                    f"{report.held} held, {report.quiet} quiet" + (f", skipped {sum(report.skipped.values())}" if report.skipped else ""))


async def _arrival_refusals_safely(memory_path: Path) -> None:
    """G245 (arrival join): each "Not them" the person said to a first name joined to someone who had no page, whose full name
    now belongs to a page, becomes a refused pair of pages — before the same-name review, so 74 / 74a / 74b hold it the same
    night. Engine-free, one `cicada` commit of its own file; nothing refused means no read and no commit. Never raises."""
    from api.services import arrival_join, arrival_join_write, merge_rejections

    if not (memory_path / ".git").exists() or not merge_rejections.arrival_refusals(memory_path):
        return
    try:
        paths = await asyncio.to_thread(arrival_join_write.promote_refusals, memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Arrival refusals failed: {type(exc).__name__}")
        return
    if not paths:
        return
    try:
        async with _lock:
            await git_service.commit_paths(
                memory_path, git_service.build_commit_message(
                    f"Arrival join refusals {date.today().isoformat()}",
                    [f"{p}: updated (source: n/a, trigger: {arrival_join.TRIGGER})" for p in paths], authors=["cicada"]), paths)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Arrival refusals commit failed: {type(exc).__name__}")


async def _arrival_join_safely(memory_path: Path, settings: Settings, *, user_triggered: bool, no_model: bool) -> None:
    """G245 (arrival join, owner 2026-11-24 "yes ofc join ... accross sources"): a page titled by one first name and the one
    person who newly appeared the same week (a LinkedIn connection or a Contacts card), decided by `arrival_join` — every rule,
    a conflict screen and a two-read veto — and reported outside every bank. **It ships deciding only**: while
    `arrival_join.LIVE` is false nothing is written to the bank, here or anywhere. When live, each join is one `cicada` commit
    of its own page alone (`arrival_join_write.apply_join`), restored if it fails; the rematches that follow attach. Counts
    only — never a name. Never raises."""
    from api.services import arrival_birth, arrival_join, arrival_join_write

    try:
        report = await arrival_join.run_tail(memory_path, settings, user_triggered=user_triggered, no_model=no_model)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Arrival join failed: {type(exc).__name__}")
        return
    joined = 0
    if report.joins and (memory_path / ".git").exists():
        skip: frozenset[str] = frozenset()
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Arrival join writes skipped: tree status unreadable ({type(exc).__name__})")
            report.joins = []
        for decision, case in report.joins:
            if case.holder.held:
                # Route H (`arrival_birth`): a held first name born as the arrival's full name, one commit of everything the birth
                # wrote (the page, the held claims' landings, the store), restored whole if it fails.
                born = await asyncio.to_thread(arrival_birth.apply_birth, memory_path, decision, case, settings, skip=skip)
                if born is None:
                    continue
                try:
                    async with _lock:
                        await git_service.commit_paths(
                            memory_path, arrival_birth.commit_message(born.page, born.paths, decision, date.today()), born.paths)
                    joined += 1
                except Exception as exc:  # noqa: BLE001
                    logger.warning(f"Arrival birth commit failed, undoing: {type(exc).__name__}")
                    await asyncio.to_thread(arrival_birth.restore, memory_path, born.paths)
                continue
            applied = await asyncio.to_thread(arrival_join_write.apply_join, memory_path, decision, skip=skip)
            if applied is None:
                continue
            try:
                async with _lock:
                    await git_service.commit_paths(
                        memory_path, arrival_join_write.commit_message(applied.page, decision, date.today()), [applied.path])
                joined += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"Arrival join commit failed, undoing: {type(exc).__name__}")
                await asyncio.to_thread(arrival_join_write.restore, memory_path, applied.path)
    if report.looked or report.skipped:
        logger.info(f"Arrival join: {report.looked} first-name page(s) or held name(s) with a namesake, {report.candidates} to the "
                    f"veto ({report.reads} read), {report.would_join} page(s) would join, {report.would_birth} held name(s) would be "
                    f"born as the full name, {joined} joined"
                    + (f", skipped {report.skipped}" if report.skipped else ""))


async def _arrival_record_safely(memory_path: Path) -> None:
    """G245 (arrival join), after the two rematches: record in the bank which commits a join caused, the claim ids and a hash of
    each link it wrote — so the person's "Not them" can take it all back. Nothing joined: no read of any page beyond the
    frontmatter index, no commit. Never raises."""
    from api.services import arrival_join, arrival_join_write

    if not (memory_path / ".git").exists():
        return
    try:
        paths = await asyncio.to_thread(arrival_join_write.finish, memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Arrival record failed: {type(exc).__name__}")
        return
    if not paths:
        return
    try:
        async with _lock:
            await git_service.commit_paths(memory_path, arrival_join_write.record_commit_message(paths, date.today()), paths)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Arrival record commit failed: {type(exc).__name__}")


async def _catchup_questions_safely(memory_path: Path) -> None:
    """Vision item 10 — the engine-free proposers that feed the catch-up chat: "are you still …?" about a quiet fact on
    the person's own page (`still_questions`) and "are these the same person?" for a nickname and its long form
    (`inbox_catchup.propose_nicknames`), under ONE per-drain budget of new questions (`inbox_catchup.Budget`), each in
    its own `cicada` commit. The follow-ups' rules: pages dirty before it ran are skipped, an unreadable tree means
    nothing tonight, a failed commit undoes what it wrote. Never raises."""
    from api.services import inbox_catchup, person_duplicates, still_questions, which_one

    today = date.today()
    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Catch-up questions skipped: tree status unreadable ({type(exc).__name__})")
            return
    budget = inbox_catchup.Budget(inbox_catchup.NEW_PER_DRAIN)
    def undo_written(memory_path: Path, report) -> None:
        still_questions.restore(memory_path, report.written)   # a step that only wrote new files: unlink them

    # (propose, commit message, undo): a step that REWRITES tracked files (which_one) puts back what it read, never only unlinks.
    steps = (
        (lambda: still_questions.propose(memory_path, today, budget=budget, skip=skip),
         lambda r: still_questions.commit_message(r.written, today), undo_written),
        (lambda: inbox_catchup.propose_nicknames(memory_path, today, budget=budget, skip=skip),
         lambda r: inbox_catchup.nickname_commit_message(r.written, today), undo_written),
        # ROR-136: a misspelling, a first name beside the full one, a shared account — the same-person question a
        # person spots at a glance, engine-free (`person_duplicates`).
        (lambda: person_duplicates.propose(memory_path, today, budget=budget, skip=skip),
         lambda r: person_duplicates.commit_message(r.written, today), undo_written),
        # Ruling 83 (owner 2026-11-25): what the lanes above and Stage 2 left as one pairwise question per candidate for a
        # mention that could be several pages is rewritten into the one "were you talking about A or B?" (engine-free).
        (lambda: which_one.tend(memory_path, today, skip=skip),
         lambda r: which_one.commit_message(r, today), which_one.restore),
    )
    for propose, message, undo in steps:
        try:
            report = await asyncio.to_thread(propose)
        except Exception as exc:
            logger.warning(f"Catch-up questions failed: {type(exc).__name__}: {exc}")
            continue
        if not report.written or not (memory_path / ".git").exists():
            continue
        try:
            async with _lock:
                await git_service.commit_paths(memory_path, message(report), report.written)
            logger.info(f"Catch-up questions: {len(report.written)} asked")
        except Exception as exc:
            logger.warning(f"Catch-up questions commit failed, undoing: {type(exc).__name__}: {exc}")
            await asyncio.to_thread(undo, memory_path, report)


async def _link_sources_safely(memory_path: Path) -> None:
    """G61 S3-a (D8) — link a source to its own memory node when it is EXACTLY that node (a saved page's URL, a
    directory page's path). Engine-free, in its own `cicada` commit; same rules as follow-ups: pages dirty before
    it ran are skipped, an unreadable tree means nothing tonight, a failed commit undoes what it wrote. Never raises."""
    from api.services import source_links

    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Source links skipped: tree status unreadable ({type(exc).__name__})")
            return
    try:
        report = await asyncio.to_thread(source_links.backfill, memory_path, skip)
    except Exception as exc:
        logger.warning(f"Source links failed: {type(exc).__name__}: {exc}")
        return
    if not report.paths or not (memory_path / ".git").exists():
        return
    try:
        async with _lock:
            await git_service.commit_paths(
                memory_path, source_links.commit_message(report, date.today()), report.paths)
        logger.info(f"Source links: {report.linked} source(s) linked to their own page")
    except Exception as exc:
        logger.warning(f"Source links commit failed, undoing: {type(exc).__name__}: {exc}")
        await asyncio.to_thread(source_links.restore, memory_path, report)


async def _rematch_linkedin_safely(memory_path: Path) -> None:
    """2026-10-16 (G154's pattern) — the person's kept LinkedIn connections against tonight's pages: a person who got a
    page since the import gains their profile link and dated LinkedIn facts (`linkedin_people.rematch`). Engine-free,
    no fetch, in its own `cicada` commit; pages dirty before it ran are skipped, a failed commit undoes what it wrote.
    Writes nothing when no export is kept. Never raises."""
    from api.services import linkedin_people

    if not linkedin_people.directory_path(memory_path.name).exists():
        return
    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"LinkedIn rematch skipped: tree status unreadable ({type(exc).__name__})")
            return
    try:
        report = await asyncio.to_thread(linkedin_people.rematch, memory_path, skip=skip)
    except Exception as exc:
        logger.warning(f"LinkedIn rematch failed: {type(exc).__name__}")
        return
    if not report.paths or not (memory_path / ".git").exists():
        return
    try:
        async with _lock:
            await git_service.commit_paths(memory_path, linkedin_people.commit_message(report, date.today()),
                                           report.paths)
        logger.info(f"LinkedIn rematch: {len(report.paths)} page(s) enriched")   # counts only — never a name
    except Exception as exc:
        logger.warning(f"LinkedIn rematch commit failed, undoing: {type(exc).__name__}")
        await asyncio.to_thread(linkedin_people.restore, memory_path, report)


async def _rematch_follows_safely(memory_path: Path) -> None:
    """Ruling 79 (b) (the LinkedIn pattern) — the accounts the person follows, kept outside the bank, against tonight's
    pages: a page that exists gains the account's profile link (proposed when only the name says so) or its one dated
    "followed-on" claim, and a page whose account has gone has that claim closed (`follows_people.rematch`). Never makes a
    page, never counts as a mention. Engine-free, no fetch, in its own `cicada` commit; pages dirty before it ran are
    skipped, a failed commit undoes what it wrote. Writes nothing when no list is kept. Never raises."""
    from api.services import follows_people

    if not follows_people.kept_sites(memory_path.name):
        return
    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Follows rematch skipped: tree status unreadable ({type(exc).__name__})")
            return
    try:
        report = await asyncio.to_thread(follows_people.rematch, memory_path, skip=skip)
    except Exception as exc:
        logger.warning(f"Follows rematch failed: {type(exc).__name__}")
        return
    if not report.paths or not (memory_path / ".git").exists():
        return
    try:
        async with _lock:
            await git_service.commit_paths(memory_path, follows_people.commit_message(report, date.today()),
                                           report.paths)
        logger.info(f"Follows rematch: {len(report.paths)} page(s) enriched")   # counts only — never a name
    except Exception as exc:
        logger.warning(f"Follows rematch commit failed, undoing: {type(exc).__name__}")
        await asyncio.to_thread(follows_people.restore, memory_path, report)


async def _rematch_contacts_safely(memory_path: Path) -> None:
    """Owner ruling 2026-10-20 (the LinkedIn pattern) — the address-book cards waiting outside the bank against
    tonight's pages: a person who got a page since the last Contacts sync gains their card's sources and photo
    (`contacts_local.rematch`), and the card stops waiting. Engine-free, no fetch, in its own `cicada` commit; pages
    dirty before it ran are skipped, a failed commit undoes what it wrote. Writes nothing when no card waits. Never
    raises."""
    from api.services import contacts_local, people_directory

    if not people_directory.path(memory_path.name, contacts_local.WAITING_FILE).exists():
        return
    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Contacts rematch skipped: tree status unreadable ({type(exc).__name__})")
            return
    try:
        report = await asyncio.to_thread(contacts_local.rematch, memory_path, skip=skip)
    except Exception as exc:
        logger.warning(f"Contacts rematch failed: {type(exc).__name__}")
        return
    if not report.paths or not (memory_path / ".git").exists():
        return
    try:
        async with _lock:
            await git_service.commit_paths(memory_path, contacts_local.commit_message(report, date.today()),
                                           report.paths)
        logger.info(f"Contacts rematch: {len(report.paths)} page(s) enriched")   # counts only — never a name
    except Exception as exc:
        logger.warning(f"Contacts rematch commit failed, undoing: {type(exc).__name__}")
        await asyncio.to_thread(contacts_local.restore, memory_path, report)


async def _where_to_check_safely(memory_path: Path) -> None:
    """G61 "Where to check" (G208, ruling 36 D5, ruling 90) — find the profile links, own repositories and saved links
    the record already ties to a page, and ADOPT the ones it backs beyond doubt; the rest are held quietly, never asked
    about, and the older where-to-check questions are retired (`source_proposals`). Engine-free, no fetch, idempotent; respects `sources_removed`. One path-scoped `cicada` commit
    (`Where to check <date>`, trigger `sleep/where-to-check`); pages dirty before it ran are skipped, a failed commit
    undoes what it wrote. Never raises."""
    from api.services import source_proposals

    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Where to check skipped: tree status unreadable ({type(exc).__name__})")
            return
    report = source_proposals.Report()
    try:
        await asyncio.to_thread(source_proposals.propose, memory_path, skip, report)
    except Exception as exc:
        logger.warning(f"Where to check failed, undoing {len(report.paths)} file(s): {type(exc).__name__}")
        await asyncio.to_thread(source_proposals.restore, memory_path, report)
        return
    if not report.paths or not (memory_path / ".git").exists():
        return
    try:
        async with _lock:
            await git_service.commit_paths(
                memory_path, source_proposals.commit_message(report, date.today()), report.paths)
        # counts only — never a ref, a name or a page
        logger.info(f"Where to check: {report.adopted} adopted, {report.proposed} held, {report.withdrawn} taken back on {report.pages} page(s)")
    except Exception as exc:
        logger.warning(f"Where to check commit failed, undoing: {type(exc).__name__}")
        await asyncio.to_thread(source_proposals.restore, memory_path, report)


async def _site_sources_safely(memory_path: Path) -> None:
    """G61 S3-b — propose an official site from what a page already says (its `website` claim, a `## Links` host that
    is its own name), find an organisation's own site from the record or one unambiguous Wikidata match (`org_sites`,
    ruling 40 — trusted only when its homepage names it, otherwise held quietly, ruling 90) and confirm proposed sites on Cicada's OWN rail (`link_enrichment.fetch_identity`): at most
    `site_sources.TAIL_BUDGET` fetches a night, one per site, never a walled or platform host. Behind
    `CICADA_ALLOW_CONNECTOR_FETCH` (the unattended-fetch gate; a skipped night writes nothing and asks nothing). One
    path-scoped `cicada` commit (`Site check <date>`, trigger `sleep/site-check`, no engine trailer); pages dirty
    before it ran are skipped and a failed commit restores them. Never raises."""
    from api.services import site_sources
    from api.services.connectors.base import lookups_allowed

    if not lookups_allowed():
        logger.info("site check skipped: unattended fetches are off (CICADA_ALLOW_CONNECTOR_FETCH)")
        return
    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Site check skipped: tree status unreadable ({type(exc).__name__})")
            return
    from api.services import org_sites

    report = site_sources.Report()   # built first and handed to every step, so a page written before a failure is on it
    try:
        await asyncio.to_thread(site_sources.propose, memory_path, skip, report)
        # Ruling 40: an organisation's own site from the record or one unambiguous Wikidata match, trusted only when its
        # homepage names it; anything less is a proposal for the "Confirm N links" review.
        await org_sites.run(memory_path, report=report, skip=skip)
        await site_sources.verify(memory_path, budget=site_sources.TAIL_BUDGET, skip=skip, report=report)
    except Exception as exc:
        # A page written before the failure must not ride the next `git add -A` writer's commit (the G85 smear).
        logger.warning(f"Site check failed, undoing {len(report.paths)} page(s): {type(exc).__name__}: {exc}")
        await asyncio.to_thread(site_sources.restore, memory_path, report)
        return
    logger.info(f"Site check: {report.counts}")   # counts only — never a host, a page or a reason
    if not report.paths or not (memory_path / ".git").exists():
        return
    try:
        async with _lock:
            await git_service.commit_paths(
                memory_path, site_sources.commit_message(report, date.today()), report.paths)
    except Exception as exc:
        logger.warning(f"Site check commit failed, undoing: {type(exc).__name__}: {exc}")
        await asyncio.to_thread(site_sources.restore, memory_path, report)
        return
    if report.counts.get("org_proposal"):
        # The night's new website proposals join the one grouped review now, not at the next run (ruling 36 D5).
        await _where_to_check_safely(memory_path)


async def _source_refresh_safely(memory_path: Path) -> None:
    """G61, ruling 26 — re-check the tracked PUBLIC sources that are due (the person's own, or ones Cicada's read
    confirmed) on Cicada's own rail, and fold what each page states as a new dated fact: the newest evidence wins
    (`source_refresh`). At most `source_refresh.TAIL_BUDGET` fetches a night, one per site; a login-walled source is
    never fetched here (it is only listed for the person's own agent). No model runs. Behind
    `CICADA_ALLOW_CONNECTOR_FETCH`; one path-scoped `cicada` commit (`Source refresh <date>`, trigger
    `sleep/source-refresh`); pages dirty before it ran are skipped and a failed commit restores them. Never raises."""
    from api.services import source_refresh
    from api.services.connectors.base import lookups_allowed

    if not lookups_allowed():
        logger.info("source refresh skipped: unattended fetches are off (CICADA_ALLOW_CONNECTOR_FETCH)")
        return
    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Source refresh skipped: tree status unreadable ({type(exc).__name__})")
            return
    report = source_refresh.Report()
    try:
        await source_refresh.run_tail(memory_path, skip=skip, report=report)
    except Exception as exc:
        logger.warning(f"Source refresh failed, undoing {len(report.paths)} file(s): {type(exc).__name__}: {exc}")
        await asyncio.to_thread(source_refresh.restore, memory_path, report)
        return
    logger.info(f"Source refresh: {report.counts}")   # counts only — never a host, a page or a value
    if not report.paths or not (memory_path / ".git").exists():
        return
    try:
        async with _lock:
            await git_service.commit_paths(
                memory_path, source_refresh.commit_message(report, date.today()), report.paths)
    except Exception as exc:
        logger.warning(f"Source refresh commit failed, undoing: {type(exc).__name__}: {exc}")
        await asyncio.to_thread(source_refresh.restore, memory_path, report)


async def _web_check_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """Owner ruling 2026-10-16 (G61): after the run's nudges, look up the public-thing questions (a film, a paper, a
    tool, a company — never a person, the person's files, projects or life) and settle the ones a search answers,
    each with its link and quote on its claim (`web_lookup`, `web_settle`). Behind `CICADA_ALLOW_CONNECTOR_FETCH`;
    ruling 4: a scheduled run never uses a plan, a metered engine's search is priced in the run's usage. Its calls run
    in the run's own scope (a drain's calls are tagged with the drain), so Past reads counts them. One commit
    (`Web check <date>`, trigger `sleep/web-check`) under the model that looked; pages dirty before it ran are left
    alone (a settle there is skipped); a failed step or commit puts every settle back (`web_lookup.restore`). Never
    raises."""
    from api.services import agent_engine, web_lookup, web_settle

    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Web check skipped: tree status unreadable ({type(exc).__name__})")
            return
    cycle_id = _state.cycle_id
    drain = _state.drain
    batch_id = f"{cycle_id}-web" if (cycle_id and drain is not None) else cycle_id
    report = web_lookup.Report()
    try:
        if drain is not None and batch_id:
            sleep_drain.register_batch(batch_id, drain)   # its calls count toward the run, like a batch's
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            await web_lookup.run_tail(memory_path, settings, user_triggered=user_triggered, skip=skip, report=report)
    except Exception as exc:
        logger.warning(f"Web check failed, undoing {report.settled} settle(s): {type(exc).__name__}: {exc}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)
        return
    finally:
        if drain is not None and batch_id:
            sleep_drain.unregister_batch(batch_id)
    # Counts and enums only — never a name, a query, a link or an answer.
    logger.info(f"Web check: {report.looked_up} looked up, {report.settled} settled, skipped {report.skipped}"
                + (f" ({report.reason})" if report.reason else "")
                + (f"; settling step {report.totals()}" if report.questions else "")
                + (f"; sources held {report.source_kinds}" if report.source_kinds else ""))
    if not report.paths or not (memory_path / ".git").exists():
        return
    message = web_settle.commit_message("Web check", report.lines, authors=report.models or [report.engine or "agent"],
                                        engine=report.engine)
    try:
        async with _lock:
            await asyncio.to_thread(web_settle.commit_sync, memory_path, message, report.paths)
    except Exception as exc:
        # Never left dangling for a later `git add -A` to commit under the wrong author (the G85 smear): undone.
        logger.warning(f"Web check commit failed, undoing {report.settled} settle(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)


async def _web_context_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """Owner ruling 44 (G121): light web context for public pages that are new or whose world facts are due — cited,
    dated world-tier claims, the newest replacing an older one, never the person's own words (`web_context`). Plan
    only (a metered key is skipped, said in words); behind `CICADA_ALLOW_CONNECTOR_FETCH`; `web_context_per_run`
    lookups a run. One commit (`Web context <date>`, trigger `sleep/web-context`) under the model that looked; pages
    dirty before it ran are left alone; a failed step or commit puts every page back. Never raises."""
    from api.services import agent_engine, web_context, web_lookup, web_settle

    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Web context skipped: tree status unreadable ({type(exc).__name__})")
            return
    cycle_id = _state.cycle_id
    drain = _state.drain
    batch_id = f"{cycle_id}-ctx" if (cycle_id and drain is not None) else cycle_id
    report = web_context.Report()
    try:
        if drain is not None and batch_id:
            sleep_drain.register_batch(batch_id, drain)
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            await web_context.run_tail(memory_path, settings, user_triggered=user_triggered, skip=skip, report=report)
    except Exception as exc:
        logger.warning(f"Web context failed, undoing {report.written} page(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)
        return
    finally:
        if drain is not None and batch_id:
            sleep_drain.unregister_batch(batch_id)
    # Counts and enums only — never a name, a query, a link or a fact.
    logger.info(f"Web context: {report.looked_up} looked up, {report.written} page(s) written, "
                f"{report.wikidata} public-test request(s), skipped {report.skipped}"
                + (f", {report.words or report.reason}" if report.reason else ""))
    if not report.paths or not (memory_path / ".git").exists():
        return
    message = web_settle.commit_message("Web context", report.lines,
                                        authors=report.models or [report.engine or "agent"], engine=report.engine)
    try:
        async with _lock:
            await asyncio.to_thread(web_settle.commit_sync, memory_path, message, report.paths)
    except Exception as exc:
        logger.warning(f"Web context commit failed, undoing {report.written} page(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)


async def _fact_classes_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """ROR-129 (ruling 94, owner 2026-12-02): facts with no class, on a page that never fades, read for one on a plan and
    charged their real age (`fact_class_pass.run_tail`): an older memory migrates by itself, a few calls a night after
    that. At most `CALLS_PER_RUN` calls; the rest waits for the next run. One commit (trigger `sleep/fact-classes`) under
    the model that answered; a failed commit puts every page back. Nothing unread: no engine and no commit. Counts only.
    Never raises."""
    from api.services import fact_class_pass

    if not (memory_path / ".git").exists():
        return
    try:
        result = await fact_class_pass.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Fact classes failed, nothing written: {type(exc).__name__}")
        return
    if result.to_read:
        logger.info(f"Fact classes: {result.to_read} unread, {result.answered} read, {result.written} written, "
                    f"{result.faded} faded, {result.left_for_next_run} for the next run"
                    + (f" ({result.engine_reason})" if not result.calls else "")
                    + (f", stopped: {result.stopped}" if result.stopped else ""))
    if not result.paths:
        return
    try:
        async with _lock:
            await asyncio.to_thread(git_service.commit_paths_sync, memory_path,
                                    fact_class_pass.commit_message(result, trigger=fact_class_pass.SLEEP_TRIGGER),
                                    result.paths)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Fact classes commit failed, undoing {result.written} fact(s): {type(exc).__name__}")
        await asyncio.to_thread(fact_class_pass.restore, memory_path, result)


async def _in_short_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """Ruling 48 part 5: the 2–3 sentence In short for long pages the person talks about often (`in_short`) — bank
    facts only, at most `in_short_per_run` pages, on the person's engine's small tier (a scheduled run on a plan only
    through ruling 4b's switch). One commit (`In short <date>`, trigger `sleep/in-short`) under the model that wrote
    them; pages dirty before it ran are left alone; a failed commit puts every page back. Never raises."""
    from api.services import agent_engine, in_short, web_lookup, web_settle

    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"In short skipped: tree status unreadable ({type(exc).__name__})")
            return
    cycle_id = _state.cycle_id
    drain = _state.drain
    batch_id = f"{cycle_id}-short" if (cycle_id and drain is not None) else cycle_id
    report = in_short.Report()
    try:
        if drain is not None and batch_id:
            sleep_drain.register_batch(batch_id, drain)
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            await in_short.run_tail(memory_path, settings, user_triggered=user_triggered, skip=skip, report=report)
    except Exception as exc:
        logger.warning(f"In short failed, undoing {report.written} page(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)
        return
    finally:
        if drain is not None and batch_id:
            sleep_drain.unregister_batch(batch_id)
    # Counts and enums only — never a name or a line.
    logger.info(f"In short: {report.looked} read, {report.written} written, skipped {report.skipped}"
                + (f" ({report.reason})" if report.reason else ""))
    if not report.paths or not (memory_path / ".git").exists():
        return
    message = web_settle.commit_message("In short", report.lines,
                                        authors=report.models or [report.engine or "agent"], engine=report.engine)
    try:
        async with _lock:
            await asyncio.to_thread(web_settle.commit_sync, memory_path, message, report.paths)
    except Exception as exc:
        logger.warning(f"In short commit failed, undoing {report.written} page(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)


async def _media_read_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """ROR-117 / ruling 68: the Summary and Why it matters of an added recording or file whose words were not read
    (`media_read`) — prose only, one bounded call each, at most `media_read_per_run` pages, on the person's engine's
    small tier (a scheduled run on a plan only through ruling 4b's switch). One commit (`Recording notes <date>`,
    trigger `sleep/media-read`) under the model that wrote them; pages dirty before it ran are left alone; a failed
    commit puts every page back. Never raises."""
    from api.services import agent_engine, media_read, web_lookup, web_settle

    skip: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Recording notes skipped: tree status unreadable ({type(exc).__name__})")
            return
    cycle_id = _state.cycle_id
    drain = _state.drain
    batch_id = f"{cycle_id}-media" if (cycle_id and drain is not None) else cycle_id
    report = media_read.Report()
    try:
        if drain is not None and batch_id:
            sleep_drain.register_batch(batch_id, drain)
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            await media_read.run_tail(memory_path, settings, user_triggered=user_triggered, skip=skip, report=report)
    except Exception as exc:
        logger.warning(f"Recording notes failed, undoing {report.written} page(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)
        return
    finally:
        if drain is not None and batch_id:
            sleep_drain.unregister_batch(batch_id)
    # Counts and enums only — never a name or a line.
    logger.info(f"Recording notes: {report.looked} read, {report.written} written, skipped {report.skipped}"
                + (f" ({report.reason})" if report.reason else ""))
    if not report.paths or not (memory_path / ".git").exists():
        return
    message = web_settle.commit_message("Recording notes", report.lines,
                                        authors=report.models or [report.engine or "agent"], engine=report.engine)
    try:
        async with _lock:
            await asyncio.to_thread(web_settle.commit_sync, memory_path, message, report.paths)
    except Exception as exc:
        logger.warning(f"Recording notes commit failed, undoing {report.written} page(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)


async def _save_looks_safely(memory_path: Path) -> None:
    """G191 — tonight's design saves offered to ``design_refs`` as looks (``save_looks``): the save's stored preview, his
    words and taste. No model, nothing fetched; never on a demo bank. One commit as the person (``Looks from your saves
    <date>``, trigger ``sleep/save-looks``); a failed commit puts every file back and offers them again next night.
    Never raises."""
    from api.services import demo_guard, design_reading, design_refs, save_looks, web_lookup, web_settle

    if demo_guard.is_demo(memory_path):
        return
    report = design_reading.Report()
    try:
        ledger = await asyncio.to_thread(save_looks.offer, memory_path, report)
    except Exception as exc:
        logger.warning(f"Looks from saves failed: {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)
        return
    logger.info(f"Looks from saves: {report.written} made, {len(report.paths)} file(s)")
    if report.paths and (memory_path / ".git").exists():
        message = design_refs.commit_message(report.paths, action="added", subject="Looks from your saves",
                                             trigger="sleep/save-looks", day=datetime.now().date().isoformat())
        try:
            async with _lock:
                await asyncio.to_thread(web_settle.commit_sync, memory_path, message, report.paths)
        except Exception as exc:
            logger.warning(f"Looks from saves commit failed, undoing: {type(exc).__name__}")
            await asyncio.to_thread(web_lookup.restore, memory_path, report)
            return
    if ledger is not None:
        await asyncio.to_thread(save_looks.save_ledger, memory_path, ledger)


async def _look_read_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """G196 (owner 2026-12-05, `design_reading`): each saved look read once for what it does to the person looking, the
    moves that do it, why they work and what it says; at most `look_read_per_run` looks, on the person's engine's main
    model (a scheduled run on a plan only through ruling 4b's switch), from its words alone unless the picture switch
    is on. One commit (`Look readings <date>`, trigger `sleep/look-read`) under the model that read them: the records,
    the move files two looks share, the project pages a note named; a failed commit puts every file back. Never
    raises."""
    from api.services import agent_engine, design_reading, web_lookup, web_settle

    cycle_id = _state.cycle_id
    drain = _state.drain
    batch_id = f"{cycle_id}-looks" if (cycle_id and drain is not None) else cycle_id
    report = design_reading.Report()
    try:
        if drain is not None and batch_id:
            sleep_drain.register_batch(batch_id, drain)
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            await design_reading.run_tail(memory_path, settings, user_triggered=user_triggered, report=report)
    except Exception as exc:
        logger.warning(f"Look readings failed, undoing {report.written} look(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)
        return
    finally:
        if drain is not None and batch_id:
            sleep_drain.unregister_batch(batch_id)
    # Counts and enums only — never a title or a line.
    logger.info(f"Look readings: {report.looked} read, {report.written} written, skipped {report.skipped}"
                + (f" ({report.reason})" if report.reason else ""))
    if not report.paths or not (memory_path / ".git").exists():
        return
    message = web_settle.commit_message("Look readings", report.lines,
                                        authors=report.models or [report.engine or "agent"], engine=report.engine)
    try:
        async with _lock:
            await asyncio.to_thread(web_settle.commit_sync, memory_path, message, report.paths)
    except Exception as exc:
        logger.warning(f"Look readings commit failed, undoing {report.written} look(s): {type(exc).__name__}")
        await asyncio.to_thread(web_lookup.restore, memory_path, report)


async def _working_rules_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """G274 (goal 2): the rules the person gave assistants, as they hold now (`working_rules.run_tail`): the notes agents
    keep are read for the ones that hold in any folder and put together, on the person's own engine, only when one
    changed. Kept outside the bank; no page is written. Counts only in the log. Never raises."""
    from api.services import agent_engine, web_lookup, working_rules

    cycle_id = _state.cycle_id
    drain = _state.drain
    batch_id = f"{cycle_id}-rules" if (cycle_id and drain is not None) else cycle_id
    try:
        if drain is not None and batch_id:
            sleep_drain.register_batch(batch_id, drain)
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            report = await working_rules.run_tail(memory_path, settings, user_triggered=user_triggered)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Working rules failed: {type(exc).__name__}")
        return
    finally:
        if drain is not None and batch_id:
            sleep_drain.unregister_batch(batch_id)
    if report.calls or report.reason:
        logger.info(f"Working rules: {report.notes} notes, {report.read} read, {report.left} left, {report.rules} rules, "
                    f"{report.calls} calls" + (f" ({report.reason})" if report.reason else ""))


async def _group_suggest_safely(memory_path: Path, settings: Settings, *, user_triggered: bool) -> None:
    """G260 S6: Sleep suggests groups for his saves when enough have piled up with none of his groups, or when he asked
    (`group_suggest`): a cluster-stratified sample read in his words, on the person's engine (a scheduled run on a plan
    only through ruling 4b's switch), Looks as contact sheets to an engine that takes pictures. The answer is a suggestion
    kept outside the bank; nothing is written to his groups. Counts and enums only in the log. Never raises."""
    from api.services import agent_engine, group_suggest, web_lookup

    cycle_id = _state.cycle_id
    drain = _state.drain
    batch_id = f"{cycle_id}-groups" if (cycle_id and drain is not None) else cycle_id
    report = group_suggest.Report()
    try:
        if drain is not None and batch_id:
            sleep_drain.register_batch(batch_id, drain)
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            await group_suggest.run_tail(memory_path, settings, user_triggered=user_triggered, report=report)
    except Exception as exc:
        logger.warning(f"Group suggestion failed: {type(exc).__name__}")
        return
    finally:
        if drain is not None and batch_id:
            sleep_drain.unregister_batch(batch_id)
    if report.reason != "nothing":
        logger.info(f"Group suggestion: {report.sampled} sampled, {report.held_back} held back, {report.looks} looks, "
                    f"{report.groups} groups ({report.basis}), dropped {report.dropped}"
                    + (f" ({report.reason})" if report.reason else ""))


async def _group_sort_safely(memory_path: Path, settings: Settings, *, user_triggered: bool, no_model: bool) -> None:
    """G260 S7: Sleep sorts his saves into the groups he accepted (`group_sort`). The local vote (picture and words
    vectors, no model) runs on every exit; the engine's word vote only with an engine the person's setup allows and
    ``no_model`` false (a plan limit pauses it). Placements go through `saved_groups.sort_saves`, one action a night, his
    own moves never touched; at most one new-group question. Counts and enums only in the log. Never raises."""
    from api.services import agent_engine, group_sort, web_lookup

    cycle_id = _state.cycle_id
    drain = _state.drain
    batch_id = f"{cycle_id}-sort" if (cycle_id and drain is not None) else cycle_id
    report = group_sort.Report()
    try:
        if drain is not None and batch_id:
            sleep_drain.register_batch(batch_id, drain)
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            await group_sort.run_tail(memory_path, settings, user_triggered=user_triggered, no_model=no_model,
                                      report=report)
    except Exception as exc:
        logger.warning(f"Group sort failed: {type(exc).__name__}")
        return
    finally:
        if drain is not None and batch_id:
            sleep_drain.unregister_batch(batch_id)
    if report.reason not in ("no_groups", "demo") or report.candidates:
        logger.info(f"Group sort: {report.candidates} to sort, {report.engine_read} read by the engine in {report.batches} "
                    f"batches, {report.held_back} held back, placed {dict(report.placed)}, skipped {dict(report.skipped)}"
                    + (", one question" if report.question else "") + (f" ({report.reason})" if report.reason else ""))


async def _tend_inbox_safely(memory_path: Path, settings: Settings, episodes: list[dict], *, run_policy: bool,
                             engine: str | None, corrected: dict[str, str] | None = None,
                             batches: list[list[str]] | None = None):
    """Ruling 29 — Sleep tends the inbox (`inbox_tend`): what this batch's conversations answered in the person's own
    words, and (``run_policy``) the small stuff assumed. ``batches``: a whole run's conversations read at once
    (`run_finish`). Counts only in the log. The report, or ``None`` when it could not run. Never raises."""
    try:
        from api.services import inbox_tend

        report = await inbox_tend.tend(memory_path, settings, episodes=episodes, run_policy=run_policy,
                                       engine=engine, **({"corrected": corrected} if corrected else {}),
                                       **({"batches": batches} if batches else {}))
    except Exception as exc:  # noqa: BLE001 — tending never fails a batch that already committed
        logger.warning(f"Inbox tending skipped: {type(exc).__name__}: {exc}")
        return None
    _state.inbox_settled = report.settled
    if report.settled or report.read or report.judged:
        # Which rules settled, counts only (G98: the night `prose_compare` retires the old prose conflicts reads here).
        rules: dict[str, int] = {}
        for outcomes in report.by_kind.values():
            for outcome, n in outcomes.items():
                if outcome in inbox_tend.RULES:
                    rules[outcome] = rules.get(outcome, 0) + n
        logger.info(f"Inbox tending: {report.settled} settled, {report.read} read in conversations, "
                    f"{report.judged} duplicate pair(s) judged"
                    + (f", by rule {dict(sorted(rules.items()))}" if rules else "")
                    + (f", stopped ({report.stopped})" if report.stopped else ""))
    return report


async def _sensitive_review_safely(memory_path: Path) -> None:
    """G235: the one review of what may be sensitive, kept in step, plus (once per detector version) a look through the
    conversations already read, which writes nothing on them. Engine-free. One path-scoped `cicada` commit, an item dirty
    before it ran left alone. Counts only in the log. Never raises."""
    from api.services import sensitive_flags

    skip: frozenset[str] = frozenset()
    has_git = (memory_path / ".git").exists()
    try:
        if has_git:
            skip = await _dirty_paths(memory_path)
        await asyncio.to_thread(sensitive_flags.sweep_read, memory_path)
        report = await asyncio.to_thread(sensitive_flags.sync_review, memory_path, skip)
        if report.paths and has_git:
            async with _lock:
                await asyncio.to_thread(git_service.commit_touched_sync, memory_path,
                                        sensitive_flags.commit_message(report, date.today()), report.paths)
        if report.paths:
            logger.info(f"Sensitive review: {report.rows} conversation(s) waiting")
    except Exception as exc:
        logger.warning(f"Sensitive review skipped: {type(exc).__name__}")


@contextlib.asynccontextmanager
async def _question_line():
    """The tail's question steps on a run with a spending limit: their calls are the run's (counted into it) and held to
    its whole figure, whatever stage label they carry (`sleep_spend.QUESTIONS_SCOPE`). Without a limit, or outside a drain,
    nothing changes: the steps run in whatever scope they ran in."""
    from api.services import agent_engine, web_lookup

    drain, cycle_id = _state.drain, _state.cycle_id
    if drain is None or getattr(drain, "spend", None) is None or not cycle_id:
        yield
        return
    batch_id = f"{cycle_id}{sleep_spend.QUESTIONS_SCOPE}"
    calls = drain.calls
    sleep_drain.register_batch(batch_id, drain)
    try:
        with agent_engine.use_scope(web_lookup.scope_name(batch_id)):
            yield
    finally:
        sleep_drain.unregister_batch(batch_id)
        used = drain.question_steps if isinstance(drain.question_steps, dict) else {"calls": 0, "settled": 0}
        drain.question_steps = {**used, "calls": used["calls"] + max(0, drain.calls - calls)}


def _count_question_settled(n: int) -> None:
    """A question step settled ``n`` things on a run with a spending limit (counts only; `_question_line`)."""
    drain = _state.drain
    if n and drain is not None and getattr(drain, "spend", None) is not None:
        used = drain.question_steps if isinstance(drain.question_steps, dict) else {"calls": 0, "settled": 0}
        drain.question_steps = {**used, "settled": used["settled"] + int(n)}


async def _note_question_steps(memory_path: Path) -> None:
    """What the question steps used, said in counts in the log and on the run's record, when reading stopped to leave them room."""
    drain = _state.drain
    used = getattr(drain, "question_steps", None)
    if drain is None or not isinstance(used, dict) or not getattr(drain, "questions_run", False):
        return
    logger.info(f"Question steps under the spending limit: {used['calls']} call(s), {used['settled']} settled")
    try:
        from api.services import sleep_runs

        await asyncio.to_thread(sleep_runs.note_question_steps, memory_path, drain.drain_id,
                                calls=used["calls"], settled=used["settled"])
    except Exception as exc:  # noqa: BLE001 - a summary for Past nights, never worth failing a run
        logger.warning(f"run summary not written: {type(exc).__name__}")


async def _run_engine_independent_tail(
    memory_path: Path, settings: Settings, outcome: _StageOutcome, *, user_triggered: bool = True,
    skip_links: bool = False, engine_free: bool = False, questions: bool = False,
) -> None:
    """The work that never needed an LLM — on EVERY exit path.

    Spec §1: the abort was upside-down. With a non-empty queue and no engine,
    the Stage-1 abort ``return``ed before the logo warm-up and the connector
    poll, and the question refresh only ever ran in the zero-episode idle
    branch — so capturing more episodes made Sleep do strictly LESS work.

    Fix round 1, M3: the connector poll must stay UNCONDITIONAL for every
    path that never wrote anything — idle, a pre-flight probe abort, a
    total Stage-1 failure, or an exception raised in Stages 1-4 (all
    in-memory, nothing on disk yet) — exactly like the old idle branch did.
    ``_tree_is_clean`` is only consulted once ``_state.write_started`` is
    true and the cycle never committed: THAT is the one genuine risk H1
    exists for (Stage 5 wrote entity/inbox pages, then something failed
    before ``_finalize``). Gating every non-committed path on a clean tree
    — the bug this fixes — silently stopped the idle-cycle poll behind a
    false "the cycle left uncommitted writes" log line on a real bank with
    ANY unrelated dirty file (a direct Obsidian edit, a workflow this repo
    explicitly supports).

    G114 R5: the feed + calendar poll (``_poll_feeds_and_calendars_safely``)
    shares the connector poll's guarded branch — never the ``else`` — for
    the same reason the guard exists at all: ``feed_registry._commit_poll``
    and ``calendar_registry._commit_poll`` both commit through
    ``git_service.commit_changes``, i.e. ``git add -A``, so a poll that
    ingests on a half-written cycle would sweep the Sleep cycle's own
    uncommitted entity pages into a ``Feed poll`` / ``Calendar poll`` commit
    with no session provenance.

    G102: the link backfill (``_backfill_links_safely``) shares this branch
    for the same reason as the feed poll. Its own commit is scoped
    (``git_service.commit_paths``, never ``git add -A``), so it is not the
    sweeper — but it writes media pages, and on a half-written cycle those
    writes would sit on the dirty tree the NEXT ``_finalize`` sweeps under
    that cycle's model. ``user_triggered`` is threaded through only for the
    backfill's lazy engine resolution (R10): a scheduled cycle reaches a plan
    only through the person's switch — TODO.md rulings 4, 4c and 31.

    G133: ``_resolve_papers_safely`` shares this branch — it writes paper pages
    (scoped commits), and the fetch half is gated by
    ``CICADA_ALLOW_CONNECTOR_FETCH``. G134's ``_replay_wispr_todos_safely``
    does too: it writes the owner's page.

    G53: ``_refresh_state_safely`` runs FIRST and unconditionally — it
    commits only ``_state.md`` via ``commit_paths``, so it is safe on a dirty
    tree, and running it before the polls means their ``git add -A`` can
    never sweep a projection left dirty (a failed read-side commit, an older
    build) into a poll commit. Anything the polls or the question refresh
    change afterwards leaves the file one read behind (R2, disclosed) — the
    next ``GET /state`` regenerates and commits it as ``cicada``.

    G140: expiry (_expire_claims_safely) shares this branch — its commit is
    scoped, but on a half-written cycle it would stage Sleep's hunks on the
    same page.

    G141 PJ-6: the follow-up proposer (_propose_followups_safely) runs right
    after expiry — tonight's closed dues are then visible to it — and before
    any poll, whose `git add -A` would otherwise sweep its inbox files into a
    poll commit; its own commit is scoped and `cicada`-authored.

    G141 capture-side track (R-CS16): on a demo bank the outside-world steps
    are skipped; expiry, the follow-up proposer, the state refresh, logos and
    the question refresh still run.

    ``engine_free`` (G245, track C1): a scheduled night with nothing readable — every step that would ask a model
    (the same-name review, In short, a recording's read, the web check and light context, the link backfill, the
    books' model read) is skipped like a run stopped at its limit, so no engine starts and no plan is spent;
    expiry, the state refresh, the polls and the rest of the engine-free work run.
    """
    no_model = skip_links or engine_free
    # 2026-11-27: a run that stopped reading at its reading line on a key still runs the question steps, on their part of the
    # limit (``questions``); every other step that asks a model stays skipped, as at any limit.
    ask_questions = questions or not no_model
    why = "the run stopped at its limit" if skip_links else "nothing was read, so no engine started"
    # Ruling 80 (G246): first, so what it writes is committed before anything below sweeps the tree.
    await _return_unread_saves_safely(memory_path, outcome.unread_saves)
    await _refresh_state_safely(memory_path, settings)
    if outcome.committed or not _state.write_started or await _tree_is_clean(memory_path):
        # Final-review H1 is preserved: on the happy path this still runs
        # AFTER ``_finalize``'s commit, so the connectors' (and the feed /
        # calendar registries') ``git add -A`` finds a clean tree. On a cycle
        # that started writing and never committed, we only poll when the
        # tree is already clean anyway, so a partial Sleep write can never be
        # swept into a media/feed/calendar commit with no session provenance.
        # G140 Q-R7: expiry commits itself via commit_paths; first, so no poll's git add -A can sweep it.
        await _expire_claims_safely(memory_path)
        # G141 PJ-6: after expiry (the night's ends are visible), before any poll's `git add -A`.
        await _propose_followups_safely(memory_path)
        # G245: a "Not them" the person said, whose full name now has a page, is a refused pair before 74 / 74a / 74b look.
        await _arrival_refusals_safely(memory_path)
        # 2026-11-23: the people who share a first name that tonight's batches flagged, looked at again — before the
        # catch-up proposers (a pair joined here is never asked about there) and any poll's `git add -A`.
        if not ask_questions:
            logger.info(f"Same-name review skipped: {why}")
        else:
            async with _question_line():
                await _same_name_review_safely(memory_path, settings, user_triggered=user_triggered)
                # Ruling 74b (2026-11-24): a name held in full that the person's own words name as one with a short-name page.
                await _full_name_join_safely(memory_path, settings, user_triggered=user_triggered)
                # Ruling 74c (2026-11-24): a name that is plainly one person's page written two ways.
                await _typo_join_safely(memory_path, settings, user_triggered=user_triggered)
                # G209 (2026-12-22): two different names that may be one person or thing, among what changed tonight.
                await _two_names_safely(memory_path, settings, user_triggered=user_triggered)
                # Ruling 82 (2026-11-24): what those lanes left open, read again by the main model against the whole record.
                await _question_revisit_safely(memory_path, settings, user_triggered=user_triggered)
                # G148 (2026-11-25): a fact said about a part of a page, held under a label nobody said, lands on that page.
                await _described_landing_safely(memory_path, settings, user_triggered=user_triggered)
        # G21 (2026-11-24): two pages that go by one name; the engine-free half runs with no model too.
        async with _question_line():   # its model half (a night under the line) is held to the figure like the steps above
            await _alias_collisions_safely(memory_path, settings, user_triggered=user_triggered, no_model=no_model)
        # G245 (owner 2026-11-24): a first-name page and the person who newly appeared the same week — decided and reported
        # here (`arrival_join.LIVE` false writes nothing); a write is its own commit, before the rematches attach.
        async with _question_line():
            await _arrival_join_safely(memory_path, settings, user_triggered=user_triggered, no_model=no_model)
        # Vision item 10: "still?" and same-person questions for the catch-up, one shared budget per drain.
        await _catchup_questions_safely(memory_path)
        # Ruling 83 (2026-11-26): the question above that the conversation itself answers is filed, not asked (needs the model).
        if ask_questions:
            async with _question_line():
                await _which_one_read_safely(memory_path, settings, user_triggered=user_triggered)
            await _note_question_steps(memory_path)
        # G61 S3-a (D8): exact-match source -> its own page links, before any poll's `git add -A`.
        await _link_sources_safely(memory_path)
        # LinkedIn connections kept outside the bank, matched against tonight's pages — before any poll's `git add -A`.
        await _rematch_linkedin_safely(memory_path)
        # Contacts cards waiting outside the bank, matched against tonight's pages (owner ruling 2026-10-20) — the same slot.
        await _rematch_contacts_safely(memory_path)
        # G245: which commits an arrival join caused, recorded once both rematches have run.
        await _arrival_record_safely(memory_path)
        # Ruling 79 (b): the accounts the person follows, kept outside the bank, against tonight's pages — its own commit.
        await _rematch_follows_safely(memory_path)
        # G61 "Where to check" (ruling 36 D5): links already on the record proposed as sources — after the imports
        # above (a link they put on a page is not proposed again), before any poll's `git add -A`.
        await _where_to_check_safely(memory_path)
        # G235: before any poll's `git add -A`, so it cannot sweep this step's item.
        await _sensitive_review_safely(memory_path)
        # G191 (owner 2026-12-05): a link he saved for its design, or with a taste chip, becomes a look. By code, no
        # model, so before the model steps (and their reads see tonight's new looks).
        await _save_looks_safely(memory_path)
        # Ruling 48 part 5: In short for long, busy pages — a model call on the bank alone (nothing from outside), so a
        # demo bank gets it too; never past a run that stopped at the plan's limit.
        if no_model:
            logger.info(f"In short skipped: {why}")
        else:
            await _in_short_safely(memory_path, settings, user_triggered=user_triggered)
            # ROR-129 (owner 2026-12-02): facts with no class read for one, on a plan, by themselves.
            await _fact_classes_safely(memory_path, settings, user_triggered=user_triggered)
            # ROR-117 / ruling 68: an added recording's words read once for its page's Summary and Why it matters.
            await _media_read_safely(memory_path, settings, user_triggered=user_triggered)
            # G196 (owner 2026-12-05): a saved look read once for why it works and what it says.
            await _look_read_safely(memory_path, settings, user_triggered=user_triggered)
            # G274: the person's standing rules, from what agents noted; only when a note changed.
            await _working_rules_safely(memory_path, settings, user_triggered=user_triggered)
            # G260 S6: groups for his saves suggested in his words; a suggestion, never a write to his groups.
            await _group_suggest_safely(memory_path, settings, user_triggered=user_triggered)
        # G260 S7: his saves sorted into the groups he accepted. The local vote needs no model, so it runs on every exit;
        # the engine's word vote is skipped like the other model steps at a limit or on an idle night.
        await _group_sort_safely(memory_path, settings, user_triggered=user_triggered, no_model=no_model)
        from api.services import demo_guard

        if demo_guard.is_demo(memory_path):
            # G141 capture-side track (R-CS16): a demo bank's Sleep consolidates
            # its own made-up episodes but never takes in the outside world —
            # the connector credentials are machine-global, so a poll here would
            # pull the person's real saves into the demo.
            logger.info("demo bank: connector, feed/calendar, link-backfill, paper and Wispr to-do steps skipped")
        else:
            # G61 S3-b: before any poll's `git add -A`, so it cannot sweep this step's pages.
            await _site_sources_safely(memory_path)
            # G61, ruling 26: tracked sources re-checked (public pages only), before any poll's `git add -A`.
            await _source_refresh_safely(memory_path)
            # Owner ruling 2026-10-16: public-thing questions looked up and settled, before any poll's `git add -A`.
            if no_model:
                logger.info(f"web check and light context skipped: {why}")
            else:
                await _web_check_safely(memory_path, settings, user_triggered=user_triggered)
                # Owner ruling 44 (G121): public pages' world facts looked up and kept current, same slot.
                await _web_context_safely(memory_path, settings, user_triggered=user_triggered)
            await _poll_connectors_safely(memory_path)
            await _poll_feeds_and_calendars_safely(memory_path)
            if no_model:
                # A drain that stopped on the plan's limit, or passed the person's own: the backfill would meet the same one.
                logger.info(f"link backfill skipped: {why}")
            else:
                await _backfill_links_safely(memory_path, settings, user_triggered=user_triggered)
            await _resolve_papers_safely(memory_path)
            await _resolve_books_safely(memory_path, None if no_model else settings, user_triggered=user_triggered)
            await _replay_wispr_todos_safely(memory_path)
    else:
        logger.warning(
            "claim expiry, follow-ups, connector, feed/calendar, link-backfill, paper details and Wispr "
            "to-do steps skipped: this cycle "
            "wrote entity/inbox changes but never committed them, and the polls' "
            "own `git add -A` would absorb those uncommitted writes into a "
            "media/feed/calendar commit"
        )
    await _warm_logos_safely(memory_path)
    await _warm_previews_safely(memory_path)
    await _embed_indexed_episodes_safely(memory_path)
    if not outcome.questions_refreshed:
        # Staleness is a function of TIME, not of episodes: a cycle that never
        # reached Stage 5.56 must still escalate questions everyone stopped
        # talking about (and clear ones answered organically).
        await _refresh_questions_safely(memory_path, settings)
    # Last: after every commit the tail made, git's commit-graph covers tonight's history (derived, never a commit).
    await _commit_graph_safely(memory_path)


async def _index_without_model_safely(memory_path: Path, *, tail_only: bool = False) -> None:
    """Watch history and list saves are indexed, not consolidated (owner ruling 2026-10-18; ``history_index``).

    At the start of every run that holds the bank — a drain, a one-batch cycle, the scheduler's tail-only run — and
    before a drain freezes its ids: every queued index-only episode (a watched day, a month's summary, a save from a
    platform's saved list) is marked read, ``processed_by: index``, and each month of watch history gets its
    summary (``watch_history.rollup``), in ``cicada`` commits of at most ``COMMIT_STEP`` files. No model, no fetch.
    Files dirty before it ran are skipped (an uncommitted capture keeps its own author); they stay out of every
    model batch meanwhile (``history_index.waits_for_model``). A failed commit restores what it wrote. Never raises."""
    from api.services import history_index, notes_sync, watch_history

    # G234: first, and whatever the tree's state: a Notes episode that holds no text is a locked note's stub, retired
    # before anything is frozen so a run that starts ahead of the next sync reads none of it.
    await notes_sync.retire_stubs_safely(memory_path)
    skip: frozenset[str] = frozenset()
    has_git = (memory_path / ".git").exists()
    if has_git:
        try:
            skip = await _dirty_paths(memory_path)
        except Exception as exc:
            logger.warning(f"Indexing without a model skipped: tree status unreadable ({type(exc).__name__})")
            return
    # G245: a connector post written as the person's own words (`connector_text`) put right, in a commit of its own
    # BEFORE anything else this run writes, so HEAD holds the healed body and no later wake reads it as a revision.
    # Off (`connector_text.REPAIR`): it counts, logs and changes nothing.
    await _heal_connector_text_safely(memory_path, skip, has_git)
    await _mark_agent_turns_safely(memory_path, skip, has_git)
    try:
        retired = await asyncio.to_thread(history_index.retire, memory_path, skip=skip)
        months = await asyncio.to_thread(watch_history.rollup, memory_path, bank=memory_path.name)
    except Exception as exc:
        logger.warning(f"Indexing without a model failed: {type(exc).__name__}: {exc}")
        return
    # Ruling 62: an indexed save whose page a conversation lit since gets its one real read. After `retire`: a save that
    # just went in was checked by it. Its own failure never costs the commit below what `retire` wrote.
    woken: list[str] = []
    try:
        from api.services import saved_mentions

        woken = await asyncio.to_thread(saved_mentions.wake_lit, memory_path, at=episode_ids.utc_now_iso(), skip=skip)
    except Exception as exc:  # noqa: BLE001 - a later run wakes it
        logger.warning(f"Saved pages not checked for mentions: {type(exc).__name__}")
    joined: list[str] = []
    # G259: a save and a line of the person's own words that holds its link, whichever came first, are joined; the
    # line is the save's reason. No model. What is new since the bank's first join (older pairs: the backfill).
    try:
        from api.services import saved_join

        joined = await asyncio.to_thread(saved_join.join, memory_path, at=episode_ids.utc_now_iso(), skip=skip)
        if joined:
            logger.info(f"Saves joined to the person's own words: {len(joined)}")
        # Depth on mention (G245) for a save his words name: its post read, its video watched, by his own agent.
        asked = await asyncio.to_thread(saved_join.ask_deeper, memory_path)
        if asked:
            logger.info(f"Joined saves asked about: {len(asked)}")
    except Exception as exc:  # noqa: BLE001 - the next run joins it
        logger.warning(f"Saves not joined to the person's words: {type(exc).__name__}")
    # Ruling 80 (G246): once a local day a fixed number of the pile (older saves, a bulk, a save received long after it was
    # saved) is released for this run to read, newest first, after his conversations. Never on a run that reads nothing.
    turns = history_index.Turns()
    if not tail_only:
        try:
            turns = await asyncio.to_thread(history_index.take_turns, memory_path, skip=skip)
        except Exception as exc:  # noqa: BLE001 - the pile waits one more night
            logger.warning(f"Saves not released from the pile: {type(exc).__name__}")
        if turns.released or turns.emptied:
            logger.info(f"Saves released from the pile: {len(turns.released)} to read tonight "
                        f"({turns.pile - len(turns.released) - len(turns.emptied)} still waiting their turn), "
                        f"{len(turns.emptied)} with nothing to read")
    paths = sorted(set(retired.paths) | {p for p in [*months.paths, *woken, *joined, *turns.paths] if p not in skip})
    if retired.paths or months.created or months.updated:
        logger.info(f"Indexed without a model: {len(retired.paths)} queued episode(s) marked read "
                    f"({dict(sorted(retired.by_kind.items()))}), {months.created} month summary(ies) written, "
                    f"{months.updated} updated")
    if not paths or not has_git:
        return
    step = max(1, history_index.COMMIT_STEP)
    chunks = [paths[i:i + step] for i in range(0, len(paths), step)]
    today = date.today().isoformat()
    queued = frozenset({*retired.queued, *woken, *turns.released})
    for n, chunk in enumerate(chunks, start=1):
        try:
            async with _lock:
                await git_service.commit_paths(
                    memory_path, history_index.commit_message(chunk, today, part=n, parts=len(chunks), queued=queued),
                    chunk)
        except Exception as exc:
            rest = [p for c in chunks[n - 1:] for p in c]
            logger.warning(f"Indexing commit failed, restoring {len(rest)} file(s): {type(exc).__name__}: {exc}")
            await asyncio.to_thread(history_index.restore, memory_path, rest)
            return


async def _return_unread_saves_safely(memory_path: Path, ids: list[str]) -> None:
    """Ruling 80 (G246): a night that ended at a line the person set, with only the day's released saves left, puts those
    back in the pile — ``processed: true, processed_by: index``, the day's stamp kept so the number is not spent twice
    — in ``cicada`` commits of their own. The run is finished and no pause is left, so tomorrow's schedule is free. A
    failed commit restores what it wrote. Never raises."""
    if not ids:
        return
    from api.services import history_index

    try:
        skip: frozenset[str] = frozenset()
        has_git = (memory_path / ".git").exists()
        if has_git:
            skip = await _dirty_paths(memory_path)
        paths = await asyncio.to_thread(history_index.return_to_pile, memory_path, ids, skip=skip)
    except Exception as exc:  # noqa: BLE001 - they stay waiting; a later night reads or returns them
        logger.warning(f"Saves not put back in the pile: {type(exc).__name__}")
        return
    logger.info(f"The night ended at its line with only saves left: {len(paths)} put back in the pile")
    if not paths or not has_git:
        return
    today = date.today().isoformat()
    step = max(1, history_index.COMMIT_STEP)
    chunks = [paths[i:i + step] for i in range(0, len(paths), step)]
    for n, chunk in enumerate(chunks, start=1):
        try:
            async with _lock:
                await git_service.commit_paths(
                    memory_path, history_index.commit_message(chunk, today, part=n, parts=len(chunks)), chunk)
        except Exception as exc:  # noqa: BLE001
            rest = [p for c in chunks[n - 1:] for p in c]
            logger.warning(f"Returning saves to the pile failed to commit, restoring {len(rest)} file(s): {type(exc).__name__}")
            await asyncio.to_thread(history_index.restore, memory_path, rest)
            return


async def _heal_connector_text_safely(memory_path: Path, skip: frozenset[str], has_git: bool) -> None:
    """The step above: ``connector_text.repair`` and its own commit. Never raises; a failed commit restores the files."""
    from api.services import connector_text, history_index

    try:
        fixed = await asyncio.to_thread(connector_text.repair, memory_path, skip=skip)
    except Exception as exc:  # noqa: BLE001 - the repair is a courtesy; the run goes on without it
        logger.warning(f"Connector text repair failed: {type(exc).__name__}")
        return
    if fixed.paths:
        logger.info(f"Connector posts written as the person's words: {fixed.counts()}")
    if not fixed.changed or not has_git:
        return
    today = date.today().isoformat()
    step = max(1, history_index.COMMIT_STEP)
    chunks = [fixed.changed[i:i + step] for i in range(0, len(fixed.changed), step)]
    for n, chunk in enumerate(chunks, start=1):
        try:
            async with _lock:
                await git_service.commit_paths(
                    memory_path, connector_text.commit_message(chunk, today, part=n, parts=len(chunks)), chunk)
        except Exception as exc:  # noqa: BLE001
            rest = [p for c in chunks[n - 1:] for p in c]
            logger.warning(f"Connector text commit failed, restoring {len(rest)} file(s): {type(exc).__name__}")
            await asyncio.to_thread(history_index.restore, memory_path, rest)
            return


async def _mark_agent_turns_safely(memory_path: Path, skip: frozenset[str], has_git: bool) -> None:
    """``who_typed.mark`` and its own commit, before anything is read: a turn another agent typed is never the person's
    words. Never raises; a failed commit restores the files."""
    from api.services import history_index, who_typed

    try:
        changed = await asyncio.to_thread(who_typed.mark, memory_path, skip=skip)
    except Exception as exc:  # noqa: BLE001 - the run goes on; what was marked before stays marked
        logger.warning(f"Marking the turns agents typed failed: {type(exc).__name__}")
        return
    if not changed:
        return
    logger.info(f"Turns another agent typed: marked in {len(changed)} session(s)")
    if not has_git:
        return
    today = date.today().isoformat()
    step = max(1, history_index.COMMIT_STEP)
    chunks = [changed[i:i + step] for i in range(0, len(changed), step)]
    for n, chunk in enumerate(chunks, start=1):
        try:
            async with _lock:
                await git_service.commit_paths(
                    memory_path, who_typed.commit_message(chunk, today, part=n, parts=len(chunks)), chunk)
        except Exception as exc:  # noqa: BLE001
            rest = [p for c in chunks[n - 1:] for p in c]
            logger.warning(f"Agent-turn marks not committed, restoring {len(rest)} file(s): {type(exc).__name__}")
            await asyncio.to_thread(history_index.restore, memory_path, rest)
            return


async def _embed_indexed_episodes_safely(memory_path: Path) -> None:
    """The vector half of "indexed, not consolidated" (owner ruling 2026-10-18): an index-only episode (a watched day,
    a month's summary, a list save) never reaches a model batch, whose end is where the episode vectors are synced —
    so the tail syncs them when one was written after the vector index last was. Incremental by content hash (only
    the new passages are embedded), with the model the table already holds (``defer_model_switch``). No git, no model
    call. Never raises.

    Ruling 62: a bare save's page (``media``) is found by meaning too, and no batch may ever come to sync it: a page
    written after the last sync is embedded here, also incrementally."""
    from api.services import history_index, vector_index

    db = memory_path / vector_index.INDEX_DB_FILE
    stamps = []
    for p in (db, db.with_name(db.name + "-wal")):
        try:
            stamps.append(p.stat().st_mtime_ns)
        except OSError:
            continue
    # Ruling 62: with nothing but saved links in a bank, no batch ever makes the first sync: this one may.
    since = max(stamps) if stamps else 0

    def sync() -> None:
        episodes = any(f.mtime_ns > since and (history_index.is_index_only(f.frontmatter) or history_index.not_read(f.frontmatter))
                       for f in bank_index.files(memory_path, "episodes"))
        pages = any(f.mtime_ns > since and (f.frontmatter or {}).get("type") == "media"
                    for f in bank_index.files(memory_path, "entities"))
        if not episodes and not pages:
            return
        indexer = vector_index.SqliteVecIndexer(memory_path, defer_model_switch=True)
        if episodes:
            indexer.index_episodes()
        if pages:
            indexer.index_entities()

    try:
        await asyncio.to_thread(sync)
    except Exception as exc:  # noqa: BLE001 — a derived index is rebuilt, never a reason for a run to fail
        logger.warning(f"Episode vectors for indexed history not synced: {type(exc).__name__}")


async def _flush_pending_commits_safely(memory_path: Path) -> None:
    """F2-back R-B5: land the folder, paper and Wispr commits git refused, under
    their own authors, BEFORE any stage writes — `_finalize`'s `git add -A` is
    the writer that would otherwise sweep them under this cycle's model (the
    G85 smear). Deterministic; never fatal."""
    try:
        from api.services import folder_source

        landed = await folder_source.flush_pending_commits(memory_path)
        if landed:
            logger.info(f"Landed {landed} kept commit(s) before the cycle")
    except Exception as e:
        logger.warning(f"Kept commits not landed: {type(e).__name__}: {e}")


def _hold_awake_if_chosen(settings: Settings, cycle_id: str) -> None:
    """G243: the person's Caffeinate switch. Never fails a run. Reads the machine's power (two short commands), so the
    run calls it off the event loop."""
    try:
        from api.services import keep_awake

        if keep_awake.switch_on(settings):
            keep_awake.acquire(cycle_id)
    except Exception as e:  # noqa: BLE001
        logger.warning("keep-awake: not held (%s)", type(e).__name__)


async def run(settings: Settings, cycle_id: str, *, user_triggered: bool = True, drain: bool = False,
              continue_from: dict | None = None, only_ids: list[str] | None = None,
              tail_only: bool = False, catch_up_for: str | None = None, engine_free: bool = False) -> None:
    """Execute the 5-stage Sleep cycle pipeline.

    ``catch_up_for`` (owner 2026-10-19): only ``sleep_catch_up`` passes it — the scheduled time the Mac slept or was
    off through, as an aware ISO stamp. The run's summary keeps it so Past nights says the run caught up that time.

    ``tail_only`` (the scheduler, while a run is paused): read nothing — the paused run is
    the person's to continue or end — but still run the engine-free tail (the state refresh,
    claim expiry, follow-ups, the polls, the link backfill), so a pause never stops them.
    The paused run's in-memory state (``_state.drain``) is left as it was.

    ``engine_free`` (G245, track C1; only ``sleep_catch_up`` passes it): a scheduled time with nothing readable still
    gets the tail, so the polls and the upkeep never wait on a night with something to read. It implies
    ``tail_only`` (nothing is read, no run is recorded) and skips every tail step that would ask a model, so no
    engine starts and no plan is spent.

    ``continue_from`` (Sleep page v5): a paused run's record (``sleep_paused``) — the
    drain resumes it under the same run id with its counters carried. ``only_ids``:
    the drain's frozen list is exactly these ids (Retry on parked conversations).
    Only ``routers/sleep.py`` (a person's Continue) and ``sleep_autocontinue`` (the
    opt-in switch, TODO ruling 15) may pass ``continue_from``.

    ``drain`` ("Consolidate reads everything", owner 2026-09-29): the run
    freezes the ids waiting now and reads them all, in batches of
    ``sleep_max_episodes_per_cycle``, each filed and committed before the next
    (``_drain``). ``True`` for every person-started path (``POST /sleep/trigger``,
    Continue, Retry), for the opt-in auto-continue (TODO ruling 15) and for both
    scheduler entry points (TODO ruling 16) — scheduled runs are kept off plans by
    ``user_triggered=False``, not by one batch; the one exception, an explicit
    ``CICADA_LLM_MODE=agent|codex`` pin, makes the scheduler pass ``False``
    (``engine_select.scheduled_plan_pin``). ``False`` (the default) is the
    one-batch cycle as it always was.

    ``user_triggered`` (fix round 1, H1/H2): ``True`` for ``POST
    /sleep/trigger`` (a human pressing Run — the default, so every existing
    call site, test included, is unaffected), ``False`` for the nightly cron
    (``sleep_scheduler._run_if_idle``). Threaded down to
    ``engine_select.resolve_llm_mode`` so a scheduled cycle can never select
    the agent rung even with the Claude card's "Use for Sleep" toggle on —
    spec §7's trigger scope, and what `Copy.sleepEngineExplainer` promises.
    """
    global _state

    tail_only = tail_only or engine_free

    # G181 phase 3: a client's click may start this run inside its request; nothing Sleep writes is that device's.
    from api.services import device_context

    device_context.clear()

    # G132 phase 2 (ruling 51a): Sleep runs only on the home. A home that is handing off (or handed off) starts no
    # run — scheduled, caught up or pressed — and lets go of a slot a trigger reserved.
    from api.services import home_move

    if home_move.sleep_closed():
        if _state.cycle_id == cycle_id and _state.status == "running":
            _state.status = "idle"
            _state.writing = False
        logger.info("Sleep: not started, this computer's memory is moving to another computer")
        return

    # Sleep control (Devin PR #27 round 1, finding 2): if `reserve_cycle`
    # already claimed this EXACT cycle_id (the synchronous trigger-time
    # reservation that closes the "background task hasn't started yet"
    # cancel-miss window — see that function's own docstring), a cancel
    # accepted during that window must survive into this run. Every OTHER
    # caller — the cron scheduler, a test calling `run()` directly with no
    # prior reservation — never reserved anything for this cycle_id, so
    # `cancel_requested` still gets the clean reset every other per-cycle
    # field below gets; only a matching, already-reserved cycle_id is
    # preserved, so a stray flag left over from some unrelated cycle can
    # never leak into a fresh one that never asked for it.
    reserved_here = _state.cycle_id == cycle_id and _state.status == "running"
    preserved_cancel_requested = _state.cancel_requested if reserved_here else False

    _state.status = "running"
    _state.cycle_id = cycle_id
    if home_move.writes_closed():
        # Review of #569: a move closed the doors between the check above and the slot taken here — the move parks
        # what it sees running and waits out admission, so a run must never start behind it: let go at once.
        _state.status = "idle"
        _state.writing = False
        logger.info("Sleep: not started, this computer's memory is moving to another computer")
        return
    _state.started_at = datetime.now().isoformat()
    _state.started_monotonic = time.monotonic()
    _state.progress = "Starting..."
    _state.error = None
    _state.index_warning = None
    # Reset structured metrics at the top of every run so the Sleep dashboard
    # doesn't show stale counts from a previous cycle.
    _reset_batch_counters()
    _state.episodes_total = 0
    _state.last_engine = None
    _state.engine_detail = None
    if not tail_only:
        _state.drain = None
    _state.drain_run = drain and not tail_only
    sleep_update.forget()
    _state.tail_only = tail_only
    _state.writing = True   # the run's start flushes pending commits; `_drain` opens the window per batch
    # Sleep control: `cancelled` (the OUTPUT flag) always starts fresh — we
    # haven't finished anything yet. `cancel_requested` (the INPUT flag)
    # restores whatever `reserve_cycle` accepted for THIS cycle_id above,
    # rather than the unconditional False every other per-cycle field gets.
    # `episode_cap`/`episodes_queued` are set for real once `_run_stages`
    # loads the queue; zeroed here so a request racing the very start of a
    # cycle never reads stale numbers from the previous one.
    _state.cancel_requested = preserved_cancel_requested
    _state.cancelled = False
    _state.cancelled_at_monotonic = None
    _state.episode_cap = 0
    _state.episodes_queued = 0
    _state.queue_by_origin = {}
    _state.read_by_origin = {}

    memory_path = settings.memory_path

    # G74(a) — the models-used ledger is process-global still (L4, Task 4
    # review, handed to Task 5 — a disclosed, accepted same-alias limitation,
    # see agent_engine._MODELS_USED). The throttle breaker is NOT: Devin PR
    # #25 round 1, finding 1 — a concurrent Ask/MCP call that also routes
    # through the agent rung used to trip the SAME process-global breaker
    # Sleep's Stage 1 checked, aborting an unrelated cycle for a throttle it
    # never itself hit. This cycle now runs inside its own breaker scope
    # (`agent_engine.use_scope`), keyed by ``cycle_id`` — a value nothing else
    # in the process can ever collide with — so a throttle discovered inside
    # this cycle can only ever stop THIS cycle, and a throttle discovered by
    # a concurrent Ask/MCP call (which never enters this scope) can never
    # abort it. No explicit `reset_breaker()` needed at cycle start any more:
    # a fresh `cycle_id` means a fresh, never-tripped scope, and `use_scope`
    # purges its own scope's entry on exit regardless.
    from api.services import agent_engine
    agent_engine.reset_models_used()

    outcome = _StageOutcome()
    pages = contextlib.ExitStack()   # the drain's page cache: open until its full pass has checked it
    window_refused = False
    try:
        await asyncio.to_thread(_hold_awake_if_chosen, settings, cycle_id)
        # status/writing are set above; no page is read, flushed or committed before writers are out.
        if not await _open_window(memory_path):
            window_refused = True
            notice = None
            if not user_triggered and not tail_only and continue_from is None:
                notice = _note_scheduled_refusal(memory_path, catch_up_for)
            # A recorded refusal is a notice the status derives (`sleep_catch_up.refusal`), not an error (2026-11-26).
            _state.error = None if notice else WINDOW_BUSY
            _state.progress = notice or f"Paused: {WINDOW_BUSY}"
            logger.warning("Sleep did not start: a write admitted before it still held the bank")
        else:
            if not tail_only:
                # A run that reads covers a scheduled time that came before it (`sleep_catch_up`'s "a run happened
                # since") — stamped once the window is open, never for a run the window refused: that read nothing, and
                # a scheduled one is tried again (`sleep_catch_up.note_refused`).
                from api.services import sleep_catch_up

                sleep_catch_up.note_run_started(memory_path)
                sleep_catch_up.clear_refused(memory_path)
            await _flush_pending_commits_safely(memory_path)
            await _write_owed_facts_safely(memory_path, settings)
            # Owner ruling 2026-10-18: before anything is frozen, what is only ever looked up is marked read.
            await _index_without_model_safely(memory_path, tail_only=tail_only)
        if window_refused:
            pass
        elif tail_only:
            _state.progress = "Tidying up while your run is paused"
        elif drain:
            # Every page parsed once per version of it for the whole run, not once a batch (speed win 1, 2026-12-22).
            pages.enter_context(markdown_parser.page_cache(memory_path, run_long=True))
            outcome = await _drain(settings, cycle_id, memory_path, user_triggered=user_triggered,
                                   continue_from=continue_from, only_ids=only_ids,
                                   **({"catch_up_for": catch_up_for} if catch_up_for else {}))
        else:
            outcome = await _run_batch(settings, cycle_id, memory_path, user_triggered=user_triggered)
    except Exception as e:
        _state.progress = f"Failed: {e}"
        _state.error = f"{type(e).__name__}: {e}"
        if not tail_only and _state.drain is not None and _state.drain.stop is None:
            _state.drain.stop = sleep_drain.DrainStop("error", _state.error)
            # An unexpected raise outside a batch is a failed run, not a paused one: nothing to continue.
            try:
                from api.services import sleep_paused

                sleep_paused.clear(memory_path)
                _record_leg(_state.drain, memory_path, "failed", stop=_state.drain.stop)
            except Exception:  # noqa: BLE001
                pass
        logger.error(f"Sleep cycle failed: {e}")
        logger.exception("Full traceback:")
    finally:
        from api.services import cycle_usage, keep_awake
        cycle_usage.discard(cycle_id)  # bounded: a cycle that never finalized frees its windows
        # Spec §1: this runs on EVERY exit path — idle, aborted before Stage
        # 1, aborted after Stage 1, raised, or fully completed — so capturing
        # more episodes can never make Sleep do less of the LLM-free work.
        #
        # Fix round 1, L2: `_state.status = "idle"` gets its OWN `finally`
        # rather than sitting after the tail's awaits. The tail's three
        # helpers each swallow their own exceptions, but if the tail itself
        # ever raised (today only a `CancelledError` could reach here), the
        # old ordering would strand `status` at "running" forever — both
        # `POST /sleep/trigger` and the scheduler refuse to start a new cycle
        # while `status == "running"`, so every later cycle would be silently
        # refused with no way to recover short of restarting the process.
        try:
            if outcome.for_update:
                # Not the run's end: its upkeep and its full passes run once, when it has gone on and is over.
                logger.info("Sleep stopped between two steps to let an update in")
            # The tail's commits sweep with `git add -A`: a hold, like a plain cycle — and never past a holder.
            elif window_refused or not await _open_window(memory_path):
                logger.warning("Sleep's engine-free tail skipped: a write admitted before it still held the bank")
            else:
                await _audit_edges_safely(memory_path, settings, committed=outcome.committed)
                pages.close()   # freed before the tail
                await _run_engine_independent_tail(
                    memory_path, settings, outcome, user_triggered=user_triggered,
                    # Only a drain stopped at the plan's limit passes this; the call
                    # stays the plain one otherwise, exactly as before.
                    **({"skip_links": True} if outcome.skip_links else {}),
                    **({"engine_free": True} if engine_free else {}),
                    **({"questions": True} if outcome.questions else {}),
                )
                _state.writing = False   # the pages are written; what follows only rebuilds what is derived
            if not outcome.for_update:
                await _audit_touched_safely(memory_path)
        finally:
            pages.close()
            if outcome.for_update:
                sleep_update.stopped(memory_path)
                await asyncio.to_thread(sleep_update.hold_awake, settings, memory_path)   # before this run's own goes
            keep_awake.release(cycle_id)  # G243: after the tail, on every exit path; it also dies with this process
            _state.status = "idle"
            _state.finished_monotonic = time.monotonic()
            _state.writing = False
            _state.tail_only = False
            # The run is over whichever way it ended (a raise outside a batch
            # included): release the bank guard and close the drain's own flag.
            _state.drain_run = False
            if _state.drain is not None:
                _state.drain.active = False
                if _state.drain.ended_mono is None:
                    _state.drain.ended_mono = time.monotonic()
            sleep_update.forget()
            if not outcome.for_update:   # they would only be cut by the restart; the run's own end starts them
                _start_what_waited(settings, memory_path, user_triggered=user_triggered)


def _start_what_waited(settings: Settings, memory_path: Path, *, user_triggered: bool) -> None:
    """What gave way to a run starts when it is over, each on its own thread. Never raises."""
    # A search-model change waits for Sleep to end: the background re-embed starts now if one is due.
    try:
        from api.services import embedding_models

        embedding_models.start_reindex_if_needed(memory_path, settings)
    except Exception as e:  # noqa: BLE001 — never a reason for a run to fail
        logger.debug(f"re-embed check skipped: {type(e).__name__}")
    # The picture index gave way to this run (or a picture arrived during it): it goes on now.
    try:
        from api.services import image_index

        image_index.start_refresh(memory_path, delay_s=image_index.SETTLE_S)
    except Exception as e:  # noqa: BLE001 — never a reason for a run to fail
        logger.debug(f"picture refresh skipped: {type(e).__name__}")
    try:
        from api.services import media_pages

        media_pages.start_sync(memory_path, delay_s=media_pages.SETTLE_S)   # pages that waited for this run
    except Exception as e:  # noqa: BLE001 — never a reason for a run to fail
        logger.debug(f"media pages skipped: {type(e).__name__}")
    try:
        # Ruling 84: Cicada's own agent works a few open questions, after the window, on its own thread.
        from api.services import harness_questions

        harness_questions.start_run(memory_path, settings, user_triggered=user_triggered)
    except Exception as e:  # noqa: BLE001 — never a reason for a run to fail
        logger.debug(f"harness agent skipped: {type(e).__name__}")
    try:
        # G246 (ruling 81): the saves this run filed may have made a list's first item; its page is made in the
        # writer's own commit once the window is open (a no-op before the flip, on a replica and on a demo bank).
        from api.services import list_pages

        list_pages.start_sync(memory_path, delay_s=list_pages.SETTLE_S)
    except Exception as e:  # noqa: BLE001 — never a reason for a run to fail
        logger.debug(f"list pages skipped: {type(e).__name__}")


def _reset_batch_counters() -> None:
    """Zero the counters ONE batch (a plain cycle is one) owns — everything a
    ``sleep_run`` ledger row carries plus the live Stage-1 tick and the
    write-started flag. Left alone on purpose: the cancel flags, the origin
    dicts, ``error`` and the engine fields, which belong to the whole run."""
    _state.stage = 0
    _state.batch_total = 0
    _state.stage1_progress = 0
    _state.entities_created = 0
    _state.entities_updated = 0
    _state.relationships_created = 0
    _state.skills_detected = 0
    _state.episodes_processed = 0
    _state.episodes_requeued = 0
    _state.questions_refreshed = 0
    _state.organic_resolutions = 0
    _state.claims_page_less = 0
    _state.subjects_page_less = 0
    _state.claims_held = 0
    _state.claims_released = 0
    _state.claims_hold_capped = 0
    _state.claims_waiting = 0
    _state.saves_folded = 0
    _state.saves_closed = 0
    _state.saves_held_capped = 0
    _state.saves_names_held = 0
    _state.decay_nudges_deferred = 0
    _state.decay_nudges_refreshed = 0
    _state.inbox_settled = 0
    _state.revision_cascade = None
    _state.corrections_batch = None
    _state.held_prose_dropped = 0
    _state.prose_deferred = 0
    _state.write_started = False


#: Said on the Sleep page when a correction's follow-up steps failed: the facts are right, a page's text may not be.
UNCORRECTED = ("A conversation you changed was read and its facts corrected, but the text of a page about it may still say "
               "the old version.")


async def _write_owed_facts_safely(memory_path: Path, settings: Settings) -> None:
    """G286: what an earlier run read and could not write goes onto the pages before this run reads anything, in its own
    commit under the models that read it. No model is asked, so it runs on every run that holds the bank. Never raises: what
    still cannot be written stays owed, and the Sleep page says so."""
    if not facts_owed.path(memory_path).exists():
        return
    has_git = (memory_path / ".git").exists()
    try:
        before = await _dirty_paths(memory_path) if has_git else frozenset()
        done = await asyncio.to_thread(facts_owed.pay, memory_path, settings)
        await asyncio.to_thread(_refresh_views, memory_path, settings)
        if has_git:
            after = await _dirty_paths(memory_path)
            # A run that died or could not commit left its own pages in the tree: they land here, as its commit would have.
            paths = sorted(after if done.sweep else (after - before) | (after & {facts_owed.FILE}))
            merged = {k: list(dict.fromkeys(v for t in done.trailers for v in t.get(k) or ())) for k in ("authors", "sessions")}
            message = git_service.build_commit_message(
                f"Sleep: written late {date.today()}",
                [f"{p}: updated (source: n/a, trigger: {_infer_trigger_for_path(p)})" for p in paths], **merged,
                engine=next((t["engine"] for t in done.trailers if t.get("engine")), None))
            async with _lock:
                if done.sweep:
                    await git_service.commit_changes(memory_path, message)
                else:
                    await git_service.commit_paths(memory_path, message, paths)
        logger.info(f"Owed facts: {done.paid} batch(es) written, {done.owed} still owed")
    except Exception as e:  # noqa: BLE001 - the file still holds what is owed
        logger.error(f"Owed facts not written: {type(e).__name__}: {e}")
    _state.index_warning = await asyncio.to_thread(facts_owed.sentence, memory_path)


def _refresh_views(memory_path: Path, settings: Settings) -> None:
    """The derived views Stage 5 rebuilds after its claims, for claims written outside a batch. Each can be rebuilt."""
    from api.services import graph_builder, hub_builder, search_index

    for step in (lambda: hub_builder.regenerate_hubs_and_index(memory_path, settings),
                 lambda: graph_builder.regenerate_edges_from_claims(memory_path),
                 lambda: _sync_vector_indexes(memory_path), lambda: search_index.refresh(memory_path)):
        try:
            step()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"A view was not refreshed: {type(e).__name__}")


async def _run_batch(
    settings: Settings, batch_cycle_id: str, memory_path: Path, *, user_triggered: bool,
    batch: BatchPlan | None = None,
) -> _StageOutcome:
    """One pass of the pipeline in its own breaker scope: a whole plain cycle
    (``batch is None``, exceptions propagate to ``run`` exactly as before) or one
    batch of a drain.

    A batch is a cycle in every way the ledger cares about: its own id (so
    ``cycle_usage`` brackets and attributes exactly its calls), its own breaker
    scope (a throttle in batch 2 is not a stale trip in batch 3), its own models
    ledger (its commit's ``Cicada-Author`` names the models IT used), its own
    clock. A drain's batch never raises: an exception is classified into a stop
    the loop reads, with the plan breaker and its reset time captured before the
    scope's exit purges them.
    """
    from api.services import agent_engine, cycle_usage

    _state.batch_started_monotonic = time.monotonic()
    batch_mark = machine_state.mark()
    if batch is not None:
        agent_engine.reset_models_used()
        if batch.ds is not None:
            sleep_drain.register_batch(batch_cycle_id, batch.ds)   # its calls count toward the drain
    try:
        # One batch's page reads are served from a stat-checked cache (2026-10-16 perf): freed when the batch ends,
        # dropped on every write and on every admitted writer's release (`markdown_parser.page_cache`).
        # The tail (5.5-5.7) reads each page once per version of it, across batches (`tail_reads`), and so does Stage 5.56's
        # claim load (`claim_reads`); a drain's batches share the page cache too (`run`). A plain cycle reads every page
        # afresh, a drain checks them all once at its end (`_audit_edges_safely`): a page changed with no stamp moving is
        # found the same night.
        full = tail_reads.full_read() if batch is None else contextlib.nullcontext()
        full_claims = claim_reads.full_read() if batch is None else contextlib.nullcontext()
        with agent_engine.use_scope(f"sleep:{batch_cycle_id}"), markdown_parser.page_cache(memory_path), full, \
                full_claims:
            try:
                outcome = await _run_stages(
                    settings, batch_cycle_id, memory_path, user_triggered=user_triggered,
                    **({} if batch is None else {"batch": batch}),
                )
            except Exception as exc:
                if batch is None:
                    raise
                stop = sleep_drain.classify(
                    exc, agent_engine.breaker_reason(), agent_engine.breaker_resets_at(),
                    agent_engine.breaker_kind())
                if stop.reason != "plan_limit" and not _state.write_started and not agent_engine.breaker_reason():
                    # A later stage's call lost the network: nothing is on disk yet, so the batch is read again
                    # once the network is back, like a Stage 1 read that lost it.
                    cause = _offline_cause(exc, batch_mark)
                    if cause is not None:
                        stop = sleep_drain.offline_stop(cause)
                if stop.transient:
                    logger.warning(f"Sleep batch {batch_cycle_id} paused: {stop.sentence}")
                elif stop.reason != "plan_limit":
                    logger.error(f"Sleep batch {batch_cycle_id} failed: {exc}")
                    logger.exception("Full traceback:")
                return _StageOutcome(raised=exc, stop=stop)
            if batch is not None:
                if outcome.stop is None and _state.cancelled and not outcome.committed:
                    outcome.stop = sleep_drain.DrainStop("cancelled")   # `_cycle_cancelled` raised the flag
                outcome.breaker = agent_engine.breaker_reason()
                outcome.breaker_resets_at = agent_engine.breaker_resets_at()
                outcome.breaker_kind = agent_engine.breaker_kind()
            return outcome
    finally:
        if batch is not None:
            cycle_usage.discard(batch_cycle_id)  # bounded: a batch that never finalized frees its windows
            sleep_drain.unregister_batch(batch_cycle_id)


def _apply_drain_stop(ds: "sleep_drain.DrainState", stop: "sleep_drain.DrainStop") -> None:
    """Turn a stop into what the status route shows. A plan limit, the reserve line,
    a transient engine interruption and a cancel are pauses, not failures (no
    ``error``); an unusable engine, a moved bank and anything unexpected still
    carry the diagnostic error of a failed cycle."""
    ds.stop = stop
    ds.finished = False
    where = (f"Stopped after batch {ds.committed_batches} of {ds.batches}. "
             if ds.committed_batches else "")
    if stop.reason in ("plan_limit", "reserve") or stop.transient:
        _state.error = None
        _state.engine_detail = stop.sentence or _state.engine_detail
        _state.progress = f"{where}{stop.sentence}".strip() or "Stopped at the plan's limit"
        _state.cancel_requested = False
    elif stop.reason == "update":
        _state.error = None
        _state.progress = f"{where}{stop.sentence}"
        _state.cancel_requested = False
    elif stop.reason == "cancelled":
        _state.error = None
        _state.cancelled = True
        _state.cancelled_at_monotonic = time.monotonic()
        _state.cancel_requested = False
        _state.progress = (
            f"Cancelled: {ds.filed} of {ds.frozen} filed; the rest stay queued for the next Consolidate"
        )
    else:
        message = stop.sentence or "Sleep stopped"
        _state.error = _state.error or message
        _state.progress = f"Failed: {message}"


def _sample_owner(ds: "sleep_drain.DrainState", memory_path: Path, key: str | None = None) -> None:
    """The owner page's current belief count, sampled at a run's start, after its first
    batch and at its end (engine-free, frontmatter and one page). ``None`` when the
    bank has no owner page — a run never creates one."""
    from api.services import sleep_progress

    try:
        n = sleep_progress.owner_beliefs(memory_path)
    except Exception:  # a count for a sentence, never worth failing a run
        return
    if n is None:
        return
    cur = dict(ds.owner_beliefs or {"beliefs": n, "at_start": None, "after_first_batch": None})
    cur["beliefs"] = n
    if key:
        cur[key] = n
    ds.owner_beliefs = cur


def _write_run_record(ds: "sleep_drain.DrainState", memory_path: Path, *, phase: str,
                      stop: "sleep_drain.DrainStop | None" = None, engine_label: str | None = None,
                      auto_continue: dict | None = None) -> dict | None:
    """The sidecar (``sleep_paused``): written at the start of a run, after every batch
    commit and at each stop. Never raises — bookkeeping must not fail a run."""
    from api.services import sleep_paused

    try:
        rec = sleep_paused.build(ds, phase=phase, stop=stop, engine_label=engine_label,
                                 auto_continue=auto_continue)
        rec["can_continue"] = True
        sleep_paused.save(memory_path, rec)
        return rec
    except Exception as e:  # noqa: BLE001
        logger.warning(f"run record not written: {type(e).__name__}: {e}")
        return None


async def _drain(
    settings: Settings, cycle_id: str, memory_path: Path, *, user_triggered: bool,
    continue_from: dict | None = None, only_ids: list[str] | None = None, catch_up_for: str | None = None,
) -> _StageOutcome:
    """A run that reads everything that was waiting when it began (owner,
    2026-09-29 — "it's just progress that cicada has to go through"; scheduled runs too
    since 2026-09-30, TODO ruling 16).

    Freeze the waiting ids, resolve the engine once, then loop: pick the next
    batch of still-waiting frozen ids, run the whole pipeline on them and let Stage 5
    file and commit them, so a cancel or a plan stop loses at most the batch in
    progress and Continue resumes with what is left. Episodes that arrive mid-run wait
    for the next run; an id another writer marked processed meanwhile is counted as
    skipped. A conversation that fails for its own reasons gets one more try in the
    very next batch and is then parked (``sleep_parked``); a failure that is the
    ENGINE's (signed out, throttled) stops the run and is never counted against it.

    ``continue_from`` resumes a paused run (same run id, counters carried);
    ``only_ids`` freezes exactly those ids (Retry on parked conversations).

    Once per drain, in the batch that empties the queue: temporal decay (both
    engines — TODO ruling 1: charged once, not once per batch) and Stage 5.57's
    page reads. Once per run, in ``run``'s tail: everything engine-independent.
    The returned outcome is the LAST ATTEMPTED batch's, so the tail's guard
    (``committed`` / ``write_started`` / ``questions_refreshed``) reads what the
    tree is really like now and never an earlier batch's clean commit.
    """
    from api.services import agent_engine, engine_select, saved_order, sleep_debt, sleep_paused, sleep_parked
    from api.services import sleep_progress, sleep_run_prefs

    try:
        from api.services.connections.registry import get_registry

        registry = get_registry(settings)
    except Exception:  # noqa: BLE001 - a settings stand-in with no registry reads the defaults
        registry = None
    opts = sleep_run_prefs.load(registry) if registry is not None else sleep_run_prefs.RunOptions()
    went_on = sleep_update.carried(continue_from)   # this run stopped for an update: the same run, not a new Continue
    opts = sleep_update.options(opts, went_on)
    size = sleep_run_prefs.effective_batch_size(opts, settings)
    old_last = bool(opts.light_old_saves)   # ruling 80: old bulk material after every other save, read by its own model

    # Every read of the run's start walks the bank (9,500 headers on the owner's): off the event loop.
    parked_map = await asyncio.to_thread(sleep_parked.valid, memory_path)
    parked_now = set(parked_map)
    waiting_map = await asyncio.to_thread(sleep_progress.unprocessed_ids, memory_path)
    queue = [e["id"] for e in await asyncio.to_thread(_get_unprocessed_episodes, memory_path, with_body=False)]
    background: frozenset[str] = frozenset()
    if continue_from:
        ids = [str(i) for i in continue_from.get("frozen_ids") or []]
        remaining = [i for i in ids if i in waiting_map and i not in parked_now]
        background = await asyncio.to_thread(saved_order.background_ids, memory_path, ids)
    elif only_ids is not None:
        want = set(only_ids)
        ids, background = await asyncio.to_thread(
            saved_order.order, memory_path, [i for i in queue if i in want], old_bulk_last=old_last)
        remaining = ids
    else:
        # Ruling 80 (G246): his conversations first, then the saves he talked about, then the rest of the saves, grouped by
        # origin, newest first. Nothing is cut: the run still reads everything waiting at this moment (ruling 13).
        ids, background = await asyncio.to_thread(
            saved_order.order, memory_path, [i for i in queue if i not in parked_now], old_bulk_last=old_last)
        remaining = ids
    if user_triggered and not continue_from:
        # A fresh run replaces any paused one (no-body trigger); the replaced run is ended in
        # Past nights too, its open pause closed, never left 'paused' forever.
        _drop_paused_record(memory_path)
    # `run_finish`: a run cut after its last conversation was read left pages marked; the next one finishes them, with
    # nothing to read too.
    owed_only = bool(not remaining and only_ids is None and run_finish.on(settings)
                     and await asyncio.to_thread(run_finish.due, memory_path, settings))
    # A run that stopped for an update after its last batch still has its own end to do.
    ending = bool(not remaining and went_on and continue_from.get("committed_batches"))
    if ending:
        owed_only = False
    if not remaining and not owed_only and not ending:
        if continue_from:
            _drop_paused_record(memory_path)   # a Continue with nothing left ends the run
        logger.info("No unprocessed episodes found, skipping")
        _state.progress = "No unprocessed episodes"
        return _StageOutcome()

    ds = sleep_drain.DrainState(
        drain_id=(str(continue_from["run_id"]) if continue_from else cycle_id),
        frozen_ids=ids, batch_size=size,
        started_by="user" if user_triggered else "schedule",
        continue_after_reset=bool(opts.continue_after_reset and user_triggered),
        reserve_pct=opts.reserve_pct,
    )
    ds.catch_up_for = catch_up_for if not user_triggered else None
    ds.background_ids = background
    ds.light_reads_on = old_last
    ds.memory_path = memory_path
    ds.options = dataclasses.asdict(opts)
    ds.origin_of = await asyncio.to_thread(sleep_progress.origin_of_ids, memory_path, ids)
    ds.parked = {i: str((parked_map.get(i) or {}).get("reason") or "other") for i in ids if i in parked_now}
    ds.settled = set(ds.parked)
    if continue_from:
        now_wall = time.time()
        ds.resumed = True
        ds.first_run = bool(continue_from.get("first_run"))
        ds.committed_batches = int(continue_from.get("committed_batches") or 0)
        # A batch that was discarded (a pause before it filed) is read again as its own number:
        # numbering continues from what was committed, so no `(drain_id, batch)` repeats in the ledger.
        ds.batch = ds.committed_batches
        ds.filed = int(continue_from.get("filed") or 0)
        ds.calls = int(continue_from.get("calls") or 0)
        ds.requeued_ids = {str(i) for i in continue_from.get("requeued_ids") or []}
        ds.requeued = int(continue_from.get("requeued") or len(ds.requeued_ids))
        ds.skipped = int(continue_from.get("skipped") or 0)
        ds.decay_ran = bool(continue_from.get("decay_ran"))
        ds.attempts = {str(k): int(v) for k, v in (continue_from.get("attempts") or {}).items()}
        ds.timeout_attempts = {str(k): int(v) for k, v in (continue_from.get("timeout_attempts") or {}).items()}
        ds.totals.update({k: int(v) for k, v in (continue_from.get("totals") or {}).items()
                          if k in sleep_drain.CUMULATIVE_COUNTERS})
        ds.owner_beliefs = continue_from.get("owner_beliefs")
        pause_span_ms = max(0, int((now_wall - float(continue_from.get("paused_at_ts") or now_wall)) * 1000))
        ds.paused_ms = int(continue_from.get("paused_ms") or 0) + pause_span_ms
        ds.started_mono = time.monotonic() - int(continue_from.get("elapsed_ms") or 0) / 1000.0
        # Settled is never persisted: whatever is processed now is filed (a stale record can
        # only make ``filed`` low, never re-read filed work).
        ds.filed_ids = {i for i in ids if i not in waiting_map and i not in parked_now}
        ds.settled |= ds.filed_ids
        ds.filed = max(ds.filed, len(ds.filed_ids))
        ds.updates = continue_from.get("updates")   # how often this run made room, whatever it stopped for last
        if went_on:
            sleep_update.restore(ds, went_on)
    else:
        try:
            ds.first_run = (await sleep_debt._last_cycle_at(memory_path)) is None
        except Exception:  # noqa: BLE001
            ds.first_run = False
        await asyncio.to_thread(_sample_owner, ds, memory_path, "at_start")
    # Ruling 62: a batch is bounded by what it holds as well as by count (`sleep_drain.BATCH_BYTES`).
    sizes = await asyncio.to_thread(sleep_progress.sizes_of, memory_path, remaining)
    ds.batches = ds.batch + sleep_drain.batches_left(remaining, size, sizes)
    ds.new_since = sleep_progress.new_since_by_origin(
        {i: o for i, o in waiting_map.items() if i not in parked_now}, set(ids))
    ds.arrived_since = sum(ds.new_since.values())
    _state.drain = ds
    _state.episodes_queued = len(ids)
    _state.episode_cap = size
    by_origin: dict[str, int] = {}
    read_origin: dict[str, int] = {}
    for i in ids:
        o = ds.origin_of.get(i, "unknown")
        by_origin[o] = by_origin.get(o, 0) + 1
        if i in ds.filed_ids:
            read_origin[o] = read_origin.get(o, 0) + 1
    _state.queue_by_origin = by_origin
    _state.read_by_origin = read_origin
    logger.info(f"Drain {ds.drain_id}: {len(ids)} episodes frozen ({len(remaining)} to read), "
                f"{ds.batches} batch(es) of up to {size}")

    # Resolved ONCE and pinned: "Auto" must not flip to another (paid) engine at batch 9.
    resolved = await engine_select.resolve_settings(settings, user_triggered=user_triggered)
    pinned = memory_path
    engine_lbl = _engine_label(resolved[0])
    ds.engine_label = engine_lbl
    try:
        ds.engine_model = engine_select.author_model(resolved[0])
        ds.engine_shown = engine_select.shown_model(resolved[0])
    except Exception:  # noqa: BLE001 - a settings stand-in names no model
        ds.engine_model = None
    if continue_from:
        ds.auto_used = sleep_paused.auto_used(continue_from)
    if ds.reserve_pct and engine_lbl in engine_select.RESERVE_ENGINES:
        ds.guard = sleep_reserve.ReserveGuard(ds.reserve_pct, engine=engine_lbl)
        if engine_lbl == "claude-cli" and hasattr(resolved[0], "model_copy"):
            # With a reserve set, the reserve is the line: R-E12's own 90% stop would pre-empt a 5% one.
            resolved = (resolved[0].model_copy(update={"agent_stop_utilization": 1.0}), resolved[1])
        if engine_lbl == "claude-cli":
            # Only the Claude plan's own last window seeds its guard: a ChatGPT-plan run must never
            # pause (or arm an automatic continue) on another plan's usage.
            try:
                from api.services import cycle_usage, telemetry

                last = cycle_usage.last_cycles(bank=telemetry.bank_name(settings)).get("claude-plan") or {}
                ds.guard.seed_last_known(last.get("window"), last.get("used_fraction"), last.get("resets_at"))
            except Exception:  # noqa: BLE001 - a seed for the first batch, never worth failing a run
                pass
    else:
        ds.reserve_pct = None
    # Ruling 80 (G246): old bulk material is read on the lightest model of this very engine, in batches of its own. Settled
    # once, from the engine the run is pinned to (after the reserve line's copy above), so a Continue and a run agree.
    await asyncio.to_thread(_settle_lighter, ds, memory_path, resolved)
    if ds.light_ids:
        ds.batches = ds.batch + sleep_drain.batches_left(remaining, size, sizes, light=ds.light_ids)
    if engine_lbl == "litellm":   # ROR-102: a key's run stops at the person's figure
        ds.spend = sleep_spend.guard_for(
            resolved[0], opts.spend_limit_usd, also=(ds.light_model,) if ds.light_model else ())
        if ds.spend is not None:
            # The question steps' part of it is kept back only while they have something to read, asked when reading
            # reaches its own line (questions arise during a run), by their own engine-free filters.
            ds.spend.reserve_check = lambda: question_steps.has_work(memory_path)
            if went_on and went_on.get("spend"):
                ds.spend.restore(went_on["spend"])   # the person's figure is the run's, whatever restarted in between
    _write_run_record(ds, memory_path, phase="running", engine_label=engine_lbl)
    _record_leg(ds, memory_path, "running")
    try:
        inbox_at_start = {f.stem for f in bank_index.files(memory_path, "inbox")}
    except Exception:  # noqa: BLE001
        inbox_at_start = None

    last = _StageOutcome()
    stop: "sleep_drain.DrainStop | None" = None
    once = run_finish.on(resolved[0])
    offline_streak = 0          # network waits in a row; a committed batch starts it over

    def _park(i: str, reason: str) -> None:
        ds.parked[i] = reason
        ds.settled.add(i)
        ds.unread.pop(i, None)
        try:
            sleep_parked.park(memory_path, i, reason, ds.attempts.get(i, 2))
        except Exception as e:  # noqa: BLE001
            logger.warning(f"parking {i} failed: {type(e).__name__}: {e}")

    def _fold(outcome: _StageOutcome, batch_ids: list[str], *, decays: bool, links: bool) -> None:
        """Count a finished batch, or let a discarded one leave no trace."""
        if outcome.committed:
            ds.committed_batches += 1
            ds.filed += _state.episodes_processed
            for name in sleep_drain.CUMULATIVE_COUNTERS:
                if name != "episodes_requeued":   # distinct ids below: a retried id is one, not two
                    ds.totals[name] = ds.totals.get(name, 0) + int(getattr(_state, name, 0) or 0)
            ds.filed_ids |= outcome.filed_ids
            if _state.corrections_batch:
                ds.corrections = corrections_record.merge(ds.corrections, _state.corrections_batch)
            ds.settled |= outcome.filed_ids
            for i in outcome.filed_ids:
                ds.unread.pop(i, None)
            ds.requeued_ids |= set(outcome.unread) | ds.live.engine_failed | ds.live.skipped
            ds.requeued = len(ds.requeued_ids - ds.filed_ids)
            ds.totals["episodes_requeued"] = ds.requeued
            if decays:
                ds.decay_ran = True
            if links:
                ds.links_ran = True
        # A conversation that failed for its own reasons: one more try, then parked. The
        # engine's trouble (pause class) is never counted — it stops the run instead.
        for i, reason in outcome.unread.items():
            n = ds.attempts.get(i, 0) + 1
            ds.attempts[i] = n
            if n >= sleep_drain.MAX_ATTEMPTS:
                _park(i, reason)
            else:
                ds.unread[i] = reason
        ds.batch_counted = True

    async def _finish(*, first: bool = False) -> tuple[_StageOutcome, "sleep_drain.DrainStop | None"]:
        """`run_finish`: what the batches left for the end, over all the run touched, one committed slice at a time. A line
        the person set, a pause or a limit ends it between two slices, and the pages still marked wait for the next run.
        ``first``: what an earlier run left, before this one reads anything; the once-per-run work stays for its end."""
        out, n = last, 0
        seen, failed = (set(), {}) if first else (ds.finish_seen, ds.finish_failed)
        pages = await asyncio.to_thread(run_finish.waiting, memory_path, settings)
        while True:
            if sleep_update.wanted(ds):
                return out, sleep_update.stop()
            line = ds.guard or ds.spend
            reached = line is not None and line.is_reached()
            decays, links = not first and not ds.decay_ran, not first and not ds.links_ran
            policy = False
            if pages and (decays or not reached):
                part = run_finish.Slice(seen=seen, failed=failed, limit=0 if reached else run_finish.SLICE)
            else:
                # After the pages: the run's habits and open questions, read once, then the small stuff assumed. A line
                # reached leaves the reading to the next run and still settles what needs none.
                pages, policy = False, not first and not ds.policy_ran
                owes = not reached and await asyncio.to_thread(run_finish.reads_waiting, memory_path)
                if not (decays or policy or owes):
                    return out, None
                part = run_finish.Slice(seen=seen, limit=0, reads=not reached, policy=policy)
            before_read, before_total = dict(_state.read_by_origin), _state.episodes_total
            _reset_batch_counters()
            ds.batch_counted = False
            ds.live = sleep_drain.BatchLive(index=ds.batch, total=0)
            n += 1
            out = await _run_batch(
                settings, f"{cycle_id}_finish{n:02d}", memory_path, user_triggered=user_triggered, batch=BatchPlan(
                    only_ids=[], resolved=resolved, decay=decays, links=links, keep_cancel=True, label="Finishing · ",
                    index=ds.batch, of=ds.batches, drain_id=ds.drain_id, decay_only=True, ds=ds, prose="all", finish=part))
            if not out.committed:
                _state.read_by_origin, _state.episodes_total = before_read, before_total
            batches = ds.committed_batches
            _fold(out, [], decays=decays, links=links)
            ds.committed_batches = batches   # a slice reads nothing: it is no batch of the run's count
            ds.policy_ran = ds.policy_ran or (policy and out.committed)
            if out.stop is not None or not out.committed:
                return out, out.stop
            if out.breaker:
                return out, sleep_drain.DrainStop("plan_limit", out.breaker, out.breaker_resets_at,
                                                  out.breaker_kind or "unknown")
            if not pages and not part.habits_left:
                return out, None
            pages = pages and part.more and not reached
            if _state.cancel_requested:
                return out, sleep_drain.DrainStop("cancelled")

    if owed_only:
        ds.decay_ran = ds.links_ran = ds.policy_ran = True   # a run that reads nothing decays and assumes nothing
    elif once and not continue_from and (ds.guard or ds.spend) and await asyncio.to_thread(
            run_finish.due, memory_path, settings):
        # With a line set, reading may end at it night after night and the end of the run never come.
        last, stop = await _finish(first=True)

    while stop is None:
        # Between batches, and while the next one only reads episodes and calls the
        # engine, no page is held (`is_writing`); Stage 2 of the batch opens the window.
        _state.writing = False
        # G243, Caffeinate: a machine running hot cools before the next batch (the person's switch; bounded).
        from api.services import keep_awake as _caffeinate
        if not sleep_update.wanted(ds):
            await _caffeinate.cool_down(settings)
        if getattr(settings, "memory_path", pinned) != pinned:
            stop = sleep_drain.DrainStop(
                "bank_switched",
                f"The memory bank changed, stopped after batch {ds.committed_batches} of {ds.batches}; "
                "what was already filed stays filed.")
            break
        waiting_map = await asyncio.to_thread(sleep_progress.unprocessed_ids, memory_path)
        waiting = set(waiting_map)
        parked_all = await asyncio.to_thread(sleep_parked.ids, memory_path)
        ds.new_since = sleep_progress.new_since_by_origin(
            {i: o for i, o in waiting_map.items() if i not in parked_all}, set(ids))
        gone = {i for i in ids if i not in ds.settled and i not in waiting}
        ds.skipped += len(gone)
        ds.skipped_ids |= gone
        ds.settled |= gone
        batch_ids, more = sleep_drain.next_batch_retrying(
            ids, waiting, ds.settled, ds.spend.batch_size(size) if ds.spend else size, ds.attempts, sizes=sizes,
            light=ds.light_ids)
        if grouped_save_read.ON and batch_ids and size < grouped_save_read.BATCH_CEILING and all(
                i in ds.background_ids for i in batch_ids):
            # G246 Track 3: a batch of background saves alone may hold up to the ceiling (two groups' worth), still within
            # what a spending line leaves; a wider read that took in anything else is not used.
            wide, wide_more = sleep_drain.next_batch_retrying(
                ids, waiting, ds.settled,
                ds.spend.batch_size(grouped_save_read.BATCH_CEILING) if ds.spend else grouped_save_read.BATCH_CEILING,
                ds.attempts, sizes=sizes, max_bytes=grouped_save_read.BATCH_BYTES, light=ds.light_ids)
            if len(wide) > len(batch_ids) and all(i in ds.background_ids for i in wide):
                batch_ids, more = wide, wide_more
        if not batch_ids:
            ds.finished = True   # a cancel that came too late has nothing left to stop
            break
        if _state.cancel_requested:
            stop = sleep_drain.DrainStop("cancelled")
            break
        if sleep_update.wanted(ds):
            stop = sleep_update.stop()
            break
        line = ds.guard or ds.spend
        if ds.spend is not None:
            # At the reading line the question steps' filters are asked whether the part kept for them is needed: they read
            # the whole bank, so the wait is off the event loop (bounded, `sleep_spend.ASK_CAP_S`).
            await asyncio.to_thread(ds.spend.settle_reserve)
        if line is not None and line.is_reached():
            stop = _line_stop(line)
            if _only_background_left(ds, ids, waiting):
                # Ruling 80 (G246): the line was reached with only background saves left — every conversation and every
                # save he talked about is filed. That is a finished night, not a pause: nothing for the person to
                # continue, the saves not read go back to the pile, and the schedule is free tomorrow.
                stop = None
                ds.returned_saves = _left_ids(ds, ids, waiting, set())
            break

        ds.batch += 1
        taken = set(batch_ids)
        ds.batches = ds.batch + sleep_drain.batches_left(
            [i for i in ids if i not in ds.settled and i in waiting and i not in taken], size, sizes, light=ds.light_ids)
        is_last = more == 0
        # Decay and the page reads (once per run) come with the batch that leaves only background saves behind it: a night
        # that stops anywhere in the saves has already decayed (ruling 80, saves part last).
        foreground_done = is_last or not any(
            i not in ds.settled and i in waiting and i not in taken and i not in ds.background_ids for i in ids)
        before_read, before_total = dict(_state.read_by_origin), _state.episodes_total
        _reset_batch_counters()
        ds.batch_counted = False
        ds.live = sleep_drain.BatchLive(index=ds.batch, total=len(batch_ids), ids=list(batch_ids))
        _state.episodes_total = min(ds.frozen, ds.filed + ds.requeued + ds.skipped + len(batch_ids))
        # Ruling 80: a batch is one model's. Old bulk material is read on the engine's lighter model (the same engine, sign-in
        # and key), everything else on the person's own.
        on_lighter = bool(ds.lighter is not None and batch_ids[0] in ds.light_ids)
        plan = BatchPlan(
            # The once-per-drain work runs in the batch that empties the queue — and only once,
            # even when a retry batch follows a last batch that had failed.
            only_ids=batch_ids, resolved=(ds.lighter.settings, resolved[1]) if on_lighter else resolved,
            lighter=on_lighter, decay=foreground_done and not ds.decay_ran,
            links=foreground_done and not ds.links_ran,
            keep_cancel=not is_last,
            label=f"Batch {ds.batch} of {ds.batches} · " if ds.batches > 1 else "",
            index=ds.batch, of=ds.batches, drain_id=ds.drain_id, ds=ds,
            # Cost lever 1: a page's prose once per run. The batches before the last merge and leave it owed; the last
            # (on the person's model) writes every page owed, and a batch on the lighter model writes only its own.
            # `run_finish`: with ``sleep_finish_once`` the last one leaves it too, to the finishing pass below.
            prose="own" if on_lighter else ("all" if is_last and not once else "defer"),
        )
        last = await _run_batch(
            settings, f"{cycle_id}_b{ds.batch:03d}", memory_path, user_triggered=user_triggered, batch=plan)
        if not last.committed:
            _state.read_by_origin, _state.episodes_total = before_read, before_total
        elif plan.prose == "all":
            ds.prose_owed = 0
        else:
            ds.prose_owed += int(_state.prose_deferred or 0)
        _fold(last, batch_ids, decays=plan.decay, links=plan.links)
        if ds.spend is not None and last.committed:
            ds.spend.note_filed(len(last.filed_ids))
        if last.committed and ds.background_ids:
            await asyncio.to_thread(_promote_talked_saves, ds, memory_path, ids)
        if last.committed and ds.owner_beliefs is not None and ds.owner_beliefs.get("after_first_batch") is None:
            await asyncio.to_thread(_sample_owner, ds, memory_path, "after_first_batch")
        if last.committed:
            _write_run_record(ds, memory_path, phase="running", engine_label=engine_lbl)

        if last.committed:
            offline_streak = 0
        if last.stop is not None and last.stop.offline and not last.committed:
            # The network left (2026-11-03): the batch was discarded before its first write. Wait for the network and
            # read the same batch again under its own number (as a Continue does), bounded; stop only on the
            # person's Pause or a network that does not come back.
            waited = await _wait_for_network(ds, last.stop.offline, offline_streak)
            offline_streak += 1
            if waited is None:
                ds.batch -= 1
                continue
            last.stop = waited
        if last.stop is not None:
            stop = last.stop
            left = _left_ids(ds, ids, waiting, last.filed_ids)
            if stop.reason == "reserve" and not left:
                stop = None      # the line was reached with nothing left to read: a finished run
            elif left and stop.reason in ("reserve", "plan_limit") and all(i in ds.background_ids for i in left):
                # Ruling 80 (G246): a line the person set, or the plan's window or limit, reached while only background
                # saves remain: every conversation is filed. A finished night (no pause record, so tomorrow's run is not
                # blocked); the saves not read go back to the pile.
                stop = None
                ds.returned_saves = left
            else:
                break
        if last.committed and (last.breaker or last.pause_class):
            # Stage 1 swallows a throttle (or a sign-out) per episode, so some of the batch was
            # read and filed; the breaker and the classified failures are the only signal left.
            # Stop here rather than start a batch that spawns, fails again and stops one batch
            # late — but only when frozen ids are still waiting beyond this batch. A last batch
            # is a finished run: what it could not read stays queued for the next one, the note
            # is logged, and the tail's link backfill still runs.
            left = set(await asyncio.to_thread(sleep_progress.unprocessed_ids, memory_path))
            own = set(batch_ids)
            if not is_last and any(i not in ds.settled and i in left and i not in own for i in ids):
                if last.breaker:
                    stop = sleep_drain.DrainStop("plan_limit", last.breaker, last.breaker_resets_at,
                                                 last.breaker_kind or "unknown")
                else:
                    stop = sleep_drain.DrainStop(
                        "engine", last.pause_sentence or "The engine stopped answering; what was read is filed.")
                break
            ds.settled |= set(ds.live.engine_failed)   # requeued for the next run, as a plain cycle does
            logger.info(f"Drain {ds.drain_id}: engine note after the last batch (nothing left waiting): "
                        f"{last.breaker or last.pause_sentence}")
        if not last.committed and not last.unread:
            # Nothing filed and nothing wrong: every id was read elsewhere between the
            # scan and the load. Settled, counted, never re-read.
            ds.skipped += len(batch_ids)
            ds.skipped_ids |= set(batch_ids)
            ds.settled |= set(batch_ids)

    # Cost lever 1: pages the batches left owed their prose are written in the finishing pass, unless a line the person
    # set is reached (they stay owed, merged and complete, for the next run).
    if once and stop is None and (ds.committed_batches or owed_only):
        last, stop = await _finish()
        ds.prose_owed = 0
    line = ds.guard or ds.spend
    prose_left = bool(ds.prose_owed) and not (line is not None and line.is_reached())
    if stop is None and not once and ds.committed_batches and (not ds.decay_ran or prose_left):
        # The batch planned as last read nothing (its ids were read elsewhere
        # mid-run), so decay and the page reads have not run: one pass without
        # episodes gives them their once. It also writes the pages owed their prose.
        before_read, before_total = dict(_state.read_by_origin), _state.episodes_total
        _reset_batch_counters()
        ds.batch_counted = False
        ds.live = sleep_drain.BatchLive(index=ds.batch, total=0)
        decays, links = not ds.decay_ran, not ds.links_ran
        plan = BatchPlan(
            only_ids=[], resolved=resolved, decay=decays, links=links, keep_cancel=False,
            label="Finishing · ", index=ds.batch, of=ds.batches, drain_id=ds.drain_id, decay_only=True, ds=ds,
            prose="all" if prose_left else "own",
        )
        last = await _run_batch(
            settings, f"{cycle_id}_decay" if decays else f"{cycle_id}_prose", memory_path,
            user_triggered=user_triggered, batch=plan)
        if not last.committed:
            _state.read_by_origin, _state.episodes_total = before_read, before_total
        elif prose_left:
            ds.prose_owed = 0
        _fold(last, [], decays=decays, links=links)
        stop = last.stop

    if stop is not None and stop.reason == "update":
        sleep_update.note_stop(ds)
    questions = False
    if ds.spend is not None and not (stop is not None and stop.reason == "update"):
        await asyncio.to_thread(ds.spend.settle_reserve)   # the final word on the part kept back, off the event loop
        # Reading is over: the tail's calls are held to the whole figure. A run that stopped at the reading line left the
        # question steps their part of it (they run, although the rest of the paid tail stays skipped).
        # (Or a night that reached it with only background saves left, which ends finished, the saves back in the pile.)
        questions = bool(ds.spend.reserve_usd > 0 and not ds.spend.no_price and ds.spend.is_reached() and (
            (stop is not None and stop.reason == "reserve" and stop.limit == sleep_spend.LIMIT)
            or (stop is None and ds.returned_saves)))
        ds.spend.end_reading()
        if questions and not ds.spend.is_reached():
            ds.questions_run = True
            logger.info(f"Drain {ds.drain_id}: reading stopped to leave room for the question steps "
                        f"({sum(1 for i in ids if i not in ds.settled)} conversation(s) wait for a Continue)")
        else:
            questions = False

    try:
        now_waiting = await asyncio.to_thread(sleep_progress.unprocessed_ids, memory_path)
        parked_end = await asyncio.to_thread(sleep_parked.ids, memory_path)
        ds.arrived_since = len({i for i, _ in now_waiting.items()} - set(ids) - set(parked_end))
    except Exception:  # a count for the sentence, never worth failing a run
        ds.arrived_since = None
    await asyncio.to_thread(_sample_owner, ds, memory_path)

    if stop is not None:
        _apply_drain_stop(ds, stop)
    elif not ds.committed_batches:
        _state.progress = "No unprocessed episodes" if not ds.parked else (
            f"Could not read {len(ds.parked)} conversation(s)")
        _state.cancel_requested = False
    else:
        _state.cancel_requested = False
        requeue_note = _requeue_note(ds.requeued, None)
        warn = f" (with warnings: {_state.index_warning})" if _state.index_warning else ""
        _state.progress = (
            f"Completed: {ds.filed} episode(s) filed in {ds.committed_batches} batch(es)"
            f"{requeue_note}{warn}"
        )
        logger.success(f"Drain {ds.drain_id} completed, {ds.filed} episodes filed in {ds.committed_batches} batch(es)")
    ds.active = False
    ds.ended_mono = time.monotonic()
    _settle_run_record(ds, memory_path, stop, engine_lbl, settings)
    questions_leg = None
    if inbox_at_start is not None:
        try:
            questions_leg = len({f.stem for f in bank_index.files(memory_path, "inbox")} - inbox_at_start)
        except Exception:  # noqa: BLE001
            questions_leg = None
    _record_leg(ds, memory_path, _run_state(ds, stop), stop=stop, questions_leg=questions_leg)
    return _StageOutcome(
        committed=last.committed, questions_refreshed=last.questions_refreshed,
        # A run past the spending limit with nothing left to read ends as a finished run; its tail still stops.
        skip_links=bool((stop is not None and stop.reason in ("plan_limit", "reserve"))
                        or (ds.spend is not None and ds.spend.is_reached()) or bool(ds.returned_saves)),
        unread_saves=list(ds.returned_saves), questions=questions,
        for_update=bool(stop is not None and stop.reason == "update"),
    )


def _drop_paused_record(memory_path: Path) -> None:
    """Forget the paused record without continuing it, and end that run's summary
    (``sleep_runs.close_open_pause``). Never raises past its own guard."""
    from api.services import sleep_paused, sleep_runs

    old = sleep_paused.load(memory_path)
    sleep_paused.clear(memory_path)
    if old and old.get("run_id"):
        try:
            sleep_runs.close_open_pause(memory_path, str(old["run_id"]))
        except Exception as e:  # noqa: BLE001 - a summary for Past nights, never worth failing a run
            logger.warning(f"run summary not closed: {type(e).__name__}: {e}")


def _run_state(ds: "sleep_drain.DrainState", stop: "sleep_drain.DrainStop | None") -> str:
    from api.services import sleep_paused

    if stop is None:
        return "finished"
    if sleep_paused.reason_for(stop) is None:
        return "failed"
    if stop.reason == "update":
        return "paused"     # with nothing left to read too: its end is still to come
    still = [i for i in ds.frozen_ids if i not in ds.filed_ids and i not in ds.skipped_ids and i not in ds.parked]
    return "paused" if still else "finished"


def _record_leg(ds: "sleep_drain.DrainState", memory_path: Path, state: str, *, stop=None,
                questions_leg: int | None = None) -> None:
    from api.services import sleep_paused, sleep_runs

    try:
        reason = sleep_paused.reason_for(stop) if stop is not None else None
        if reason == "engine" and getattr(stop, "offline", None):
            # Past reads says what left — the network, or a connection that kept dropping — never "the engine stopped"
            reason = "connection" if stop.offline == "connection" else "offline"
        sleep_runs.record_leg(memory_path, ds, state=state, stop=stop, reason=reason,
                              questions_leg=questions_leg)
    except Exception as e:  # noqa: BLE001 - a summary for Past nights, never worth failing a run
        logger.warning(f"run summary not written: {type(e).__name__}: {e}")


def _settle_run_record(ds: "sleep_drain.DrainState", memory_path: Path,
                       stop: "sleep_drain.DrainStop | None", engine_lbl: str | None, settings) -> None:
    """Leave the sidecar as the run ended: gone when it finished (or failed), a paused
    record when a pause reason stopped it with conversations still waiting — and the
    opt-in continue-after-reset armed when its guards allow (TODO ruling 15)."""
    from api.services import sleep_autocontinue, sleep_paused

    try:
        reason = sleep_paused.reason_for(stop) if stop is not None else None
        if reason is None:
            sleep_paused.clear(memory_path)
            return
        still = [i for i in ds.frozen_ids if i not in ds.filed_ids and i not in ds.skipped_ids
                 and i not in ds.parked]
        if not still and reason != "update":
            sleep_paused.clear(memory_path)
            return
        rec = sleep_paused.build(ds, phase="paused", stop=stop, engine_label=engine_lbl)
        rec["can_continue"] = True
        rec["auto_continue"] = sleep_autocontinue.arm(settings, memory_path, rec, ds)
        sleep_paused.save(memory_path, rec)
    except Exception as e:  # noqa: BLE001 - bookkeeping must not fail a run
        logger.warning(f"paused record not written: {type(e).__name__}: {e}")


async def _audit_edges_safely(memory_path: Path, settings: Settings, *, committed: bool) -> None:
    """The full pass over the pages the run's edges and hubs were drawn from (`tail_reads.audit`), on every way out of a
    run and before the tail's own commits. A page that said something else than what was kept is counted, and the edges
    and hubs are written again from the pages as they are, in a commit of their own (left on the tree, for the next run's
    commit, when this run stopped halfway through a batch's writes). 0 unless a page changed behind its stamp."""
    from api.services import tail_reads

    _state.edge_differences = None
    if not tail_reads.owed(memory_path):
        return
    try:
        checked, differences = await asyncio.to_thread(tail_reads.audit, memory_path)
        _state.edge_differences = differences
        (logger.warning if differences else logger.info)(
            f"Full pass: {differences} difference(s) in {checked} page(s) the edges and hubs took as unchanged")
        if not differences:
            return
        clean = committed or not _state.write_started or await _tree_is_clean(memory_path)
        await asyncio.to_thread(_redraw_edges, memory_path, settings)
        if clean and (memory_path / ".git").exists():
            changed = [p for p in await _dirty_paths(memory_path)
                       if p in ("graph_edges.yaml", "_index.md") or p.startswith("hubs/")]
            message = git_service.build_commit_message(f"Edges redrawn {date.today()}", [], authors=["cicada"])
            async with _lock:
                await asyncio.to_thread(git_service.commit_paths_sync, memory_path, message, changed)
    except Exception as e:  # noqa: BLE001 - the next run draws them again
        logger.warning(f"Full pass over the edges skipped: {type(e).__name__}")


def _redraw_edges(memory_path: Path, settings: Settings) -> None:
    from api.services.graph_builder import regenerate_edges_from_claims
    from api.services.hub_builder import regenerate_hubs_and_index
    from api.services.wikilink_resolver import materialize_wikilink_edges

    materialize_wikilink_edges(memory_path, None, settings)
    regenerate_edges_from_claims(memory_path)
    regenerate_hubs_and_index(memory_path, settings)


async def _audit_touched_safely(memory_path: Path) -> None:
    """The run's one full pass over what its batches took as unchanged (`index_reads`), on every way out of a run: each
    document answered from memory is read again, a difference is counted and its rows repaired. The count is 0 unless a
    batch missed a change; it is logged either way and never fails a run. Nothing to do for a run that wrote nothing, or
    whose only batch read everything."""
    from api.services import index_reads

    _state.touched_differences = None
    if not index_reads.owed(memory_path):
        return
    try:
        with index_reads.audit() as found:
            await asyncio.to_thread(_sync_vector_indexes, memory_path)
        _state.touched_differences = found.differences
        said = f"Full pass: {found.differences} difference(s) in {found.checked} document rows taken as unchanged"
        (logger.warning if found.differences else logger.info)(said)
    except Exception as e:  # noqa: BLE001 - derived rows: the next run's pass checks them
        logger.warning(f"Full pass skipped: {type(e).__name__}")


def _sync_vector_indexes(memory_path: Path) -> list[str]:
    """Sync the entity, episode and claims vector indexes; blocking, so the
    cycle calls it through ``asyncio.to_thread``. Returns one warning per
    failed step — never raises."""
    from api.services import embedding_health

    warnings: list[str] = []
    try:
        from api.services.vector_index import SqliteVecIndexer
        # A table keeps the model it records while that model runs here: re-embedding a bank into a new model
        # is the background job's (``embedding_models.start_reindex_if_needed``, at the end of this run), never
        # minutes inside Sleep.
        indexer = SqliteVecIndexer(memory_path, defer_model_switch=True)
    except Exception as e:
        warning = f"vector indexer init failed: {type(e).__name__}: {e}"
        logger.warning(warning)
        return [warning]

    # A failure the embedder caused (out of credits, throttled, a missing model…) is one
    # plain sentence for the whole step — every kind fails the same way — and is remembered
    # per bank, so the Sleep page and doctor still show it after a restart. Anything else
    # keeps its raw per-kind warning.
    embed_kind: str | None = None
    # M5e: the claims index is derived from the in-page ```claims blocks so
    # claim-first /ask + get_perspective reflect the post-Sleep belief state.
    # Only currently-valid claims are indexed.
    for label, step in (
        ("entity", indexer.index_entities),
        ("episode", indexer.index_episodes),
        ("claims", indexer.index_claims),
    ):
        try:
            step()
        except Exception as e:
            kind = embedding_health.classify(e)
            logger.warning(f"vector {label} index rebuild failed: {type(e).__name__}"
                           + (f" (embedder: {kind})" if kind else f": {e}"))
            if kind:
                embed_kind = embed_kind or kind
            else:
                warnings.append(f"{label} index rebuild failed: {type(e).__name__}: {e}")
    if embed_kind:
        embedding_health.record(memory_path, indexer.model_name, embed_kind)
        warnings.insert(0, embedding_health.sentence(embed_kind))
    elif not warnings:
        embedding_health.clear(memory_path)
    return warnings


def _ae_breaker() -> str | None:
    from api.services import agent_engine

    return agent_engine.breaker_reason()


def _plan_hint(scheduled: bool) -> bool:
    """Whether "Scheduled runs may use my plan" is a fix worth naming: a scheduled run that ruling 4 kept on the
    metered engine because that switch is off. Named, never flipped (ruling 4b)."""
    from api.services import engine_select

    return bool(scheduled) and _state.engine_detail == engine_select.SCHEDULE_DEGRADED


def _offline_cause(exc: BaseException, mark: "machine_state.Mark | None") -> str | None:
    """Whether a failed engine call lost the network (``sleep_drain.OFFLINE_CAUSES``), read from this machine's own
    clocks and route table — nothing is sent. Never raises: a check that fails is no evidence."""
    try:
        slept = machine_state.slept_s(mark)
        route = True if slept >= sleep_drain.SLEPT_S else machine_state.has_route()
        return sleep_drain.offline_cause(exc, slept_s=slept, route=route)
    except Exception:  # noqa: BLE001
        return None


async def _wait_for_network(ds: "sleep_drain.DrainState", cause: str,
                            attempt: int) -> "sleep_drain.DrainStop | None":
    """A batch lost the network (2026-11-03): wait for it, then let the drain read that batch again.

    ``None`` means read again; a stop means the run stops with it — the person's Pause (honoured on every poll, never
    waited past), or, after ``OFFLINE_RETRIES`` waits in a row or a wait the network never ended, the offline pause
    in words about the network. The wait counts in ``asyncio.sleep`` steps, whose clock stops while the machine
    sleeps: a closed lid spends none of the bound. With no route the wait ends when one comes back, then settles;
    with a route and a dropping connection it backs off. No page is held and no engine is called while it waits
    (the write window is shut), and the engine the run resolved is the one it reads with again (ruling 4). Distinct
    from ruling 15's continue-after-reset: no plan limit is involved, and nothing is armed past this run."""
    if attempt >= sleep_drain.OFFLINE_RETRIES:
        return sleep_drain.offline_stop(cause, gave_up=True)
    _state.writing = False
    ds.waiting = cause
    ds.offline_waits += 1
    ds.live = sleep_drain.BatchLive()          # the discarded batch's counts leave the page
    ds.batch_counted = True
    _state.stage = 0
    _state.progress = sleep_drain.waiting_sentence(cause)
    logger.warning(f"Drain {ds.drain_id}: the network left ({cause}); waiting to read the batch again "
                   f"(wait {attempt + 1} of {sleep_drain.OFFLINE_RETRIES})")
    poll = max(0.001, sleep_drain.OFFLINE_POLL_S)

    async def nap(seconds: float) -> bool:
        """Sleep ``seconds`` in poll steps; False when the person paused meanwhile."""
        for _ in range(max(1, math.ceil(seconds / poll))):
            if _state.cancel_requested:
                return False
            await asyncio.sleep(poll)
        return not _state.cancel_requested

    try:
        if cause == "connection" and machine_state.has_route():
            backoff = sleep_drain.CONNECTION_BACKOFF_S
            if not await nap(backoff[min(attempt, len(backoff) - 1)]):
                return sleep_drain.DrainStop("cancelled")
            return None
        for _ in range(max(1, math.ceil(sleep_drain.OFFLINE_WAIT_S / poll))):
            if _state.cancel_requested:
                return sleep_drain.DrainStop("cancelled")
            if machine_state.has_route():
                break
            await asyncio.sleep(poll)
        else:
            if not machine_state.has_route():
                return sleep_drain.offline_stop(cause, gave_up=True)
        if not await nap(sleep_drain.OFFLINE_SETTLE_S):
            return sleep_drain.DrainStop("cancelled")
        return None
    finally:
        ds.waiting = None


def _left_ids(ds: "sleep_drain.DrainState", ids: list[str], waiting: set[str], filed: set[str]) -> list[str]:
    """The frozen ids this run has not settled that still wait (``filed``: ones a batch just filed)."""
    return [i for i in ids if i not in ds.settled and i in waiting and i not in filed]


def _only_background_left(ds: "sleep_drain.DrainState", ids: list[str], waiting: set[str]) -> bool:
    """Is everything still unread a background save (ruling 80)? True with nothing left at all."""
    left = _left_ids(ds, ids, waiting, set())
    return bool(left) and all(i in ds.background_ids for i in left)


def _settle_lighter(ds: "sleep_drain.DrainState", memory_path: Path, resolved: tuple) -> None:
    """Which of the run's background saves are read on the engine's lighter model, and that engine copy (ruling 80,
    ``light_reads``). Nothing when the person's option is off, the engine has no lighter model Cicada knows, or none of the
    background saves is old bulk material. Never raises: the person's own model reads whatever this cannot settle."""
    from api.services import light_reads

    ds.light_ids, ds.light_model, ds.lighter = frozenset(), None, None
    if not ds.light_reads_on or not ds.background_ids:
        return
    try:
        old = light_reads.old_bulk_ids(memory_path, ds.background_ids)
        found = light_reads.lighter(resolved[0]) if old else None
    except Exception as e:  # noqa: BLE001 - a lighter model is a saving, never a reason a run cannot start
        logger.warning(f"lighter model not settled: {type(e).__name__}: {e}")
        return
    if found is None:
        return
    ds.light_ids, ds.light_model, ds.lighter = old, found.model, found
    logger.info(f"Drain {ds.drain_id}: {len(old)} old saves read on {found.model}, the rest on the chosen model")


def _promote_talked_saves(ds: "sleep_drain.DrainState", memory_path: Path, ids: list[str]) -> None:
    """A conversation this run just read named a save that is still waiting its turn in the frozen list: it moves ahead
    of the other saves (ruling 80, "a save he talked about is read first") and leaves the background class. Reorders the
    unread part of the frozen list in place; filed ids keep their places."""
    from api.services import saved_order

    still = {i for i in ds.background_ids if i not in ds.settled}
    if not still:
        return
    moved = False
    for i in still:
        entry = bank_index.file(memory_path, "episodes", f"{i}.md")
        if entry is None or saved_order.classify(entry.frontmatter) != saved_order.BACKGROUND:
            moved = True
            break
    if not moved:
        return
    done = [i for i in ids if i in ds.settled]
    todo, background = saved_order.order(memory_path, [i for i in ids if i not in ds.settled],
                                         old_bulk_last=ds.light_reads_on)
    ids[:] = done + todo
    ds.background_ids = background | (ds.background_ids & ds.settled)
    if ds.light_ids:   # a save he has since talked about is read on his model, whatever it was
        ds.light_ids = frozenset(i for i in ds.light_ids if i in ds.background_ids)


def _line_stop(line) -> "sleep_drain.DrainStop":
    """The soft stop for a line the person set: the reserve on a plan, the spending limit on a key."""
    resets, kind = line.stop_values()
    return sleep_drain.DrainStop("reserve", line.sentence, resets, kind)


def _batch_hooks(live: "sleep_drain.BatchLive", guard, ds: "sleep_drain.DrainState") -> dict:
    """Stage 1's per-conversation hooks for a drain's batch: what started, what was
    read, what failed and whether that was the conversation's or the engine's, what
    the reserve line or engine interruption stopped from starting."""
    def started(ep: dict) -> None:
        live.started.add(ep["id"])
        live.marks[ep["id"]] = machine_state.mark()

    def read(ep: dict) -> None:
        live.read.add(ep["id"])

    def failed(ep: dict, exc: BaseException) -> None:
        from api.services import engine_cause, engine_errors

        cause = _offline_cause(exc, live.marks.get(ep["id"]))
        if cause is not None:
            # The network left (the Mac asleep, offline, the connection dropping): never the conversation's and
            # never a fix the person owes. The batch is discarded before its first write and read again once the
            # network is back (`_drain`); no attempt or timeout is charged against this conversation.
            live.engine_failed.add(ep["id"])
            # A plan limit, a sign-out or a refused model in the same batch outranks the network: its stop carries
            # the vendor's reset time (ruling 15 arms on it) or the fix the person owes (#575 review).
            if not live.pause_class and not _ae_breaker() and (
                    live.transient_stop is None or live.transient_stop.offline is None):
                live.transient_stop = sleep_drain.offline_stop(cause)
            return
        if isinstance(exc, engine_errors.EngineTimeout):
            live.timeouts.add(ep["id"])
            if not ds.timeout_attempts.get(ep["id"]):
                live.engine_failed.add(ep["id"])
                live.transient_stop = live.transient_stop or sleep_drain.classify(exc)
            else:
                # This episode timed out on a previous leg too: let the batch
                # file its healthy reads and give this episode its second attempt.
                live.failed[ep["id"]] = "timed_out"
            return
        kind, reason = sleep_drain.classify_episode(exc)
        if kind == "pause":
            live.engine_failed.add(ep["id"])
            live.pause_class = True
            # A provider's refusal (a metered key: spending cap, bad key, unknown model, rate limit) is said in
            # plain words with its fix; Cicada's own engine errors already are, and keep theirs.
            cause = None if isinstance(exc, engine_errors.EngineError) else engine_cause.classify(exc)
            if cause and live.engine_cause is None:
                live.engine_cause = cause
                live.pause_sentence = engine_cause.sentence(
                    cause, plan_hint=_plan_hint(getattr(ds, "started_by", None) == "schedule"))
            live.pause_sentence = live.pause_sentence or str(exc).strip()[:300]
            if isinstance(exc, engine_errors.TRANSIENT):
                live.transient_stop = live.transient_stop or sleep_drain.classify(exc)
            elif live.transient_stop is not None and live.transient_stop.offline:
                live.transient_stop = None      # the engine's own stop outranks a network wait (#575 review)
        else:
            live.failed[ep["id"]] = reason or "other"
            if isinstance(exc, engine_errors.EngineFailed):
                live.unnamed_failed.add(ep["id"])

    def skipped(ep: dict) -> None:
        live.skipped.add(ep["id"])
        live.started.discard(ep["id"])   # a read the limit refused after it started is not in flight

    hooks = {"on_episode_started": started, "on_episode_read": read,
             "on_episode_failed": failed, "on_episode_skipped": skipped}
    hooks["stop_check"] = lambda: live.transient_stop is not None or (guard is not None and guard.is_reached())
    return hooks


def _sort_progress(live: "sleep_drain.BatchLive"):
    def cb(done: int, total: int) -> None:
        live.sort_done, live.sort_total = int(done), int(total)
    return cb


def _decide_progress(live: "sleep_drain.BatchLive"):
    def cb(done: int, total: int) -> None:
        live.decide_done, live.decide_total = int(done), int(total)
    return cb



def _stage2_summary(creates: int, updates: int, relationships: int, saves_names_held: int = 0) -> str:
    """Stage 2's one log line; the held-name count (G245) is an integer, never a name."""
    held = f", {saves_names_held} name(s) met only in saves held" if saves_names_held else ""
    return f"Stage 2 complete: {creates} new entities, {updates} updates, {relationships} relationships{held}"

async def _run_stages(
    settings: Settings, cycle_id: str, memory_path: Path, *, user_triggered: bool = True,
    batch: BatchPlan | None = None,
) -> _StageOutcome:
    """The LLM-dependent pipeline. Returns what it achieved; never runs the tail.

    ``batch`` (a drain's batch, ``_drain``): reads only ``batch.only_ids`` with
    the engine the drain resolved once, skips the cap (the drain owns the queue's
    counters), runs the once-per-drain work (decay, Stage 5.57's page reads) only
    when the plan says so, and prefixes its progress sentence. Everything else —
    every stage, Stage 5's write, the commit — is the cycle as it always was.
    """
    label = batch.label if batch is not None else ""
    ds = batch.ds if batch is not None else None
    live = ds.live if ds is not None else None
    guard = (getattr(ds, "guard", None) or getattr(ds, "spend", None)) if ds is not None else None
    decay_only = bool(batch is not None and batch.decay_only)
    # Only ever a kwarg when False: tests stub these seams with fixed signatures.
    decay_kw = {} if (batch is None or batch.decay) else {"decay": False}

    def _say(text: str) -> None:
        _state.progress = f"{label}{text}"

    # M5e: ensure the runtime predicate-normalization map exists (idempotent,
    # non-clobbering) so Stage 2 predicate folding + Stage 3 cardinality keying
    # have a controlled vocabulary to key on.
    try:
        from api.services import predicates
        predicates.install_predicate_map(memory_path)
    except Exception as e:
        logger.warning(f"predicate map install skipped: {type(e).__name__}: {e}")

    # Collect unprocessed episodes
    if batch is None:
        episodes = await asyncio.to_thread(_get_unprocessed_episodes, memory_path)
    elif decay_only:
        episodes = []
    else:
        episodes = await asyncio.to_thread(_get_unprocessed_episodes, memory_path, only_ids=set(batch.only_ids))
    # G235: text the person removed that some writer brought back comes out again, before anything below reads it.
    from api.services import sensitive_flags

    await asyncio.to_thread(sensitive_flags.reapply_waiting, episodes)
    # Ruling 98 (4): a turn naming something the person deleted, brought in by any writer, is masked before a read.
    from api.services import delete_tombstone

    await asyncio.to_thread(delete_tombstone.mask_loaded, memory_path, episodes)
    # G104 (owner 2026-11-03): a conversation read before and edited since is a revision of it — diffed against the
    # version Sleep read (git's), read where it changed, its spans moved and what only the removed text said closed.
    revisions = await asyncio.to_thread(episode_revision.attach, memory_path, episodes) if episodes else {}
    if not episodes and not decay_only:
        logger.info("No unprocessed episodes found, skipping")
        _state.progress = "No unprocessed episodes"
        return _StageOutcome()

    # Episode cap (sleep-control) — bound one cycle's worst-case wall-clock
    # instead of letting it scale with however large the queue is (spec: a
    # first-run queue on the live bank has ~1,200 episodes of history, and
    # the agent rung's own timing measurement is ~200-350 subprocess calls
    # PER 20 episodes, ~90% serialized). Episodes beyond the cap are simply
    # never handed to Stage 1 — they stay `processed: false` on disk exactly
    # as they already were, so this is a slice, not a mutation, and the next
    # trigger picks up right where this one left off.
    if batch is None:
        total_unprocessed = len(episodes)
        cap = max(1, int(
            getattr(settings, "sleep_max_episodes_per_cycle", DEFAULT_EPISODE_CAP)
            or DEFAULT_EPISODE_CAP
        ))
        _state.episodes_queued = total_unprocessed
        _state.episode_cap = cap
        if total_unprocessed > cap:
            episodes = episodes[:cap]
            logger.warning(
                f"Episode cap reached: processing {cap} of {total_unprocessed} "
                f"queued episodes this cycle, the remaining "
                f"{total_unprocessed - cap} stay queued for the next cycle"
            )
        else:
            logger.info(f"Found {total_unprocessed} unprocessed episodes")
        _state.episodes_total = len(episodes)

        # G125: what this cycle will read, by source — set once, from the capped
        # slice, so the study list's denominators never move mid-cycle.
        by_origin: dict[str, int] = {}
        for ep in episodes:
            key = str(ep.get("queue_origin") or ep.get("origin") or "unknown")
            by_origin[key] = by_origin.get(key, 0) + 1
        _state.queue_by_origin = by_origin
    _state.batch_total = len(episodes)

    # Fix round 1, M1 (part 2): resolution moved to AFTER the idle-episode
    # return above — an idle cycle must never touch the connections registry
    # at all, not even the bounded cache-first probe. "auto" (and a default
    # install with the Use-for-Sleep toggle on) can shell out to vendor CLIs
    # on a cold cache, so it is resolved ONCE here, only on a cycle with real
    # work, and the concrete mode travels down as a copy for the rest of this
    # pipeline. The caller's Settings is never mutated: get_settings() is
    # lru_cached and shared with every request handler.
    from api.services import engine_select
    if batch is None:
        settings, engine_why = await engine_select.resolve_settings(
            settings, user_triggered=user_triggered,
        )
    else:
        # A drain resolves once and pins the pair: "Auto" must not land on
        # another (paid) engine at batch 9.
        settings, engine_why = batch.resolved
    _state.last_engine = _engine_label(settings)
    _state.engine_detail = engine_why
    if _state.last_engine == "codex-cli" and not decay_only:
        # The ChatGPT plan reports no per-call usage: bracket the cycle with two
        # snapshots so the ledger can say how far its window moved.
        from api.services import cycle_usage
        await cycle_usage.begin_codex(cycle_id)
    logger.info(
        f"Sleep cycle {cycle_id} started, engine: {_state.last_engine}, "
        f"model: {engine_select.author_model(settings)}"
    )
    await _load_model_client(settings)

    # Sleep control — safe point: nothing has touched disk or spawned a
    # subprocess yet, so a cancel requested any time before this (including
    # while `resolve_settings` above was resolving the engine) aborts clean.
    if _state.cancel_requested:
        return _cycle_cancelled()

    # G74(a) pre-flight: ask the engine whether it can work BEFORE spending a
    # spawn per episode discovering it cannot. Only on a cycle with real work,
    # so an idle bank never shells out, and ollama/litellm cycles never touch
    # the CLI at all. Fix round 1, M1: resolved from the connections
    # registry's cache first (`_probe_engine_cheaply`) — genuinely no
    # subprocess in the common case — with a short-timeout spawn only as a
    # cold-cache fallback.
    if decay_only:
        pass   # no episode is read, so no engine is asked
    elif engine_select.no_engine(settings):
        # Ruling 2026-10-19: Auto found no plan and no local model, and an API key reads only when the person chose
        # it — so nothing is read and nothing is spent. Stopped before Stage 1, said in words, the queue intact.
        detail = str(settings.no_engine_reason)
        logger.error(f"Sleep cycle {cycle_id} stopped before Stage 1, no engine")
        _state.engine_detail = engine_why
        _state.error = detail
        _state.progress = f"Failed: {detail}"
        return _StageOutcome(stop=sleep_drain.DrainStop("engine", detail))
    elif _state.last_engine == "claude-cli":
        ok, detail = await _probe_engine_cheaply(settings)
        _state.engine_detail = detail
        if not ok:
            logger.error(f"Sleep cycle {cycle_id} aborted before Stage 1: {detail}")
            _state.error = detail
            _state.progress = f"Failed: {detail}"
            return _StageOutcome(stop=sleep_drain.DrainStop("engine", detail))
    elif _state.last_engine == "codex-cli":
        # R-E18: one read-only `codex app-server` probe (≈0.5 s, no quota)
        # answers signed-in, plan-vs-API-key and "limit already reached"
        # BEFORE the first spawn, and names the plan's current default model
        # when the person never picked one (R-E17) — every call this cycle
        # then passes an explicit `-m`, and the Cicada-Author trailer is a
        # real id that came from model/list, never from this file.
        from api.services import codex_engine

        ok, detail, default_model = await codex_engine.preflight()
        _state.engine_detail = detail
        if not ok:
            logger.error(f"Sleep cycle {cycle_id} aborted before Stage 1: {detail}")
            _state.error = detail
            _state.progress = f"Failed: {detail}"
            from api.services import plan_limits

            # A used-up plan is a pause the person waits out; a sign-out is not. The
            # snapshot's own reset time rides along so the app can lift the pause when it passes.
            if detail.startswith(plan_limits.CODEX_LIMIT_LEAD):
                return _StageOutcome(stop=sleep_drain.DrainStop(
                    "plan_limit", detail, codex_engine.last_limit_resets_at()))
            return _StageOutcome(stop=sleep_drain.DrainStop("engine", detail))
        if default_model and not (getattr(settings, "codex_model", "") or "").strip():
            settings = settings.model_copy(update={"codex_model": default_model})
            # The "started" line above logged before this was known.
            logger.info(f"Sleep cycle {cycle_id}, ChatGPT plan default model: {default_model}")
        if guard is not None:
            # The reserve line, read from the snapshot this pre-flight already took (no second probe).
            guard.observe_snapshot(codex_engine.last_snapshot())
    elif engine_select.claude_key_model(settings):
        # G237: a run on a Claude key reads the key's model list when the last answer is over a day old (a read that
        # bills nothing, 6 s at most; a failure waits a day), and says when a retired id moved forward.
        from api.services import anthropic_models

        await asyncio.to_thread(anthropic_models.refresh_if_stale)
        moved = anthropic_models.forwarded_sentence(engine_select.claude_key_model(settings))
        if moved:
            _state.engine_detail = engine_select.run_detail(engine_why, moved)
    elif _state.last_engine in engine_select.CLI_ENGINE_LABELS:
        # G49/G50: the person's own Cursor, OpenCode or Grok — installed, signed in, the saved model still offered
        # and on a plan, all BEFORE the first spawn; a refusal names the exact command or choice that fixes it.
        from api.services import cli_engines

        spec = cli_engines.BY_LABEL[_state.last_engine]
        ok, detail, fill_model = await cli_engines.preflight(spec, settings)
        # Ruling 46: a run keeps the sentence that names what ran (Auto's landing, Cursor's billing note) before the
        # pre-flight's own line; a refusal says only what fixes it.
        _state.engine_detail = engine_select.run_detail(engine_why, detail) if ok else detail
        if not ok:
            logger.error(f"Sleep cycle {cycle_id} aborted before Stage 1: {detail}")
            _state.error = detail
            _state.progress = f"Failed: {detail}"
            return _StageOutcome(stop=sleep_drain.DrainStop("engine", detail))
        if fill_model:
            settings = settings.model_copy(update={"cli_engine_model": fill_model})
            logger.info(f"Sleep cycle {cycle_id}, {spec.name} model: {fill_model}")

    # Stage 1: Entity & Relationship Extraction
    _say(f"Stage 1/5: Extracting entities from {len(episodes)} episodes...")
    logger.info(f"Stage 1: Extracting entities from {len(episodes)} episodes")
    from api.services.entity_extractor import extract

    def _tick_stage1() -> None:
        _state.stage1_progress += 1

    def _on_episode_done(ep: dict) -> None:
        origin = str(ep.get("queue_origin") or ep.get("origin") or "unknown")
        _state.read_by_origin[origin] = _state.read_by_origin.get(origin, 0) + 1

    flagged: dict[str, list[str]] = {}
    reserve_stop = None
    if guard is not None and guard.is_reached() and not decay_only:
        # Still past the line before a single paid read (a Continue into a window that is
        # still full, or the ChatGPT snapshot the pre-flight just took): pause at once.
        return _StageOutcome(stop=_line_stop(guard))

    if decay_only:
        extracted = []
    else:
        hooks: dict = {}
        if live is not None:
            hooks = _batch_hooks(live, guard, batch.ds)

        def _on_sensitive(ep: dict, kinds: dict, engine: str | None, held: dict) -> None:
            # G235: recorded before the send, so what an engine was handed is on the record whatever happens next.
            sensitive_flags.note_read(ep, kinds, engine, held=held)
            flagged[str(ep["id"])] = sorted(kinds)

        hooks["on_sensitive"] = _on_sensitive
        extracted = await extract(
            episodes, settings, cancel_check=_cancel_requested,
            progress_callback=_tick_stage1, on_episode_done=_on_episode_done,
            **(_accepting(extract, **hooks) if hooks else {}),
        )
    if ds is not None:
        # G235: what the run line says, kept on the run across its batches. Ids and kinds, never a word.
        ds.sensitive.update(flagged)
        ds.replaced_ids.update(str(e["id"]) for e in episodes if episode_scrub.REDACTED in str(e.get("content") or ""))
    total_entities = sum(len(e.get("entities", [])) for e in extracted)
    total_rels = sum(len(e.get("relationships", [])) for e in extracted)
    logger.info(f"Stage 1 complete: {total_entities} entities, {total_rels} relationships extracted")
    # `_state.stage` (stages COMPLETED) moves to 1 only once Stage 1 is known to have read something (below): a batch
    # Stage 1 failed outright leaves it at 0, so the strip's failed stage is Read, never Sort (2026-11-03).

    # Sleep control — safe point: Stage 1 only ever computed `extracted` in
    # memory (no disk write, `write_started` is still False), so a cancel
    # requested during the fan-out (which itself stopped scheduling new
    # episodes the moment it saw the flag — see `entity_extractor.extract`)
    # aborts clean here, discarding whatever partial extraction completed.
    # Checked BEFORE the total-Stage-1-failure check below: a cancelled
    # cycle is not a failure and must not be reported as one.
    if _state.cancel_requested:
        _state.stage = 1
        return _cycle_cancelled()

    if live is not None:
        for ep_id in live.timeouts:
            batch.ds.timeout_attempts[ep_id] = batch.ds.timeout_attempts.get(ep_id, 0) + 1
        if live.transient_stop is not None and live.transient_stop.offline and (live.pause_class or _ae_breaker()):
            # A plan limit or an engine fix met in the same batch outranks the network wait: the batch takes the
            # pause-class path below (the breaker's reset time, or the fix); the offline ids stay requeued.
            live.transient_stop = None
        if live.transient_stop is not None:
            # A newly affected id or a positive connection interruption dooms
            # this leg. Keep per-id observations but discard its content work.
            for ep_id in live.timeouts:
                live.failed.pop(ep_id, None)
            live.engine_failed.update(live.timeouts)
            return _StageOutcome(stop=live.transient_stop)
        for ep_id in live.timeouts:
            # Each repeated id failed across legs. _fold charges its second
            # content attempt and parks it, allowing this drain to finish.
            batch.ds.attempts[ep_id] = max(batch.ds.attempts.get(ep_id, 0),
                                          batch.ds.timeout_attempts[ep_id] - 1)

    # A drain's per-conversation outcomes (Sleep page v5): who could not be read and why,
    # and whether the ENGINE is what failed (never counted against a conversation).
    unread_content: dict[str, str] = {}
    pause_class = False
    pause_sentence: str | None = None
    if live is not None and not decay_only:
        got = {r["episode_id"] for r in extracted if r.get("episode_id")}
        for ep in episodes:
            i = ep["id"]
            if i in got or i in live.skipped or i in live.engine_failed:
                continue
            if i not in live.failed and _ae_breaker():
                # No hook named it, but the plan's breaker tripped in this batch: the engine's trouble.
                live.engine_failed.add(i)
                live.pause_class = True
                live.pause_sentence = live.pause_sentence or _ae_breaker()
                continue
            unread_content[i] = live.failed.get(i, "other")   # no hook fired (a stub): unknown, content-class
        pause_class, pause_sentence = live.pause_class, live.pause_sentence
    if hasattr(guard, "settle_reserve"):
        # A read that reached the reading line asked whether the question steps need their part: the final word, off the loop.
        await asyncio.to_thread(guard.settle_reserve)
    if guard is not None and guard.is_reached() and not decay_only:
        reserve_stop = _line_stop(guard)

    # An unnamed rejection can be the input's fault only with evidence that
    # the engine works. A sole retry may use this run's already-filed work:
    # its first attempt ran beside a healthy input. Fresh ids and all-failing
    # multi-input retries cannot borrow evidence from an earlier batch.
    unnamed_content = live is not None and (bool(live.read) or (
        len(episodes) == 1 and bool(batch.ds.filed_ids)
        and batch.ds.attempts.get(episodes[0]["id"], 0) > 0))

    # Resumable queue — hard stop if EVERY episode failed Stage 1 (wrong
    # model id, exhausted credits, total outage). Abort with the queue
    # untouched instead of running the rest of the pipeline on nothing and
    # committing a misleading empty "completed" cycle. Re-running after
    # fixing the cause retries the whole batch.
    if episodes and not extracted and reserve_stop is not None and not pause_class and not _ae_breaker():
        # Nothing was read because the reserve line said stop, not because anything failed.
        return _StageOutcome(stop=reserve_stop, unread={
            i: r for i, r in unread_content.items() if i in live.failed} if live is not None else {})
    if (episodes and not extracted and live is not None and not pause_class and not _ae_breaker()
            and unread_content and all(i in live.failed for i in unread_content)
            # Without healthy-read evidence, unnamed CLI failures retain the
            # whole-engine guard below and charge no conversation attempts.
            and all(r != "other" or (i in live.unnamed_failed and unnamed_content)
                    for i, r in unread_content.items())):
        # Every conversation failed for ITS OWN reasons (empty answers, timeouts): not an
        # engine failure — nothing to commit, no error, each one gets its retry or is parked.
        _state.progress = f"{label}Could not read {len(unread_content)} conversation(s)"
        return _StageOutcome(unread=unread_content)
    if episodes and not extracted:
        msg = _stage1_failure_message(_state.last_engine or "litellm", _state.engine_detail,
                                      cause=live.engine_cause if live is not None else None,
                                      scheduled=not user_triggered)
        # Fix round 1, L2: `engine_detail` is now set on EVERY resolved
        # cycle (Task 7), not just an agent-rung pre-flight abort — a plain
        # byok install's `engine_detail` is just "why we're on byok"
        # ("no Sleep engine chosen…"), not a diagnosis of a Stage-1 API
        # failure, so appending it here read as confusing noise on an
        # install that never chose an engine at all. Only the claude-cli
        # rung's detail (the pre-flight probe's own sentence, e.g. "signed
        # out — run `claude auth login`") is actually diagnostic.
        if _state.last_engine in engine_select.PLAN_ENGINES and _state.engine_detail:
            msg = f"{msg} ({_state.engine_detail})"
        logger.error(msg)
        _state.error = msg
        _state.progress = f"Failed: {msg}"
        from api.services import agent_engine as _ae

        breaker = _ae.breaker_reason()
        return _StageOutcome(stop=(
            sleep_drain.DrainStop("plan_limit", breaker, _ae.breaker_resets_at(), _ae.breaker_kind()) if breaker
            else sleep_drain.DrainStop("engine", msg)))
    _state.stage = 1

    # G104 (2026-11-25): where an edited conversation's re-read words a claim's relationship under another predicate with
    # another day the changed lines say, the small judge and then the main model are asked whether the two are the same
    # relationship — before Stage 2 opens the write window (pages read only); applied in Stage 5.56 (`revision_pairs`).
    revision_verdicts: list = []
    revision_support: dict = {}
    if revisions and not decay_only:
        try:
            from api.services import revision_pairs, value_alignment

            _read_now = {e.get("episode_id") for e in extracted}
            _edited = {i: r for i, r in revisions.items() if i in _read_now}
            if _edited:
                _pairs_read = await asyncio.to_thread(
                    revision_pairs.read, memory_path, _edited, extracted,
                    value_alignment.judge_for(settings, stage=revision_pairs.STAGE),
                    value_alignment.judge_for(settings, main=True, stage=revision_pairs.STAGE),
                    settings=settings, cancelled=_cancel_requested)
                revision_verdicts = _pairs_read.verdicts
        except Exception as e:  # noqa: BLE001 - a reading is an addition: no reading, the claims stay as they are
            logger.warning(f"Revision pairs skipped: {type(e).__name__}")
        try:
            # G104 (2026-12-06): where the facts an edit would withdraw, or cannot place, are still said (another
            # conversation, or the version read), located word for word (`revision_support`); pages read only.
            from api.services import revision_support as _rs, value_alignment

            _read_now = {e.get("episode_id") for e in extracted}
            _edited = {i: r for i, r in revisions.items() if i in _read_now}
            if _edited:
                _support_read = await asyncio.to_thread(
                    _rs.read, memory_path, _edited,
                    value_alignment.judge_for(settings, stage=_rs.STAGE),
                    value_alignment.judge_for(settings, main=True, stage=_rs.STAGE),
                    cancelled=_cancel_requested)
                revision_support = _support_read.found
        except Exception as e:  # noqa: BLE001 - a reading is an addition: no reading, the claims stay as they are
            logger.warning(f"Revision support skipped: {type(e).__name__}")
    if revisions:
        # G104 shape 1: a re-read claim from unchanged words reaches Stage 2 only as a replacement both readings agreed on.
        from api.services import revision_pairs as _rp

        if _dropped := _rp.keep_paired(extracted):
            logger.info(f"Revision pairs: {_dropped} candidate(s) from unchanged lines left as first read")

    # Stage 2: Entity Resolution & Deduplication
    _say("Stage 2/5: Resolving entities...")
    logger.info("Stage 2: Resolving entities against existing graph")
    if batch is not None and not await _open_window(memory_path):
        # A writer admitted before the flag still holds the bank: read nothing, file nothing — the batch's
        # conversations stay waiting and the run pauses (`busy`), never reads past a live holder (G183 round 1).
        _state.writing = False
        _say(f"Paused: {WINDOW_BUSY}")
        return _StageOutcome(stop=sleep_drain.DrainStop("busy", WINDOW_BUSY))
    # (A plain cycle opened its window at the run's start.) The pages Stage 5 rewrites are read from here.
    # Every page in the bank, parsed: off the event loop, as is everything Stage 5 reads or writes
    # below — on the loop each step froze every request (`GET /sleep/status` measured at seconds
    # per batch on a 3,600-page bank) for as long as it ran.
    existing = await asyncio.to_thread(_load_existing_entities, memory_path)
    # G104 slice 3 (T6): a pending line's first-read PROSE that only the removed text said never seeds a page Stage 2
    # births from that line in this very drain — dropped here, before it, counted at Stage 5.575.
    _state.held_prose_dropped = 0
    if revisions and not decay_only:
        try:
            from api.services import revision_cascade

            _read_now = {e.get("episode_id") for e in extracted}
            _state.held_prose_dropped = await asyncio.to_thread(
                revision_cascade.drop_held_prose, memory_path,
                {i: r for i, r in revisions.items() if i in _read_now}, words_taken=_words_taken)
        except Exception as e:  # noqa: BLE001 - the cascade never costs the cycle
            logger.warning(f"Stage 2 held prose drop failed: {type(e).__name__}")
    from api.services.entity_resolver import resolve, resolve_off_loop
    if decay_only:
        resolved_result = {"changes": [], "relationships": [], "episode_cooccurrences": {}, "name_to_id": {}}
    else:
        resolved_result = await resolve_off_loop(
            extracted, existing, settings, cancel_check=_cancel_requested,
            **(_accepting(resolve, progress_callback=_sort_progress(live)) if live is not None else {}))
    resolved_changes = resolved_result["changes"]
    resolved_edges = resolved_result["relationships"]
    episode_cooccurrences = resolved_result.get("episode_cooccurrences", {})
    creates = sum(1 for r in resolved_changes if r.get("action") == "create")
    updates = sum(1 for r in resolved_changes if r.get("action") == "update")
    _state.saves_names_held = int(resolved_result.get("saves_names_held", 0) or 0)   # G245, Track 2c
    logger.info(_stage2_summary(creates, updates, len(resolved_edges), _state.saves_names_held))
    _state.entities_created = creates
    _state.entities_updated = updates
    _state.relationships_created = len(resolved_edges)
    _state.stage = 2

    # Sleep control — safe point: still nothing on disk. Stage 2's own
    # per-name judging loop already stopped early on the same flag (see
    # `entity_resolver.resolve`), so this catches a cancel that arrived
    # after the loop's last iteration but before Stage 3 starts.
    if _state.cancel_requested:
        return _cycle_cancelled()

    # Stage 3: Conflict Resolution & Pruning
    _say("Stage 3/5: Resolving conflicts...")
    logger.info("Stage 3: Conflict resolution & temporal decay")
    from api.services.conflict_resolver import resolve_and_prune
    from api.services import fact_fold
    changes = await resolve_and_prune(
        resolved_changes, existing, settings, **decay_kw,
        # G148: a fact a page already states in full is not added again — the small judge, one ask and one check a page.
        **_accepting(resolve_and_prune, fact_judge=fact_fold.judge_for(settings)),
        # A pause must be able to land between pages (each is a paid call), and the strip counts them.
        **(_accepting(resolve_and_prune, cancel_check=_cancel_requested,
                      progress_callback=_decide_progress(live)) if live is not None else {}),
        **(_accepting(resolve_and_prune, prose=batch.prose) if batch is not None else {}),
        **(_accepting(resolve_and_prune, finish=batch.finish) if batch is not None and batch.finish is not None else {}))
    from api.services import prose_owed
    # A page whose article waits for a read (`lazy_articles`, ruling 70 amended 2026-12-09) is not owed to this run's finishing pass.
    _state.prose_deferred = sum(1 for c in changes if c.get(prose_owed.KEY) and not c[prose_owed.KEY].get("waits"))
    logger.info(f"Stage 3 complete: {len(changes)} total changes")
    _state.stage = 3

    # Sleep control — safe point: Stage 3 makes an engine call or two per page it
    # updates (and stops between pages on a cancel) but writes nothing — still nothing on disk.
    if _state.cancel_requested:
        return _cycle_cancelled()

    # Stage 4: Pattern Detection & Skill Extraction
    _say("Stage 4/5: Extracting skills...")
    logger.info("Stage 4: Pattern detection & skill extraction")
    from api.services.skill_extractor import detect_patterns
    # `run_finish`: with ``sleep_finish_once`` a batch leaves its habits and open questions to the run's finishing pass.
    later = batch is not None and not decay_only and run_finish.on(settings)
    habits = None
    if batch is not None and batch.finish is not None and batch.finish.reads:
        from api.services import run_habits

        ids = [i for ids in await asyncio.to_thread(run_finish.reads, memory_path, run_finish.HABITS) for i in ids]
        # One whose call gave nothing usable earlier in this pass waits for the next run.
        missed = [i for i in ids if i in batch.finish.seen]
        ids = [i for i in ids if i not in batch.finish.seen]
        habits = (await run_habits.find(memory_path, ids, existing, settings, max_calls=batch.finish.calls)
                  if ids else run_habits.Found())
        batch.finish.seen.update(habits.unread)
        batch.finish.habits_left = bool(habits.later)
        habits.unread = [*missed, *habits.unread, *habits.later]
        skills = habits.skills
        logger.info(f"Stage 4: habits looked for over {len(ids)} conversation(s) of the run, {habits.calls} call(s)")
    elif decay_only or later or grouped_save_read.saves_only_batch(batch):
        skills = []   # a batch of background saves alone has no two conversations for a skill (G246 Track 3)
    else:
        skills = await detect_patterns(
            changes,
            existing,
            settings,
            episode_cooccurrences=episode_cooccurrences,
        )
    # G112 (1): an answer becomes a page only with the conversations it came from — Stage 4's
    # evidence matched to this batch, no model call; the rest is logged and not written. A new
    # page needs two conversations (owner ruling 2026-10-09); a skill seen in one is held in its
    # own store (`skill_hold`) by `settle` in Stage 5. It reads every page's frontmatter (the
    # name index), so it runs off the event loop like the rest (#250).
    from api.services import skill_grounding
    skill_plan = await asyncio.to_thread(
        skill_grounding.ground, skills, changes, extracted if habits is None else habits.extracted, memory_path,
        name_to_id=resolved_result.get("name_to_id"),
    ) if skills else skill_grounding.SkillPlan()
    skill_changes = skill_plan.changes
    changes = skill_grounding.without_decay_of(changes, skill_changes)
    logger.info(f"Stage 4 complete: {len(skills)} skills detected, {len(skill_changes)} grounded, "
                f"{len(skill_plan.held)} held for a second conversation")
    _state.skills_detected = len(skill_changes)
    _state.stage = 4

    # Sleep control — the LAST safe point: one more check before Stage 5
    # flips `write_started` and starts putting bytes on disk. Once that
    # happens this cycle no longer checks the flag again — Stage 5 through
    # `_finalize`'s commit runs to completion uninterrupted, so the bank is
    # never left half-written (see the end-of-cycle handling below, which
    # still reports honestly if a cancel arrived after this point).
    if _state.cancel_requested:
        return _cycle_cancelled()

    # Stage 5: Nudge Generation & Versioning
    _say("Stage 5/5: Writing changes...")
    logger.info("Stage 5: Writing entities, nudges, clarifications, and relationships")
    # G286: what this batch read is saved before its first write, and leaves that file only once every step below landed.
    # A disk that cannot take it raises here: nothing is written, nothing is marked read.
    from api.services import agent_engine

    owed = await asyncio.to_thread(
        facts_owed.begin, memory_path, settings, cycle_id, episodes, extracted, resolved_result,
        revised=revisions or (), skills=skill_plan, changes=[*changes, *skill_changes],
        trailers={"engine": _state.last_engine, "sessions": _collect_session_ids(episodes),
                  "authors": agent_engine.models_used() or (
                      [settings.litellm_model] if _state.last_engine == "litellm" and settings.litellm_model else [])})
    # What a run that was stopped left (`run_finish`): read with this one's first batch, not only at an end it may not reach.
    questions_left = batch is not None and batch.index == 1 and not later and bool(
        await asyncio.to_thread(run_finish.reads, memory_path, run_finish.QUESTIONS))
    if batch is not None and not decay_only:
        await asyncio.to_thread(
            run_finish.owe_reads, memory_path, [e.get("id") for e in episodes],
            (run_finish.HABITS, run_finish.QUESTIONS) if later and not grouped_save_read.saves_only_batch(batch)
            else (run_finish.QUESTIONS,))
    reread: set[str] = set()   # edited conversations a failed step leaves unread (`facts_owed`: never replayed)
    # Fix round 1, M3: the FIRST real disk write in the pipeline — everything
    # before this point (Stages 1-4) only computed `changes` in memory. Flip
    # this before the write so a raised exception anywhere from here through
    # `_finalize`'s commit correctly marks the tree as an at-risk one for the
    # tail's connector-poll gate, even though the exception means `_run_stages`
    # never reaches a `return` to report it via `_StageOutcome`.
    _state.write_started = True
    from api.services.inbox_generator import DecayBudget, generate
    # One allowance of NEW decay questions for the whole cycle, drawn on by the
    # entity path here and the claim path in Stage 5.56 (the cap is a setting).
    decay_budget = DecayBudget(getattr(settings, "decay_inbox_cap_per_cycle", 10))
    await generate(changes, skill_changes, memory_path, relationships=resolved_edges,
                   decay_budget=decay_budget)
    await asyncio.to_thread(owed.note, pages=True)   # from here a run that dies is finished by the next, never read again
    # The pending lines Stage 2 promoted leave the store only now that their pages carry what they held
    # (page quality, 2026-10-09): a cancel before Stage 5 kept them. A line holding claims stays until
    # Stage 5.56 writes those claims (`pending_store.take`).
    promoted_pending = resolved_result.get("promoted_pending") or []
    if promoted_pending:
        from api.services import pending_store

        def _take_promoted():
            return sum(1 for name in promoted_pending if pending_store.take(memory_path, name)[1])
        try:
            taken = await asyncio.to_thread(_take_promoted)
            logger.info(f"Stage 5: {taken} promoted pending line(s) left the store")
        except Exception as e:
            logger.warning(f"Stage 5 pending take failed: {type(e).__name__}: {e}")
    # G112: the one-conversation skills go into the skill hold, and the lines a skill page of this
    # batch carried leave it — after the pages exist. A failed hold write is a warning, as Stage 2's
    # own pending writes are: the pages stand.
    if skill_plan.held or skill_plan.promoted:
        try:
            held, taken = await asyncio.to_thread(skill_grounding.settle, memory_path, skill_plan)
            logger.info(f"Stage 5: {held} skill(s) held for a second conversation, "
                        f"{taken} held skill(s) written to their page")
        except Exception as e:
            logger.warning(f"Stage 5 skill hold failed: {type(e).__name__}: {e}")
            owed.fail(facts_owed.SKILLS, e)

    # Stage 5.4: a person known only by their relation to the owner ("Partner") is asked about once its page is
    # written — "What's the name of your partner?" (`role_people`; one question per page, never after "I'd rather
    # not say"). The item rides this cycle's commit like every other question it opens.
    try:
        from api.services import role_people

        def _ask_names():
            return role_people.ask_after_write(
                memory_path, changes, role_people.owner_frontmatter(memory_path, settings))
        asked = await asyncio.to_thread(_ask_names)
        if asked:
            logger.info(f"Stage 5.4: asked for {len(asked)} unnamed person name(s)")
    except Exception as e:
        logger.warning(f"Stage 5.4 name questions failed: {type(e).__name__}: {e}")
    # Stage 5.4b: two person pages holding a relation one person holds at a time (partner, mother, father) — one of
    # them touched by this batch — raise "Is <A> the same as <B>?" once per pair (`role_people.ask_exclusive`); never a
    # merge without the person's answer.
    try:
        from api.services import role_people

        same = await asyncio.to_thread(role_people.ask_exclusive, memory_path, changes, settings)
        if same:
            logger.info(f"Stage 5.4b: asked {len(same)} same-person question(s) about an exclusive relation")
    except Exception as e:
        logger.warning(f"Stage 5.4b exclusive relation questions failed: {type(e).__name__}")

    # Stage 5.4c (ROR-142): a meeting voice this batch left unnamed is asked about once — "In <meeting> you talked
    # with … Who was Speaker 1, the one who said …?" (`meeting_speakers`). Only the person's answer names anyone.
    try:
        from api.services import meeting_speakers, owner_identity

        def _ask_speakers():
            return meeting_speakers.ask_after_read(
                memory_path, extracted, owner=owner_identity.owner_name(memory_path, settings))
        asked_speakers = await asyncio.to_thread(_ask_speakers)
        if asked_speakers:
            logger.info(f"Stage 5.4c: asked who {len(asked_speakers)} unnamed meeting speaker(s) were")
    except Exception as e:
        logger.warning(f"Stage 5.4c meeting speaker questions failed: {type(e).__name__}: {e}")
        owed.fail(facts_owed.SPEAKERS, e)

    # Stage 5.5: Materialize entity-body wikilinks as `mentions` edges so the
    # graph stops ignoring them. Runs after relationships are written so the
    # `mentions` wave merges into the same graph_edges.yaml. Idempotent.
    try:
        from api.services.wikilink_resolver import materialize_wikilink_edges
        n_mentions = await asyncio.to_thread(materialize_wikilink_edges, memory_path, extracted, settings)
        logger.info(f"Stage 5.5: materialized {n_mentions} wikilink `mentions` edges")
    except Exception as e:
        logger.warning(f"Stage 5.5 wikilink materialization failed: {type(e).__name__}: {e}")

    # Stage 5.55: Wire media entities to the entities resolved this cycle by
    # joining on shared source episodes. Bypasses the promotion gate — a
    # saved bookmark connects to existing entities even when the concepts
    # it mentions never cross the 2-conversation threshold.
    try:
        from api.services.media_ingestor import inject_media_edges
        n_media = await asyncio.to_thread(inject_media_edges, memory_path, changes)
        logger.info(f"Stage 5.55: injected {n_media} media `about` edges")
    except Exception as e:
        logger.warning(f"Stage 5.55 media edge injection failed: {type(e).__name__}: {e}")
        owed.fail(facts_owed.MEDIA, e)

    # Stage 5.56 (M5f): CLAIM LAYER — load-bearing in the live cycle now.
    # Runs AFTER the entity path's Stage-5 page writes (so create-pages exist
    # to host the ```claims block) and 5.55 media edges, but BEFORE the hub /
    # edge-regen / index steps (so they project the freshly-written claims).
    # This is ADDITIVE: the legacy entity extraction + conflict_resolver path
    # above keeps working untouched; claims are emitted (Stage 1 projection),
    # trust-reconciled (Stage 3 — no agent claim can close a human claim), and
    # written into the same editable pages (Stage 5 — human prose preserved).
    # `organic_resolution_paths` is threaded to `_finalize` (below) so those
    # exact deletions get the specific `inbox/organic_resolution` trigger.
    organic_resolution_paths: set[str] = set()
    questions_refreshed = False
    # Only a revision Stage 1 read: one it could not stays queued, its claims and prose untouched.
    revisions_read = {i: r for i, r in revisions.items()
                      if i in {e.get("episode_id") for e in extracted}} if revisions else {}
    claim_result: dict = {}
    writing: str | None = facts_owed.CLAIMS   # which part of what was read an error below would lose
    try:
        from api.services import value_alignment
        from api.services.claim_pipeline import run_claim_pipeline
        from api.services.inbox_generator import write_claim_nudges
        # 2026-10-29 (`entity_relations`): what Stage 2's judge said two names are to each other, written as claims by
        # the same projection as Stage 1's relationships (origin ``sleep``: Cicada's reading, never the person's words).
        judged = resolved_result.get("relations") or []
        claim_input = [*extracted, {"episode_id": "", "origin": "sleep", "relationships": judged}] if judged \
            else extracted
        claim_result = await asyncio.to_thread(
            run_claim_pipeline, claim_input, existing, memory_path, settings,
            # G141 PJ-0: Stage 2's own map, so a claim lands where its edge did.
            name_to_id=resolved_result.get("name_to_id"),
            decided_names=resolved_result.get("decided_names"),
            # G148: a value said again in other words is shown to the small judge, one call a page (`value_alignment`).
            value_judge=value_alignment.judge_for(settings),
            # 2026-11-24: a refused new value is read once more by the cycle's main model (`value_alignment.align`).
            value_reread=value_alignment.judge_for(settings, main=True),
            **({"revisions": revisions_read} if revisions_read else {}),
            **({"revision_verdicts": revision_verdicts} if revision_verdicts and revisions_read else {}),
            **({"revision_support": revision_support} if revision_support and revisions_read else {}),
            **decay_kw,
        )
        if why := facts_owed.unwritten(claim_result):
            owed.fail(facts_owed.CLAIMS, why)
        writing, owed.record["nudges"] = facts_owed.QUESTIONS, claim_result.get("nudges") or []
        _state.claims_page_less = int(claim_result.get("claims_page_less", 0) or 0)
        _state.subjects_page_less = int(claim_result.get("subjects_skipped", 0) or 0)
        _state.claims_held = int(claim_result.get("claims_held", 0) or 0)
        _state.claims_released = int(claim_result.get("claims_released", 0) or 0)
        _state.claims_hold_capped = int(claim_result.get("claims_hold_capped", 0) or 0)
        _state.claims_waiting = int(claim_result.get("claims_waiting", 0) or 0)
        _state.saves_folded = int(claim_result.get("saves_folded", 0) or 0)
        _state.saves_closed = int(claim_result.get("saves_closed", 0) or 0)
        _state.saves_held_capped = int(claim_result.get("saves_held_capped", 0) or 0)
        nudge_result = await asyncio.to_thread(
            write_claim_nudges, claim_result.get("nudges", []), memory_path, decay_budget=decay_budget
        )
        writing, owed.record["nudges"] = None, []

        # G60 §2.3 — re-score the OPEN questions against the freshly-written
        # claims (bump/re-order, organic resolution, stale escalation). Runs
        # AFTER write_claim_nudges so this cycle's new competing values are
        # already merged into their open question.
        from api.services import inbox_questions
        from api.services.claim_pipeline import claims_on_demand

        def _refresh_questions():
            from api.services import inbox_service

            return inbox_questions.refresh_open_questions(
                memory_path,
                claims_on_demand(memory_path),
                str(datetime.now().date()),
                stale_after_days=settings.inbox_stale_after_days,
                keep_values=lambda item: inbox_service.keep_values_of_closed_question(settings, item),
            )

        refresh = await asyncio.to_thread(_refresh_questions)
        _state.questions_refreshed = refresh["bumped"] + refresh["escalated"]
        _state.organic_resolutions = refresh["organic_resolutions"]
        organic_resolution_paths = set(refresh.get("resolved_paths") or [])
        questions_refreshed = True
        logger.info(
            f"Stage 5.56: refreshed {refresh['bumped']} question(s), "
            f"escalated {refresh['escalated']}, "
            f"organically resolved {refresh['organic_resolutions']}"
        )
        logger.info(
            f"Stage 5.56: claim layer wrote {claim_result.get('pages_changed', 0)} page(s), "
            f"{claim_result.get('claims_written', 0)} claims across {claim_result.get('subjects_written', 0)} "
            f"pages reconciled "
            f"({claim_result.get('claims_page_less', 0)} claim(s) on "
            f"{claim_result.get('subjects_skipped', 0)} page-less subject(s) neither written nor held; "
            f"{claim_result.get('claims_held', 0)} held for a pending name, "
            f"{claim_result.get('claims_released', 0)} released onto their page), "
            f"{nudge_result.get('written', 0)} claim nudges written, "
            f"{nudge_result.get('merged', 0)} merged into open items"
        )
    except Exception as e:
        logger.warning(f"Stage 5.56 claim pipeline failed: {type(e).__name__}: {e}")
        if writing:
            owed.fail(writing, e)

    # Stage 5.565 (ruling 61): what the person said about a book's status, through the book writers, on the claim layer
    # above so a page's fence is read as it now stands. The batch's commit carries it.
    try:
        from api.services import book_said
        said_paths = await asyncio.to_thread(book_said.settle, memory_path, extracted,
                                             name_to_id=resolved_result.get("name_to_id"))
        if said_paths:
            logger.info(f"Stage 5.565: book statuses said in a conversation, {len(said_paths)} file(s) written")
    except Exception as e:
        logger.warning(f"Stage 5.565 book statuses failed: {type(e).__name__}")
        owed.fail(facts_owed.BOOKS, e)
    if facts_owed.CLAIMS in owed.failed and revisions_read:
        # An edited conversation is read again where it changed (git holds the version it is compared with), never
        # replayed: it stays unread, and gets its second try or is parked like any conversation that failed.
        reread, revisions_read = set(revisions_read), {}
    await asyncio.to_thread(owed.retry)   # once more now; what fails again is written by the next run

    # The decay questions this cycle opened, refreshed or turned away — the cap
    # never drops one silently: a deferred page is still below its threshold and
    # raises again next cycle (see `DecayBudget`).
    _state.decay_nudges_deferred = len(decay_budget.deferred)
    _state.decay_nudges_refreshed = decay_budget.refreshed
    if decay_budget.deferred or decay_budget.refreshed:
        logger.info(
            f"Stage 5: decay questions: {decay_budget.written} opened, "
            f"{decay_budget.refreshed} refreshed (already open), "
            f"{len(decay_budget.deferred)} deferred by the cap of {decay_budget.cap}"
        )

    # Stage 5.575 (G104 slice 3, T3, owner 2026-11-23): what a correction left behind beyond the claims — a page only
    # the removed text supported (archived by rule, undoable, never past independent support), an alias it gave, a name
    # held for a page. Engine-free, in this batch's window and commit, BEFORE 5.58 so a page archived here costs
    # `revision_prose` no engine call. The questions it would withdraw are only returned: they are settled after the
    # commit by `inbox_tend`'s `source_corrected` rule (the cascade never writes `inbox/`).
    corrected_questions: dict[str, str] = {}
    uncorrected: str | None = None
    _state.revision_cascade = None
    if revisions_read:
        try:
            from api.services import revision_cascade

            cascade = await asyncio.to_thread(
                revision_cascade.run, memory_path, revisions_read,
                revised_out=claim_result.get("revised_out") or {},
                held_withdrawn=len(claim_result.get("held_withdrawn") or ()),
                prose_dropped=int(getattr(_state, "held_prose_dropped", 0) or 0),
                new_pages={str(r.get("id")) for r in resolved_changes if r.get("action") == "create"})
            if cascade.revised:
                _state.revision_cascade = cascade.as_dict()
                corrected_questions = cascade.corrected()
            uncorrected = UNCORRECTED if cascade.failed else None
            if cascade:
                logger.info(f"Stage 5.575: corrections reached {cascade.counts()}")
        except Exception as e:  # noqa: BLE001 - the cascade never costs the cycle
            logger.warning(f"Stage 5.575 revision cascade failed: {type(e).__name__}")
            uncorrected = UNCORRECTED

    # Stage 5.58 (G104 slice 2, owner 2026-11-03): a page whose prose was written from a conversation that has since
    # revised itself says what the conversation says now — the passages that carried the old words, one engine call a
    # page at most, never over the person's or an agent's own words (those become one inbox question a page), History
    # keeping the change dated. Provenance rows into a revised conversation move onto its new body. Before the hubs and
    # index, so they project the corrected pages; committed with this batch under Sleep's trailers.
    prose_report = None
    if revisions_read:
        try:
            from api.services import revision_prose

            prose_report = await revision_prose.run(
                memory_path, settings, revisions_read, closed=claim_result.get("revision_closed") or {},
                days=revision_prose.revised_days(episodes))
            if prose_report.failed or prose_report.left:
                uncorrected = UNCORRECTED   # a page whose call failed, or past the batch's bound, keeps the old words
            if prose_report.calls or prose_report.rows_moved:
                logger.info(f"Stage 5.58: revised conversations, {revision_prose.summary(prose_report)}")
        except Exception as e:  # noqa: BLE001 - prose correction never costs the cycle
            logger.warning(f"Stage 5.58 revision prose failed: {type(e).__name__}")
            uncorrected = UNCORRECTED

    # Stage 5.585 (G104 slice 3, T4): the person is told, not asked — this batch's Corrections record (folded into the run
    # when the batch commits, listed in the commit body) and one dated History line on every page a correction changed,
    # none for a page and conversation Stage 5.58 already wrote one for. Ids and counts only; never costs the cycle.
    _state.corrections_batch = None
    if revisions_read:
        try:
            from api.services import revision_prose

            audit = claim_result.get("audit") or []
            entry = corrections_record.batch_entry(
                _state.revision_cascade,
                withdrawn=sum(1 for a in audit if a.get("action") == "revision_withdrew"),
                superseded=sum(1 for a in audit if a.get("action") == "revised"),
                rewritten=prose_report.rewritten if prose_report is not None else 0,
                revised_out={**(claim_result.get("revised_out") or {}), **(claim_result.get("revision_paired") or {})},
                editors=source_edits.editors(memory_path, sorted({
                    *((_state.revision_cascade or {}).get("revised") or []),
                    *(claim_result.get("revised_out") or {}).values(),
                    *(claim_result.get("revision_paired") or {}).values()})))
            if entry:
                _state.corrections_batch = entry
                await asyncio.to_thread(
                    corrections_record.write_history, memory_path, _state.revision_cascade, today=str(date.today()),
                    skip=prose_report.history_pages if prose_report is not None else None,
                    days=revision_prose.revised_days(episodes))
        except Exception as e:  # noqa: BLE001 - a record is never worth the batch
            logger.warning(f"Stage 5.585 corrections record failed: {type(e).__name__}")

    # Stage 5.6: Regenerate the hub tier + root _index.md from current entities.
    # Deterministic, no LLM; gives small LLMs a filesystem traversal path.
    try:
        from api.services.hub_builder import regenerate_hubs_and_index
        hub_result = await asyncio.to_thread(regenerate_hubs_and_index, memory_path, settings)
        logger.info(f"Stage 5.6: regenerated {hub_result['hub_count']} hubs + _index.md")
    except Exception as e:
        logger.warning(f"Stage 5.6 hub generation failed: {type(e).__name__}: {e}")

    # Stage 5.57 (M5f): link-enrichment subagent — when a saved media link
    # (e.g. a website a person recommended) lacks a meaningful description,
    # a bounded subagent reads + summarizes it and records a `describes`
    # claim + `recommends` claims, with bidirectional ![[…]] transclusion
    # (m5-prep/link-enrichment.md). The page read is the rail's
    # (`default_fetch`) and only behind CICADA_ALLOW_CONNECTOR_FETCH
    # (G61 phase 2 S0, `_link_summarizer`). Offline-safe, LLM-call-capped;
    # any failure logs a warning and continues — the cycle is never hard-blocked.
    #
    # A drain reads pages once, in its last batch: the pass picks its candidates
    # by scanning the bank (never from `changes`), so nothing an earlier batch
    # saved is missed — only the `recommends` person credit, which reads THIS
    # batch's changes, covers just the last batch's episodes (disclosed).
    if batch is None or batch.links:
        try:
            from api.services.link_enrichment import enrich_media_links
            n_enriched = await enrich_media_links(
                memory_path, changes, settings, summarize_fn=_link_summarizer()
            )
            if n_enriched:
                logger.info(f"Stage 5.57: enriched {n_enriched} media link(s)")
        except Exception as e:
            logger.warning(f"Stage 5.57 link enrichment failed: {type(e).__name__}: {e}")

    # Stage 5.7: Regenerate graph_edges.yaml as a valid-only projection of the
    # claims layer (tagged with observer/context/claim_id). No-op on banks
    # with no claims yet, so seeded/legacy edge graphs are not wiped (M5e).
    try:
        from api.services.graph_builder import regenerate_edges_from_claims
        n_edges = await asyncio.to_thread(regenerate_edges_from_claims, memory_path)
        if n_edges:
            logger.info(f"Stage 5.7: regenerated {n_edges} valid-only claim edges")
    except Exception as e:
        logger.warning(f"Stage 5.7 claim-edge regeneration failed: {type(e).__name__}: {e}")

    # Mark ONLY the episodes that successfully extracted this cycle.
    # Episodes whose Stage-1 extraction errored (e.g. a credit cap hit
    # mid-run) are absent from `extracted` and stay `processed: false`, so
    # re-triggering Sleep resumes exactly where it left off instead of
    # re-spending the whole batch. (Empty-content episodes return a
    # zero-entity result, so they ARE here — done, nothing to retry.)
    extracted_ids = {r["episode_id"] for r in extracted if r.get("episode_id")}
    processed_episodes = [ep for ep in episodes if ep["id"] in extracted_ids - reread]
    unread_content.update({i: "other" for i in reread})
    requeued = len(episodes) - len(processed_episodes)
    _state.episodes_processed = await asyncio.to_thread(_mark_episodes_processed, processed_episodes)
    _state.episodes_requeued = requeued
    await asyncio.to_thread(owed.close)
    # Ruling 62: a bare save these conversations name in the person's own words gets its one real read, next run.
    # Inside the batch's window, committed with it (`_finalize`).
    try:
        from api.services import saved_mentions

        woken = await asyncio.to_thread(saved_mentions.wake_mentioned, memory_path, processed_episodes,
                                        at=episode_ids.utc_now_iso())
        if woken:
            logger.info(f"Saved items mentioned: {len(woken)} queued for a read")
    except Exception as e:  # noqa: BLE001 - a later mention wakes it
        logger.warning(f"Saved mentions skipped: {type(e).__name__}")
    # G207: Sleep's reading is the one that counts — what a quick read held provisionally for these is settled.
    try:
        from api.services import awake_read
        await asyncio.to_thread(awake_read.settle, memory_path, [ep["id"] for ep in processed_episodes])
    except Exception as e:  # noqa: BLE001 - a derived record never fails a cycle
        logger.warning(f"awake_read settle skipped: {type(e).__name__}")
    if requeued:
        logger.warning(
            f"Marked {_state.episodes_processed} episodes processed; {requeued} "
            f"failed extraction and remain queued; re-run Sleep to continue"
        )
    else:
        logger.info(f"Marked {_state.episodes_processed} episodes as processed")

    # Sync the vector indexes so Bookworm reflects the post-sleep state.
    # Entity, episode and claims syncs are independent and we want to surface
    # partial failures: if only the episode index fails, the cycle still
    # wrote the markdown graph, committed, and should report success
    # *with a warning* — not a silent pass, not a hard failure.
    #
    # Off the event loop: embedding is synchronous CPU (and, on a hosted
    # embedder, network) work, and inline it froze every other request for its
    # whole duration. Incremental by content hash — a night embeds what it
    # touched, not the whole history (`SqliteVecIndexer._sync_kind`).
    index_warnings: list[str] = await asyncio.to_thread(_sync_vector_indexes, memory_path)

    # G136: the lexical index, brought up to date beside the vectors —
    # independent of the vector indexer, so a missing embedding model never
    # leaves search's FTS half stale. Incremental: `search_index.refresh` diffs
    # the files' (mtime, size) stamps and re-indexes only what moved (a full
    # build only when the file is missing, damaged or of another schema — it is
    # derived and disposable). Off the event loop; /search keeps answering from
    # the previous snapshot (WAL). Same contract as the vector syncs: a failure
    # is a warning on a cycle that still commits.
    try:
        from api.services import search_index

        await asyncio.to_thread(search_index.refresh, memory_path)
    except Exception as e:
        warning = f"search index refresh failed: {type(e).__name__}: {e}"
        logger.warning(warning)
        index_warnings.append(warning)

    # Never silent (G286): facts still owed, and a correction that could not reach every page.
    index_warnings[:0] = [w for w in (await asyncio.to_thread(facts_owed.sentence, memory_path) if owed.failed else None,
                                      uncorrected) if w]
    if index_warnings:
        _state.index_warning = "; ".join(index_warnings)

    if flagged:
        # G235: whatever a later stage wrote, a value of this batch's conversations does not reach the commit.
        try:
            dirty = await _dirty_paths(memory_path)
            await asyncio.to_thread(sensitive_flags.sweep_written, memory_path,
                                    [e for e in episodes if str(e["id"]) in flagged], dirty)
        except Exception as exc:  # noqa: BLE001 - a guard on the way to a commit, never the reason it fails
            logger.warning(f"Sensitive sweep skipped: {type(exc).__name__}")

    # Commit
    from api.services import engine_select

    engine = _state.last_engine or "litellm"
    engine_models = agent_engine.models_used()
    plan = engine_select.PLAN_ENGINES.get(engine)
    try:
        await _finalize(
            memory_path,
            cycle_id,
            # A skill's line names its conversations and their sessions like any page's (G112).
            [*changes, *skill_changes],
            settings,
            organic_resolution_paths=organic_resolution_paths,
            # This batch's own clock (`_run_batch`); a plain cycle's is its run's.
            started=_state.batch_started_monotonic or _state.started_monotonic,
            engine=engine,
            # A plan cycle belongs to its plan's card and is billed against the
            # subscription, not as money (PLAN_ENGINES, R-E22).
            connection=plan[0] if plan else None,
            billing=plan[1] if plan else None,
            # The models the engine ACTUALLY used this cycle — the CLI may
            # route an internal side-call to a different model than the one we
            # asked for (V1d), and the trailer should say so.
            authors=engine_models or None,
            sessions=_collect_session_ids(processed_episodes),
            episode_sessions=_episode_session_map(processed_episodes),
            corrections=_state.corrections_batch,
            lighter=bool(batch is not None and batch.lighter),
            **({} if batch is None else {
                "drain": (batch.drain_id, batch.index, batch.of),
                "subject_suffix": (" (finishing)" if decay_only else
                                   f" (batch {batch.index} of {batch.of})" if batch.of > 1 else ""),
            }),
        )
    except Exception:
        await asyncio.to_thread(owed.uncommitted)   # it is all on disk: the next run commits it as this batch's
        raise

    # Ruling 29 (owner, 2026-10-17): Sleep tends the inbox — after the batch's own commit, still inside its write
    # window, so no person's answer can land between its read and its settle. Questions this batch's conversations
    # touched are answered only by the person's own located words; the small stuff is assumed once per drain (the
    # batch that runs decay). Each settle commits alone, as Sleep's, undoable under "Settled by Sleep".
    if habits is not None:
        await asyncio.to_thread(run_finish.reads_paid, memory_path, run_finish.HABITS, left=habits.unread)
    if not _state.cancel_requested:
        if batch is None:
            await _tend_inbox_safely(memory_path, settings, processed_episodes, run_policy=True, engine=engine,
                                     corrected=corrected_questions)
        else:
            # Each open question is read once over the run's conversations (`run_finish`), not once a batch: in the batch
            # that ends them (before the small stuff is assumed: words come before silence) and in the last one.
            if run_finish.on(settings):
                reading, policy = bool(batch.finish and batch.finish.reads), bool(batch.finish and batch.finish.policy)
            else:
                reading, policy = batch.decay or not batch.keep_cancel or questions_left, bool(batch.decay)
            batches = (await asyncio.to_thread(run_finish.reads, memory_path, run_finish.QUESTIONS)) if reading else []
            if batches or policy or corrected_questions:
                report = await _tend_inbox_safely(memory_path, settings, [], run_policy=policy, engine=engine,
                                                  corrected=corrected_questions, batches=batches)
                if batches and report is not None and report.run_read:
                    await asyncio.to_thread(run_finish.reads_paid, memory_path, run_finish.QUESTIONS)

    # Logo warm-up and the connector poll (final-review H1: the poll must
    # run AFTER `_finalize`'s commit so its own `git add -A` finds a clean
    # tree instead of sweeping the cycle's own uncommitted entity writes
    # into a session-less media commit) now live in the engine-independent
    # tail (`_run_engine_independent_tail`), which `run` executes in its
    # `finally` block on every exit path — not just this happy one.

    # R-E12: a plan stop tripped mid-cycle is the cycle's engine detail and
    # the reason in its requeue note — the plan's own sentence and reset time.
    breaker = agent_engine.breaker_reason()
    if breaker:
        _state.engine_detail = breaker
    requeue_note = _requeue_note(_state.episodes_requeued, breaker)
    # Episode cap: `episodes_queued` (the FULL unprocessed count found before
    # capping) > `episodes_total` (what this cycle actually attempted) means
    # the cap truncated this cycle. Surfaced in the progress sentence — same
    # convention `requeue_note` above already uses — so a capped cycle never
    # reads as a complete pass over the whole queue.
    cap_note = (
        f", episode cap reached: {_state.episodes_total} of "
        f"{_state.episodes_queued} processed, "
        f"{_state.episodes_queued - _state.episodes_total} more queued for the next cycle"
        if batch is None and _state.episodes_queued > _state.episodes_total else ""
    )
    # Sleep control: a cancel that arrived AFTER Stage 5 started writing is
    # too late to stop THIS cycle — by design (see the last safe-point check
    # above) it finishes and commits normally rather than risking a
    # half-written bank. Still worth being honest about in the progress
    # sentence rather than silently swallowing the request.
    cancel_note = ""
    if _state.cancel_requested:
        if batch is None:
            cancel_note = ", cancel requested after writes began; this cycle finished its commit safely"
            _state.cancel_requested = False
        elif not batch.keep_cancel:
            # The drain's last batch: nothing is left to stop.
            _state.cancel_requested = False
        # Any other batch keeps the flag: the drain loop reads it next and stops.
    if _state.index_warning:
        _say(f"Completed with warnings: {_state.index_warning}{requeue_note}{cap_note}{cancel_note}")
        logger.warning(
            f"Sleep cycle {cycle_id} completed with warnings, "
            f"{len(changes)} changes committed; {_state.index_warning}{requeue_note}{cap_note}{cancel_note}"
        )
    else:
        _say(f"Completed{requeue_note}{cap_note}{cancel_note}")
        logger.success(
            f"Sleep cycle {cycle_id} completed, {len(changes)} changes committed"
            f"{requeue_note}{cap_note}{cancel_note}"
        )
    _state.stage = 5
    return _StageOutcome(
        committed=True, questions_refreshed=questions_refreshed,
        filed_ids={ep["id"] for ep in processed_episodes},
        unread=unread_content, pause_class=pause_class, pause_sentence=pause_sentence,
        stop=reserve_stop,
    )


def _get_unprocessed_episodes(
    memory_path: Path, *, only_ids: set[str] | None = None, with_body: bool = True,
) -> list[dict]:
    """Load all episodes with processed: false, sorted by frontmatter timestamp — never an index-only one (a watched
    day, a month's summary, a list save: ``history_index.waits_for_model``, owner ruling 2026-10-18).

    ``only_ids`` keeps just those ids and ``with_body=False`` skips reading each
    body — both filter BEFORE ``f.body()``, so a drain's freeze and its per-batch
    re-scans read frontmatter only and 48 batches never read every waiting body
    48 times.

    Sorting by timestamp (not filename) keeps the queue the Sleep dashboard
    shows aligned with the chronology-aware entity writes in
    ``conflict_resolver.apply_changes``, which use earliest/latest source
    episode timestamps to set ``created`` and ``last_referenced``.
    """
    results: list[dict] = []
    from api.services import history_index, sensitive_flags, turn_extras, turn_signals

    files = bank_index.files(memory_path, "episodes")
    keys: turn_signals.KeyIndex | None = None
    for f in files:
        fm = f.frontmatter
        # Owner ruling 2026-10-18: watch history and list saves are indexed, never read by a model.
        if not history_index.waits_for_model(fm):
            continue
        source = fm.get("source", "unknown")
        if only_ids is not None and str(fm.get("id", f.stem)) not in only_ids:
            continue
        content = f.body() if with_body else ""
        # The owner, 2026-10-28: replies, reactions, forwards and unsends are read by Sleep (`turn_signals`). A reply
        # into another sitting is looked up in the conversation's own record, indexed once per load.
        lookup = None
        if with_body and turn_signals.needs_keys(fm):
            keys = keys or turn_signals.KeyIndex(files)
            lookup = keys.lookup_for(fm)
        signals = turn_signals.signals(fm, content, lookup=lookup) if with_body else []
        results.append({
            "id": fm.get("id", f.stem),
            "content": content,
            # Audit A01: the revision of exactly the text handed to extraction,
            # so retirement never flips a newer capture of the same episode.
            "revision": episode_ids.body_revision(content) if with_body else None,
            "source": source,
            # G9 origin: explicit field if present, else derived from the
            # legacy `source` (origin-and-harness-sync.md §1b). Propagated into
            # extracted claims so each belief records which harness it came from.
            "origin": fm.get("origin") or _derive_origin(source),
            # The group the Sleep page counts it under (`queue_origin`); `origin` above stays the claims' provenance.
            "queue_origin": queue_origin(fm),
            "timestamp": str(fm.get("timestamp", "") or ""),
            # Ruling 39: a feed item's published moment — it makes the episode no time signal (`episode_time`).
            **({"published_at": str(fm["published_at"])} if fm.get("published_at") else {}),
            # G245: a saved item's own post day (when a list showed one) and its link — what a model reading it is told
            # it was posted, and whose site it is (`saved_reading`); the save's own day stays `timestamp`.
            **({"posted": day} if (day := str(fm.get("posted") or "") or save_dates.posted_day(fm.get("url"))) else {}),
            **({"url": str(fm["url"])} if fm.get("url") else {}),
            # Ruling 80 (G245): the marks of the person's own words on a save (a reason, a why-answer, a note, a folder
            # reason) — a save with none is no mention and one source for the 2+ rule (`saved_reading.no_words_of_his`).
            **{key: fm[key] for key in history_index.PERSON_KEYS if fm.get(key)},
            # Ruling 80 / G246 Track 3: a save he talked about is read alone, never in a group (`grouped_save_read`).
            **({history_index.WOKEN_KEY: fm[history_index.WOKEN_KEY]} if fm.get(history_index.WOKEN_KEY) else {}),
            "filepath": f.path,
            # G48: which conversation produced this episode. `session_id` is
            # stamped by the MCP seam at capture; `source_id` is G20's
            # per-thread export id. `_finalize` turns the distinct set into
            # `Cicada-Session:` trailers.
            "session_id": str(fm.get("session_id") or "") or None,
            "source_id": str(fm.get("source_id") or "") or None,
            # Who the `assistant:` lines are (the harness that captured the session): Stage 1 names the agent behind
            # an act in the person's tools, and a claim resting only on its words is its own (`external:<harness>`).
            "harness": str(fm.get("harness") or "") or None,
            "capture_kind": str(fm.get("capture_kind") or "") or None,
            # R-F2 / R-LS7: whose words a folder file holds, for Stage-1 evidence.
            "evidence_kind": str(fm.get("evidence_kind") or "") or None,
            # 2026-10-29: whose words every span is read as — the declared kind, or a saved item's (`authorship`).
            authorship.KEY: authorship.of(fm),
            # G110 gate B2: the dropped-middle marker's range, from the episode's own record.
            "gaps": evidence.gap_ranges(fm, content) if with_body else (),
            # G179: who the other side of a message conversation is (an agent's turns are never the person's).
            "correspondent": fm.get("correspondent") if isinstance(fm.get("correspondent"), dict) else None,
            # G179 groups: who each member is; in a group only the person's own lines are theirs (`promotion`).
            "participants": fm.get("participants") if isinstance(fm.get("participants"), list) else None,
            "group": bool(fm.get("group")),
            # G95 (2026-11-03): a meeting transcript's own record — its recorder and microphone label (`meeting_note`).
            **({"meeting": fm["meeting"]} if isinstance(fm.get("meeting"), dict) else {}),
            # Owner 2026-12-01: which AI app gave a pasted memory (`memory_import`); its claims are that app's.
            **({"memory_provider": str(fm["memory_provider"])} if fm.get("memory_provider") else {}),
            # Ruling 64: a book's own record, which makes it read for what its marks share (`book_marks`).
            **({"book": fm["book"]} if isinstance(fm.get("book"), dict) else {}),
            **({"signals": signals, turn_extras.EXTRAS_KEY: fm.get(turn_extras.EXTRAS_KEY)} if signals else {}),
            # Ruling 36 D4: the hook's own observation of the checkout a harness session ran in (`project_birth`
            # reads the two stored values; nothing opens the path).
            "project_dir": fm.get("project_dir") if isinstance(fm.get("project_dir"), str) else None,
            "workspace_identity": fm.get("workspace_identity") if isinstance(fm.get("workspace_identity"), dict) else None,
            # Ruling 58: Stage 1 is told what a `relayed [...]:` line means, and what project the app said (`relayed_note`,
            # `project_note`); both read this record.
            **({"relay": fm["relay"]} if isinstance(fm.get("relay"), dict) else {}),
            # G235: who read what, and what the person removed (kinds and engines, never a word).
            **({sensitive_flags.KEY: fm[sensitive_flags.KEY]} if isinstance(fm.get(sensitive_flags.KEY), dict) else {}),
            # G95/G104: the stager's edit-in-place record — which body was last consolidated (`episode_revision`).
            **({episode_revision.REVISED_KEY: fm[episode_revision.REVISED_KEY]}
               if isinstance(fm.get(episode_revision.REVISED_KEY), dict) else {}),
        })
    # Order by INSTANT, not by string (G114 R2): a bank holds legacy
    # naive-local stamps beside `Z` and `+00:00` UTC ones, and a lexical sort
    # across those is off by the machine's offset. Fall back on the id (which
    # begins with the date) for episodes missing a parseable timestamp so the
    # sort is stable regardless of filesystem order.
    results.sort(key=_episode_sort_key)
    return results


def _episode_sort_key(r: dict) -> tuple[str, str]:
    return (episode_ids.timestamp_sort_key(r.get("timestamp")), r["id"])


# Legacy `source` -> G9 `origin` derivation (origin-and-harness-sync.md §1b).
# Track I (D4): `claude`, `claude_memory`, `claude_project`, `chatgpt` and
# `gemini_export` are written ONLY by the chat importer (conversations.py), so
# they derive to the export — not to `claude-code`, which credited a claude.ai
# export's claims to the Claude Code harness. `export_origin_migration` stamps
# the files themselves; this keeps a not-yet-migrated bank right meanwhile.
_SOURCE_TO_ORIGIN = {
    "claude": "claude-export",
    "claude_memory": "claude-export",
    "claude_project": "claude-export",
    "chatgpt": "chatgpt-export",
    "gemini_export": "gemini-export",
    "mcp": "claude-code",
    "chatgpt-export": "chatgpt-export",
    "claude-export": "claude-export",
    "telegram": "telegram",
    "rss": "rss",
    "bookmark": "bookmark",
}


def _derive_origin(source: str | None) -> str:
    """Map a legacy episode ``source`` to a G9 ``origin`` harness id, else ``unknown``."""
    s = str(source or "").strip().lower()
    if not s:
        return "unknown"
    if s in _SOURCE_TO_ORIGIN:
        return _SOURCE_TO_ORIGIN[s]
    # Already an origin-shaped value (e.g. codex, cursor) passes through.
    return s


def queue_origin(fm: dict) -> str:
    """The origin the Sleep page groups an episode under (display only — extraction keeps the stamped ``origin``): the
    same as :func:`_derive_origin`, except that a meeting from a known recorder's folder is that recorder's (``hex``), so
    its group wears the recorder's own icon and name instead of a generic folder's. Every list and count the Sleep page
    draws reads this one function, so a group's rows and its number never disagree."""
    origin = str(fm.get("origin") or _derive_origin(fm.get("source")))
    meeting = fm.get("meeting")
    if origin == "folder" and fm.get("folder_kind") == "meetings" and isinstance(meeting, dict):
        from api.services import meeting_transcripts

        if meeting.get("recorder") in meeting_transcripts.RECORDERS:
            return str(meeting["recorder"])
    return origin


def episode_headers(memory_path: Path, processed: bool | None = None) -> list[bank_index.IndexedFile]:
    """Every episode's cached header (``bank_index``: one scandir, a YAML parse only for a file that changed), in the
    cycle's chronology, optionally only the waiting (``processed=False``) or the read ones. No body is read: the Sleep
    page asks for its handful of waiting rows out of thousands, and a body read per episode is what made
    ``GET /sleep/episodes`` cost seconds on a large bank (2026-10-19)."""
    from api.services import history_index

    out: list[bank_index.IndexedFile] = []
    for f in bank_index.files(memory_path, "episodes"):
        if processed is not None and bool(f.frontmatter.get("processed", False)) != processed:
            continue
        if processed is False and not history_index.waits_for_model(f.frontmatter):
            continue   # ruling 62: a queued save a run has not yet indexed waits for nothing; no row, no count
        if f.frontmatter.get(evidence.LOCKED_NOTE_KEY):
            continue   # G234: a retired locked note is no read to list
        if f.frontmatter.get("deleted"):
            continue   # ruling 97: the person deleted it; its words are gone, so no row in either list
        out.append(f)
    out.sort(key=lambda f: _episode_sort_key({"timestamp": str(f.frontmatter.get("timestamp", "") or ""),
                                              "id": str(f.frontmatter.get("id", f.stem))}))
    return out


def episode_row(f: bank_index.IndexedFile) -> dict:
    """One episode as ``list_all_episodes`` lists it; reads its body (the cached header's YAML is not parsed again)."""
    fm = f.frontmatter
    source = fm.get("source", "unknown")
    return {
        "id": fm.get("id", f.stem),
        "timestamp": str(fm.get("timestamp", "") or ""),
        "source": source,
        # G9 origin, same derivation as `_get_unprocessed_episodes` — an explicit `origin:` field if present, else
        # derived from the legacy `source`, so the Sleep debt breakdown groups by the harness-normalized id.
        "origin": queue_origin(fm),
        "title": fm.get("title"),
        "body": f.body() or "",
        "processed": bool(fm.get("processed", False)),
        # G114 R6: who marked it — "sleep" or an agent/harness name. None for every queued episode and every pre-G114
        # processed one.
        "processed_by": (str(fm.get("processed_by")) if fm.get("processed_by") else None),
        "filepath": f.path,
        # What a click on the row copies and the day it shows (`episode_copy`, owner 2026-10-05). The cached header:
        # never an episode's `turns` sidecar, which neither reads.
        "frontmatter": fm,
    }


def episode_rows(files) -> list[dict]:
    """:func:`episode_row` for each file, skipping one that cannot be read — deleted or rewritten unreadable between
    the listing and its body read (capture keeps running). One missing episode never fails the whole list."""
    rows: list[dict] = []
    for f in files:
        try:
            rows.append(episode_row(f))
        except Exception as exc:  # noqa: BLE001 - one unreadable episode must not fail the listing
            logger.debug(f"episode_rows: skipping {f.path.name}: {exc}")
    return rows


def list_all_episodes(memory_path: Path, processed: bool | None = None) -> list[dict]:
    """Every episode (or only the waiting / read ones), sorted by timestamp — the chronology the cycle consumes them
    in (G114 R2). ``GET /sleep/episodes`` pages :func:`episode_headers` itself so it reads only the bodies it sends."""
    return episode_rows(episode_headers(memory_path, processed))


def _load_existing_entities(memory_path: Path) -> list[dict]:
    """Load all existing entity data."""
    entities_dir = memory_path / "entities"
    results: list[dict] = []
    for filepath in sorted(entities_dir.glob("*.md")):
        try:
            parsed = markdown_parser.parse(filepath)
        except Exception as exc:  # noqa: BLE001 - one malformed entity must not abort the cycle
            logger.warning(f"_load_existing_entities: skipping malformed entity {filepath}: {exc}")
            continue
        results.append({
            "id": filepath.stem,
            "frontmatter": parsed.frontmatter,
            "body": parsed.body,
            "filepath": filepath,
        })
    return results


def _mark_episodes_processed(episodes: list[dict]) -> int:
    """Mark episodes as processed in their frontmatter; returns how many.

    Stamps ``processed_by: sleep`` beside the flag (G114 R6) so a
    Sleep-consolidated episode is distinguishable from one an agent marked via
    ``cicada_mark_processed`` (``processed_by: agent`` / the harness name) —
    the two mean different things for what the graph actually received.

    Audit A01: capture keeps running during Sleep, and a resumed session or a
    source-keyed edit rewrites the same episode with ``processed: false``.
    Each file is re-read under ``episode_ids.episode_lock`` — the critical
    section every capture writer holds for its own read-modify-write — and
    retired only when its body is still the revision Sleep selected. A newer
    revision stays ``processed: false`` for the NEXT run: the drain in progress
    counts the id settled (its earlier revision was filed), so a conversation
    that keeps growing can never keep one drain re-reading it. A dict without
    a ``revision`` (a caller that built it by hand) retires as before.
    """
    from api.services import episode_waiting, sensitive_flags

    retired = 0
    for ep in episodes:
        filepath = ep["filepath"]
        with episode_ids.episode_lock(Path(filepath).parent):
            try:
                parsed = markdown_parser.parse(filepath)
            except Exception as exc:  # noqa: BLE001 - one malformed episode must not abort the cycle
                logger.warning(f"_mark_episodes_processed: skipping malformed episode {filepath}: {exc}")
                continue
            selected = ep.get("revision")
            if selected is not None and episode_ids.body_revision(parsed.body) != selected:
                logger.info(f"_mark_episodes_processed: {ep['id']} changed while Sleep read it, left queued")
                continue
            parsed.frontmatter["processed"] = True
            parsed.frontmatter["processed_by"] = "sleep"
            # 2026-12-02: when Sleep read it, so a session that goes on waits from its new turns, not its start.
            episode_waiting.stamp_read(parsed.frontmatter)
            # G95/G104: an episode edited in place says which body was consolidated — this one, now.
            episode_revision.mark_consolidated(parsed.frontmatter)
            sensitive_flags.mark_read(parsed.frontmatter)
            markdown_parser.write(filepath, parsed.frontmatter, parsed.body)
            retired += 1
    return retired


def _collect_session_ids(episodes: list[dict]) -> list[str]:
    """Distinct conversation ids for the episodes consolidated this cycle.

    ``session_id`` (MCP capture, G48) wins over ``source_id`` (G20 export
    thread id); an episode with neither contributes nothing. Sorted so the
    commit message is deterministic, and capped at
    ``git_service.MAX_SESSION_TRAILERS`` so one enormous cycle can't grow the
    message without bound.
    """
    seen: set[str] = set()
    for ep in episodes:
        sid = str(ep.get("session_id") or ep.get("source_id") or "").strip()
        if sid:
            seen.add(sid)
    ids = sorted(seen)
    if len(ids) > git_service.MAX_SESSION_TRAILERS:
        logger.warning(
            f"{len(ids)} conversations in one cycle, recording the first "
            f"{git_service.MAX_SESSION_TRAILERS} as Cicada-Session trailers; "
            "GET /conversations/recent stays complete"
        )
        ids = ids[: git_service.MAX_SESSION_TRAILERS]
    return ids


def _episode_session_map(episodes: list[dict]) -> dict[str, str]:
    """episode id -> its conversation id (``session_id`` wins over
    ``source_id``, same precedence as :func:`_collect_session_ids`).

    PR #20 review fix: the commit-level ``Cicada-Session:`` trailers
    (``_collect_session_ids``) are a flat, cycle-wide set — correct for the
    commit as a whole, but wrong as a per-ENTITY answer when one Sleep run
    batches multiple conversations (every changed entity would otherwise
    claim every conversation). This map lets ``_finalize`` stamp each
    entity's OWN manifest line with only the session(s) of the episode(s)
    that actually touched it.
    """
    mapping: dict[str, str] = {}
    for ep in episodes:
        sid = str(ep.get("session_id") or ep.get("source_id") or "").strip()
        ep_id = str(ep.get("id") or "").strip()
        if sid and ep_id:
            mapping[ep_id] = sid
    return mapping


def _batch_model(authors: list[str], settings: Settings | None) -> str | None:
    """The model a batch's ledger row names (Past sleeps shows it beside the batch): of the models the engine reported,
    the one the batch was read on — the engine's main model (``engine_select.author_model``; a lighter batch carries the
    lighter model there) — else the first. The reported list is sorted by name, so its first entry is whichever name
    sorts first: on a key with a small judge model that was the judge's, and every batch read on the main model was
    shown under the small one (found 2026-11-30). A plan's alias (``sonnet``) matches the one reported name holding it."""
    if not authors:
        return None
    try:
        from api.services import engine_select

        main = str(engine_select.author_model(settings) or "") if settings is not None else ""
    except Exception:  # noqa: BLE001 - a label for Past sleeps, never worth failing a commit
        main = ""
    tail = main.rsplit("/", 1)[-1].strip()
    if tail and tail != "unknown":
        exact = [a for a in authors if a == main or a.rsplit("/", 1)[-1] == tail]
        if exact:
            return exact[0]
        holding = [a for a in authors if tail in a.rsplit("/", 1)[-1]]
        if len(holding) == 1:
            return holding[0]
    return authors[0]


async def _finalize(
    memory_path: Path,
    cycle_id: str,
    changes: list,
    settings: Settings | None = None,
    *,
    organic_resolution_paths: set[str] | None = None,
    started: float | None = None,
    engine: str = "litellm",
    connection: str | None = None,
    billing: str | None = None,
    authors: list[str] | None = None,
    sessions: list[str] | None = None,
    episode_sessions: dict[str, str] | None = None,
    drain: tuple[str, int, int] | None = None,
    subject_suffix: str = "",
    corrections: dict | None = None,
    lighter: bool = False,
) -> None:
    """Commit all changes from the sleep cycle with a structured message.

    ``lighter`` (ruling 80): this batch was old bulk material read on the engine's lighter model. The commit's trailers name
    the models that wrote it (``authors``), so they already say which; the ``sleep_run`` row carries the flag beside its model
    so the run's detail can say what the lighter model read.

    ``drain`` / ``subject_suffix`` (a drain's batch, ``sleep_drain``): ``(drain
    id, batch, batches)`` becomes three ids-only refs on the ``sleep_run`` row so
    the batches of one run can be told apart from separate cycles, and the suffix
    (`` (batch 2 of 12)``) ends the main commit's subject. ``_cycle_kind`` reads a
    trailing ``(decay)`` only, so a batch commit is still a ``sleep`` cycle. The
    G85 ``(decay)`` commit is unchanged — and appears only in the batch that ran
    decay.

    Entity-level lines from ``changes`` have source + trigger; file-level
    additions (nudges, clarifications, graph_edges, etc.) are inferred from
    ``git status`` so the commit message remains a complete manifest.

    ``engine`` / ``connection`` / ``billing`` / ``authors`` (G74(a) Task 6):
    what actually ran. Left to their defaults these reproduce the old
    behaviour exactly — engine ``"litellm"``, connection derived from the
    model via ``telemetry.connection_for_model``, authors derived from
    ``settings`` (main + Stage-2 disambiguation model, when distinct). The
    agent rung passes all four, because ``connection_for_model`` maps any
    model containing "claude" to ``("byok-anthropic", "usage")``: left
    alone, every plan cycle would be attributed to the *disconnected* BYOK
    API-key card and billed as real money. ``authors``, when given, is what
    the engine REPORTED using (``agent_engine.models_used()``) rather than
    what ``settings`` merely CONFIGURED — the Claude CLI can route an
    internal side-call to a different model than the one requested (V1d),
    and the ``Cicada-Author:`` trailers should say so. When ``authors`` comes
    back empty, the settings-derived fallback (``litellm_model`` +
    disambiguation model) applies ONLY when ``engine == "litellm"`` (L2,
    Task 6 review fix round 1) — on any other rung ``settings.litellm_model``
    never ran, so a cycle whose engine failed to record a model gets NO
    author trailer at all rather than a confidently wrong one. ``engine`` is
    also stamped as a single ``Cicada-Engine:`` trailer on the main commit,
    so ``GET /sleep/history`` can report which engine drove each cycle
    instead of leaving the field unextended forever (Ruling 4).

    G85 — the decay-authorship bug: entity changes whose ``trigger`` is
    ``"sleep/decay"`` are purely arithmetic (``conflict_resolver``'s decay
    math runs over EXISTING entities this cycle never referenced — no LLM
    call, no source episode) yet used to be folded into the same commit as
    everything else and stamped with whichever model happened to run
    Stage 1/2 that cycle, inflating that model's ``GET /contributors``
    counts for arithmetic it never touched. They are split into their OWN
    commit FIRST, authored the literal ``"cicada"`` (system maintenance —
    the same literal the inbox-dedup migration already uses), touching only
    the entity files those changes wrote and carrying no engine/session
    trailer (no engine ran). Everything else a decay change indirectly
    causes — e.g. a ``decay_nudge``'s own new inbox item — stays in the
    main commit; only the entity-frontmatter line itself moves. A change
    that fails to split out for any reason (a stem-derived path with no file
    on disk, or the split commit itself failing) degrades — folds back into
    the main commit exactly as before this fix — rather than aborting the
    cycle; see the inline comment at the split for the full contract.

    L1 (Task 6 review, disclosed, not fixed): the split is PATH-granular,
    not hunk-granular — ``commit_paths`` stages the whole entity file.
    Stage 5.56's claim write-back (``claim_pipeline.py``) reaches subjects
    independently of ``referenced_ids`` (via claim-level decay, or a claim
    extracted this cycle for a subject entity_resolver didn't consider
    "referenced"), so on the rare cycle where the SAME entity file picks up
    both a `sleep/decay` entity-level change AND a genuinely LLM-authored
    claim write, the whole file — claim content included — lands in the
    `cicada` commit. This is the inverse of the bug this task fixes (an
    arithmetic change wrongly credited to a model); accepted rather than
    fixed because doing better needs hunk-level (not file-level) staging,
    which git's plumbing here doesn't give for free. Narrow in practice: it
    only fires when a subject is BOTH decay-eligible (unreferenced by
    Stage 2) AND claim-touched (Stage 5.56) in the same cycle.

    ``episode_sessions`` (PR #20 review fix, ``_episode_session_map``): when
    given, each entity manifest line also carries a precise
    ``, sessions: <id>[,<id>...]`` clause derived from THAT entity's own
    ``source_episodes`` — never the whole cycle's session set. Only entities
    whose change carries an episode with a resolvable session gain the
    clause; a decay/archive/conflict change with no episode gets none, and
    ``git_service.get_entity_history`` reports NO sessions (an empty list)
    for those — it never falls back to the commit-level ``Cicada-Session:``
    trailers, which would overclaim every conversation in the batch as that
    entity's own (PR #20 round-2 review fix).

    ``organic_resolution_paths`` (G60 fix round 1): the exact inbox file paths
    ``refresh_open_questions`` deleted this cycle because a later conversation
    answered the question organically. Those paths get the specific
    ``inbox/organic_resolution`` trigger instead of the generic
    ``sleep/inbox_generation`` every other ``inbox/`` write is tagged with.

    ``sessions`` (G48): the distinct conversation ids whose episodes this cycle
    consolidated, recorded as ``Cicada-Session:`` commit-level trailers — this
    IS every conversation the whole cycle touched, and stays as-is (it is
    commit provenance, not entity provenance). User-action commits
    (inbox_service, entities router) stay session-less by design — they are
    ``Cicada-Author: user`` writes with no conversation behind them.
    """
    date_str = datetime.now().strftime("%Y-%m-%d")

    # --- G85: split purely-arithmetic decay changes into their own commit,
    # authored `cicada`, committed FIRST so the main commit's `git status`
    # (below) never sees their entity files as dirty.
    #
    # M2 (Task 6 review, fix round 1): this must NEVER be able to take the
    # WHOLE cycle down. `commit_paths` -> `git add -- <path>` exits 128 on a
    # path that doesn't resolve to a real file, and an unguarded `GitError`
    # here would propagate out of `_finalize` before the main commit even
    # runs — nothing commits this cycle, and the NEXT cycle's `git add -A`
    # would then sweep up (and re-attribute to whatever model runs next
    # time) this cycle's ENTIRE batch: the exact G85 smear, but worse, and
    # spread across two cycles. `resolve_and_prune` only ever proposes a
    # decay change for an entity it just loaded from disk (conflict_resolver.py:139),
    # so a missing file should never happen — this is a defensive rail
    # against a stem-derived path being wrong for some other reason, not an
    # expected path. Two layers: (1) only stage a decay change whose entity
    # file exists; (2) wrap the commit itself in try/except. Either way,
    # whatever couldn't be split out this cycle DEGRADES — it folds back into
    # `other_changes` and rides in the main commit exactly as every decay
    # change did before this fix (same `trigger: sleep/decay` manifest line,
    # just authored like the rest of that commit rather than `cicada`) —
    # never silently dropped, never fatal.
    decay_changes: list[dict] = []
    other_changes: list = []
    for change in changes:
        if isinstance(change, dict) and change.get("trigger") == "sleep/decay":
            decay_changes.append(change)
        else:
            other_changes.append(change)

    if decay_changes:
        stageable: list[dict] = []
        unfolded: list[dict] = []
        for change in decay_changes:
            path = f"entities/{change.get('id', 'unknown')}.md"
            (stageable if (memory_path / path).exists() else unfolded).append(change)

        committed = False
        # A page the pass held its decay off (`decay_held`) has no change to commit: the held file carries it.
        held_pages = [c for c in stageable if c.get("held")]
        stageable = [c for c in stageable if not c.get("held")]
        if stageable or held_pages:
            decay_paths = [f"entities/{c.get('id', 'unknown')}.md" for c in stageable]
            decay_lines = [
                f"{p}: {c.get('action', 'updated')} (source: n/a, trigger: sleep/decay)"
                for c, p in zip(stageable, decay_paths)
            ]
            from api.services import claim_watermarks, decay_held

            if held_pages:
                decay_lines.append(f"{decay_held.FILENAME}: held (source: n/a, trigger: sleep/decay)")
                logger.info(f"Decay: {len(held_pages)} page(s) not written, their shown percent unchanged (decay_held)")
            decay_message = git_service.build_commit_message(
                f"Sleep cycle {date_str} (decay)", decay_lines, authors=["cicada"]
            )
            # The claim watermarks the pass moved without writing their pages are decay arithmetic too (`claim_watermarks`).
            if (memory_path / claim_watermarks.FILENAME).exists():
                decay_paths = [*decay_paths, claim_watermarks.FILENAME]
            # So is the decay state held off pages (`decay_held`), present or just removed.
            if ((memory_path / decay_held.FILENAME).exists()
                    or await git_service.is_tracked(memory_path, decay_held.FILENAME)):
                decay_paths = [*decay_paths, decay_held.FILENAME]
            try:
                async with _lock:
                    await git_service.commit_paths(memory_path, decay_message, decay_paths)
                committed = True
            except Exception as exc:
                logger.warning(
                    f"G85 decay-only commit failed, folding its {len(stageable)} "
                    f"change(s) into the main commit instead of losing the whole "
                    f"cycle: {type(exc).__name__}: {exc}"
                )

        if not committed:
            unfolded = stageable + unfolded
        other_changes = unfolded + other_changes

    # G53 (R3) — the live state dictionary is a projection, regenerated by
    # the tail and authored `cicada`. Every regeneration commits itself
    # (`state_dictionary.refresh_and_commit`), but a failed commit or an
    # older build can still leave it dirty here; without this split the main
    # commit's `git add -A` would stamp a model's name on arithmetic it never
    # touched — the exact G85 smear, on a different file. Same degrade
    # contract as the decay split: if this fails the file rides in the main
    # commit under the honest `sleep/state` trigger from
    # `_infer_trigger_for_path`.
    from api.services import state_dictionary

    if (memory_path / state_dictionary.STATE_FILENAME).exists():
        try:
            porcelain = await git_service.porcelain_status(memory_path)
            if any(line[3:].strip() == state_dictionary.STATE_FILENAME for line in porcelain.splitlines()):
                async with _lock:
                    await git_service.commit_paths(
                        memory_path, state_dictionary.commit_message(), [state_dictionary.STATE_FILENAME]
                    )
        except Exception as exc:
            logger.warning(
                f"G53 state split failed, folding _state.md into the main commit: "
                f"{type(exc).__name__}: {exc}"
            )

    # --- Entity lines from structured change data (decay changes excluded —
    # already committed above) ---
    entity_lines: list[str] = []
    entity_files_covered: set[str] = set()
    for change in other_changes:
        if not isinstance(change, dict):
            continue
        entity_id = change.get("id", "unknown")
        action = change.get("action", "updated")
        source = change.get("source_episode", "") or "n/a"
        trigger = change.get("trigger", "sleep/extraction")
        path = f"entities/{entity_id}.md"
        entity_files_covered.add(path)
        line = f"{path}: {action} (source: {source}, trigger: {trigger}"
        if episode_sessions:
            # entity_resolver accumulates EVERY episode that touched this
            # entity in `source_episodes` (plural); `source_episode`
            # (singular) is only the last one merged. Use the full list so a
            # multi-episode update credits every one of ITS OWN episodes.
            source_eps = change.get("source_episodes") or (
                [change["source_episode"]] if change.get("source_episode") else []
            )
            entity_sessions = sorted({
                episode_sessions[ep] for ep in source_eps if episode_sessions.get(ep)
            })
            if entity_sessions:
                line += f", sessions: {','.join(entity_sessions)}"
        entity_lines.append(line + ")")

    # --- File lines for anything else touched in the working tree ---
    extra_lines: list[str] = []
    # Stage so porcelain reports paths beneath the memory repo's index filter.
    status = await git_service.porcelain_status(memory_path)

    for raw in status.splitlines():
        if not raw.strip():
            continue
        # porcelain format: XY <path>, possibly "XY orig -> new"
        parts = raw[3:].split(" -> ")
        path = parts[-1].strip()
        if path in entity_files_covered:
            continue
        status_code = raw[:2].strip()
        action = _porcelain_action(status_code)
        if organic_resolution_paths and path in organic_resolution_paths:
            trigger = "inbox/organic_resolution"
        else:
            trigger = _infer_trigger_for_path(path)
        extra_lines.append(f"{path}: {action} (trigger: {trigger})")

    # G104 slice 3 (T4): the conversations a correction revised and the pages it archived, ids only.
    body_lines = entity_lines + extra_lines + corrections_record.commit_lines(corrections)

    # Author trailers: the models that actually wrote this consolidation.
    # `authors` (G74(a)) is what the engine REPORTED using; without it we
    # fall back to what settings CONFIGURED (main + Stage-2 judge when
    # distinct) — but ONLY on the litellm/byok rung (L2, Task 6 review fix
    # round 1). `settings.litellm_model` is meaningless on any other rung:
    # the agent rung has its own model pair (`agent_model`/
    # `agent_disambiguation_model`) and never touches `litellm_model` at
    # all, so falling back to it when `authors` came back empty (e.g. every
    # call this cycle failed before recording a model) would invent a BYOK
    # model that never ran — for a `claude-cli` cycle, under
    # `connection="claude-plan"`, which is precisely the mis-attribution
    # this task exists to end. Omit the author entirely instead — an honest
    # "unknown" beats a confident lie.
    resolved_authors: list[str] = [a for a in (authors or []) if a]
    if not resolved_authors and settings is not None and engine == "litellm":
        if settings.litellm_model:
            resolved_authors.append(settings.litellm_model)
        disambig = (settings.litellm_disambiguation_model or "").strip()
        if disambig and disambig not in resolved_authors:
            resolved_authors.append(disambig)
    from api.services import direct_engines

    engine = direct_engines.trailer_engine(engine, resolved_authors) or engine

    message = git_service.build_commit_message(
        f"Sleep cycle {date_str}{subject_suffix}", body_lines, authors=resolved_authors,
        sessions=sessions or [], engine=engine,
    )
    async with _lock:
        commit = await git_service.commit_changes(memory_path, message)

    from api.services import cycle_usage, telemetry

    plan_block = await cycle_usage.finish(cycle_id, engine)
    cycle_usage.reset_cache()  # the engine menu's "last cycle" is now stale

    duration_ms = int((time.monotonic() - started) * 1000) if started is not None else None
    model = _batch_model(resolved_authors, settings)
    if connection is not None:
        event_connection, event_billing = connection, (billing or "subscription")
    elif model:
        event_connection, event_billing = telemetry.connection_for_model(model)
    else:
        event_connection, event_billing = None, "free"
    telemetry.record(telemetry.UsageEvent(
        kind="sleep_run", stage="structural", engine=engine,
        connection=event_connection,
        model=model,
        bank=telemetry.bank_name(settings) if settings is not None else memory_path.name,
        billing=event_billing,
        invocations=0, duration_ms=duration_ms, ok=True,
        refs={
            "cycle_id": cycle_id,
            "commit": commit,
            # Calls of this cycle carry `refs.cycle_id`; without this marker an
            # empty call set reads as "not recorded" rather than "no calls".
            cycle_usage.TAGGED_REF: True,
            **({"plan": plan_block} if plan_block else {}),
            **({"drain_id": drain[0], "batch": drain[1], "batches": drain[2]} if drain else {}),
            **({"lighter": True} if lighter else {}),
            "episodes_processed": _state.episodes_processed,
            "episodes_requeued": _state.episodes_requeued,
            "entities_created": _state.entities_created,
            "entities_updated": _state.entities_updated,
            "skills_detected": _state.skills_detected,
            "session_count": len(sessions or []),
            # G141 PJ-0 (R-CS3): M3's per-cycle page-less count — integers only.
            "claims_page_less": _state.claims_page_less,
            "subjects_page_less": _state.subjects_page_less,
            # G141 PJ-0b (R-HP12): the hold — integers only, never a name.
            "claims_held": _state.claims_held,
            "claims_released": _state.claims_released,
            "claims_hold_capped": _state.claims_hold_capped,
            "claims_waiting": _state.claims_waiting,
            # G245 (ruling 80, Track 2c): what a save's words were kept to — integers only, never a name.
            "saves_folded": _state.saves_folded,
            "saves_closed": _state.saves_closed,
            "saves_held_capped": _state.saves_held_capped,
            "saves_names_held": _state.saves_names_held,
            # Decay inbox questions (Stage 5): counts only.
            "decay_nudges_deferred": _state.decay_nudges_deferred,
            "decay_nudges_refreshed": _state.decay_nudges_refreshed,
        },
    ))


def _porcelain_action(status_code: str) -> str:
    """Map a git porcelain status code to a human-readable action."""
    if "A" in status_code or status_code == "??":
        return "created"
    if "D" in status_code:
        return "deleted"
    if "R" in status_code:
        return "renamed"
    return "updated"


def _infer_trigger_for_path(path: str) -> str:
    """Infer a trigger type for a non-entity file based on its directory."""
    if path.startswith("inbox/"):
        return "sleep/inbox_generation"
    if path.startswith("nudges/"):
        return "sleep/nudge_generation"
    if path.startswith("clarifications/"):
        return "sleep/extraction"
    if path.startswith(private_store.REL_PREFIX):
        return "sleep/extraction"
    if path.startswith("leann/"):
        return "sleep/index_rebuild"
    if path == "_state.md":
        # G53 (R3): the projection normally lands in its own `cicada`
        # commit; when that split fails it rides here under its honest name.
        return "sleep/state"
    if path.startswith("hubs/") or path == "_index.md":
        return "sleep/hub_generation"
    if path == "graph_edges.yaml":
        return "sleep/extraction"
    return "sleep/extraction"

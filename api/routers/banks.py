"""Memory-bank management + chat-history import (M6 + M7).

Banks are switchable, self-contained memory directories (see
``api/services/bank_registry.py`` and
``docs/goals/m5-prep/m6m7-banks-import-design.md``). All bank-mutating ops
operate on ``settings.memory_root`` (the raw container field) so they can see
and manage *every* bank, not just the resolved active one.
"""

from __future__ import annotations

import hashlib

from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from loguru import logger

from api.config import Settings, get_settings
from api.models.schemas import (
    BankCreateRequest,
    BankDuplicateRequest,
    BankImportDateRange,
    BankImportResponse,
    BankInfo,
    BankListResponse,
    BankOrderRequest,
    BankRenameRequest,
    BankExportContents,
    BankTrashResponse,
)
from api.routers import intake
from api.services import bank_index, bank_registry, demo_guard, private_store, search_index, sync_service
from api.services.bank_migrations import run_bank_migrations
from api.services.graph_builder import file_mtime

router = APIRouter()

def _refuse_switch_during_drain() -> None:
    """409 while a person-started Sleep run is reading (owner, 2026-09-29): it can
    last hours, pins the bank it started on, and a switch (or the active bank's
    rename) mid-run would send the next batch's writes to the wrong directory —
    the split-brain class. A plain or scheduled cycle keeps today's behaviour."""
    from api.services import sleep_cycle

    state = sleep_cycle.get_sleep_state()
    if state.status == "running" and state.drain_run:
        raise HTTPException(409, "Cicada is reading. Stop it first, or wait for it to finish, then switch.")


#: Bumped when a `/banks` row gains a field (G139: `legacy`). The ETag's inputs
#: (registry mtime + per-bank stamps) are unchanged, so no `VersionVector`
#: mapping moves; the tag only makes an ETag minted before the field existed
#: miss once. Without it the app keeps the body it cached under that ETag on
#: every 304, and a pre-`legacy` body offers the memory folder itself for
#: deletion until some capture happens to move a stamp.
_BANKS_BODY_SHAPE = "4"   # G181 phase 2: rows gained `id` (the app ignores it: MemoryBank.CodingKeys)


@router.get("/banks", response_model=BankListResponse)
async def list_banks(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> BankListResponse:
    root = settings.memory_root
    registry_mtime = file_mtime(root / "banks.yaml")
    registry = bank_registry.load_registry(root)
    # The listing's body includes each bank's live entity_count/episode_count
    # (bank_registry.list_banks -> _count(bank_dir(...), entities and conversations)),
    # so the ETag must cover those per-bank counts too -- not just banks.yaml's
    # own mtime -- or a 304 would hide a changed count.
    parts = [_BANKS_BODY_SHAPE, str(registry_mtime)]
    for name in sorted((registry.get("banks", {}) or {}).keys()):
        bank_path = bank_registry.bank_dir(root, name)
        entities_stamp = bank_index.dir_stamp(bank_path, "entities")
        episodes_stamp = bank_index.dir_stamp(bank_path, "episodes")
        parts.append(f"{name}:{entities_stamp}:{episodes_stamp}")
    etag = '"' + hashlib.sha1("|".join(parts).encode()).hexdigest()[:16] + '"'
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    data = bank_registry.list_banks(root)
    return BankListResponse(
        banks=[BankInfo(**b) for b in data["banks"]],
        active=data["active"],
    )


@router.post("/banks", response_model=BankListResponse)
async def create_bank(
    req: BankCreateRequest,
    settings: Settings = Depends(get_settings),
) -> BankListResponse:
    if not (req.name or "").strip():
        raise HTTPException(400, "Bank name is required")
    try:
        slug = bank_registry.create_bank(
            settings.memory_root, req.name, req.description or ""
        )
    except ValueError as e:
        raise HTTPException(409, str(e))
    logger.info(f"Created bank '{slug}'")
    data = bank_registry.list_banks(settings.memory_root)
    return BankListResponse(
        banks=[BankInfo(**b) for b in data["banks"]],
        active=data["active"],
    )


@router.post("/banks/order", response_model=BankListResponse)
async def order_banks(
    req: BankOrderRequest,
    settings: Settings = Depends(get_settings),
) -> BankListResponse:
    """Arrange the memory switcher (drag to reorder). Only the order changes: no bank is switched, moved or written."""
    await run_in_threadpool(bank_registry.reorder_banks, settings.memory_root, req.names)
    data = bank_registry.list_banks(settings.memory_root)
    return BankListResponse(
        banks=[BankInfo(**b) for b in data["banks"]],
        active=data["active"],
    )


def _follow_schedule(request: Request, settings: Settings) -> None:
    """The scheduled Sleep job follows the bank now active: its trigger is that bank's own schedule, never the one
    left behind (`sleep_scheduler.follow_active_bank`)."""
    from api.services import sleep_scheduler

    sleep_scheduler.follow_active_bank(getattr(request.app.state, "scheduler", None), settings)


@router.post("/banks/{name}/activate", response_model=BankListResponse)
async def activate_bank(
    name: str,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> BankListResponse:
    _refuse_switch_during_drain()
    try:
        bank_registry.activate_bank(settings.memory_root, name)
    except ValueError as e:
        raise HTTPException(404, str(e))
    logger.info(f"Activated bank '{name}'")
    _follow_schedule(request, settings)
    # A bank switched to at runtime gets the SAME one-shot migrations the
    # boot-time bank gets in `main.lifespan` — otherwise its pages stay
    # unclassed (and the Feed / decay engines disagree about them) until the
    # next API restart. Every migration is marker-guarded and never raises, so
    # this is a few `stat`s on an already-migrated bank and can't fail the
    # switch.
    # A first activate of a big bank rewrites hundreds of pages + git — keep it
    # off the event loop like every other blocking route in this codebase.
    await run_in_threadpool(run_bank_migrations, bank_registry.bank_dir(settings.memory_root, name))
    from api.services import memory_place

    await run_in_threadpool(memory_place.at_start, settings.memory_root)   # G278: a bank made since the start is noted
    # G136: warm the newly active bank's search index off the request — the
    # switch returns at once; /search serves the fallback until it lands.
    search_index.warm_in_background(bank_registry.bank_dir(settings.memory_root, name))
    data = bank_registry.list_banks(settings.memory_root)
    return BankListResponse(
        banks=[BankInfo(**b) for b in data["banks"]],
        active=data["active"],
    )


@router.post("/banks/{name}/duplicate", response_model=BankListResponse)
async def duplicate_bank(
    name: str,
    req: BankDuplicateRequest,
    settings: Settings = Depends(get_settings),
) -> BankListResponse:
    if not (req.new_name or "").strip():
        raise HTTPException(400, "newName is required")
    try:
        slug = bank_registry.duplicate_bank(settings.memory_root, name, req.new_name)
    except ValueError as e:
        # Unknown source -> 404; name collision -> 409.
        code = 404 if "Unknown bank" in str(e) else 409
        raise HTTPException(code, str(e))
    logger.info(f"Duplicated bank '{name}' -> '{slug}'")
    data = bank_registry.list_banks(settings.memory_root)
    return BankListResponse(
        banks=[BankInfo(**b) for b in data["banks"]],
        active=data["active"],
    )


@router.post("/banks/{name}/rename", response_model=BankListResponse)
async def rename_bank(
    name: str,
    req: BankRenameRequest,
    settings: Settings = Depends(get_settings),
) -> BankListResponse:
    if not (req.new_name or "").strip():
        raise HTTPException(400, "newName is required")
    if name == bank_registry.load_registry(settings.memory_root).get("active", bank_registry.DEFAULT_BANK):
        _refuse_switch_during_drain()   # renaming the bank a run is reading moves its directory
    legacy = bool(((bank_registry.load_registry(settings.memory_root).get("banks") or {}).get(name) or {})
                  .get("legacy"))
    old_dir = bank_registry.bank_dir(settings.memory_root, name)
    try:
        slug = bank_registry.rename_bank(settings.memory_root, name, req.new_name)
    except ValueError as e:
        # Unknown source -> 404; name collision -> 409; blank -> 400.
        msg = str(e)
        if "Unknown bank" in msg:
            code = 404
        elif "already exists" in msg:
            code = 409
        else:
            code = 400
        raise HTTPException(code, msg)
    if not legacy and slug != name:
        # The people directory (kept LinkedIn connections, Contacts' waiting cards) is keyed by the bank's folder, which a
        # non-legacy rename moves.
        from api.services import memory_place, people_directory, saved_posts

        people_directory.rename(name, slug)
        saved_posts.forget(old_dir)   # G246: records derived from its files are keyed by where it lived
        # G278: so is what Cicada keeps beside it (deletions, sync, cursors), and that goes with it.
        await run_in_threadpool(memory_place.moved, settings.memory_root, old_dir,
                                bank_registry.bank_dir(settings.memory_root, slug))
    logger.info(f"Renamed bank '{name}' -> '{slug}'")
    data = bank_registry.list_banks(settings.memory_root)
    return BankListResponse(
        banks=[BankInfo(**b) for b in data["banks"]],
        active=data["active"],
    )


@router.delete("/banks/{name}", response_model=BankTrashResponse)
async def delete_bank(name: str, settings: Settings = Depends(get_settings)) -> BankTrashResponse:
    """Move a bank to `<root>/.trash/` (G139, R-O18/R-O19) — reversible by
    hand, nothing erased. The active bank and the in-place legacy bank are
    refused in plain words the app shows as they are.

    409 while a Sleep cycle runs, the same guard export uses (final review):
    a cycle resolves its bank path once at start and `/activate` is not
    guarded, so switching away and trashing the cycle's bank would rename the
    folder out from under its writes and strand half-written pages there."""
    from api.services import sleep_cycle

    if sleep_cycle.get_sleep_state().status == "running":
        raise HTTPException(409, "A Sleep cycle is running. Delete when it finishes.")
    from api.services import bank_trash

    root = settings.memory_root
    try:
        dst = await run_in_threadpool(bank_trash.trash, root, name)
    except bank_registry.UnknownBank as exc:
        raise HTTPException(404, str(exc))
    except bank_registry.BankInUse:
        raise HTTPException(409, "Switch to another bank first. The one you're using can't be moved.")
    except bank_registry.LegacyBankInPlace:
        raise HTTPException(409, "This bank is your memory folder itself, so it can't be moved to the trash from here.")
    except ValueError as exc:
        # The same bank already sits in the trash under this second's stamp.
        raise HTTPException(409, str(exc))
    logger.info(f"Moved bank '{name}' to the trash")
    data = bank_registry.list_banks(root)
    return BankTrashResponse(
        banks=[BankInfo(**b) for b in data["banks"]],
        active=data["active"],
        trashed_to=dst.relative_to(root).as_posix(),
    )


@router.get("/banks/{name}/export")
async def export_bank(name: str, history: bool = False, settings: Settings = Depends(get_settings)):
    """Zip a bank for the person to keep (G139, R-O20): its files as they are now, passwords, cards and IDs masked
    (`export_copy`); with `?history=true` the whole folder and every earlier version, nothing masked. 409 while a Sleep
    cycle runs: a copy taken mid-cycle could hold a half-written page. The archive lives in `$CICADA_HOME/exports/` only
    for the length of the response."""
    path = await _export_zip(name, settings, history=history)
    return FileResponse(
        path,
        media_type="application/zip",
        filename=path.name,
        background=BackgroundTask(private_store.unlink, path, missing_ok=True),
    )


@router.get("/banks/{name}/export/contents", response_model=BankExportContents)
async def export_contents(name: str, settings: Settings = Depends(get_settings)) -> BankExportContents:
    """What an export without history holds and what it masks, counted before anything is made: the export's own look at
    the files, so the two can't differ. Counts and kinds, never a value or a title."""
    from api.services import export_copy, sleep_cycle

    if sleep_cycle.get_sleep_state().status == "running":
        raise HTTPException(409, EXPORT_WAITS)
    try:
        seen = await run_in_threadpool(
            lambda: export_copy.plan(bank_registry.export_files(settings.memory_root, name)[0]))
    except bank_registry.UnknownBank as exc:
        raise HTTPException(404, str(exc))
    except (export_copy.CopyError, OSError):
        raise HTTPException(500, export_copy.FAILED) from None
    return BankExportContents(pages=seen.pages, conversations=seen.conversations, masked=seen.masked,
                              locked_notes=seen.locked_notes)


#: Said wherever an export has to wait for Sleep.
EXPORT_WAITS = "A Sleep cycle is running. Export when it finishes."


async def _export_zip(name: str, settings: Settings, password: str | None = None, *, history: bool = False):
    """The export's file, for the length of the response: the zip, or with a password only ever the protected one."""
    from api.services import export_copy, sealed_export, sleep_cycle

    def make():
        root, folder = settings.memory_root, private_store.home("exports")
        if password is None:
            return bank_registry.export_zip(root, name, folder, history=history)
        out = bank_registry.export_path(root, name, folder, suffix=sealed_export.SUFFIX)
        return sealed_export.seal(lambda pipe: bank_registry.write_zip(root, name, pipe, history=history), out, password)

    if sleep_cycle.get_sleep_state().status == "running":
        raise HTTPException(409, EXPORT_WAITS)
    try:
        return await run_in_threadpool(make)
    except bank_registry.UnknownBank as exc:
        raise HTTPException(404, str(exc))
    except export_copy.CopyError as exc:
        raise HTTPException(500, str(exc)) from None


def only_here(request: Request, sentence: str) -> None:
    """403 with ``sentence`` unless the request comes from this computer: a password never crosses a network."""
    from api.services import agent_seen
    from api.services.auth import request_device

    if request_device(request) is not None or agent_seen.how_from_request(
            peer=request.client.host if request.client else None, headers=request.headers, device=False) != "local":
        raise HTTPException(403, sentence)


@router.post("/banks/{name}/export")
async def export_bank_sealed(name: str, request: Request, settings: Settings = Depends(get_settings)):
    """The same zip as a password-protected ``age`` file (ruling 111d, ``sealed_export``): ``{"password": "…"}`` in,
    the ``.zip.age`` out, with the same ``history`` choice beside the password (off unless it is ``true``). The password is asked for on this computer only: a request from another device is 403, so it
    never crosses a network. The body is read by hand, because a model's 422 answer repeats what it was sent."""
    from api.services import sealed_export

    only_here(request, "Make a password-protected export on the computer that keeps this memory.")
    try:
        body = await request.json()
        password = sealed_export.clean_password(body.get("password") if isinstance(body, dict) else None)
    except sealed_export.SealError as exc:
        raise HTTPException(400, str(exc)) from None
    except ValueError:
        raise HTTPException(400, sealed_export.TOO_SHORT) from None
    try:
        path = await _export_zip(name, settings, password, history=body.get("history") is True)
    except sealed_export.SealError as exc:
        raise HTTPException(500 if str(exc) == sealed_export.FAILED else 409, str(exc)) from None
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=path.name,
        background=BackgroundTask(private_store.unlink, path, missing_ok=True),
    )


@router.post("/banks/demo", response_model=BankListResponse)
async def create_demo_bank(request: Request, settings: Settings = Depends(get_settings)) -> BankListResponse:
    """G117 — one click, a populated bank (`api/services/demo_bank.py`), for
    the first-run sheet's "try it on a demo bank first" button. `409` if a
    `demo` bank already exists (mirrors `create_bank`'s own collision
    handling) rather than silently re-populating someone's edited copy —
    the same reasoning `create_bank` names for a plain name collision.

    Registered ahead of `create_bank` (whose slug is caller-supplied, so a
    plain `POST /banks` could never collide with this literal route) but
    placed as its own function rather than folded into it: the population
    step below is demo-specific and unrelated to the general "make an empty
    bank" contract `create_bank` gives every other caller.

    Round 4: an existing generated demo is re-opened (200), never
    re-populated; a real bank called `demo` is still 409.
    """
    _refuse_switch_during_drain()
    root = settings.memory_root
    # G117 round 4 (T-Demo): a demo that already exists is OPENED, never re-populated — the reason for the 409
    # below was "someone's edited copy", and switching to it keeps that copy. Settings → General's *Explore the
    # demo* and a second *Try the demo* both land here (seam 2). A real bank that happens to be called "demo" is
    # still refused: `demo_guard` decides, never the name (R-CS10).
    if "demo" in (bank_registry.load_registry(root).get("banks", {}) or {}):
        path = bank_registry.bank_dir(root, "demo")
        if not demo_guard.is_demo(path):
            raise HTTPException(409, "Bank 'demo' already exists")
        return await _activated(root, "demo", request, settings)
    try:
        slug = bank_registry.create_bank(
            root, "demo", "Synthetic demo bank. Try Cicada risk-free.", seed_owner=False)
    except ValueError as e:
        raise HTTPException(409, str(e))
    # Deferred: `demo_bank` pulls in `agentic_write` (fuzzy matching, claim
    # reconciliation) for a handful of literal `write_claim` calls this ONE
    # route makes — no other route in this module needs any of that, so
    # every other request pays nothing for it.
    from api.services import demo_bank

    await run_in_threadpool(demo_bank.populate, bank_registry.bank_dir(root, slug))
    bank_registry.activate_bank(root, slug)
    _follow_schedule(request, settings)
    await run_in_threadpool(run_bank_migrations, bank_registry.bank_dir(root, slug))
    data = bank_registry.list_banks(root)
    return BankListResponse(
        banks=[BankInfo(**b) for b in data["banks"]],
        active=data["active"],
    )


@router.post("/banks/leave-demo", response_model=BankListResponse)
async def leave_demo_bank(request: Request, settings: Settings = Depends(get_settings)) -> BankListResponse:
    """G117 round 4 (T-Demo, F-08) — the demo banner's *Finish setting up*: back to the person's own memory — the real
    bank left most recently, else the default one, else a new one (``bank_registry.leave_demo_target``). The app then
    opens onboarding for the bank this answers with (seam 1). Outside the demo nothing moves and the roster is echoed,
    so a second click is harmless. Not a capture route: nothing is written into any bank but the registry."""
    _refuse_switch_during_drain()
    root = settings.memory_root
    target = await run_in_threadpool(bank_registry.leave_demo_target, root)
    if target is None:
        data = bank_registry.list_banks(root)
        return BankListResponse(banks=[BankInfo(**b) for b in data["banks"]], active=data["active"])
    return await _activated(root, target, request, settings)


async def _activated(root, name: str, request: Request, settings: Settings) -> BankListResponse:
    """`activate_bank`'s route body, shared by the demo's two doors: switch (stamping the bank left, R-CS11), move the
    scheduled Sleep job to this bank's own schedule, run the same one-shot migrations a boot-time bank gets, warm its
    search index, and echo the roster."""
    bank_registry.activate_bank(root, name)
    _follow_schedule(request, settings)
    path = bank_registry.bank_dir(root, name)
    await run_in_threadpool(run_bank_migrations, path)
    search_index.warm_in_background(path)
    data = bank_registry.list_banks(root)
    return BankListResponse(banks=[BankInfo(**b) for b in data["banks"]], active=data["active"])


@router.post("/banks/{name}/import", response_model=BankImportResponse)
async def import_into_bank(
    name: str,
    file: UploadFile,
    settings: Settings = Depends(get_settings),
) -> BankImportResponse:
    """Stage a chat export as DATED episodes into bank ``{name}`` (M7).

    Track I T2 (R-IA10): a shim over ``intake.import_bytes`` — the one pipeline,
    so this route gains every zip member, named skips and the Gemini split — kept
    for external callers with its shape, plus ``vendor``/``origin``. G87: the
    ``active`` flag still says when the target is not the bank Sleep reads."""
    content = await file.read()
    logger.info(f"Import into bank '{name}': {file.filename or ''} ({len(content)} bytes)")
    result = await run_in_threadpool(intake.import_bytes, content, file.filename or "", settings, bank=name)
    return BankImportResponse(
        episodes_staged=result.created,
        episodes_updated=result.updated,
        duplicates_skipped=result.skipped,
        date_range=BankImportDateRange(**{"from": result.date_from, "to": result.date_to}),
        format=result.parsed.format,
        active=result.active,
        vendor=result.parsed.vendor,
        origin=result.parsed.origin,
    )

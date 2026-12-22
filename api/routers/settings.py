"""G117 — the owner's identity: one name, resolved into the observer every
user-stated claim carries (see `owner_identity.resolve_observer`) and into
the one entity page `GET /graph` marks `isOwner: true`.
"""
from __future__ import annotations

import asyncio
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request

from api.config import Settings, get_settings
from api.models.schemas import (
    AgentFolderAdd, AgentFolderChange, AgentFolderRemove, AgentFoldersResponse, OutboundResponse, OutboundUpdate,
    OwnerSettingsResponse, OwnerUpdateRequest, PageEditorsResponse, PageEditorsUpdate, TrainingRecordStatus,
    TrainingRecordUpdate,
)
from api.services import (agent_folders, auth, git_service, outbound, owner_identity, page_editors, training_record,
                          write_admission)
from api.services.sleep_refusal import SleepWriting

router = APIRouter(prefix="/settings")


@router.get("/owner", response_model=OwnerSettingsResponse)
async def get_owner(settings: Settings = Depends(get_settings)) -> OwnerSettingsResponse:
    data = owner_identity.load_owner()
    return OwnerSettingsResponse(
        name=data.get("name", ""),
        handle=data.get("handle"),
        email=data.get("email"),
        observer=owner_identity.resolve_observer(settings.memory_path, settings),
        entity_id=data.get("entity_id"),
    )


@router.put("/owner", response_model=OwnerSettingsResponse)
# The owner's page is one Stage 5 rewrites: admitted like every page writer (G183 round 1), held through its commit.
@write_admission.route(refuse=lambda: SleepWriting("Sleep is updating your memory. Try again in a moment."))
async def put_owner(
    req: OwnerUpdateRequest, request: Request, settings: Settings = Depends(get_settings)
) -> OwnerSettingsResponse:
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "name is required")
    entity_id, created = owner_identity.ensure_owner_entity(settings.memory_path, name)
    owner_identity.save_owner(
        {"name": name, "handle": req.handle, "email": req.email, "entity_id": entity_id}
    )

    # Commit the entity-page write, scoped to this one file — mirrors
    # entities.py::update_entity_decay exactly: parse/write happened inside
    # ensure_owner_entity, this router (already async) does the commit right
    # after, never ``git add -A``. Without this the page is left
    # untracked/dirty with no ``Cicada-Author`` trailer, and the next writer
    # to run ``git add -A`` sweeps it into ITS commit under the wrong
    # author — the exact G85-class smear CLAUDE.md documents by name, here
    # landing on the owner's own identity write instead of a decay batch.
    verb = "created" if created else "updated"
    # Phone parity slice 5 (DECISION 2): a write from a paired phone says so, with the phone's id, in its own record.
    phone = auth.phone_device(request)
    via = [f"via: phone {phone.id}"] if phone is not None else []
    message = git_service.build_commit_message(
        f"Set owner identity {date.today().isoformat()}",
        [f"entities/{entity_id}.md: {verb} (trigger: user/companion_app)", *via],
        authors=["user"],
    )
    await git_service.commit_paths(settings.memory_path, message, [f"entities/{entity_id}.md"])

    return OwnerSettingsResponse(
        name=name, handle=req.handle, email=req.email, observer=entity_id, entity_id=entity_id,
    )


# --- G198: the agents the person lets edit a page directly ------------------------------------------------------------


@router.get("/editors", response_model=PageEditorsResponse)
async def get_editors() -> PageEditorsResponse:
    """Which harnesses may edit a page directly (``page_editors``); every other agent's edit waits in the inbox."""
    return PageEditorsResponse(**page_editors.snapshot())


@router.put("/editors", response_model=PageEditorsResponse)
async def put_editors(update: PageEditorsUpdate) -> PageEditorsResponse:
    """A patch ``{trusted: {harness: bool}}``. Writes ``$CICADA_HOME/editors.json`` only — nothing in the bank. Only
    the app's Settings calls this; no MCP tool or agent-shell command can."""
    try:
        return PageEditorsResponse(**page_editors.update(update.trusted))
    except page_editors.EditorsError as exc:
        raise HTTPException(400, str(exc)) from exc


# --- what Cicada asks public services for on its own, and the person's Off for each -------------------------------------


@router.get("/outbound", response_model=OutboundResponse)
def get_outbound() -> OutboundResponse:
    """Each switch as its own gate reads it now (``outbound``), the usage ledger's included. Ids and booleans only."""
    return OutboundResponse(switches=[vars(s) for s in outbound.states()])


@router.put("/outbound", response_model=OutboundResponse)
def put_outbound(update: OutboundUpdate) -> OutboundResponse:
    """A patch ``{switches: {id: bool}}``, one or all in one write to ``$CICADA_HOME/outbound.json``, nothing in the
    bank. True for the next thing any part of Cicada would ask. Only the app's Settings calls this; no MCP tool or
    agent-shell command can."""
    try:
        return OutboundResponse(switches=[vars(s) for s in outbound.update(update.switches)])
    except outbound.OutboundError as exc:
        raise HTTPException(400, str(exc)) from exc


# --- ruling 84 (2026-11-26): the folders Cicada's own agent may read — the rule proposes, the person disposes -----------


@router.get("/agent-folders", response_model=AgentFoldersResponse)
async def get_agent_folders(settings: Settings = Depends(get_settings)) -> AgentFoldersResponse:
    """Every folder of the home the agent's list shows, with its state and the reason in words (``agent_folders``). The walk that
    judges each folder runs off the event loop. Reading touches no file's content and writes nothing. The server's own token only (a
    device's token is refused, ``auth.MASTER_ONLY_PREFIXES``): the names say what is on this computer's disk."""
    return AgentFoldersResponse(folders=await asyncio.to_thread(agent_folders.rows, settings.memory_path))


@router.put("/agent-folders", response_model=AgentFoldersResponse)
async def put_agent_folders(change: AgentFolderChange, settings: Settings = Depends(get_settings)) -> AgentFoldersResponse:
    """Turn one listed folder on or off. Writes ``$CICADA_HOME/agent_folders.json`` only, never the bank. Only the app's Settings
    calls this (a device token is refused, ``auth.MASTER_ONLY_PREFIXES``); no agent tool or agent's shell command can."""
    try:
        return AgentFoldersResponse(folders=await asyncio.to_thread(agent_folders.set_state, settings.memory_path, change.folder, change.on))
    except agent_folders.FoldersError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/agent-folders", response_model=AgentFoldersResponse)
async def add_agent_folder(req: AgentFolderAdd, settings: Settings = Depends(get_settings)) -> AgentFoldersResponse:
    """Add a folder the person picked, on. The path is resolved here and refused, with the reason, when it is outside the home, hidden,
    ``Library``, a folder macOS protects, Cicada's own, on another disk, behind a link, or too large to walk."""
    try:
        listed, _row = await asyncio.to_thread(agent_folders.add, settings.memory_path, req.path)
    except agent_folders.FoldersError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return AgentFoldersResponse(folders=listed)


@router.post("/agent-folders/remove", response_model=AgentFoldersResponse)
async def remove_agent_folder(req: AgentFolderRemove, settings: Settings = Depends(get_settings)) -> AgentFoldersResponse:
    """Forget a folder the person added by hand."""
    try:
        return AgentFoldersResponse(folders=await asyncio.to_thread(agent_folders.remove, settings.memory_path, req.folder))
    except agent_folders.FoldersError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("/training-record", response_model=TrainingRecordStatus)
async def get_training_record() -> TrainingRecordStatus:
    """Is what Cicada asks its models kept on this computer, and how much is there (ruling 115, ``training_record``). Counts
    only: no route answers a record. The server's own token alone, like the two below (``auth.MASTER_ONLY_PREFIXES``)."""
    return TrainingRecordStatus(**await asyncio.to_thread(training_record.status))


@router.put("/training-record", response_model=TrainingRecordStatus)
async def put_training_record(change: TrainingRecordUpdate) -> TrainingRecordStatus:
    """The person's switch, from the next call on. Turning it off keeps what is there."""
    return TrainingRecordStatus(**await asyncio.to_thread(training_record.turn_on if change.on else training_record.turn_off))


@router.delete("/training-record", response_model=TrainingRecordStatus)
async def delete_training_record() -> TrainingRecordStatus:
    """Turn it off and delete every record, with the key that opens them."""
    return TrainingRecordStatus(**await asyncio.to_thread(training_record.wipe))

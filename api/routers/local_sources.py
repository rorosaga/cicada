"""Local sources the APP reads and the backend parses (G133 folders, G134 note-takers).

The app owns the disk — a folder bookmark, another app's SQLite under
``~/Library`` — and posts bytes or a whitelisted projection here; the backend
never opens either (R-F1, R-N1). Every route is bearer-gated like the rest of
the API; none is on the Telegram / OAuth-callback exemption list.

Apple Calendar (G142): EventKit is read by the app; the window's events are
posted here.

Apple Reminders (G219, the G142 path): the app reads the lists the person ticked through EventKit and posts their open
reminders plus those completed in the last 90 days; one way, never written back.

Chrome's open tab groups (round 4, G160): the app reads the profile's session
file; one snapshot per group is posted here.

macOS Contacts (round 4, G154): the app reads the address book after one prompt and posts names plus which facts each
card holds; the backend enriches person pages it already has, never creates one.

Spotify on this Mac (G32, owner 2026-12-09): the app reads Spotify's own playback notification after the person turns
it on and posts each finished play; the backend keeps it in the download's listening days, never a save.

YouTube watch history (G71, 2026-10-16): the app reads Chrome's own History on this Mac — a copy, YouTube watch pages
only — and posts the visits; the backend keeps one episode per day of what was watched, never a save.

Messages (G179): the app reads the conversations the person ticked from ``chat.db`` (Full Disk Access) and posts their
rows; the backend decodes, splits into sittings and stages them — refusing any conversation not ticked.

LinkedIn connections (2026-10-16, G154's pattern): the person picks their export's ``Connections.csv`` (or the export
``.zip``) in the LinkedIn tile; the app posts its bytes and the backend enriches the person pages it already has.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, Response, UploadFile
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import (
    CamelModel,
    CalendarLocalSyncRequest,
    CalendarLocalSyncResponse,
    ContactsLocalSyncRequest,
    ContactsLocalSyncResponse,
    FolderListResponse,
    FolderRecord,
    FolderRegisterRequest,
    FolderRemoveResponse,
    FolderSyncRequest,
    FolderSyncResponse,
    FolderUpdateRequest,
    LinkedInConnectionsImportResponse,
    FollowedAccountsList,
    LinkedInConnectionsList,
    LinkedInConnectionsPreview,
    LinkedInConnectionsStatus,
    MailRequest,
    MailScreenResponse,
    MailSyncResponse,
    MessagesConversationsRequest,
    MessagesConversationsResponse,
    MessagesPhotosRequest,
    MessagesPhotosResponse,
    MessagesSettings,
    MessagesSettingsUpdate,
    MessagesSyncRequest,
    MessagesSyncResponse,
    MessagesWaitingResponse,
    ContactsBookRequest,
    ContactsBookResponse,
    ContactsBookSaved,
    RemindersLocalSyncRequest,
    RemindersLocalSyncResponse,
    TabGroupsSyncRequest,
    TabGroupsSyncResponse,
    SpotifyListeningSyncRequest,
    SpotifyListeningSyncResponse,
    WatchHistorySyncRequest,
    WatchHistorySyncResponse,
    WisprFlowCaptureResponse,
    WisprFlowPayload,
    WisprFlowSettings,
)
from api.services import reminder_heard
from api.services import (
    calendar_local,
    contacts_book,
    contacts_local,
    demo_guard,
    device_context,
    folder_source,
    follows_people,
    linkedin_people,
    listening_history,
    local_refs,
    messages_photos,
    mail_source,
    messages_source,
    paper_metadata,
    phone_numbers,
    papers,
    reminders_local,
    source_collections,
    sync_service,
    sync_state,
    tab_groups,
    watch_history,
    window_capture,
    wispr_flow,
    write_admission,
)
from api.routers.capture import refuse_capture_into_demo
from api.services.auth import request_device
from api.services.sleep_refusal import SleepWriting

router = APIRouter()

#: G141 capture-side track (R-CS15): every route below that takes something in
#: answers 409 while the demo bank is open, before its handler runs.
_DEMO_GATE = [Depends(refuse_capture_into_demo)]


def _record(folder: dict) -> FolderRecord:
    return FolderRecord(**folder, channel_id=folder_source.channel_for(folder))


@router.get("/sources/folders", response_model=FolderListResponse)
async def list_folders(settings: Settings = Depends(get_settings)):
    return FolderListResponse(folders=[_record(f) for f in folder_source.list_folders(settings.memory_path)])


async def _reapply_authorship(memory_path, folder: dict) -> list[str]:
    """F2-back R-B6/R-B7: re-derive every existing episode's authorship from the
    folder's current rules, then bring its papers' why-claims in line — through
    `papers.reconcile`, which reads the authorship each episode now declares.
    While Sleep runs the paper step waits (R-LS17): the folder is flagged
    `papers_pending` and the next sync or the Sleep tail re-parses it. Returns
    the bank-relative paths written, for the caller's one commit."""
    moved = await run_in_threadpool(folder_source.reapply_authorship, memory_path, folder["id"])
    paths = list(moved["paths"])
    if not moved["touched"]:
        return paths
    from api.services import write_admission

    if write_admission.holding():   # its callers hold the bank's write admission through their commit (G183)
        folder_source.set_flags(memory_path, folder["id"], papers_pending=True)
        return paths + [f"sources/{folder_source.FOLDERS_FILENAME}"]
    current = folder_source.get_folder(memory_path, folder["id"]) or folder
    report = await run_in_threadpool(papers.reconcile, memory_path, current, touched=moved["touched"], tombstoned={})
    return paths + list(report["paths"])


# L final review (finding 5): `ensure_project` writes a project page — `paths:` onto one Stage 5 may be rewriting, or a
# new page Sleep's `git add -A` would sweep under the model's name. Adding a folder is a person's click, so asking again
# in a minute is the honest answer; asked under the bank's write admission, held through the commit (G183).
@router.post("/sources/folders", response_model=FolderRecord, dependencies=_DEMO_GATE)
@write_admission.route(refuse=lambda: SleepWriting(
    "Cicada is tidying up your memory right now. Add the folder again in a minute."))
async def register_folder(req: FolderRegisterRequest, settings: Settings = Depends(get_settings)):
    memory_path = settings.memory_path
    device = local_refs.current_device_id()
    name = req.label if req.project_name is None else req.project_name
    # G95 (2026-11-03): a folder of meeting transcripts anchors no project — a recorder's folder is not one.
    existing = next((f for f in folder_source.list_folders(memory_path)
                     if local_refs.same_device(f.get("device"), device) and f.get("path") == req.path), None)
    if existing is not None and folder_source.kind_of(existing) != req.kind:
        # A folder's kind is set when it is first added and never flips: re-read as meetings, a notes folder's episodes
        # would be replaced by meetings and its notes tombstoned (and the reverse). Nothing is written.
        raise HTTPException(409, folder_source.KIND_REFUSAL[folder_source.kind_of(existing)])
    meetings = req.kind == "meetings"
    project_id, created = ("", False) if meetings else await run_in_threadpool(
        folder_source.ensure_project, memory_path, name, path=req.path, device=device)
    folder = folder_source.register(
        memory_path, label=req.label, path=req.path, include=req.include, exclude=req.exclude,
        authorship=[r.model_dump() for r in req.authorship] if req.authorship is not None else None,
        project_id=project_id or None, device=device, kind=req.kind, recorder=req.recorder)
    paths = [f"sources/{folder_source.FOLDERS_FILENAME}"]
    if project_id:
        paths.append(f"entities/{project_id}.md")
    trigger = "user/companion_app"
    if req.authorship is not None and not meetings:
        # A re-pick that carries rules is a rules change too (R-B6); a new folder has nothing to move.
        moved = await _reapply_authorship(memory_path, folder)
        if moved:
            paths += moved
            trigger = folder_source.AUTHORSHIP_TRIGGER
    await folder_source.commit_paths_for(
        memory_path, paths, subject=f"Folder added ({folder['label']})", trigger=trigger,
        channel=folder_source.channel_for(folder))
    return _record(folder)


@router.put("/sources/folders/{folder_id}", response_model=FolderRecord, dependencies=_DEMO_GATE)
@write_admission.route()   # held, never refused: the paper step waits while Sleep holds the pages (R-LS17)
async def update_folder(folder_id: str, req: FolderUpdateRequest, settings: Settings = Depends(get_settings)):
    memory_path = settings.memory_path
    folder = folder_source.update(
        memory_path, folder_id, label=req.label,
        authorship=[r.model_dump() for r in req.authorship] if req.authorship is not None else None)
    if folder is None:
        raise HTTPException(404, f"No folder {folder_id!r}")
    paths = [f"sources/{folder_source.FOLDERS_FILENAME}"]
    trigger = "user/companion_app"
    if req.authorship is not None and not folder_source.is_meetings(folder):
        # F2-back R-B6: the rules and the episodes they relabel land in ONE `user` commit.
        paths += await _reapply_authorship(memory_path, folder)
        trigger = folder_source.AUTHORSHIP_TRIGGER
    await folder_source.commit_paths_for(
        memory_path, paths, subject=f"Folder settings ({folder['label']})", trigger=trigger,
        channel=folder_source.channel_for(folder))
    return _record(folder)


@router.delete("/sources/folders/{folder_id}", response_model=FolderRemoveResponse)
async def remove_folder(folder_id: str, settings: Settings = Depends(get_settings)):
    if not folder_source.remove(settings.memory_path, folder_id):
        raise HTTPException(404, f"No folder {folder_id!r}")
    await folder_source.commit_paths_for(
        settings.memory_path, [f"sources/{folder_source.FOLDERS_FILENAME}"],
        subject="Folder removed", trigger="user/companion_app")
    return FolderRemoveResponse(removed=True)


@router.post("/sources/folders/{folder_id}/sync", response_model=FolderSyncResponse, dependencies=_DEMO_GATE)
@write_admission.route()   # held, never refused: capture is never gated, the paper step waits (R-LS17, G183)
async def sync_folder(
    folder_id: str,
    req: FolderSyncRequest,
    background: BackgroundTasks,
    preview: bool = Query(False),
    resolve: bool = Query(False),
    settings: Settings = Depends(get_settings),
):
    """Stage one batch of files the app read (R-F1). ``?preview=true`` counts
    and writes nothing — the add-folder sheet shows it before anything lands.
    ``?resolve=true`` (the first add, or "Sync now") also fetches paper
    details from the arXiv and Crossref APIs after the response (R-LS18)."""
    memory_path = settings.memory_path
    folder = folder_source.get_folder(memory_path, folder_id)
    if folder is None:
        raise HTTPException(404, f"No folder {folder_id!r}")
    if len(req.files) > folder_source.MAX_BATCH_FILES:
        raise HTTPException(413, f"at most {folder_source.MAX_BATCH_FILES} files per request")
    if sum(len(f.content_b64) for f in req.files) * 3 // 4 > folder_source.MAX_BATCH_BYTES:
        raise HTTPException(413, "batch too large. Send fewer files per request")
    files = [folder_source.IncomingFile(f.relpath, f.mtime, f.sha256, f.content_b64) for f in req.files]
    out = await run_in_threadpool(folder_source.sync, memory_path, folder, files, req.deleted, preview=preview,
                                  tz_name=req.tz_name)
    channel = folder_source.channel_for(folder)
    meetings = folder_source.is_meetings(folder)
    staged = out.pop("_staged")
    texts = out.pop("_texts")
    if preview:
        # The sheet shows how many papers a folder holds before anything lands
        # — counted from the posted bytes, nothing written (R-F3).
        if not meetings:
            out["papers_found"] = await run_in_threadpool(papers.count_papers, list(texts.values()))
        return FolderSyncResponse(**out)
    attempted = len(files)
    if attempted and len(out["errors"]) == attempted:
        sync_state.record_error(memory_path, channel, f"{attempted} file(s) could not be read")
    else:
        sync_state.record_sync(memory_path, channel,
                               count=folder_source.live_file_count(memory_path, folder_id))
    paths = list(staged.paths)
    registry_moved = bool(staged.paths)  # ``sync`` stamped ``last_sync``
    # A meeting folder has no papers (G95): its files are transcripts, never a reading list.
    paper_work = not meetings and bool(staged.touched or staged.tombstoned_sources)
    if write_admission.holding():
        # R-LS17: Stage 5 may be rewriting the same pages; the episodes are
        # staged, the paper step waits for the next sync or the Sleep tail.
        if paper_work and not folder.get("papers_pending"):
            folder_source.set_flags(memory_path, folder_id, papers_pending=True)
            registry_moved = True
        out["papers_pending"] = bool(paper_work or folder.get("papers_pending"))
    elif folder.get("papers_pending") or paper_work:
        if folder.get("papers_pending"):
            report = await run_in_threadpool(
                papers.reparse_folder, memory_path, folder, tombstoned=staged.tombstoned_sources)
            folder_source.set_flags(memory_path, folder_id, papers_pending=False)
            registry_moved = True
        else:
            report = await run_in_threadpool(
                papers.reconcile, memory_path, folder, touched=staged.touched,
                tombstoned=staged.tombstoned_sources,
                renamed=[*staged.renamed_sources, *staged.replaced_sources])   # a renamed section keeps its citations
        out.update(papers_found=report["papers_found"], papers_created=report["papers_created"],
                   removals_proposed=report["removals_proposed"])
        paths += report["paths"]
    if registry_moved:
        paths.append(f"sources/{folder_source.FOLDERS_FILENAME}")
    # Nothing moved → no commit: a no-change rescan (the app's full pass on
    # launch) must not churn git or the sources ETag (Task 2 review, R-LS30).
    if paths:
        await folder_source.commit_paths_for(
            memory_path, paths, subject=f"Folder sync ({folder['label']})", trigger="folder/sync",
            channel=channel)
    if resolve and not meetings:
        # R-LS18: the person asked (first add, or "Sync now") — fetch details
        # after the response, one run per process, skipped while Sleep runs.
        background.add_task(paper_metadata.resolve_in_background, memory_path)
    return FolderSyncResponse(**out)


@router.get("/capture/local-source/wispr-flow/settings", response_model=WisprFlowSettings)
async def get_wispr_settings(settings: Settings = Depends(get_settings)):
    return WisprFlowSettings(**wispr_flow.load_settings(settings.memory_path))


@router.put("/capture/local-source/wispr-flow/settings", response_model=WisprFlowSettings, dependencies=_DEMO_GATE)
async def put_wispr_settings(req: WisprFlowSettings, settings: Settings = Depends(get_settings)):
    saved = wispr_flow.save_settings(settings.memory_path, enabled=req.enabled,
                                     include_dictation=req.include_dictation,
                                     owner_speaker_names=req.owner_speaker_names)
    await folder_source.commit_paths_for(
        settings.memory_path, [f"sources/{wispr_flow.SETTINGS_FILENAME}"],
        subject="Wispr Flow settings", trigger="user/companion_app", channel=wispr_flow.CHANNEL_ID)
    return WisprFlowSettings(**saved)


@router.post("/capture/local-source/wispr-flow", response_model=WisprFlowCaptureResponse, dependencies=_DEMO_GATE)
@write_admission.route()   # held, never refused: the episodes always stage, the to-do claims wait (G183)
async def capture_wispr_flow(req: WisprFlowPayload, settings: Settings = Depends(get_settings)):
    """Stage what the app read from Wispr Flow (R-N1). 409 while the source is off
    for this memory — the app only posts when it is on, so a 409 means the two
    disagree, and staging would ignore the person's choice."""
    memory_path = settings.memory_path
    current = wispr_flow.load_settings(memory_path)
    if not current["enabled"]:
        raise HTTPException(409, "Wispr Flow is turned off for this memory. Switch it on from the Sources page.")
    if len(req.meetings) > wispr_flow.MAX_MEETINGS or len(req.history or []) > wispr_flow.MAX_HISTORY:
        raise HTTPException(413, "too many rows in one request. Send them in smaller batches")
    # `by_alias=False` is load-bearing: `CamelModel` sets `serialize_by_alias=True`, so a bare
    # `model_dump()` returns `deletedMeetingIds`/`deletedNoteIds` and `ingest` (which reads the
    # snake_case keys) would silently never tombstone anything. `test_the_routes` pins it.
    # L final review (finding 5): a to-do claim lands on the owner's page, which
    # Stage 5 rewrites — while a cycle runs the episodes stage now and the
    # claims wait for the next sync or the Sleep tail (the R-LS17 rule).
    sleeping = write_admission.holding()
    report = await run_in_threadpool(wispr_flow.ingest, memory_path, req.model_dump(by_alias=False), current,
                                     defer_todos=sleeping)
    sync_state.record_sync(memory_path, wispr_flow.CHANNEL_ID, count=report.pop("live"))
    await folder_source.commit_paths_for(memory_path, report.pop("paths"), subject="Wispr Flow sync",
                                         trigger="wispr-flow/sync", channel=wispr_flow.CHANNEL_ID)
    return WisprFlowCaptureResponse(**report)


@router.post("/sources/calendar-local/sync", response_model=CalendarLocalSyncResponse, dependencies=_DEMO_GATE)
async def sync_calendar_local(req: CalendarLocalSyncRequest, settings: Settings = Depends(get_settings)):
    """G142 (round 4 C6): stage one rolling window the app read through EventKit.
    413 above ``calendar_local.MAX_EVENTS``; 422 for a window with no offset or
    out of order; nothing staged either way. One ``user`` commit per sync
    (trigger ``capture/calendar``), scoped to the episodes it wrote — a
    no-change re-read commits nothing."""
    memory_path = settings.memory_path
    if len(req.events) > calendar_local.MAX_EVENTS:
        raise HTTPException(413, f"at most {calendar_local.MAX_EVENTS} events per sync. Send a shorter window")
    try:
        out = await run_in_threadpool(calendar_local.sync, memory_path, req.model_dump(by_alias=False),
                                      bank=memory_path.name)
    except calendar_local.PayloadError as exc:
        raise HTTPException(422, str(exc))
    # 2026-11-04 — the calendars this read named, with their accounts: the Sources page's account → calendar view.
    sync_state.record_sync(memory_path, calendar_local.CHANNEL_ID, count=out.pop("live"),
                           extra={source_collections.KEY: source_collections.after_sync(
                               memory_path, calendar_local.CHANNEL_ID, [c.model_dump() for c in req.calendars],
                               {e.calendar_id for e in req.events})})
    await folder_source.commit_paths_for(memory_path, out.pop("paths"), subject="Calendar sync",
                                         trigger="capture/calendar", channel=calendar_local.CHANNEL_ID)
    return CalendarLocalSyncResponse(**out, bank=memory_path.name)


@router.post("/sources/reminders-local/sync", response_model=RemindersLocalSyncResponse, dependencies=_DEMO_GATE)
async def sync_reminders_local(req: RemindersLocalSyncRequest, settings: Settings = Depends(get_settings)):
    """G219: stage the reminders of the lists the person ticked, read by the app through EventKit. 413 above
    ``reminders_local.MAX_REMINDERS``; 422 for a ``completedSince`` with no offset; nothing staged either way. One
    ``user`` commit per sync (trigger ``capture/reminders``), scoped to the episodes it wrote — a no-change re-read
    commits nothing. Episodes only, never an entity page or a backlog item (capture, ungated by rail)."""
    memory_path = settings.memory_path
    if len(req.reminders) > reminders_local.MAX_REMINDERS:
        raise HTTPException(413, f"at most {reminders_local.MAX_REMINDERS} reminders per sync")
    try:
        out = await run_in_threadpool(reminders_local.sync, memory_path, req.model_dump(by_alias=False),
                                      bank=memory_path.name)
    except reminders_local.PayloadError as exc:
        raise HTTPException(422, str(exc))
    sync_state.record_sync(memory_path, reminders_local.CHANNEL_ID, count=out.pop("live"),
                           extra={source_collections.KEY: source_collections.after_sync(
                               memory_path, reminders_local.CHANNEL_ID, [lst.model_dump() for lst in req.lists],
                               {r.list_id for r in req.reminders})})
    await folder_source.commit_paths_for(memory_path, out.pop("paths"), subject="Reminders sync",
                                         trigger="capture/reminders", channel=reminders_local.CHANNEL_ID)
    return RemindersLocalSyncResponse(**out, bank=memory_path.name)


@router.post("/sources/apple-mail/screen", response_model=MailScreenResponse, dependencies=_DEMO_GATE)
async def screen_apple_mail(req: MailRequest, settings: Settings = Depends(get_settings)):
    """G155: the headers pass of an Apple Mail read — which messages are worth remembering (`mail_importance`, no model).
    The app then fetches the words of the kept ones only. Computes only, stores nothing (the addresses the person
    has written to are learned by the sync, salted and hashed). 413 above ``MAX_MESSAGES_PER_REQUEST``."""
    memory_path = settings.memory_path
    if len(req.messages) > mail_source.MAX_MESSAGES_PER_REQUEST:
        raise HTTPException(413, f"at most {mail_source.MAX_MESSAGES_PER_REQUEST} messages per request")
    try:
        out = await run_in_threadpool(mail_source.screen, memory_path, req.model_dump(by_alias=False))
    except mail_source.PayloadError as exc:
        raise HTTPException(422, str(exc))
    return MailScreenResponse(**out)


@router.post("/sources/apple-mail/sync", response_model=MailSyncResponse, dependencies=_DEMO_GATE)
async def sync_apple_mail(req: MailRequest, settings: Settings = Depends(get_settings)):
    """G155: stage the kept messages of the ticked accounts, one episode per thread. The backend decides again, so an app
    cannot widen what is stored. 413 above ``MAX_MESSAGES_PER_REQUEST``, 422 for a payload it cannot trust. One ``user``
    commit per sync (trigger ``capture/apple-mail``), scoped to the threads it wrote; episodes only."""
    memory_path = settings.memory_path
    if len(req.messages) > mail_source.MAX_MESSAGES_PER_REQUEST:
        raise HTTPException(413, f"at most {mail_source.MAX_MESSAGES_PER_REQUEST} messages per request")
    try:
        out = await run_in_threadpool(mail_source.stage, memory_path, req.model_dump(by_alias=False),
                                      bank=memory_path.name)
    except mail_source.PayloadError as exc:
        raise HTTPException(422, str(exc))
    sync_state.record_sync(memory_path, mail_source.CHANNEL_ID, count=mail_source.live_count(memory_path))
    paths = out.pop("paths") + [f"sources/{mail_source.SETTINGS_FILENAME}"]
    await folder_source.commit_paths_for(memory_path, paths, subject="Mail sync", trigger="capture/apple-mail",
                                         channel=mail_source.CHANNEL_ID)
    return MailSyncResponse(**out, bank=memory_path.name)


@router.post("/sources/tab-groups/sync", response_model=TabGroupsSyncResponse, dependencies=_DEMO_GATE)
async def sync_tab_groups(req: TabGroupsSyncRequest, settings: Settings = Depends(get_settings)):
    """Round 4 (G160 first slice): stage one browser profile's open tab groups, read by the app. 413 above
    ``tab_groups.MAX_GROUPS`` groups or ``MAX_TABS_PER_REQUEST`` tabs; 422 for a browser or profile the backend does
    not read; nothing staged either way. One ``user`` commit per sync (trigger ``capture/tab-groups``), scoped to the
    episodes it wrote — an unchanged snapshot commits nothing."""
    memory_path = settings.memory_path
    if len(req.groups) > tab_groups.MAX_GROUPS or sum(len(g.tabs) for g in req.groups) > tab_groups.MAX_TABS_PER_REQUEST:
        raise HTTPException(413, "too many tab groups in one request")
    try:
        out = await run_in_threadpool(tab_groups.sync, memory_path, req.model_dump(by_alias=False), bank=memory_path.name)
    except tab_groups.PayloadError as exc:
        raise HTTPException(422, str(exc))
    channel = tab_groups.channel_id(req.browser.strip().lower())
    sync_state.record_sync(memory_path, channel, count=out["groups"], extra={"tabs": out["tabs"]})
    await folder_source.commit_paths_for(memory_path, out.pop("paths"), subject="Tab groups sync",
                                         trigger="capture/tab-groups", channel=channel)
    return TabGroupsSyncResponse(**out, bank=memory_path.name)


@router.post("/sources/watch-history/sync", response_model=WatchHistorySyncResponse, dependencies=_DEMO_GATE)
async def sync_watch_history(req: WatchHistorySyncRequest, settings: Settings = Depends(get_settings)):
    """G71 (2026-10-16): the YouTube videos the person watched in a browser, read by the app from the browser's own
    History file (a copy; only YouTube watch pages leave the app) after the person turned this on. Episodes only —
    one per day of what was watched, through the stager — so it is capture, ungated like every Awake writer. 413
    above ``watch_history.MAX_VISITS``; 422 for a browser or profile the backend does not read. One ``user`` commit
    per sync (trigger ``capture/watch-history``), scoped to the days it wrote — a re-read with nothing new commits
    nothing."""
    memory_path = settings.memory_path
    if len(req.visits) > watch_history.MAX_VISITS:
        raise HTTPException(413, f"at most {watch_history.MAX_VISITS} visits per sync. Send them in batches")
    try:
        out = await run_in_threadpool(watch_history.sync_browser, memory_path, req.model_dump(by_alias=False),
                                      bank=memory_path.name)
    except watch_history.PayloadError as exc:
        raise HTTPException(422, str(exc))
    channel = watch_history.channel_id(req.browser.strip().lower())
    # The row's count is what memory holds (every door's days), never this pass's few new visits.
    sync_state.record_sync(memory_path, channel, count=out["videos"], extra={"days": out.pop("days")})
    await folder_source.commit_paths_for(memory_path, out.pop("paths"), subject="Watch history sync",
                                         trigger="capture/watch-history", channel=channel)
    return WatchHistorySyncResponse(**out, bank=memory_path.name)


@router.post("/sources/spotify/listening/sync", response_model=SpotifyListeningSyncResponse, dependencies=_DEMO_GATE)
async def sync_spotify_listening(req: SpotifyListeningSyncRequest, settings: Settings = Depends(get_settings)):
    """G32 (owner 2026-12-09): what the person listened to in Spotify's Mac app, read by the app from Spotify's own
    playback notification after the person turned it on. The plays join the download's listening days (one
    index-only episode per day, ruling 30; never a save), so a play the download brings later is the same play.
    Capture, ungated like every Awake writer. 413 above ``listening_history.MAC_MAX_PLAYS``. One ``user`` commit per
    sync (trigger ``capture/spotify-listening``), scoped to the days it wrote."""
    memory_path = settings.memory_path
    if len(req.plays) > listening_history.MAC_MAX_PLAYS:
        raise HTTPException(413, f"at most {listening_history.MAC_MAX_PLAYS} plays per sync. Send them in batches")
    out = await run_in_threadpool(listening_history.sync_mac, memory_path,
                                  [p.model_dump(by_alias=False) for p in req.plays], bank=memory_path.name)
    sync_state.record_sync(memory_path, SPOTIFY_LISTENING_CHANNEL, count=out["days"])
    await folder_source.commit_paths_for(memory_path, out.pop("paths"), subject="Spotify listening sync",
                                         trigger="capture/spotify-listening", channel=SPOTIFY_LISTENING_CHANNEL)
    return SpotifyListeningSyncResponse(**out, bank=memory_path.name)


#: The Sources row the listening days show under (``source_overview``'s ``spotify-listening``).
SPOTIFY_LISTENING_CHANNEL = "spotify-listening"


class _RevealNumbers(CamelModel):
    tokens: list[str] = []


def _this_mac_only(request: Request) -> None:
    """Ruling 55: a number is shown on the Mac that holds the vault. A device token, a client of this server by
    any route, is refused, and neither route is on the remote listener (it serves MCP and `/v1` alone)."""
    if request_device(request) is not None:
        raise HTTPException(status_code=403, detail="A number is shown only on the Mac that holds it.")


@router.post("/people/numbers/reveal")
def reveal_numbers(req: _RevealNumbers, request: Request, settings: Settings = Depends(get_settings)):
    """THE door from a token to its digits (`phone_numbers.reveal`): the app's, for what it is showing. Never stored,
    never logged, never in another response. ``problem`` is the sentence when the vault can't be used."""
    _this_mac_only(request)
    wanted = [t for t in req.tokens[:500] if phone_numbers.TOKEN_ID_RE.match(str(t))]
    return {"numbers": phone_numbers.reveal(settings.memory_path, wanted),
            "problem": phone_numbers.problem(settings.memory_path)}


@router.get("/people/numbers/match-key")
def number_match_key(request: Request, settings: Settings = Depends(get_settings)):
    """The vault's key for the app to hash a card's numbers on this Mac, so no digit crosses the wire (R-SR8). Nothing
    while the feature is off or the vault can't be used: an app that gets none posts no keys."""
    _this_mac_only(request)
    if not phone_numbers.enabled():
        return {"key": None}
    try:
        return {"key": phone_numbers.match_key(settings.memory_path)}
    except phone_numbers.VaultUnavailable:
        return {"key": None}


class _NumbersSwitch(CamelModel):
    on: bool


@router.get("/people/numbers/switch")
def numbers_switch(request: Request, settings: Settings = Depends(get_settings)):
    _this_mac_only(request)
    return {"on": phone_numbers.enabled(), "problem": phone_numbers.problem(settings.memory_path)}


@router.put("/people/numbers/switch")
def set_numbers_switch(req: _NumbersSwitch, request: Request, settings: Settings = Depends(get_settings)):
    """Ruling 55's yes or no, on this Mac (`phone_numbers.set_enabled`): the file every process reads. Recorded
    as what this route knows: the API token asked, which anything holding it can do."""
    _this_mac_only(request)
    record = phone_numbers.set_enabled(req.on)
    return {**record, "problem": phone_numbers.problem(settings.memory_path)}


class _ChatWindowSwitch(CamelModel):
    app: str
    on: bool


def _chat_window_here(request: Request) -> None:
    """Ruling 96: the window read is this Mac's; a device token, another computer's app, sets its own."""
    if request_device(request) is not None:
        raise HTTPException(status_code=403, detail="Each computer turns on reading its own chat windows.")


@router.get("/sources/chat-window")
def chat_window_switch(request: Request):
    """Whether the app reads each AI chat app's window on this Mac (ruling 96, `window_capture`)."""
    _chat_window_here(request)
    return {"apps": window_capture.state()}


@router.put("/sources/chat-window")
def set_chat_window_switch(req: _ChatWindowSwitch, request: Request):
    """The person's Connect or off switch for one chat app's window (`window_capture.set_enabled`): the file every
    process reads, so the backend refuses that app's window turns while it is off and the local relay steps aside while
    it is on. Recorded as what this route knows: the API token asked."""
    _chat_window_here(request)
    if req.app not in window_capture.APPS:
        raise HTTPException(status_code=422, detail="Not an app whose window Cicada reads.")
    return window_capture.set_enabled(req.app, req.on)


@router.post("/people/numbers/new-vault")
def start_new_vault(request: Request, settings: Settings = Depends(get_settings)):
    """The person's own way out of a lost vault: the old file is set aside whole, never deleted (`phone_numbers.new_vault`)."""
    _this_mac_only(request)
    try:
        return phone_numbers.new_vault(settings.memory_path)
    except phone_numbers.VaultHealthy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/sources/contacts-local/sync", response_model=ContactsLocalSyncResponse, dependencies=_DEMO_GATE)
@write_admission.route(refuse=lambda: SleepWriting(contacts_local.SLEEP_REFUSAL))
async def sync_contacts_local(req: ContactsLocalSyncRequest, settings: Settings = Depends(get_settings)):
    """G154 (round 4): enrich the person pages Cicada already has from the address book the app read. 409 while Sleep
    runs (this writes entity pages Stage 5 rewrites); 413 above ``contacts_local.MAX_CONTACTS``; 422 for a payload the
    backend cannot trust. One ``user`` commit per sync (trigger ``capture/contacts``), scoped to the pages it changed —
    an unchanged address book commits nothing. Cards that match no page wait outside the bank for a first mention
    (owner ruling 2026-10-20; ``waiting`` counts them)."""
    memory_path = settings.memory_path
    if len(req.contacts) > contacts_local.MAX_CONTACTS:
        raise HTTPException(413, f"at most {contacts_local.MAX_CONTACTS} contacts per sync")
    try:
        out = await run_in_threadpool(contacts_local.sync, memory_path, req.model_dump(by_alias=False),
                                      bank=memory_path.name)
    except contacts_local.PayloadError as exc:
        raise HTTPException(422, str(exc))
    except contacts_local.Disconnected as exc:
        raise HTTPException(409, str(exc))
    sync_state.record_sync(memory_path, contacts_local.CHANNEL_ID, count=out["contacts"], extra={"people": out["people"]})
    await folder_source.commit_paths_for(memory_path, out.pop("paths"), subject="Contacts sync",
                                         trigger="capture/contacts", channel=contacts_local.CHANNEL_ID)
    return ContactsLocalSyncResponse(**out, bank=memory_path.name)


@router.delete("/sources/contacts-local/waiting")
async def forget_contacts_waiting(connection: str | None = Query(None, max_length=64)):
    """Review of #391: the app stopped Contacts (Disconnect, or access found taken away) — every bank's waiting cards
    and thumbnails are deleted (Contacts is app-wide), so no first mention and no tail rematch uses a card again.
    Writes nothing in a bank and is accepted even while Sleep runs (review of #393): the app calls it once and never
    asks again, so a 409 would leave the cards of an address book the person disconnected. It deletes the set at once
    and stamps a forget marker outside every bank (``contacts_local.forgotten_since``); every Sleep read of the set —
    Stage 2's first-mention index, Stage 5's seed, the tail's rematch and its save back — treats what it read before
    the marker as empty. ``connection`` (the app's id for the connection it ends) drops any sync still in flight from
    it. Counts only, never a name."""
    return {"forgotten": await run_in_threadpool(contacts_local.forget_waiting, connection)}


def _book_scope() -> str:
    """The device that signed this request (from its token, never its body): a Mac reads only the book it posted."""
    return contacts_book.scope_of(device_context.current())


@router.put("/sources/contacts-local/book", response_model=ContactsBookSaved, dependencies=_DEMO_GATE)
async def put_contacts_book(req: ContactsBookRequest, settings: Settings = Depends(get_settings)):
    """G154 (owner 2026-11-04): every card of the book the app read, names and thumbnails, for the Contacts page's
    faces. Outside every bank and read by no match (``contacts_book``), so it is accepted while Sleep runs; on a copy it
    runs here, where the reader is. 409 for a connection the person ended, 413 above ``MAX_CONTACTS``."""
    bank = settings.memory_path.name
    cards = [c.model_dump(by_alias=False) for c in req.cards]
    try:
        total = await run_in_threadpool(contacts_book.save, bank, _book_scope(), cards, connection=req.connection)
    except contacts_local.PayloadError as exc:
        raise HTTPException(413, str(exc))
    except contacts_local.Disconnected as exc:
        raise HTTPException(409, str(exc))
    return ContactsBookSaved(total=total)


@router.get("/sources/contacts-local/book", response_model=ContactsBookResponse)
async def get_contacts_book(settings: Settings = Depends(get_settings)):
    """Every card this Mac posted, as faces: the app's own read, token-gated like every route and on no agent door (no
    tool, no CLI command, not on the remote listener). A read that is not a Store domain, no ETag; the app caches it in
    memory. Which card has a page is derived from the pages here."""
    memory_path = settings.memory_path
    return ContactsBookResponse(**await run_in_threadpool(contacts_book.read, memory_path, memory_path.name,
                                                          _book_scope()))


@router.get("/sources/contacts-local/book/{key}/photo")
async def get_contacts_book_photo(key: str, settings: Settings = Depends(get_settings)):
    """One face's thumbnail from this Mac's own book; 404 draws the monogram. ``no-store``: a forget leaves no copy in
    a disk cache."""
    memory_path = settings.memory_path
    found = await run_in_threadpool(contacts_book.photo, memory_path, memory_path.name, _book_scope(), key)
    if found is None:
        raise HTTPException(404, "no photo for this card")
    media = "image/png" if found[1] == "png" else "image/jpeg"
    return Response(content=found[0], media_type=media, headers={"Cache-Control": "no-store"})


@router.delete("/sources/contacts-local/book")
async def forget_contacts_book(connection: str | None = Query(None, max_length=64)):
    """Contacts was stopped: the same forget as ``DELETE /waiting``, under a route that runs on this computer. On a copy
    ``/waiting`` goes to the home and this computer's own book would stay, so the app sends both. Counts only."""
    return {"forgotten": await run_in_threadpool(contacts_local.forget_waiting, connection)}


# --- LinkedIn connections (2026-10-16; G154's pattern) ---------------------------------------------------------------


async def _connections_bytes(file: UploadFile) -> bytes:
    data = await file.read(linkedin_people.MAX_BYTES + 1)
    if len(data) > linkedin_people.MAX_BYTES:
        raise HTTPException(413, "That file is too large to be a LinkedIn connections export.")
    return data


@router.get("/sources/linkedin-connections", response_model=LinkedInConnectionsStatus)
async def linkedin_connections_status(settings: Settings = Depends(get_settings)):
    """The kept export's day and how many connections it lists — what the LinkedIn tile shows. Not a Store domain."""
    bank = settings.memory_path.name
    return LinkedInConnectionsStatus(**linkedin_people.status(bank), bank=bank)


@router.get("/sources/linkedin-connections/list", response_model=LinkedInConnectionsList)
async def linkedin_connections_list(request: Request, response: Response, query: str = Query("", max_length=120),
                                    since: str | None = Query(None, max_length=10),
                                    until: str | None = Query(None, max_length=10), offset: int = Query(0, ge=0),
                                    limit: int = Query(50, ge=1, le=linkedin_people.MAX_ROWS),
                                    settings: Settings = Depends(get_settings)):
    """G245 (ruling 78 (c), owner 2026-11-24): the person's connections in the order they were made — name, headline,
    profile link, the day and how exactly it is known, and the matched page's id when there is exactly one (one index of the
    pages per request). The one route that names them, so: the local API only (not on ``/mcp``, ``/v1`` or any remote
    door), 409 on a demo bank, read from the directory outside every bank at this moment and written nowhere, wiped by the
    forget route and by trashing the bank. On a copy it answers from this computer's own directory, like the Contacts
    page's book (``GET_FROM_HOME`` does not carry it). Not a Store domain: the ETag is a digest of the body and the app
    caches it in memory."""
    memory_path = settings.memory_path
    if demo_guard.is_demo(memory_path):
        raise HTTPException(409, "A demo bank holds no one's real connections.")
    body = await run_in_threadpool(linkedin_people.list_rows, memory_path, memory_path.name, query=query, since=since,
                                   until=until, offset=offset, limit=limit)
    body["bank"] = memory_path.name
    etag = '"' + sync_service._digest(body) + '"'
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    return LinkedInConnectionsList(**body)


@router.delete("/sources/linkedin-connections")
@write_admission.route(refuse=lambda: SleepWriting(linkedin_people.FORGET_SLEEP_REFUSAL))
async def forget_linkedin_connections(settings: Settings = Depends(get_settings)):
    """Review of #391: forget this bank's kept LinkedIn export — Sleep's rematch never reads it again. Pages already
    enriched keep what they gained. Counts only. Writes nothing in a bank, but admitted (G183): Sleep's tail reads the
    export inside its window (``linkedin_people.rematch``), so a forget answered mid-run could still see its pages
    enriched from the export after it said "forgotten". 409 while Sleep holds the pages."""
    bank = settings.memory_path.name
    return {"forgotten": await run_in_threadpool(linkedin_people.forget_directory, bank), "bank": bank}


# --- The accounts the person follows (G245, ruling 79 (b)) -----------------------------------------------------------


def _follows_site(site: str) -> str:
    if site not in follows_people.SITES:
        raise HTTPException(404, f"No following list is kept for {site!r}.")
    return site


@router.get("/sources/follows/list", response_model=FollowedAccountsList)
async def followed_accounts_list(request: Request, response: Response, site: str = Query("x", max_length=20),
                                 query: str = Query("", max_length=120), offset: int = Query(0, ge=0),
                                 limit: int = Query(50, ge=1, le=follows_people.MAX_ROWS), gone: bool = Query(False),
                                 settings: Settings = Depends(get_settings)):
    """G245 (ruling 79 (b)): the accounts the person follows — name, handle, link and the one page each is when there is
    exactly one (``proposed`` when only the name says so). The one route that names them, so: the local API only (not on
    ``/mcp``, ``/v1`` or any remote door), 409 on a demo bank, read from the directory outside every bank at this moment
    and written nowhere, wiped by the forget route and by trashing the bank. On a copy it answers from this computer's own
    directory (``GET_FROM_HOME`` does not carry it). Not a Store domain: the ETag is a digest of the body and the app holds
    the rows in memory only."""
    memory_path = settings.memory_path
    if demo_guard.is_demo(memory_path):
        raise HTTPException(409, "A demo bank holds no one's real following list.")
    body = await run_in_threadpool(follows_people.list_rows, memory_path, memory_path.name, _follows_site(site),
                                   query=query, offset=offset, limit=limit, gone=gone)
    body["bank"] = memory_path.name
    etag = '"' + sync_service._digest(body) + '"'
    if (early := sync_service.conditional(request, response, etag)) is not None:
        return early
    return FollowedAccountsList(**body)


@router.delete("/sources/follows/{site}")
@write_admission.route(refuse=lambda: SleepWriting(follows_people.FORGET_SLEEP_REFUSAL))
async def forget_followed_accounts(site: str, settings: Settings = Depends(get_settings)):
    """Forget this bank's kept following list for one site — Sleep's rematch never reads it again, and every account,
    handle and link it held is gone. Pages that already gained a link or a dated fact keep them. Counts only. Writes nothing
    in a bank, but admitted (G183): Sleep's tail reads the list inside its window (``follows_people.rematch``), so a forget
    answered mid-run could still see pages enriched from it after it said "forgotten". 409 while Sleep holds the pages."""
    bank = settings.memory_path.name
    return {"forgotten": await run_in_threadpool(follows_people.forget, bank, _follows_site(site)), "bank": bank}


@router.post("/sources/linkedin-connections/preview", response_model=LinkedInConnectionsPreview,
             dependencies=_DEMO_GATE)
async def preview_linkedin_connections(file: UploadFile = File(...), exported_on: str | None = Query(None),
                                       settings: Settings = Depends(get_settings)):
    """What an import of this ``Connections.csv`` (or export ``.zip``) would do: how many connections match a person
    page Cicada already has, how many are ambiguous or unknown. Reads pages, writes nothing, keeps nothing."""
    data = await _connections_bytes(file)
    try:
        out = await run_in_threadpool(linkedin_people.preview, settings.memory_path, data, file.filename or "",
                                      exported_on=exported_on)
    except linkedin_people.PayloadError as exc:
        raise HTTPException(422, str(exc))
    return LinkedInConnectionsPreview(**out, bank=settings.memory_path.name)


@router.post("/sources/linkedin-connections/import", response_model=LinkedInConnectionsImportResponse,
             dependencies=_DEMO_GATE)
@write_admission.route(refuse=lambda: SleepWriting(linkedin_people.SLEEP_REFUSAL))
async def import_linkedin_connections(file: UploadFile = File(...), exported_on: str | None = Query(None),
                                      settings: Settings = Depends(get_settings)):
    """Enrich the person pages Cicada already has from the person's LinkedIn connections — never a new page (the
    promotion rail): a matched page gains its profile link as a source and its company, position and day connected as
    dated ``external:linkedin`` claims, newest export winning. The rest is kept outside the bank for later matches.
    409 while Sleep runs; 422 for a file that is not the export. One ``user`` commit (trigger
    ``capture/linkedin-connections``), scoped to the pages it changed — a re-import commits nothing."""
    memory_path = settings.memory_path
    data = await _connections_bytes(file)
    try:
        report = await run_in_threadpool(linkedin_people.import_connections, memory_path, data, file.filename or "",
                                         exported_on=exported_on, bank=memory_path.name)
    except linkedin_people.PayloadError as exc:
        raise HTTPException(422, str(exc))
    await folder_source.commit_paths_for(memory_path, report.paths, subject="LinkedIn connections",
                                         trigger=linkedin_people.TRIGGER_IMPORT, channel=linkedin_people.CHANNEL_ID)
    counts = report.counts()
    return LinkedInConnectionsImportResponse(**counts, bank=memory_path.name)


# --- Messages (G179; G188's minimal slice) ---------------------------------------------------------------------------


@router.get("/sources/messages/settings", response_model=MessagesSettings)
async def get_messages_settings(settings: Settings = Depends(get_settings)):
    return MessagesSettings(**messages_source.load_settings(settings.memory_path))


@router.put("/sources/messages/settings", response_model=MessagesSettings, dependencies=_DEMO_GATE)
async def put_messages_settings(req: MessagesSettingsUpdate, settings: Settings = Depends(get_settings)):
    """Tick or untick a conversation, mark who it is with, or turn agent suggestions on or off. A changed mark
    re-renders that conversation's saved sittings in place (from the episodes themselves; nothing is re-read from the
    Mac), so the next Sleep reads the agent's turns as the agent's. Unticking stops the next sync and keeps every
    saved episode. One ``user`` commit: the settings file plus any episode re-rendered."""
    memory_path = settings.memory_path
    conversation = None
    if req.conversation is not None:
        c = req.conversation
        conversation = {"id": c.id, "name": c.name, "service": c.service, "ticked": c.ticked, "pinned": c.pinned}
        if c.clear_actor:
            conversation["actor"] = None
        elif c.actor is not None:
            conversation["actor"] = c.actor.model_dump(by_alias=False)
    try:
        data, actor_changed = await run_in_threadpool(messages_source.update_settings, memory_path,
                                                      suggest_agents=req.suggest_agents, conversation=conversation)
    except messages_source.PayloadError as exc:
        raise HTTPException(422, str(exc))
    if conversation is not None and conversation.get("ticked") is False:
        # Unticking takes the chat's shared photo with it (2026-10-16): nothing of an unticked chat is kept outside
        # the bank either. Every saved sitting stays, as before.
        await run_in_threadpool(messages_photos.forget, memory_path, conversation["id"])
    paths = [f"sources/{messages_source.SETTINGS_FILENAME}"]
    reattributed = 0
    if actor_changed or req.suggest_agents is not None:
        ids = [conversation["id"]] if conversation is not None else list(data["conversations"])
        for cid in ids:
            out = await run_in_threadpool(messages_source.reattribute, memory_path, cid, bank=memory_path.name)
            reattributed += out["updated"] + out["recorded"]
            paths += out["paths"]
    await folder_source.commit_paths_for(memory_path, paths, subject="Messages settings",
                                         trigger="user/companion_app", channel=messages_source.CHANNEL_ID)
    return MessagesSettings(**data, reattributed=reattributed)


@router.post("/sources/messages/conversations", response_model=MessagesConversationsResponse,
             dependencies=_DEMO_GATE)
async def describe_messages_conversations(req: MessagesConversationsRequest, settings: Settings = Depends(get_settings)):
    """The Settings list's backend half: each conversation the app listed (names and counts only), with the person's
    tick and mark and the agent detectors' suggestion. Computes only — stores and logs nothing."""
    out = messages_source.describe(settings.memory_path, [c.model_dump(by_alias=False) for c in req.conversations])
    current = messages_source.load_settings(settings.memory_path)
    return MessagesConversationsResponse(suggest_agents=current["suggest_agents"], conversations=out)


@router.post("/sources/messages/sync", response_model=MessagesSyncResponse, dependencies=_DEMO_GATE)
async def sync_messages(req: MessagesSyncRequest, settings: Settings = Depends(get_settings)):
    """G179: stage rows of one ticked conversation. 409 for a conversation the person has not ticked (the app only
    posts ticked ones, so a 409 means the two disagree); 422 for a payload the backend cannot trust; 413 above
    ``MAX_MESSAGES_PER_REQUEST``. Episodes only — Awake capture, never an entity page. One ``user`` commit per sync
    (trigger ``capture/messages``), scoped to the sittings it wrote — an unchanged pass commits nothing."""
    memory_path = settings.memory_path
    if len(req.messages) > messages_source.MAX_MESSAGES_PER_REQUEST:
        raise HTTPException(413, f"at most {messages_source.MAX_MESSAGES_PER_REQUEST} messages per request")
    try:
        out = await run_in_threadpool(messages_source.ingest, memory_path, req.model_dump(by_alias=False),
                                      bank=memory_path.name)
    except messages_source.NotSelected as exc:
        raise HTTPException(409, str(exc))
    except messages_source.PayloadError as exc:
        raise HTTPException(422, str(exc))
    sync_state.record_sync(memory_path, messages_source.CHANNEL_ID, count=messages_source.live_count(memory_path))
    await folder_source.commit_paths_for(memory_path, out.pop("paths"), subject="Messages sync",
                                         trigger="capture/messages", channel=messages_source.CHANNEL_ID)
    if heard := out.pop("reminder_paths", None):
        # G272 slice d: the reminders writer's own commit, after the conversation's.
        await run_in_threadpool(reminder_heard.commit, memory_path, heard, trigger="capture/messages",
                                session=out.get("conversation"))
    return MessagesSyncResponse(**out, bank=memory_path.name)


@router.put("/sources/messages/photos", response_model=MessagesPhotosResponse, dependencies=_DEMO_GATE)
async def put_messages_photos(req: MessagesPhotosRequest, settings: Settings = Depends(get_settings)):
    """The photos ticked chats share through Messages (2026-10-16): the app reads them (``~/Library/Messages`` is
    its), shrinks them and posts the bytes; this keeps them outside every bank (`messages_photos`) and draws each at the
    page its chat's correspondent record links — the picture rung after the Contacts photo. Writes nothing to the bank
    and commits nothing. 409 for a chat that is not ticked, 422 for anything that is not a small PNG or JPEG."""
    memory_path = settings.memory_path
    try:
        out = await run_in_threadpool(messages_photos.store, memory_path,
                                      [p.model_dump(by_alias=False) for p in req.photos])
    except messages_source.NotSelected as exc:
        raise HTTPException(409, str(exc))
    except messages_photos.PayloadError as exc:
        raise HTTPException(422, str(exc))
    return MessagesPhotosResponse(**out)


@router.get("/sources/messages/waiting", response_model=MessagesWaitingResponse)
async def messages_waiting(settings: Settings = Depends(get_settings)):
    """The message conversations Sleep has not read yet, each with how many messages are waiting — the Sleep page's
    and Home's bubbles. Frontmatter only. Not a Store domain: the app fetches it with the Sleep queue."""
    rows = await run_in_threadpool(messages_source.waiting, settings.memory_path)
    return MessagesWaitingResponse(conversations=rows, messages=sum(r["messages"] for r in rows))

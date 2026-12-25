"""Every non-GET route, classified for a replica (G132 phase 1 B, ruling 51a/e2). Hand-written, never a catch-all.

On a computer that keeps a copy, this computer's backend answers the app. A request that changes something is one of:

* ``forward`` — it changes the memory (or a store the home keeps): sent to the SAME route at the home, keyed once,
  naming the home's bank id; the home's answer comes back as it is. Home unreachable: 503 ``home_away``, nothing
  changed (an interactive write the person retries).
* ``capture`` — something to remember (a note, a file, a reader's posts): forwarded the same way, and when the home is
  unreachable it waits in this computer's outbox and the answer is 202 ``queued`` (capture never blocks on the
  network).
* ``refuse`` — an act that belongs to the home itself or that a copy must never do (bank lifecycle, devices, the
  remote listener, publishing, maintenance runs): 409 ``replica_read_only`` with a sentence.
* ``local`` — it writes only this computer's own state outside every bank (its engine sign-ins, its search model, its
  skills folders, its sealed activity traces, a read computed here): run here. The backstop (``replica_guard``)
  still refuses a bank write from any of them.

``test_replica_routes_inventory.py`` fails on a route missing here, on a stale entry, and on a class that is not one
of the four.
"""
from __future__ import annotations

FORWARD = "forward"
CAPTURE = "capture"
REFUSE = "refuse"
LOCAL = "local"
CLASSES = frozenset({FORWARD, CAPTURE, REFUSE, LOCAL})

ROUTES: dict[str, str] = {
    # --- the agent API, devices, the remote listener, publishing: the home's own -----------------------------------
    "DELETE /agent-api/tokens/{token_id}": REFUSE,
    "POST /agent-api/tokens": REFUSE,
    "DELETE /devices/pairing/{pairing_id}": REFUSE,
    "DELETE /devices/{device_id}": REFUSE,
    "PATCH /devices/{device_id}": REFUSE,   # 2026-12-04: a name and picture live in the home's registry
    "POST /devices": REFUSE,
    "POST /devices/me/key": REFUSE,
    "POST /devices/me/presence-key": REFUSE,   # ruling 111b: the home keeps a phone's Face ID key
    "POST /devices/me/report": REFUSE,
    "POST /devices/{device_id}/update": REFUSE,
    "PUT /devices/{device_id}/read": REFUSE,
    "PUT /devices/{device_id}/keys/{provider}": REFUSE,
    "DELETE /devices/{device_id}/keys/{provider}": REFUSE,
    "PUT /sync/keys-managed": LOCAL,
    "POST /caffeinate/manual": LOCAL,            # G243: the person's keep-awake keeps the machine it was asked on awake
    "DELETE /caffeinate/manual": LOCAL,
    "PUT /caffeinate/manual": LOCAL,
    "PUT /sync/jobs-allowed": LOCAL,             # G252: this computer's own switch, decided only here
    "POST /devices/setup/check": REFUSE,
    "POST /devices/pairing": REFUSE,
    "POST /devices/reach/serve": REFUSE,
    "POST /devices/tailnet/on": LOCAL,        # ruling 51g g2: each computer's own node, its state in $CICADA_HOME/tailnet
    "POST /devices/tailnet/off": LOCAL,
    "POST /devices/tailnet/logout": LOCAL,
    "PUT /devices/tailnet/hostname": LOCAL,
    "POST /pair": REFUSE,
    "POST /door/keys": REFUSE,                # G279: a phone's sealed link is with its home
    "POST /door/hello": REFUSE,
    "POST /door/frames/{session}": REFUSE,
    "DELETE /remote/connectors/{connector_id}": REFUSE,
    "PATCH /remote/connectors/{connector_id}": REFUSE,
    "POST /remote/connectors": REFUSE,
    "POST /remote/connectors/{connector_id}/rotate": REFUSE,
    "POST /remote/oauth/approve": REFUSE,
    "POST /remote/oauth/match": REFUSE,
    "POST /remote/oauth/requests/deny-all": REFUSE,
    "POST /remote/oauth/requests/{ref}/deny": REFUSE,
    "PUT /remote/settings": REFUSE,
    "POST /remote/funnel": REFUSE,
    "POST /v1/{op}": REFUSE,
    "PUT /sync/publish": REFUSE,
    "POST /sync/publish/from-here": REFUSE,
    # G132 phase 2: "make <device> the home", pressed on a copy's Sleep page, is asked of the home; a take-over is this
    # computer's own act; a copy never takes another device's announcement.
    "POST /sync/home/move": FORWARD,
    "POST /sync/home/take-over": LOCAL,
    # G132 bring-in: the home's own act (it mints the other computer a token), so a copy refuses; the source routes
    # are answered by the computer they reach, whatever it is now (a restore reaches it once it follows the home).
    "POST /sync/bring-in/plan": REFUSE,
    "POST /sync/bring-in/{merge_id}/apply": REFUSE,
    "POST /sync/bring-in/{merge_id}/cancel": REFUSE,
    "POST /sync/bring-in/{merge_id}/undo": REFUSE,
    "POST /sync/bring-in/kept/{name}/remove": LOCAL,   # this computer's own kept memory, moved to its trash
    "POST /sync/bring-in/source/seal": LOCAL,
    "POST /sync/bring-in/source/finish": LOCAL,
    "POST /sync/bring-in/source/restore": LOCAL,
    "POST /sync/devices/me": REFUSE,
    "POST /sync/devices/me/keys": REFUSE,
    "POST /sync/devices/me/jobs": REFUSE,                    # G252: the home's job requests, never a copy's
    "POST /sync/devices/me/jobs/{job_id}/result": REFUSE,
    # G132 phase 3b: the relay setting, joining over the relay and the app's LAN finds are this computer's own; a copy
    # never enrols another device nor pairs one (the home does).
    "PUT /sync/relay": LOCAL,
    "POST /sync/relay/join": LOCAL,
    "POST /sync/relay/join/confirm": LOCAL,
    "DELETE /sync/relay/join": LOCAL,
    "POST /sync/discovered": LOCAL,
    # Ruling 51f: the app's word that the network changed is this computer's own (its routes are re-checked).
    "POST /sync/network": LOCAL,
    "POST /sync/enrol": REFUSE,
    "POST /devices/pairing/relay": REFUSE,
    "POST /devices/pairing/relay/{session_id}/confirm": REFUSE,
    "DELETE /devices/pairing/relay/{session_id}": REFUSE,
    # This computer's own copy: set up, stop, copy again — the person's acts here.
    "PUT /sync/replica": LOCAL,
    "DELETE /sync/replica": LOCAL,
    "POST /sync/replica/recopy": LOCAL,
    "POST /sync/replica/restart": LOCAL,
    # --- bank lifecycle: a copy holds one memory and never makes, renames or imports another --------------------------
    "DELETE /banks/{name}": REFUSE,
    "POST /banks": REFUSE,
    "POST /banks/demo": REFUSE,
    "POST /banks/leave-demo": REFUSE,
    "POST /banks/order": REFUSE,
    "POST /banks/{name}/activate": REFUSE,
    "POST /banks/{name}/duplicate": REFUSE,
    "POST /banks/{name}/export": LOCAL,          # reads this computer's copy, as the plain export (a GET) does
    "POST /banks/{name}/export/for-my-mac": LOCAL,
    "POST /banks/{name}/export/for-someone/look": LOCAL,
    "POST /banks/{name}/export/for-someone": LOCAL,
    # A memory from a file (G279) is this computer's own; one that follows a home has the home's.
    "POST /memory-files": REFUSE,
    "POST /memory-files/{file_id}/open": REFUSE,
    "POST /memory-files/{file_id}/use": REFUSE,
    "DELETE /memory-files/{file_id}": REFUSE,
    "POST /banks/{name}/import": REFUSE,
    "POST /banks/{name}/rename": REFUSE,
    # --- maintenance runs belong to the home (they rewrite many pages) ------------------------------------------------
    "POST /maintenance/dedup-sweep": REFUSE,
    "POST /maintenance/enrich-links": REFUSE,
    "POST /maintenance/link-sources": REFUSE,
    "POST /maintenance/verify-sites": REFUSE,
    "POST /maintenance/watched-rows": REFUSE,
    "POST /maintenance/search-index/rebuild": LOCAL,      # the copy's own derived words index
    # --- this computer's engine sign-ins, search model, skills folders and settings outside every bank --------------
    "DELETE /connections/{connection_id}/key": LOCAL,
    "POST /connections/{connection_id}/login": LOCAL,
    "POST /connections/{connection_id}/logout": LOCAL,
    "PUT /connections/{connection_id}/key": LOCAL,
    "PUT /connections/sealed-keys": LOCAL,                # G281: this computer's own keys, sealed for its own chip
    "PUT /connections/{connection_id}/prefs": LOCAL,
    "POST /embeddings/choice": LOCAL,
    "POST /embeddings/install": LOCAL,
    "DELETE /skills/drafts/{name}": LOCAL,
    "DELETE /skills/{name}": LOCAL,
    "POST /skills/{name}/archive": LOCAL,
    "POST /skills/archived/restore": LOCAL,
    "POST /skills/check": LOCAL,
    "POST /skills/drafts/{name}/publish": LOCAL,
    "POST /skills/install": LOCAL,
    "POST /skills/onboarding": LOCAL,
    "POST /skills/preview": LOCAL,
    "POST /skills/requests/{request_id}/dismiss": LOCAL,
    "POST /skills/update-all": LOCAL,
    "POST /skills/{name}/refresh": LOCAL,
    "POST /skills/{name}/update": LOCAL,
    "PUT /skills/kinds": LOCAL,
    "PUT /skills/{name}/agents/{agent}": LOCAL,
    "PUT /settings/editors": LOCAL,
    "PUT /settings/outbound": LOCAL,     # what THIS computer asks for on its own
    "PUT /agents/browser": LOCAL,
    "PUT /agents/harness": LOCAL,  # G92: this computer's own choices and its agents' skill folders, outside every bank
    "PUT /sources/chat-window": LOCAL,   # ruling 96: this Mac's own switch for reading a chat app's window, no bank   # ROR-162: this computer's own agent browser switch, outside every bank
    "POST /agent-requests": LOCAL,                        # per device, labelled with the device (coordinator call 6)
    # --- reads computed here (an answer, a preview, a search) — they write nothing -------------------------------------
    "POST /ask": LOCAL,
    # Ruling 117: a paired phone's question and its search are answered here. Never forwarded: the forwarding keeps the
    # request, and a question is kept nowhere on disk.
    "POST /capture/ask": LOCAL,
    "POST /capture/find": LOCAL,
    "POST /capture/pages/check": LOCAL,
    "POST /intake/sniff": LOCAL,
    "POST /design/search": LOCAL,
    "POST /inbox/catchup/turn": LOCAL,
    "POST /sources/linkedin-connections/preview": LOCAL,
    "POST /sources/messages/conversations": LOCAL,
    "POST /sources/whatsapp/conversations": LOCAL,
    "POST /sources/saved-why/suggest": LOCAL,
    "POST /sources/sync-bookmarks/fresh": LOCAL,
    "POST /sources/traces/search": LOCAL,
    "POST /conversations/{conversation_id}/resume": LOCAL,
    "POST /entities/{entity_id}/read": LOCAL,             # this viewer's "read" mark, outside every bank
    "POST /entities/{entity_id}/repos/observed": LOCAL,   # this computer's own repositories, a cache outside banks
    "PUT /sources/messages/photos": LOCAL,                # ticked chats' photos read here, kept outside every bank
    "PUT /sources/catch-up": LOCAL,                       # G229: this computer's readers' catch-up, in memory here
    "POST /capture/hook-context": LOCAL,                  # this computer's continuity index ($CICADA_HOME)
    "POST /capture/hook-embed": LOCAL,                    # this computer's recall process asks its own backend
    # --- the sealed activity traces live on the computer that captured them (ruling 38) -------------------------------
    "POST /sources/traces/delete": LOCAL,
    "POST /sources/traces/forget": LOCAL,
    "POST /sources/traces/frames": LOCAL,
    "POST /sources/traces/off": LOCAL,
    "POST /sources/traces/on": LOCAL,
    "POST /sources/traces/pause": LOCAL,
    "POST /sources/traces/wipe": LOCAL,
    "PUT /sources/traces/settings": LOCAL,
    # --- capture: queued here while the home is away --------------------------------------------------------------------
    "POST /capture/agent-memory": CAPTURE,
    "POST /capture/file": CAPTURE,
    "POST /capture/source-edit": CAPTURE,                # G244: an agent's edit of a source file, recorded by hash
    "POST /capture/isbn": CAPTURE,                       # G233: a scanned book waits in the outbox like a note
    "POST /sources/apple-books/sync": CAPTURE,           # G39: the app's Apple Books read, a reader's posts
    "PUT /sources/apple-books/settings": FORWARD,
    "POST /sources/apple-books/covers": CAPTURE,         # ruling 61: a reader's post, kept outside every bank
    "POST /entities/{entity_id}/book-status/undo": FORWARD,
    "POST /entities/{entity_id}/book/not-this-book": FORWARD,   # ruling 71: the person's own act, on the home
    "POST /sources/goodreads/preview": LOCAL,            # reads the file here, writes nothing
    "POST /sources/goodreads/import": FORWARD,
    "POST /sources/goodreads/waiting/choose": FORWARD,          # ruling 72: the pick list's answer, on the home
    "POST /capture/local-source/wispr-flow": CAPTURE,
    "POST /capture/note": CAPTURE,
    "POST /capture/offered": CAPTURE,                   # G132 phase 2: an old home's set-aside episode, offered back
    "POST /capture/session": CAPTURE,
    "POST /capture/telegram": CAPTURE,
    "POST /capture/turn": CAPTURE,
    "POST /capture/transcript": REFUSE,   # names a file on this computer; the hooks send the session itself instead
    #                                       (a hook that still posts the path is answered first by replica_gateway, B3)
    "POST /sources/save": CAPTURE,
    "POST /sources/upload": CAPTURE,
    "POST /sources/apple-mail/screen": LOCAL,    # G155: computes which messages are worth reading; stores nothing
    "POST /sources/apple-mail/sync": CAPTURE,
    "POST /sources/calendar-local/sync": CAPTURE,
    "POST /sources/contacts-local/sync": CAPTURE,
    "POST /sources/folders/{folder_id}/sync": CAPTURE,
    "POST /sources/messages/sync": CAPTURE,
    "POST /sources/reminders-local/sync": CAPTURE,
    "POST /sources/sync-bookmarks": CAPTURE,
    "POST /sources/sync-notes": CAPTURE,
    "POST /sources/sync-safari-tabs": CAPTURE,
    "POST /sources/tab-groups/sync": CAPTURE,
    "POST /sources/traces/sync": CAPTURE,
    "POST /sources/watch-history/sync": CAPTURE,
    "POST /sources/spotify/listening/sync": CAPTURE,   # G32: Spotify's Mac app's plays as listening days
    "POST /sources/whatsapp/sync": CAPTURE,
    "POST /files/media": CAPTURE,
    "POST /files/voice-memos": CAPTURE,
    "POST /files/{file_id}/frames": CAPTURE,
    # --- everything else changes the memory or a store the home keeps: forwarded ----------------------------------------
    "POST /files/{file_id}/read": FORWARD,
    "POST /design/{ref_id}/read": FORWARD,
    "DELETE /design/{ref_id}": FORWARD,
    "DELETE /entities/{entity_id}/coordinates": FORWARD,
    "DELETE /entities/{entity_id}/picture": FORWARD,
    "DELETE /entities/{entity_id}/sources/{index}": FORWARD,
    "DELETE /files/{file_id}": FORWARD,
    "DELETE /reading/asks/{url_hash}": FORWARD,
    "DELETE /sources/calendars": FORWARD,
    "DELETE /sources/save-folder-reason": FORWARD,
    "DELETE /sources/connectors/{connector_id}/credentials": REFUSE,   # the home's sign-ins
    "POST /sources/github/repos/project": FORWARD,        # G230: the person's link of a repository to a project
    "POST /sources/github/connect": REFUSE,               # G230: the home's sign-ins (a device code is the home's)
    "POST /sources/github/connect/poll": REFUSE,          # G230: the home's sign-ins
    "POST /sources/github/connect/installation": REFUSE,  # G230: the home's sign-ins
    "DELETE /sources/github/connect": REFUSE,             # G230: the home's sign-ins
    "DELETE /sources/github/clones": LOCAL,               # G252: this computer's own clone folder, outside every bank
    "DELETE /sources/contacts-local/waiting": FORWARD,
    # Ruling 55: the vault is the home's, on the home's Mac. Never FORWARD: its body would be journalled.
    "POST /people/numbers/reveal": REFUSE,
    "PUT /people/numbers/switch": REFUSE,
    "POST /people/numbers/new-vault": REFUSE,
    # G154: the Contacts page's faces are this computer's own, kept where the reader is, never sent to the home.
    "PUT /sources/contacts-local/book": LOCAL,
    "DELETE /sources/contacts-local/book": LOCAL,
    "DELETE /sources/feeds": FORWARD,
    "DELETE /sources/folders/{folder_id}": FORWARD,
    "DELETE /sources/linkedin-connections": FORWARD,
    "DELETE /sources/follows/{site}": FORWARD,
    "DELETE /videos/queue/{key}": FORWARD,
    "PATCH /backlog/{project_id}/{item_id}": FORWARD,
    "PATCH /design/{ref_id}": FORWARD,
    "PATCH /entities/{entity_id}/repos": FORWARD,
    "PATCH /projects/{project_id}": FORWARD,
    "PATCH /projects/{project_id}/milestones/{slug}": FORWARD,
    "POST /agent-methods/skills/{skill}/page": FORWARD,
    "POST /skills/pages": FORWARD,
    "POST /backlog/{project_id}/{item_id}/notes": FORWARD,
    # G272: the person's taps on a reminder, written at the home like a backlog note.
    "POST /reminders/{item_id}/done": FORWARD,
    "POST /reminders/{item_id}/drop": FORWARD,
    "POST /reminders/{item_id}/later": FORWARD,
    "POST /reminders/later/{save_id}/{action}": FORWARD,   # slice c: a tap on a save the weekly pick offered
    "POST /clarifications/{clarification_id}": FORWARD,
    "POST /conversations/upload": FORWARD,
    "POST /design": FORWARD,
    "POST /entities/{entity_id}/edits": FORWARD,
    "POST /entities/{entity_id}/arrival-join/undo": FORWARD,
    "POST /entities/{entity_id}/history/{commit_hash}/undo": FORWARD,
    "POST /entities/{entity_id}/merge": FORWARD,
    "POST /entities/{entity_id}/picture": FORWARD,
    "POST /entities/{entity_id}/picture/initials": FORWARD,
    "POST /entities/{entity_id}/picture/pdf": FORWARD,
    "POST /entities/{entity_id}/sources": FORWARD,
    "POST /entities/{entity_id}/sources/change": FORWARD,
    "POST /entities/{entity_id}/sources/refresh": FORWARD,
    "POST /entities/{entity_id}/split": FORWARD,
    "POST /entities/{entity_id}/web-context": FORWARD,
    "POST /explore/batches": FORWARD,
    "POST /explore/look": FORWARD,
    "POST /explore/queue/{key}/retry": FORWARD,
    "POST /explore/stop": FORWARD,
    "POST /export-requests/{vendor}": FORWARD,
    "DELETE /export-requests/{vendor}": FORWARD,
    "POST /inbox/catchup/record": FORWARD,
    "POST /inbox/settled/{item_id}/undo": FORWARD,
    "POST /inbox/silence": FORWARD,   # the machine that runs Sleep holds the switch
    "POST /inbox/{item_id}/opened": FORWARD,   # kept where Sleep runs
    "POST /inbox/tidy": FORWARD,
    "POST /inbox/tidy/apply": FORWARD,
    "POST /inbox/web-check": FORWARD,
    "POST /inbox/{item_id}/resolve": FORWARD,
    "POST /sensitive/remove": FORWARD,
    "POST /agent-label-pages/archive": FORWARD,   # G264: the one-time sweep, the home writes
    "POST /intake/import": FORWARD,
    "POST /memory-import": FORWARD,                     # G254: another AI app's memory, one episode at the home
    "DELETE /memory-import/{episode_id}": FORWARD,
    "POST /memory-import/preview": LOCAL,               # G254: a read computed here, writes nothing
    "POST /nudges/{nudge_id}/resolve": FORWARD,
    "POST /projects": FORWARD,
    "POST /projects/{project_id}/accept": FORWARD,
    "POST /projects/{project_id}/backlog": FORWARD,
    "POST /projects/{project_id}/backlog/import": FORWARD,
    "PUT /projects/{project_id}/calendars": FORWARD,
    "POST /projects/{project_id}/conversations": FORWARD,
    "POST /projects/{project_id}/dismiss": FORWARD,
    "POST /projects/{project_id}/happenings": FORWARD,
    "POST /projects/{project_id}/influences": FORWARD,
    "POST /projects/{project_id}/influences/withdraw": FORWARD,
    "POST /projects/{project_id}/milestones": FORWARD,
    "POST /projects/{project_id}/pages": FORWARD,
    "POST /projects/{project_id}/threads/{claim_id}": FORWARD,
    "POST /projects/{project_id}/withdraw": FORWARD,
    "POST /reading/asks": FORWARD,
    "PUT /reading/settings": FORWARD,
    # Sleep runs only on the home (ruling 4 untouched): "Sleep now" and its controls are the home's.
    "POST /sleep/cancel": FORWARD,
    "POST /sleep/engine/models/refresh": FORWARD,
    "POST /sleep/parked/retry": FORWARD,
    "POST /sleep/run/end": FORWARD,
    "POST /sleep/trigger": FORWARD,
    "POST /sleep/update/ask": LOCAL,          # this computer's own updater, about the Sleep this computer runs (none on a copy)
    "POST /sleep/update/done": LOCAL,
    "PUT /sleep/engine": FORWARD,
    "PUT /sleep/run-options": FORWARD,
    "PUT /sleep/schedule": FORWARD,
    "POST /sources/bookmarks/remove": FORWARD,
    "POST /sources/saves/remove": FORWARD,
    "POST /sources/saves/restore": FORWARD,
    "POST /sources/calendars": FORWARD,
    "POST /sources/connectors/{connector_id}/authorize": REFUSE,   # the home's sign-ins
    "POST /sources/connectors/{connector_id}/finish": REFUSE,   # ruling 104: a phone's end of the home's sign-in
    "POST /sources/connectors/{connector_id}/client": REFUSE,   # the Google client file: the home's sign-in
    "POST /sources/connectors/{connector_id}/sync": FORWARD,
    "POST /sources/streams/check": FORWARD,                  # G245: stamps the home's lists and runs its sign-ins' syncs
    "POST /sources/feeds": FORWARD,
    "POST /sources/folders": FORWARD,
    "POST /sources/linkedin-connections/import": FORWARD,
    "POST /sources/poll-calendars": FORWARD,
    "POST /sources/poll-feeds": FORWARD,
    "POST /sources/rss": FORWARD,
    "POST /sources/saved-why": FORWARD,
    "POST /saved/find": FORWARD,   # G260 S8: a read, but the picture index is the home's (derived, never copied)
    "POST /sources/saved/tiles": FORWARD,   # G260 S1: the home keeps the previews
    "PUT /memory/rules/{rule_id}": FORWARD,      # G274: the list is kept by the home, the person's block in its bank
    "DELETE /memory/rules/{rule_id}": FORWARD,   # G274
    "POST /saved/groups": FORWARD,   # G260 S5: his groups are files in the home's bank
    "PATCH /saved/groups/{group_id}": FORWARD,   # G260 S5: his groups are files in the home's bank
    "POST /saved/groups/{group_id}/merge": FORWARD,   # G260 S5: his groups are files in the home's bank
    "POST /saved/groups/{group_id}/split": FORWARD,   # G260 S5: his groups are files in the home's bank
    "DELETE /saved/groups/{group_id}": FORWARD,   # G260 S5: his groups are files in the home's bank
    "PUT /saved/groups/placements": FORWARD,   # G260 S5: his groups are files in the home's bank
    "POST /saved/groups/undo-sort": FORWARD,   # G260 S7: Sleep's sorting is placements in the home's bank
    "POST /saved/groups/undo": FORWARD,   # G260 S5: his groups are files in the home's bank
    "POST /saved/groups/suggestion/accept": FORWARD,    # G260 S6: his groups are files in the home's bank
    "POST /saved/groups/suggestion/ask": FORWARD,       # G260 S6: the home's Sleep makes the suggestion
    "POST /saved/groups/suggestion/dismiss": FORWARD,   # G260 S6: the suggestion is kept on the home
    "POST /sources/site-save": FORWARD,
    "POST /sources/site-unsave": FORWARD,
    "POST /sources/site-change": FORWARD,             # G221: a save or an unsave, decided on the home's bank
    "POST /sources/site-words": FORWARD,              # G221 (77e): named by its words, on the home's bank and held there
    "POST /sources/keep-as-page": FORWARD,            # G246: a saved post kept as a page (or back to a row), on the home's bank
    "POST /sources/save-folder-reason": FORWARD,      # G221: a folder's reason, on the home's bank
    "POST /sources/telegram/code": REFUSE,          # Telegram's session lives on the home (ruling 47a)
    "POST /sources/telegram/connect": REFUSE,
    "POST /sources/telegram/disconnect": REFUSE,
    "POST /sources/telegram/password": REFUSE,
    "POST /sources/telegram/qr": REFUSE,
    "POST /sources/traces/remove-from-memory": FORWARD,
    "POST /sources/traces/remove-from-memory/undo": FORWARD,
    "POST /tools/call": LOCAL,                       # the tool door itself sends writes to the home (cli_map)
    "POST /videos/queue/{key}/retry": FORWARD,
    "POST /videos/run/handoff": FORWARD,
    "PUT /agent-methods": FORWARD,
    "PUT /capture/agent-memory/settings": FORWARD,
    "PUT /capture/local-source/wispr-flow/settings": FORWARD,
    "PUT /design/{ref_id}/entity": FORWARD,
    "PUT /entities/{entity_id}/coordinates": FORWARD,
    "PUT /entities/{entity_id}/decay": FORWARD,
    "POST /entities/{entity_id}/claims/{claim_id}/keep": FORWARD,   # ruling 94: the person's keep, on the home
    "POST /entities/{entity_id}/restore-correction": FORWARD,   # G104 slice 3: the home's page put back
    "PUT /memory/decay-tuning": FORWARD,
    "PUT /settings/owner": FORWARD,
    # Ruling 84: the folders the agent may read are folders of the home's own disk, and the agent runs there: a copy never picks them.
    "PUT /settings/agent-folders": REFUSE,
    "POST /settings/agent-folders": REFUSE,
    "POST /settings/agent-folders/remove": REFUSE,
    # G283: what this computer's own calls were; a copy that makes some keeps and deletes its own.
    "PUT /settings/training-record": LOCAL,
    "DELETE /settings/training-record": LOCAL,
    # G258, Settings → Storage: this computer's own disk, measured and cleared here (caches and derived indexes only).
    "POST /storage/refresh": LOCAL,
    "POST /storage/clear": LOCAL,
    "PUT /storage/app": LOCAL,
    "PUT /sources/connectors/{connector_id}/credentials": REFUSE,   # never sent across: the home's sign-ins
    "PUT /sources/connectors/{connector_id}/scope": REFUSE,   # what a sign-in may read: the home's, like the sign-in
    "PUT /sources/google-books": REFUSE,      # 2026-11-08: the person's own Google Books key is a secret on the home (lookups run there); never sent across
    "DELETE /sources/google-books": REFUSE,   # the same key, forgotten on the home
    "PUT /sources/folders/{folder_id}": FORWARD,
    "PUT /sources/messages/settings": FORWARD,
    "PUT /sources/saved-why": FORWARD,
    "PUT /sources/save-folder-reason": FORWARD,
    "PUT /sources/telegram/settings": FORWARD,
    "PUT /sources/whatsapp/settings": FORWARD,
    # G251: the chats Cicada follows — the home holds the ticks and the follow state, like the ticks above.
    # G253: an agent's decision asked or closed changes the memory's inbox: the home's.
    "POST /decisions": FORWARD,
    "POST /decisions/{item_id}/close": FORWARD,
    # G253: the person's marks on a chat live in the memory.
    "POST /chats/{chat_id}": FORWARD,
    "DELETE /chats/{chat_id}": FORWARD,                  # ruling 97: the person's Delete, a bank write the home makes
    "DELETE /sleep/episodes/{episode_id}": FORWARD,
    # Ruling 98: Recently Deleted lives on the home (its entries and tombstones outside the bank, its commits in it).
    # G282: the backup. The computer chosen and the backup computer's own reports are the home's; Back up now and
    # restore run here (on a backup computer they act on its own store, outside every bank).
    "PUT /backup/place": REFUSE,
    "POST /backup/now": LOCAL,
    "POST /backup/restore": LOCAL,
    "DELETE /backup/restore/{rid}": LOCAL,
    "POST /backup/device/report": REFUSE,
    "PUT /backup/device/restore/{rid}/part/{n}": REFUSE,
    "POST /backup/device/restore/{rid}/done": REFUSE,
    "POST /backup/device/restore/{rid}/failed": REFUSE,
    "POST /recently-deleted": FORWARD,
    "POST /recently-deleted/preview": FORWARD,
    "POST /recently-deleted/{entry_id}/restore": FORWARD,
    "POST /recently-deleted/{entry_id}/confirm": FORWARD,
    "POST /recently-deleted/{entry_id}/dismiss": FORWARD,
    "POST /recently-deleted/{entry_id}/delete-now": FORWARD,
    "POST /recently-deleted/empty": FORWARD,
    "DELETE /capture/mine/{episode_id}": FORWARD,
    "POST /sources/chat-follow/{key}/chat": FORWARD,
    "POST /sources/chat-follow/{key}/unmatched": FORWARD,
    "POST /sources/chat-follow/{key}/stop": FORWARD,
    "POST /sources/chat-follow/{key}/earlier": FORWARD,
    "POST /sources/chat-follow/{key}/extend": FORWARD,
    "POST /sources/chat-follow/{key}/live": FORWARD,
    "PUT /sources/chat-follow/allow-all": FORWARD,
    "PUT /videos/queue/{key}": FORWARD,
}

#: GETs a replica answers from the home (Sleep's own status — §3a: the home's run, not this copy's idle one).
#: Caffeinate's status is not one: a copy answers it itself, "set on the main machine" (``keep_awake.snapshot``).
GET_FROM_HOME = frozenset({"GET /sleep/status", "GET /recently-deleted", "GET /memory/rules"})


def classify(method: str, path_template: str) -> str | None:
    return ROUTES.get(f"{method.upper()} {path_template}")

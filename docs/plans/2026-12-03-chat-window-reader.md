# Plan: capture AI chats from the app window (G255, ruling 96)

Owner 2026-12-03, through the coordinator: build the Claude app reader as proposed; the person's bubble is their own
words (`capture: window`), Claude's rows are the assistant's; synthetic fixtures must cover code blocks, edits,
regenerations and long folded bubbles before merge; the Sources row copy stays minimal and repeats no icon. One PR per
step to `dev`.

## Global constraints

- Only the Claude app (`com.anthropic.claudefordesktop`) in this track; the ChatGPT app and the websites follow on the same
  reader. Never another app, site or window; never a private window. One allowlist, held by a lint test.
- Read-only: no click, key, value set or send in the chat app. `AXManualAccessibility` is the one attribute set, as the
  G221 readers already do.
- The Mac app reads; the backend never opens an Accessibility tree or a path. Words reach the bank only through
  `turn_capture.capture_turns` (`POST /capture/turn`).
- No conversation text in logs, telemetry, fixtures, commits or PR bodies. The app's ledger keeps hashes only.
- Fixtures are hand-written synthetic trees, never recorded from a real chat.

## Rulings (this plan's)

1. **Turn ids chain the person's turns.** `w` + the first 24 hex of SHA-256 over (conversation id, the previous
   user turn's id, the user turn's text). The reply is posted with its prompt's id, so `_merge` puts it after its prompt
   and a regenerated reply replaces the earlier one. A repeated prompt ("continue") gets a new id from its place in the chain.
2. **History is not live.** The first time a conversation is seen, its visible turns are recorded in the ledger as
   seen and not posted, unless it was just started: the same window showed no conversation (a new chat) a moment
   before, or it holds one person turn whose reply is still coming. Older turns are the one-time export's (ruling 58).
3. **Only the tail grows.** A person turn is posted only when the turn before it in the window is the ledger's last
   person turn (or the conversation is new). A turn scrolled into view above what is known is history and is not posted.
   An edited earlier prompt starts a new branch from its predecessor and is posted after what the episode holds.
4. **A reply is posted once finished:** its action bar (an `AXToolbar` in the reply's rows) is present, or a later person
   turn exists, or its text has not changed for 8 s. A reply that changes after it was posted (regenerated) is posted again
   under the same id and replaces it.
5. **Text by structure, never by words.** User turn: the text group inside the bubble. Reply: paragraphs, headings and
   list items in reading order, list markers kept, code (`AXCodeStyleGroup`, or a block whose text holds line breaks)
   fenced so `clean_turn` strips it as it does for transcripts. Skipped: `sr-only` nodes, toolbars, buttons, status rows.
6. **Reading cost.** An `AXObserver` on the app (created, destroyed, title changed, layout) triggers a read debounced
   1 s; while a Claude window is visible a slow poll runs every 5 s when it is frontmost and every 20 s when it is not;
   nothing runs while it is minimised or hidden or the app is not running. A read walks at most 5,000 nodes.
7. **One conversation, one door.** While the reader is on, the local relay (ruling 57) is not offered to the Claude app,
   so a conversation is never kept twice.
8. **Export upgrade.** A window episode records `window: {app: claude, first: <match key of its first person turn>}`.
   An imported Claude export conversation holding that turn upgrades the episode in place: the export's body, then the
   window's turns the export does not hold, kept as the person's and the assistant's; later window turns append the same
   way (the ruling-58 tail, without the relayed marker).

## Steps (one PR each)

1. **Ruling** (this PR): ruling 96 in `TODO.md`, G255, the rail line in `CLAUDE.md`, `app.md` and
   `capture-and-sleep.md`, this plan.
2. **Backend door**: harness `claude-desktop` (the relay's, ruling 57) in `turn_capture.HARNESSES` and every harness table that must know it (titles,
   authorship, catalog); `capture: window` and `window.first` on the episode; the window reader's switch stored by the
   backend (`/capture/window-reader` GET/PUT) and read by `relay_capture.local_relay_allowed`; the export upgrade
   (ruling 8). Tests in `api/tests/test_window_capture.py`.
3. **Reader in the Mac app** (`Sources/CicadaApp/ChatWindow/`): `ChatWindowApps` (the allowlist), `ChatTreeSnapshot`
   (live tree to a plain value, bounded), `ChatTranscriptParser` (pure), `ChatCaptureLedger` (rulings 1 to 4, hashes only,
   persisted under Application Support), `ChatWindowWatcher` (rulings 6 and 7, posting through `APIClient`). Fixtures in
   `Tests/CicadaAppTests/Fixtures/ChatWindow/*.json`: a plain chat, a reply with a code block, an edited prompt, a
   regenerated reply, a long folded bubble, a streaming reply, a windowed thread, status rows. A lint test keeps bundle
   ids and hosts to the allowlist.
4. **Sources row**: *Claude app* under Conversations, one Connect (asks for Accessibility when missing, then starts the
   reader), its own off switch; captured chats in Chats with delete. Screenshots from a verify-cicada copy.

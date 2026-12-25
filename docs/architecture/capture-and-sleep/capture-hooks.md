<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Capture: the hooks and what they keep

### Awake — capture
Continuous episode capture. Raw timestamped chunks go to the `episodes/` inbox. **No LLM
processing at capture time** — just file I/O.

Sources are many and the pipeline is **source-agnostic**: MCP-native clients, hook-driven session
capture, chat exports, browsers (bookmarks and Safari tabs), Telegram, direct saved-content
connectors (Pinterest/Reddit/X), the platforms' own data exports, RSS, calendars, files. The per-channel detail lives in
`api/services/` and in the backlog rows that introduced each one — read the code, not a list here.
Seven rails hold across all of them:

- **The app reads `~/Library`, the backend parses bytes.** The launchd backend has no Full Disk
  Access and must never open those paths itself. An unreadable file shows the exact fix in the app.
  **So the app has a sync to do when it opens after being closed (G229, 2026-11-03):** a harness's own hook kept
  capturing meanwhile, the app's readers did not. The app says what its readers are doing (`PUT /sources/catch-up`,
  `reader_catch_up`, in memory) and every client reads it on `GET /devices/status` as each machine's `catchUp`, with
  what came in while the app was closed and since it opened counted from the bank (`api.md`, `app.md`). It writes
  nothing into a bank and reads no path.
  Apple Notes is the same: the app runs the AppleScript as its own child `osascript`
  (`AppleNotesReader`, `NSAppleEventsUsageDescription`) and posts the dump to `POST /sources/sync-notes`,
  which 422s without one — run from the launchd backend, macOS asked whether "python3.12" may control Notes.
  **Notes keeps up and is dated when written (2026-10-23).** `AppleNotesWatcher` reads after the person's own first
  read (Connect, Refresh, onboarding's tick), then on launch, after a bank switch and every two hours — only while
  Notes is already open, since `tell application "Notes"` would launch it; Disconnect stops it, deleting nothing.
  **Also when Notes is opened or comes to the front (G245, track C1):** `NSWorkspace`'s launch and activation notices
  (a notice, never a poll), after a 3 s settle and no sooner than 15 minutes after the last read of any kind, so
  switching to Notes over and over reads once; the same read, so a locked note's body is still never asked for. Each
  record adds the modification date as AppleScript's locale-free `«class isot»` and the Mac's UTC offset, so
  `notes_sync` dates the episode when the note was last written (read on time); the human `modified` string stays the
  dedup key, and a 6-field record from an older app still parses and is dated now.
  **An edited note is a revision of its one episode (G104, 2026-11-23).** `notes_sync` stages through `episode_staging`
  like every other source-keyed writer: `source_id` `apple-notes:<note id>` (or the hash of name and creation date), so
  an edit finds its episode and **edits it in place** — same id, same file, `processed: false`, a `revised` record — and
  Sleep reads only the changed lines (`episode_revision`); the note is one conversation for the 2+ rule, in
  `source_episodes` and in the References. Before, every edit minted a new episode and each re-read restated the whole
  note (measured on a real bank: 227 Notes episodes for 201 notes, six notes holding 32 of them). **The body is the
  title, the `**Folder:**` line and the text — never the modification date**, which changed on every edit and would have
  been the "changed text" of every revision; it is the episode's `timestamp` (moved to the edit's date when the words
  moved, `redate`, the id keeping its day, ruling 34) and `source_updated_at`. The index still decides what is staged:
  a note whose `modified` is unchanged is never staged, so it is never written; one whose `modified` moved with the same
  words (a touch) updates the index only and is not re-queued (the stager's hash match). **Upgrading** costs unchanged
  notes nothing. The first edit of a note whose latest episode an earlier version wrote (it carries `note_id`, no
  `source_id`; the index points at it) adopts it (`episode_staging.adopt_source`, one frontmatter key) and edits it in
  place: its old `content_hash` hashed the key and the date, not the words, so it reads as changed once, and the version
  Sleep read (git) still holds the old `**Modified:**` line, which is Cicada's own and nobody's edit (below): nothing is read or
  withdrawn for it. Older episodes of the same note stay as they are (not repaired). A retired locked stub drops `source_id` with the
  rest of what named it, so a note unlocked later is new. A note deleted from Notes is not noticed (no tombstone), as before.
  **Cicada's own wrapper is never the source's edit (G104, 2026-12-22, every synced source).** A synced record is a title,
  `**Field:**` lines, `## Section` headings and the text. When Cicada stops writing one of those lines, moves it or gives it
  another label, the revision ignores the loss (`record_wrapper`): no engine call, nothing withdrawn, and a quote that ran
  across the line becomes the exact pieces still there. A field the source cleared or changed is still its edit. A line
  Cicada stops writing goes in `record_wrapper.RETIRED`; `test_record_wrapper.py` pins what each writer writes and fails
  until it does. Before, dropping the `**Modified:**` line withdrew facts from notes nobody had touched.
  **Locked notes (G234, 2026-11-04).** Every property the script reads is asked through `whose password protected is
  false`, evaluated inside Notes, so no event names a locked note's body (the view-time `body` of the note on screen too,
  ROR-15, held in memory and never posted, `app.md`); a locked note gives its id and its name, its
  own event and `try`, and neither enters the dump: the ids go in `lockedNoteIds`, the names only as hashes in
  `lockedNoteKeys` (`AppleNotesReader.split`; an older backend ignores the key and never sees those notes).
  The bulk lists are separate events, so the ids are read again last and a folder that changed in between waits for the
  next read; every folder refused is a failed read (`statsMark`). `notes_sync` drops a record flagged locked whatever it
  carries, never stages a record with no text (from an older app, which sends no ids, that shape is taken as locked),
  never stores the ids or the hashes, and keeps only a count (`sync_state.json`, `notes.locked`). `retire_locked` retires
  every episode of those notes by their own `note_id`, plus any Notes episode with no text, and drops them from
  `notes_index.json`. **A retired episode is an empty record by construction:** the file stays so its id is never reused,
  with `locked_note: true`, `source_deleted_at`, the title "Locked note" and no folder, tags, note id or body
  (`history_index.kind` `locked`). Text from before the lock moves whole, with its frontmatter, to
  `sources/locked_notes/<id>.locked` (`kept_path`), committed with it, because destroying it is the person's call. No
  reader carries a check, and none can forget one: `evidence.source_document` reads no document, every other reader of
  `episodes/` finds nothing, no walk of a bank's text a reader uses takes the suffix, and a test fails if any other
  module names the folder. Only Remove's walk takes it (`sensitive_purge.bank_files`, by suffix), below. The retirement clears the words index and drops the vectors at once
  (`_forget_derived`; `_without_locked_notes` holds if that fails). An episode #608 only stamped is finished by the next
  sync or Sleep. Sleep runs the same retirement first in `_index_without_model_safely`, whatever the tree's state, before
  ids freeze; a failed commit keeps the retirement. A note unlocked later is simply new. An older app's body read from a
  locked note open at that moment cannot be told apart.
  **Measured on real Notes (2026-11-04, one throwaway note, by id):** unlocked, `password protected` is false and
  `plaintext` the full text, title first; locked and open in the session, `password protected` stays **true**, `plaintext`
  asked directly returns the **full text**, and the reader's filter returns only the id; locked and closed, `plaintext` is
  empty. So the filter is the guard, and any read of `plaintext` without it would leak an open note. **Locking gives a note
  a new id** while its name survives, so an episode kept under the old id is found by a hash of the name (`locked_key`,
  made in the app, compared, never stored) and every episode of that old id goes with it. A note this same read saw
  unlocked never matches, whatever its title, and name keys go only with a complete read (`AppleNotesReader.split`:
  no folder failed or waited, nor a note dropped), since a partial read's "saw it" protects nothing. A locked note then
  retires on the next complete read; **a folder that fails on every read stops retirement by name altogether**, and its
  cost is that an older episode stays live, said nowhere but here. Name and not name-plus-date: a note edited before its lock (the usual way
  a secret gets in) no longer has the date Cicada kept, and that date is a string in the locale and time zone of the old
  read.
  **A pinned note (ROR-15 part 2, owner 2026-11-05: "having a note pinned is important, normally has a reason and can have
  some influence for consolidation").** Notes' scripting dictionary has no pin, so the app reads it from Notes' own store
  (`AppleNotesPins`): a copy of `NoteStore.sqlite` with its `-wal`, one query for `Z_PK` alone where `ZISPINNED = 1 AND
  ZISPASSWORDPROTECTED = 0` — never `ZICNOTEDATA`, a title, a snippet or a word, and a locked note's pin is never read
  (G234). A note's id is the Core Data URI `x-coredata://<store>/ICNote/p<Z_PK>` (Apple's `NSManagedObjectID`
  format); an id that does not map is simply not pinned, and only ids already in the unlocked dump leave the app, as
  `pinnedNoteIds` beside the dump. It runs only if Full Disk Access is already held (an `open(2)` probe, no prompt, no setup
  step, no copy asking for it), under a 10 s bound, off the main actor; without it, or on any failure, the key is absent
  and the backend leaves every pin as it was (`None` is "could not tell", `[]` is "none pinned"). `notes_sync` keeps the
  pin as a frontmatter `pinned: true` on the note's latest episode and in its index entry, written through
  `episode_staging.set_pinned` under the episode lock: **it is not in `content_hash`, never sets `processed` or `revised`,
  and changes no body**, so a pin moving re-queues nothing and a pin that changes on a note Sleep already read does nothing
  to memory (`test_notes_pinned.py`). It is not routed through the stager's body path because a pin is no edit. Stage 1 gets one line in that note's source note
  (`entity_extractor.pinned_note`: the person pinned this note in their Notes app) and the model judges what it means —
  no score, no rule; a pin alone makes no page and no claim, and the note is read under its normal rules. The row carries
  `pinned` (`SHAPE` `g161-21`) and lists first. Checklist ticks are out of scope: they would mean reading `ZICNOTEDATA`.
  **What a false match costs.** An episode of a note missing from a complete read (gone from Notes, or not there yet)
  is retired if its title equals a locked note's. A note gone from Notes never comes back: its episode stays an empty
  record and no route restores it; its words stay in the kept file and in git. A note that does return comes back as a
  new episode, whose words then count as a second conversation for the 2+ rule, and the old `.locked` file stays. It is
  left rather than removed on return because the empty record holds no note id to tie them, and destroying it is the
  person's call.
  **What retirement does not reach.** What Sleep already derived from the note before the lock (a claim's text, a page's
  prose, a question, a held mention) is the bank's own words, read like any other; only the person's decision or a
  Remove (`sensitive_purge`) changes it. Earlier versions stay in git history, which no route reads for an episode
  (`get_entity_commit_diff` is scoped to a page). The app's on-disk Store replaces a row on its next fetch.
  **Remove keeps its promise over the kept file.** Remove is the person's own act and finds a value with no model, so
  the file is still read by no engine and no agent door. By value: `sensitive_purge` walks and cleans the suffix like
  any file and `residue` counts it, so Remove on another conversation's row takes a shared value out of it, and never
  reports clean while it stands there. By row: a row waiting when the note was emptied survives (`record_for_stub`
  keeps the `sensitive` record on the empty record with `row_kept`), titled "Locked note", and its Remove or Keep it
  read the kept file (`notes_sync.kept_copy`, `sensitive_flags` alone asks), so a value only that note held stays the
  person's to remove. The row goes when the value does. A kept file never starts a row of its own: no `row_kept`, no
  read, whatever the detector would find there, and a value the person left before the lock is found only by value.
  A sync that retires brings the review item in step at once, one admitted transaction with its own commit
  (`_review_in_step`), so its row loses the note's title; while Sleep holds the pages, and for Sleep's own retirement, its
  tail does the same step, and an item dirty before it is left until the next pass.
  Two things stay: earlier versions in git history (as the review's copy says); and a guarded value (unsure or common in
  this bank), which stays out of a file not tied to its row, like any other, and is said in `stayed`. The hold (`sensitive_hold`) learns a
  value from `episodes/` only, so after retirement a value on a page is held back only if the page's own text shows it
  as one.
  **Limits:** a note locked after the last sync is retired only by the next one, so a Sleep in that gap can read it; a
  note whose first line (its name) changed between the last read and the lock is not found.
  **Where an item lives (2026-11-04, PR #599).** The script's ninth field names the note's Notes **account**
  ("iCloud", "On My Mac", a mail account's name); the app moves it out of the dump into `noteAccounts` (by note id,
  `AppleNotesReader.split`) so a backend that predates it, which checks a record's field count, still reads every note
  and ignores the key (a ninth field in a dump is read too). `notes_sync` keeps `account` and `folder` in each `notes_index.json` entry (and on a new
  episode's frontmatter), never in the dedup key, and places an unchanged note there without a new episode (a note moved
  to another folder, or kept by a sync from before accounts were sent; an 8-field record keeps the account already
  known). Calendar and Reminders post each calendar's and list's **`provider`** (EventKit's source type mapped on the Mac:
  `icloud`, `google`, `exchange`, `local`, `subscribed`, `other`; optional), and each sync keeps the calendars or ticked
  lists holding an item — `{id, title, account, provider}`, titles the bodies already hold, `gone` once a sync no longer names one — beside
  the channel's last sync (`sync_state.json`, `source_collections.after_sync`). An empty calendar's title stays out of the bank.
  **A project's calendars (ruling 119)** are read from this record and from the stored events alone (`project_calendars`): a
  tick ties no conversation and gives Sleep nothing. macOS can give a calendar a new id in a full sync, so a tick follows the
  one calendar of the same title in the same account, else it is `missing`; an unchanged event takes its calendar's new id
  (`episode_staging.FILING_KEYS`), or no later sync could mark it gone.
  **Notes keeps its shape (A.4, G245, ruling 78, 2026-11-24; owner: "respect the folder structure, pins, recently modified").**
  *Spike (macOS 27, one real library, depth histogram only):* Notes' scripting returns **nested folders** — `folders of acc`
  is flat and lists every folder at any depth once, each with a `container` that is its parent folder (or the account);
  the order is not alphabetical, and a child can be listed **before** its parent, so no reader may assume parent-first;
  `Recently Deleted` is one of the folders (a localised name; its notes are read today as any folder's). The script adds,
  beside the notes, `cicada-folder` rows (account, folder id, parent id, name), `cicada-folder-held` (a folder whose every
  note is locked: its name stays out of the tree, because it would say locked notes live there) and, only after the
  unlocked lists lined up, one `cicada-at` row per **unlocked** note (note id, folder id); a locked note is never named by
  any of them and no property is asked outside the unlocked filter (G234 untouched). `AppleNotesReader.split` takes them
  out of the dump (a 9-field record is unchanged) and builds each note's **path** (names outermost first, walked up the
  parent ids, a loop or a missing parent names none) and the folder list in Notes' own order; they post as
  `noteFolderPaths` (by note id) and `noteFolders` (`[{account, path}]`) beside the dump, so an older backend ignores
  them. `notes_sync` keeps the path as `folder_path` in the index entry and the episode's frontmatter — **never in the body,
  which names the leaf only, so no hash moves**: an existing note is *placed* (index + one frontmatter key through
  `episode_staging.amend_frontmatter`, `processed` and the queue untouched, no second episode), a pin or a move never
  re-queues Sleep. A path must end in the dump's own folder or it is ignored; a folder below `CICADA_NOTES_EXCLUDE_FOLDERS`
  is excluded with it. The folder list and `pins_read` (whether the app could read pins at all, which needs the Full Disk
  Access it already holds, never prompted for) sit beside the channel's last sync (`sync_state.json`). A folder is a
  filing label: no page, claim or link, never evidence, never a conversation for the 2+ rule.
  **The collection id** of a top-level folder is what it always was (`nf-` + hash of account and name); a nested one hashes
  its whole path, so two folders of one name in different places are two collections and nothing already filed moves.
  `collections` returns each account's folders as a tree walked top-down in Notes' own order (a folder the list does not
  name — an older app's — follows by name), an empty folder included, each with `path`, `parent`, `children`, `depth`,
  `count` (its own notes) and `total`; items list by the modified **instant** (pinned first), carry `modifiedAt` and a
  one-line `snippet` (the first line of the text after the title, scrubbed, none for a one-line note, a locked stub or a line
  the sensitive finder is sure of), and both answers carry `pinsRead` so the page can say pins could not be read.
  pickers read EventKit, not this. `GET /sources/channels/{id}/collections` answers accounts → collections
  (count, newest day) for `notes`, `calendar-local` and `reminders-local` (iCloud first, then this Mac, then the rest
  by name; a collection by name; one a later sync no longer names — a list unticked — keeps its name and lists while it
  holds items), no accounts for any other channel;
  `GET …/items?collection=` narrows a page to one collection (a calendar's id, a list's id, a Notes folder's opaque
  `nf-…` id). A meeting row carries `duration_s` (SHAPE `g161-16`). Read-only, engine-free, never a Store domain.
  `POST /sources/sync-bookmarks` likewise 422s without bookmark bytes (there is no local-file fallback), and no
  route stats a path the request names. Folders a page declares follow it too: `GET /entities/{id}/location`
  returns the path and the app lists it (`LocationLister`), a declared repo's git runs in the app (`GitRunner`,
  see `repos:`), and Resume's folder is entered by the terminal — the backend never stats any of them.
  A browser is read only after the person turned it on — a Sync now, an all-folders import, or
  onboarding's tick — through `cicada.browserWatch.enabled.<channel>`; an install that synced
  before this gate keeps syncing (Track I T1). Browsers (round 4, C9): Chrome, Safari, Brave,
  Vivaldi, Comet and Dia — each read from its default profile only (`<browser>-bookmarks`, the
  Chromium `Bookmarks` JSON through one parser); Safari's Reading List keeps its added date and
  Safari's excerpt, and a sync reads recently saved first and stamps Reading List / Favorites
  counts as the channel's `parts`. Safari's excerpt is scrubbed, capped at 500 characters and used
  only when the page gave no description of its own.
  **Where Safari keeps them (checked on macOS 27.2, 2026-11-03).** One file: `~/Library/Safari/Bookmarks.plist`
  holds every bookmark and the Reading List, for every Safari profile (Apple: profiles separate history, website
  data, extensions and Tab Groups; bookmarks and Favorites are available to all of them). It is written by Safari
  and — Safari open or not — by iCloud's own Safari sync, `SafariBookmarksSyncAgent`, a launch agent that runs
  without Safari, receives iCloud's push for another device's change and merges it into that file (its sandbox
  profile, embedded in the binary, grants it `~/Library/Safari/Bookmarks.plist` and Safari's lock, and its own log
  strings start a bookmark sync "in response to a push notification"). In Safari's container, `SafariTabs.db` holds Tab Groups and their tabs (its `bookmarks` table is
  the tab tree, not bookmarks) and `CloudTabs.db` other devices' open tabs. So the app reads the one file, and a
  bookmark saved on another device reaches Cicada exactly when iCloud has merged it there; a file that has not
  moved has nothing new. The live case that settled it: Safari's file unchanged for five days, Safari.app not run
  on that Mac in that time, and the sync agent's one bookmark-container check in its retained log window finding
  only a settings change — nothing new had reached that Mac to read. The page now says what "up to date" is
  measured against (`BrowserFreshness`, `app.md`), and a launch reads nothing until the active memory is known.
- **Ask why at the moment of saving (G191).** A bookmark sync reports what it newly saved: each source's
  `first_sync` (no seen-set before this pass) and `fresh` / `fresh_total` — the bookmarks that got a `url_index` row
  this pass (at most `FRESH_CAP` = 3 listed), each with its episode and `added_at`, the browser's own instant (aware
  UTC, seconds; Chrome's `date_added`, Safari's Reading List `DateAdded`, `saved_at.instant_from_*`). The episode
  keeps `added_at` beside the day in `saved_at`, so the record says *when* a page that may since have changed was
  saved. **A new save is dated when it was saved (owner decision B, 2026-10-22):** its episode's `timestamp` and id
  day are `added_at` (the id its local day), else `saved_at` itself as the id day and noon UTC of it as the timestamp
  (never later than now), so Sleep and Ask read the save on its own day, as a calendar event is read on its start; with no recorded date it is the day Cicada took it in, and an
  existing episode is never renamed (ruling 34). The media page's `created` stays the ingest day. A moved bookmark is a URL already held, so a reorganisation is never fresh. **A re-save is fresh (G191 v3,
  owner 2026-10-15):** a link the bank holds that this channel's file newly saved — absent from the channel's last
  seen-set and present now, or stamped by the browser later than the newest instant the last sync saw (the seen-set
  keeps `newest_added`) — is reported with `resave: true` and its own episode, by the sync and the early look alike
  (`bookmark_sync._resaved`); refused on a first sync or a changed folder scope, like the removal diff. A move or a
  rename keeps both the URL and the node's `date_added`, so it never is. A re-save of a removed bookmark makes its page
  active again and clears its episode's `source_deleted_at` (`_revive`, in the sync's own `cicada` commit, trigger
  `sync/bookmark_resave`). The app decides whether to ask
  (see `app.md`, *Ask why*); the answer is `POST /sources/saved-why` `{url, reasons[], project?, text?, at?}` (`at`: when the person answered,
  as the app recorded it — aware, not in the future, at most 24 h old, else 422 — so an answer the app held through a
  409 keeps its own time) → the link's
  episode through `episode_staging.revise_section`: one `## Why it was saved` section (rewritten, never twinned, placed
  above an agent's `## Note` so `speaker_kind` reads it as the person's), the words scrubbed (writer `saved-why`),
  `saved_why: {reasons, project, text, at, added_at?}` in the frontmatter — **every moment of saving keeps its own
  answer (G191 v3):** the newest is `saved_why`, the older ones `saved_why_earlier` (oldest first, at most 20 in all),
  the section lists them all, oldest first; an answer replaces another only when it is the same one again (the same
  `at`, the app's retry; or the same `addedAt`, the same save) or the person edits it (`PUT /sources/saved-why`,
  `edited_at`; the words it replaced stay on the answer as `before`, oldest first, at most 10, dated when they were
  set — for the app's history only, never in the section Sleep reads, 2026-11-23), `processed: false` so Sleep reads it
  again — on any later cycle, however long after the first read — committed
  alone as `user` (trigger `user/saved_why`) inside the write admission (409 while Sleep holds the pages, 409 in a demo
  bank, 404 for a link not saved, 422 for an empty or unknown answer). Reason ids are a closed, stable set —
  offered (G191 v4, owner 2026-10-15: "keep options to a minimal"): `design` "The design", `product` "The product",
  `read_later` "To read later", `someday` "Useful someday"; retired but still read and still accepted: `technique`
  ("A technique to reuse") — labels separate (`saved_why.LABELS`); `project` is a project page's id (a live one, or on
  an edit any — the panel no longer offers projects; Sleep may infer the link); `text` is the person's own words
  (≤ 500). `GET /sources/saved-why/options` serves the four reasons and an always-empty `projects` — deterministic, no
  model. `explore_plan` reads `someday` as the minimal capture, like `read_later` (the page as it looked when saved). The wire for a later
  reader is the source record: `GET /sources` → `items[].savedWhy` `{reasons, labels, project, text, at, addedAt,
  editedAt, via, before}` (`via`: where the answer was given, an origin key the app draws — `chrome-bookmark`, `cicada`;
  422 for anything else), read from the episode (null when nobody was asked), with `savedWhyHistory` (every answer, oldest first,
  when there are several) and `lastSavedAt` (the newest moment of saving the record knows). **Remove (G191 v3):**
  `POST /sources/bookmarks/remove` archives the media page and tombstones the episode (`bookmark_forget`), never an
  unlink; the person's answers stay. The browser's copy is the app's to remove (Chrome through Apple Events on the
  person's click; Safari cannot be edited by another app). **One link, one identity (2026-12-21):** `media_ingestor.normalize_url`
  alone decides what is the same link, percent-encoded or not, composed or decomposed Unicode; every save, import and
  remove asks it. A link saved twice before its spellings were one keeps its two pages: a save finds the newest and makes
  no third, and a remove, or saving it again, reaches every copy (`media_ingestor.copies`). A hash stored under an
  earlier identity is still recognised (`earlier_hashes`).
  **Left the browser (G191 v4, owner 2026-10-15: "I'd like to know that Cicada has the status, like it's not linked, or
  is no longer a bookmark saved in Chrome").** A link that drops out of a channel's file is kept — its page, episode and
  reasons untouched — and marked in the seen-set's `left` map `{url_hash: at}` with the sync instant that first saw it
  gone (`bookmark_seen.next_left`; only links the bank holds). A link present again leaves the map on the sync that sees
  it (and is a re-save, asked about). The map moves only by the removal diff, so its rails are the diff's: a channel's
  first read, a folder-scope change, an empty read (the previous set is kept, so a half-written file never makes every
  link look gone or new) and a wholesale swap (a read sharing no link with the last one that held ≥ 5) mark nothing and
  count as no re-save, each reason but the first recorded in `removals_skipped`. A move or rename keeps the URL in the
  file, so it never marks. **No inbox question:** until v4 the sync asked "Still keep …?" (`removal`, G129 slice 2) — it
  existed because the bookmark sync had no other way to say a link had left the browser and no way to remove one from
  Cicada; now the status says the first and the bookmark page's Remove does the second. **An unchanged file is no news (perf 2026-10-24):** the
seen-set is rewritten only when its hashes, folder scope, `newest_added` or `left` map move
(`bookmark_seen.entry_unchanged`); a sync that changes none of them writes nothing and commits nothing. Before, every
wake of an unchanged file (the watch fires on each write Chrome makes) rewrote the file with a new `at` and made a
`Bookmark sync` commit, and the file's mtime ticked the app's sources domain. A pending bookmark removal
  question is retired on the channel's next sync, its link marked from the day it was asked (`_retire_removal_questions`,
  trigger `sync/bookmark_left`); papers' `removal` questions are untouched.
- **Capture must not depend on a model deciding to call a tool** (G105). Every Claude Code,
  Codex and Antigravity session is captured by the harness's own `Stop` hook
  (`api/hooks/capture.py` → `POST /capture/transcript`; on a client of a server elsewhere, read there and posted as
  turns to `POST /capture/session`, below). Cursor and Gemini CLI are captured by their own
  per-turn hooks, whose payloads carry the words (see *Capture from every agent* below); no Cursor or Gemini
  transcript is read: both hooks send a `transcript_path`, but neither documents its format, a confined root or where
the final reply sits, and Cursor's may be null, while the posted strings already are what is kept.
  **The flush (G110 gate A, owner ruling 2026-10-07):** the
  same command is also registered under `PreCompact` and `SessionEnd` (install.sh step 5b, both harnesses; the app's
  Connect through `flushOn`). Stop stays the trigger (TODO ruling 7): a flush is the same idempotent request —
  `unchanged` after a Stop with no new turn — and it is the only capture of a turn the person interrupted (no Stop
  fires) before compacting, clearing or quitting, which the requested continuity read then discloses as "its last request
  has no captured reply". A SessionEnd flush bounds its request with a 1.2 s client timeout (a socket
  timeout, not a whole-process deadline; the backend finishes the write regardless). Claude Code's SessionEnd budget is
  1.5 s by default but is raised to the largest per-hook `timeout` in the settings files, and Cicada registers 5 s — so
  the flush can delay an exit by about that request timeout plus interpreter start, not "within 1.5 s". **A stale
  capture never overwrites a newer one** (fix round 1): a write records the transcript bytes it read
  (`transcript_bytes`, outside `content_hash`), and under `episode_lock` a capture that read fewer bytes than the
  episode stores — while the file now holds at least that much — writes nothing and answers `superseded` (a flush that
  stalled while a later Stop committed). A transcript that really shrank is still captured. Every `~/.cicada/logs/capture.log` line names its event
  (`<harness> <sid8> Stop|PreCompact|SessionEnd|other …`), so ruling 7's revisit signal — a Stop `no answer` line,
  and since 2026-10-29 the `in <n>ms` round trip on every answered line — is never confused with a flush's; the capture
  ledger row carries the same enum as `event`. **The answer never waits on a slow write (2026-10-29):**
  `/capture/transcript` and `/capture/session` run the writer off the event loop and answer within `CAPTURE_ANSWER_S`
  (2 s, `routers/capture.answer_within`); a write still running then answers `202 {"status": "accepted"}` (bank and
  `bankId` named, no episode id yet) and finishes on its own — same lock, same find-or-create, same refusals — and the
  awake read is queued when it lands. Finding a session's episode reads no episode it has read before: a per-bank index
  (`transcript_capture._SessionIndex`) keeps each file's `session_id` from its frontmatter lines and re-reads only a file
  whose mtime or size moved (a stat sweep, ~30 ms at 8,700 episodes); a live session's later Stops check only their own
  file. Before, every new session's first Stop read every episode in full under the capture lock (0.45 s warm, 1.4 s
  cold at 8,700), serialised across sessions firing together. **A local post that gets no answer** in the hook's 3 s
  (backend down, hung or starved) logs `no answer (timed out at 3s) … spooled for a later firing` — never `error:` — and
  its request (the hook's fields: a path, never the transcript's words) waits in the client's spool (`hook_spool`, one
  entry per session, `route: /capture/transcript`, target the loopback port); a 5xx waits the same way. The session's
  own next landed firing drops it, and any other session's landed firing sends up to three waiting ones within its 4 s
  budget (never on SessionEnd); a client's `/capture/session` entries are never sent to the local port. No spool folder
  is made on a machine where nothing waited. `autosave` in
  `/agents/wiring` stays the Stop hook alone, so an install from before the flush is never shown as broken; `make doctor`
  passes an absent flush with a note and fails only a half-registered or stale one. **The backend reads the transcript**, and
  only after the path resolves under the harness root as `<session_id>.jsonl` within the size cap —
  anything else is refused unread. `transcript_extract.py` keeps only the person's turns and the
  agent's final reply per turn; tool calls, thinking, file dumps and harness-injected text are
  skipped by construction. From a kept agent turn it reads two more facts and nothing else (round
  4 C1, G49 lifted for harness writes): the model id (Claude Code's `message.model`, Codex's
  `turn_context.payload.model`) and the reasoning effort (Claude Code's top-level `effort`, Codex's
  `turn_context.payload.effort`, and for the last reply the Stop hook's stdin `effort.level`). Both
  are cleaned by `agent_turns` (an effort is one of `minimal|low|medium|high|xhigh|max`, and
  anything else is dropped). They ride the sidecar on agent entries only; the transcript wins over
  the hook. **Retention (G110 A2, owner D1/D1-tail):** after the same fence removal and secret scrub, the first
  eligible person message keeps its head up to 16,000 characters (including a terminal ellipsis if clipped).
  Structurally excluded housekeeping/meta records and empty cleaned messages do not consume that allowance.
  **Ruling 100 (2026-12-04) raised every other turn to the same 16,000** (it was 2,000; see "Sessions are kept whole"
  below). Later person turns keep their head up to 16,000. A final agent reply keeps approximately equal head and tail
  within its 16,000-character budget, including the newline-delimited
  `[Cicada: part of this reply was not kept]` gap and a fixed `…` prefix on the resumed tail. The prefix prevents
  a mid-line cut from manufacturing a turn-marker line (`user:`, `assistant:`, `speaker:`, timed video, etc.).
  Both fragments remain nonempty; tiny explicit caps that cannot fit the gap, prefix and both sides use head clipping.
  The recorded gap offset and omitted count use the actual kept cleaned text; neither raw secrets
  nor code are retained elsewhere. Short replies stay whole. Tool calls/intermediate replies remain excluded.
  The first message spends the same session budget as every other turn.
  A paired synthetic Stage-1 diagnostic (20 sessions, first person message 14k, six turns each) grew stored body
  text from 169,740 to 409,740 characters. Keeping only the longer first message grew actual extraction messages
  (system + user, including overlap) from 328,180 to 736,620 characters and calls from 20 to 40; A2's reply-gap
  notes brought messages to 740,480. This is input size through the real loader/chunker with fake completions,
  not measured model tokens, dollars, full-Sleep quality or real workload cost.
  **Sessions are kept whole (ruling 100, 2026-12-04, amends G110 A2/B2 and ruling 20 B).** Measured on 234 captured
  Claude Code sessions (2026-09-17 to 12-04, counts only, the extractor run with and without its caps): the 2,000 turn
  cap and the 100,000 session cap kept 62.5% of the extracted text, and 27.9% of the distinctive facts in it (numbers,
  ids, names, paths) were only in what was dropped, 12.4% of the person's own; a session under 100k still lost about
  12% (long replies), one over 250k 68%. With 16,000 a turn and 1,000,000 a session every measured session is kept
  whole (the largest was 566k) and 0.0% of those facts are lost, for about 2.8M more characters over 11 weeks. Sleep
  is the compaction: Stage 1 reads a body in 12,000-character chunks (500 of overlap, and none after the chunk that reaches the end) and a recaptured session's new turns as a
  revision (G104), so nothing is digested before Sleep reads it and every span points at the words said. Over the
  1M ceiling (none measured) the head and tail below stay, and the capture ledger row says so (`session_cap_hit`,
  `refused_turns`); a model-written digest of a dropped middle is built only once a session does.
  **The sessions cut before ruling 100 were recaptured once (2026-12-05, owner's yes).** `scripts/recapture_sessions.py`
  (`session_recapture`) reads each Claude Code session whose transcript is still on disk **through the capture path**
  (`capture_transcript`, the same extractor, scrub and writer a Stop hook uses; `revise_only` leaves a session already
  whole byte for byte), so a cut session's missing middle lands as a revision of its one episode and Sleep reads only
  what changed. It holds write admission and asks the backend that Sleep is idle (the CLI cannot see Sleep's flag),
  and commits every episode it wrote in ONE commit with trailers, rebuilt on a new HEAD if the backend's own git writer
  moved it first. Measured on a copy first (182 of 355 sessions revised, +2.8M characters, a revert byte for byte).
  **Over the ceiling, the session cap keeps the head and the tail
  (G110 gate B2, owner ruling 2026-10-07).** Under `SESSION_CAP_CHARS` (1,000,000 characters of kept turn text since
  ruling 100; 100,000 before) every turn is kept. Over it the body is the HEAD — the longest prefix within 600,000 (3/5 of the cap; its offsets never
  move, so G118 spans into it stay exact) — then one marker line, `[Cicada: <k> turns from <t1> to <t2> were not
  kept]` (`evidence.gap_line`, the one spelling), then the TAIL: the latest turns within 400,000, starting on a
  multiple of `TAIL_BLOCK_TURNS` (10) so it advances in blocks of whole turns rather than on every Stop; the latest
  turn is always kept. **The marker is Cicada's own line, never a speaker's, for every consumer** (fix rounds 1–2).
  It is known ONLY from the episode's own record, never from its words: `evidence.gap_ranges(frontmatter, body)` takes
  `capture_gap.offset` when the line there opens with `[Cicada: ` (even if edited since), else the one whole line that
  spells the record's own marker (an older or shifted body), else nothing. An episode without `capture_gap` has no
  session gap. Reply gaps require the exact reply marker at a recorded `reply_gaps.offset` and a positive
  `omitted_chars`; there is no text-pattern fallback. Without either recorded range, a person who pastes marker-like
  words — and everything they wrote after — keeps them as theirs. Every reader
  takes those ranges as `gaps`: inside one, `speaker_kind`/`kind_for` answer `gap` (no declared authorship covers it)
  and a following line that opens no turn goes back to the speaker before it; `verify` makes any touching span
  `reasoning` (read from disk it uses the episode's own record; Stage 1 passes it); the Reader draws the line as its
  own block labelled "Not captured · Cicada's note" (Reader indexes still count blocks); `turn_at` skips it and
  counts a resumed reply tail as part of the original turn. Reply fragments retain time, model and effort;
  a focus on the gap never highlights; the span
  route answers `gap`; the lexical index blanks it to spaces (`mask_gaps`, offsets kept) and keeps the range in the
  row's meta, so a hit on it carries no span, kind or hash; vector chunks are cut from the blanked body; Stage 1
  blanks it on the WHOLE body before the production chunker slices (so no chunk can open on a fragment of it) and
  tells each chunk that touches it in a separate note ahead of the conversation; an agent reading an entity's source
  episodes (`cicada_sources`) sees Cicada's note in its place (`label_gaps`); and the continuity reader cuts it from
  the head's last turn at the same range, and labels reply gaps as nobody's words within the agent reply. The G118 sidecar and
  `tail_turns` are built from the head and the tail separately, so every offset stays exact around it. A reply's
  `model`/`effort` that only the stored sidecar knew is carried to the new sidecar only for the SAME reply — same time
  and the identical rendered text at its old offset — and remapped to wherever it sits now; a reply that slid onto an
  old offset never inherits another's. **The G104
  costs the ruling accepted, stated plainly:** (1) while an over-cap session is active, every Stop with a new turn
  changes the body and re-queues the episode — no `metadata` short-cut, unlike the head-only cap it replaced (since
  2026-11-03 Sleep reads it as a revision: only the changed tail with its context, `episode_revision`, and a
  transcript's slid-out turns close nothing); (2) when the tail slides, a claim quoting a turn that slid out is re-extracted as
  `reasoning`, and an existing span into the old tail (or into the 600k–1M region, once the cap is first crossed)
  reads `stale` — the claim is still written; (3) more `body_revision` mismatches between Sleep's read and its
  retirement while the session runs; (4) the person's words in the dropped middle leave the bank (they are disclosed
  in `capture_gap` and the requested continuity read, never kept). **One episode
  per session** — a later Stop rewrites it in place and flips `processed: false`, never two
  episodes for one conversation (G104). Cicada's own `claude -p` and `codex exec` spawns run with
  `CICADA_CAPTURE=off`. **Where capture stopped (G110 slice 1a).** Every write also records, outside
  `content_hash` and before `turns`: `last_turn_at` (the last kept turn's own time), `turn_count`, `tail_turns`
  (the last 8 kept turns as `{offset, speaker, at?}`, exact offsets into the body — the G118 sidecar stops at 500
  and skips untimed turns), `capture_gap` (`{dropped_turns, first_dropped_at?, last_dropped_at?, offset}`, only while the
  session cap drops the middle; an episode captured before gate B2 may still carry the older
  `{dropped_turns, last_seen_at}`, which the requested continuity read labels "turns past the limit"),
  `reply_gaps` (`[{offset, omitted_chars}]`, kept clipped agent replies only) and `capture_flags`
  (`first_request_clipped: true` when the cleaned first person request exceeded 16k; `note_like_turns`, kept person turns holding a line that opens like a
  Cicada note — counted and kept, never removed for that), optional `workspace_identity` (hook-observed family,
  checkout and cwd hashes plus time; B2, `mcp.md`), plus `continues`: the one episode id the continuity
  registry says Cicada pointed this session at, stamped once and never rewritten. An unchanged body whose metadata
  moved (a late `continues`) is rewritten in place under `episode_lock` with the same body,
  hash and `processed` state — status `metadata`, nothing re-queued. The capture ledger row gains the two counts.
  **Recall is the same move (G149):** the harness's `SessionStart` and
  `UserPromptSubmit` hooks (`api/hooks/recall.py` → `POST /capture/hook-context`) put Cicada's note
  in front of the model: the primer at session start, and the pages a message names on every
  prompt. Recall therefore no longer depends on a model calling `cicada_recall`. The prompt travels
  in a JSON body and is never logged. **What capture drops of a note (G110 gate C, owner ruling 2026-10-07:
  harness-marked only):** a Cicada note is dropped only when the harness records it as a whole record that is not the
  person's — Claude Code's attachment/hook records and `isMeta` user records, Codex's non-user roles — which is how
  Claude Code documents hook context. Text inside the person's own block is kept as their words, whatever it looks like
  (a pasted note, a quoted header line, a `<session-start-hook>` tag): it is counted in `capture_flags.note_like_turns`
  (a line that opens with `recall_text.INJECTION_PREFIX`, past any leading tags) and the requested continuity read
  discloses the count. The textual `is_injection` deletion and the hook-tag span/first-tag rules were removed for
  person text; G105 R5's tool-output rules — the `<system-reminder>` span strip and the first-tag skip for harness tags —
  are a different rail and stay.
- **Who is talking (G253, ruling 92, `chat_marks`).** A Claude Code capture also keeps `prompt_sources` (how many kept
  person turns came `typed`, `headless` — `promptSource: sdk`, a `claude -p` run — or `peer`, another session messaging
  this one), `prompt_marks` (one mark per kept typed turn) and `sent_marks` (a mark of each long text this session's
  agent passed to a tool, the newest 1,500). A mark is a hash, salted per install (`~/.cicada/chat-mark-salt`), of a
  text's first 100 folded characters (a paste's wrapper removed; under 30 characters, none). The tool call's words are
  read to be hashed and never kept, logged or sent. They are `META_KEYS`, outside `content_hash`. A prompt a terminal
  multiplexer types for an agent is recorded like the person typing; the sending agent's own transcript is the only
  wordless signal, so `chat_list` calls a chat an agent's when at least 30 % of its typed turns' marks are another
  session's sent marks, or when it has only headless or peer turns. Sessions captured earlier are marked once per bank
  from their transcripts (`chat_marks.backfill`, on the first `GET /chats`, committed as `cicada`); a session another
  computer posts carries no marks.
- **Which `user:` turns an agent typed (`who_typed`, 2026-12-21).** A brief one agent types into another's session is
  recorded as a person typing, and one settled a question as the person's own answer. A capture now marks such a turn when
  the harness says a peer sent it (`turnOrigin: peer`) or when the turn introduces an agent ("I am Claude, working for
  …", unless that is the owner's own name). `typed_by_agent: [{offset}]` is a `META_KEYS` entry: the body and
  `content_hash` stay. `authorship.of` returns it as `evidence.AgentTurns`, so every reader gives one answer: those turns
  are `assistant`, the rest stay the person's. They settle nothing, answer no name, back no claim as the person's words,
  and never make a tool call one the person asked for; Stage 1 reads the line as `peer:` (as long as `user:`, so spans
  hold) and is told what it means. A headless run is not a sign (an app hosting Claude Code records the person's typing
  that way), a session is never marked whole, and doubt leaves a turn the person's. A session first captured before this has no such key and
  capture never adds one to it: a new version changes nothing already stored. **A text sent into another session's
  terminal** says none of that, so the sender's capture keeps a salted hash of each text its agent sent, all of it
  (`sent_whole`, beside `sent_marks`, which cover only the opening; read as the program gets it, so a `;` against
  the quote or the variable it was put in is not part of it; file reads, edits, paths and patterns are left out, and the newest 3,000 are kept), and at the start of a Sleep, before anything is read,
  `who_typed.mark` marks the turns that are such a text whole (spacing aside: a terminal splits one mid-word), sent by a
  session that had it first. A turn with other words in it stays the person's, and so does a text that an earlier turn,
  not an agent's, already held: their words, passed on. The pass looks only at sessions Sleep has not read and that carry
  the key; no transcript is read again, for anyone.
- **What an agent types through a script (2026-12-25, `who_typed._typed_by_scripts`).** An agent that steers others often
  types through a script or a loop, which adds words of its own, so no hash of the whole turn fits: 185 of one day's 189
  orders were read as the person's. The same pass now marks three shapes of typing, each counted from what a sender's
  record already proves and never from a list of openings. **Headed:** all of the turn past its first few words is a sent
  text, and those same first words stand before sent texts in 3 turns of 2 sessions or more. **Burst:** one text (its first
  100 characters) reached 3 sessions within 5 seconds, which hands don't do, and one of them holds a turn an agent provably
  typed. **Opening:** 5 proven turns of 3 sessions open alike and are half of all the turns that open so (a fifth, when the
  shared opening is 50 characters or more); it marks nothing typed before the first of them. Only the last 60 days teach,
  and a stored mark that nothing proves again teaches nothing, so one wrong mark never leads to the next. Words around a
  paste, a turn with no time and a chat the person said is theirs stay the person's; a message in a form seen only once or
  twice does too. Measured read-only on a private copy: 737 more turns, none of them the person's when read one by one.
  What Sleep had read before is repaired only when the person asks, by `scripts/agent_typed_repair.py`: a plan, a dry run,
  one commit that writes the mark and nothing else, and an undo. It keeps the changed conversations as they were in
  `~/.cicada/repairs/<memory>/`, each named by its conversation so a hard delete takes the copy too, to be removed after
  7 days.
  The chats list and the reminder rule ask the same record (`chat_list.role_by_record`): a chat is an agent's when half of
  all its turns are marked so, beside the older test on hashes (`chat_marks.role`).
  The Reader is told which turns those are and who sent them: `GET /episodes/{id}/text` turns carry `typedByAgent` and
  `sender`, the harness of the one session that had sent that whole text by then (`who_typed.sent_from`: worked out on
  read, never stored; null when no session's record matches or two harnesses' do).
- **A stored `user` label is judged when it is used (2026-12-22, `evidence.whose_now`).** A claim keeps the kind its span
  had the night it was written; since then its turn may have been marked as an agent's, or its conversation be known as an
  agent's saved note or a saved page. So every rule that asks whether a claim rests on the person's own words
  (`inbox_tend.persons_words`, `may_close`: Stage 3, the inbox rules and judge, relations, standing rules) reads the
  conversation's record now, by the rule a new span gets (`kind_for`), and the Reader's citations do the same
  (`kind_now`). Text inside a `<pasted_content>` block of their message is not their words for any of these rules (`in_paste`);
  that they pasted it stays on record. Nothing is rewritten: the ledger keeps what it said and no span moves. The label stands when the
  conversation is gone or the cited text changed, except in an agent's note, which is the agent's throughout.
- **A captured session's title is the person's own words, never a wrapper tag** (2026-10-14, `episode_title`). The
  first person message can open with a wrapper — `<pasted_content id="…">` around a paste, or a harness block that
  arrived inside the person's text (G110 gate C) — and the old first-line rule (G105 R12) titled the session by the
  bare tag. The title is now the first real line outside every wrapper, else the first inside one (a message that is
  only a paste); text inside a harness tag (`CLAUDE_HARNESS_TAGS`/`CODEX_HARNESS_TAGS`) never counts; a tag opens a
  wrapper only at a line's start, so `Vec<String>` mid-sentence is words. A turn with no real line (only a command tag)
  passes to the next person turn, then `<Product> session`. Title only: the body is kept as captured. Episodes titled
  before the fix are retitled once from their own stored body — the transcript is never re-read — by
  `api/scripts/retitle_wrapped_episodes.py` (the dry run prints counts; `--apply` is refused while Sleep runs, makes one
  `cicada` commit and re-queues nothing — the title is outside `content_hash`; a run that fails before its commit puts
  back every file and index entry it changed). The scan is linear: it runs in the Stop hook.
- **Transcripts under `~/.claude/` are never read anywhere else.** The MCP seam and the resume path
  only ever `isfile()` them to answer "is this session still resumable"; that answer is computed
  per request and never persisted.
- **Every writer mints ids through one rule** (G114, `api/services/episode_ids.py`):
  `next_episode_id` is max-suffix+1 per date (a count-based rule collides after any gap), and timestamps are aware UTC from
  `episode_ids.utc_now_iso` — never a naive local time with a `Z` appended. **The date in an id is the conversation's
  local day** (ruling 34, 2026-10-22): the person's zone at its first turn, never the UTC day. The two hook writers
  sliced the UTC stamp; `transcript_capture.write_session` (Claude Code, Codex, `/capture/turn`, relayed turns) and
  `telegram_capture` now mint through `episode_ids.id_day`, in this machine's zone or, for a client of a server
  elsewhere, the `utc_offset_minutes` its hook posts (below). The follow-up (2026-10-22) found four more writers slicing
  a UTC stamp and moved them to `id_day` too: Messages sittings, Wispr Flow meetings and notes, watched folders
  (`original_date`, the day `episode_staging` mints from) and `watch_record`; the companion app's Log note takes
  `id_day(now)`. A check under other zones (2026-12-16) found the rest still on the UTC day and moved them too: a
  `/capture/note` note or file (and a picture's saved day), a relayed inbox answer, a decision's answer, an AI-memory
  import and a Telegram link's saved date. Wispr dictation days stay keyed by their UTC day (`wispr:dictation:<day>` is the staging source key:
  re-keying would split a day already captured into a second episode). **Relayed turns** take the zone the app sends:
  ChatGPT puts a coarse `openai/userLocation` in each tool call's `_meta`, whose `timezone` (an IANA name — nothing else
  of it is read, stored or logged) `relay_capture.offset_from_meta` turns into the offset; claude.ai sends no zone and a
  model is never asked to guess one, so its relayed ids take this server's zone. An id is never
  renamed, so a hook capture minted before 2026-10-22 between local midnight and the UTC one keeps the UTC day; the readers
  that took the day from the id (`ask_sources.said_day`, `benchmarks/hard_questions`) read the episode's `timestamp` in the
  person's zone instead, and `ask` dates each line by the local day its turn was said. **What a person counts is in their day too** (2026-12-22:
  after 20:00 in Caracas Home said nothing was captured today). `episode_ids.own_today` is the one "today"; Sources rows
  carry `activityDays` beside `activity` (whose keys stay UTC days, for an app from before the field), Usage and
  Contributors read the ledger through `telemetry.read_own_days` and commits in the same zone, and a source page's
  days, the phone's and the 7-day session count follow. `episode_ids.zone_tag` is in those ETags. The ledger's files,
  the daily read limits and stored keys stay on the UTC day: nobody reads them as a day (`test_own_day.py`).
  **One reading rule:**
  `episode_ids.local_day` reads any stored stamp (naive legacy = this machine's time, `Z`, `+00:00`, a YAML datetime, a
  bare day) as the day it was said in this machine's zone; `ask_sources.local_day` and `change_timeline` call it, and
  Sleep dates every conversation through it (*Dates in the prompts*, below), as do the day `cicada_sources` and recall print
  for a conversation and the day it was removed or deleted. Legacy files are not
  migrated: readers accept both shapes and the queue sorts by `timestamp_sort_key`. A processed
  episode carries `processed_by` (`sleep` vs `agent`) so a flipped flag is distinguishable from a
  consolidation. `processed_by` also takes `user` — a companion note the person wrote in the app
  (G141 PJ-3b's Log; already processed, so Sleep never re-reads it).

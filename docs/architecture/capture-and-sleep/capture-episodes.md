<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Capture: dates, ids and local sources

- **Both dates on every episode** (TODO ruling 39, owner 2026-10-24: "have both dates recorded for everything when
  available"). `timestamp` stays the item's own date where its source gives one — a note's last edit, a message's
  send, a bookmark's `date_added`, a reminder's creation or completion, a Notion row's date, a watched day's first
  watch, a calendar event's start once begun, a feed item's publication — and `received_at` (aware UTC,
  `episode_ids.RECEIVED_KEY`) is when Cicada received it. `create_episode` stamps it on every new episode, right after
  `timestamp` with the `turns` sidecar still last (`stamp_received`); the stager writes it in `write_new`
  (`EpisodeDraft.received_at` pins it for a writer with a pinned clock, the demo); a writer's own value wins. It is set
  once: an edit in place, a re-date (`redated_from` keeps the moved `timestamp`, never the receipt), a rename, a relay
  upgrade and a tombstone leave it. A live hook's two dates are the same moment, both written. Ids are never renamed
  for it and older episodes are not backfilled: a missing `received_at` is unknown. `test_both_dates.py` fails when a
  module that mints an episode id creates one without it. Surfaces show the received day only when it is at least two
  days after the item's own (`episode_time.received_shown` / `received_after`): the Reader's meta line, a Sources list
  row's help and spoken label (`received`), recall's excerpt label. **A source's recency is its receipt (CIC8,
  2026-10-29):** every "connected · <when>" a source shows — the overview's `last_activity_at`, an import channel's
  `last_sync` — reads `episode_time.delivered_at` (newest of `received_at`, `captured_at`, `last_turn_at`, else
  `timestamp`), so an import of year-old chats reads "today"; `episode_time.is_later` compares one stamp shape as
  strings and parses only a mixed pair (list-route p95 unchanged, measured on an 8,000-episode synthetic bank).
- **Unique across processes, revision-safe against Sleep** (audit 2026-10-02 K01/A01). A new episode
  is created with `episode_ids.create_episode`, which never replaces a file: when another process
  (a stdio MCP server, the Stop hook, the backend) took the minted id first, it mints again. Dedup
  checks and every read-modify-write of an existing episode — transcript capture's
  find-session-or-update, MCP `save_episode`'s hash check, each stager edit, rename, restamp and
  tombstone, and Sleep's retirement — run under `episode_ids.episode_lock`, an `flock` on the
  episodes directory's own descriptor (cross-process, re-entrant per thread, nothing created in the
  bank), held for one operation and never for an import or a stage. Staging temp files match
  `.*.tmp`, which every bank's ignore rules carry (`bank_registry.DERIVED_ARTIFACTS`). Sleep records a
  `body_revision` (sha256 of the text it extracted) per episode and flips `processed: true` only
  when the file still holds that text; a session resumed or a source edited mid-cycle stays queued
  for the next run (the drain in progress counts it settled — its earlier revision was filed — so a
  growing conversation never keeps one drain re-reading it). Capture never waits on Sleep for longer
  than one episode's retirement. **An agent's mark is revision-checked too (2026-10-05):**
  `cicada_pending` shows each episode's `rev` and the MCP process remembers it; `cicada_mark_processed`
  (`agentic_write.mark_episodes_processed`) retires an episode only while its text is still that rev
  (or one passed in `revisions`), refuses an id it never listed, and reports a conversation that kept
  going as changed, left for the next pass. **MCP hash dedup (G183(c)):** `save_episode` scans episode
  text outside the lock, recording each file's signature before reading it. Under the lock it checks
  the current names and signatures (device, inode, nanosecond mtime/ctime, size), re-reads only new or
  changed files, then mints and creates. A duplicate added or edited during the scan is still refused;
  an atomic replacement or a same-size edit with restored mtime cannot reuse a stale check. Metadata
  enumeration remains under the lock, but unchanged episode text is never read there. The shared
  source-keyed stager retains its cached frontmatter scan and identity rules.
- **Every writer scrubs, and every source-keyed writer stages through one module** (G133/G134,
  R-N3). `api/services/episode_scrub.py` — secrets, long base64 runs, one-time codes anchored on a
  connector word — runs before every writer's hash and write (**names and URLs, ROR-132, 2026-11-06:** a vendor prefix
  starts after anything that is not a letter or digit, never at `\b`, which does not fall after an underscore; a
  `NAME=value` credential takes any prefix on its name — `DB_PASSWORD`, `AWS_SECRET_ACCESS_KEY` — a bare name keeps
  G105's 12 characters, a prefixed one 8 and a value that looks like a secret; the value is one token, bare or quoted,
  and the name and separator stay; a `scheme://user:PASSWORD@host` password goes in the body and in a URL field;
  `placeholder_value` keeps variable references, templates, masks, expressions, `x`-runs and `your_…_here`, the one
  test `sensitive_text` shares; a key prefixed `sk_live_`, `glpat-`, `npm_`, `hf_`, `SG.`, `xai-`, `gsk_`, `pplx-` is taken
  too; forward-only, a stored body is the finder's, never rewritten here; **a login typed to an agent, 2026-12-22:**
  "log in to <site> with <email> and password <value>", in English and Spanish, by `typed_login`, the grammar
  `sensitive_text` also reads. It goes only with a login or a verb that hands it over beside it, letters and digits, eight
  characters and nothing technical; "my password is <value>" and "remember …" stay for Sleep to ask about. The same value
  goes from every turn of the conversation (`scrub_turns`, `transcript_extract.drop_typed`), an agent's echo included:
  with the line that gave it away cleaned, nothing would tell Sleep what the echo was), and `test_episode_writers_scrub.py`
  fails for any module that mints an episode id without it. `api/services/episode_staging.py` is the
  G20 stager they share: an `EpisodeDraft` keyed by `source_id`, the hash over the scrubbed body, an
  edit rewritten in place with `processed: false`, a rename kept by content hash, a deletion
  tombstoned (`source_deleted_at`) and never unlinked. **An edit in place says it is one** (owner 2026-11-03: "re-ingested
  items are updates, not new"; G95): `update_in_place` writes `revised: {count, at, previous_hash, consolidated_hash?}`
  (`episode_staging.REVISED_KEY`, `revision_record`) — the number of body edits so far, when the latest landed, the
  `content_hash` of the body it replaced, and the `content_hash` of the last body that was consolidated (processed by
  Sleep or an agent, never by a parser or the index), kept through later edits until Sleep reads the episode again and
  absent while no revision was ever consolidated. It is what Sleep reads to treat a re-queued episode as a newer
  revision of what it already filed; the earlier body is in git. A new episode, a metadata-only refresh, a re-date, a
  rename and a tombstone write none. A multi-turn source records G118's per-turn
  sidecar `turns: [{offset, ts, speaker, model?, effort?}, …]` (R-PB4: an entry only for a turn with
  a time, the last key, outside `content_hash`, capped head-stable at 500; `model`/`effort` only on
  an agent turn (round 4 C1)) — the one shape `evidence.turn_stamps`
  reads. The Stop hook writes it too since G141 PJ-4 (R-PJ16): its `role: text` body is the stager's
  line shape, so `episode_staging.stamps_for` builds the list, and the episode `timestamp` stays the
  session's start while each turn carries its own time. A Stop-hook episode written before PJ-4 still
  holds an integer count, which reads as no stamps.
- **A watched folder says what it left out (2026-11-06):** a file over `FolderScanner.maxFileBytes` (2 MB) or one the app
  could not open was collected in `FolderReadResult.tooLarge` / `unreadable` and read by nothing, so the row showed
  "Synced" for a folder missing files. `LocalSourceWatcher.folderSkipped` now holds one line per folder
  (`LocalSourceCopy.skipped`: the file named, why, the rest counted) that the row draws beside the light until a scan that
  reads everything clears it. What is read and posted is unchanged.
- **A local source is read by the app and parsed by the backend** (G133/G134). A watched folder:
  security-scoped bookmark, FSEvents, an mtime+size+sha manifest, bytes posted with relative paths to
  `POST /sources/folders/{id}/sync`; files under an agent glob land as `evidence_kind: assistant`,
  already processed, so an agent's sweep is never the owner's words. Saving new rules re-derives
  every existing episode of the folder in place — frontmatter only, the hash unchanged; agent → owner
  is queued, owner → agent is parked unless Sleep already read it — in one `user` commit (trigger
  `folder/authorship`), and the papers' why-claims follow (F2-back R-B6, R-B7). Wispr Flow (**off for now, owner
  2026-11-04: nothing new is read, for anyone, while `SourceCatalog.wisprOffered` is false; its episodes stay and
  Sleep reads them as any other, `app.md`**): its SQLite opened
  read-only by the app through a column whitelist (never audio, screenshots, accessibility or pasted
  text); meetings and notes by default, dictation only when the person turns it on. A meeting line is
  `speaker:<label>:` and counts as `user` evidence only when its label is one of the owner's listed
  names. **Wispr's own time shape (2026-10-23):** its database writes `2026-08-26 14:03:07.123 +00:00` (a space
  before the offset, milliseconds), which `fromisoformat` refuses, so every meeting, note and dictation row was
  dated the day it was imported (dictation rows were dropped outright); `wispr_flow._ts` reads that shape and its
  variants (`T`, `Z`/`UTC`, `+0000`, no fraction, no offset = UTC). A meeting or note already staged on the wrong
  day is moved in place on the next sync (`EpisodeDraft.redate`: same source key and file, `timestamp` moved,
  `redated_from` kept, `processed: false`); its id keeps the day it was minted with (ruling 34 — never renamed), and
  everything that dates an episode reads `timestamp`. `redate` is opt-in, so a writer whose first stamp is
  deliberate (a future calendar event) keeps it. Apple Calendar (G142): the app reads EventKit after the one standard permission prompt and
  posts a rolling window to `POST /sources/calendar-local/sync` (one request = the whole window).
  `calendar_local.py` stages each event keyed `calendar-local:<id>`:
  - a new episode for an event that has already begun is dated its start (timestamp and id day; read on time,
    2026-10-16 — a first sync's past month was otherwise a month of mentions today); one still ahead is dated the day
    Cicada learned of it; an existing episode keeps its id and first stamp (benchmarks/newuser, 2026-10-22);
  - notes are scrubbed, then cut at 2,000 characters;
  - a link keeps no query;
  - an event gone from the window is tombstoned, only for the calendars the request named;
  - one `user` commit per sync (`capture/calendar`).
  The app half: `CalendarReader` reads every calendar on the Mac through EventKit, only after Connect and
  macOS's full-access prompt, 30 days back to 60 ahead, and posts on launch, on `EKEventStoreChanged`
  (debounced), every 3 hours, after a bank switch and on Sync now; an empty read is never posted (it would
  tombstone the window); Disconnect stops it and deletes nothing. A subscribed ICS calendar's event is dated the
  same way since 2026-10-23 (`calendar_registry._begun_at`: its start once begun, else the day it was polled), and
  its fetch goes through `net_guard` on every hop, as the RSS poll's does (`network.md`).
  Apple Reminders (G219, the G142 path; one way, never written back — ruling 38): the app reads EventKit after the one
  Reminders prompt (`requestFullAccessToReminders`; macOS has no read-only grant, so the row says "full access" before
  it) and posts the lists the person ticked — nothing is pre-ticked, and nothing is read before a tick — to
  `POST /sources/reminders-local/sync`: every open reminder of those lists plus those completed since `completedSince`
  (the app sends 90 days). `reminders_local.py` stages each keyed `reminders-local:<calendarItemExternalIdentifier>`:
  - the body holds the title, the list (and its account), the status, created, due (a bare day when it has no
    time), priority, a link without its query, and the notes scrubbed then cut at 2,000 characters; the title is
    scrubbed too;
  - **dated when it happened:** a completed reminder at its completion, an open one at its creation, neither known the
    day Cicada learned of it; the due date is a fact in the body and `reminder_due`, never the episode's date. A
    reminder completed after it was first read moves to its completion in place (`EpisodeDraft.redate`; the id keeps
    its first day, ruling 34);
  - tombstoned only when its list is named, it was not posted, and it could have been — open when last read, or
    completed on or after `completedSince`; one completed before that aged out of the read, not out of Reminders, and
    is kept; an unticked list says nothing about its reminders;
  - the person's own words (`evidence_kind: user`), except in a list the person marked "Others add to it", whose items
    are `assistant` (never the person's own, the folder rule) with `reminder_list_shared: true`;
  - a record, not a conversation (`inbox_tend.record_origin`, beside calendar entries): never a skill's grounding or
    a conversation to pick up; turning a completed reminder into a done happening, or a dated one into a planned
    milestone, is Sleep's reading of the episode (G141), never capture's;
  - 413 above 5,000 reminders, 422 for a `completedSince` with no offset, 409 in a demo bank; one `user` commit per sync
    (`capture/reminders`), scoped to what it wrote.
  The app half (`RemindersReader`, `EventKitRemindersStore`): `CalendarReader`'s triggers (launch, a debounced
  `EKEventStoreChanged`, every 3 hours, a bank switch, Refresh, a tick); a read whose ticked lists are not there is
  never posted (it would tombstone them); unticking the last list posts nothing; Disconnect bumps a generation every
  await re-checks, so a read in flight when the person pressed it never posts and never turns the row back on. **Not
  built (slice):** a list the person names as a project's backlog mapping into G150 items with no model — the G219 row
  holds the design.
  **Apple Mail (G155, owner 2026-12-01; the university's Outlook, iCloud and any IMAP account, as Mail syncs them).**
  The app reads Mail through its own AppleScript (`osascript`, the Automation prompt, asked only at Connect) — never
  Full Disk Access, never a file under `~/Library/Mail`; the backend never opens a path. Off until the person clicks
  Connect (`MailReader`, `AppleMailReader`): one click, owner 2026-12-01 ("every connection is one click, for any
  user"), asks the Automation prompt, ticks **every account Mail lists** (each is ticked once when first seen, so an
  account the person unticks stays off and a newly added one is ticked; defaults `cicada.mail.accounts`, `.seen`) and
  reads them. With no account in Mail the row says so in one line and a button opens System Settings → Internet Accounts
  (the person adds Gmail, Outlook, iCloud or any IMAP account there; Mail syncs it). Two posts a read, both through
  `mail_source.plan`:
  - `POST /sources/apple-mail/screen` (computes only): headers of each ticked account's Inbox, Sent and Archive (Junk,
    Trash, Drafts and every other folder are never read; a Gmail account's `[Gmail]/Sent Mail` is its Sent, and
    `[Gmail]/All Mail` is never read, so nothing is read twice). Gmail's `[Gmail]/Important` is read for headers only:
    its Message-IDs mark the same messages in the other folders `important` on the wire, which the backend reads as
    `IMPORTANT`; its own messages are never posted — sender, To/Cc, the thread ids, `List-Id`/`List-Unsubscribe`/
    `Precedence`/`Auto-Submitted`, Mail's junk and flag marks — go through `mail_importance.decide` (Mail's junk is
    `SPAM`, flagged is `STARRED`; `mine` is the accounts' addresses plus whoever sent a message found in a Sent
    mailbox; `correspondents` is every address the person has written to). The answer names the messages to read;
    a rejected message's words are never fetched. `known` (people Cicada knows) is not passed yet;
  - `POST /sources/apple-mail/sync`: the kept messages with their words. The backend decides again (a newer app cannot
    widen what is stored), cuts quoted lines, the "On … wrote:" / "El … escribió:" tail, an Outlook `From:/Sent:`
    block and the `-- ` signature, folds the rest to one line, caps it at 4,000 characters and stages it (the stager
    scrubs; writer `apple-mail`). 413 above 600 messages a request, 422 for a message with no key or no offset time,
    409 in a demo bank; one `user` commit per sync (`capture/apple-mail`), scoped to what it wrote.
  One episode per thread, source id `apple-mail:<hash of the thread's root message id>`; a thread is every message
  whose `Message-ID`/`In-Reply-To`/`References` meet, within the post and the ids a stored thread holds, so it keeps
  its key when an older message arrives later. A new message in a stored thread rebuilds the episode from its own
  body and re-stages it in place (a revision Sleep reads); a thread whose body no longer matches its keys is left as
  it is. Dated by the first message; each line's time is its message's received time.
  **Whose words:** a message from the person's own address is `user:`, unless it carries an agent's mark
  (`connectors.linear._AGENT_MARK`), when it is `assistant:`; every other sender is `speaker:<display name>` (else the
  address's local part; two senders sharing a name get `-2`). Nobody else is ever `user`. A forged `From:` of the
  person's own address in the Inbox would read as theirs (no SPF/DMARC check yet).
  **At rest:** message ids, thread ids and participants are salted hashes in the episode's frontmatter; the addresses
  the person has written to are salted hashes in `sources/mail.json` (the importance rule only asks "is this one of
  them"), so no address is stored raw. The window is 14 days on the first read, then since the last read began (an
  hour's overlap, never past 30 days); a mailbox over 250 messages in the window is read again over half of it (down
  to a day), so Mail's slow `whose` is never asked for thousands at once, and every script run is cut at 150 s.
  A mailbox that fails does not move its account's cursor; a denied Automation says so and turns the row off. The row
  (`apple-mail`, label Mail, `envelope`) is always listed; it reads Connected only with an account ticked and the
  Automation grant (`LocalReaders.on`). Reads on launch, after a bank switch, every two hours while Mail is already
  open (Cicada never launches Mail on a timer) and on Refresh. **Not measured:** the AppleScript was compiled against
  Mail's dictionary but never run against a real account (the build runs on scratch state only), so the 150 s and
  250-message bounds are untested on a large Exchange mailbox; VIP is not exposed by Mail's AppleScript.
  A Notion export (G219 slice 1; ruling 38): the Markdown & CSV zip on the one intake (`/intake/sniff`,
  `/intake/import`; `notion_export.looks_like` decides by names — most `.md`/`.csv` files carry Notion's 32-hex id, and
  no chat export's files are present; part zips are read one level down). `notion_export.parse_zip` makes documents
  (`body`, `evidence_kind: user`, origin `notion-export`, scrub writer `notion`; `episode_staging.draft_from_export`
  takes a `body` beside `messages`): a plain page keyed `notion:<page id>` with its breadcrumb (`In: Parent › Child`),
  links to other pages reduced to their words and embedded files left out (web links kept), a title over sub-pages and
  nothing else skipped, a long page split by H2 like a watched folder's file (`notion:<id>#<slug>`). **One episode per
  database row**, not per database: a row is one idea with its own date (dated by its *Created* property, else *Last
  edited*; read on time), an edit re-queues that row alone, and a row maps one to one onto a backlog item later; the
  CSV row (`_all.csv` preferred) gives every property and the row's own page its body, joined by title in the
  database's folder (a title Notion cut in the file name matches by prefix); a CSV row with no page is kept, keyed
  `notion:<database id>:<title hash>`. Rows sharing a title ("Untitled") each take the page whose own property block
  agrees with the CSV row, and the page's own properties win, so a re-export in another order never swaps them. A
  page with no date of its own (every plain page, a row with no Created / Last edited) is stamped the import day but
  is **untimed**: source `notion-export-undated`, one of `episode_time.UNTIMED_SOURCES` (the memory-export rule), so
  its facts are kept and nothing it mentions counts as mentioned that day; dated rows keep source `notion-export`. A
  row whose *Created by* names someone other than the bank's owner is `assistant` (never the person's words); with no
  owner name known, a database more than one person created is; a page or table with no *Created by* is the person's.
  **What is read is bounded:** only `.md` and `.csv` members (16 MB each, 256 MB in all, checked on the declared size
  and while reading), part zips one level down only (256 MB each, a zip inside a part never opened); everything left
  out is a preview warning. A second import of the same zip skips everything (the stager's hash); an edited page
  updates in place. A page missing from a later export is never tombstoned — an export can be one page's.
  **Claude's artifacts (G190).** The export's `frames` zip (`artifacts/<id>/artifact.json` and each version's files)
  is read by `claude_artifacts`: one document per artifact, its **active** version (not the last listed), source
  `claude_artifact`, `source_id` `claude-artifact:<id>`, origin `claude-export`, `evidence_kind: assistant` (Claude's
  words, never the person's). A version's own text files are read as written, else its pages' visible text (script,
  style and markup dropped); a typed artifact's `artifact-type/` files (the type's runtime and reference guide) are
  never read. Bounds: 4 MB a file, 400,000 characters an artifact, H2 split past `folder_source.SPLIT_CHARS` like a
  watched file. `artifact.json` names no conversation, so an artifact is never evidence on a chat; its id rides the
  frontmatter (`claude_artifact: {id, version, versions}`) for a later join. A later export whose active version
  moved updates the same episode (the G20 delta rule). ChatGPT's `file-<id>.dat` members (pictures a message points
  at) are named once in `ignored[]` and never read: the chat keeps each one's name and size (`turn_extras`).

<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Capture: followed accounts and ticked chats

- **The accounts the person follows on X (G245, ruling 79 (b); owner 2026-11-24: "Should the accounts you follow be read?"
  "2. yes"; `follows_people.py`).** Treated like a LinkedIn connection and held to the same line: *the person gets the page,
  never the account* (a followed account's own words are never the person's, and following is not acquaintance, ruling 44).
  The person's own agent reads their Following list (`mcp.md`, "The accounts the person follows on X") into
  `$CICADA_HOME/people/<bank>/follows-x.json` — outside every bank and git, 0600, per site: display name, handle, profile
  link, the day first seen, the day this stretch of following began (`since`), last seen and `gone_on`. **No bio, count,
  picture or "follows back"; no episode, no media page, no commit; nothing logged but counts; no model reads it**, and
  `GET /sources/follows/list` (local only) is the one door that names an account. A bank's trash or rename takes the folder
  along (`people_directory`), and `DELETE /sources/follows/{site}` removes every account, handle and link it holds.
  **Attaching to a page that exists** (`rematch`, Sleep's tail in its own `cicada` commit beside the connections' and
  Contacts', `trigger: sleep/follows`, pages dirty before it ran skipped; and `Attacher`, in the write that births a person,
  organisation or tool page — Stage 5's create and a local agent's first claim): *a match on a link the page already holds*
  (a `sources:` entry that is the person's, an identified agent's or one the person took — never a proposal still waiting)
  is the match beyond doubt and writes ONE dated claim `followed-on` (object the site, `observer external:x`, `origin
  follows/x`, `valid_from` the day this stretch began, evidence `reasoning`); *a match on the display name alone* (the page's
  folded name or alias, both orders for two words; a person page needs two parts, an organisation or tool a real word)
  writes only a **proposed** profile link (`match: name`, `proposed: true`, held quietly — ruling 90) and no
  fact — names on X are free text; once the person takes the link the page holds it, and the next night writes the fact.
  The claim closes (`valid_to`) only when the account is marked gone (`mcp.md` for the rule), and a gone account followed
  again gets a new dated claim. **Refusals** write nothing and are counted, never named: a same-name doubt (`same_name_doubts`),
  two pages or two followed accounts of one name, two pages holding one handle, a page that already names another handle of
  the site; a link the person removed (`sources_removed`) is never put back, and the owner's page, a project, a place, a
  concept, a media page and a dropped page gain nothing. **It is never a mention:** nothing here touches promotion, a
  conversation count, `last_referenced`, `learned_on`, `decayed_through` or the page's status, and a followed account never
  makes a page (a test walks the entities folder before and after). A demo bank takes in nothing. The photo rung does not
  draw a followed account's link (`person_photo.is_own_account` is false for Cicada's own link outside the connections'
  exception). **Names never leave (`name_guard`):** a followed account's display name and handle are blocked from any web
  query like a connection's, except one the bank already has a page for — then the page's own rule governs, so a company, a
  tool or a public figure the person follows stays searchable (following is not acquaintance); a follow file that cannot
  be read fails the guard closed; the settling agent's address-book read leaves follows out (`store_names(
  include_follows=False)`): no model reads that directory. **Consequence to watch:** a private person's name that is
  known only from the follow list (no page, nothing public) can no longer be a search's subject.
- **Meeting transcripts — Hex, any recorder's folder (G95, owner ruling 2026-11-03: "Meetings ofc should also be
  consolidated in memory").** A meeting folder is a watched folder of `kind: meetings` (`folder_source.register(kind=,
  recorder=)`; set on the first add, never flipped — a folder added before G95 has no `kind` and is notes
  (`kind_of`), and adding an already-watched folder as the other kind is a 409 with its words, `KIND_REFUSAL`, nothing
  written): the app holds the bookmark, watches it and posts the bytes of changed
  files to the same `POST /sources/folders/{id}/sync` with the Mac's IANA zone (`tzName`; a name this machine cannot read, a directory such as `America` included, is
  this machine's zone instead); the backend never opens it.
  It anchors no project, has no papers step and no authorship rules, and syncs as its own channel, `meetings:<id>`
  (`channel_for`, `folder_id_of`; a notes folder stays `folder:<id>`). `meeting_transcripts` is the one parser: **one
  episode per meeting** through the stager (`source_id` `meetings:<folder>:<relpath>` — an edited transcript is rewritten
  in place and re-queued, a rename keeps the episode by content hash, a deletion is tombstoned; files whose names carry
  the same `YYYY-MM-DD HHMM` are one meeting and the newest holds it, G104 slice 3 below), `queue_for_sleep` like
  any conversation — unlike a recording the person adds as a media file (`media_files`, read only for `media_read`'s prose). Dated by
  the meeting's own start (ruling 39): the file name's `YYYY-MM-DD HHMM` (Hex's), else a `Date:` line, read as wall time
  in the posted zone, else the file's time; a day with no time is the file's own time when that falls on the same day,
  else that day's midday (never its midnight, which a reader in another zone shows as the day before); the id day is
  the meeting's local day (ruling 34); each turn's `ts` is the start plus its offset when the start is stated to the
  minute, else the offset alone. Formats, read by content: **Hex** (anoma.ly/hex, MIT; `<YYYY-MM-DD HHMM> <title>.md` in the
  Hex meetings folder — the app resolves it from Hex's own `meetings.output_folder` setting, that one key of Hex's
  settings file, else Hex's default under Documents; the file is never renamed, so its relpath keys the meeting) — `# title`, `- **Date:**` / `- **Duration:**` /
  `- **Attendees:**` bullets, an optional `<!-- hex:notes -->` summary block with its writer's footer, `## Transcript`
  with `**You** · 00:00` / `**Them** · 00:05` headers (the older `**[mm:ss] You:** text` too); a Hex folder excludes
  Hex's `audio/**` bundle (WAVs, `manifest.json`, duplicate and translated transcripts). **WebVTT / SRT** (a `<v Name>`
  voice or a `Name:` prefix; same-speaker cues merge), **JSON** segments (Whisper / WhisperX `segments`, `utterances`,
  ndjson; `speaker`/`source`, `start` or `*_ms`), and **text** (`Name: words` only in a file where several lines say so,
  `[00:01:02] Name:`, `Name (00:01:02):`, `**Name:**`, Otter's `Name  0:00` header over its words). A file holding no
  transcript (`manifest.json`) is the sync error "not a meeting transcript", never an episode. **Whose words (TODO
  ruling 52a, decided 2026-11-03):** a line the recorder labels `You` (Hex's microphone track) or `Me` (the same
  convention elsewhere) is a `user:` line — the person's own words, an exchange for promotion; every other utterance is
  `speaker:<label>:` (evidence kind `speaker`, G134's seam; Hex's `Them` is `speaker:them`), a line with no speaker
  `speaker:unknown`, and the recorder's model-written summary an `assistant:` line — never the person's, never an
  exchange. Every line of the summary is quoted (`> `, `meeting_transcripts.summary_text`, the chat importer's
  attachment convention), so a summary line reading `User: …` or `speaker:x: …` never opens a turn. No name is ever guessed to be the person; nothing is unmarked, so R4 never credits the person with an
  unlabelled line, and no `evidence_kind` is declared. The episode's `meeting` record (`recorder`, `format`, `speakers`,
  `own_labels`, `duration_s`, `summary_writer`, `attendees` — a calendar's invitees as the file lists them, never G179's
  `participants` rows) reaches Stage 1 (`sleep_cycle` passes it), whose `meeting_note` says which lines are the
  person's, that `speaker:` lines are someone else's, and that the summary is the recorder's; `consent: unknown` (G95's
  rail). **Unnamed speakers (ROR-142):** a label the recorder gave someone it could not name — Hex's `Them`, a
  diarizer's `Speaker 1`/`SPEAKER_00`/`Speaker A`, Otter's `Unknown Speaker`, AssemblyAI's bare `A`, a numbered JSON
  speaker, the Spanish `Hablante 1` (`meeting_transcripts.is_placeholder`: a role word alone or with one number or
  separated letter, matched whole, so a name never is) — is named in Stage 1's slot by one engine call
  (`meeting_speakers.identify`, over the same masked text the chunks send, at most 60k characters). Code keeps an answer
  only when its quote is found in the transcript (exact → whitespace → case-insensitive, never fuzzy) and says the name
  — someone addresses them by it, or they introduce themselves — never the person (52a), never another placeholder,
  never two names for one voice; a calendar's attendees only help spell a name the transcript says. What is kept reaches
  the meeting note with its quote; the rest stay placeholders Stage 1 never makes a page for, never takes for the
  person, and credits only where the transcript's words say who speaks. `Them` and other track-wide labels
  (`is_group_placeholder`) may name several people. The stored body, labels and offsets never change, so episodes
  already staged get it too; a failed or refused call reads the meeting as labelled. **Asking the person (slice 2):** a one-voice
  placeholder (never `Them`) still unnamed after that call, with 5+ lines, gets one `clarification` question
  (`asks: speaker`, Stage 5.4c, `meeting_speakers.ensure_question`): the meeting, who else was named, two of the
  voice's own lines, the calendar's other attendees as options, "Someone I don't know", or a typed name. The answer is
  stored by source in `meetings/speaker-names.yaml` (one writer, `meeting_speakers`), applied by the parser on every
  sync (`draft_for_file(speaker_names=)`, `meeting.named_by_person`), and the stored meeting is relabelled in place
  (`episode_staging.relabel_in_place`: turn stamps move with the text, a `revised` revision Sleep reads where it
  changed). The person themselves is refused (52a); no tending rule, judge or other conversation settles it, and a
  question whose meeting is gone is retired. An edited transcript carries the stager's `revised` record (above), so Sleep reads it as a revision.
  **A tool's note is no turn (2026-11-23):** an HTML comment line (`<!-- … -->`) is never a turn, and an italic line
  before the first speaker is a note about the recording — `meeting.notes` (code spans, which carry commands and ids,
  dropped), and when it says which tool split the remote voices, `meeting.voices_split_by` + `meeting.voices` (read from
  the sentence "… split on this Mac with <tool> (N voices)", no tool name is matched). Never a turn, never anyone's words;
  a file that has such a note is a revision of its one episode (its body lost the line). **The reader's names (derived on
  read, `meeting_transcripts.speaker_display`, the one place):** `GET /episodes/{id}/text` serves each meeting speaker turn's
  `speaker` as the label the record lists for it (`meeting.speakers`: the recorder's, or the name the person gave, which
  always wins) and `speakerKind` — `named`, `numbered` (`Speaker 1` whatever the diarizer spelled, `SPEAKER_01` too),
  `group` (`Them`) or `unknown`, the last two with no name — and a `meeting` object (`recorder`, `duration_s`, `app`,
  `attendees` as a count, `voices_split_by`, `voices`, and `summary_turn`: the first turn when it is the recorder's
  `Summary (written by …)` block, found on read by `is_summary_turn`, so no stored body changes). Sleep still reads the
  summary as the recorder's words. **A source deleted before anything read it (ruling 75):** a tombstone of an episode no
  model or agent ever consolidated (`processed` false, no `revised.consolidated_hash`) settles it as `processed: true`,
  `processed_by: source-deleted` (`episode_staging.DELETED_UNREAD`, in `_NOT_CONSOLIDATED_BY`): it leaves every waiting
  count and list, Sleep never reads it, the file stays, `source_deleted_at` stays; the source posted again re-queues it
  (`_requeue_for_authorship`), a rule change never does while it is deleted, and one tombstoned before the rule is settled
  by the folder's next sync (`settle_deleted_unread`). Every folder-staged source whose words are not the person's own authored note — a meeting, an agent's file — while the person's own note deleted before Sleep read it is still read (rulings 13/16); a read the person's own words owe (a woken save, a reason, ruling 62) is never taken back by a deletion. Wispr Flow's meetings stay
  on their own reader (above), now under the same Sources section; their summary and notes blocks are quoted through the
  same `summary_text` (#579 review, 2026-11-03), so a model line reading `User: …` opens no turn there either.
- **Messages conversations the person ticks (G179, 2026-10-15).** The app lists `chat.db`'s 200 most recent chats for
  the Settings picker (names, last activity, per-side counts — `MessagesReader.conversations`; a ticked chat below that
  cap is appended so it can be unticked). **Group chats (2026-10-28):** `chat.style` 43 is listed too, with its
  members' handles kept in the app for its own Contacts look-up; a ticked group posts `group: true` and `members:
  [{key, name, direct?}]`, each row its `sender` — a **participant key**, `MessagesReader.memberKey` = sha256 of the
  chat's id and the handle, stable per chat, never the handle and never shared across chats. The backend
  (`messages_source.members_of`) gives each member one marker, `speaker:<label>:` (their Contacts name, else
  `member-<key prefix>`; a phone- or address-shaped name is dropped, never kept), or `assistant:` for the ONE member
  whose own one-to-one chat (`direct`) the person marked an agent; two such members both stay `speaker:`. A group
  sitting records `group: true` and `participants: [{key, marker, name?, kind}]` — who each marker is — and no
  `correspondent` (a group is nobody's page; its members reach pages only by the promotion rules). A later pass that
  names nobody keeps every marker from the stored record. Reactions are one per reactor by `(from_me, sender)`. A
  person's mark on a one-to-one chat re-renders that chat only; a group picks up a member's new mark at its next pass. Every pass reads the ticked
  conversations by their own id (`conversations(ids:)`, the chats' guids hashed in the app), never through that list, so
  a ticked chat syncs whatever its rank. It reads only a ticked conversation's rows (`message` id, guid, time,
  direction, `text`, `attributedBody` as base64, the reaction/event/edit/unsend columns and its attachments' names and
  types — never `attachment.filename`, a path, never the handle), past a `message.ROWID` cursor per memory, 500 at a
  time, plus every already-posted row whose edit or unsend time differs from the one the cursor recorded for it. The
  cursor keeps that time per row for rows edited or unsent within the last 30 days (by edit time) and each pass
  re-checks exactly that window (ids and times only), so an edit that reaches the Mac late, carrying an earlier edit
  time than one already seen, is still read; a single newest-edit watermark would hide it. An edit arriving more than 30
  days after it was made is not seen. Re-synced on FSEvents in `~/Library/Messages` (10 s debounce, 60 s floor). A
  conversation's id is a hash of `chat.guid`. `POST /sources/messages/sync` refuses (409) a conversation not ticked in
  `sources/messages.json` (`messages_source.load_settings`: tick, the person's mark and its history); `POST
  /sources/messages/conversations` only computes the Settings list (tick, mark, detector suggestion) and stores nothing.
  The backend decodes `attributedBody` (`typedstream`: the header, the string object's class, then its `+` bytes —
  `NSUnarchiver` stays out of the app), never makes a tapback a turn (a tapback row quotes the OTHER side's words under
  the reactor) and skips events, names attachments (`[image: plan.png]`), folds a message's line breaks so it is one
  turn line, and stages
  one episode per **sitting** (messages more than 3 h apart start a new one; the measurement and the reasons are G179's)
  keyed `imessage:<conversation>:<first message key>`. A pass merges into the stored sittings it touches, rebuilt from
  each episode's own body, `turns` sidecar, `message_keys` and extras: an edit rewrites in place, re-queues and is
  marked `edited`, an unsent message leaves the words (an emptied sitting is tombstoned), a bridging late message merges
  two sittings into the earlier one, which keeps its key and id. **What made it a conversation (2026-10-20,
  `turn_extras`, storage.md):** the app also posts a tapback's target and emoji (`associated_message_guid`,
  `associated_message_emoji`), an inline reply's target (`thread_originator_guid`) and an attachment's `is_sticker` —
  ids and a flag, each read only where that Mac's `chat.db` has the column (`PRAGMA table_info`). A tapback
  (`associated_message_type` 2000–2007 adds, 3000–3007 removes, 1000 a placed sticker) lands on its message's
  `reactions`, one per reactor (a new one replaces theirs, a removal drops it), its row's words never read; one whose
  message is not stored is counted (`reactions_orphaned`) and dropped, and a pass that only adds a reaction touches the
  sitting's frontmatter alone — never its words, never the queue. A reply points at its target turn, or at its key when
  the target is in another sitting; attachments are described (kind, name, size, type) beside their
  `[image: …]` words; an unsent message (`date_retracted`, or `date_edited` with the words gone) stays only as where
  it was and who sent it (`unsent_turns`), its text never kept. Sittings saved before 2026-10-20 have none of this until
  the person clicks **Read again** on the Sources page → Messages (`MessagesWatcher.readAgain`: every ticked
  chat's cursor back to its first message; nothing re-reads automatically) — a sitting whose words did not change gets
  its extras frontmatter-only and is not read by Sleep again. **The exports** fill the same shape where the export has
  it: ChatGPT's uploads (`metadata.attachments`: name, size, type; an unnamed picture otherwise), a generated image and
  a code run (a `tool` message — never a turn — noted on the reply it fed) and each reply's `model_slug` (the sidecar's
  `model`); Claude's attached files (`attachments` / `files`: name, size, kind) on the person's turn, beside the
  `attachment [<name>]` turns that hold their text. Re-importing an export a person imported before adds the extras the
  same frontmatter-only way (a large deferred import writes them in its background job, after its new and grown
  conversations, never in the request). Sittings split on what was **said**; an unsent placeholder then joins the
  sitting nearest it in time, so it never bridges two (a Read again re-posting an old unsend cannot merge two stored
  episodes). Telegram has no conversation import (its bot saves links), so it has nothing to carry. **Who is who:** the person's lines are `user:`; the other side's are `assistant:` when the
  conversation is with an AI agent — the person's mark, or an `identified` detection (`agent_detectors`, G188) — else
  `speaker:<label>:`; the frontmatter `correspondent: {name, kind, decided_by, detector?, detection?, signal?}` names
  it, with `conversation`, `service`, `message_count`, `from_person`, `sitting_first_at`/`sitting_last_at` and
  `message_keys`. The person's mark changes re-render every saved sitting in place from the stored episodes (`PUT
  /sources/messages/settings`, one `user` commit with the settings file). **A mark always reaches the record**
  (2026-10-16, #312 review): a sitting whose words move (`speaker:` ↔ `assistant:`) is rewritten and re-queued — an
  already-read one too, because who said what changed and Sleep must read it again (pages it fed wrongly are
  `correspondent_repair`'s, #301); one whose words do not move (an unknown chat marked a person: still
  `speaker:<name>:`) skipped the stager's unchanged-hash check and kept `correspondent: unknown`, so the mark never
  reached Sleep or the chat's page. `messages_source._stage` now records the draft's `correspondent` and title on every
  skipped sitting, frontmatter only (`episode_staging.reattribute`: body, hash and evidence spans untouched, no new
  episode, the queue as it was — an already-read sitting is not re-queued, since nothing it says moved). One `user` commit per sync
  (`capture/messages`); scrub writer `imessage`; demo bank 409. `GET /sources/messages/waiting` sums `message_count`
  over unread, live sittings per conversation — the Sleep page's and Home's bubbles — and carries `page`: the
  correspondent's own page when one exists, found from the newest sitting's decided record by `correspondents.find_page`
  (the rule Stage 2 resolves it by), `null` while undecided or held below the promotion bar. Through Sleep, the decided
  `correspondent` is its own page — a `tool` for an agent, a `person` for a person — never a same-name page of
  another type (*Entity promotion*, "A message conversation's correspondent").
- **WhatsApp chats the person ticks (G179, 2026-10-28).** The owner, 2026-10-28: live tracking "like we do with
  messages plus a historical if I want", group chats included. WhatsApp has no personal-account API and an unofficial
  client breaks its terms (ruling 47's table), so it is the Messages model: the app reads WhatsApp Desktop's own store,
  `~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared/ChatStorage.sqlite` (plain SQLite, the iOS app's Core
  Data schema — `ZWACHATSESSION`, `ZWAMESSAGE`, `ZWAMEDIAITEM`, `ZWAGROUPMEMBER`; public forensic write-ups and
  KnugiHK's WhatsApp-Chat-Exporter; Full Disk Access covers another app's group container), from an APFS **clone** of
  the store and its `-wal` in a 0700 temp folder, every column only where the copy has it (`WhatsAppReader`). The list
  leaves status updates and channels out (`status@broadcast`, `@newsletter`); a chat's id is a hash of its JID and a
  group member's participant key a hash of the chat's and the member's JID, so no number reaches the bank. A ticked
  chat's rows carry the stanza id, time, direction, words, `ZMESSAGETYPE`, the member's key, `ZMETADATA` as base64 and
  the media item's title, file **name** and size — never `ZMEDIALOCALPATH`'s folders, a file's bytes, a vCard or
  coordinates. **Live from the tick:** ticking sets the chat's cursor to its newest row and the backend records
  `reads_from` and drops anything older (`before_start`); **Read history** is the person's ask — `history: true` opens
  the chat back to its first message on both sides. Every batch reads the rows past the `Z_PK` cursor; the first batch
  of a pass also re-reads, as a separate bounded read (newest first, at most 500), the already-posted rows of the last
  48 h (a delete for everyone rewrites its row in place; an unchanged row is a stager skip) — so a busy chat's window
  never crowds its new rows out (#502 review B1); the cursor moves past every row seen, and a full batch that left it
  where it was stops with "its newest messages couldn't be reached" rather than spinning. An @mention in any chat
  (stored as the number) is posted as that person's name, else "@someone"; the backend neutralises any left, and every
  chat writer's words (`episode_scrub.PHONE_WRITERS`: Messages, WhatsApp, Telegram, a saved picture, and a memory pasted from another AI app, owner 2026-12-03) pass a phone rule — `+`-prefixed,
  `@`-mention, `tel:`/`wa.me/`, a bracketed area code and the North American dotted form. **False negatives over lost
  words** (#502 re-check): the scrub runs before storage, so an unbracketed grouped number ("555 010 1234") and a bare
  digit run are left alone — the same shapes are timestamps, year lists, ranges, prices, SKUs, room lists and ids (ruling 55, behind its switch: the person's own number kept as a token, `storage.md`). FSEvents on the container, 3 s debounce,
  15 s floor; every read is `Task.detached`. The backend (`whatsapp_source` → `chat_live`): type 6 is a group
  event (skipped), 14 a delete for everyone (its place kept in `unsent_turns`, its words never), 4 and 5 a contact card
  and a location (named only), a media row an attachment named and described; a quoted reply is `ZMETADATA`'s
  top-level protobuf field 5 (a message key hashes the stanza id's first 16 characters, because the quoted id is stored
  truncated). Reactions and edits are accepted when posted (`reactions: [{target, member?, from_me, emoji, date}]`, a
  row's `edited`) but the reader does not post them yet: the desktop store's columns for them are not publicly
  documented, and the owner's container is never opened to find out. **`chat_live`** is the sitting engine every chat
  source after Messages shares — Messages' algorithm keyed by a `ChatSpec` (one episode per 3 h sitting,
  `<origin>:<conversation>:<first message>`, rebuilt from the episode itself), ticks in `sources/<source>.json`, the
  scrub under the source's writer, no model. Who is who: `user:` the person; a one-to-one chat's other side
  `speaker:<name>:` with a `correspondent` record (unknown until the person marks it, as Messages; the mark is
  `actor` on the settings PUT), so Stage 2 lands them on the same page whichever app they texted through; a group
  records `group: true` and `participants: [{key, marker, name?, kind}]` — the Messages group slice's shape (#499) —
  each member under their own `speaker:<label>:`, at most one `assistant`. `chat_live.CHAT_ORIGINS` is what "a texted
  conversation" means to every reader that asks (`inbox_tend`). **chats-ux-v2 (2026-10-29):** a chat with yourself
  (WhatsApp's "message yourself": its JID's account part matches one of the person's own identities in WhatsApp's
  shared preferences — `OwnJabberID`/`LastOwnJabberID` (phone JID) or `lid`/`lidd` (the linked identity, which a real
  install's self-chat carries) — read by the app, never posted; Messages' note to self: the chat's handle is the one
  Messages addressed from or an account login; Telegram's Saved Messages: Telegram's own `is_self`, ruling 47a's
  2026-10-29 amendment) posts `selfChat`; `@status`, `@lid.status`, `@newsletter` and `@broadcast` never list; `chat_live.cast_for` makes every line `user:`, writes
  no correspondent and no card, records `self_chat: true` and titles it "notes to yourself". A link-preview row
  (type 7) is words only. One row's optional field the backend cannot use no longer refuses the batch: words past 64k
  end in "…", a title or file name past 400 is clipped, a `ZMETADATA` blob past 16 KB is dropped (that row loses its
  reply link). The picker draws each chat's picture from `ZWAPROFILEPICTUREITEM` (a file inside the container only,
  ≤ 128 px, in memory) and a ticked one-to-one chat's is posted to the chat-photo store (`messages_photos`, now every
  chat source's). **Before a tick (owner 2026-11-05, ROR-110):** the owner asked for an unticked chat's picture and
  archived state in the picker, so the app reads them on this Mac at view time and holds them in memory only — never
  posted, and no picture is written to disk; WhatsApp's picture file is read once into memory, not held open. To read
  them the app does write one thing: a transient copy of the database in a private scratch folder, deleted when the
  read ends, the way the list has always worked. The list's only other
  reads are chat-list fields (`ZARCHIVED`, where the copy has it, places a row in an Archived group below the rest,
  tickable like any other), plus the one date the list already read for its order (`MAX(ZMESSAGEDATE)`, 2026-11-03: a
  date per chat, never a message's words; owner 2026-11-05 on this and the picker's reads: "it can read everything except contents of chats"). A picture is the file `ZWAPROFILEPICTUREITEM` names for the chat's own `ZJID` or its `.thumb`/`.jpg`
  sibling, read once per list load, and never a guess from a file's name (2026-11-05: `<creator>-<time>` can be a legacy
  group's, so a person's chat could wear a group's face). Measured on the owner's store, counts only: 509 of the 510 files
  in `Media/Profile` are named by a row, and the name matching found nothing rows do not. The person's own chat wears
  `Media/Profile/Photo.jpg`; a phone chat with no row of its own, the row of its `@lid` id, read once per list load from
  a transient copy of `ContactsV2.sqlite`'s `ZWAADDRESSBOOKCONTACT` (`ZWHATSAPPID`, `ZLID` only; missing means no
  bridge, a number holding two ids bridges neither); none
  draws `EntityPictureFallback`. A failed read keeps its "needs access" state, and no new permission is asked. The Sources list serves one row per chat for WhatsApp and Telegram too (`channel_items`). Measured on fixtures (2026-10-28): file change → posted,
  the app's read of a 20,000-row store plus the post, p95 9 ms over 20 (`WhatsAppReaderTests`); the backend's stage
  into a chat of 40 sittings, p95 11 ms over 30 (`test_chat_live`) — the 3 s debounce dominates.
  **What "up to date" means (2026-11-03, live).** The owner asked whether WhatsApp was still syncing: its row said
  "synced" four days back while Messages and Telegram said today. Read on a read-only copy of the live store (counts,
  ids and times only): one chat ticked (the person's own), 24 messages, its newest 6 days old and exactly the cursor;
  0 rows past it, 0 in the 48 h window; the 1,670 messages since were all in 43 unticked chats. The last post was the
  window's re-read of that newest message, 7 s before it left the 48 h window — so the reader was running and nothing
  new existed to read. The gap was in the words: a pass posts only rows it found, so the backend's `last_sync` is the
  last pass that posted (or re-posted inside the window), never the last check, and it is the same for Messages
  (`imessage`, posts only a pass with rows) and Telegram (`record_sync` only on a flush with messages). The app's two
  readers on this Mac now keep their last successful pass and the newest message in the ticked chats as their app's
  own store lists it (`ChatCheck`: `WhatsAppWatcher.check`, `MessagesWatcher.check`; in memory, cleared on a bank
  switch and when nothing is ticked), and the source page says "Connected · checked 2 min. ago · newest message
  Friday" (`SourcePageStatus.checked`, DR-58) in place of "last item <day>"; the Sources list's row counts the check
  as its last sync (`SourceCatalog.rows(checked:)`), and "What Cicada reads" adds when it reads and that a phone's
  message arrives once the app on this Mac has it. A reader that stopped now shows as an old "checked", not as a quiet
  chat. Telegram is the backend's own listener (push, `listening` in its status), so it has no pass to report; its
  page keeps "last item <day>". The backend's `last_sync` keeps its meaning (other readers and agents read it).
  **The reader heard its own copy (found verifying the above).** A pass clones `ChatStorage.sqlite` and its `-wal`
  (`FileManager.copyItem`, an APFS clone), and cloning a file raises an FSEvent on the source — `ItemCloned`, whose
  flags can also carry the file's recent `Modified`/`Created` history (measured 2026-11-03), so flags cannot tell it
  from a write. Every pass therefore ran the next one at the 15 s floor, forever, cloning the store and re-posting the
  48 h window each time: the scratch app posted 50 times in about 15 minutes with one message written, and a unit test
  on a real stream counted 30 posts in 3 s at a zero floor. (So the owner's `last_sync` kept moving for 48 h after the
  newest message, then stopped: consistent with the loop, and with nothing new.) A change event now runs a pass only
  when the store's or the `-wal`'s size or modification time moved since the last pass began
  (`WhatsAppReader.signature`; `WhatsAppReaderTests.testThePassesOwnCopyNeverRunsTheNextPass`: 1 post, then none until
  a write, which is read). Two edges (#578 review): a write that lands during a pass joins that pass's run, so when a
  pass ends with the signature moved since it began it runs once more (`testAWriteDuringAPassIsReadWhenThePassEnds`);
  a pass that failed (a refused post, the backend down) clears the signature, so the next change event retries it at
  the debounce and floor (`testAFailedPassIsRetriedOnTheNextEvent`). Messages opens `chat.db` in place and clones only the nickname store, at most hourly per
  chat, so it never looped; Telegram has no file watch.
- **Telegram chats the person ticks (ruling 47a and its amendment, 2026-10-28).** The backend's own client
  (`telegram_account`, `telegram_port`, network.md) listens while the person is connected; events wait in memory for
  1 s and are then staged per chat in the active bank (never the demo bank), under write admission, one `capture`
  commit per flush — only a one-to-one chat that is ticked in the bank AND has the person's dated consent
  confirmation (`consents.json`); anything else is dropped in memory. `telegram_source` → `chat_live`: a
  conversation id is `hash("telegram", peer id)`, a message key `hash(conversation, message id)` — no Telegram id in
  the bank. Telegram states whether an account is a bot: a bot's lines are `assistant:` (`correspondent.kind: agent`,
  `decided_by: source`), anyone else's `speaker:<name>:` (`person`, `source`). Edits replace words in place; deletes
  keep the place (a private chat's delete names only ids — the ticked chat holding them is found by key); a reaction
  change is Telegram's whole current set, one per listed reactor (Telegram names reactors only in small chats);
  forwards keep `forwarded_from`; service messages are skipped; media is named, a location or contact card never kept.
  Live from the tick (`reads_from`); history on ask reads the chat oldest first, 500 a batch, at most 20,000; a
  per-chat cursor (the newest message id, beside the session) catches up what arrived while the backend was down.
  Measured on a fake client (2026-10-28): update → staged and committed, p95 12 ms over 30 into a chat of 41 sittings
  (`test_telegram_chats`), the 1 s flush wait aside.
- **A chat Cicada follows on the person's yes (G251, owner 2026-11-30; `chat_follow`).** After a captured conversation lands
  (`awake_read.queue_follow`, a 30 s settle on the awake worker, never while Sleep runs; its own switch
  `CICADA_CHAT_FOLLOW`, off in the test suite), the person's own turns are read with no model: a sentence that names one
  chat source (WhatsApp, iMessage, Telegram) beside exactly one known person page — its full name, an alias, or a first
  name no other page has; never the owner's page, never a name two pages share, never two people in one sentence — or a
  pasted WhatsApp export (iOS `[d/m/y, time] Name:` or Android `d/m/y, time - Name:`) whose other sender is one. A
  hit asks nothing yet (owner 2026-12-21: a sentence about the past reads like one about now): it is kept as `noticed` and served apart (`noticed` on `GET /sources/chat-follow`), the app looks at that chat in its own list, and `POST /sources/chat-follow/{key}/live {live}` settles it (`settle_notice`). A chat with a message in the last 14 days is offered (or approved under "allow all"); a quiet or missing one is dropped as `quiet` without asking, and so is an unanswered question whose chat went quiet. A later mention looks again; a notice nobody looked at within 7 days is not offered. `POST …/{key}/earlier` opens a followed chat back to its first message on the person's click (WhatsApp, Messages). An
  offer raises one `chat_follow` inbox question per (source, page) — "Follow your chat with <name>?", names only (owner 2026-11-30, short on purpose: the title, one line "Last 2 weeks, then live", the sentence behind a "?" in `details` — "Cicada reads the last two weeks and new messages, for as long as you choose", for Telegram also that the other person agreed; the service is the logo's to say, so `chatSource` rides the item and no service word is in the title; served at read from the page's name and source, so a question raised before this wording is shown the same way; the long sentence stays nowhere). **For how long (owner 2026-11-30; like live-location sharing):** the options are the lengths `today` "Today", `week` "1 week", `month` "1 month", `always` "Always", `until` "Until a date", then `not_now` and `never`; the Yes button's title is the question's `yes_label` ("Follow", Telegram's "Follow, they agreed" so its consent stays explicit). `POST /inbox/{id}/resolve` takes those keys as `optionKey`; for `today` and `until` the app sends `answer` = an ISO-8601 end with the person's offset (the app knows their local end of day); `until` without a future end with an offset is a 400, `today` without one is now + 24 h, `week` is +7 days and `month` +30, computed by the backend, `always` has no end; the old `yes` (questions already in a bank) counts as `week`. The request keeps `duration` and `until` (null for always), carried onto the tick's `follow` record and served by `GET /sources/chat-follow`; "allow all" approvals get `week` and say so; a request from before the choice counts as a week from when it was allowed. `POST /sources/chat-follow/{key}/extend {duration, until?}` gives a following, approved or waiting request a new end by the same keys and rules (409 for any other state). The 14-day read-back is about the past and stays; the duration is the future. Not now is asked again after 7 days, Never never; Telegram has no "allow all". Answered only by the person in the app (`APP_ONLY_INBOX_KINDS`, `inbox_tend.NEVER`, `inbox_catchup.NEVER`; a relayed answer is 403), ordered with the sensitive review. Any later mention of a followed person, with or without a source word, moves its `last_mentioned` (no longer a stop rule). On approval the app, which holds the chat lists, matches the page's names (`names` on `GET /sources/chat-follow`) against its own list and posts the one chat (`POST /sources/chat-follow/{key}/chat`, or `…/unmatched` for none or several, for the person to pick). The backend ticks it with `follow: {key, page, since, reads_from, ticked_before, duration, until}` and reads back 14 days: `reads_from` on a WhatsApp or Telegram tick (never narrowing a chat the person had opened to its history), and the Messages ingest drops what is older than `follow.reads_from`. A Telegram follow must be one-to-one and carries the consent record the Telegram tick keeps. The hourly `chat_follow.scheduled_tend` ends a follow once its `until` has passed (`stopped_why: "ended"`; the time promised is the time kept: the old stop after a quiet week is gone), or once the person unticked the chat on its own page (`unticked`); `…/stop` is the person's Stop (`person`). A stop unticks only a chat the follow ticked, and what was read stays (owner 2026-11-30). The state is `sources/chat-follow.json` in the bank: page ids, source keys, chat hashes, times and enum words. Each write is committed as the person's, the detector's and the time's end as Cicada's.
- **Capture never writes into a demo bank** (G117's synthetic bank; G141 capture-side track). A bank
  is the demo when `<bank>/_bank.yaml` says `kind: demo` — written first by `demo_bank.populate` and
  committed as `cicada` — or, for a demo made before that file, when its `.git/config` carries the
  generator's identity; never by its name (`api/services/demo_guard.py`). While it is active: every
  POST/PUT under `/capture/` and `/sources/` answers **409** (one route dependency,
  `refuse_capture_into_demo`, and a test that fails for a new route that is neither gated nor named);
  the intake checks the bank it writes into, so `?bank=` into your own memory still works; the MCP
  write tools refuse with a sentence the agent relays; Telegram answers 200 with a reply saying
  nothing was saved; and the Stop hook saves the session into the real bank left most recently
  (`last_active_at`, stamped by `activate_bank`; the response says `bank` and `redirectedFrom`), or
  answers 409 when it cannot tell which — the next reply after switching back saves the whole
  session. A demo bank's Sleep consolidates its own made-up episodes, but its tail skips the
  connector, feed/calendar, link-backfill, paper and Wispr to-do steps (connector credentials are
  machine-global). The generator itself is never gated.

**Platform data exports (G71, 2026-10-09).** What the person saved, liked or favourited on a platform comes in
through that platform's own "download your data" archive, read locally — no hosted social API, so nothing passes
through a third party. One reader, `api/services/saved_exports.py`, serves every door: the app's drop (a `.zip`, or a
folder it walks file by file), `POST /sources/upload` (bytes only; the backend never opens a path) and
`cicada import <path>` (the CLI reads the path in the person's shell and runs the same reader in-process — so the
import needs no Mac app).
- **A walked folder obeys the zip's allow-list.** The app sends a walked file named by its path inside the dropped
  folder (`twitter-archive/data/like.js`), and the backend reads a filename with a folder part only when
  `is_save_list` says so, through `parse_member` — the zip's own reader (`saved_exports.is_member_name`). The app's
  walk is narrower than a single drop too (`IntakeRouter.isWalkedExportFile`): `.json`/`.zip` (the chat side reads
  them by content), Gemini's `MyActivity.html` and ChatGPT's `chat.html`, and otherwise only save lists — so LinkedIn's
  `Connections.csv`, X's `Your archive.html` or a message page never leaves the Mac. A `Connections.csv` dropped by
  itself is refused by name, pointing at its own door (LinkedIn → Connections, above).
- **What is read.** A member is opened only when its NAME is a known save list; everything else in the archive
  (messages, contacts, posts, search history) is counted and skipped unread, media is never opened, a member over
  64 MB is skipped with a warning, and the generic URL-list parsers a single dropped file may fall back to are never
  used inside an archive. Watch and browsing history are not saves (G69): read only with `include_history` — through
  every door, a single dropped `watch-history.json` or `.html` included — and otherwise left out with one warning
  (`history_warning`) and a count (`history_excluded` on the preview and the intake sniff), so the app's drop offers
  its **Include watch history** switch (2026-10-16; the CLI's `--include-history` and the API's
  `?include_history=true` are the other doors). Read, history is never a save: see *Watch history* below.

  | Platform | Files read | Kept |
  |---|---|---|
  | Instagram | `saved_posts.json`, `saved_collections.json`, `liked_posts.json` | link, account as title, save date, collection name (likes: folder `Liked posts`) |
  | TikTok | `user_data*.json` (any section wrapper) or the TXT lists (`Like List.txt`, `Favorite Videos.txt`) | link, date, `Likes`/`Favorites` |
  | YouTube (Takeout) | `playlists/*-videos.csv` (current and older layouts, `Watch later` included); `watch-history.json` or `.html` (Takeout's default) only on request | video, playlist name, added date; history as days (below) |
  | X archive | `data/like.js` (`bookmark.js` if an archive carries one) | the connector's own post URL, the post's text as title and stand-in description (scrubbed, never the person's note), no date (the archive has none), never fetched at import |
  | Reddit | `saved_posts.csv`, `saved_comments.csv`; since G232 `post_votes.csv` (only `direction` `up`) and `subscribed_subreddits.csv` | permalink (no title or date in the export); an upvote filed `Upvoted`, a joined community `Joined communities` at `www.reddit.com/r/<name>/` (never a `u_<name>` profile) — the connector's own folders, both index-only; a lone `post_votes.csv` dropped by itself is read by this reader first, never as saves |
  | Spotify | Extended streaming history, Account data's plays and `YourLibrary.json`; since G232 `Playlist<n>.json` | plays as days (*Listening history*); the library and each playlist's tracks and episodes as saved items, a playlist's entries filed under its name and dated the day each was added (`addedDate`), its description never read |
  | LinkedIn | a `Saved Items` CSV | link, saved date |
- **Identity and dedup.** One saved thing is one `url_index` row keyed by its normalized URL — the identity bookmarks,
  connectors, uploads and single saves already share — so an export never forks a link saved another way, and the
  shared stager (`episode_staging`) is not used: its `source_id` would be a second identity for the same link.
  The normalization (`media_ingestor.normalize_url`) is also one spelling of the link: an escape's hex in capitals, a
  needless escape read back, raw non-ASCII escaped, an international host in punycode (the query was already decoded).
  "Already saved" and "still on the list" both compare it, so a list showing a stored link in another spelling neither
  saves it again nor reads it as gone, and a save is on a list when the pass showed its record or its link
  (`unsaved_lists.look`). A row or a bookmark seen-set written before 2026-12-08 keeps its old hash and is found anyway:
  the index adds the identity as an `alias_of` row on load, and the bookmark sync reads the old hash as the new one.
  `RawItem.aliases` names other URLs of the same thing, indexed as `alias_of` rows (the papers shape every reader
  skips): the Reddit connector records a link post's permalink, so the export (permalinks only) and the connector
  (outbound links) dedupe in either order; a duplicate found under a new URL adds that URL as an alias. Within one
  archive a post found twice keeps the person's collection name over the platform default. A re-import writes nothing.
- **Size.** An upload takes up to `MAX_UPLOAD_ITEMS` (50,000) and imports `MAX_BATCH` (2,000) at a time
  (`ingest_chunked`), each slice committed alone; the preview warns past the cap, as Confirm refuses it. A slice is
  not atomic: interrupted, it can leave pages written before its `url_index` rows, which a re-import writes again.
- **Rails.** No model runs; the episode body is scrubbed as every media save is, and the X reader scrubs the post's
  words before they become a title; every `/sources/` POST answers 409 into a demo bank and `cicada import` exits 4.
- **Indexed, not consolidated (owner ruling 2026-10-18).** A save from a platform's saved list stays in Saved with its
  metadata (title, channel, playlist or collection, date, its media page) and its episode lands already read —
  `processed: true`, `processed_by: index` — so no model reads it, item by item or at all (*Indexed, not
  consolidated* below). The YouTube oEmbed lookup at import is unchanged: it is the person's own click (the drop,
  the upload, `cicada import`), so the unattended-fetch gate does not apply, and it is bounded — one call per new
  video (a duplicate is never looked up), 8 at a time, 5 s each, 2,000 per slice; Instagram, LinkedIn, Reddit and X
  rows are never fetched (walled, or `defer_enrich`), and Sleep's link reads skip YouTube and every walled host.
  Pinterest's export is a browse-your-content HTML archive with no stable structure, so Pinterest stays with its
  connector — and, since G232, the person's agent reading their Saved Pins in their browser (`saved_lists`; Pinterest
  documents no layout for its download, so no reader is written until a real one's member names have been seen).
- **The Reddit connector (G232).** Reads saved (folder `r/<sub>`, a bare save: indexed, ruling 62), upvoted (`Upvoted`) and joined communities (`Joined communities`), the last two index-only through
  `history_index.LIST_FOLDERS` like the export's rows. Reddit gives no save or upvote date, so none is set (ruling 39:
  `received_at` says when it came). Connect and the reads in `network.md`, "Connect Reddit".

**Watch history (G71, owner 2026-10-16: "my watch later videos from youtube and maybe also sync history").** YouTube's
API gives no one Watch later or watch history, so there are three doors, and they converge on one record.
- **Watch later is a save; history is experience.** Watch later rows are saves where saved videos go (`media_ingestor`,
  folder `Watch later`, origin `youtube-playlist`). History is aggregated, never dumped (G94): `watch_history` writes
  **one episode per platform per day** — `source_id` `watch-history:<platform>:<YYYY-MM-DD>`, `source: watch-history`,
  origin `youtube-history` (TikTok's browsing history, `tiktok-history`, rides the same writer), an id dated the day
  watched — listing that day's videos in order with their local times, titles and channels, through the one stager,
  **already read** (`processed_by: index`; *Indexed, not consolidated* below). Saved never sees a history row, and an
  import of years of history is that many days, which the preview says before Confirm ("N watched videos over D
  days"). Each month the history touches gets one more episode, its summary (`watch_history.rollup`, below).
- **Listening history (G32, 2026-10-29).** Spotify is export-only (ruling 47's table), so its way in is the person's
  own download, read member by member by `saved_exports` (`spotify_export`): Extended streaming history
  (`Streaming_History_Audio|Video_*.json`, every play, `ts` to the second, with URIs) and Account data
  (`StreamingHistory_music|podcast_*.json`, the last year, `endTime` to the minute, no URI; `YourLibrary.json`). Every
  other member (playlists, search queries, inferences, user data) is skipped unread by name. Plays become
  `listening_history` days — one episode per local day, `listening-history:spotify:<day>`, origin `spotify-history`,
  **index-only** like a watched day (`history_index.kind == "listening"`, ruling 30: never read by a model, never a
  mention, an agent asking by id gets one line saying what it is). A play's identity is its kind and name (case- and
  space-folded; never the creator — Account data names a track's own artist, Extended its album artist, so a
  compilation would double) and the minute it ended in UTC, looked up a minute either way and on the day either side
  (the local day moves with the Mac's time zone): the two downloads, one imported twice, or an import after a time-zone
  change never double a play — and two plays whose URIs differ are always two (an "Intro" by two artists; review of #528). A day's play rows live in `sources/listening/spotify/<day>.json`,
  committed with the day, never in the episode's frontmatter, which every cold start caches (a decade of plays there
  cost a cold scan 9.5 s and +300 MB; 0.34 s against 0.29 s without, after). Plays are always read (the
  person asked Spotify for exactly this; no door ever saves a play) and never count against the saves' import cap.
  **Spotify's Mac app, as it plays (2026-12-10, owner's ask of 2026-12-09).** The app listens to Spotify's own
  `com.spotify.client.PlaybackStateChanged` notification behind its own switch (`SpotifyListeningWatcher`, off until
  turned on; no permission, no network, no API) and `SpotifyPlayTracker` turns it into finished plays: from a track's
  start to the next track, a stop or a repeat, pauses left out, never longer than the track, an ad never and a play
  under 5 s not kept. Each is posted to `POST /sources/spotify/listening/sync` (≤ 500 a call;
  `listening_history.sync_mac`), which checks each row on its own (a time with an offset, within 30 days back and 10
  minutes ahead; a kind it keeps; a URI only for a track or an episode; at most 6 h) and records it through the same
  `record`, so a play the download brings later meets it by the same key. A play the backend did not take waits on the
  Mac, bound to the memory on screen when it ended (G183(d)), and is sent again.
  The library becomes saved items (origin `spotify-saved`, a saved list's index-only save, folders *Liked Songs*,
  *Saved albums*, *Saved podcasts*, *Saved episodes*) at `open.spotify.com/<type>/<id>` with `defer_enrich`: no
  Spotify page or API is ever asked. Every door that brings saved files (`/sources/upload`, `cicada import`) takes
  plays off the save path (`listening_history.split`) and commits their days alone (`user/listening_history`).

<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Capture: connected accounts, contacts and LinkedIn

  **Ruling 47 tier 2 — Notion live (`connectors/tier2.py`, 2026-10-29; Readwise, built beside it, was removed by owner direction 2026-11-03 — its origin still scrubs and draws its mark for a bank's earlier episodes).** A connected source's sync stages
  through `episode_staging` like every capture (no model, scrubbed, `connector: <id>` in the frontmatter) and commits
  only its paths as `user` (trigger `capture/<id>`), the staging and commit as one admitted transaction: while Sleep
  holds the pages it is refused, nothing is written and the cursor stays, so the next sync fetches the same items. The
  scheduled sync runs on the backend's scheduler (every 6 h), never in Sleep's tail. *Notion:* a shared page is `notion:<id>` — the export's
  key, so the live read rewrites an exported page in place — split by H2 like the export, dated when created, a row
  with its database's title and properties; trash tombstones; unsharing keeps the page as it was (origin
  `notion-api`). A page is the person's words only when Notion names the connection's owner and that user created
  it; otherwise `assistant` + `notion_by_other`, never the person's on a guess. A unit stored as someone else's
  (`assistant` or an export's `*_by_other`) is never moved back to `user` by any later tier-2 read. The first sync
  walks the whole history (Notion's own cursor, 150 pages a sync, "Reading your shared pages: N so far"); the
  high-water mark moves only when nothing older is left.
  **Notion keeps its place (A.4, G245).** A page keeps `notion_database` (its database's title), and `notion_path` +
  `notion_path_ids` (the parents it sits under, outermost first, the database last), read from the page's own
  `<ancestor-path>` block — nothing is fetched to name a parent, and on a **chosen** scope only parents inside what the
  person picked are kept (a teamspace page above the chosen root is dropped). The REST path files a row by its database
  alone. `FORMAT` 3 re-reads each page once to learn them: a page whose words did not move gets the three keys in frontmatter alone (`episode_staging.FILING_KEYS`, like `provider_project`), never re-queued. `notion-api` has a collections tree (`channel_items._notion_tree`:
  one unnamed account, folders by parent chain, `unfiled` counting pages read before their parents were kept) and lists by
  `notion_last_edited`, not the created day. Favourites and the Private/Shared split are not read. *The `<ancestor-path>`
  tag shape is the one the stripper already names; it is covered by a fixture, not yet seen against live Notion.*
  **Gmail (G155, `connectors/gmail.py` + `google_auth.py` + `mail_importance`, ruling 47 tier 2).** The mail worth remembering, read through the person's own Google sign-in (`network.md`, the Gmail row). One episode per thread, `gmail:<threadId>` (origin `gmail-api`, scrub writer `gmail`), holding only the messages `mail_importance.decide` keeps (his own, the threads he answered, and received mail addressed to him that is no list or robot and shows a sign it matters); the rest is counted by reason on the row and never stored, a thread with no kept message is never read in full. A message from one of his addresses (the account and its send-as aliases) is a `user:` turn, `assistant:` when it carries an agent's mark; every other sender is `speaker:<label>`; a quoted reply is cut so a line is stored once, under whoever wrote it. No model runs at capture; a scheduled sync is behind `CICADA_ALLOW_CONNECTOR_FETCH` and yields to Sleep like every tier-2 sync, and finishing the sign-in starts one read at once.
  **Google Calendar (G155, `connectors/google_calendar.py` + `calendar_twins`, ruling 47 tier 2).** The events on the calendars the person
  owns or edits, on the Google sign-in Gmail made (one more consent; `network.md`, the Google Calendar row). One episode per event,
  `google-calendar:<calendarId>:<eventId>` (origin `google-calendar`), a recurring series as its instances, the event's `htmlLink` its
  citable source. Body only, no turns: the title, times, place, organizer and attendees by name and the scrubbed, capped description
  are the calendar's record, never the person's words (`entity_resolver.CARD_REFUSED_SOURCES`, `inbox_tend._CALENDAR_ORIGINS` list it
  with `calendar-local`). A past event is dated its start (read on time), one ahead the day it was learned. A cancelled event or a
  declined invitation is tombstoned. The same event in Apple Calendar is never a second episode (`calendar_twins`: iCalUID + start; Google
  wins, the Mac's copy is not staged and an existing one is tombstoned). Scheduled and Sleep rules are Gmail's.
  **Google Docs (G155, `connectors/google_drive.py`, ruling 47 tier 2).** The Google Docs the person owns or edited in the last 90
  days, as text, on the same Google sign-in (`network.md`, the Google Docs row). One episode per document, `google-drive:<fileId>`
  (origin `google-drive`), rewritten in place when it changes and read as a revision of itself; trashed or removed documents are
  tombstoned. **Never the person's words:** the document is one `assistant:` turn when the signed-in account made the last change (the
  person or an agent working under their account, which the export cannot tell apart), `speaker:<label>` when someone else did; the rule
  Linear and ClickUp use, applied to the whole document. Docs only; a file's bytes are never downloaded.
  **GitHub (G230, `connectors/github.py` + `github_repos`).** Every sync reads both lists whole (no cursor; GitHub's
  numeric repository id is the key, so a rename or a transfer keeps its page). *A repository the person owns* is
  `github:owned:<id>` (origin `github-owned`): its name, description, language, topics and visibility, staged and
  **index-only** (`history_index.LIST_ORIGINS`, ruling 30's posture — a record GitHub keeps, never the person's words,
  never a model read, never a mention), dated when the repository was created. It makes **no page**: it is offered on
  the Sources row (ruling 36 D4 / 45 — a project is born only from the hook, the person's words or the person's act).
  One gone from a list read whole is tombstoned and kept; a list cut short at 60 pages (3,000 items) tombstones nothing.
  *A repository the person starred* is a save, like a bookmark: one `media` page (`media.kind: repository`) and one
  index-only save episode (origin `github-starred`) through `media_ingestor`'s write path, dated when it was starred; a
  github.com link already saved (a bookmark of it) becomes that page rather than a second one. The page and its
  episode are written in the same admitted transaction and commit as the episodes (`tier2.Batch.after`). A later sync
  rewrites the page's `github:` block only when GitHub's record changed (never for a star count or a push), and a
  repository no longer starred keeps its page with `starred: false` and the day it was seen gone, said on the row in
  words ("N repositories are no longer starred on GitHub; their pages stay"). Nothing a sync does deletes a page or an
  episode, and a sync never brings one back: a page the person merged away is followed to the page it became
  (`page_redirects`; a `media` winner is updated, any other kind left alone), and one removed with no redirect stays
  gone — only the person's own add makes it again. *A repository the person adds* by its link (`POST /sources/github/repos`, origin `github-added`) is a save
  they made on purpose: its episode is read by Sleep like any single link they save. Pages are quiet until mentioned
  (`quiet_pages`: import evidence only).
  Chrome's open tab groups (round 4, G160 first slice): the app reads the default profile's
  `Sessions/Session_<n>` (SNSS; only a clear version-3 file carrying its initial-state marker, never `Tabs_*`, never
  the encrypted directory; commands 25/27 and each member tab's current navigation — never the page state after its
  title) only after the person turns on its own switch (`cicada.browserWatch.enabled.chrome-tab-groups`); FSEvents on
  `Sessions/`, debounced 10 s and floored at 60 s, and a per-bank digest that never counts a fold.
  `POST /sources/tab-groups/sync` stages one snapshot episode per group keyed
  `tab-group:<browser>:<profile>:<saved guid | title+colour | session token>`, `http(s)` tabs only (query kept and
  scrubbed, fragment dropped), tombstoned per browser and profile, one `user` commit per sync (`capture/tab-groups`).
  macOS Contacts (G154): the app reads the address book through the Contacts framework after one prompt
  (`NSContactsUsageDescription`) and posts the whole book — names and booleans for which facts a card holds, a
  thumbnail ≤ 64 KB; never an address, a number or the notes field — to `POST /sources/contacts-local/sync`, on
  Connect, on launch when `currentHistoryToken` moved or a day passed, on `CNContactStoreDidChange` (debounced) and on
  a bank switch; an empty read is never posted. `contacts_local.py` matches exactly one `person` page by folded full
  name or alias and never creates one; matched facts become `sources:` entries `{ref: addressbook://<id>, kind: app,
  predicate, added_by: cicada}` the sync alone reconciles; the photo is cached at
  `$CICADA_HOME/pictures/<bank>/contacts/<id>.<jpg|png>` — `contacts_local.photo_path(bank, id, ext)`, the one path
  T-People's picture ladder reads — and marked `contacts_photo: {sha, ext}`; 409 while Sleep runs; one `user` commit
  per sync (`capture/contacts`).
  **Cards wait, and a card is matched on mention (owner ruling 2026-10-20).** A card that matches no page — and has a
  two-part name, so it ever could — is kept outside every bank in the people directory (`people_directory`, shared
  with the LinkedIn connections: `$CICADA_HOME/people/<bank>/contacts.json`, its thumbnails beside it in `contacts/`
  named by a hash of the card id; folder 0700, files 0600, written by a rename) with exactly what the app posted —
  names, which facts the card holds, the thumbnail — and nothing more; the bank gets nothing for it. Every sync
  rewrites the set whole, so an edited or deleted card leaves at once, thumbnail included; the response counts
  `waiting`. The address book's own "me" card (`CNContactStore.unifiedMeContact`, sent as `isMe` on that card only)
  goes to the owner's page whatever its name and never waits; with it present, a namesake card of the owner's page
  neither lands there nor waits. A waiting card promotes a person's first conversation mention on its own (*Entity
  promotion*); Sleep's engine-free tail matches the cards still waiting against the night's pages
  (`_rematch_contacts_safely` → `contacts_local.rematch`, right after the LinkedIn rematch; its own `cicada` commit,
  `sleep/contacts`; dirty pages skipped; undone on a failed commit; never the owner's page, never a demo bank), and a
  matched card stops waiting. Right after it, the tail's **Where to check** step (`_where_to_check_safely` →
  `source_proposals.propose`, ruling 36 D5, ruling 90) finds the profile links, own repositories and saved links already
  on the record, adopts the ones the record ties to the page beyond doubt and holds the rest quietly, asking nothing —
  engine-free, no fetch, its own `cicada` commit
  (`sleep/where-to-check`), dirty pages skipped, undone on a failed commit (`storage.md`, "Where to check"). Then
  **In short** (`_in_short_safely` → `in_short.run_tail`, ruling 48 part 5, 2026-10-29): pages with ≥ 400 words of
  article and ≥ 5 conversations in the last 30 days (by each conversation id's own day; a feed item or a watched day
  is none), busiest first, at most `in_short_per_run` (10; 0 is off), only when the article's hash changed, get 2–3
  sentences in `in_short:` on the engine the person's choice resolves to, at its small tier (haiku on the Claude plan),
  a scheduled run on a plan only through ruling 4b's switch; no qualifying page resolves no engine; a plan limit pauses
  it; one commit as the model (`In short <day>`); demo banks included (nothing comes from outside); skipped when the
  run stopped at the plan's limit. Measured on an owner-scale copy: 32 pages qualify, ~4.2k tokens in and 80–600 out
  per page, 2.6–4.5 s each; the candidate scan is 1.9–3.4 s. **Recording notes** (`_media_read_safely` → `media_read.run_tail`, ROR-117 3b, ruling
  68 (e)): the same slot and engine rules; an added file's `media` page whose words have not been read (`media.read.words`
  a hash of them; a transcript that changed is a new version) gets one call of the words from the start up to 30,000
  characters (whole passages, picture text beside the speech) and a small memory view chosen with no model (the owner's
  page; the pages the words' rarest repeated terms find, title and a line), at most `media_read_per_run` (5; 0 off), demo
  banks none. It writes `## Summary` ("Read from the first N minutes." when it stopped short) and, only when the
  sentence names a page the view showed, `## Why it matters`; a section is Sleep's only while empty or its own text (a
  hash in `media.read`), pinned fixes reapplied, `media.read.by` the contributor beside the transcriber. No claim,
  question, link or episode. A failed read is noted in `read.json` in the store (3 tries, 12 h apart); the click is
  `POST /files/{id}/read` (409 while Sleep runs). One commit as the model (`Recording notes <day>`). At haiku list price
  ($1 / $5 per million tokens) a one-hour recording is ~7,500 tokens of words plus ~900 of directions in and ~250 out:
  about $0.01. **Looks from saves** (`_save_looks_safely` → `save_looks.offer`, G191, owner 2026-12-05): before
  the model steps (it needs none, and runs past a plan limit), a link saved for its design or with a taste chip becomes
  a look from its stored preview (a phone picture: a 1,280 px copy, after the no-model `picture_check`), once (`storage.md`, "Looks from saves"); one commit as the person (`Looks from your
  saves <day>`, trigger `sleep/save-looks`), every file put back on a failed commit. **Look readings** (`_look_read_safely` → `design_reading.run_tail`, G196, owner 2026-12-05): the same
  slot, after the recording notes; each saved look read once for what it does to someone looking, the moves that do it,
  why and what it says, on the engine's main model, with its pictures when the engine takes them (ruling 68 (e) amended
  for Looks; `storage.md`, "Why a look works"); at most `look_read_per_run` (6); one commit as the model
  (`Look readings <day>`). **Suggested groups** (`_group_suggest_safely` → `group_suggest.run_tail`, G260 S6): the same
  slot, after the look readings, only with a model; when ≥ 150 saves have piled up with none of his groups (or he asked)
  Sleep reads a cluster-stratified sample of ~240 saves in his words (Looks as contact sheets to an engine that takes
  pictures) and keeps ONE suggestion outside the bank; it writes nothing to his groups and commits nothing (`storage.md`,
  "Sleep suggests groups"). **Sorting** (`_group_sort_safely` → `group_sort.run_tail`, G260 S7): the next step, outside
  the model block because its local vote (picture and words vectors, no model) runs on every exit; the engine's word vote
  (small tier, the person's engine, plan first, a plan limit a pause) only when a model may run; one `sort` action a night
  into the groups he has made, never one he has not accepted, his moves untouched; at most one new-group question
  (`storage.md`, "Sleep sorts his saves"). **Stopping Contacts forgets them (review of #391):** Disconnect, or the app finding
  access refused or taken away in System Settings, calls `DELETE /sources/contacts-local/waiting`, which deletes every
  bank's `contacts.json` and thumbnails (Contacts is app-wide; token-gated like every route; counts only), so no first
  mention and no tail rematch uses a card again; what matched pages already gained stays. LinkedIn's kept export has
  its own forget, `DELETE /sources/linkedin-connections` (this bank; *Forget kept connections* in the LinkedIn panel).
  **The page's faces are a second store, not a way into the first (owner 2026-11-04, `contacts_book`).** The waiting
  set keeps only what Sleep could match, so a page reading it can never show a one-part name. The app also sends every
  card's names and thumbnail, before the sync and best effort, to `PUT /sources/contacts-local/book`, kept at
  `$CICADA_HOME/people/<bank>/contacts-book/<scope>/` (never which facts a card holds, its id only hashed, never an
  organisation's name: a card with no personal name is kept nameless). `WaitingIndex`, `seed_page`, `rematch` and
  `waiting_status` never read it (`test_contacts_book.py`), so the match rules and the `waiting` count mean what they
  meant. `GET …/book` lists the cards, those with a page first; the link is read from the pages' `addressbook://`
  sources each time (one holding only a photo joins by name when exactly one card carries it), so a rematch or a removal
  shows at once. `GET …/book/{key}/photo` serves a thumbnail, `no-store`. It is the app's own read: the token's device
  picks the scope, so a client of a backend elsewhere reads only the book it posted; on a copy the routes are `local`,
  because the reader is here and not at the home. No tool, CLI row or `/v1` operation reaches it, and the remote
  listener has no such path. **The book's own state decides when it is posted (review of #602):** a sync posts it, and a
  launch with no sync due asks `GET …/book` and posts when the backend holds none or the last book it took is older than
  the address book (`ContactsReader.shouldPostBook`, its own token beside the sync's). A failed post is tried again 3
  times, a minute apart, then said in words; a refusal is final; a stopped reader asks nothing; a truly empty address book
  posts nothing. The forget removes every scope in every bank (`DELETE …/book` is the same forget, sent too
  because a copy forwards `/waiting` to the home); revoking a device removes its scope and stops a save already in
  flight (`.contacts-book-revoked`, scope hashes only); a demo bank takes and shows none. Few photos is true of the book: on the owner's Mac the store files hold at most 6 raw records with one, of 969
  raw records (count-only, 2026-11-04; size and format not measured).
  **The Contacts forget lands at once, even while Sleep runs (review of #393):** the app sends it once, so a 409 would
  keep a disconnected address book's cards. It deletes the set and then stamps a forget marker,
  `$CICADA_HOME/people/.contacts-forgotten` (ns), under the lock every save of the set takes. Every Sleep read of the
  set is stamped with its read time (`load_waiting` → `READ_AT`) and treats a set read before the marker as empty
  (`forgotten_since`): Stage 2's index matches nothing, Stage 5's `seed_page` seeds nothing, the tail's rematch writes
  no further page and never saves the set back, and a sync that read the book before the forget never saves its
  waiting cards. A sync sent before Disconnect but handled after the forget is dropped whole (409, nothing written):
  the app mints a connection id at each Connect, sends it with every sync and names it in the forget, and the
  marker keeps the last 32 ended ids (`connection_ended`; an older app sends none). Its admission class is
  `MARKED` (`test_write_admission_sites.py`). The LinkedIn forget is admitted
  (409 while Sleep holds the pages; its panel says so in words). The notes field is still never read. A bank's trash takes its people directory with
  it and a rename moves it (`people_directory.forget` / `rename`).
  LinkedIn connections (owner 2026-10-16: "extracting people profiles from my LinkedIn connections … would be nice";
  G154's pattern): the export's `Connections.csv` — or the export `.zip` carrying it — comes in only through its own
  door, the LinkedIn tile's **Connections** (`POST /sources/linkedin-connections/preview`, then `/import`; the app reads
  the file the person picked or dropped and posts its bytes, with the CSV's modification day as `?exported_on=`; a
  zip's member date otherwise; never a future day). The save-list importer still refuses it by name and now points
  here. `linkedin_people.py` reads LinkedIn's shape — notes above the header, First/Last Name, URL, Company, Position,
  Connected On (`04 Mar 2021`); a credential after a comma in Last Name is dropped; **the Email Address column is never
  read into anything** — and matches exactly one `person` page: first a page that already lists that profile link
  among its sources, else the folded full name (either order) or an alias; never the owner's page, never a page that
  names a *different* LinkedIn profile (the owner's page is known by its `owner: true` flag and by `resolve_observer`'s
  id), and two connections on one page (duplicate names) or one on two pages match
  neither. **It never creates a page.** A match gains its profile link as a source `{ref:
  https://www.linkedin.com/in/<slug>, kind: url, predicate: linkedin, added_by: cicada, match: name|alias|link}` (how it
  matched: the page's own name, only an alias, or a link the person or an identified agent already listed as their account; a link from before the
  field gets it at the next import or rematch) and three claims observed
  `external:linkedin` (`source_trust: external`, `authored_by: cicada`, `origin: linkedin/connections`, `reasoning`
  evidence — no episode holds an export): `works-at` (a `company` page's id when exactly one has that name, else the
  words), `role`, both `valid_from` the export's day, and `connected-on` (the day they connected). **Newest wins:**
  Cicada's own LinkedIn claims for a predicate are one dated line — a newer export (or a profile the person's agent
  read, `mcp.md`) with a different value closes the current one (`valid_to`, `superseded_by`); an older export, the
  same value, or a re-import writes nothing. No other claim on the page is touched. A link the person removed
  (`sources_removed`, matched by the profile's slug in any spelling of the link, under any predicate) is never re-added and that connection writes nothing more on that page — the person said it is
  not them. Everything text-shaped is scrubbed (writer `linkedin-connections`). One `user` commit per import
  (`capture/linkedin-connections`), 409 while Sleep runs and into a demo bank (the preview too), 413 past 32 MB.
  **The directory:** every connection (names, link, company, position, day connected — no email) is kept outside every
  bank at `$CICADA_HOME/people/<bank>/linkedin-connections.json` (`people_directory`, beside Contacts' waiting cards; 0600; an older export never replaces a newer one;
  the folder goes when its bank is moved to the trash and follows a rename, so a new bank of the same name inherits
  nothing;
  `GET /sources/linkedin-connections` gives its day and size, never a name; **the one route that names them is
  `GET /sources/linkedin-connections/list`**, below), and Sleep's engine-free tail matches it
  against the night's pages (`_rematch_linkedin_safely`, after source links, before any poll; its own `cicada` commit,
  `sleep/linkedin-connections`, dirty pages skipped, undone on a failed commit; never in a demo bank) — so a person who gets a page later
  gains their link and facts then, and nothing is ever said about anyone without one. Nothing is fetched: the link is
  where to look the person up; the profile-photo rung may use it only once the person takes the source (its own
  off-by-default gate, `person_photo`, unchanged).
  **The way in without a file, and the date (G245, ruling 78 (c), owner 2026-11-24: "who i have connected with and in
  chronological order which to me is super important").** The person's own agent opens LinkedIn's connections page
  (sorted by recently added) in their own signed-in browser and records `{name, profile_url, headline, connected}` per row
  (`cicada_record_saved_list`, platform `linkedin-connections`, base `linkedin`, off until turned on, the connections page only —
  never a profile, never the contact-info overlay, no email field; `mcp.md`). `linkedin_people.record_read` **merges** the rows
  into the directory above by profile link: it never deletes a row, never moves `exported_on` (an export's own day; a read keeps
  `read_on` beside it, and the tail's day is `exported_on`, else `read_on`), keeps the finer day, and keeps a row only a read knows
  through a later export (`src: read`). `connected` is an ISO day when the page shows one, else the page's own words
  ("3 weeks ago"), from which `parse_connected` stores a **day and a precision** (`day` · `week` · `month`; a year is
  counted to the month) computed from the day it was read — nothing relative is stored; words it does not read (another
  language) leave the row undated, and the reply says how many. The `headline` is kept as the page showed it (never split into a
  company and a position, so a read writes no `works-at` or `role`; only the export's columns do), and a `connected-on` claim for
  a week or month precision says "around <day> (known to the week)". No model reads it. **The list the app draws:**
  `GET /sources/linkedin-connections/list` (`query`, `since`, `until`, `offset`, `limit` ≤ 200) — newest first, each row's name,
  headline, link, day, precision and **the matched page's id when there is exactly one** (one page index per request, the same
  rules as the tail below), an ETag that is a digest of the body (not a Store domain: the app caches it in memory). **This
  amends "the directory's API gives its day and size, never a name" for this one route:** local API only (absent from `/mcp`,
  `/v1` and every remote door), 409 on a demo bank, nothing written, wiped by `DELETE /sources/linkedin-connections` and by
  trashing the bank. On a copy it answers from that computer's own directory and is not in `GET_FROM_HOME`, as the Contacts
  page's book (`contacts_book`); the home's reads reach it through the tool's `replica: home` row. The stream
  `linkedin.connections` in `GET /sources/streams` counts the directory. **A row with no profile link is never keyed or
  merged with another** (`Connection.dup` numbers same-name ones, so two stay two and the same-name refusal fires on a re-import);
  such a row and a later read of one person with a link become one connection only when it can be told safely — the one
  name in the directory, the same connected day to the day, the read the agent's — else they stay two. `imported_at` is the
  day of the latest export's import (a read never moves it).
  **The person gets the page, never the connection (owner 2026-11-24: "a linkedin connection doesnt need a page just for
  the sake of having a page, the person is what gets a page"; ruling 78 (f) withdrawn).** A connection alone never makes a
  page: the import, the list and the tail make none (the 2+ conversations, exchanges and link rungs are untouched). What
  makes one is **the person's own full-name mention** — the next paragraph. What changed first was *when the match lands*: `linkedin_people.Attacher` attaches the kept connection that matches
  the person **in the write that births their page** — Sleep's Stage 5 create (`conflict_resolver.apply_changes`, one
  instance per batch, the directory and the page index read once, every page born since added so two pages of one name
  born in one batch see each other) and a **local** agent's first claim about a new person (`agentic_write._ensure_subject_page`;
  a remote caller's never does — its page's making would tell it whether a guessed name is one of the person's connections,
  and the night's tail attaches it) —
  not at the night's tail, which still catches a page made some other way (by hand, a split, a page dirty at the tail).
  The link is a `sources:` entry exactly as the tail writes it, with `works-at` / `role` (an export's columns) and
  `connected-on` as dated claims observed `external:linkedin`. So **one person across the two directories** needs no new
  rule: a waiting Contacts card and a waiting connection with the same full name are the same lead — the card's existing
  promotion (the person's own full-name words, exactly one card) makes the page under the card's name, and the page is
  born with the card's sources and the connection's link; a held name in the pending store that equals exactly one
  connection's full name carries nothing into the bank while it waits, and its page, when a second conversation or the
  usual bar births it, is born with the link. **Never the wrong person (`_hits`):** a name-only match is refused — written
  nowhere, counted (`Report.doubted` for a doubt, `ambiguous` for two) and never named — when the bank holds a same-name
  doubt for that name (`same_name_doubts`: a doubted pair or a flagged one; a page's names and a held line's own name
  count), when two connections or two pages share it (a page born the same name as one already there counts), or when the
  page names a different profile; a link the person or an identified agent listed (`match: link`) is not a name-only match.
  **One full-name mention is enough for a page (owner 2026-11-24, asked whether one mention of a connection with no
  Contacts card suffices: "yes it should be enough").** A `person` mention the person made in their own words
  (`named_by_person`, in a conversation) whose name or an alias is exactly one **waiting** connection's given + family
  name, either order, with the full name standing in one of the person's own marked turns, makes the page that night
  (`entity_resolver._connection_for`, beside `_card_for`; only when the usual rules and a card or number card did not
  already promote it). Every refusal of the Contacts rule holds: never the owner's name or a self-reference, a relation-only
  mention, a name two rows share (two links, or two rows with no link told apart only by `dup`), a name under a same-name
  doubt, a name an existing person page holds (or a name a waiting Contacts card also carries: that card's rule decides and
  the page is born with both, as above), an agent's reply, a relayed turn, a save, a tab group, a calendar entry or a feed
  item. A link pasted in a turn is blanked first: a profile's slug is the name spelled, never said. "Waiting" is read by
  `linkedin_people.waiting_connections` over `arrivals` (the bank's own pages, its doubts and the owner's names): a name is
  offered only when every kept row of it waits. The page is born under the connection's name (the said form kept as an
  alias; a second spelling in one batch joins it), and Stage 5 attaches the connection **in the same write, its link only
  proposed** (`Attacher.attach(how=MATCH_ALIAS)`: `match: alias`, `proposed: true`, held quietly — ruling 90; never adopted on the alias alone): a
  connection list is far larger than an address book, so the name alone makes no photo request (`person_photo.is_own_account`
  is false for it), never reads as "from their connections", and the night's rematch keeps it a proposal until the person
  takes it. The proposal is no acquaintance for ruling 44's public-figure test (`web_context.known_personally` reads
  conversations from a personal channel and relations, not a page's `sources:`). The Stage 2 guards that read the pages'
  names and each episode's kind now run when either a card **or a connection** waits (a bank with connections and no waiting
  card once read an empty set). **The person's own notes (the coordinator's reading of the owner's example, 2026-11-24 —
  "wrote some in Apple Notes" — not his ruling):** for a connection only, a full name standing as whole words in the person's
  own Apple Notes or Notion note counts too (`CONNECTION_NAMED_IN_OWN_NOTES`, `_said_in_own_note`; one line to turn off): the
  folder is a filing label and blanked, a locked note (`locked_note`, a stub, `Locked note`), an agent's saved note, a
  shared Notion row (`notion_by_other`), a save or a clipped page (`authorship.is_saved`) never count, and a note cannot be
  told from text pasted into it. The Contacts rule is untouched: a note never promotes a card. A connection nobody mentioned
  makes nothing.
  The tail, the export's import and the list's matched page apply the same rules. A link the person removed
  (`sources_removed`) stays removed at birth too. Not built: pages for pages made by hand reach their connection only at
  the night's tail; a split page (a doubt by definition) is refused.

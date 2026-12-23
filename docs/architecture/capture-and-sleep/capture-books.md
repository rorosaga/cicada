<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Capture: renames, books and memory from another app

#### A rename at the source (ROR-122, ruling 69)

One module, `source_names`, holds the rule; each source that owns a page calls it inside the write it already makes, under
its own admission, page lock and commit (the module touches no file). `apply(fm, door, name, day=, was=, door_was=)`
returns `baseline`, `same`, `rename` (name changed, the old one an alias) or `kept` (the person's name stands, the
source's new one an alias). The frontmatter keeps `names_seen` (door -> the name it last reported), `name_source` (the
door, name and day a source last wrote the page's `name`) and, from the person, `name_by` (`project_ownership.apply_header`:
the app's and the agent door's rename). A removed alias (`aliases_removed`) is never re-added (`page_edits.keep_aliases`).

| Source | A rename before | After |
|---|---|---|
| Apple Books, Goodreads, scans (`books`) | the first real title stayed; the new spelling became an alias only | `ensure_page` queues the door's changed title (`BookIndex.renames`); `apply_renames` applies it after the person's own commit and commits it as `cicada` (`books/rename`); two doors: the one that last changed wins |
| GitHub repositories (`github_repos.upsert`) | the `github:` block followed, the page name stayed | the page found by GitHub's id takes the new `owner/name`, the old one an alias, in the sync's one commit |
| Added files, Voice Memos (`media_pages`, `media_files`) | a store rename with the same bytes was `unchanged` and never reached the page | the name alone is kept (the words stay), the next page sync renames the page; the Mac posts a `nameOnly` row, only for a recording it actually posted and whose title changed (`VoiceMemosReader.renamed`); the backend takes the name of a kept item and never its words or frames, and writes nothing for one it never kept. A page made before the rule (no `name_source`, no `names_seen`) records a baseline only when its name is the store's title (one `cicada` commit per chunk, once); any other name is the person's and is never renamed over |
| RSS, Substack feeds (`feed_registry.note_feed_title`) | the title filled once and never moved | the channel's newest title replaces it; the old one stays in `aka` |
| Notes, Calendar, Reminders, Linear, Notion, chats, transcript folders (episodes) | the title followed only when the body changed | `episode_staging` also shows a changed title when no word moved: frontmatter only, not re-queued, nothing a revision |

Not built: a project's name from its repository (the person's, ruling 56).
**Apple Books file entries (app-fixes-1109):** a file the person added to Apple Books has no store metadata — its title is the file name (dashes or underscores, no spaces, cut at 32 characters by Apple, observed on one title) and its author the literal `UnknownAuthor`. `apple_books.clean_title` makes the name words, drops the extension and a final word cut at the limit (a title with spaces is left alone); `clean_author` makes Apple's placeholders no author. Both run where the record is built, so a re-sync rewrites the record and the page's title follows by ruling 69. With no author, ruling 71's exact lookup cannot match and is not guessed; the page says so in words (`bookNoAuthor`).

#### Books: a scanned ISBN, Apple Books, a Goodreads export (G39, G233, 2026-11-04)

**A title finds the book (ruling 71, 2026-11-06).** `book_jobs.lookup_waiting` also asks about `books.title_candidates`: a
page from Apple Books or Goodreads with no ISBN, a real title, an author, no description and no "not this book". One
Open Library search (title and first author only, behind the connector gate, one request a second) per candidate, cached
outside every bank under `title:<hash>` in the ISBN cache; a match is one exact-normalised title and every page author on
exactly one work (`book_lookup.confident_match`), then the normal ISBN lookup fills the description. `books.apply_title_matches`
writes description, year, pages, publisher, subjects and a cover id (never title, authors or ISBNs) and marks `book.title_match`;
`POST /entities/{id}/book/not-this-book` takes it back for good. `GET /sources/books/backfill-plan` is a counts-only dry run.
**Google Books is the second catalogue (2026-11-08, owner "Yes setup Google book").** Open Library stays first: only a title
Open Library has *answered* and left with no description (no match, or a match whose record holds none) is asked, once, of
Google Books' volumes search (`book_lookup.match_google`: `intitle:"<title>" inauthor:"<first author>"`, nothing else, the same
one-a-second pacer and the same connector gate). **Only with the person's own key (owner 2026-11-08: "Make sure the Google books
stuff is free, and make it being your own key, and an optional source in settings").** Cicada ships no key and sends no keyless
request, ever — the ISBN lookup's Google fallback included: `book_lookup.google_enabled()` is false without a saved key, `_get`
refuses any `www.googleapis.com` request then, and an Open Library 404 alone is the ISBN's verdict. The key is
`CICADA_GOOGLE_BOOKS_KEY` in `secrets.env` (0600), in `CONNECTOR_SECRET_ENV` (stripped from every engine child), put on the
request only at the fetch (`_signed`: Google takes `key=`), never in a URL a caller holds, a cache entry, a log or a route's
answer. **It is an optional source in Sources → Reading** (`google_books_key`, `GET|PUT|DELETE /sources/google-books`; the app
is one client): off by default, it says what it does and that it is free, links to where a key is made, takes the key in a
field and removes it in one click. Save makes one read-only request (`volumes?q=isbn:…&fields=totalItems`) and keeps the key
only if Google accepts it; a refused one is a 422 whose `detail` is the fix. A 429, a 403 or a 400 about the key during a run
stops the run and is remembered as an enum and a time (`$CICADA_HOME/google-books.json`, never a body) so Settings says the
exact fix beside the field (`PROBLEM_WORDS`); a later good answer clears it. **Free:** Google's Books docs name no price and no
billing step for a public search with a key (a key identifies the person's project and its quota) and publish no daily figure, so
the copy claims none; the cap is Google's, and a closed quota only stops Cicada's run. The same rule: a volume's exact normalised title and an
author of the page, holding a description (`google_match`: authors exactly the page's first, then the fuller description, Google's
order last); cached outside every bank, the answer under `gtitle:<hash>` and the volume's record under `gb:<id>`; a 429 stops
the run and backs the title off. `books.apply_google_matches` writes the description (`description_source: googlebooks`, the
boxed paragraph "From Google Books, saved <day>") and the fields the page lacks, marked `book.title_match` (`source: googlebooks`,
or `google` beside Open Library's own marker); *Not this book* takes it all back. Not built: the one bounded Sleep read of a description (ruling 71 (a)); a tiebreak among duplicate work records (14 of 40
public titles were held back as ambiguous).

Three doors, one writer. Each door stages episodes through `episode_staging` (scrub, one id rule, both dates, the demo
gate); `books.apply_pending` turns every pending book episode into a page and claims with no model, inside the bank's
write admission from a route (`book_jobs.apply_admitted`) or inside Sleep's window from the tail
(`sleep_cycle._resolve_books_safely`, after the paper step). An episode is pending until its `book_applied` stamp equals
its `content_hash`, so the queue is derived from the bank — a move or a restore loses nothing.

- **A scan** — `POST /capture/isbn` `{isbn, status?, id?}` (`api/routers/books.py`). **The phone's contract; keep it
  stable**: `isbn` is the scanned EAN-13 (an ISBN-10 or hyphens are accepted), `status` one of `reading`, `finished`,
  `want`, `not_started` or absent (a scan with no tap says nothing about reading), `id` the client's own id;
  `Idempotency-Key` makes a resend the first answer (kept 8 days, `idempotency.LONG_ROUTES`, the outbox rule). Answers
  `{status: created|updated|unchanged, episodeId, isbn, book: "waiting"}`; 422 for a number that is not a book's. A
  capture-only phone may call it (`auth.CAPTURE_ROUTES`); on a replica it is `capture` (waits in the outbox). The
  episode (`origin: book-scan`, `processed_by: parser`, nothing in it for a model) holds `**Status:** <words>` and
  `**ISBN:**` lines: the person's act, so its spans are `user`. The lookup and the page follow in the background at the
  home (`book_jobs.schedule`). The scan's episode is committed with its page, like a note's is not.
  **What a scan became** (ROR-116): `GET /sources/books/scans/{episodeId}` answers `{state: waiting}` until the number
  resolves, then `{state: added, entityId, name, existing}` — `existing` when the page was there before this scan
  (`books.scan_result`; the Mac's Add reads it a few times, the phone ignores it).
- **One page per work, whichever door** (ROR-116, owner 2026-11-05: "it has to have some overlap with potential books from
  ibooks"; amends review of #600 B1). An identifier first (`BookIndex.find`: any ISBN, the work id, the source's own id).
  Only when none matches, **exactly the same words** (`BookIndex.find_words`): the title (or title + subtitle, or a
  source's own spelling kept as an alias) and the author names as a set, each with case, accents and punctuation set
  aside (`norm_words`) — nothing else: no prefix ("Dune" is not "Dune: House Atreides"), no article, no series note, no
  likeness. **Exactly one** page holding both joins it; an Apple Books entry (one in 284 carries an ISBN) and a scan of
  the same work are one page in either order, and so are two editions with no shared identifier. Anything less sure —
  two pages holding the title and authors, or one page's title with an author a side lacks or only partly shares — never
  joins: the record keeps its own page and `books._ask_same_book` files one "Is A the same as B?" per candidate (≤ 3,
  `role_people.ask_same`, answered by folding one page into the other, `merge_rejections` respected). The same title by
  other authors is a different book and asks nothing. A page keeps its marks, status records and history through a join
  (a join only adds identifiers, aliases and the source's id). Pages made before this are not swept: two that already exist
  stay two. A page records its doors (`book.doors`: `apple-books`, `goodreads`, `book-scan`) and `GET
  /entities/{id}/book-status` answers `ways` (`books.ways_in`: "Apple Books", "Goodreads", "Scanned"; an older page is
  known by its Apple Books and Goodreads ids), which the page's status line shows when there is more than one.
- **The lookup** (`book_lookup`, home only): Open Library's `/isbn/<isbn>.json`, `/authors/<id>.json` (≤ 3, from the edition,
  else the work's), `/works/<id>.json` (a description, subjects), and Google Books `volumes?q=isbn:` (only with the person's own key, 2026-11-08) whenever one still lacks
  an author, description, publisher, page count or year (**merged**: Open Library's value kept, Google Books fills the rest;
  alone when Open Library has no edition). **A page is worth opening (G233, 2026-11-05):** the answer carries `description`
  (the source's own words, capped at 700 characters at a sentence end — a blurb, not the publisher's page — never a model's),
  `description_source`/`description_url`, `publisher` and ≤ 4 `subjects` (a machine tag, anything with `_`, `:` or `=`, is dropped in `book_lookup`, and again on a cached answer); a cached answer carries `v: 2` and an older hit is
  asked again **once** (`book_lookup.stale`, via `books.waiting_isbns`, same pacing, cache and gate; a failure backs off and
  keeps the old answer, a miss never erases it). The page's article is the description under its source and the day saved
  (`## Summary`, then "From [Open Library](link), saved <day>", ruling 44's shape); with none the article is empty — the
  `<Title> — a book.` line is gone from every writer (`books._book_prose`, which also clears it from older pages and never
  touches words a person or agent wrote). The pages it enriches from the cache and the cover stamps are **Cicada's own rewrites**: `apply_pending` returns them as `cicada_paths`, committed alone under `cicada` (`books/enrich`), never in the commit of a scan, sync or import; the Sleep tail commits them with the rest. `book.publisher`/`subjects` fill once; a person's title is never replaced.
  `GET /entities/{id}/book` serves the head's facts and the ways in (`ways`: Apple Books, Goodreads, Scanned with the scan's
  day, from `book.doors` and the episode); `GET /sources/books/scans/{id}` adds `authors` and `cover`. A scan episode is in
  no search index and its list row, while the number waits, reads "Looking it up…" and opens nothing: the book is the item.
  Requests: one a second, a redirect hop paced like any request, the pacer shared
  across runs (Open Library's unidentified rate, read 2026-11-04), the ToS
  rail's 4 s / 512 KB / no cookies / ≤ 3 redirects, `net_guard` on every hop, a User-Agent naming the software and no
  person. Behind `CICADA_ALLOW_CONNECTOR_FETCH` on both callers (the background job after a scan and the tail): off,
  the scan waits (`GET /sources/books` counts it as `waiting`). Every answer is cached outside every bank
  (`$CICADA_HOME/books/isbn_cache.json`): a current hit is never asked again; a definite miss (Open Library 404 and zero
  Google results) makes a placeholder page ("Book with ISBN …") and is asked again after 30 days, the page upgraded in
  place; no answer backs off 10 min → 1 h → 6 h → a day and makes no page. At most 30 numbers a run.
- **Apple Books** (`apple_books`; the app's `AppleBooksReader`). Turned on by the person (Sources → Reading →
  Apple Books; `PUT /sources/apple-books/settings`, a sync while off is 409). A folder or store macOS refuses is
  `BrowserFileError.notReadable`, the Full Disk Access sentence with its button, never "Open Apple Books once"; only an
  absent folder reads as not installed (ROR-41). The APP copies the two stores with their
  `-wal`/`-shm` into a temporary folder, folds the WAL into the copy and reads it read-only — paths and columns in
  `apple_books`' docstring, read on macOS 27.2: `~/Library/Containers/com.apple.iBooksX/Data/Documents/BKLibrary/
  BKLibrary-1-<version>.sqlite` (`ZBKLIBRARYASSET`) and `…/AEAnnotation/AEAnnotation_v<version>_local.sqlite`
  (`ZAEANNOTATION`, type 2 = highlight; bookmarks and the reading position never read). It posts only books whose
  status, dates or highlights changed since this memory accepted them (a fingerprint per asset; progress alone is no
  change) — the incremental re-sync. One episode per book (`apple-books:<asset id>`), a saved record (`authorship`:
  `apple-books` is a saving door): the status line and each highlight (a `## Highlight, <day>` section, quoted) are
  the book's words (`page`), the person's note under it a `## User note` section (`user`). Highlights are ordered by
  when they were made, so new ones append, and the episode's `timestamp` follows the newest highlight (`redate`).
  **Status from Apple Books' own state, never invented** (owner 2026-11-04): finished (`ZISFINISHED`, on
  `ZDATEFINISHED`), else reading (progress above 0, on the last open), else not started (on the day it entered the
  library). Only a finish with `ZDATEFINISHED` is also a dated "Finished reading" happening; Apple Books keeps no day a
  reading began, so a reading or an undated finish is a status record only (review of #600, B2). One book is trimmed on
  its own — the oldest 3,000 highlights, each cut at 4,000 characters, the body at 400k — so it never refuses the
  rest of its request. **Never silent** (re-check of #600): the body ends with one `**Not kept:**` line (no count, so a
  later highlight does not re-queue the book), the record keeps `trimmed`, the sync answers `trimmed` and
  `trimmedBooks` (asset id → count), and the Apple Books page's line says "N highlights past a book's limit not kept". The
  oldest are kept rather than a rolling window: rolling would drop the earliest highlights on every sync, and Sleep
  reads a removal as the source withdrawing what it said. A book with a highlight or a note is queued for Sleep; a library entry with neither lands read
  (`processed_by: index`).
- **Goodreads** (`goodreads_export`). Its public API stopped issuing keys in December 2020 and its pages are walled, so
  the way in is the member's own "Export Library" CSV, picked in the app (`POST /sources/goodreads/preview` counts,
  `/import` stages). Shelves: `read` → finished (on Date Read, else Date Added), `currently-reading` → reading,
  `to-read` → want (a happening only for a finish with a Date Read); a custom exclusive shelf records no status; a 1–5 rating is a `rated` claim. One episode per row
  (`goodreads:<Book Id>`, a saved record); only a row with the person's review or private notes (`## User note`) is
  queued for Sleep. Nothing is read from the Goodreads site.
- **An agent's add (2026-11-06, `cicada_add_book`; `mcp.md`).** The fourth way in: an agent the person asked adds a book by the
  ISBN it found, through the scan's episode and writer with `book.by` = the harness, no status and no model. The page's
  way in reads "Added by <agent>" by the scan's harness, else "Added by an unknown agent" (`books.agent_words`, ruling 106) unless the person also scanned it; a book already on a page is
  joined by identifier like any scan.
- **A door's list** (`channel_items`): `GET /sources/channels/{apple-books|goodreads|book-scan}/items` is that door's
  books, one row each, a `page` row once it has its book page (a book has no saved link, so a click opens the page).

**What the person marked is kept word for word (ruling 64, ROR-95, `book_marks`).** Each `## Highlight` and `## User note`
section of a book's record is a claim on its page, written at the door by `apply` with no model: `highlighted` (the book's
words, a `page` span) and `noted` (the person's, a `user` span), id from the page, predicate and words, `valid_from` the
highlight's day, `origin: book`, `authored_by: user`. `claims.is_mark` is the one test (predicate and origin, so a model
writing the word is not one). The writer makes the page match the body: a span follows when a status line or an earlier
section moves it, a passage gone from the record closes (`valid_to`, unless another door's record holds it), comes back
open if marked again, and one the person took back (`retracts`) is never rewritten; a re-sync reopens neither recovered
history (`claims.is_recovered_history`, G148) nor a mark a successor closed. `episode_revision` never closes one.
Its stamp is `book_marks:` beside `book_applied`, so a record applied before this gets its marks with no second status; a
page merged away since sends them to the page it became (`page_redirects`), and a record with no page left is stamped, not
retried. A changed record follows the page it was last applied to the same way when no book holds its identities
(`books.ensure_page`, `was`), copying them onto a winner that is a book; any other page holds what the record says and is
never turned into one. A claim keeps its id through a merge and the id came from the old page's, so mark, status and rating
writers also look under the ids that became this page (`page_redirects.former_ids`): nothing is said twice, what was taken
back stays taken back, and a passage both pages held becomes one open mark on the next apply of either record. A big book spills into its ledger. What the detector flags is written as `[held back: <kind>]`, the record untouched; a
saved record's own sections (`evidence.PERSON_SECTIONS`) are now read by `sensitive_text.find`, a passage still not.
- **Drawn from the claims, derived on read:** the `marks` block of `page_blocks` (`blocks-4`), each note under its passage,
  at most 500 with the total, the card's `PageMarks`, an agent's `include=["marks"]`. Search and recall reach them through
  the claim leg, so a passage's own words find its book. Never a belief sentence (`page_citations`), never quoted in the
  "why it matters" line (a count: "you marked 3 passages in it").
- **Gated like the person's own words** (`is_persons_words`). A caller without `sources` gets counts and days: the block
  masked, the page text masked (`masked_page`), a split preview's rows masked (`split_plan(own_words=)`), perspective and
  Ask without them (`_HIDE_MARKS`). The first three hold for every claim in the person's own words, a Log entry too;
  `test_a_caller_without_sources_reads_none_of_their_words_through_any_remote_tool` calls every tool in the remote table,
  and a new tool fails it until it is aimed at such a page.
- **No model that writes a page reads one:** the article writer's inputs and `material` (`entity_article.build`), the
  orientation's `current_claims` (`entity_orientation.context`), and a removed passage in a revision (`changes_of`, a note
  still counts). Conflict checks, Stage 2 and the merge read prose with the fence stripped. The catch-up chat's belief lines
  leave them out too, and the Beliefs list (`GET /claims`), since the page's block draws them. Read on purpose: Ask, for the
  person, and the settling agent, whose only output is a quote checked on a fetched page (ruling 54).
- **Lit:** a record holding a mark counts as a conversation (`quiet_pages.marked_record`).

**Sleep reads a marked book for what its marks share (ruling 64).** A note before Stage 1's chunk (`book_marks.note`) says
a passage is the book's words and never a fact about the person, a note is theirs, and every word is already kept; it asks
for 1 to 3 themes as `concept` entities of one to three words (`decay_class: durable`) and an `explores-theme` link from the
book with a passage as evidence. In code, because haiku ignored the same words: the status, finish and rating lines are
blanked with offsets kept (`mask_status`); the book's own entity is dropped and its links land on the page by name; and the
owner's entity is dropped too, note or no note, since a summary or key fact on it rests on no span (`of_a_read`). What
reaches the owner's page from a book's read is a relationship or a value, on either end, located in a `user` span inside a
`## User note` section, and nothing else. "The owner" is any name that could be theirs: a self-reference, a name
made only of their page's words (`role_people.owner_names`), a close spelling (`fuzzy_same`), unless this read types it as
no person. Only the full name or an alias is rewritten to the page's name; a bare first name or surname in a note stays as
written, its entry with it, since it may be a friend (rail: never the owner's page without their own words naming themselves
so), and Stage 2 holds it or asks. Outside a note such a row is dropped. **One call a book:** past 12,000 characters (`plan_read`) the chunk is the header, every note, then
passages spread evenly and cut at 700, located over the whole body; a revision reads its window, or a spread of it past
that. **Themes meet because books are read one at a time** (`process_one`), each told the names on record (concept pages book
pages link to, names held from a book's record, at most 60, `theme_hints`) and the names of this fan-out so far, so the 2+
rule can count two books. A theme named by one book waits in the pending store. A theme from old highlights is born
`decaying` at 0.39 by the age rule.

**Sleep reads the highlights** (owner 2026-11-04: "be able to consolidate highlights and such is important"). A
re-sync that adds highlights edits the book's episode in place, and Sleep reads only what changed
(`episode_revision`, #581). **Measured (2026-11-04, verify run, Claude plan at haiku, synthetic library):** a first
read of 5 waiting episodes — 3 Apple Books books carrying 40 highlights and 2 notes (7.2k characters), 1 Goodreads row
with a review, 1 chat — took 15 calls, 64.6k input and 15.8k output tokens, $0.0128 at list price (the plan's own
counter: under 1 % of the seven-day window). Three new highlights on one book, re-synced: 1 episode re-read as a
revision, 3 calls, 14.0k input and 4.9k output tokens, $0.0037. **Estimate for a realistic library** (basis: the
per-book figure above, ~13–16k input tokens per book episode, most of it Stage 1's own prompt): 500 highlights over 40
books ≈ 40 episodes ≈ 0.6M input and 0.16M output tokens on the first read, ≈ $0.13 at haiku list price (a larger
model costs in proportion). It is paced like every read (rulings 13, 16): a drain over the ids frozen at its start, in
committed batches of 25, a plan limit a pause, never a failure; later syncs cost about one extraction call per changed
book.

**Pages** are described in `storage.md` ("Book pages"). **Promotion:** a book page is made by a door — a scan, a
library, a shelf — the way a save makes a media page (a deliberate signal, no promotion gate). A book only ever named
in a conversation follows the normal rule (2+ conversations, …); Stage 1 never produces `media`, and once a book page
exists the resolver meets a mention of its title or any alias (each source's own spelling of the title is one) — the
verify run's chat naming the book was joined to its page by a normal Sleep. Ruling 42's one-conversation exception is
not extended to books (owner decision listed in G233).

**A chat changes a status (ruling 61, owner 2026-11-04; `book_said`).** "Yes, change the book status in that case. But
it has to be in the context, we can always go back and correct." Stage 1's prompt gains an optional per-entity
`reading_status: {status, quote, on?}`; **the model judges, in context, and there is no keyword list** (about 150 prompt
tokens on every Stage 1 call). `book_said.at_extraction` takes the field off the entity (nothing of it reaches a page) and
keeps it only if what a model cannot vouch for holds on the record: the quote is located (exact → whitespace → case, never
fuzzy) inside a `user` turn — an agent's reply, a meeting's other speaker, a saved record and an agent's saved note never
are; the title is said somewhere in the conversation; the conversation is dated; the episode is not a door's own. The mark
rides on the extraction's result.

- **Where it meets the writers.** Stage 5.565, after the claim layer and before the episodes are marked read:
  `book_said.settle` stamps each mark on its episode (`book_said:` in the frontmatter, `{name, aliases, status, day, stated,
  quote, joined?, page?}`; a held row's quote is a copy of words in that same file, so a revision that removes them removes
  the row, and an applied row keeps only their hash, `said`, which with the name and status is what makes a re-read the same
  row whatever day it gives them)
  and `apply_waiting` applies what is clear. The status goes through `books.set_status`, the happening through
  `books.record_happening` → `progress.record_happening`: no second writer, and the rail "only `progress.py` writes
  `happened`/`milestone`" holds. The batch's commit carries it, under Sleep's author and engine; the claim's `authored_by` is
  `user` because the words are.
- **The right work.** `TitleIndex.clear_page`: exactly one book page whose name, title or alias is the name said; else one
  whose title without its subtitle or series note is; else the book page Stage 2 joined that name to. **Two pages (a copy
  with no shared identifier keeps its own page, B1) is unclear: nothing is written**, the mark stays held, and Stage 2's
  same-title question (G227) is the way out.
- **No page yet.** A first mention stays under the promotion rules: no page is made for it, Stage 1 still never produces
  `media`, and ruling 42 is not extended. The mark stays held on the episode, nothing lost. Each door's apply and each
  Sleep tail run `apply_waiting`, so when a scan, a library or a shelf makes that title's page the status lands there, dated
  as it was said. A page the normal rule makes from chats is an ordinary page: it carries the words as prose and history,
  never a `reading-status`.
- **Dates and order.** Dated by the conversation, or by `on` when it states a day (never after the conversation). The chain
  orders by that day, so a late read lands closed, as history, and never overrides a newer status. On one day the record
  further along stays open (`books._RANK`: reading over want or not started, finished over reading), whichever was read
  first; a scan's tap stays the later wins. **A real conflict** — one day, and the person's words say less than a record
  holds ("still reading" the day the library says finished) — keeps the record open and asks once through the existing
  conflict path; the answer stands against later writes. A later status from a door (Apple Books re-synced after the book
  was opened again) is newer evidence and wins too.
- **Happenings.** A finish is a "Finished reading" on its day (`stated` or `episode`); a reading is a "Started reading" only
  on a day the conversation states (B2), else a status record alone. Both cite the located span, so an agent saying the
  identical words first is never what they rest on. **Said again:** when the record beside that day by date holds the same
  status, a conversation only adds its episode and span to it: no second record, no second happening (unless the page holds
  none yet, a door's record with no date). A reading in between makes a later finish a second reading. A repeat read late
  joins the later record, so that record keeps its own day: the one place the order of reading shows.
- **Undo.** The book's page says the status in one line, with *Not right* when a conversation set it (`POST
  /entities/{id}/book-status/undo`, the person's commit, the G113 `overruled` signal). The record is kept as history behind
  a `retracts` record, the status before it opens again, its happening is withdrawn, the "Started reading" thread that
  finish settled opens again, and neither a re-read of that conversation (whatever day or quote it gives) nor a revision
  writes it again; another conversation saying it on a later day is a new record.

**Measured (2026-11-04, verify run, Claude plan at haiku, synthetic library and turns; evidence under the run's folder):**
"I finally finished <title> last night." → finished, dated the day before, located span of kind `user`, a "Finished reading"
`stated`; "I started it on Sunday and I am a third of the way in." → reading, dated that Sunday, a "Started reading";
"My friend <name> finished <title> last week", "I'd love to finish <title> some day", an assistant's "You finished <title>",
"I watched the film of <title>" → no mark, status unchanged. A first mention with no page was held, and a later library sync
naming that title applied it, dated as said, under the door's own commit. *Not right* reopened the earlier status.

- **Choosing what goes in (2026-11-06).** Where several books arrive at once the person confirms all or picks some, and nothing is staged before: `POST /sources/goodreads/preview` also returns `items` (`id`, `title`, `author`, `status`), `POST /sources/goodreads/import` takes an optional `ids` form field (JSON list; omitted is every book, `[]` none, a malformed one 422). Apple Books is chosen in the app (`AppleBooksStore.partition`): a book memory has never accepted waits, a declined one is not asked again, an accepted one is kept current as before. Books already in are untouched. A scan is one explicit add and goes in at once.
- **Goodreads through the person's own browser (ROR-128, ruling 72, 2026-11-06).** The first way in: the person turns on *Read
  through your browser* (Sources → Goodreads; off until then, `saved_lists.PLATFORMS["goodreads"]`) and their own agent opens
  their shelves (Read, Currently Reading, Want to Read) in their own signed-in session, then reports the books through
  `cicada_record_saved_list(platform="goodreads", items=[{id, title, author, shelf, rating, date_read, date_added, review}])`.
  The backend never opens a Goodreads page. The books are **held, not staged**, in `$CICADA_HOME/goodreads_waiting.json`
  (`goodreads_waiting`: 0600, `flock`ed, ≤ 500 waiting, outside every bank) as rows in the export's own column names, so the
  choice is #666's: `GET /sources/goodreads/waiting` (the preview's row shape) and `POST /sources/goodreads/waiting/choose`
  (`{ids}`; the ticked go through `goodreads_export.stage_rows` — the file's writer — and the rest are left out for good,
  remembered by id). A book already in memory by any door, or left out before, is never held. One episode per book
  (`goodreads:<Book Id>`) whichever door, so the file imported later edits it in place. Not built: reading a shelf's
  pages past what one read shows (the agent reads a few screens), and a book unshelved on Goodreads stays here.

#### Memory from another AI app (G254, ruling 93, owner 2026-12-01)

The person brings what another AI app remembers about them in three steps, one button each: **copy** a prompt tuned to
that app (`memory_import.PROVIDERS`), **open** the app (its new-chat page in their own browser), **paste** its answer.
`POST /memory-import/preview` reads the answer with no model (`memory_import.parse`) and shows what is new ("6 facts ·
1 person · 1 project", guesses marked, facts an earlier import brought skipped, a person or project whose exact name a
page holds marked "Has a page"); `POST /memory-import` stages the new facts as **one episode** (`source: memory_import`,
`origin: ai-memory`, `memory_provider`, the facts' keys in `memory_items`) through `episode_staging`; `DELETE
/memory-import/{episode_id}` takes it back (tombstoned: unread, never read; read, ruling 75 keeps what it taught,
marked). The app runs one flow, `MemoryImportFlow`, on Home's one card after setup (ruling 124) and the Sources page's
*AI apps* entry; a full chat export is the fold under it, *Advanced: import full chat history* (ruling 58: one-time).

- **The prompts** all ask for one parseable answer (`memory_import.FORMAT`): one code block, `## <kind>: <title>`
  sections (profile, preferences, instructions, person, project, topic), one fact per `- [stated|inferred] text
  (date)` line, nothing invented, and `## more: not finished` when the app had to stop. Claude's asks for every memory
  file as its own section, word for word, plus the project's memory; ChatGPT's for every saved memory word for word, then
  what its summary and past chats add, then the custom instructions; Gemini's for saved info and its instructions; every
  other app gets the generic one. The parser is lenient: only the code blocks are read when there are any, a bullet with
  no mark is `unmarked`, a plain line is a fact, a kind it does not know is a topic.
- **Whose words (ruling 93):** the provider's, never the person's (`evidence_kind: assistant`); Stage 1 is told so
  (`entity_extractor.memory_import_note`: `[stated]` reports what the person told the app, `[inferred]` is its guess,
  confidence below 0.5) and a claim resting on it is `external:<provider>` (`_agent_name`). No model is recorded for the
  provider. Untimed like a memory export entry (`episode_time.UNTIMED_SOURCES`): no mention, no decay-clock move.
- **What each app keeps, and how it gets out** (researched 2026-12-01; entries marked *unverified* were not confirmed
  on an official page):

| App | What it keeps | The person sees | In its data export | By asking in chat |
|---|---|---|---|---|
| Claude | Memory topics built from chats, per-project memory, a profile; a legacy daily summary for some accounts ([memory](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)) | Settings → memory: topics to read, edit, delete | "Saved memory is included" ([import/export](https://support.claude.com/en/articles/12123587-importing-and-exporting-your-memory)); Cicada already reads its `memories.json` | Yes; Anthropic's own help suggests asking for memories verbatim |
| ChatGPT | Saved memories, chat-history reference, a memory summary ("not … every detail"), custom instructions ([FAQ](https://help.openai.com/en/articles/8590148-memory-faq)) | Settings → Personalization → Memory | Not stated for memories ([export](https://help.openai.com/en/articles/7260999-how-do-i-export-my-chatgpt-history-and-data)) | Yes ("ask ChatGPT what it remembers") |
| Gemini | Saved info / personal context, past-chat reference ([saved info](https://support.google.com/gemini/answer/16413516)) | gemini.google.com/saved-info, item by item | Takeout names chats and Gems, not saved info ([download](https://support.google.com/gemini/answer/16920332)) | Not stated; Gemini's own *Import memory* asks other apps this way ([import](https://support.google.com/gemini/answer/16868299)) |
| Perplexity | Memories from questions and preferences ([memory](https://intercom.help/perplexity-ai/en/articles/10968016-memory)) | Settings, item by item | Not found | *Unverified* |
| Grok | Memories from conversations (press only, [TechCrunch](https://techcrunch.com/2025/04/16/xai-adds-a-memory-feature-to-grok)) | A Data Controls switch; per-memory delete reported | Not found | *Unverified* |
| Copilot | Saved memories: role, tasks, preferences ([manage](https://support.microsoft.com/topic/b3231eae-9e60-4b3c-ac58-81fddbe56279)) | Settings → Personalization → Manage saved memories | Not mentioned | *Unverified* |
| Meta AI | Remembered details, shared across one Accounts Center ([help](https://www.meta.com/help/artificial-intelligence/1152856459900216/)) | Profile → Memory in the app | An export exists ([export](https://www.meta.com/help/artificial-intelligence/1314808549771571/)); contents unverified | *Unverified* |

<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# One person across sources, books and phone numbers

- **One person across sources (owner 2026-10-28, `contact_identity`).** No second identity table: a chat's records
  carry the ONE address-book card the app found for a handle, by its Contacts id — the `correspondent` record's
  `contact` (a one-to-one chat with a person) and each `participants` row's `contact` (a group member; never an agent
  member) — and a page the Contacts sync matched carries that card's `addressbook://<id>` sources. A card id names the
  one person page whose sources carry it (never the owner's page, never a card two pages carry). The id is the opaque
  `CNContact` identifier the sync already stores; only a UUID-shaped id passes (`<UUID>` or `<UUID>:ABPerson`) —
  a phone number, an address, a `tel:` link, digits with an extension or a short code are refused (`clean_card_id`),
  so no handle ever lands in a bank. A field the app leaves out (or sends as null) keeps the stored card; `""` — the
  app read Contacts and none or several cards hold the handle now — clears it, for a one-to-one chat and a group
  member alike. The live chat sources (`chat_live`: WhatsApp, Telegram) keep the same two records the same way; a
  chat is a sitting whose origin is in `chat_live.CHAT_ORIGINS` (live Telegram chats are `telegram-chats`; plain
  `telegram` is the bot's notes, never a chat).
- `contacts_photo:` (G154, read by G146) — `{sha, ext}` on a `person` page Contacts matched (`ext` jpg|png, jpg when
  absent); the thumbnail itself is a cache at `$CICADA_HOME/pictures/<bank>/contacts/<id>.<ext>`, never in a bank.
  Written by the Contacts sync only (`contacts_local.photo_path`, the same path `entity_picture.contacts_path` reads).
- `owner: true` (G117) — marks the one `person` page as the bank's owner; `owner_identity.
  resolve_observer` is what decides which page gets it, and every user-stated claim's `observer`
  field is that resolved value. **Every new bank starts with it** (`bank_registry.create_bank` →
  `owner_identity.seed_owner_page`, its own `cicada` commit; never the demo, which writes its
  own): the machine-level name from `owner.json` when one was saved (a name and an id, never
  another bank's knowledge), else a neutral `Owner` page (`owner_placeholder: true`, id `owner`,
  the id `resolve_observer` already answers with) opening "The main person this memory belongs
  to." `name` stays the plain name — Stage 2 matches a mention to a page by `name`, so a stored
  "(you)" would stop the person's own name from resolving — and the app renders "Name (you)" from
  the flag. `PUT /settings/owner` **adopts** a placeholder (renames it, keeps its id and claims)
  instead of writing a second owner page. Beliefs accrue through chats and consolidation. The
  first-boot default bank is scaffolded by the lifespan, not `create_bank`, so the lifespan seeds it
  the same way when it is brand new (`seed_owner_if_brand_new`: no entity page, no episode). Because
  a bank now starts with one node, **the app's empty means "no node but the owner's"**
  (`hasNoContentBeyondOwner`: `FirstRunGate`'s graph input, the Graph's and Clusters' "Nothing here
  yet"); the `/banks` `entityCount` of a new bank is 1. **"The user", "me", "yo" … are this page** (G169):
  Sleep never writes a page for a speaker reference, routes every such entity, edge, claim and wikilink here
  (a non-person page holding the name, a company "Owner", keeps its own), and its prompts call the person by
  this page's `name` (`capture-and-sleep.md`, "Entity promotion").
- `owner_roles:` / `unnamed:` / `name_declined:` (placeholder people, 2026-10-14; `role_people`) — a `person` page
  known only by a relation to the owner is titled by the relation ("Partner", "Former roommate"; never "<owner>'s
  partner", and never a number — "(another)" when a second page of one relation is kept), with `unnamed: true` and the
  relation's key in `owner_roles`. A named page carries a relation in `owner_roles` only when the person's answer or a
  merge on evidence put it there; Stage 2 attaches a later role-only mention to the one named page holding a
  **singular** relation (partner, spouse, father, mother…), never to a named page on a plural one (a friend, a
  roommate). `name_declined: true` is "I'd rather not say": the page keeps its role title and is never asked again.
  `capture-and-sleep.md`, "Placeholder people", has the rules; `features.md` the question.
- `kept_on:` (G147) — the days the person answered *keep* to a decay question; each joins the page's
  mention weeks, so a kept page fades a little slower. Written only by the decay resolver, deduped,
  capped at 52, and unioned by a merge (`decay_policy.merged_keeps`). Not an episode id and never read as one.
- `paths:` (G133) — on a `project` page a watched folder anchors: `[{path, device}]`, where that
  folder lives on which Mac. For display and relink only; the backend never opens it.
- `born:` (G141, ruling 36 D4) — on a `project` page, where it came from, written once where the page is born and
  never rewritten: `{origin: repo|words, day, episode, repo?: {name, family, remote?}, span?: {start, end, hash, kind},
  via?: folder}`. `repo.family` is the hook's `family_hash` (a hash, never a path); `repo.remote` its origin's
  per-install-salted hash when the hook read one (ruling 22 D2a, 2026-10-29; never the URL); `span` points into the episode's
  evidence text and is read back only while `evidence.span_status` says current or grown (`project_birth.quote`).
  A page without it (older than the rule) is classified on read (`project_birth.classify`: a declared `repos:` →
  repo, `paths:`/`folder` → words, then the cited conversations) and never rewritten for it (`capture-and-sleep.md`).
  Since ruling 56 a fallback page may carry `born:` as a signal Sleep read (`project_birth.note_signal`), once, and a
  start keeps it (`project_birth.start_page`); `{origin: created, via, day}` is written only on a page with none.
- `proposed_type: project` (owner 2026-10-23; ruling 56) — on a `concept` page for a thing Stage 1 called a project that
  cleared the promotion bar (the fallback page, `capture-and-sleep.md`), or another client's proposed project. Read by the
  judge (a later project mention meets the page); removed when the person or an agent on their ask starts the page.
- `started_from: {type, proposed?, wrote_born?}` (ruling 56) — what a start changed on a page that was not a project, so
  Remove gives it back; a start also revives a faded or archived page, as a mention would.
- `conversations_added` / `entities_added` rows (ruling 56) — an agent's row is `{episode|entity, by, session?, reason?,
  proposed?}`: `reason` is its one sentence (scrubbed, ≤ 300), shown to the person; `proposed` is an agent off the trust
  list, never counted or drawn as part of the project until the person takes it. `repositories:` rows carry `reason` too.
- **Ruling 45 (2026-10-27): whose project it is** — keys on a `project` page (or a fallback page), written only by the
  person's doors (the app's routes, `cicada projects new`, a trusted agent on their ask) through `project_ownership`, the
  one writer of `mine` / `not_mine` and the two conversation lists; never by Sleep, which carries them through every
  rewrite (Stage 3 updates the page's own frontmatter) and every merge (`project_ownership.carry_on_merge`), and never
  moved by a correspondent split. `mine: {via: app|cli|agent|accepted|import, day, by, session?}` — in the person's list;
  a folder birth (`born.via: folder`) and a page with a claim of `origin: companion_app` read as theirs without it
  (derived on read, Q2). `not_mine: {day}` — a dismissed suggestion; the page is never archived, deleted or retyped for
  it. `description` + `description_by: {by, day, session?}` — the person's header line (Q5); Sleep's article stays the
  Overview. `conversations_added` (an id = the person's tie; `{episode, by, session?}` = an agent's, which only it may
  untie) and `conversations_removed` (the person's untie, which every automatic signal respects). A removal of a hand tie
  keeps what it replaced (`{episode | entity, was}`), so Undo puts an agent's tie back as that agent's
  (`project_ownership._undone`; `undo` on both doors, the person's alone); a merge keeps the removal and drops `was`.
  `entities_added` / `entities_removed` (decision 10, 2026-10-28; `project_ownership.tie_page`, their one writer) —
  "Pages in this project" tied by hand: an id = the person's tie; `{entity, by, session?}` = a trusted agent's;
  `{entity, by, session?, proposed: true}` = another agent's proposal, shown for the person to take and never counted
  as part of the project until they do. `entities_removed` is the person's "Not part of it", which wins over every
  automatic tie (a claim or an event participant, `project_pages`) and that no agent re-ties; an agent removes only
  what it tied. **Frontmatter, not a claim:** a negative must beat the automatic layer, a `part-of` claim already
  makes a sub-project (`project_timeline._tree`), and membership is the person's curation, not a belief with evidence
  and decay — the conversation lists' precedent. Both carry on a merge (`carry_on_merge`, an untie on either side
  wins). `provider_projects:
  [{provider, id, name?, episode?, docs?, instructions?: {start, end, hash}}]` — the project's own id in Claude (from an
  export) or ChatGPT (a `g-p-` grouping the person named on accept); `instructions` is a span into the imported
  knowledge episode, read back only while `evidence.span_status` holds (`project_timeline._knowledge`), and `docs` are
  names only. `born.origin: created` with `via: app|cli|agent|accepted|claude-export` (and `by`, `session`, an
  `episode`/`span` for the person's ask) joins `repo|words` for a page someone made on purpose.
- `project_groupings.yaml` (ruling 45, bank root) — what has no page to carry it: `dismissed` (ChatGPT groupings the
  person said are not theirs) and `imported` (`{provider, id}` of every provider project an import has seen, so a page
  the person deleted is never re-created, recorded only after the page's commit). Each writer reads it whole and
  changes only its own key (`project_ownership.update_groupings`), committed under the person; its mtime rides the
  sync `entities` component, so `/projects` and the app's `ProjectsRefresh` move with it. A Claude export's pages are
  written inside the bank's write admission and wait for the next import while Sleep writes (`provider_projects`).
- `provider_project: {provider, id, name?}` on an episode (ruling 45 addendum) — a provider's own project grouping (a
  ChatGPT `g-p-` id read from `conversation_template_id`/`gizmo_id`), outside the body and its hash: an unchanged
  conversation that gains it is updated in its frontmatter only and never re-queued (`episode_staging`). `relay.project`
  on a relayed episode is the relaying app's word on its project (`cicada_capture_turns(project=)`), kept until the app
  says another.
- `media.kind: paper` + `paper:` (G133) — a paper page: `arxiv_id`, `doi`, `authors`, `published`,
  `venue`, `sections`, and `metadata_status` once a lookup failed. The ids are the identity
  (`media-arxiv-<id>` / `media-doi-<hash>`); the abstract is a `describes` claim from
  `external:arxiv` or `external:crossref`, a dated cache shown under the personal tier (G121).
- `media.kind: repository` + `github:` (G230, `github_repos`, its one writer) — a GitHub repository the person owns
  (every one, made on each sync — ruling 53, owner 2026-11-03: "always sync and make their initial markdowns") or
  starred: a `media` page, the closed set's saved-link type (not `tool`, which Sleep makes from the person's words,
  and not `project`, which only the person's act, the hook or their located words make — ruling 36 D4 / 45; a project
  may span several repositories). One the person owns is born with a first markdown — `## Summary` (its description,
  then the first paragraph of prose in its README, `readme_summary`, read once when the page is born), `## Repository`
  (its link, language, topics, flags) — and after that its words are Sleep's and the person's: a sync rewrites only
  the `github:` block. Nothing is added by hand any more (`added: true` stays on pages from before). The
  `github:` block is GitHub's record — `id` (the key: a rename keeps the page), `full_name`, `owner`, `owner_kind`,
  `description`, `language`, `topics`, `private`, `archived`, `fork`, `default_branch` — plus what the person did:
  `starred`, `starred_at`, `unstarred_on`, `added`, `owned` — and `projects`, the projects that list it (re-derived
  from every project on each link, never written by hand). Never the star count or the last push (both move daily; a
  page rewritten every sync is a commit of noise). Its one source is the repository's own link, `predicate: website`,
  `added_by: user`, `kept_by: github` (the sync and the page's open keep its record; `source_refresh.checker` never
  visits it, and the card's Where to check reads its state `kept` — "read through its official API"). `media.thumbnail` is the owner's avatar only when an organisation owns it (owner 2026-10-28, E).
  **A project's repositories** (ruling 53): `repositories: [{entity, url, how, by, day, session?}]` on the project page,
  `github_repos.link` the one writer — `how: user` (the person, from either page or `cicada github project
  --project`), `agent` (a harness on the trust list, `cicada_link_entity` on a repository page; any other client only
  proposes, as for any page), `origin` (Cicada, after a sync, when the hook's D2a hash of the ONE project's own
  checkout's current remote — `project_birth.page_remotes` — is this URL's under this install's salt; the salt is read,
  never made, the URL never stored; two projects on one remote link neither; its own commit under `cicada`). The
  person's unlink is kept in `repositories_removed: [url]`; no automatic link and no agent puts it back, and only their
  own link lifts it. A same-name project is a suggestion (`how: name`, derived on read by `project_match`), never a
  link. `project_urls` also reads what came before the list — a trusted `repo` source, a GitHub URL in `repos:` (or a
  checkout's `remote`), the one `github:` block #587 wrote on a project — so nothing is migrated. `repos:` keeps its
  meaning: the person's local checkouts. The first repository's organisation gives the project its avatar
  (`logo_service.repo_owner`). A merge of two pages (`entity_merge`, every door) unions both lists through
  `project_ownership.carry_on_merge` — an unlink on either side wins — and re-derives `github.projects` on each
  repository page involved. The README preview is outside every bank
  (`$CICADA_HOME/readmes/<bank>/<entity>.json`; `network.md`).
- On an episode (G133/G134): `turns` (the G118 per-turn sidecar), `evidence_kind`,
  `source_deleted_at`, and a section's `content_sha` — see the Awake rails; on a conversation, `turn_extras` and
  `unsent_turns` (2026-10-20, above).
- On a meeting episode's `meeting` record (ROR-142 follow-up, 2026-11-23): `notes` (a recorder's or tool's italic lines
  before the first speaker, at most 5), `voices_split_by` + `voices` (a tool that told the remote voices apart and how many
  it found); and `processed_by: source-deleted` on a tombstoned episode nothing ever consolidated (`capture-and-sleep.md`,
  "Meeting transcripts").
- On an episode a folder source made (G244, TODO ruling 76): **`contributions`**, newest first, at most 20, each
  `{harness, model, effort, session, at, content_hash, ranges}` — an agent edited the source file directly. `model` and
  `effort` are the last agent turn of the hook's `transcript_path` when `transcript_capture.validate_transcript_path`
  accepts it, else of the session's captured episode, else omitted — never guessed. `content_hash` is the episode's body
  hash after the edit; `ranges` are the changed character ranges of that body against the body it replaced
  (`episode_revision.diff`; from git via the revision's `previous_hash` when the sync landed first). Kept through later
  edits and no part of `content_hash`. The record that has not met its episode yet waits keyed by `(folder_id, sha256)` for
  7 days, outside every bank and git (`$CICADA_HOME`, like `page_reads`). `source_spans` derives `correctedBy` from it on
  read.

#### Book pages (G39, G233, 2026-11-04)

A book is a `media` page with `media.kind: book` (the paper's shape: no new entity type in the closed set) and a
`book:` block — `title`, `subtitle`, `authors`, `isbns`, `work_id` (Open Library's), `published`, `pages`,
`apple_books` (asset ids), `goodreads` (book ids) and `title_from` (`openlibrary`, `googlebooks`, `apple-books`,
`goodreads` or `placeholder`). **The page is the work, not the copy:** `books.BookIndex` matches only an identifier —
any ISBN, the Open Library work id, a source's own id. **Title and author never join two pages** (review of #600, B1:
"Dune" and "Dune: House Atreides", two volumes of one series, two authors sharing a surname are different works); a copy
with no shared identifier keeps its own page. Every ISBN-13 (and, for 978, its ISBN-10) and each source's own spelling
of the title are aliases. Decay is
evergreen, `enrichment_attempted: true` (never scraped), `media.url` the Open Library work or edition — a link to open,
never fetched for a card (the app shows no link preview for `kind: book`).

**Its picture (ruling 61, owner 2026-11-04: "I want the book covers, yes").** The picture precedence's "a media thumbnail"
rung, by `media_preview._book_source`, from the frontmatter alone: (1) `book.local_cover`, the cover of the person's own
copy, read by the app from Apple Books' cache and kept at `$CICADA_HOME/books/covers/<bank>/<sha>.<ext>` with an `index.json`
(asset id → sha; `book_covers`), stamped on the page by `books.apply_pending` so a picture arriving moves its ETag; (2)
Open Library's by `book.cover_id`; (3) by the page's first ISBN. Neither: no picture, and nothing is drawn in its place
(owner 2026-10-28). **Never a title for a cover**: a title search is a guess at a work (the reason title and author never join two
pages, B1). *Amended by ruling 71 (2026-11-06):* a book the person added with no ISBN may be searched by title and first
author for its description alone, only on an exact, single-work match (`book_lookup.confident_match`; `capture-and-sleep.md`, "Books"); a cover id it finds fills only a page with no cover of its own. A page whose kept cover is not on this
computer (a bank moved) falls back to (2) and (3). What was fetched is stored and served like every preview
(`$CICADA_HOME/previews/<bank>/`, outside every bank; `network.md`).

Claims, all written by `books.py` (the event-readers gate names it) except happenings:

- `reading-status` (literal `reading` · `finished` · `want` · `not_started`): one per record, dated `valid_from` the
  record's day; the newest by day (on one day, the later record; for a conversation's word, the one further along,
  ruling 61) is open, every earlier one closed on the next one's day with `superseded_by` — never deleted. `GET
  /sources/books` counts pages by the open one. A conversation's word writes the same record (`book_said`,
  `capture-and-sleep.md`), its evidence a located span of the person's own turn. *Not right* (`books.undo_status`) closes a
  record behind a `retracts` record, opens the one before and the reading thread its finish settled, and is never written
  again. A conversation that only says the status again joins the record as evidence.
- `happened` through `progress.record_happening` (the one event writer): "Started reading" (`ongoing`) and "Finished
  reading" (`done`, settling an open "Started reading" that began before it) — **only on a day that is the act's
  own** (review of #600, B2): a scan's (`date_basis: episode`), or a finish date the source gives (Apple Books'
  `ZDATEFINISHED`, Goodreads' Date Read; `stated`). A fallback day (the last open, the day it was shelved, the import)
  dates the `reading-status` record only. Want and not started are not events.
- `rated` (`n/5`) from a Goodreads rating; a newer rating closes the older.

Whose act: the span's kind comes from the episode (`authorship`). A scan is the person's act (`user`) and lights the
page; an Apple Books or Goodreads record is `page`, and a want-to-read or not-started scan is stamped
`media_entity_id` (a save, ruling 30; its `book` record keeps it out of ruling 62's lean pass, whose `saved` kind is for
what has no such record) — so an imported library and a shelf stay quiet (`quiet_pages`) until the person
writes or talks about the book (a note, a review, a chat).

### Phone numbers (G81, ruling 55, owner 2026-11-05; behind its switch)

`$CICADA_HOME/numbers_switch.json` is the one switch every process reads (`phone_numbers.enabled`; `cicada numbers switch`,
`PUT /people/numbers/switch`), never an environment variable. Off, every path is byte for byte what it was. `phone_numbers`
is the one module.

**A token in the bank, the digits in a vault.** In the person's own new lines of a ticked chat a number becomes
`[number:<ten letters>]`, an HMAC of its last nine digits under a key held only in
`$CICADA_HOME/people/<bank>/numbers.json` (0600, outside every bank and git, renamed with the people directory). The vault
keeps every written form. Two numbers sharing their last nine digits get two tokens. A number under nine digits is
compared as written, so with and without its country code it reads as two, and Sleep asks. Only the person's own lines; anyone else's words get a redaction by a narrower rule, never the vault (an agent's phone claim and a person page's own text can add to it: "What counts as a number").
`POST /people/numbers/reveal` is the one door to the digits: it refuses a device token and is on no remote listener.

**What counts as a number (cut down to what is explicit, acting owner 2026-11-05: four reviews each found a new digit run beside a word wrongly read as a phone, and exception lists can't win that).** A token replaces the digits in the stored words for good, so a miss costs digits in clear, which is today, and a wrong match is a person's words rewritten (`_spans`). In the person's own line: (a) a phone word tied to the digits by a verb of being and nothing else ("her number is N", "su teléfono es N", "mi celular N", "phone: N", "número de teléfono N", "mi número de contacto es N"); a bare number word needs an owner (`_WHOSE`: my, her, su, a capitalised "Ana's"), and `número de <any other word>` is nothing, "el número de Ana" included; (b) "add" or "save" (`_ADD_BEFORE`), up to two words, then a capitalised word right before nine digits or more that end the clause ("add Ana, N", "guarda a Ana N"); (c) a change said with a phone word ("changed her number to N", "su número cambió a N", "from N to M"); (d) a run of nine digits or more the vault holds (`_known_runs`), standing alone, outside a link. A `+` or bracketed shape counts only inside (a) or (b); elsewhere the chat scrub blanks it, as it always has. In anyone else's line only (a) with a phone word somebody owns (`_OWNED_RE`), and (d); never a name, a pronoun, an unowned phone word or (c). `_NOT_A_PHONE` stays as a veto and never makes a number; a date with a real year, an IP address, a year list, a time range or a price shape never counts (`_plausible`). Nothing reads the bank's pages. Shorter runs never match by value, so an agent's echo of a 7- or 8-digit number stays in clear. The vault holds what the person gave, what a model took as a phone from the person's own line (`take`), an agent's phone-labelled claim on a person's page or a new one (`claim_value`; its sentence never adds, `clean_prose(keep=False)`; any other page's digits are not this rule's), and what `clean_page` found in a person page's text by this same rule; never a number Stage 1 read only in an agent's or another speaker's line. **Given up:** "Ana N" with no add and no phone word stays in clear, as do "she's on N", "call Ana at N" and "the old one was N"; such a number is filed only if the model reading the conversation calls it a phone, as a token, the line untouched (one real Sleep: it did not). **Still a wrong match:** "add Tesla N", "vendí mi celular 1500000", from someone else "tu número es 1500000". The vault keeps the digits with no way to remove one entry from a healthy vault, and on anyone else's line a wrong match is a redaction with no copy. **Stays in clear, on purpose, as today:** the above; a line that is only digits; 7 or 8 digits after "add" or "save"; two long numbers with only a space between them (a pair of 15 digits or fewer reads as one number, one token); anyone's line with no owned phone word and no run of 9+ the vault holds; a body stored before the switch; a harness session's or a note's body.

**A stored line never moves** (`_is_stored_line`): the comparison never re-runs the rule, it retokens the posted line by value against only the stored line's own tokens (`_retoken_any(only=)`), so nothing that changes after a line was stored can move it: the bank's pages, the vault learning a run beside it, the switch, a lost vault (then the line's shape decides). **A copied bank with no switch file** is a true no-op: a line this rule redacted comes back with digits on a re-post when the conversation holds no token.

**The claim.** Predicate `phone`, `object_kind: literal`, the object the token, a located span on the person's own line.
`claim_reconciler._place_number` is the table, read from the person's own clause (`phone_numbers.read_line`): the same
token reinforces; a different one closes ("her new number"), sits beside ("her work number"), is history ("her old
number was"), or asks. An unclear line asks, it never closes. An asked number waits closed on the page with `context:
number_asked` (`number_refused` once the person said no), through the two-claim answer path (`kind: divergence`), in words
with no number, recommending nothing. An edited conversation's reworded line keeps its number and its corrected number
supersedes in place (G104). An agent may add a page's first number and is refused a different one. A page that is no
person takes none. A one-word name asks unless its card holds the number; a relation's page does not ask. Two person pages
holding one current number raise one question (G209), never a merge, never the owner's page.

**A page's prose.** `markdown_parser.write` runs a person's page, while on, through `phone_numbers.clean_page`: a token this vault
minted and a number outside the claims fence and a link's target are kept in the vault and said as "a number". Any other page,
and every page while off, is not touched by one byte.

**A vault that can't be used** (damaged, unreadable, or gone while the bank holds tokens) is never overwritten and gets no
new key: `VaultUnavailable`, `problem` in words, new numbers redacted. `POST /people/numbers/new-vault` (`cicada numbers new-vault`, the button on the person's Phone row) is the way
out and sets the old file aside whole; on a healthy file it answers 409 and changes nothing. Only real tokens count as the bank holding some (`bank_token_ids`: a `phone` claim, a person's line in a ticked chat, a held claim), never a page or session quoting the shape. A trashed bank's vault waits beside it, `.trash/<bank>-<stamp>.numbers.json`: back
when the bank is restored by hand (`_restore_parked`: stamped for exactly this name and holding tokens this bank holds, so a new bank reusing a trashed name inherits nothing), gone when the trash is emptied.

**Contacts.** `GET /people/numbers/match-key` gives the app the key; the app posts each card's hashes (`phone_keys`,
`PhoneNumberKeys.swift`), kept in `contact_numbers.json` beside the vault, rewritten whole by a sync that holds any, wiped
when Contacts stops. No digit crosses the wire (R-SR8 holds); a value not shaped like a hash is refused; nothing is kept
while off. No claim's value comes from a card, and no digit does.

**A number on a Contacts card (ruling 55, owner 2026-11-05).** Only a line the person typed in a ticked chat (`tokenise`), while on:

- **By value** (`_card_runs`): a digit run standing alone is hashed with the vault's key and looked up in `contact_numbers.json`,
  national against international, since both sides hash the last nine digits. A miss leaves digits as they are and a wrong match
  rewrites someone's words for good, so all of a run must be card numbers (it may hold two with only a space between them), each its whole
  shape (`_whole_number`, which the vault's own match uses too): only `+`, `00` and a country code, a trunk zero, `1` and ten digits, or a
  bare ten may differ from the nine, never an id or a date's longer tail, nor the end of a grouped card number. `_plausible`, the
  `_NOT_A_PHONE` word before it and a unit after it all veto. Under nine digits it needs `+` or a line of its own. The cost is what a
  last-nine hash can't see: a ten-digit run with a stray first digit, or another country's number, reads as the card's. A card named by a
  relation ("Mom") never makes a page (`_number_card`); the number stays a token.
- **A `+` number with no card** (`episode_scrub.plus_numbers`, exactly what the scrub would blank) is kept as a token. Other speakers'
  lines and a bracketed shape are the scrub's as before; a bare run no card holds stays in clear. Neither widens page prose
  (`own=True` only from `tokenise`).
- **Who it is** (`card_links`, from the hashes, the waiting cards and the pages' own `addressbook://` sources, never `contacts_book`): one
  card with a page, or whose whole name is one page's name or alias, is `page`; one card waiting is `card`. The model is told the
  card's whole name in a note on that conversation (`card_note`, prompt only). Any word of it may be a nickname, a trade or where they know the person: the model judges, no rule reads a bracket or takes a last word for a surname, and no word becomes a fact or a title beyond what the model reasons. `take`
  files the number by that name with no model entry needed, and over a model's reading ("my brothers") unless the
  person's line spells another name beside it ("Bob's number is N" stays Bob's, and `annotate` asks if a page says otherwise; one shared surname is not the card's person).
- **Born from it:** `take` marks the mention (`number_card`) and `entity_resolver._number_card` finds that one waiting card by id, so its page
  is born by the Contacts rail. A sync keeps a one-part card waiting only while on and only if it holds a number; it is never matched by
  name, so a later sync drops the sources seeded on its page and the page is then found by its name.
- **Two cards on one number** (`tie`): never a guess. The number goes on the page of one of them, closed, with the existing "Is this
  number X's?" question, once; with neither page yet it is held on a card's name, births nothing, and asks when that page exists. If the
  other card's page is the one born, nothing asks: the cost of having no page to ask on.
- **Off, a forget, a stored line:** off reads none of this and a one-part card does not wait. A forget wipes the hashes, so no link
  remains and the tokens stay. A line stored before (blanked, or digits in clear) never moves, and a re-post of a line holding two tokens
  in a run is read back by value (`_retoken_any`).

**Recorded, not built (owner 2026-11-05):** a local-only tool for an agent to ask for a number on the person's ask; numbers typed to
Claude Code or in a note also becoming codes, "as long as it doesn't hurt the UX or the performance"; the file travelling sealed when a
person's own home moves, documented, "not to work on yet".

**The doors**, each with its proof:

| Door | What it can give | State | How it is shown |
|---|---|---|---|
| A ticked chat's episode body | the token; a redaction on anyone else's line | closed for what the rule calls a number; see the last rows | digit scan of every bank file and `git log -p` after real Sleeps; `test_no_digit_of_a_chats_number…` |
| A claim, the pending store, an inbox question, `_state.md`, a commit message | the token; a question carries no token | closed | same scan; `test_the_question_carries_no_number…`, `test_item_7_an_agents_phone_claim…` |
| Page prose | nothing on a person's page, while on: `markdown_parser._person_page_body` runs `clean_page`, whoever wrote it, the claims fence and a link's target untouched; only a token this vault minted is rewritten, so a page quoting the shape keeps it. Any other page (a company's public phone) and every page while off is not touched | closed for person pages | `test_item_7_a_pages_prose…`, `test_round_3_…`; no token in any page after the real runs. `write_document` (G148's byte-exact recovery) does not pass through it |
| Model prompts (Stage 1, `cicada_ask`, every later stage) | the token | closed for chat bodies; a harness session's body still holds what it holds | `test_the_engine_is_given_the_token…`; `cicada_ask` on the scratch run |
| Handshake, `cicada_recall`, `cicada_recall_detail`, `cicada_sources`, timeline, perspective, the CLI, `GET /entities`, `GET /inbox`, `GET /graph` | the token at most | closed | each called on the scratch run, digit-scanned; `test_the_handshake…`, `test_the_agent_tools…` |
| Remote connector, `/v1` | the same tool bodies, so the token; the `sources` scope still gates the words | closed | they serve what the bank holds; the reveal route is not on the listener (`test_the_reveal_is_on_the_mac_only…`) |
| Bank export, hand-over, replicas, the sync log, a home move | the token; **the vault does not travel** | closed, at a cost | outside the bank by construction; the replica refuses the routes (`test_item_12_the_vault_routes…`). The cost is question (d) |
| Derived indexes, telemetry, logs, web lookups | no digit from a chat's number | closed | digit scan of `$CICADA_HOME` and the logs found only the vault; `test_a_writer_never_logs_a_number` |
| `POST /people/numbers/reveal` | **the digits** | the one door, this Mac: refuses every device token, on no remote listener. **Anything holding this Mac's API token can call it, an agent's shell included** | `test_the_reveal_route…` |
| `PUT /people/numbers/switch`, `POST /people/numbers/new-vault` | turns the feature on or off; starts a new vault | same refusal. **Anything holding this Mac's API token can call them.** `set_enabled` records `by: api-token`, never "person", because the route can't tell. The CLI (`cicada numbers switch`, `cicada numbers new-vault`) refuses from an agent's shell; a process calling the route is not stopped. `new-vault` on a healthy file answers 409 and changes nothing | `test_round_3_…`, scratch run 2026-11-05 |
| `GET /people/numbers/match-key` | the vault's key, for the app to hash cards | same refusal; nothing while off or with no usable vault | `test_the_match_key…` |
| The vault, `$CICADA_HOME/people/<bank>/numbers.json` | the digits and the key | 0600, outside the bank and git. **Any process running as this user can read it; a Time Machine backup of the home folder holds it.** It is private to the user, not locked to the app | `test_the_vault_is_private…` |
| The trash | the vault waits beside the trashed bank, `.trash/<bank>-<stamp>.numbers.json` | gone when the trash is emptied, back if the bank is restored by hand | `test_item_8_the_trash…` |
| The app | digits on the person's page, in the Reader and in a quote, from memory, never stored; a token it can't answer reads "a number". The page's row is drawn, and `/claims` fetched, only when `rawMarkdown` holds `[number:` | Ask's answer and search snippets still show the token. **A page whose raw is omitted (`raw_omitted`: past 256 KB, a ledger, or a fence past 16k characters, like the owner's) shows no row, on or off; the claim is kept** | `NumberTokensTests`, scratch app, both states screenshotted 2026-11-05 |
| A harness session's or a note's body | **digits, exactly as today** | not closed, not widened; its claim holds the token | sub-question (c) |
| A bare number in a chat with none of the rule's signals and on no Contacts card: "Ana N", a pronoun, a line that is only digits, 7 or 8 digits after an add, two numbers with only a space between them, somebody else's line with no owned phone word and no run of 9+ the vault holds | **digits, exactly as today**, in the body and the prompt | not closed: a miss over a rewritten line; a model's `phone` value for it still becomes a token | `test_these_are_not`, `test_no_line_changes_in_anyones_words`, `test_a_bare_line_stays_in_clear…`; on the last scratch Sleep those lines were the only digit runs left in a body |
| A body stored before the switch | **digits, exactly as today** | never moved: a stored line is not re-read, on, off, or with the vault lost | `test_round_3_old_bare_lines…` |
| The 5 `phone` claims already in clear | **digits, in git for good** | not touched; a page's clear value becomes the token when the person restates it | `same_number` |

The reasoning and the owner's question are ruling 55's.

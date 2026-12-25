<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Pages, the schema, names and joins

### Markdown, not a database
Wikilinked `.md` files with YAML frontmatter, git-versioned. **The filesystem is the single source
of truth** — the API reads and writes the same files the Sleep cycle does. At personal scale
(hundreds of entities) the LLM follows wikilinks; it doesn't need Cypher. Zero infrastructure,
human-readable, portable, Obsidian-compatible.

**Every page write is atomic** (audit 2026-10-02 A02): `markdown_parser.write` stages the whole
document in a hidden sibling `.<name>.<random>.tmp` (never matched by a `*.md` scan), fsyncs it and
`os.replace`s it over the page, keeping the page's permission bits and writing through a symlink to
its target. A failed write leaves the old page byte-for-byte and removes the temp file. The
directory is not fsynced: the guarantee is "never a torn or empty page", not "the rename survives a
power cut". `markdown_parser.write_new` creates a page without ever replacing one (a hard link of the
staged file, `FileExistsError` if the name is taken) — what new episodes use (K01, below).

**A bank's boundary is its directory** (audit 2026-10-02 A04): exporting (`bank_registry.export_zip`) and
duplicating (`duplicate_bank`) a bank never follow or copy a symlink, at any depth and whatever it points at, so a
link inside a bank can never pull a file from outside it into an archive or a copy.

**An export, plain or password-protected** (ruling 111d, G279; `api/services/sealed_export.py`). `POST /banks/{name}/export
{"password"}` answers the same zip as `GET` does, inside an `age` file (`.zip.age`): age v1's own password mode (scrypt, then
ChaCha20-Poly1305), through `pyrage`, pinned by hash. Any `age` program opens it, with no Cicada: `age -d -o memory.zip
cicada-<bank>.zip.age`. The password is 12 characters or more, read by a child process on its standard input, never in
an argument, a log or an answer, and nothing keeps it: lose it and nobody opens the file. The route answers this computer
only. The file is opened again and compared before it is handed over. **The plain zip is never on disk:** it goes to that
child as it is made, so a crash, a full disk, or a program holding a file open on Windows leaves none behind. The
library works in memory: 2.1 GB for a 317 MB zip, 3.4 GB for 1 GB, over which it is refused in words. **What both kinds
hold is the same** (next paragraph); hidden numbers are out of either, because the bank holds tokens and the vault is
outside it. An export carries empty folders: `git gc` leaves `.git/refs` with no file in
it, and without that folder git calls the exported history no repository (until 2026-12-11 it was lost that way).

**An export is a copy to keep** (proposed ruling, `TODO.md`; `api/services/export_copy.py`). By default it holds the files
as they are now and no git history, so neither a password taken out with Remove nor a conversation in Recently Deleted is
in it. What `sensitive_text` finds is masked as `[held back: <kind>]`, sure or not, kept or not (*Keep it* keeps it in the
memory, not in a file that leaves it), through `sensitive_purge`'s structured removers, so a masked page still parses: a
confident, distinctive, rare value from every file, any other from its own conversation and from what cites it. A value on
a file that does not parse, in a key or in a file name goes as plain text. The hashes of a masked conversation go too: with
every other word in the file, a hash finds a short password by trying. Also out: a locked note's words from before the lock,
and databases. The bank is only read. A file that cannot be checked stops the export (500, in words). `GET
/banks/{name}/export/contents` counts it all first: `{pages, conversations, masked: {<kind>: n}, lockedNotes}`, never a
value. `?history=true`, or `"history": true` beside a password, gives the whole folder byte for byte with its git history,
nothing masked; the sheet says so, and only a plain `true` asks for it. A value more than three other conversations hold is
a word of this bank and is masked only where it was said (`RARE_CONVERSATIONS`), as everywhere else. The file's layout is
unchanged: one top folder named after the bank. There is no command-line export.

**A memory as one file, for the person's other Mac** (proposed ruling, `TODO.md`; G279; `api/services/memory_file.py`,
`sealed_memory.py`, `routers/memory_file.py`). `POST /banks/{name}/export/for-my-mac {password, numbers, recentlyDeleted}`
answers a `.cicada` file: a stored zip of `cicada.json` (format, purpose, version, day: readable before the password, no
name and no count), `key.age` (a key made for this file, sealed by the password) and `memory.age` (everything else, sealed
to that key, so it streams: 400 MB in about a second in 20 MB of memory). Inside: `history.bundle` (a git bundle, never a
`.git` folder), `outside.json` (what lives beside the memory: the deleted list, the hidden numbers, Recently Deleted) and
`contents.json`, with each part's size and SHA-256. The memory is only read: what git has not saved yet goes into one
commit in a scratch repository that borrows its objects. Hidden numbers and Recently Deleted can be left out; without the
second, their words are rewritten out of the file's history too. **Never in it:** sign-ins and keys, contact photos,
activity traces, derived indexes, and a locked note's words beyond what was kept before the lock. A password, always.

*Opening one* takes three steps, on this computer only: `POST /memory-files` (the bytes, to `$CICADA_HOME/incoming`, a day
at most), `…/open {password}` (what it holds and what can be done with it: `can`), `…/use {as}`. A Mac whose memory has no
conversations opens it as a memory of its own (`open`, a new id); one that has some goes through the bring-in's review
(`bring_in`, `headless/reach.md`); the same memory, known by its first commit or by an earlier bring-in, is never brought
into itself (`beside`, with `why`). A newer format, a wrong sum or size, a cut file, a link, a nested repository or a
password that asks for too much work is refused in words before anything of the person's changes; a part this Cicada does
not know is named, never dropped in silence. Exports from before this file open too (`.zip`, `.zip.age`), taking only
objects and refs from their `.git`, never its config or hooks. The two Macs do not stay in step afterwards, and the sheet
says so. There is no command-line form.

**Pages for someone else** (proposed ruling, `TODO.md`; G279; `api/services/for_someone.py`). `POST
/banks/{name}/export/for-someone/look {pages}` answers every line those pages would give, a project standing for its
pages (people, saves and proposed pages unticked): the paragraphs, the key facts and the current facts, each with its day
and a state. `go`: the person's own to give, meaning a fact they said or wrote, or a line whose every conversation is
between them and their AI apps. `others`: somebody else said or wrote it (a message, a meeting, an invite, a saved page,
a paste). `unsourced`: no conversation is on record. `never`: a password, card, ID, phone number or a locked note's
words, a line that repeats a conversation (`said`), one somebody sent (`received`), or one that rests on a conversation
that is gone (`gone`: it can't be compared); a secret answers only its kind, never its words, and no request moves any of them. A page
whose own name is one of these gives nothing (`nameStays`). `POST …/export/for-someone {to, lines,
password, of}` takes the ids of the lines the person left ticked, works them out again from the memory and refuses all of it
(409 `changed`) when one is no longer there, so what was read is what goes. `of` is what the look was
asked about: it names the file, and every later file of the same pages carries the same `share`. The file is a `.cicada` for `someone`:
`pages.json` and `contents.json`, sealed like the one above, or as `memory.zip` when `password` is null. Never a
conversation or its id, an earlier version, or a page nobody picked beyond its name; pages go by their place in the file,
not their id, which may be an older name. A line is its words, its day and, for a fact, a tie to another page of the same
file, named by a canonical predicate. **Never the words a fact rests on, nor a line that repeats any conversation**
(`said_words.py`): six words in a row, a whole sentence however short, or what the line puts in quotation marks, compared as
words, whoever spoke. A line is compared with the conversations it rests on and all the ones its page comes from; one with
no record, or written by an agent or the person themselves, with every conversation, because an agent can look one up word
for word and write it down. The conversation is read as it is now, not as it was before an edit. Such a line stays whole,
is listed with why, and nothing is reworded; and a fact that is the person's own sentence is one of them. `$CICADA_HOME/given/<memory id>.json`
(`given_away.py`) keeps to whom, when and which page and conversation ids, no words, so a later Delete can say whose copy
stays; it goes with its memory.

**Pages somebody else sent** (proposed ruling, `TODO.md`; G279; `api/services/from_someone.py`). Opening a `.cicada` for
`someone` answers `can: "receive"`: its title, the name it claims, the people here, and every line, to be read first.
`read` holds the file to its shape (sums, types, 60 pages, 40,000 lines, 6 million characters, 32 MB) and writes every
string again as one line of plain words: no line break, link, picture, comment, code block, number token or character that
turns text around. Anything else is refused whole (422 `damaged`). `POST /memory-files/{id}/use {"as": "bring_in",
"from": {"page"} or {"name"}}` needs the person's own answer to who sent it, never their own page. `as_memory` then
makes a small memory of it: one episode, `source: received`, where every turn is `speaker:<name>:`; pages with
`received: {from, page, share, made}`, their paragraphs opening *<name> wrote:*; facts with `observer: external:<name>`,
`source_trust: external`, `origin: received`, their day, and a `speaker` span into that episode. A fact with no tie is
kept under `states`, which no rule reads. The bring-in carries it across with `received` in its plan: nothing is ticked,
no conversation is matched, the person's page is never offered, and a pair left unticked goes to `_merge_rejected.yaml`.
`share` is the same in every file of the same pages, so the review offers to take the earlier one out first
(`apply {"replace": <mergeId>}`, refused when the person changed what it brought).

**One door for conversations** (G281 stage 2, slice 1; `api/services/private_store.py`). Every read, listing and write
of a conversation goes through `private_store`, so a later slice can seal them behind it; until then each call does what
the code it replaced did, byte for byte. A conversation is still named by `<memory>/episodes/<id>.md` (ids, citations by
position, sync by hash, revisions), whatever is stored there. A memory may name its format in `_format.json`; none means
format 1, plain. One this Cicada does not know, or an `episodes` that is not a folder (the sealed layout), is refused in
words by every door call (`UnknownFormat`, 409 `memory_format`), never read as empty: a backend that starts on it answers
every request but `/healthz` with why and writes nothing, and a switch to it is refused. A tripwire (an audit hook) sees
any open, listing, rename or removal inside the folder that did not come through the door: in tests it raises and fails
the test even when the code swallowed it; in the app it is logged once per place, by file and line. Files not moved yet
are on `private_direct.STILL_DIRECT`, which only shrinks (`test_private_store_lint`); code that moves a memory's bytes
without reading them (a size, a mode) walks it inside `private_store.raw`. Git and SQLite are out of the hook's sight and
go through one function each as they move.

**The same door for what `~/.cicada` holds** (G281 stage 2, slice 2; `api/services/home_areas.py`). Beside every memory,
`$CICADA_HOME` keeps much of what it says in other shapes: queues, caches of pages read, sync packs, Recently Deleted,
logs, contacts and the phone-number vault. Every top-level name Cicada makes there is in one of four lists, each with
what it holds or why: `PRIVATE` (can hold words: through the door), `PLAIN` (never words: model weights, launchers, the
release, sizes, switches; and every `*.lock` and `*.sock`), `KEYS` (sign-in keys, tokens, salts: their own door, never copied by a
backup) and `OUTSIDE` (written by another program: an engine's own home, the app's chat pictures). `test_private_home_lint`
refuses a name in no list. A `PRIVATE` or `OUTSIDE` name also says what a hard delete does with it
(`forget_reach.HOME`, `test_forget_reach`), and so does every file of a memory (`forget_reach.BANK`). `private_store.home(...)` names a path there without making it; `write_bytes`/`write_text`
(atomic, 0600), `append_text`, `open_append` and `connect` (the one SQLite open there) join slice 1's calls, which take
these paths as they are. Nothing is sealed yet. The tripwire also watches a private name under the current
`$CICADA_HOME` (a hidden temp file beside one counts as it) and `sqlite3.connect`; files not moved yet are on
`private_direct_home.HOME_STILL_DIRECT`, kept apart from slice 1's list, and it only shrinks. What the 17 Dec backup
decision copies sealed after slice 5 (the vault, the delete lists, the settings) is `home_areas.BACKUP`; keys never go.

**The memory folder is the person's alone** (G276, owner 2026-12-10; `api/services/private_folder.py`): folders 700,
files 600. Made with the system's defaults it was 755 and 644, so any other account on the computer could read it. The top
folder is shut when a memory is made (`scaffold_bank`, `duplicate_bank`, a copy's `bootstrap_from_bundle_sync`,
`install.sh`) and again at every start, before anything else is done with it; that alone keeps other accounts out of
everything below. 45 s after a start a background pass takes the others' bits off what is inside, which is also the upgrade
for a memory made before this. New pages are born 0600 (`markdown_parser._stage`); a file written some other way (git's
index, an editor) is shielded by its folder and tightened by the next start. It only removes others' access (`mode &
0o700`): a git object stays read-only, a hook stays executable, git sees no change. Not a process umask, because the backend also
runs programs that write in the person's own projects. Left alone: symlinks, a file with another hard link, another account's
files, a file system with no modes (Windows, exFAT), and a "memory folder" that is the home folder or above it. It does not
protect against a program running as the person, nor encrypt anything. A folder shared with another account on purpose stops
being readable there at the next start.

**A memory that moves keeps what Cicada keeps beside it** (G278, 2026-12-11; `api/services/memory_place.py`). Much of a
bank's own state is in `$CICADA_HOME`, in files named by a hash of the bank's real folder: deletions (`tombstones/`,
`recently_deleted/`), `sync/`, the connectors' cursors, `sleep/`, `continuity/`, the search model's choice and more. Moving
the memory folder, or renaming the bank, used to leave all of it behind without a word, so a deleted conversation could be
captured again. `memory_places.json` now notes each bank's id and folder, and the first step of every start renames the
entries of a bank that moved (a rename in the app does it at once). Entries are found by the hash in their name, never from
a list, so a store added later follows if it keeps one of these name shapes: `<bank>-<8 hex>` of `sleep_local.bank_key` or
`continuity_sessions.bank_file_id`, or a cursor's `-<12 hex>`. A copy is not a move: while the old folder still holds the
bank, its state stays there. Something already written under the new name is set aside as `.aside<n>`, never deleted. To
move a memory by hand: stop the backend, move the folder, point `CICADA_MEMORY_PATH` (`api/.env`, the launchd plist or
systemd unit, each agent's MCP entry) at the new one, start. A link at the old place keeps programs that started earlier on
the same files, since every store resolves it. Such a link is also a trap: copying the old place copies the link.
So a backend whose home is a scratch one (`HOME` is not the account's, or `CICADA_HOME` is in a temporary folder) refuses to
start on a memory the account's own `memory_places.json` lists (`memory_place.refuse_live`).

**An episode's two dates** (TODO ruling 39, owner 2026-10-24). `timestamp` is the item's own date where its source
gives one (published, created, sent, saved, happened) and `received_at` is when Cicada received it, aware UTC, written
once when the file is created (`episode_ids.create_episode` → `stamp_received`, right after `timestamp`; `turns` stays
the last key) and kept by every later edit. Both sit in the frontmatter, outside the content hash, so no G118 span
moves. A feed item also records `published_at` (its `timestamp`'s source) and its url-index entry keeps it beside the
ingest stamp `saved_at`; a save keeps `saved_at` / `added_at` as before. Episodes from before the ruling have no
`received_at`: unknown, never inferred (`capture-and-sleep.md`, "Both dates on every episode").

### Entity schema

```yaml
---
type: person | project | company | concept | tool | deadline | skill | location | media | directory
status: active | decaying | archived | dropped
confidence: 0.85
created: 2026-01-10
last_referenced: 2026-03-22  # when it was last said (a conversation's date, not the day Cicada read it)
decayed_through: 2026-03-29  # silence charged through this day (TODO ruling 1)
learned_on: 2026-03-29     # the day Cicada read the last mention; age counts from when it was said (capture-and-sleep.md)
faded_by_age: 2026-03-29   # only when its own age took it below 0.4: fades and archives without a question
read_late: 2026-03-20      # only between a late read and the decay pass that places it on its day (read on time)
decay_rate: 0.05           # per-entity, not global
decay_class: active        # evergreen | durable | active | volatile (G66)
source_episodes: [ep_2026-01-10_001]
tags: []                   # open set, freeform; never a saved list's name (that is `folder:` / `collections:`)
related: []                # duplicates wikilinks for programmatic access
version: 3
claims_ledger: {claims: 5835, hash: 1a2b3c4d5e6f}  # only on a page whose older claims live in its ledger
facts_ledger: {facts: 1200, hash: 1a2b3c4d5e6f}    # only on a page whose older facts live in its facts ledger
---
```

**Entity types are a closed set of 10** (`api/models/schemas.py::EntityType`): `person`, `project`,
`company`, `concept`, `tool`, `deadline`, `skill` (procedural memory / preferences), `location`,
`media` (ingested item with an agent-generated summary), `directory` (a filesystem path, split out
from `location` in G18). Stage 1's model picks the word; a name's shape never decides it (`@acme_labs` can be a company). One prompt line
says a language's built-in is no entity (ROR-41).

**The set is held where a type comes from a model (2026-10-17).** A plain-JSON engine is held only by the
extraction prompt's list, and a model's `organization`, `product` or `program` once reached a page unchanged.
`entity_types.producible` is the one coercion (`organization` → `company`, `product` → `tool`, `program` → `project`,
an unknown word → `concept`), applied at extraction (`entity_extractor.sanitize_entity_type`); where a page is born
from a model's word (the Sleep create branch, an inbox answer that creates a page) `entity_types.in_set` keeps any of
the 10 and maps only a word outside them — the decay-class rail's two places. A bank with pages from before is repaired by the person: `python -m api.scripts.repair_entity_types
--bank <path>` (dry run, counts and type words only; `--list` adds page ids for their own terminal; `--apply` one
`cicada` commit, `maintenance/entity-types`; `--as <id>=<type>` overrides the mapping for one page). Only `type`
changes; a page dirty in git is skipped; it refuses while Sleep runs.

**Two exclusions matter (G17).** `deadline` still renders for legacy pages but is **no longer
produced by Stage-1 extraction** — `PRODUCIBLE_ENTITY_TYPES` excludes it; due-dates attach as a
`due` claim on the relevant project instead of spawning a standalone entity. `media` is likewise
excluded — it comes from the ingestion path, not conversation extraction.

**A saved list is provenance, never a tag or a hub (owner 2026-10-19: "the video was taken from this playlist and that's
it … a property of the markdown").** A media page records every list it was saved from — a YouTube playlist (Watch
later included), an Instagram collection, a Pinterest board, a Reddit subreddit or saved list, an X or LinkedIn
export's list, a browser bookmark folder, a device's Safari tabs — as `collections:` (in the order it was saved from
them) with the first also its `folder:` (every older reader, the Sources page's grouping among them, knows only
`folder:`; a page from before `collections:` holds its `folder:` alone, `id_utils.page_lists`). A later save of the
same URL from another list — a second playlist in the same export, a re-import, the person's agent reading Watch
later — appends that list through `media_ingestor.add_collection` (and makes it the `folder:` of a page that had
none). A batch's repeats are appended after its new pages commit, in one admitted transaction
(`append_collections`: write admission, then the page lock, through their own `user` commit, 500 pages a commit, off
the event loop); while Sleep holds the pages nothing is appended and the next import or sync derives it again. The
agent's Watch later read appends inside its own admission and page lock. A list the page already holds changes
nothing.

**A list of saved posts has one small page of its own (G246, ruling 81, owner 2026-11-24: "maybe a small entity page that has all
the saved posts would be good … i want to somehow see saved things somewhere even if i haven't referred to them yet";
`list_pages`, behind `saved_posts.HIDE_POSTS`, off).** This amends the paragraph above only to the extent that a list of *posts*
(a site's bookmarks, likes, reposts, saved posts — X, Instagram, LinkedIn, Reddit, Pinterest, TikTok) and each folder, collection
or board such a site files saves into (`save_folders`) may have a page about the list itself; the page is no tag, no `member of`
edge and no hub. **Ruling 81a (owner 2026-11-25) widens it to every kind of list, every saved thing keeping its own page**
(`list_pages.kinds`): YouTube's Watch later, Liked videos, Playlists and each playlist (a folder of Playlists), Substack's saved,
GitHub's stars and own repositories, each browser's bookmarks and each bookmark folder (the folder's full path as the page holds it),
each feed (a folder of `rss.feeds`), each door's books, beside the post sites' lists and folders. **Which list a page is on and what
sits inside it is one derived answer** (`list_pages.groups`, never stored): `lists` (key = the page id `page_id(stream, folder)`, so
a list exists before its page; `parent`, `count`, `newest`, `mark`, `kind_noun`, `has_page`, `members` newest first by the item's
own saved date with an unknown date last, `inside`), `of_page` (most specific first) and `earned_of`; a member is outside its list
when `saved_posts.earned_saves` says it earned a place (ruling 81 (b)(ii)'s signs, asked of every saved item, not only posts). The
graph, Clusters and Home read only that. The writer is on (`list_pages.ON`, 2026-11-26, after the graph's bubbles, #930); `False` turns it off.
`list_pages` is the **one writer**: `type: media`, `media: {kind: list, media_type: list}` (no link), `origin: list` (never a
list's own origin, or the page would be a member of its own stream), an id `list-<stream>[--<folder slug>-<hash>]` (a pure function
of the list, so two computers agree; never `media-`, which `inject_media_edges` and `link_enrichment` glob), `tags: []`, the list's
address in a `list:` block (`site`, `stream`, `folder`, `source` — the origin whose mark the page wears —, `label`, `named`) and one
fixed sentence for a body ("Posts you bookmarked on X."). **Nothing that can go stale is on the page:** its count, newest day,
last read (outside every bank, per Mac), a folder's reason and its newest rows are read from the saves every time the page is
served (`list_pages.block`, one `channel_items.items` read, so the number is the one the cards say). It is born when the list's
first item arrives and not before, written again only when the list's own name changes (a name the person gave stands), and
archived with `retired_by: source-removed` when its source is removed (`retire_source`, one undoable commit; a page in any status
holds its key and is never made again or woken). It is never a stream member, a hub member, a file or a link count
(`source_overview.is_files_media` reads its origin), quiet, merged (`entity_merge` and `page_join` refuse), asked about
(`inbox_service._subject_quiet`) or given facts by Sleep (`entity_resolver` treats it as a file page: its name is no one's). The
writer runs only on the home (a replica refuses), never into a demo bank, inside write admission and the page lock, one commit per
batch under `cicada` (`sync/list_pages`), retried while Sleep holds the pages. **Dark, it writes nothing**: no file is born while
`HIDE_POSTS` is off, so no reader of the pages folder can show one; the first sync after the flip makes every list's page. Its
triggers are the backend's start, a read of `GET /sources/streams`, a list read recorded (`cicada_record_saved_list`, after its own commit, only when
it saved something), a save noticed in a site (`POST /sources/site-save`, after the save is stored) and the end of a Sleep run (beside the file
pages' writer, after the write flag is down): each asks `list_pages.start_sync` with a short settle, so a burst is one run, in the writer's own
commit, inside write admission, retried a minute later when Sleep holds the pages (all a no-op until the flip, on a replica and on a demo bank).
No operation of the person's today removes a post list's source (turning a list off keeps its page, forgetting the followed accounts is a different
list), so `retire_source` has no caller yet; a list whose stream leaves the table is retired by `sync` itself. An agent's write to such a page is
refused on every door (`mcp.md`, "A list of saved posts' own page, for an agent").

**Provenance never makes a hub.** Stage 5.6 makes any tag shared by `hub_tag_min_members` (5) active pages a
`topic-<tag>` hub with a `member of` edge to each, and the media writer used to put `sanitize_id(folder)` in `tags`
(the Netscape parser the raw folder name), beside the media type and the capture door's origin — so every list,
media type and door with enough saves became a hub. `id_utils.provenance_tags` names those tags: a page's list tags
(`list_tags`: the raw name and slug of each of its lists), and on a `media` page its `media.media_type`,
`media.kind`, `origin:` and a door's stamp (`<browser>-bookmark`, `bookmark`, `safari-tab`) — each repeats a field
the page holds. `write_media_entity` no longer writes list tags; media-type and origin tags stay on the page (readers
filter by them), but the hub tier (`hub_builder._topic_tags`) gathers no page by any provenance tag, so a bank's list
and provenance hubs go at its next Sleep. A tag the person or Sleep wrote for meaning — any tag on a non-media page,
any other tag on a media one — still makes its hub. **One topic is one hub (owner 2026-12-04, "clean these up"):**
`hub_builder.tag_keys` folds a tag's spellings into one key (`Python` and `python`; `agents` into `agent` only when
`agent` is a tag too, so `robotics` alone is never cut short), named as its pages spell it most (`topic_title`: `AI`,
`Open source`); a tag that repeats a type hub (`tool`, `company`, `contact`… `TYPE_WORDS`) or says how a page arrived
(`bookmark`, `saved`… `NOT_TOPICS`) on any page makes none. The retired files go at the next Sleep through the tier's
own stale-file pass. An existing bank is repaired by `python -m
api.scripts.repair_list_hubs --bank <path>` (dry run: counts only — pages to untag, tag hubs on disk, and those the
regenerated tier drops by kind, `list_hubs`, `provenance_hubs`, `other_hubs`, or adds, `hubs_to_add`; `--apply`:
strips only list tags, never `folder:`, `collections:`, the body or claims, regenerates the hub tier through
`hub_builder.regenerate_hubs_and_index`, and commits pages, hubs and `_index.md` under `cicada`,
`maintenance/list-hubs` — pages written and committed 500 at a time, the hub tier in the last part; a page dirty in
git is skipped unless its only change from HEAD is this repair's (an interrupted run's, adopted and committed); refused
while Sleep runs or when git cannot list the dirty pages; a rerun changes nothing — `list_hub_repair`).

**Status lifecycle:** `active` → `decaying` → `archived` → `dropped` (user-dismissed, never
resurfaced).

**The body (layout v2, with the article, G194 2026-10-09).** H2 sections in a fixed order (`entity_body
.CANONICAL_SECTIONS`): `## Summary`, `## Article`, `## Key Facts`, `## History`, `## Related`, `## Links`,
`## Open Questions`, then any hand-added section, then the claims fence. Above the line (conceptual — never a `---`
in the file, which after a paragraph is a setext heading) is compiled prose: the Summary is the lead (the card's
header) and `## Article` holds `### <title>` sections of paragraphs with inline `[[links]]`, both rewritten freely
by the article writer (`entity_article`, `capture-and-sleep.md` *Pages as articles*). Below it is the record — Key
Facts, History, Links, Open Questions, Related, claims — unioned deterministically and never shortened by a writer.
A page without an Article is the v2 fact sheet — a stub (one conversation, under the writer's material floor) or
a bank with articles off; a page on 2+ conversations or with enough material, new pages included, gets the Article
(2026-10-17, `capture-and-sleep.md` *Uncapped*). Nothing reads the two differently except the writers below.

`article: {v: 1, hash: <12 hex>, written: YYYY-MM-DD}` stamps the lead and Article as the writer left them
(`entity_article.stamp`). While it matches, the page is machine prose: no summary or legacy rewrite touches the lead,
`bound_summary` and the deterministic merge keep it at any length, and a renamed link restamps it
(`entity_merge`, `entity_article.carry_stamp`). When it no longer matches — a person edited the lead or Article, or
wrote an Article by hand — `entity_body.has_human_prose` is true: the page is additive-only, like any hand-edited
page, and the writer leaves it alone.

**Agent page edits (G198, owner ruling 2026-10-14) — prose is no longer Sleep's alone.** An agent changes a page's words or
aliases through `cicada_edit_page` (`mcp.md`), one writer, `page_edits`: it reads the page file's own body
(`parse(ledger=False)`), edits only the prose before the claims fence and puts the fence and everything after it back as it
was, so the fence and the claims ledger are never re-rendered (a write from a body read without the ledger leaves every ledger
line where it is). A harness on the person's trust list (`page_editors`, `$CICADA_HOME/editors.json`; until the person changes it — no
`trusted` key — `claude-code` and `codex` are on it, owner 2026-10-14; once changed, even to empty, their list is the list;
an unreadable file trusts nobody; written only by `PUT /settings/editors`) writes at once; any other agent's edit is a `page_edit` inbox item (`features.md`). What keeps
an edit through Sleep, in the frontmatter:

- `corrections: [{old, new, by, on}]` (≤ 30, newest kept) — an `old → new` fix the edit pinned (`pin`, default on with `all`;
  `old` ≤ 200 characters). Every machine prose writer — Stage 3's update (`conflict_resolver.apply_changes`, on every branch,
  before the stamp and the provenance refresh), `page_article_rebuild` and `source_rewrite` — applies them to what it is about
  to write — the article writer's payload first, lead, paragraphs and their G118 records together
  (`page_edits.correct_article`), so a corrected paragraph keeps its evidence, then the whole prose
  (`apply_corrections`: exact, whole-word at a word edge, idempotent when `new` contains `old`, never in `## Related` or
  the claims, never on a heading or code-fence line, and a fix whose result would change the text's `page_edits.shape` —
  claims openers, where the claims block starts, the `#`/`##` headings, an open fence — is skipped) — and the article writer is given them as `CORRECTIONS` with one more rule line (its prompt is
  byte-identical without them). A word-level fix restamps a stamped article (`entity_article.carry_stamp`), so the page stays
  the writer's and keeps growing with the fix in. A later edit whose `new` is a pinned `old` drops that pin.
- `aliases_removed: [{alias, by, on}]` (≤ 50) — like `sources_removed`: Sleep's alias merge (`page_edits.keep_aliases`) and a
  page merge (`page_edits.carry_marks`, which also carries both pages' corrections) never add a removed alias back; matched
  case-insensitively with accents kept. Adding the alias by an edit lifts the mark.
- **An alias that names a different thing (2026-10-29, `wrong_aliases`, G209).** When the record holds two pages as two
  things — a judge's related/different on their alias lead, a relation claim on either page (`entity_relations.known`),
  the person's rejection, or a cited check that settled the pair — and one lists the other's name as an alias, Cicada
  proposes removing it: one `page_edit` item (`origin: wrong_alias`, `proposed_by: cicada`, "Cicada suggests a change to
  …"), applied or left by the person (G198); applying it goes through the ordinary apply path, so it lands in
  `aliases_removed`. Leaving it writes `aliases_kept: [alias]` on the page in the same commit, and it is never proposed
  again; nothing is proposed while one is open or once the alias is gone. **Since 2026-12-22 (owner) Cicada carries out its
  own such suggestion** when the proof still holds as it acts (`alias_collisions.suggestion`, `capture-and-sleep.md`); what
  it may not settle stays the person's, as before. Sleep's alias writer
  (`conflict_resolver._new_aliases`) never adds, as a NEW alias, the name of a page the record holds apart from this one
  (one `is_file`, then the two pages' claims and the rejection list only when that page exists).
- `human_edited: true` — set when an edit rewrites the Summary or an Article section whole: the page is the editor's from
  then on, additive-only, as a person's edit of those halves already makes it. The record sections need no mark.

**How a link is drawn: the link-title grammar (owner rulings 2026-10-14).** A link on a page may name its *view* in its
standard markdown title, so the line stays a working link in git, GitHub, Obsidian and every other reader (research-hub's
grammar, extended): `[T](url)` is a link that names no view, drawn by context (below); `[T](url "mention")` draws site
icon · site · title inline; `"url"` the plain link, chosen (owner 2026-10-26); `"bookmark"` a card; `"embed"` a video's
own player or a PDF's card (owner 2026-10-26; on anything else research-hub's reading, a screenshot);
`"screenshot"` a picture of the page, `"screenshot 2026-10-14"` the one from that day (else the nearest earlier, said in
words); `"captures"` every capture, oldest to newest; `"look"` / `"look 2026-10-14"` a saved look (G196) of the URL.
The title is exactly `<view>` or `<view> <yyyy-mm-dd>`, lower
case, a date only with `screenshot` or `look`; any other title is a real tooltip and means a link. A block view is drawn
as a block only when the link stands alone on its line (after a list marker, before an optional ` — note`); in a sentence
it draws as a mention. A bare URL or `<URL>` reads as its address (`example.com/guide`). **One grammar, two sides:**
`api/services/link_views.py` and the app's `LinkGrammar` (`LinkView.swift`) both read
`api/tests/fixtures/link_views.json`. **Sleep writes plain links** — context decides how one is drawn
(`link_views.drawn` / `LinkGrammar.drawn`, the fixture's `drawn` cases; owner 2026-10-26, Notion's model, nothing
written): inside a sentence a mention, alone on its line (a paragraph or any bullet, before an optional note) a bookmark,
a bare URL its address, never an embed — and a view word is written only on purpose: by an agent through
`cicada_edit_page`, or by the person's choice from a link's view menu (Mention, Bookmark, Embed only for a video or a
PDF, URL, then the capture views; `POST /entities/{id}/edits`, `api.md`), which is a pinned `corrections` row (`[T](url)`
→ `[T](url "bookmark")`; always the word, even where it matches today's default), so Sleep's next rewrite writes the view
back. The three backend link readers
(`entity_body`'s `## Links` dedup, `page_sources`, `site_sources`) read a titled link by its URL
(`link_views.LINK_TAIL`); recall's quotes drop the view word (`link_views.plain`) while `cicada_recall_detail` keeps it,
since an edit copies its words from there.

**A page's link facts.** `page_links.facts` answers `GET /entities/{id}/links`: per distinct URL in the served prose (code
fences out, ≤ 200), the views it is written with, its site (`reading_hosts.site_of`), and — when the person saved it — the
saved `media` page (matched through `url_index.json` by `media_ingestor.url_hash`, the one normaliser): `pageId`, its
name, `## Description` (else Summary), `savedAt` (the person's own save date, else ingest), `readAt` and its stored
picture (`entity_picture.media_picture`); the looks saved of the same URL (`looks[]`, newest first: id, day, the
screenshot's `/design/<id>/image` path, the palette); `captures[]`, empty until site exploration lands; and `icon`, whether
the page's icon route serves the site's mark. Nothing is fetched to answer: a link Cicada never read carries only its
site (ruling 3). **`read_at`** on a media page is stamped by `link_enrichment` when it read the site's words (the in-cycle
summary of a fetched page, or the backfill's fetch-and-summarise); a page the person's agent read keeps `read.at`, which
the facts fall back to.

An edited item's G118 row goes (`section_provenance.refresh`: its exact-text guard no longer matches); the edit's own
provenance is its commit (Git, below).

### Same name, different things — the qualifier (G227, owner 2026-10-29)

When two or more pages that are not `dropped` share a title (case, width and spacing folded), each is shown as
`<name> (<qualifier>)`, Wikipedia-style — "<name-a> (IDE)" / "<name-a> (program)". **Derived on read by one function,
`same_name`, never stored:** the page's `name:` stays clean, nothing writes a file. The qualifier says only what the
record holds, never a guess, in order: the head noun of the page's own first sentence when it reads "<name> is
a/an/the …" (`described_as`; never for a saved link, whose description is the site's blurb); a person's current
`works-at`/`studies-at` claim; a saved link's site, then its site and first path segment (a real domain only); the type
as a word (`tool`, `saved link`, …); the type and the month first heard of (a saved link: the day saved); last, a number
in creation order. Each page takes its first rung; two that would read alike step down together. The map is cached per
bank on the `entities/` directory's own mtime (every write is a rename into it — the card ETag's rule); a rebuild reads
titles from `search_index.entity_names` (no bank-wide parse) and the colliding pages only; `graph_builder`'s full build
primes it from the pages it already read (`same_name.prime`, keyed on the stamp taken before the read). Measured on a copy of the
owner's bank (8,067 pages, 5,722 live): 33 live collision groups, 76 pages (38 / 86 counting archived); 18 groups are
two saved links of one title, 15 a saved link or a concept beside a tool, company or project. Held map 0.006 ms;
rebuild after a write ~35 ms p50 on a warm index.

**A tag in the app, text at the doors (owner 2026-10-29).** "If I search <name-a> I should get both results. But for
the agent there has to be distinction. I guess the parenthesis is not really needed." The stored title is the plain
name and so is every title the app draws; the qualifier is a `Tag` beside it (DESIGN_RULES §9 2026-10-29, DR-44).
Searching the bare name returns every page with it, each with its `qualifier`. Agent doors (recall, `recall_detail`,
Ask, the CLI, `/v1`, inbox lines) keep "<name> (<qualifier>)" and the id in text. A page Stage 2 makes for a mention the
person said is none of the existing pages keeps the clean title under a distinct id (`<slug>-2`), never
"<name> (another)" (`entity_resolver._another_id`); a relation-only person's role title ("<role> (another)",
`role_people`) is unchanged.

**Links resolve by id (G227).** `id_utils.build_name_index` lets a page's own id win its key over another page's name
(a saved link titled like a tool once took the tool's id by listing order) and records every name two or more pages
answer to in `NameIndex.ambiguous`; `resolve_entity_id` never resolves such a name, `link_targets` names every page it
can mean. Stage 5.5's `mentions` edge from a bare `[[<name>]]` goes to the one page the linking page already relates to
(`related:`), else nowhere — never to a page picked by listing order. An agent's link is written by id with its
qualifier (`[[<id>|<name> (<qualifier>)]]`, `cicada_ask`'s citations); the app's link to a shared name asks which.

### Any join can be undone — merge, split, undo (G227 follow-up, owner 2026-10-29; `page_join`)
The owner: two things with one name that one page had absorbed "can be merged and stuff down the line, or entities can
be separated if they were joined". One module, three moves, each **one commit** the person can take back:

- **Merge** (`page_join.merge`): the one merge primitive (`entity_merge.merge_entities` — claims with their ids,
  evidence spans and history, sources, aliases, pictures, looks, every backlink and edge; every frontmatter list on the
  absorbed page is combined with the survivor's, such as `repos:` or `collections:`, unless a step of its own carries
  it, `entity_merge._carry_lists`), committed alone; any
  "different" pair (`_merge_rejected.yaml`) or split between the two, and a held mention's "Another one" under either
  name (`pending_store.clear_apart`, #546), is lifted — the person has now said they are one.
- **Redirects** (`page_redirects`, `<bank>/_redirects.yaml`, `{redirects: {old_id: new_id}}`): **every** merge and
  rename leaves one — `merge_entities` and `rename_references` write it, so the inbox's merges, the dedup sweep and
  `role_people`'s retitle do too, and each commits it with its change (in its footprint). A page that exists always
  wins over a redirect; a chain is followed (≤ 8 hops, never a loop). `id_utils.resolve_entity_file` and
  `mcp_tools._entity_id_for_name` fall back on it, and a door that reads `entities/<id>.md` itself asks
  `page_redirects.current` first (so every MCP tool and the CLI resolve an old id), and `GET /entities/{old}` answers the page it became with
  `X-Cicada-Redirected-From`. Cached on the file's stat: a name miss costs one more `stat` (measured below).
- **Split** (`page_join.split_plan`, `page_join.split`): the person picks sentences (numbered exactly as
  `same_name_split.sentences` numbers them, so its judge's proposal is the starting selection, pre-ticked, never
  applied by itself), claims, sources and conversations; they move to a new page with the **same clean title** and its
  own id (`<slug>-2`, `entity_resolver._another_id`; the G227 qualifier tells them apart, derived on read) and a type
  from the producible set. Moved claims keep their ids and provenance, re-subjected. Another page's link (a claim's node
  object, a wikilink by id or title — rewritten `[[<new-id>|<title>]]` —, `related`, a source's `entity:`) moves only
  where the person said so or its own evidence says which (`reference_choice`: every conversation it rests on moved →
  the new page; every one stayed → this page; otherwise the person says, and unsaid it stays). Graph edges drawn from a
  moved claim or between the two re-pointed pages follow. **A split records the pair as two things**
  (`merge_rejections.add_split`: a `split:` list beside `rejected:` in `_merge_rejected.yaml`). It is read apart from
  `rejected` on purpose — a `rejected` pair is also read as "this NAME is not that page" (`entity_resolver`), and after
  a split the name must still reach either page through Stage 2's same-title judge. `kept_apart` (rejected ∪ split)
  keeps the PAGES apart in the dedup sweep and the person-name review; Sleep's inbox tending never settles or judges a
  split pair (`inbox_tend._merge_rule`, `judge_merge` → `kept_apart`).
- **Undo** (`page_join.undo`): the reverse of the join's commit applied onto each file as it is now — the "Settled by
  Sleep" machinery (`inbox_tend._changed`/`_reverse`/`_reverse_list`): a file unchanged since is put back, the bank's
  lists (`_merge_rejected.yaml` both keys, `_redirects.yaml`) are reversed by meaning (what the join added leaves, what it
  removed comes back), and a change since in the same place refuses the whole undo (409, nothing written, the sentence
  says to merge or split again instead). The undo commit carries `Undoes: <sha>`; the History row of a join reads
  `join` (`merge`/`split`/`undo`) and `undoable` (`page_history`).
- **Who writes.** A remote app only ever proposes (coordinator 2026-10-29). Every write holds the bank's admission and page lock (`page_joins` routes; `_join_locked` on MCP);
  an edit already on a page is committed apart first (`before`). Commits: `Merged pages <day>` / `Split a page <day>` /
  `Undid a page join <day>` under the person (`user/companion_app`) or a trusted harness (its own `Cicada-Author`);
  any other agent's proposal is a `page_edit` inbox item with a `join` payload, applied by the person under
  `[<agent>, user]` with the retired item in the same commit.

**Measured (owner-scale bank copy, 8,079 pages, read-only copy; before = #546's head, after = this branch, two runs each,
same machine):** card open p95 44–47 → 46–50 ms (noise band; the card read is unchanged when the page exists), inbox
load p95 53–60 → 55 ms, a name miss p95 18–27 → 25–26 µs (+1 `stat`), `cicada_recall_detail` p95 116–127 → 116–121 ms.
The split plan of a 32-sentence page: 0.6 s cold, 0.45 s warm — no model (the suggestion pass runs only on the
person's *Suggest what to move*). The first cut took 3.0 s cold, 2.3 s of it importing `entity_resolver` for its
`<slug>-2` rule (now spelled in `page_join._new_id`); what is left is finding the pages that link here (one `git grep`,
~0.27 s, then reading those pages). Split 0.6 s, undo 0.4 s; split → undo, and split → merge → undo → undo, left the bank
byte-identical.

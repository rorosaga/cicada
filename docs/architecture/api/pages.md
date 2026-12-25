<!-- Part of ../api.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Pages, provenance, joins and the card

35 routers mounted in `api/main.py`, plus repo-context and maintenance endpoints. **Read the routers
for the endpoint list** — it is not duplicated here. What is *not* derivable:

**Prose provenance (G118 sections, 1a-i).** Existing `GET /entities/{id}/provenance`
adds `sectionSchema: 1`, `pageBodyHash` of the same parsed body, `sections[]` and
`sectionsPartial`. Section rows report item/recorded/span/reasoning/unmatched counts;
items carry opaque identity, text, server-owned Unicode `bodyRanges`, ambiguity and
expanded G118 evidence. Section statuses are tracked/partial/not_tracked/metadata_unavailable,
independent of the unchanged current-claim totals. Source rows include availability,
conversation/title, current/grown/stale/missing/unavailable/not_checked/gap and optional
`span`. Only a checked span has wash coordinates: raw evidence coordinates are metadata,
not permission to highlight; reasoning has no span. Source checks share the existing
conversation body cache and cap; no derived search/backfill occurs here.
Empty or missing sections with stored records remain visible as zero-item `not_tracked`
rows with `unmatchedRecords`. Sections hidden by any open code fence instead report
`metadata_unavailable`; a closed fence's invalid claim data does not hide prose links.

New item rows are bounded to 128 KiB, with per-section `partial` and honest full counts
if omitted; durable metadata is never truncated. There is no new endpoint/cursor/409.
The ETag retains entities/episodes/git_head, author shape and current day, and adds
`sections3` (including sections hidden by non-claims code fences); server models and defaulted Swift decode
ship together. R-PB11 still applies:
asked on demand, cached in memory, not a Store domain or a new VersionVector component.

**A page's link facts and the person's page edit (owner rulings 2026-10-14).** `GET /entities/{id}/links`
(`page_links.facts`, `storage.md`) is engine-free, never fetches and writes nothing; its ETag is entities + sources (the
URL index) + design, plus `page_links.SHAPE` and the page id. **Not a Store domain** (R-PB11): the app reads it into
`LinkFactsCache` (in memory, by entity id, revalidated on every ask, emptied on a bank switch), so it ships no
`VersionVector` mapping. `GET /entities/{id}/sources/icon/{site}` also serves the site of a page the person **saved** that
this page's prose links to (`page_links.linked_sites`), beside a trusted source's site; never on a `person` or `media`
page (G159), never a site only linked. `POST /entities/{id}/edits` (`PageEditRequest`: `reason` plus the
`cicada_edit_page` body — `edits`, `section`/`text`, `add_aliases`, `remove_aliases`) is the person's own page edit: the
same `page_edits.plan`, under the route's write admission (409 while Sleep holds the pages, G177) and the page lock,
committed alone as `Page edit <date>` with `entities/<id>.md: edited (trigger: user/companion_app)`, the `Reason:` line
and `Cicada-Author: user` — a second door onto one writer, as the CLI is (ruling 21). 400: a request the editor refuses;
409: words no longer on the page; 404: no page. The link-view switcher sends one `{old, new, all: true, pin: true}` row.

**Same name, different things (G227, 2026-10-29; `same_name`, `storage.md`).** A page whose title another page shares
carries `qualifier` and `displayName` ("<name> (<qualifier>)") on `GET /graph` nodes (omitted otherwise; node shape
`+same-name`, folded into the node's `contentHash` only when present), `GET /entities/{id}` (null / the bare name
otherwise; `same_name.SHAPE` rides the card ETag's `extra`), `GET /search` entity and media hits, `GET /projects/{id}`
page rows (`g141-9`), `GET /sleep/runs/{id}/items` page rows (`items-2`, in its ETag; `items-5` adds `change`/`episodes`, `items-6` `steps` and `faded`) and `/ask` citations. **A book's `byline`
(ROR-135):** `GET /graph` nodes of a `media.kind: book` page carry its `book.authors` joined, capped at 120 characters (omitted
otherwise; node shape `+byline`, folded into `contentHash` only when present) — the graph's hover card names the author
from it (`features.md`, "The hover card"). `GET /inbox` items add
`entityDisplayName`, `mergeTargetDisplayName` (a duplicate question's mention is never named as a page) and
`sameTitle` (the pages a question about a shared name names), and their spoken question uses them; `same_name.SHAPE`
rides the inbox ETag's `extra`, so the client mapping (`VersionVector`'s `entities` → `.inbox`/`.graph`) is unchanged
and every client takes one 200. All additive: the stored `name` never changes. **Pick the page (owner 2026-10-29,
`same_name_pick`):** a `merge_suggestion` with `sameTitle` is served with `question` ("Which <name> is this?") and
`options` — one per candidate page still on disk (`key` `page:<id>`, `label` "<name> (<qualifier>)", additive
`pageId`/`pageName`/`qualifier` on `InboxOption`) plus `another` ("Another one"; `none` accepted as an alias).
`POST /inbox/{id}/resolve` with `action: resolve` and one of those keys is a `merge` into that id. `another` keeps that
held mention apart from every candidate on its own pending line (never a name-wide rejection). Any other key is a 400.
`same_name_pick.SHAPE` rides the inbox ETag beside `same_name.SHAPE`.

**Merge, split, undo (G227 follow-up, owner 2026-10-29; `api/routers/page_joins.py`, `page_join`).**
`POST /entities/{id}/merge` `{into, reason?}` folds the page into `into`; `GET /entities/{id}/split-plan?suggest=` serves
the split sheet (camelCase: `sentences[{n, section, text, suggested, reason}]`, `claims`, `sources`, `conversations`,
`references[{pageId, name, episodes}]`, `newId`, `newName`; `suggest=true` runs `same_name_split`'s judge for this page
on the person's chosen engine, `[]` when it cannot); `POST /entities/{id}/split` `{sentences, claims, sources, episodes,
references: {pageId: new|stay}, name?, type?, reason?}`; `POST /entities/{id}/history/{commit}/undo`. Each write route
is one admitted transaction (409 while Sleep holds the pages) answering `{kind, entityId, otherId, commit, restored,
repointed}`; 400 nothing picked or a type outside the set, 404 no such page or not a join, 409 the page changed since
or already undone. History rows (`?summary=true`) add `join` and `undoable`. `GET /entities/{retired-id}` answers the
page it became, `X-Cicada-Redirected-From: <retired-id>` (`page_redirects`).

**A fact is served in words (2026-12-22; `page_blocks` `blocks-9`).** A claim whose stored text is the bare triple
(`<subject id> <predicate slug> <object>`, what a write that sent no text keeps) is reworded where a page shows it, with
the pages' names (`page_relevance.said`, `predicates.in_words`): in the why-it-matters line, the belief sentences and the
sources overview, all alike, so the card can tell when the line repeats the article. The stored claim is untouched, and
the person's own words are never reworded.

**A list of saved posts' block (G246, ruling 81; `page_blocks`, since `blocks-8`).** `blocks.list` is present on a list's own page only (`list_pages.block`,
`media.kind: list`): `{site, stream, folder, channel, label, source, count, newest, lastReadAt, why, recent}` read from the saves on every serve and never
stored on the page — `count` and `newest` are the items route's `all` and `latest` for `stream=`/`folder=`, `lastReadAt` this Mac's last read of the list (outside
every bank), `why` the folder's reason in the person's words, `recent` the five newest rows (`title`, `author`, `posted`, `saved`, `host`) for an agent and the CLI (the app
draws its cards from the items route under the same address). It rides the card (`order` lists `list`), and is pinned on both sides by `api/tests/fixtures/list_block.json`
(`test_list_pages.py`, `ListPageCardTests.swift`). It is an `include` kind on both agent doors (`page_blocks.KINDS`, both schemas; Track 2b), and `for_caller` strips `recent` and `why` for a caller without `sources`, flagging `recentWithheld`. `EntityMedia` of such a page has an empty `url` and `kind: list`.
`GET /sources/streams` asks the list pages' writer to catch up in the background and writes nothing itself (a no-op until the flip, on a replica and on a demo bank). **A stream row names its page (Track 2b; additive, nothing renamed).** `page` is the id of the page that stands for a list of posts and `folderPages` (`{folder name: page id}`) each folder's, both only for a list that is drawn (`list_pages.stream_pages`, from `list_pages.state`): absent while `HIDE_POSTS` is off, before the page is made, for a list of works and for a list with nothing in it, so the body and its digest ETag are what they were until a page exists and move only when the answer does. **A post site's "Saved another way" (Track 3; additive).** With the flip on, `x`, `instagram`, `linkedin`, `reddit`, `pinterest` and `tiktok` each carry one more stream, `<site>.another-way` (kind `saved`, how `app`, owner `backend`, control `setup`, state `on`, health `read`, no switch), only while it holds a post; `stream=<site>.another-way` on the items route lists its posts, a check answers `noted`, and the site's items route without `stream` lists the union of what its origins brought and this stream, each page once. `GET /sources/overview` counts that union for a source with no channel; its ETag then folds in `another-way` (nothing before). Measured on 6,000 synthetic media pages, the membership pass cold about 0.43 s off and 0.47 s on, warm 17 ms either way. An item row of a list (`GET /sources/channels/{id}/items`, `stream=`/`folder=`) gains `keep` (`row` or `kept`, from `keep_as_page.facts` over one `saved_posts.verdict` per request) only once the flip is on; the route's ETag then folds in `saved_posts.stamp` (nothing before). Measured on a synthetic bank of 3,000 saves in one list, `stream=` and `folder=`, 20 rows, inside the route's shared scans: warm 27 ms before and after with the constant off or on; cold about 0.5 s before and off, about 0.1 s more with it on (the one verdict).
**The card's blocks and its ETag (vision item 5, 2026-10-28; `page_blocks`).** `GET /entities/{id}` carries
`blocks: {shape, order, relevance, sources, coordinates, looks, ongoing, ongoingTotal, history}` — which blocks the
page has (`order`, in the page order the redesign proposal draws: why it matters, where to check, the type block,
what is ongoing, who changed it) and each one's data, derived on read, never stored, never fetched: `relevance` (the
`page_relevance` dict, also still top-level), `sources` (at most 12 "where to check" rows, each `state` one of
`proposed|dead|changed|stale|checked|unchecked|unconfirmed` from `source_refresh`'s own rules, `site`, `checkedAt`,
`iconSite` — the stored icon route, no fetch — plus `total`, `proposed`, `tracked`), `coordinates` (`lat`/`lon` the
page itself stores, with its name as `label`; never geocoded), `looks` (the page's looks from `design_refs`, palette,
type and the screenshot route, indexed once per `design` stamp), `ongoing` (open happenings and planned milestones,
heads only, `verbatim` when the words are the person's own) and `history` (contributors with change counts and last
day, `bySleep`; the rows are `history[]`, which gains `trigger` — the page's own manifest-line trigger — and `via`,
the door it names: `sleep|app|agent|remote|inbox|sync|cicada|unknown`, so Sleep is a tag and the author the picture).
Blame stays lazy (`/blame`); beliefs are not on open (the 2026-10-09 speed ruling). **`citations` (ruling 48 (16),
`page_citations`, shape `blocks-2`):** `markers` as `[offset, n, …]` — one per article line or Key Fact the page's
write-time G118 provenance (`section_provenance`, matched under each line's exact text guard) cites, `offset` the
line's end in the served prose (Python `str` offsets, the app's `WikiRow` ranges), at most 3,000 (`markersTotal` the
real count) — the first six `refs` (`n`, `kind` `conversation|web|page`, `title`, `origin`, `harness`,
`correspondent`, `first`/`last` said, `episodeId`, `conversationId`; one reference per conversation, a session's or an
import's episodes together, numbered in reading order), `markKeys` + `refMarks` (**`blocks-7`, owner 2026-11-23**: the
mark every reference wears where it is cited — the distinct keys (`page_citations.mark_key`: `web`, `page`, else the
agent's product, else the channel) and per reference, by number order, an index into them — for ALL references, so a
passage's cluster of marks never needs a References line; the card's ETag moves with `SHAPE`, and the client mapping
is unchanged: `EntityCardCache` decodes the block, an older backend's missing keys decode empty), the counts behind References' closing line (`total`,
`conversations`, `web`, `pages`), and — only when the prose cites nothing — up to twelve `beliefs` as sentences
(`claimId`, `text`, `refs`, `until`, `inferred`, `verbatim`; `beliefsTotal` null when part of them is in the claims
ledger, which the card never reads). **Ruling 94 (d):** each belief row also says `faded`, and a page whose prose
cites carries its faded facts (at most five, newest said first, same row shape) in `older` with `olderTotal`; `for_caller`
drops `older`, so an agent reads the facts through the claims as before. Nothing is matched by similarity: which line a source backs was decided when the
page was written; the numbering is derived on read and cached per page by its file, ledger and `episodes` stamps (cold
p50 0.21 ms / p95 1.4 ms, held 0.03 ms on an owner-scale copy). **`GET /episodes/{id}/span`** carries `day`, the day its words were
said by the rule Ask dates its lines with (the turn's time, else the conversation's, in the person's zone; never the id's day), so a quote's label and the
answer above it agree; null for a page. Every claim's `evidence` entry carries the same `day` (read once per conversation, its body only when its turns fall on more than one day), and a claim with no evidence carries `episodeDays` for its "Mentioned here" chips, so a page's quote labels agree too. It also names the speaker
(2026-12-21, for the words behind an answer): `harness`, `origin`, `source`, `correspondent` as `/text` has them
(`provenance.speaker_header`), and `typedByAgent` when another agent typed the turn, so `harness` is only the app that received it. **`GET /episodes/{id}/spans`** (ROR-16, `source_spans.for_source`, `storage.md`): every span pointing into one source,
grouped by page, each page's spans in document order and the pages by where they first point. Offsets and ids, no words
(the words are `/text`'s); what cannot be drawn stays in its group with no `at`. 404 for an unknown, non-bare or locked
document. ETag over `episodes`+`entities` with `spans|<id>|source_spans.SHAPE|<today>` in `extra`. **Client mapping: not a
Store domain**, `ProvenanceCache.sourceSpans` holds it in memory and revalidates on every ask, as `/citations` is. Not on
the G135 listener or `/v1`, so the `sources` scope has nothing new to gate. A book mark on the card carries its stored
coordinates (`evidence`, `blocks-5`), judged by `/text` when opened; `book_marks.for_caller` drops them. **`GET /entities/{id}/citations/{n}?at=|claim=`** is
a marker's popover, read when it opens: the reference plus the best evidence row's `evidenceKind`, its located words
(`span`, a `ProvenanceSpan`) and `status`, and `lines` (how many lines cite it); 404 for a number the page does not
have. The wire is pinned on both sides
by `api/tests/fixtures/page_blocks.json` (`test_page_blocks.py`, `PageBlocksTests.swift`). **The route now has an
ETag** (`page_blocks.card_etag`): a handful of `stat` calls — this page and its ledger, the owner page and its ledger,
the `entities`, `episodes` and `design` directories by their own mtime (every bank write is a rename, which moves it),
the git head, the logo and people-photo stamps, the day, `SHAPE`, the bank's path and the decay pace — checked
before the page is parsed or its history read, so a held card answers 304 without either. A hand edit made in place
to another page is not seen until the next real write. Not a Store domain: the app's client mapping is
`EntityCardCache` inside `APIClient.fetchEntity` (24 pages, in memory, `If-None-Match`, a 304 returns the held copy,
reset on a bank switch). The card's reads run in one worker thread under one `bank_index.shared_scans` block, so the
relevance line's two listings of `entities/` became one. Measured in process (TestClient) on a copy of the owner's
bank (8,027 pages, 1,563 commits; 60 pages, 3 warm passes, baseline and branch alternated twice): warm p50 237–248 →
190 ms, p95 440–446 → 301–311 ms (most of what is left is the page's `git log`); a 304 p50 1.0 ms, p95 1.4 ms.

**Part B (2026-10-29, ruling 48 parts 5, 6 and 14).** *The card open reads no git:* `history` is `[]` and the
`history` block absent unless `?history=true` asks for the old rows (in process on the owner-scale copy, 13 pages ×
12 opens: p95 260 → 58 ms). *The History tab* reads `GET /entities/{id}/history?summary=true&limit=30&skip=N`
(`page_history.page`, one `git log -p --unified=0`, never blame): each row gains `at` (ISO time), `bucket`
(`you|agents|sleep|upkeep`, `page_history.bucket` — decay and Cicada's housekeeping are upkeep) and `summary`
(`plusClaims`, `endedClaims`, `removedClaims`, `changedClaims`, `fields`, `proseAdded`, `proseRemoved`, up to four
`lines`); `X-History-More: 1|0` says whether older rows exist. Pinned both sides by `fixtures/page_history.json`.
*`blocks.summary`* is In short (`{text, writtenAt, by: "sleep", model, conversations}`, `in_short`; `SHAPE`
`blocks-3`, after part A's `blocks-2`; `blocks-4`, ruling 64, adds `marks: {items: [{claimId, day, text, note}], total}`, the
words null for a caller without `sources`) and *`blocks.coordinates`* gains `by` (`geocoder|person`). *Places:* `GET /entities/{id}/place` — the
stored coordinates with the places within 5 km (`nearby`), or with none stored `geocode: {allowed, reason, query}` (the query adds the containing place only when it passes the same public test);
read when the map draws, never on open. `PUT /entities/{id}/coordinates {lat, lon, by}` stores what the app's own
geocoder found (`by: geocoder`, 409 for a private place or one taken back) or the person's click (`by: person`, any
place); `by: unfound` records the geocoder's "no match, stop resolving" (409s as `geocoder`; Cicada's upkeep). `DELETE` alone takes a pin back (`coordinates_by: none`, the person's act; a PUT of `none` is 422). Both are
admitted writes (G183), committed alone: the person's as `user` (`user/place`), the geocoder's as `cicada`
(`sync/geocoder`, upkeep in History). `GET /places/unplaced?limit=` lists public places the app's pass may resolve.
The backend never geocodes (`place_coordinates`).

**Where a page's knowledge comes from (owner 2026-10-14, G61).** `GET /entities/{id}/sources/overview`
(`page_sources.overview`) answers the card's one section in one read: `sources[]` (each the `/sources` entry plus
`site`, a `title` (the page's `## Links` title for that URL, else the name of the saved page `entity:` links it to —
never fetched), `scope` `fact|site|page` and the current beliefs of its predicate it backs — at most
`MAX_FACTS` 4, newest first, with `factCount`; a happening, milestone or withdrawal record is never a fact a source
backs, though it still counts toward the conversations), `links[]` (the `## Links` lines that are not sources, at most
`MAX_LINKS` 12 with `linksTotal`, each with `cameFrom` — the conversation its section-provenance record names, with
the evidence the Reader opens), `conversations` (`total`, `firstSaid`/`lastSaid`, `apps[]` by harness else origin:
conversations, beliefs and passages backed, last said — grouped by `provenance.conversation_groups`, the grouping
`/provenance` uses, so the totals agree), `factsTotal`, `factsWithSource` and `lastChecked` (the newest `verified`
or `checked` stamp), and `decisions[]` (G118 slice 4, shape `page-sources-3`, additive: what Sleep decided on this page on its own and why, newest first, at most 20 — `{what: close|archive|merge|fold, why, by, byKind: model|rule, at, rule?, engine?, ref?, claim?, text?}`; `why` is the deciding model's or rule's line, never the person's words; `storage.md`). Engine-free, never fetches, writes nothing; bounded so an owner-sized page answers in kilobytes,
and linear in beliefs + episodes (episode → beliefs/passages inverted once; review B1: ~170 ms warm at 5,900 beliefs over
3,000 conversations). The card reads it when the section opens or the beliefs list shows, never on every open.
ETag over `entities`+`episodes` with `extra` = `page_sources.SHAPE|<page>|<today>` (what is a current belief moves at
midnight). R-PB11: asked on demand and cached in memory by `ProvenanceCache.sourcesOverview`, not a Store domain, no
`VersionVector` mapping. The wire is pinned on both sides by `api/tests/fixtures/page_sources_overview.json`.

**Repositories on the graph (G230, `api/routers/github_repos.py`; writer `github_repos`).** Connecting, Refresh and
Disconnect are the tier-2 connector routes (`/sources/connectors/github…`). Four more:
- `GET /sources/github/repos` → `{connected, owned: [RepoRow], starred: [RepoRow]}` — the repositories the last sync
  found the person owns, each with `project` `{project, name, how: linked|origin|name}` or null and `entityId` when it
  already has a page, and every repository page (starred ones first, newest star first). Reads the bank only; never asks
  GitHub; not a Store domain (no ETag).
- `POST /sources/github/repos` `{url}` → `{entityId, fullName, created}` — the person adds one repository by its link
  or `owner/name` (422 in words for anything else). GitHub's record is read first, holding nothing (the token when
  connected; a 404 says a private one needs GitHub connected); then the page and its commit (`Repository added …`,
  author `user`) are one admitted transaction (409 while Sleep holds the pages); then the README is read once, outside
  the bank. A repeat updates the same page. Replica class `capture`.
- `POST /sources/github/repos/project` `{fullName, project?, via: app|cli}` → `{project, created}` — link the
  repository to that project page (404 for a page that is not a live project) or, with no `project`, start one in the
  person's list named after it (409 in words when the name is a page already). Admitted; replica class `forward`.
- `GET /entities/{id}/repository` → the row's keys plus `readme` `{state: fresh|stale|missing|none, text, truncated,
  path, fetchedAt}` — a repository page's card, or a linked project's (404 for any other page). `owned` and `project`
  are derived on read: owned when the page says so or the last sync listed it; a settled project for any repository, a
  same-name suggestion only for one the person owns. The README is read
  through GitHub's API when missing or a week old, only while `CICADA_ALLOW_LOGO_FETCH` is on, and kept outside every
  bank; the GET writes nothing in the bank.
Both writes refuse a demo bank (`refuse_capture_into_demo`). The CLI's `cicada github repos | add | project` call these
routes as the person (`require_person`).

**Spotify on this Mac (G32, 2026-12-10).** `POST /sources/spotify/listening/sync` takes `{plays: [{endedAt, title, by,
album, kind, ms, uri}]}` (≤ 500, else 413), the finished plays the app saw Spotify's Mac app report, into the listening
days (`listening_history.sync_mac`); a row out of range is counted in `ignored`, never guessed. Capture, refused in a
demo bank; one commit per call scoped to the days it wrote; `sync_state`'s `spotify-listening` row counts the days.

**Ways in (G232, 2026-11-04).** `GET /sources/ways-in` and `GET /sources/ways-in/{source}` (`spotify`, `reddit`,
`pinterest`, `tiktok`, `instagram`; 404 otherwise) describe a source page's connect area — the official connection as
the one `primary` action, the browser toggle and the file import as `ways`, and each way not offered with its reason
(`app.md`, G232 line; `network.md`, "Ways in, per source"). Read-only: no write, no fetch; every action is an existing
route (the connector routes, `PUT /reading/settings`, `POST /sources/upload`).

**One owner per concept (G19; Neon's review, 2026-12-09).** A rule the backend applies in more than one place has one function, and `api/tests/test_one_owner_lint.py` fails on a second spelling: Bearer parsing `auth.bearer_token` (DPoP too: `auth.credential`), a stored token's digest `auth.hash_token`, a fetch's host check `net_guard.is_fetchable_url`, a run's id `sleep_cycle.new_cycle_id`, the paused card and a lingering drain `sleep_queue.paused_run` / `active_drain`, the claims fence strip `claims.strip_claims_block`, an episode file name `episode_ids.EPISODE_STEM_RE`, a page's Related section `hub_pages.RELATED_SECTION_RE` and an episode's `content_hash` `episode_staging.content_hash`. A copy that differs on purpose is listed in the lint with its reason. `test_input_boundary_fuzz.py` keeps hostile input at these owners (FTS5 syntax, YAML and fence injection, names that leave their folder, SSRF spellings, a result that closes its own block).

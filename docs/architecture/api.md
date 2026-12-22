# API design

Moved word for word from `CLAUDE.md` on 2026-10-01, when that file passed Claude Code's size limit (it is loaded into every
session). **`rails.md` keeps the rails, `CLAUDE.md` the map; this file keeps the detail.** A rail stated there binds here too. When
a change makes this file wrong, update it in the same PR (repository paths below are relative to the repository root).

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
p50 0.21 ms / p95 1.4 ms, held 0.03 ms on an owner-scale copy). **`GET /episodes/{id}/span`** also names the speaker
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

**Auth.** Every endpoint except `GET /healthz`, `POST /capture/telegram`, an OAuth adapter's
`GET /sources/connectors/{id}/callback` (and, G232, Reddit's while the build carries its app's client id —
`connectors.base.signs_in`), and OpenRouter's sign-in landing
`GET /connections/byok-openrouter/callback/<nonce>` (R-AG10 — gated by its own single-use, 10-minute nonce
carried in the path, since OpenRouter appends only `code`; the PKCE verifier never leaves the backend) requires `Authorization: Bearer <token>`, from
`~/.cicada/api_token` (`CICADA_API_TOKEN` overrides; `CICADA_API_AUTH=off` for tests). The Telegram
webhook is exempt because Telegram's servers cannot send the header — today it is gated only by
Telegram being configured, not by a per-request secret (**see G57**). Each OAuth callback lands in
the user's browser, which likewise cannot send the header, so it is gated by its own single-use,
10-minute `state` nonce; `auth.py::_is_oauth_callback_path` resolves the exemption live against the
connectors registry rather than hardcoding a literal per adapter. The web UI's own files (`GET /ui`, `GET /ui/…`,
G187) are open too: they are code from `api/web/`, never memory, served under a this-origin-only content security
policy, and every route the page then reads sends its browser's device token (`headless.md`, "the web UI").
**`/healthz` is open but says more to a token**
(owner decision 3, 2026-10-16): without one (or with a wrong one) it answers only `status`, `version`, `bankId` and
`bankIds`; the memory's path and root, the counts, the embedding mode and model and the index state are filled only for
the master or an active device token (`auth.bearer_admits`; `response_model_exclude_none`, so an absent field is
absent, not null). Every client that reads those fields sends its token: the CLI's ruling-21a probe
(`cli_app.probe_backend`), `scripts/doctor.sh` (the header from `~/.cicada/api_token` through curl's stdin, never a
command line) and the app (`APIClient.fetchHealth`); the installers and the server check need only `status`, and the
app's server check only `version`.

**Bounds before any route (backend hunt, 2026-10-16; `request_limits`, a pure ASGI middleware).** A path segment
longer than a file name (255 bytes, decoded) is **404** before routing — a 3,000-character id used to reach
`Path.exists()` and answer 500 (`ENAMETOOLONG`). `POST /capture/session` (8 MB) and `PUT /sources/messages/photos`
(24 MB) refuse a body past their ceiling with **413**, at once from a declared `Content-Length` and, without one, the
moment the streamed bytes pass it; a Messages photo whose base64 is longer than a 256 KB photo can be is refused
before it is decoded (`messages_photos.B64_MAX`, 422 as before).

**`POST /ask` citations carry `support`** (2026-12-21, ruling 116, `ask_support`): the spans of the page whose own words
support this answer, best first, at most three, `[]` when none does. `evidence` stays the claim nearest the question, so it
is never quoted under an answer. Picked after the answer from the claims and lines the model was shown: the answer must
state the fact in one sentence and the span's visible words must carry it. `conversations` carry it too: their own
sentences, of those the model was shown, that share at least two things with the question and the answer, one of them what
the answer adds. No model call; a paraphrase or another language finds none.

**`POST /ask` can name an open question** (2026-12-22, ruling 120, `ask_question`). With `withQuestion: true` (off by
default, so agents' replies are unchanged) the answer carries `question: {id, gaps} | null`: the inbox id of the one open
question about the same subject, chosen by `mcp_tools.questions_about`, the check behind `cicada_check_nudges(mode="ask")`,
over the query and the cited pages, and the lines of `gaps` that say the same thing (the client leaves them out while the
question shows; `gaps` itself is whole). `skipQuestions` (at most 200 ids) are the ones this conversation has shown. `null`
when nothing is about it, when `failure` is set and on any fault; the client reads the question from `GET /inbox` and answers
it at `/inbox/{id}/resolve`. No model call beyond the search model's; not counted as a fading question's offer.

**Schedule and reading options (ruling 4b, owner decision 2).** `GET/PUT /sleep/schedule` answer the schedule plus,
while it runs on its own, `warning` and `warningCode` when a scheduled run would have no engine it may use
(`ScheduleResponse`, `engine_readiness`); the PUT body is unchanged and the app never sends them back.
`GET/PUT /sleep/run-options` carry `spendLimitUsd` (ROR-102: a figure, or `null` for the person's off; 422 otherwise; `sleep_spend`), and `scheduledUsePlan` (machine-wide, on unless the person turned it off — ruling 4c,
2026-10-19; an off is stored as `false`; `null` is 422).
`POST /ask` with no engine — an API model with no key, or Auto with no plan and no local model (ruling 31: never a key
nobody chose) — answers that it has no engine, naming the pages it found, and calls nothing.
**Silence's switch (ruling 105 amended, 2026-12-21).** `GET /inbox/silence` answers `{state, waiting: {kind: n}, left: {why:
n}}`: `on`, `off`, or `held` (questions 30 days old were open before the rule arrived, so its first run waits). Counts
only. `POST /inbox/silence?on=true|false` sets it and answers the same; it settles nothing, the next Sleep does.
**The web-check sweep (ruling 27b, 2026-10-19).** `POST /inbox/web-check?dryRun=true|false[&limit=N][&includeRecent=true]`
answers counts only (dry run) or `{"status": "started"}` and runs in the background; `GET /inbox/web-check` its counts.
409 while Sleep, the tidy or another sweep runs. Not a Store domain, no ETag (`features.md`).

**Device tokens (G181 phase 2, owner ruling 1, 2026-10-16).** A second machine of the person's never gets the master
token: each device gets its own **named, hashed, revocable** token (`device_tokens`, the G135 store's shape kept apart:
`$CICADA_HOME/devices/devices.db`, 0700/0600, sha256 only, `cic_dev_<id>_<secret>`, no expiry, revocation immediate).
Issuing is the person's act on the server (`POST /devices` answers `sameName`, the active devices already called that,
for the client to warn about): `cicada device add <name>` (person-only) or `POST /devices` with the master
token, which answers the token once (201); `GET /devices` lists (no token), `DELETE /devices/{id}` revokes, and
`PATCH /devices/{id} {name?, icon?}` (owner 2026-12-04, the Mac's Edit sheet after Rex's Edit Host) renames a device or
changes its picture, `this` for the server's own row (kept in `devices/this_machine.json`, which also names it to the
group); `icon` is one of `device_tokens.ICONS` (Rex's host pictures `globe`, `server.rack`, `cloud`, `macbook`,
`macmini`, `macstudio`, `desktopcomputer`, then `iphone`, `ipad`; `null` = the default), 400 off the list, and every
`/devices/status` and `/capture/devices` row carries the resolved `icon`, so the phone draws the same. A device
token opens every route but `/devices*` and the `POST`/`PUT`/`PATCH` writes under `/remote` (403: minting, rotating
or turning on a G135 connector would leave a credential that outlives the device's revocation; a device may still read
and revoke; ruling 103 lets a paired phone, and only a phone, approve a sign-in by its typed code, see **Connected apps
from a phone**) and `auth.require_token` puts the device on `request.state.device` — the
only way the server learns a call came from another of the person's machines; nothing in a header or body can claim
it. `/devices*` touch no bank (`bank_binding.NO_BANK_WRITE`). On the client the token is `CICADA_API_TOKEN`, else
`$CICADA_HOME/device_token` (0600, put there by the person), read by `runtime_layout.client_token` for the hooks, the
stdio MCP server and the CLI; the base URL is `CICADA_API_BASE` (`runtime_layout.api_base`: https, or http to a
loopback tunnel only). No installer creates, copies or logs either.

**Pairing a device with a one-time code (G212, 2026-10-22).** `POST /devices/pairing` (master token only, under
`/devices`; body `{url?}`) answers 201 `{pairing: {id, createdAt, expiresAt, state, deviceId}, code, qr: {v: 1, url,
code}}` — the app draws `qr` as a QR code (JSON, compact) and shows `code` (`XXXX-XXXX`, 31 unambiguous symbols, no
I/L/O/0/1) beside it. `url` is where the new device will reach this server (https, or http to loopback only — the
client rule; never fetched; null when omitted). The new device posts `POST /pair` `{code, name}` — an **open** path,
the code being its credential, any case, dash optional — and gets 201 `{device, token}`: its own `cic_dev_` token,
named by what the device reports (`clean_name`), exactly as `POST /devices` issues one. A code lives 10 minutes, is
spent by the first redeem in the statement that checks it, is kept only as its sha256 (`devices.db`, table
`pairings`), and at most five wait at once (409 past that). Unknown, used, cancelled and expired codes are one 404;
`/pair` answers at most ten a minute (429). `GET /devices/pairing/{id}` says `waiting | paired | cancelled | expired`
(and the device once paired, so the app closes its QR); `DELETE /devices/pairing/{id}` cancels. All outside every
bank (`NO_BANK_WRITE`). **Hyrum, mode A:** stable — the paths, `qr`'s keys (`v`, `url`, `code`, and `home` since G279, which
a phone app from before it ignores) and `v: 1`, the code's alphabet and
`XXXX-XXXX` spelling, `state`'s four words; not stable — the 10-minute life, the five-code cap, the rate.

**A phone is capture-only; the QR knows this machine's tailnet name (G212, owner 2026-10-22).** (TODO ruling 51,
2026-10-29, makes the phone a full device in G132's phase 4 — decided, not built; until then this is what runs.)
- **Said as it is (2026-12-10).** Where a phone is paired, the person reads what it may do, in words: `cicada device
  pair` and `cicada setup` from `device_tokens.PHONE_CAN`, the Mac's sheet from `Copy.DevicesPage.phoneCan`. A route
  added to a phone's list fails `test_phone_can_words.py` until a part of the sentence covers it. The 403's "may only
  send captures" stays word for word: shipped phone apps match it.
- **Kinds.** `POST /devices/pairing` takes `kind: "capture"` (the default — a phone) or `"full"` (another computer);
  the answer adds `kind` and the pairing and device wires carry it. `cicada device add` and `POST /devices` issue
  `full`, as before; a store from before the column reads every device as `full`. A **capture** token reaches exactly
  `POST /sources/save`, `POST /capture/note`, `POST /capture/file` (G91, ruling 38), `GET /capture/mine`,
  `GET /capture/queue`, `GET /capture/devices`, `GET /capture/save-options`, `GET /capture/sleep`, `GET /capture/privacy`,
  `GET /inbox/catchup/queue`, `POST /inbox/catchup/turn` and `POST /inbox/catchup/record` (`auth.CAPTURE_ROUTES`,
  exact paths) — and, since phone parity slice 5 (ruling 102, owner 2026-12-06, the phone may write a listed set), the
  Mac's own `GET`/`PUT /settings/owner`, `/sleep/schedule`, `/sleep/run-options` and `/sleep/engine` and `GET /providers`
  (see **Settings from a phone** below) — and Sleep's four run buttons `POST /sleep/trigger`, `/sleep/cancel`,
  `/sleep/run/end` and `/sleep/parked/retry` (the Mac's own handlers, each logging "from the phone" with the device id; the rest of
  Sleep's writes stay 403 except the settings listed there), the connected apps of ruling 103 (`GET /remote/status`,
  `GET /remote/connectors`, `POST /remote/oauth/match` and `POST /remote/oauth/approve`; see **Connected apps from a
  phone**), and the sources of ruling 104 (see **Sources from a phone**) — plus
  `GET /capture/mine/{episode}`, `GET /capture/pages/{page}` and `POST /inbox/inbox-{n}/resolve` (`auth.CAPTURE_ROUTE_PATTERNS`, one id each, never a
  prefix; the pages route is ruling 95, 2026-12-02: a phone reads every page, read-only; the resolve route is owner D2,
  2026-12-06: a phone answers Sleep's questions, by the file's own id only) — every
  other route, the device routes included, is 403 "this device may only send captures" — and `/healthz` gives it the
  open answer (status, version, bank ids; never the memory's path or counts). So a phone validates its token with
  `GET /capture/mine`, not `GET /devices`.
- **The home's key in the QR, and the sealed door inside HTTPS (G279, ruling 111d; `carried_door`).** `qr.home` is 43
  letters: the base64url sha256 of `"cicada-home-key-v1\0"`, the door's X25519 key and the home's P-256 signing key (x, y).
  A phone that reads it checks that the computer at `url` holds those keys before it sends the code, and from then on
  talks to it through the door of `network.md` ("The door"): same handshake, same frames, carried by three open posts.
  `POST /door/keys {home}` answers `{v, key, sign}` to whoever names the right fingerprint, else 404. `POST /door/hello`
  takes the hello's bytes and answers a 16-byte session id and the reply. `POST /door/frames/<session id in hex>` takes one
  request's frames (`Q B* E`) and streams the answer's (`S B* E`); anything that does not open is a 404 and ends the session.
  The pairing hello's tag is an HMAC keyed by `HKDF(code, "cicada-door-code-v1")`, and the code itself goes only inside. The phone
  gets its id and no token. **Before a caller is known** every refusal is one 404 (429 when limited) that says less than
  `/healthz`: the hello is read to its fixed length in 3 s, 32 at once; a failed handshake costs its source three of ten
  tokens (one back every 2 s), a good one nothing, and all failures together 3,000 a minute, because behind Cicada's own
  node a caller can name any source; a guessed code spends `/pair`'s ten a minute. Sessions: 128, 8 a device, 2 minutes
  idle, an hour at most, in memory. It is open whenever the backend is, adds no port, and needs no setting.
  **Both ways round:** a phone app from before reads `v`, `url` and `code` and posts to `/pair` as ever; a home from before
  sends no `home` and a newer app pairs as today. `POST /devices/me/report` answers `homeKey: true`, so a phone paired the
  old way can tell its person once that pairing again makes the link stronger. **Pairing again in place:** a hello that
  proves a code is a pairing even from a phone the home knows, and one that holds its row's key keeps that row (its name
  and last use renewed, what it held before still good, in case the answer never reaches it). **Typing the address and the code** carries
  no key: that pairing rests on the address's certificate, Tailscale's word on which computer holds the name, and a code
  that works once in ten minutes; it does not prove the home.
- **A removed device is told so (G279).** A 401 to the removed device itself (its very token, or its own key over a carrier)
  carries `Cicada-Device: removed`; no other refusal does, 60 days unused included. A phone deletes what it keeps only on that.
- **The QR's `url`.** With no `url` in the request the backend fills it from
  the person's own `tailscale serve` of the backend port: one bounded (2 s), read-only `tailscale funnel status
  --json` — the same ServeConfig read `GET /remote/status` already makes, no new command, no LocalAPI socket
  (`reach.tailnet_backend`). The ServeConfig is the only local answer that proves an address reaches the backend; the
  machine's DNS name alone would put a URL in the QR that leads nowhere until the port is served. A serve that is also
  **funnelled** is never used (`reach.public: true`): the backend has no public port (G181). The answer's `reach`
  (`{tailscale, url, public, serveCommand, via, skipped}`, null when the request named a `url`) says what the person would run when
  nothing serves the port: `tailscale serve --bg --https=8443 <port>` — tailnet only, 8443 because 443 is where the
  G135 listener's funnel goes and a port is served or funnelled, never both. Cicada never runs it. **Only an address
  that answered (2026-12-11):** Cicada's own node first, once a handshake on it worked (up to 6 s for one nearly
  ready), then the served address once this backend read its own `/healthz` through it; one left out is in
  `reach.skipped` as `{via: node|serve, url, why}`, `why` in words for the person. A `url` the person names is theirs
  and is not checked.
- **A thought in the person's words: `POST /capture/note`** `{text, title?, id?}` (demo-gated, Awake: no Sleep gate, no
  model). One `user:` turn — the person's own words, never `origin: mcp` — staged through `episode_staging` (scrub,
  one writer, `source_id` `note:<device>:<id>`), queued for Sleep, `device` stamped; `origin: phone` from a capture
  device, `note` from any other token. Its identity is `id`, else the `Idempotency-Key`, else the words themselves.
  `at` (aware ISO, optional) is when a paired phone wrote it: its outbox may hold a note for days, so the turn, the
  timestamp and the episode's id day say that time (decay counts from when it was said). `saved_at.capture_instant`
  bounds it, here and on `POST /sources/save`'s own `at` (a link saved with no reason; a `why.at` wins): never naive,
  never in the future (60 s of skew), never before the device was paired. A time outside that is ignored, never a 422,
  and the arrival time stands. An older Mac ignores the field.
  Answers `{status: created|updated|unchanged, episodeId}`. Links stay on `POST /sources/save` `{url, note?, why?}`. **A link carries its reason (G91, 2026-11-30):** `why: {reasons[]?, text?, at?}` is the reason given with the save (the phone's share sheet: one act, one queued item), written by `saved_why.attach` — the writer behind `POST /sources/saved-why` — in the save's own commit for a new link, alone for one already saved (a new dated reason; the same `at` again replaces itself). `via` is `phone` from a capture-only token, never the client's word. `at` is when the person saved it on the device: **not bounded by age** (an outbox never expires), and it dates a new link's episode too. A naive, unreadable or future time (a phone whose clock runs ahead) is ignored, never a 422 (`saved_at.capture_instant`, the same rule for a picture's `why.at` on `POST /capture/file`): a queued save has one body forever, so a refusal would hold it for good. When `why.text` is given, `note` is not written (it is what a server from before the field keeps); a reason of keys alone leaves `note` a note. The answer adds `savedWhy`; an empty or unknown reason is a 422 before anything is fetched or written.
  **A voice note (G91, ruling 38, 2026-10-23):** `kind: "voice"` (default `"text"`) when the phone transcribed the
  person's speech on the device — no audio is ever sent, and no model runs here; the episode records `note_kind:
  voice` and its default title is "Voice note". A typed note records nothing new; an older server ignores the field.
- **A photo or a file: `POST /capture/file`** (G91, ruling 38; demo-gated, Awake: no Sleep gate, no model reads the
  file). Multipart: `file` plus `caption?` (the person's own words, ≤ 16k), `title?`, `id?`. Accepted by the bytes,
  never the client's word: JPEG, PNG, HEIC (magic bytes), PDF (`%PDF-`), and plain text only when declared
  `text/plain` or `.txt` **and** valid UTF-8 with no NUL — anything else is 415; past 25 MB is 413 (`capture_files.
  MAX_BYTES`; `request_limits` refuses a declared body past 26 MB before it is spooled), empty is 400. Images are kept
  exactly as sent, HEIC included: the server keeps no image library, a headless Linux host has no `sips`, and a
  re-encode would lose the person's original for nothing capture needs.
  - **A picture is a save (2026-12-01, `saved_images`):** an image's episode is `origin: saved-image` with sections, not
    a turn (`capture-and-sleep.md`, "A picture saved from the phone"). It also takes `why` (JSON `{reasons?, text?,
    at?}`, the link save's reason; 422 when out of shape), `text` (the words the phone read from it, the picture's),
    `text_by` and `preview` (a JPEG ≤ 1600 px a side and ≤ 600 KB, kept as `<sha256>.preview.jpg` beside the bytes; 422
    otherwise), and answers `message`. `GET /capture/pictures/{episode}` serves the preview, else the picture
    (`?full=true`: the picture as sent), read from the episode's record, never a path a request names; not a capture
    route, so a capture-only phone token gets 403. A PDF or a text file is as below.
  - **Where the bytes live:** outside every bank and git repo, `$CICADA_HOME/files/<bank>/<sha256>.<ext>` (0700/0600,
    content-addressed, written atomically before the episode), never served back but a saved picture's (below). The rail is the one site captures
    and Messages photos keep: pixels the scrub cannot clean never enter the bank, so **no thumbnail in the bank either**
    (a site capture showing the person's account keeps even its thumbnail outside). A photo's EXIF stays with it.
  - **What the bank holds:** one episode through `episode_staging` (scrub, one id rule, queued for Sleep, `device`
    stamped, `source_id` `file:<device>:<id>`): a `user:` turn with the caption then `[image: <name>]` or
    `[file: <name>]` (Messages' attachment shape), the file in `turn_extras` (name, size, type, never a path), and
    `file: {kind: image|pdf|text, mime, name, size, sha256}`; a plain-text file's words are a second `user:` turn
    (scrubbed, first 16k characters), as a shared text already is. `origin: phone` from a capture device,
    `device-file` from any other token (its own Sources row, "Files from your devices"). Identity: `id`, else the
    `Idempotency-Key`, else the bytes (the same file twice is one episode). Answers `{status, episodeId, file: {kind,
    size, sha256}}`. Sleep reads the caption and a text file's words; describing a picture or reading a PDF's pages
    is G195's and G91's later business.
- **`GET /capture/mine`** (a device token): the asking device's newest captures, at most 20 of the newest 500
  episodes — `{captures: [{id, title, timestamp, processed, url}]}`, never a body, never another device's.
- **`GET /capture/mine/{episode}`** (a device token; 2026-12-02, the phone's detail view): ONE of the asking device's
  own captures in detail: `{id, title, url, origin, kind, timestamp, deviceName, text, why, state, pages, claims}`.
  `text` is the person's own lines of it (its `user:` turns, at most 4000 characters), `why` the reason as
  `saved_why.wire` gives it, `state` `waiting | read | consolidated` (read and at least one page lists it), `pages`
  `[{id, name, type}]` and `claims` `[{id, text, pageId, pageName}]` what `provenance.episode_citations` says this
  capture taught (current beliefs, at most 30). Any episode the asking device did not write (another device's, a
  source's, a missing one) is the same 404: a phone reads no other device's or source's capture.
- **`GET /capture/pages/{page}`** (a device token; ruling 95, owner 2026-12-02, the phone's page view): ONE page of the
  memory, read-only, as the Mac's card shows it: `{id, name, type, status, prose, claims, whereToCheck, related, links}`.
  `prose` is the page's text without its claims fence (`served_prose`), at most 6000 characters, or to its end with
  `?whole=1` (at most 200,000); `links` maps each `[[target]]` in it, as written, to the `{id, name}` it opens, leaving out
  a target no page or two pages answer to; `claims`
  `[{id, text, predicate, context, observer, validFrom}]` its current beliefs (`/entities/{id}/claims`'s selection,
  events left out, at most 200), `whereToCheck` `[{ref, kind, label, linkKind, proposed, entity}]` its declared sources
  (`/entities/{id}/sources`'s rows, cut), `related` `[{id, name, type}]` the related pages that exist (at most 40). A
  merged-away id answers the page it became; anything else missing is 404. It writes nothing, and every page write stays
  403 to a phone. Revoking the phone on the Mac ends it at the next request: the token is read from the store on each
  one, bearer and relay alike.
- **`POST /capture/pages/check`** `{held: [id], pages: {id: version}}` (a device token; ruling 117): `{gone, changed}` for the
  pages a phone keeps. `held` (at most 60) is answered by whether each page is still there, so deleted ones leave the phone
  first; `pages` (at most 5) are compared by `version`, the hash each `GET /capture/pages/{page}` answer carries; one
  the Mac can't read counts as changed, so it never costs the others their answer. One at a time per phone (429).
- **`GET /capture/memory`, `GET /capture/memory/{group}`, `POST /capture/find`, `POST /capture/ask`, `GET /capture/ask/{id}`**
  (a device token tied to its key; ruling 117, `phone_memory`): the phone's Memory tab, box and Ask. `memory` answers
  `{groups: [{key, count, pages: [{id, name, type, lastHeard}]}]}` (projects, people, ideas, saved, tools, organizations,
  places; five pages each, most recently heard first, archived and dropped left out), `/{group}` one of them by `offset` and
  `limit`. `find` takes `{query, whole}` and answers `{pages: [{id, name, type}]}`: names as the person types, by meaning too
  with `whole`; words go in a body so no access log holds them. `ask` takes `{id, query}` (an id the phone makes; the same
  id twice is one question) and answers 202; the answer is read at `ask/{id}`: `{id, state: working | done, answer: {text,
  confidence, gaps, pages: [{id, name}], conversations: [{title, day}], conversationCount, failure, resetsAt}}`, by the asking
  device only, for 15 minutes, in memory only. 429 past two at once or 40 an hour. Never a conversation's text or id.
  `text` and `gaps` are for a person, so their days are in words (`day_words`); agents' `/ask` keeps them exact.
  The times a phone asked are in `$CICADA_HOME/devices/phone_asks.json` (ids and times only). These routes are answered
  where they arrive (`replica_routes` `LOCAL`), never forwarded.
- **422** (every route, 2026-12-22): `detail` is `[{type, loc, msg}]`; what was sent is never repeated.
- **`GET /capture/devices`** (2026-12-02, the phone's Devices screen): `GET /devices/status`'s rows, one rule for
  connected, cut to `{id, name, icon, role, kind, current, connected, linkState, how, lastSeenAt, home, keepsCopy,
  revoked, queue}` (`capture.CAPTURE_DEVICE_FIELDS`): never a device's keys, setup, catch-up or unsent counts. Revoking stays a
  full device's.
- **`GET /capture/queue`** (a device token; 2026-11-30, the phone's read-only Sleep tab): what waits for tonight's
  Sleep, as **counts** per source, the asking phone's own items, and (ruling 101, 2026-12-06) **every waiting item by
  title** — `{total, sources: [{origin, count, mine}], mine: [{id, title, url, timestamp, waitingSince, state, origin}],
  items: [{id, title, origin, state, reason, attempts, change, waitingSince, device}], kept, keptPerNight}`. `items`
  is newest first; `change` is `new`, `updated` or `removed` (`episode_revision.waiting_state`, as `/sleep/episodes`);
  `device` is the sender's own name (the home's name for this computer). It never carries a link, a preview or a body
  for anyone's item, and only the phone's own captures open by id; a Cicada without `items` keeps the phone's earlier
  screen. The rows and the rules are `GET /sleep/queue`'s, one
  selection (`sleep_queue.collect`: the older-saves pile is `kept`, what no model reads is no row), cut to the rows
  that still WAIT (`sleep_queue.waiting`, 2026-12-02): a `filed` row a finished drain still lists is done and is no
  count, the Mac's own rule (its Queue hides `filed`), so the phone and the Mac say the same number with the same
  split; `sources` is those rows grouped by
  `sleep_cycle.queue_origin` (the key the Mac's Sleep page groups by), largest first, ties by key, `mine` the number of
  that source's rows the asking device sent (`device` stamp equal to its id); `mine[]` is the asking device's own waiting
  items, newest first, with the queue's `state` (`waiting | reading | read | filed | could_not_be_read | parked`).
  **The limit a capture-only token keeps (a lost phone reads no memory):** an item another device or source sent is a
  number in `count`, never an id, a title, a link or a time; the asking device's own link is the one URL it sees.
  Frontmatter only (the bank index), never a body; the master token has no device and gets 400. Hyrum, mode A: stable —
  the five keys, the three `sources` keys, the `mine` keys; not stable — the order inside a tie.
- **Settings from a phone** (2026-12-06, phone parity slice 5, ruling 102; `test_capture_settings.py`). Ten exact pairs
  join `auth.CAPTURE_ROUTES`: `GET`/`PUT /settings/owner` (name, handle, email; the commit's body says `via: phone
  <device id>`), `GET`/`PUT /sleep/schedule`, `GET`/`PUT /sleep/run-options`, `GET`/`PUT /sleep/engine`, `GET /providers`
  and `GET /capture/privacy` (`{connectorFetch, feedFetch, logoFetch, telemetry}`, booleans from the functions that
  enforce them; not `/status`, which also counts the inbox). The Mac's handlers answer, unchanged for the master token and a
  full device. A phone's `PUT /sleep/engine` is held by `sleep_engine_prefs.phone_choice_refusal`: Auto, or a card that is
  available and connected (the API-key card needs a key on the Mac); never `allowOverage: true`; anything else is 403
  with a sentence and nothing is stored. Each phone write logs `via phone <id>`. Still 403 to a phone, and tested:
  `/connections*`, `/devices/{id}`, `/storage*`, `/settings/editors`, `/settings/agent-folders`, `/settings/training-record`, `POST
  /sleep/engine/models/refresh`, `/status`.
- **`GET /inbox/unreadable`** (2026-12-11): `{count, items: [{id, reason}]}`, the open questions whose file the inbox cannot
  show (`reason`: `format`, or `value:<field>`), never a word of them. On demand, like `GET /inbox/settled`: no ETag, no
  Store domain. The app says the number under the Inbox's questions (`features.md`, "Open decisions").
- **`GET /inbox/catchup/queue`** (any token; a phone's since 2026-12-06, phone parity slice 4, owner D2): the questions Cicada
  asks in a sentence, in the served order (`question_order`, the most used pages first), with the one-tap answers under
  each — `{total, pages, items: [{itemId, kind, variant, entityId, entityName, line, reason, onPage, options: [{key,
  label}], taps: [{id, label, role: answer | notNow | skip, resolution | null, noted?, itemId?}], words, mergeSame,
  mergeDifferent, chain?, pairs?}]}`. `catchup_queue` is the Mac's `HomeQuestions` (`askable`, `leads`) and
  `CatchupAnswers` (`chips`, `ownWords`, `noted`) in Python, pinned row for row by `test_catchup_queue.py`: a
  divergence, a fold, an agent's request, a shown-never-asked conflict and a merge with no other side are not in it (they
  wait in the Mac's list). A `resolution` is the resolve route's own body (`action`, `answer`, `optionKey`, `remindDays`,
  `mergeTarget`, `mergeSurvivor`); `words` says how typed words settle the question (the phone fills `answer`), null when
  it takes none. Never a cause, a quote or a row of evidence. Hyrum, mode A: stable — the keys above; not stable —
  which questions are in it (the order and the filter follow the Mac's).
- **A phone's answer** (`POST /inbox/inbox-{n}/resolve`, 2026-12-06, owner D2): the route is the Mac's own, the id is the
  file's own (`inbox-012`; an agent's request, a group or a decision has another shape and stays 403), and the answer is
  the person's, so a kind only the person answers (`sensitive`, `chat_follow`, `page_edit`) takes it; an agent still gets
  403. The route stamps it from the token that signed the request, never from the body (`via` is overwritten with
  `phone`, `deviceId` with the device's id, on every call): the commit carries `Cicada-Via: phone <device id>`, the
  ledger's resolution row `via: phone` and `device`, and the catch-up chat's episode (`POST /inbox/catchup/record`)
  `via` and `device`. A held answer's Undo is the phone's own (it sends nothing until its window passes), as the Mac's.
- **Connected apps from a phone** (2026-12-06, phone parity slice 6, ruling 103 amending ruling 32, on ruling 102's list;
  `test_phone_connect.py`). A paired phone reads `GET /remote/status` and `GET /remote/connectors`, removes one with
  `DELETE /remote/connectors/{id}` (8 lower-case letters or digits; an agent token, never listed, is 404 to a phone), and
  approves a sign-in the way the Mac does: `POST /remote/oauth/match` with the code its own browser page shows, then
  `POST /remote/oauth/approve` (the phone asks for Face ID first), or `POST /remote/oauth/requests/{ref}/deny` with the
  `ref` the match gave (`rq_` + 16 hex). The POSTs sit under the master token's write prefix, so they are let through
  for a capture-kind device alone (`auth.PHONE_REMOTE_WRITES`); a full device is still 403 there, and every other
  `/remote` route (Funnel, `/remote/settings`, a link connector's create and rotate, the waiting list, deny-all) is 403
  to a phone, which a test walking the router holds. The connector a phone approved says so: `approvedVia: "phone"` and
  `approvedDevice` (its id; both null for the Mac's), stored in the row's `approved_device`. **Removing the phone ends
  them (2026-12-10):** `DELETE /devices/{id}` revokes every app that phone approved, with its tokens, and names them in
  `endedApps` and `text`; the Mac's own and another phone's stay. The ledger's
  `connector_auth` event adds `via`/`device` for a phone's approve and revoke, and a deny logs a line. Wrong codes are
  limited per phone (10 a minute, the Mac's own bucket's shape, kept apart from it), and a phone that spent its bucket is
  answered 429 before its code is looked at, so a guessing loop learns nothing.
- **Sources from a phone** (2026-12-06, phone parity slice 7, ruling 104 / DECISION 5, amending rulings 95 and 32 for
  sources; `test_phone_sources.py`). A paired phone reads `GET /sources/connectors` (the rows the Mac shows; never a
  credential's value), and for a connector id in the registry (exact ids, `auth._phone_source_route`) starts a sign-in
  with `POST /sources/connectors/{id}/authorize` (its answer's `redirect` is the loopback address the phone's app listens
  on; additive, the Mac reads `authorizeUrl` and `state` as before), hands back what it caught with
  `POST /sources/connectors/{id}/finish` `{state, code}` or `{state, error}` (answers the connector's status; 400 in words
  for an unknown, spent, expired, other-device or Mac-started state, or a sign-in that ended without a code; the body is read
  by hand, so no refusal echoes it), and chooses what a new connection reads with `GET …/{id}/containers` and
  `PUT …/{id}/scope`. GitHub: `GET`, `POST` and `DELETE /sources/github/connect`, `POST /sources/github/connect/poll` and
  `POST /sources/github/connect/installation`. A source that needs the Mac first (Google's client file, an app's own
  credentials, a token source) answers the phone 409 "Set up <source> on the Mac first."; a phone starts at most 5
  sign-ins a minute (429). Credentials, the client file, Sync now, Disconnect and every other sources route stay 403 to a
  phone (a test walks both routers). A connect from the phone writes `connected_via: "phone"` and `connected_device` into
  the connector's `sync_state.json` entry; a connect on the Mac clears them.
- **`GET /capture/sleep`** (a device token or the master's; 2026-12-06, phone parity slice 1, ruling 95: reads): Sleep's
  state for the phone's room and Queue — `{status, stage, paused, cancelled, error, run: {read, total, perSource:
  [{origin, read, total}]} | null, lastCycleAt, scheduleOn, unprocessed, restedPercent, mood, sky, drain, cancelling, canContinue, continueWaits}`. `drain` is whether the running cycle reads
  everything waiting in batches (its one control is Pause, else Cancel), `cancelling` a stop already asked,
  `canContinue` whether a paused run can be continued (false for an engine that needs a fix), `continueWaits` that a
  weekly plan limit's reset is still ahead (ruling 102). `stage` is the
  active stage 1-5 while it runs (else null); `error` is only whether the last cycle failed (never its text); `run` is
  the cycle's `queue_by_origin` / `read_by_origin` while it runs, largest first; `scheduleOn` is the schedule's
  `enabled` (the lamp); `unprocessed` and `restedPercent` are `sleep_debt`'s. `mood` (`awake | sleeping | digesting |
  happy | hungry | reading | error`) is `sleep_mood.derive`, a port of the Mac's `deriveSleepPageMood` without its
  upload-in-flight hint, pinned by `test_sleep_mood.py` row for row; "just finished" is `SleepState.finished_monotonic`
  under 6 s. `sky` is `mist` while a cycle runs, `cheer` for one that just finished and was not cancelled, else `none`
  (the phone draws a rainbow or a shooting star by its own clock). Counts and words only: no title, no item.
  Hyrum, mode A: stable — the twelve keys, the mood and sky words; not stable — `perSource`'s order inside a tie.
- **`Idempotency-Key`** on `POST /sources/save`, `POST /capture/note` and `POST /capture/file`: a resend with the same key gets the first
  answer and writes nothing (`idempotency`). Measured on a scratch server: a link with a note resent **without** a key
  writes one more "Note on …" episode; with the key, none. Keys are scoped to the sender (`device:<id>` or `server`),
  the pinned bank's id (a replay after a bank switch runs in the bank now open) and the route, kept as sha256 with the answer's JSON in `$CICADA_HOME/idempotency/keys.db` (outside every bank),
  for 24 h; only a 2xx is kept, so a refused save (Sleep, a bad link) runs again.
- **Hyrum, mode A:** stable — the two kind words, `CAPTURE_ROUTES`' routes (`/capture/file` added 2026-10-23 and
  `/capture/queue` 2026-11-30, `/capture/sleep` 2026-12-06, additions only: no route left the set), `qr`'s keys, `reach`'s four keys, the note and mine shapes, the note's two
  `kind` words, the file route's form fields and answer keys, the episode's `file:` record keys, the header name; not
  stable — the 24 h TTL, the 20/500 limits, the suggested 8443, the 25 MB cap, the `$CICADA_HOME/files` layout.

**Key-bound device tokens, narrower pairing, the reach guide (G212, owner 2026-10-29).** Nothing here needs a third
party: no relay, no account, no public port (the T3-Connect comparison is in the G212 row).
- **Key-bound tokens (`device_proof`, RFC 9449's DPoP shape).** A device may bind its `cic_dev_` token to a P-256 key
  that never leaves it (the phone's Secure Enclave). `devices.db` keeps the key's RFC 7638 thumbprint beside the token's
  hash (`key_thumbprint`, `key_bound_at`; a store from before gains both columns, every old device reads unbound). A
  bound token works only with a `DPoP` header: a compact JWS, `typ: dpop+jwt`, `alg: ES256`, the public key as `jwk`
  (no private member), claims `htm`, `htu`, `iat`, `jti`, `ath` (the token's sha256). Checked: the signature and the
  thumbprint, the method, **the path only** (the person's `tailscale serve` terminates TLS, so the authority a phone
  signed is the overlay's), `iat` within 300 s, `jti` unseen in that window (one in-process cache; the backend runs one
  worker), `ath`. **Strict types (security review, 2026-10-29):** each part's JSON refuses NaN and ±Infinity outright;
  `iat` must be a whole number (not a bool, float or string, within 0…2^53) — Python's `json` reads NaN and every
  comparison with it passes, so a NaN proof would otherwise never expire; `htm`, `htu` and `ath` must be strings. `Authorization` may say `Bearer` or `DPoP`. Never a fall back to bearer: a bound token with no proof
  or a failing one is 401 `WWW-Authenticate: DPoP error="invalid_dpop_proof", error_description="<reason>"` (`missing`,
  `malformed`, `unsupported`, `bad_signature`, `wrong_request`, `stale`, `replayed`, `wrong_token`, `wrong_key`), checked
  before the kind and master-only 403s. `/healthz` gives a bound device its full answer only with its proof. Wires add
  `keyBound` and `keyBoundAt` to a device and to a `/devices/status` row (with `kind`); the thumbprint never.
- **Born bound, or bound later.** `POST /pair` with a `DPoP` proof (no `ath`: no token yet) mints a bound token; a
  proof that does not pass is 400 and spends nothing. `POST /devices/me/key {narrow?: "capture"}` (`auth.
  DEVICE_SELF_ROUTES`: any device token, about itself only; `NO_BANK_WRITE`) binds an unbound device once — the same key
  again is `changed: false`, another key 409 (a new key is a new pairing), the master token 400 — and may narrow it to
  capture-only. So an already-paired phone keeps working, reads "not yet key-bound", and upgrades by itself.
  **Until then a phone only sends (ruling 111b, 2026-12-10).** A `capture` token with no key reaches
  `auth.UNBOUND_PHONE_ROUTES` alone (save, note, file, book, and its own recent captures): a copy of it works anywhere,
  so it reads no page and changes nothing. Every other route is the 403 phone apps already read as "not yet".
  **A `full` device is never key-bound yet** (review 2026-10-29): its hooks, MCP server and CLI share its one token and
  cannot sign, so binding it could only break that computer's capture. `/pair` with a proof that would mint `full`, and
  `/devices/me/key` on a `full` device without `narrow: "capture"`, answer 409 `{code: "full_device", detail}`; the code
  still waits and nothing changes. A token someone else bound first is a lockout only the person ends: the phone says
  so ("revoke <name> on your Mac, then pair again"), and after a pairing the Mac offers to revoke an older active row of
  the same name, behind Revoke's own confirmation.
- **Face ID the home checks (ruling 111b).** `POST /devices/me/presence-key {jwk}` keeps the thumbprint of a second key
  the phone's Secure Enclave uses only after Face ID or the passcode: a bound phone only, once (another key is 409, pair
  again), never the phone's everyday key. From then on `auth.PRESENCE_ROUTES` (`POST /remote/oauth/approve`,
  `POST /sources/github/connect`, `PUT /sleep/engine`) and a source's `authorize` need a `Cicada-Presence` header: the
  `DPoP` shape signed by that key, plus `bh`, the body's sha256, so a yes to one request is no yes to another. Without
  it: 403 with the reason in `Cicada-Presence-Error` (the enum above, or `wrong_body`). A phone whose app is older than
  this sends no key and stays as it was; the device row's `faceIdChecked` says which.
  **The check is the same by every way in** (2026-12-11): a request the relay or the sealed door carried needs the header
  too (its proof names no token, since none travels). Until then those two skipped it
  (`test_phone_access`, every guarded route by every carrier).
- **60 days unused, pair again (ruling 111b).** A `capture` device with no admitted request for
  `device_tokens.UNUSED_PHONE_DAYS` is a 401 that says so; a refused try is not a use. Its rows carry `lapsed`. Never a
  computer, whose hooks run with nobody there to pair it.
- **A browser (G187).** `POST /pair` takes `browser: true` from the web UI: the device row is marked `browser` (on the
  wire `browser: true`, present only on a browser's row, and the `globe` icon unless the person chose one), it is otherwise a `full` device, and it opens no
  home-network door (a browser reaches this API only). A registry from before the column imports as not a browser.
- **Narrower scopes.** `POST /pair` takes `kind`: a device may only narrow its code (a phone asks for `capture`, so a
  computer's code shown by mistake still mints a capture-only phone), never widen it. Audit 2026-10-29: `capture`
  reaches exactly `CAPTURE_ROUTES`, `/healthz`'s open answer and the self route; `/v1/*` refuses device tokens (a
  connector's only); the bank headers check, never select. `full` stays every route but the master-only ones (ruling 28:
  the person's own machine counts as local; narrowing it needs a ruling). Revoking is read by the very next request
  (no cache in front of `devices.db`; tested).
- **The reach guide: `GET /devices/reach[?check=true]`** (master token, under `/devices`). `{tailscale, step, command,
  url, dnsName, check}`: `tailscale` from one bounded (2 s) read-only `tailscale status --json` (`BackendState`,
  `Self.DNSName`) — `missing | not-running | logged-out | stopped | running`; `step` one of `install, open, sign-in,
  turn-on, serve, unfunnel, ready` (`reach.GUIDE_STEPS`; `unfunnel` comes first whenever the backend port is
  funnelled, even beside a tailnet-only serve of it — every ServeConfig entry is read, and no address goes in a QR
  while it is open); `command` the exact command to copy (`tailscale serve --bg
  --https=8443 <port>`, or `tailscale funnel --https=<p> --set-path=/ off` for a funnelled backend port; each off leaves any other handler on the port); `url` only at `ready`, from
  the ServeConfig read `tailnet_backend` already makes. `check=true` fetches this machine's own served `/healthz` the
  way a phone would — no token, no redirect, no proxy env, 3 s (`reach.self_check`) — and answers `{ok, failed, ms}`,
  `failed` one of `dns, overlay, backend, not-cicada, other-cicada` (version and memory id compared). At `ready` it also
  carries `stopCommand` (`tailscale serve --https=<that mapping's port> --set-path=/ off`). Not a Store domain, no ETag.
- **One click: `POST /devices/reach/serve {action: serve|stop}`** (master token; owner 2026-10-29, "Yes, one click").
  Runs exactly the guide's `command` on the `serve` step or its `stopCommand` on `ready` (`reach.run_serve`: argv built
  from the backend's port and the ServeConfig, never from the body; argv only; 10 s; stdin closed), then answers
  `{ok, message, ran, reach}` — `reach` the fresh guide, checked when served. Any other step runs nothing and answers
  `ok: false` with the sentence; an unknown action is 422. Never `up` or `funnel`. Write admission: outside every bank.
- **The connector's public address: `GET /remote/funnel[?check=true]`, `POST /remote/funnel {action: on|off, shown}`
  (ruling 59; the POST is master-token, `network.md`).** `{step, message, command, stopCommand, url, answers, fixUrl}`:
  `step` one of `reach.FUNNEL_STEPS` (`install, open, sign-in, turn-on, update, port, unknown, address, taken, terminal,
  off, on`), `command` only at `off`, `stopCommand` only at `on`, `url` only when `check=true` and the probe passed,
  `answers` true, false, or null when nothing was asked, `otherProgram` true when the listener is down and something else
  holds its port, `others` every other public mapping on this machine, each `{url, port, message, command, kind}`, the
  command to copy. `PUT /remote/settings` turning the connector off also closes its address and answers `funnelNote` (null only when it read Tailscale and there was nothing to close, or Tailscale isn't installed). The POST answers `{ok, message, fixUrl, ran, funnel}`; an unknown
  action is 422, any other step runs nothing and says why. `/remote/status` keeps every field and meaning (Hyrum):
  `detectedUrl` stays the ServeConfig's say-so, and `funnelCommand` stays a non-empty string to copy, whose value now names
  a port safe on this machine, or is a harmless shell comment when none is (`network.md`). Not a Store domain, no ETag. Write
  admission: outside every bank; on a replica, refused.
- **Cost (measured 2026-10-29, TestClient in process, synthetic bank, N = 300 each, p95):** the proof verify alone
  0.06 ms; the device store's verify 0.98 → 0.57 ms (its DDL now runs once per process, not per request); a phone's
  `POST /capture/note` 5.62 ms before, 4.79 unbound, 5.44 bound; `GET /capture/mine` 4.76 / 3.92 / 4.94; a client's
  `POST /tools/call cicada_recall` 6.25 / 6.38 / 6.04 — within run-to-run noise of each other.
- **Hyrum, mode A:** stable — the header name and scheme words, the reason enum, `keyBound`, the self route's path and
  `narrow` word, `GUIDE_STEPS`, `CHECK_FAILURES`, the reach keys; not stable — the 300 s window, the cache sizes.

**The agent API (G213, 2026-10-22).** For an agent that speaks HTTP but not MCP. `POST /v1/<op>` with
`Authorization: Bearer <connector token>` and a JSON object body. **Generated from the remote tool table (ruling 38,
2026-10-23):** every `REMOTE_TOOLS` entry is exactly one operation unless `agent_api.EXCLUDED` names it with its reason
(only `cicada_handshake`: `GET /v1/me` and `llms.txt` carry it), so the same token gives the same powers on `/mcp` and
`/v1`, and the stdio-only tools (`continue`, `edit_page`, the saved-list and profile reads, explore, design, skills)
stay off both. 27 operations. **Stable, frozen as #424 shipped them:** `recall`, `ask`, `page`, `timeline`,
`project`, `save_note`, `save_url`, `write_claim`, `retract_claim`, `inbox`, `resolve_inbox` (`agent_api.STABLE`;
`cli_map`'s `api_op` column spells the seven that are not their CLI command). **Added, each its `cli_map` command
spelled with underscores (`Row.operation`):** `hub`, `perspective`, `source_list`, `source_add`, `source_change`,
`progress_add`, `backlog_list`, `backlog_add`, `backlog_note`, `inbox_record_check`, `video_queue`, `video_claim`,
`video_record`, `read_queue`, `read_record`, and `capture_turns` (`capture-turns` in `cli_map`, MCP only: a relayed turn
is stored `evidence_kind: assistant` with `relay.connector`, never the
person's own words). **One episode per conversation (ruling 32, G104):** `capture_turns` alone keeps the
`conversation` argument on `/v1`. `"conversation": "new"` starts one — Cicada mints the handle (`mint_handle`) and
answers it as `data.conversation` — and every later turn passes that handle back; a handle another token got (or any
other string) is 400 `invalid_arguments`, nothing written, never merged into someone else's record. With no
`conversation` a turn goes to the token's day bucket (`rc_<id>_<day>`) — the documented fallback, as on `/mcp` without
a handle — so a caller relaying two conversations a day must start each with `"new"`. `test_agent_api.py` pins the operation set to
`REMOTE_TOOLS − EXCLUDED`, the eleven names to their tools, each new name to its row, each operation's scope to
`catalog.TOOL_SCOPE`, and `/v1/openapi.json`'s validity; a tool added to one table and not the other fails CI.
Each operation is one remote tool (`api/remote/agent_api.OPS`), its arguments the remote schema's minus
`conversation` (except `capture_turns`, above), run through the shared
`RemoteRuntime` (scopes, G199 contract, Sleep and demo gates, the daily `ask` cap, fenced reads, `connector:` and
`origin: remote:<id>` provenance, one ids-only `remote_call` row). Every answer is `{text, isError, code, data}`:
200 (isError true for a body's refusal), 400 `invalid_arguments`, 401 `invalid_token`, 403 `denied` / `origin`,
404 `unknown_operation`, 409 `sleep_writing` (with `Retry-After`) / `demo`, 413 `too_large`, 429 `capped` /
`rate_limited`, 500 `error` (the class only). `GET /v1/me` names the token, its scopes, expiry and operations;
`GET /v1/openapi.json` (OpenAPI 3.1, generated from the remote schemas) and `GET /v1/llms.txt` = `GET /llms.txt`
describe it and are open. `/v1/*` sits outside the app-wide bearer check (`auth._OpenPaths`) and checks its own:
**only a connector token** — the master token and a device token are the person's machines, an agent is not, so both
are 401 there. Any `Origin` is refused. The same API rides the G135 listener (`network.md`). **No third door**
(ruling 38): an MCP client uses `/mcp`; everything else uses `/v1` and `/v1/openapi.json`. A scope-denied or malformed
call answers the same sentence and `code` on both doors (one `RemoteRuntime.call`, one `tool_contract`); `sources`
gates every verbatim word on `/v1` as on `/mcp` (`ToolContext.raw_excerpts`).
**Clients of `/v1` are not doors (ruling 38a, 2026-10-29).** A library that runs in an agent's own process and speaks
only `/v1` with an agent token adds no route and no power. The first is `clients/memory-tool` (Python and TypeScript):
Claude's API memory tool (`memory_20250818`) with `/memories` mapped onto `/v1` — `README.md` (`GET /v1/me`),
`recent.md` (`timeline`), `hubs/` (`hub`), `search/<words>.md` (`recall`), `pages/<id>.md` (`page`, `view_range` →
`start`), `sources/` (`source_list`), each listed only when the token's scopes reach it; writes only to `notes/` via
`save_note` (a revision is a new note, never an overwrite); delete and rename refused with a sentence; paths checked
client-side before any request. Its README is the setup. A client that needs more than `/v1` offers gets a `/v1`
operation (and its remote tool), never its own reach into the bank.
**Agent tokens:** `POST /agent-api/tokens` `{name, scopes?, expiresInDays?, baseUrl?}` (master only:
`MASTER_ONLY_WRITE_PREFIXES`) makes a connector row with `auth: "api"` and answers once `{token, agent, prompt,
baseUrl}` — `cic_api_<id>_<secret>`, scoped (default `search`/`read`/`record`), expiring 7/30/90, revocable at
`DELETE /agent-api/tokens/{id}`, listed at `GET /agent-api/tokens` and never in `GET /remote/connectors`; `prompt` is
the one paragraph the person gives the agent (base URL, the header, "read llms.txt first"). It opens `/v1` only,
never `/mcp`, and is never rotated (revoke and make a new one). Its writes carry `harness: agent-api` (an enum, for
frontmatter and the ledger) and `Cicada-Author: api:<name>` (the agent's name as the person typed it, `[a-z0-9-]`,
≤ 32), a `harness` contributor. **Why the connector token, not a device token:** a device counts as local (ruling 28:
the G198 trust list, every route); a third-party agent must be scoped, expiring and never the person's own words —
exactly a connector. **Hyrum, mode A:** stable — the paths, operation and argument names, the envelope's four keys,
the status codes and their `code` words, the `cic_api_` prefix, `api:` authors; not stable — reply wording (which may
name a `cicada_…` tool; `llms.txt` maps each to its operation), `data`'s shape, the documents' prose, the rate limits.

**Phase 3 (G181, 2026-10-16): the app as a client, and where memory came from.**
- `GET /devices` is open to a device token too (read-only: `auth._DEVICE_READABLE`), so the app's Settings → Devices
  can show the person their devices from any of them; each row adds `current` (the device whose token asked). Issuing
  and revoking stay the master token's (403). Ids, names and times only; `lastUsedAt` is "last seen" (stamped at most
  once a minute by `device_tokens.touch`).
- `auth.require_token` also binds the device for the request (`device_context`, a ContextVar): a NEW episode written
  while serving a device's request records `device: <id>` (`episode_ids.create_episode`, unless its writer set one),
  so every door a device posts through — the app's readers, an upload, a save, a session, a tool call — carries it
  without each route threading it. The master token binds nothing. `sleep_cycle.run` clears it first: a client's
  click may start Sleep inside its own request, and nothing Sleep writes is that device's.
- The device rides three reads, ids only (the app names it from `GET /devices`): `GET /sources` rows (`device`, from
  the save's episode; `SHAPE` `device-1` moves the ETag once, and the app's `SnapshotCache.schema` is 3 in the same
  change), `GET /entities/{id}/provenance` conversations (`device`, the newest one in the group) and
  `GET /episodes/{id}/text` (`device`). The last two are not Store domains. **Meetings (2026-11-23):** a meeting transcript's `/episodes/{id}/text` also carries `meeting` (`recorder`, `summaryTurn`, `summaryWriter`, `durationS`, `app`, `attendees` as a count, `voicesSplitBy`, `voices`) and each meeting speaker turn's `speaker` is the name to show with `speakerKind` (`named`/`numbered`/`group`/`unknown`) — derived on read, additive; `GET /sleep/episodes` shape `episodes-4` and `GET /sources/overview` shape `overview-v19` group and mark a recorder's meetings by the recorder (`app.md`). A meeting's `/sleep/episodes` row carries `meeting` (`app`, `durationS`, `attendees` as a count; `meeting_transcripts.queue_brief`) and its `preview` is the recorder's summary in plain words (`summary_plain`), shape `episodes-9` (2026-11-23) — additive, the client mapping unchanged.
- `CICADA_API_BASE`, else the app's `$CICADA_HOME/api_base` (written only on the person's click in Settings → Devices,
  0600): `runtime_layout._raw_base` and its stdlib twin `hook_client.raw_base` read the file only from the real
  environment or one that names its own `CICADA_HOME`, so a test's bare dict never reaches a home.

**The connection model's routes (G217, G205, G212, G50/G215; 2026-10-22).** Backend only; the app's redesign reads them.
- `GET /providers` — the one table (`agent_catalog`): `{providers: [{id, label, logo, tier, ways: [{id, label, connects,
  tier, clients, setup, remoteApp, pill, note, remoteLabel}], intelligence: [{connection, label, kind, note}], later}], pills,
  featured}`. One umbrella per provider, one logo slug each (the shared logo set's); `connects` ⊆ `stdio hooks remote rest
  messages export`; `setup` ids are `GET /agents/setup` harness ids; `intelligence.connection` is a `GET /connections` id.
  `remoteLabel` (additive, ruling 39) names a way that is two products where it arrives through the remote
  connector or its export (`claude`: `Claude Desktop` here, `claude.ai` there); null when one name fits.
  Static per release, no ETag. **Stable:** `providers[].id`, `ways[].id` (they are `/agents/live` ids), `logo` slugs,
  the `connects` words. **Not stable:** order, labels, notes, tier-3 rows.
- `GET /agents/live` now answers every tracked way (`agent_catalog.TRACKED`): the eleven pills first in their old order
  and spelling, then the rest (tier 2 and 3); a non-pill way also lights `other`, as an unmatched client always did. A
  fourth signal, the last-seen registry `$CICADA_HOME/agents/seen.db` (`agent_seen`: catalog id, device id, `mcp|tool|
  remote|call`, times, a call count — never a raw client string, query or path), is stamped by the stdio server on
  `initialize` and every call and by `POST /tools/call`, at most once a minute per process, so detection survives
  `CICADA_TELEMETRY=off`. Row shape unchanged (`via` stays `mcp|remote|config`).
- `GET /agents/live` rows gain `lastLocalAt` (2026-12-22, additive): the latest sighting on one of the person's computers, never through the connector; null when none, or when the agent's config no longer names Cicada.
- `GET /agents/live` rows gain `lastCalledAt` (onboarding v3, 2026-10-24, additive): the agent's latest tool call — a
  stdio `tools/call` (stamped `via: call` beside the `initialize`'s `mcp` row) or `POST /tools/call` (`tool`) — and
  never a connect, so a harness's own wiring check (`claude mcp get`, which initializes as the agent) never moves it.
  Null until one; onboarding's Agents step confirms a first call from it. `lastSeenAt` and `via` are unchanged (`call`
  counts as an MCP sighting).
- `GET /diagnostics/coverage/{pictures|sources}?ids=&archived=` (vision items 1-2, 2026-10-28) — JSON, `no-store`, not a
  Store domain, computed on each ask over the active bank (`coverage_report`; 404 for any other report). **Pictures:**
  each live page's ONE rung from `entity_picture.resolve_page` (`<rung>:stored` with bytes on disk, `<rung>:offered`
  when the app will ask for it) or ONE reason (`coverage_report.REASONS`: `type_has_no_rung`, `gate_off`,
  `fetch_missed`, `no_identifier`, `identifier_proposed`, `identifier_needs_proxy`, `no_site`, `site_proposed`,
  `site_unconfirmed`, `site_platform`, `repo_proposed` (a project whose only repository link waits in "Confirm N
  links", owner 2026-10-28 E), `paper`, `no_url`, `walled`, `no_preview_declared` — `media_preview.missing_reason`
  for the last four), by type; cached logos bucketed by their smaller side; `opportunities` counts what rungs awaiting a
  ruling could draw from. **Sources:** each entry's write path (`coverage_report.writer_of`, inferred from the fields
  each writer stamps — `WRITERS`) × trusted/proposed/unconfirmed, roles, ruling-26 re-check state, pages with none by
  type, and web citations counted as claims by origin (never sources, rulings 27/44). Ids and enums only: no page name,
  URL or handle; `ids=true` adds ≤ 5 page ids per bucket. Reads caches, never creates or fetches. Measured cold on a copy
  of the owner's bank (5,683 live pages): pictures 4.1 s, sources 6.4 s (the claims fold).
- `GET /diagnostics/report?lines=N` (tester readiness, 2026-10-26; 1 ≤ N ≤ 1000, default 200) — plain text, `no-store`,
  not a Store domain: the backend half of *Report a problem…* — version, platform, engine mode (an enum, never an
  account), connected channel ids, the bank count, recent warnings and errors, and the tails of `backend*.log` and the
  app's `update.log` from the fixed log dirs (`$CICADA_LOG_DIR`, `$CICADA_HOME/logs`, a checkout's `logs/`), each line
  through one `diagnostics.Redactor` built per report: every page id, name and alias in the active bank and every
  waiting name (`pending_store`) and bank name is withheld as a token (and a parenthesis after it); then URLs (cut only
  at whitespace), %-decoded emails, `*.md` / `*.claims.jsonl` / `*.facts.jsonl` / `*.jsonl` / `*.yaml` file names (Cicada's own kept),
  any home (POSIX with spaces, Windows), bank paths, wikilinks, quoted text, a capitalised parenthesis, request-path
  ids and hyphenated slugs not on the keep list (channel and agent ids); a line where a name, URL or email still
  survives keeps only its structure (time, level, logger, exception class, file:line) and reads `[message withheld]`.
  It sends nothing; the app shows it before the person copies, saves or sends it.
  The logs it reads stay bounded (G273, `log_trim`): at start, a backend whose own stdout or stderr is one of those
  `backend*.log` files past 20 MB keeps its last 2 MB (from a line start) in `<name>.1` and starts the file again from
  empty, its descriptor moved to offset 0 so the app's non-append handle leaves no hole. Only its own descriptors.
- `PUT /sources/catch-up` (G229, 2026-11-03) — the app's word on the sync its readers do after it was closed:
  `{session, openedAt, awaySince?, readers: [{channel, label, state: reading|done|failed, fix?}], done}`, the whole word
  each time (idempotent). Held in memory per (reporter, bank) by `reader_catch_up` — the reporter is the device whose
  token signed it, none for this server's own app — outside every bank, never logged; a new `session` starts a new
  one, a finished one takes no further word, one left `reading` 15 min is dropped, a finished one shown 10 min.
  Answers `{catchUp}` (the reporter's view, below). Demo bank 409 (`_DEMO_GATE`); write-admission class `outside`;
  replica `local`. `fix` is kept only on a `failed` reader.
- `GET /devices/status` — `{devices: [{id, name, role: server|device, current, connected, how, lastSeenAt, queue,
  parked, home, keepsCopy, behind, revoked, catchUp}], connectedWithinSeconds, copyConnectedWithinSeconds}` — the one list
  of machines the Sleep page's top bar draws (2026-11-24). **One liveness rule** (`device_status.is_connected`, also what
  `GET /sync/home` calls a device's `online`): the newest of its token use, last request and copy report is within
  `copyConnectedWithinSeconds` (120) when it keeps a copy (it polls its home) or `connectedWithinSeconds` (600) when it
  does not (a capture-only device speaks only when it has something to send). **`queue` adds up**: every waiting
  conversation (`history_index.waits_for_model`, parked included) is in exactly one row, so `sum(queue)` is the Waiting
  tab's `X-Total-Count` and the headline's `debt.unprocessedCount`, and `sum(queue) - sum(parked)` is `readableCount`; a
  revoked device, or an id the store never knew (`Removed device`), keeps a last row with `revoked: true` while
  conversations from it still wait. `home` is the machine that runs Sleep and writes (with nothing shared, the server
  row), `keepsCopy` and `behind` (changes behind the home, `null` when unknown or not a copy) come from
  `home_move.group` / `copy_facts`, the facts `GET /sync/home` is built from. `GET /sleep/queue` rows carry `device`
  too, so a filter by machine works on the queue. The older keys are unchanged. `catchUp` (G229) is that machine's live sync or null: `{state: reading|done,
  openedAt, awaySince, doneAt, readers, arrived, new}` — `arrived` = waiting episodes whose file changed between
  `awaySince` and `openedAt` (null without `awaySince`), `new` = since `openedAt` (frozen at `doneAt`), both from the
  same `bank_index` header scan as `queue`, never from the app: this server first, named by its own Computer Name (macOS `scutil`, else the host name),
  then each active device token by the name the person gave it. `how` is read from the device's last request
  (`agent_seen.how_from_request`: a Tailscale Serve header or tailnet address → `tailscale`, another private address →
  `lan`, a device token on loopback → `ssh`), stamped in `auth.require_token` once a minute. `queue` = that machine's
  episodes still waiting for Sleep (`device` frontmatter; none = this server). `unsent` (B3, additive; int or null) = how
  many captures and transactions that machine says it holds and has not delivered (waiting + held; `device_unsent`,
  said in its `POST /sync/devices/me` `unsent` or beside a `/capture/session` post, counts only); null = it never
  reported, always for the server row. Device tokens may read it. No ETag.
  **Builds (2026-11-30, additive):** every row carries `build` (`{version, commit, committedAt, updater?}` or null —
  `commit` 12 characters, null on a release bundle; `updater` `{updatedAt, checkedAt}` is a dev install's auto-updater
  read from its file times, so a stuck one shows as a `checkedAt` that stops moving) and `update`
  (`current|behind|ahead|unknown`, `device_builds.compare`: a lower version is behind; the same version on two checkouts
  is told apart by commit time; a release bundle by version alone; a `capture` device (a phone, its own app line) is shown, never compared; a copy, which does not hold the main machine's build,
  says `unknown`). A copy's row adds `syncedAt` (when its copy last caught up; null otherwise). The main machine's row
  adds `awake` (`keep_awake.snapshot()`: `{on, state, level: ok|warn, words, until}`, null where unread) for the
  Caffeinate mug on its chip. The server's own build is `build_info.own()` — `VERSION`, and a checkout's `HEAD` read
  once per process from Cicada's own code folder.
- `POST /devices/me/report {build?, unsent?}` (2026-11-30) — any device token, a phone's capture token too
  (`auth.DEVICE_SELF_ROUTES`), says what Cicada it runs (`build`, `build_info.report` shape) and what it holds unsent
  (`unsent`, `{waiting, held, rejected}`); a field in another shape is dropped. Answers `{ok, kept: {build, unsent}}`;
  the master token 400. Kept in `$CICADA_HOME/sync/device_builds.json` (0600, versions, ids and times only) and
  `device_unsent.json`; a copy also sends `build` in every `POST /sync/devices/me`. Write-admission `outside`; replica
  `refuse`. `build.updatable` says whether a press can start that install's own updater (a dev or server checkout's
  launchd/systemd unit, `build_info.run_updater`).
- `POST /devices/{device_id}/update` (2026-11-30, master token only) — the Devices row's one-press Update. Nothing is
  sent to the device: the press is kept as a time (`device_builds.request_update`,
  `$CICADA_HOME/sync/device_update_requests.json`), the device's next `POST /sync/devices/me` is answered
  `update: {requestedAt}`, and the copy starts its OWN updater once per press (`replica._carry_out_update`, a fixed
  `launchctl kickstart -k` / `systemctl --user restart --no-block`, the press remembered in
  `$CICADA_HOME/sync/update_handled` so the restart it causes does not start it again). The request ends when the device
  reports the main machine's build, or after an hour. 202 `{requestedAt}`; 404 for an unknown or revoked device; 409
  `{code: "update_not_possible", detail}` in words for a phone, a computer that never reported, one whose updater a
  press cannot start (a release app updates itself) or one already current. A `/devices/status` row carries
  `updateRequestedAt` while a press is open on a computer that is behind. Write-admission `outside`; replica `refuse`.
- **Live link (2026-11-30).** Every `/devices/status` row carries `linkState`: `connected` | `reconnecting` | `offline` |
  `idle` (a phone between sends, never `offline`), one rule in `device_live.link_state`. The home hears each device on
  every request (its token, a relay-carried frame, the door) in memory (`device_live.heard`, never on disk); a copy asks
  every 10 s, so `connected` is heard within 25 s and a copy quiet longer but within two minutes is `reconnecting`. After
  a restart, before a device is heard again, the durable `agent_seen` sighting stands. The server's own row adds `relay`
  (`null` when no relay link runs, else `connected` / `reconnecting`), handed over by `sync_relay_link` itself
  (`device_live.relay_link`, so nothing outside the relay side imports it). `/sync/events` sends `devices`
  (`{changed: true}`) when any link changes (`device_live.signature`, memory only); the app reads `/devices/status` again.
- **Setup per machine (2026-11-30).** Each row carries `setup`: `{items: [{id, kind: engine|agent|integration, label,
  state: ok|not_connected|missing|needs_fix|through_main, fix}], checkedAt, checkRequestedAt}` or `null` (a phone, or a
  computer that has not said it). Each computer builds its own (`device_setup`) from the probes its Settings use — the
  plan sign-ins and a key's card (`connections.registry`), the agents installed there (`agent_wiring.probe`), GitHub
  (on another computer `through_main`, G252) — cached ten minutes, refreshed off the event loop; a copy sends it as
  `setup: {items, checkedAt}` on `POST /sync/devices/me`, and the home keeps the latest (`$CICADA_HOME/sync/
  device_setup.json`, 0600). Never an account, email, key or path: `clean` keeps only the known shape. `fix` is
  `{kind: "command", command}` (a fixed line to run on that computer: `cicada setup`, a sign-in's own command — a
  sign-in is never done for the person), `{kind: "open", target}` (a Settings pane on the main machine) or
  `{kind: "check_again"}`. **`POST /devices/setup/check {device}`** (master token): `null` probes this server now → 200
  `{setup}`; a computer's id keeps the press as a time → 202 `{requestedAt}` and its next announcement is answered
  `setupCheck: {requestedAt}`, so it probes again and announces at once; the press ends when a list probed after it
  arrives (or after an hour). 404 unknown or removed; 409 `setup_check_not_possible` for a phone. Write-admission
  `outside`; replica `refuse`.
- **Keys per machine (2026-11-30, owner; coordinator's yes to copying main's key and to "main may manage my keys" on by
  default).** Each row carries `keys`: `{managed, items: [{provider, label, hint, sameAsMain, verifiedAt, waiting}],
  refused}` or `null` (a phone, or before a computer said). A computer says its keys with its announcement as hints
  and fingerprints (`device_keys`: sha-256 of the key salted with the shared memory's id, 16 hex), so "same key as
  main" is a comparison of hashes; no route serves a fingerprint or a key. **`PUT /devices/{id}/keys/{provider}`**
  `{"from": "main"}` (the key this machine uses) or `{"key": ...}`, **`DELETE`** the same path (master token): 202
  `{requestedAt}`; the change is held **in memory only** (never on disk, gone after an hour or a restart); the
  computer's next announcement is answered `keys: {waiting}`, it asks **`POST /sync/devices/me/keys`** with its own
  token over its own route and gets `{changes}` once. There it is checked with the provider (`key_check`) and saved
  through `connections.byok` (`secrets.env`, 0600) only when not refused; a refusal comes back as `refused`. 404 unknown
  device or provider; 409 `key_change_not_possible` in words (a phone, no key here to copy, a computer that manages its
  own keys); 422 a key that is not one line. **`GET`/`PUT /sync/keys-managed {on}`** — on THIS computer, whether the
  main machine may change its keys (on by default; `$CICADA_HOME/sync/keys_managed_by_main`; master token, a copy
  answers it itself). A key for a computer is used only where the person picks it as an engine (ruling 31).
- **Jobs agents may run on a computer (G252; `network.md`, "Test runs").** **`GET`/`PUT /sync/jobs-allowed {kind, on}`**
  — on THIS computer, which kinds of job agents may run here (`test`; off by default; `$CICADA_HOME/sync/jobs.json`;
  the PUT is this server's own token only, `auth.MASTER_ONLY_WRITE_PREFIXES`, and a copy answers it itself); the answer is
  `{kinds: {test: {on, jobsToday, minutesToday, maxJobs, maxMinutes, jobMinutes, running}}}`; off kills a running job.
  A computer's announcement carries `jobs: {test: bool}`; when the home asks it to run one, the answer carries `jobs:
  {waiting, cancel}`, and it calls **`POST /sync/devices/me/jobs`** (`{jobs: [{id, kind, repo, sha256, size, script}]}`,
  each once), **`GET /sync/devices/me/jobs/{id}/archive`** (the code, `application/gzip`) and **`POST
  /sync/devices/me/jobs/{id}/result`** (`{state, exit, seconds, command, step, failed, tail, output_bytes, why, words,
  outcome}`), all with its own token as a full computer (403 otherwise; 404 a job not its own).
- **Agent requests (G205).** `POST /agent-requests {site, reason?, agent?, kind?: "sign_in"}` → 201 `{id, kind, agent,
  agentName, umbrella, logo, site, reason, createdAt, notification: {id, title, body, openUrl}}`; 422 for a non-host
  site or an unknown kind; 409 in a demo bank. A `needs_login` from `cicada_record_read` or `cicada_record_check` files
  one too, naming the agent by the surface it asked from (row `via: local|remote`; a remote-connector request of
  `claude` is `claude.ai`, a local one `Claude Desktop`, a row without `via` `An agent`). Stored in `$CICADA_HOME/agent_requests/<bank>.json` (outside every bank, flock + atomic
  replace, 14-day expiry, one open request per agent·site·reason). `GET /inbox` serves them first as `kind:
  "agent_request"` with `request` set and options `done` / `dismiss`; `POST /inbox/{req-…}/resolve` with `optionKey`
  `done` lifts the site's `needs_login` pause, `dismiss` only closes it — never a bank write, no Sleep gate, 403 when
  `via: "agent"` or a relayed quote rides along. Never served in a demo bank; agents never see the kind
  (`APP_ONLY_INBOX_KINDS`). The requests file's mtime folds into the `inbox` sync component only once one exists, so
  `/inbox`'s ETag moves with it and a bank that never had one keeps its old stamp.
- **The Anthropic API's credential is the person's choice (2026-12-05, G237).** `GET /connections/anthropic-signin` is
  the row for their own `ant` sign-in: `login.mode: "ant"` (the app installs Anthropic's signed `ant` release if it is
  missing, then runs `ant auth login` in their browser; the backend never does), status from `ant auth status`, Sign out
  through `ant auth logout`. `PUT /connections/{byok-anthropic|anthropic-signin}/prefs {credential: "key"|"signin"}`
  chooses (400 on any other row, 422 on another value); both rows and `GET /sleep/engine` carry it (`credential`,
  `anthropicCredential`). No route reads or returns a token.
- **Keys sealed to this Mac (G281).** `GET /connections/sealed-keys` → `{available, on, problem, names}`;
  `PUT {on}` seals the saved keys or puts them back in `secrets.env` (`network.md`). `names` are the cards to connect
  again when `problem` says the keys can't be opened, never a value. 409 `{code: "keys_sealed", detail}` in words, with
  every key where it was; 403 from another device (each computer seals its own). A key card's `keyStore` adds `sealed`,
  and `unopened` on a card that is not connected: kept, but this Mac can't open it.
- **Keys are checked before they are saved (G50/G215).** `PUT /connections/byok-<p>/key {key, check?: true}` first makes
  one free, authenticated GET of the provider's own model list (OpenRouter: its key endpoint) on a fixed host
  (`key_check.PROBES`), 6 s, through `net_guard`, nothing logged: 422 "This key was refused by <brand>" (401/403; 400 for
  xAI and Gemini, measured) and nothing saved; 503 when the provider could not be reached — the app offers `check:
  false`, "Save without checking". A key card's status adds `keyHint` ("…1234"; no route returns a key), `keyStore`
  (`file` | `environment`), `verifiedAt` (`$CICADA_HOME/key_checks.json`, names and times) and `termsNote`. New cards:
  `byok-fireworks`, `byok-deepinfra`, `byok-together`. The xAI default moved off the retired `grok-4-1-fast-*` to
  `xai/grok-4.20-0309-non-reasoning`, priced by `price_supplement` (a row LiteLLM 1.83.4 lacks, with its basis; a newer
  table wins).

**Bank identity (G181 phase 2).** Every bank's `banks.yaml` record carries a random `id`, minted by the backend at
startup (`bank_registry.ensure_bank_ids`, which persists a legacy root's synthesized registry with no change to
resolution), by `create_bank` and by `duplicate_bank` (a copy is another bank); a rename keeps it. `GET /healthz`
reports `bankId` (the request's bank) and `bankIds` (every bank in the root) — ids only, never a name, since it is
unauthenticated; `GET /banks` carries each bank's `id`. A mutating request may name the id in `X-Cicada-Bank-Id`
beside `X-Cicada-Bank`; either mismatch is 409 `bank_mismatch` before anything runs.

**`POST /capture/session` and `POST /tools/call` (G181 phase 2).** The first takes a Claude Code or Codex session read
on the client by Cicada's own extractor (`capture-and-sleep.md`, "A session from another machine"), with an optional
`utc_offset_minutes` (−840…840; ruling 34, also on `/capture/turn`) so the id it mints carries the client's local day; the second is the
tool door (`mcp.md`, "A client of a server on another machine"). Both run their work off the event loop; the door
answers `{text, code, data, error, state, bank}` with 200 for anything a body said (a body's exception is `error`, the
stdio server's `Error: …`), 404 for an unknown tool and 403 for a tool the command-line surface does not hold.

**ETags.** `/graph`, `/inbox`, `/contributors`, `/sources`, `/sources/channels`, `/origins`,
`/banks` and `/sleep/episodes` (not a Store domain, below) all return an `ETag` and honor `If-None-Match` with a `304`. This matters: `/graph` on the
live bank is ~1.8 MB. **Ship the ETag and its client mapping together** — `GET /inbox` ETags over
`inbox`+`entities`+`episodes`, and `VersionVector.swift` maps `entities` and `episodes` onto
`.inbox`; change one half, change both. `/graph`'s `extra` carries, once `saved_posts.HIDE_POSTS` is on, the earned-post stamp and `include_posts` (G246: a reason stamped on a save moves no folder the ETag stats; the key is unchanged while off) and, for a bank that files saves in a folder, `|filed:` `saved_posts.lists_stamp` (a folder's list is made of them); with it on the stamp and the ETag share one listing of each folder and the stamp answers from per-file records, stored outside the bank so a cold start stays cheap (`features.md`), and a node-shape tag
(`graph.NODE_SHAPE`), bumped when a node gains a field a client must see or the body changes for
the same files (F1's context filter and fence strip; `+previews` when a media node's `picture` became the stored
preview path; `+quiet`, owner ruling 2026-10-20, when a node gained `quiet` — omitted when false, derived from the
entity files the ETag already covers and from episodes whose kind never changes, so no component moved; folded into
the node's `contentHash` only when true, so a lit node's hash is unchanged; `GET /entities/{id}` carries the same
`quiet`, no ETag); `/sources` carries `sources.SHAPE` in its `extra` the same way (`preview-1`: items gained `preview`;
`saved-why-2`, G191 v3: items gained `savedWhyHistory`, `lastSavedAt` and `captureThumb`). Neither moved a component,
so `VersionVector` was unchanged by those — but G191 v3 also folds the `captures` component into `/sources`' ETag (a
new site capture gives a bookmark's row its thumbnail), so `VersionVector` maps `captures` → `.sources`.
**Reading a chat app's window (ruling 96, G255; `local_sources`, `window_capture`).** `GET /sources/chat-window`
answers `{apps: {<app>: {on, at}}}` for every app ruling 96 lets the Mac app read (today `claude`). `PUT
/sources/chat-window` `{app, on}` sets one switch in `$CICADA_HOME/chat_window_switch.json` and answers the record
(`{app, on, at, by}`); an app it does not know is 422, a device token 403 (each computer turns on reading its own
windows). While an app is off, `POST /capture/turn` refuses this Mac's turns under its harness (`window_off`, 400); a
device's are its own computer's to allow.

**The person's Delete (ruling 97; `episode_delete`).** `DELETE /chats/{id}` (every conversation under the row, and the
row's own marks), `DELETE /sleep/episodes/{id}` (one conversation, from Sleep's waiting cards) and `DELETE
/capture/mine/{id}` (a device's own capture only: any other is 404; the one `DELETE` a capture-only token may make,
`auth.CAPTURE_ROUTE_PATTERNS`). Each answers `{id, deleted, read, unread, committed}`, counts only; 404 for no such
row, 409 while Sleep holds the pages or when the older version could not be committed (then nothing changed). Demo
banks refuse. A deleted episode is gone from `GET /chats`, every queue and `GET /capture/mine/{id}`. **Ruling 98:**
`?forget=true` on `DELETE /chats/{id}` and `DELETE /sleep/episodes/{id}` also removes what only those conversations
taught (`episode_forget`) and adds `forgotten: {pages_removed, pages_kept, claims_removed, claims_trimmed,
lines_removed, edges_removed, hub_entries_removed, held_names_changed, questions_removed, files_changed, committed}`.
`GET /chats/{id}/forget` and `GET /sleep/episodes/{id}/forget` are its dry run: the same counts plus `kept_because`
(enums), nothing written.

**Recently Deleted (ruling 98; `recently_deleted`, `routers/recently_deleted.py`).** `POST /recently-deleted`
`{episodes: [ep ids], forget}` is the Delete for any conversations, read or waiting, from anywhere the app shows one;
`POST /recently-deleted/preview` `{episodes}` its dry run (the forget counts). `GET /recently-deleted` answers
`{entries: [{id, kind: delete|forget, state: requested|deleted, title, day, at, by, counts, conversations, days_left}],
days: 30}`, requests first. `POST /recently-deleted/{id}/restore` (409 with a sentence when a file changed since in the
same places; nothing written), `POST .../confirm` (an agent's request, run as the person's Delete) and `POST
.../dismiss`. Every Delete answer gains `entry` and `masked` (how many waiting conversations were masked). Demo banks
refuse every write.
`POST /recently-deleted/{id}/delete-now` and `POST /recently-deleted/empty` (Delete All) answer 202 and run the hard
delete in the background (409 while Sleep writes or one already runs). `GET /recently-deleted` then carries
`emptying: {step, entries, running}` and `problem` (a sentence, or null). Delete All with nothing listed masks any older
version of a conversation that still names something deleted (`capture-and-sleep.md`, "Emptying is a hard delete").

**Storage (G258, owner 2026-12-05; `storage_usage`, `routers/storage.py`).** `GET /storage` answers at once with the
last snapshot (in memory, else `$CICADA_HOME/storage_usage.json`), with an ETag (a 304 when unchanged; the app's
`StorageModel` holds it in memory, not a Store domain), and starts one measure in the background when it is over a minute
old: `{format: 1, measuredAt, totalBytes, measuring, appReported, groups: [{id, label, bytes}], banks: [{name, active,
bytes, rows, recentlyDeleted: {count, bytes}}], rows: [{id, group, label, bytes, clearable, note}]}`. Ids and plain labels
only: no file name or path. `POST /storage/refresh` (202) measures now; `POST /storage/clear` `{kind: word_index | logos
| previews | working}` clears one disposable row and answers `{kind, freedBytes}` (any other kind is a 422);
`PUT /storage/app` `{caches, support}` is the app's own totals, which only the app measures. The server's own token only
(`auth.MASTER_ONLY_PREFIXES`): a device's token and the remote connector never reach it; no MCP tool reads it.

**What each source reads, as streams (G245, ruling 78; `source_streams`, shape `streams-1`).** `GET /sources/streams`
answers `{shape, sources: [{id, label, account, streams: [{id, label, kind, how, owner, control, state, health,
lastReadAt, pausedUntil, checkRequestedAt, count, folderCount, depth, switch, why, channel}]}]}` — the plan's section 2.1
(`docs/plans/2026-11-24-sources-redesign.md`); a field name is a contract the app codes against. `id` is the app
catalogue's (`SourceCatalogEntry.id`, `browser:<id>`, `overview:harness:<name>`); a stream id is `<source>.<stream>`, frozen
once shipped. `channel` (an addition) names the `/sources/channels/{channel}/items` channel the stream's rows live under.
The ETag is a digest of the body (the `/reading/settings` precedent: a pause lapsing changes it with no clock of its own);
the body is computed per request from small stores plus two cached passes. **Browser lists are derived from the tables
that name them** — `saved_lists.PLATFORMS` (a key with a `base` attribute groups under that site and shares its pause),
`youtube_lists.LISTS`, `substack_lists.LISTS` — so a list added there appears with no second edit; everything else is the
static table in `source_streams._static_specs`, its state from the channel rows and the connectors. `how` is the way in
use: a connector the person connected (X, Reddit, Pinterest) makes the same stream `account`. **`count` is list
membership** (`id_utils.page_lists`: a post bookmarked first and liked later counts on both; a post first kept by another door, a plain saved link, counts on a list that later saw it when its own site — `reading_hosts.site_of` of its `media.url` — is the list's source AND its lists name the list's label, never a browser bookmark folder's, so a label two sites share is never one site's alone; the items route's `stream` filter takes the same members), from one pass over the media
pages kept under `bank_index.derived`, never a scan per request; a history's is its days, LinkedIn's connections' the
kept directory's size. **A count of zero with no last read is `null`** (unknown: nobody has read it; a read that found nothing records its day, so "read and empty" stays `0`) — the app draws no number for it. `folderCount` counts the site's own folders (`save_folders`; a playlist is one). The route
writes nothing and is a plain read on a copy.
**`GET /sources/linkedin-connections/list` (G245, ruling 78 (c), owner 2026-11-24).** The person's LinkedIn connections in the
order they were made — `query` (words of a name or headline), `since`, `until` (days, inclusive; an undated row is outside any
range), `offset`, `limit` (≤ 200) → `{rows: [{id, name, headline, url, day, precision, page}], total, offset, next, kept,
exportedOn, readOn, bank}`; `precision` is `day`, `week` or `month` (a page that said "3 weeks ago" is a day counted back from
the day it was read), `page` the one person page the row is when there is exactly one (the tail's matching rules, one index of
the pages per request). **The one route that names a connection**, so it amends the sentence that the directory's API gives
"its day and size, never a name" for it alone (`GET /sources/linkedin-connections` still does): the local API only (never on
`/mcp`, `/v1` or any remote door), 409 on a demo bank, nothing written, wiped by `DELETE /sources/linkedin-connections` and by
trashing the bank. A copy answers from its own directory and the route is not in `replica_routes.GET_FROM_HOME`, like the
Contacts page's book (`contacts_book`) whose scoping it follows; the home's directory reaches an agent through the tool's
`replica: home` row (`mcp.md`). Not a Store domain: the ETag is a digest of the body and a client caches it in memory, so no
`VersionVector` mapping is needed. `POST /sources/linkedin-connections/import`'s reply gains `doubted` (a name-only match refused
for a same-name doubt, a count).
**`GET /sources/follows/list` and `DELETE /sources/follows/{site}` (G245, ruling 79 (b), owner 2026-11-24).** The accounts the
person follows on X, from `follows-x.json` outside every bank — `site` (default `x`; another is 404), `query` (words of a
name or handle), `gone` (the accounts no longer followed instead), `offset`, `limit` (≤ 200) → `{rows: [{id, name, handle, url,
day, page, proposed, goneOn}], total, offset, next, kept, gone, readOn, wholeOn, site, siteName, bank}`; `day` is the day the
current stretch of following began, `page` the one page of a person, organisation or tool the account is when there is exactly
one (the tail's rules), `proposed` that only the name says so. **The one route that names a followed account**, like the
connections' list: the local API only (never `/mcp`, `/v1` or any remote door), 409 on a demo bank, nothing written, wiped by the
delete and by trashing the bank, not in `replica_routes.GET_FROM_HOME` (a copy answers from its own directory); the ETag is a
digest of the body and a client caches it in memory only. The DELETE is the person's "Forget": it removes every account, handle
and link the site's file holds (pages keep what they gained), answers `{forgotten: <accounts kept>, bank}`, is `FORWARD` on a
copy and admitted (409 while Sleep may be reading it). The stream `x.following` (kind `following`) counts the accounts
followed now (not the gone), and its kind is in `source_streams.KINDS`.
`POST /sources/streams/check` (body `{sources?: [ids], whole?, keepOnly?}`, none or empty = every source; `whole` asks for the named sources'
saved lists to their end once more, `mcp.md`, and needs `sources`; `keepOnly` keeps what that read finds out of Sleep's queue; demo bank 409, `FORWARD` on a
replica) is the backend's half of a check: a browser list that is on and not paused is stamped `check_requested_at` (the
lists' `due` serves it first, inside the daily bound, never lifting a pause — `mcp.md`), an app's stream is only reported
(`app`), a stream read through a sign-in runs that connector's own sync once. It answers the rows of the sources asked
about plus `checked: [{stream, result}]`, `result` one of `requested`, `signed_out`, `couldnt_read`, `paused`, `app`,
`read`, `failed`, `off`, `not_connected`, `noted`.
**Every save, one filter (G260 S2, shape `saved-items-5`).** `GET /saved/items` takes `source` (a `/sources/overview`
id holding saves), `stream` (one of that source's stream ids), `folder` (a name, any case), `order` (`newest` |
`oldest`), `q` (the find, as the items route's), `offset` and `limit` (≤ 200); an unknown source, stream or order is
404, and a stream without a source is 404 (a stream is always one source's). A source's saves are exactly the rows its
own items route lists (`channel_items.filtered_rows`), so a source page's "All N" and this list filtered to it agree;
with no source it is their union, each save once under the first source that lists it. The body: `filter` (echoed),
`sources` (`[{id, label, mark, channel, count, latest}]`, every saved source holding anything, newest first), `all`
(every save, each once), for a chosen source `streams` (`[{id, label, count}]`, list-membership streams holding
anything) and `folders` (`[{name, count, covers}]`, the site's own folders among its rows, a stream's own list never one, at
most 200, biggest first; `covers` up to 4 stored-picture paths of its newest saves that have one, `[]` when none does), then `total` (what the filter and find keep), `within` (before the find), `latest`, `offset`,
`limit` and `items`: the items route's rows plus `source` and, when the save has a stored picture, `preview`
(`/entities/{id}/preview?v=…`, `media_preview.served_path`: its own picture, else the tile its list's agent posted, G260 S1). Read-only, engine-free, nothing fetched; NOT a Store
domain: the ETag rides `sources`, `episodes` and `entities` plus both shapes, the filter, the page, the mention-asks
stamp and the earned stamp, and the app keeps each answer in memory (`SavedItemsModel`). **Accounts (G245, 2026-12-21):** `author` keeps one
account's saves within a source (case and a leading `@` aside; without a source it is 404), a chosen source answers
`authors` (`[{name, count}]`, most first, at most 60, before the account filter so another can be picked), and the find
reads the account too. **A row's `day` is the day it was
saved, or null when nobody can know it (G245, 2026-12-21, `save_dates`; `storage.md`): never the day a list was read;
`posted` is the post's own day. `latest` is the newest known `day`, or null; a save with no date at all goes last in either
order. `GET /sources` carries the same `day` and `posted`, with `savedSort` (a number to order by, never shown).** Measured on a bank copy of
~5,200 saves in 12 sources, inside the route's shared scans: about 70 ms warm.
**Removing many (G245, 2026-12-21).** `POST /sources/saves/remove` takes `ids` (saved pages) or a `filter` (the grid's own:
a `source` with a `folder`, `author`, `stream`, `group` or `q`; a whole source is 422) and `expect`, the number the person
confirmed. Without `expect`, or when the count is another by now, nothing is written: `{count, needsConfirm: true}`. With
it, each save goes as one does (`POST /sources/bookmarks/remove`: page archived, episode stamped, every copy of the
link), in one admission, committed as the person 500 paths a commit, and `removed` lists the ids for
`POST /sources/saves/restore` `{ids}`, its Undo (only what Cicada removed comes back). The site the post was saved on is
not touched, and a removed save still on its list stays removed when the list is read again. 409 while Sleep holds the
pages or in a demo bank; both `FORWARD` on a replica.
With a filter, `except` lists the saves taken out of it ("select all", less a few). A page's `media` block (`GET /entities/{id}`)
carries `folders`, `posted` and `savedDay` for a save: null when nobody can know the day, never the day a list was read. Its
`preview` is the picture the grid shows: the page's own, else the tile a list read brought.
**Look-alikes (G260 S3).** `GET /sources/saved/{media_entity_id}/like?k=` (1–24, default 8): the saves from every
source that look like this one, best first, `{of, basis, items: [{id, title, url, site, picture, score}]}`. `basis` is
`picture` (its picture against every other save's, the local picture index) or `words` (its page's words, when it has no
picture there), `null` when it has neither; `picture` is the API path the tile loads (the indexed picture, else
`media_preview.served_path`); `score` is the lift (`image_index.neighbours`, `storage.md` "Look-alikes"). 404: not a
live saved page. Read-only and local: nothing embedded or fetched, the id never logged, no ETag (the card reads it once
when it opens). The same body as `cicada_find_saved(like=<id>)` (`look_alikes.find`, `mcp.md`).
**Search the saves by words or a picture (G260 S8).** `POST /saved/find` `{q?, image_base64?, k?}` (exactly one of `q`
and `image_base64`; `k` 1–24, default 24): `{by: "words" | "picture", items: [{id, title, url, site, picture, score, via}],
unavailable?}`, best first (`look_alikes.search`). `via` lists what matched (`picture`: the text or the picture is
close to its picture's vector; `words`: close to its page's words). `unavailable` is `picture_model` (the encoder is
not installed: never fetched by this route) or `unreadable`. 400: neither or both, bad base64, not a PNG or JPEG, over
4 MB. A POST so neither the words nor the picture lands in a URL or an access log; read-only and local, nothing kept.
The ordinary find on `GET /saved/items?q=` also adds the saves whose picture or words the find is close to (at most
24, after the saves whose words match), and its ETag rides the picture index's stamp for a find.


**No Map route (G260).** `GET /saved/map` (every save at once, for Graph › Map's canvas) shipped in S4 and was
removed when the Map was dropped (owner 2026-12-05 19:10): Graph › Grid reads `/saved/items` pages as Sources › Saved
does.
**Items by stream and folder (G245, shape `g161-23`).** `GET /sources/channels/{id}/items` takes `stream` (a stream id;
404 for an unknown one) and `folder` (a name, any case, within it — a bookmark folder, a collection, a playlist): `all`
is then that stream's or folder's. A stream that is the whole channel (a history, Notes) keeps every row. A saved-list
row (a media page of a list origin, or a member of a list another door kept first) gains `lists` (the labels of the lists it is on: its page's `folder:` and
`collections:`), `folders` (the site's own, `save_folders`, minus any already a list), `depth` (deepest first, ruling 78 (e):
`watched` = the person's own agent recorded a watch of the link; `asked` = the person talked about it and an ask waits for
their agent on the video or reading queue, honoured now (`mention_asks.waiting_hashes`, one read of each queue file per
request); `read` = Sleep read its save, or an agent recorded a read of its page; `kept` = indexed, no model has read it; the items ETag
also carries both queue files' mtimes, so a removed ask moves it) and `posted` (the post's own day: the `posted` the record tool kept in the save's episode frontmatter, else a
url-index `posted_at` or `published_at`; the row's `day` stays the day it was kept). **Shape `g161-25`:** the row also carries `author` — who wrote the post as the list showed it (the record tool's `author`, kept on the save's page as `media.channel` — one line, at most 60 characters, given once to a save kept before it, never rewritten; an X handle wears its `@`), absent when the list showed none; `lists` names a list by its stream's own label (LinkedIn's saved posts, filed under the export's "Saved Items", are listed as "Saved posts"; only the display changes, never the stored name or the membership). `folder` is never logged (`main._REDACTED_PARAMS`).
**Where an item lives (G161, ROR-111, shape `g161-17`).** A row on `GET /sources/channels/{id}/items` whose item records
a place carries `place`: its kind alone (`notes`, `github`, `web`), never the URL or a note's id, so a list stays titles
only. `GET /sources/channels/{id}/items/{item}/place` answers one listed item on the person's click:
`{kind: "notes", note_id}` or `{kind: "github"|"web", url}`; 404 when the channel does not list it or no place is known. No
ETag, not a Store domain, never cached, nothing fetched. Only an http(s) link with a host and no credentials is a place
(`channel_items._web_place`): `file:`, a custom scheme, a backslash or a space is none. GitHub is said by the exact host.
A note's place is Notes' own `x-coredata://` id from the notes index or the episode's header, never a body. A locked note
is never listed, so it never answers, and the route is not on the remote connector.

**His groups of saves (G260 S5, shape `saved-items-2`).** `/saved/items` takes `group` (a group id,
`other`, or `none` for the saves not in a group yet; an unknown one answers 404), put `group` on each row that sits in
one, and answer `groups`: his live groups in the order he made them, then Other and none, each with its count under
the filter before the group and the find. Their ETags ride `saved_groups.stamp`. `GET /saved/groups` lists his groups
(id, name, named_by, technique, description) and `undo` (op, action, label, or null); `GET /saved/groups/of/{save}`
answers one save's `group` and `by`. Writes (each inside write admission, 409 while Sleep holds the pages or on a
clash, `detail.existing` naming the group that holds a name): `POST /saved/groups` `{name, description?,
technique?}`, `PATCH /saved/groups/{id}` `{name}`, `POST /saved/groups/{id}/merge` `{into}`, `POST
/saved/groups/{id}/split` `{name, saves}`, `DELETE /saved/groups/{id}`, `PUT /saved/groups/placements` `{saves,
group}` (null takes them out), `POST /saved/groups/undo` `{op?}`. Each answers `op`, `action` and the new `undo`. The
store is `storage.md`'s *His groups of saves*.

**The standing rules (G274).** `GET /memory/rules` → `{rules: [{id, rule, day, agent, notes, own, shown}]}` in the order
a session is shown them (`shown`: within the primer's ten). `PUT /memory/rules/{id}` `{rule}` puts one in the person's
words, `DELETE /memory/rules/{id}` removes it; both answer `{was, rule}`, write the person's block inside write
admission (409 while Sleep holds the pages, or on a demo), and 422 on an id that is gone or words that are no rule. An
id is of the rule's words, so it changes when they do. The CLI is `cicada rules list`, `rules change <id> "<words>"` and
`rules remove <id>`, the last two refused from an agent's shell.

**Sleep's suggested groups (G260 S6).** `GET /saved/groups/suggestion` → `{suggestion: {id, made, basis, total, groups:
[{key, name, description, count, examples: [{id, title}]}]} | null, asked}` (ETag'd on `group_suggest.stamp`; nothing in it is
his until accepted). `POST /saved/groups/suggestion/ask` sets Sleep's *look again* flag (no model runs here), `POST
.../dismiss` `{id}` closes the pending one (404 when it is gone), and `POST .../accept` `{id, groups: [{name,
description}]}` (inside write admission, 409 while Sleep holds the pages) makes his final list in one action, answering
`groups`, `skipped` (`{name, why: taken|ingredient|other|empty}`) and `undo`. The inbox serves one `group_suggestion` item
above the questions while one waits (derived, like `agent_request`; resolve `optionKey` `look` leaves it, `dismiss` closes
it; an agent may not answer it). On a replica all three writes forward to the home.

**Sleep sorts his saves (G260 S7).** `GET /saved/groups` (shape `saved-groups-2`) adds `sorted`: `{op, label, placed, at}`
for Sleep's newest sorting that is not taken back, or null. `POST /saved/groups/undo-sort` `{op?}` (inside write admission)
puts every save of that night back where it was, except those he moved since (`back` counts them); 409 when Sleep sorted
again meanwhile or there is nothing to undo. The inbox serves at most one `group_question` item above the questions (derived
from `$CICADA_HOME/group-sorting/<bank>.json`, like `group_suggestion`; never beside one); `POST /inbox/{id}/resolve` takes
`optionKey` `make` (his own name in `answer`; 409 for a taken name or an ingredient's, 409 while Sleep holds the pages) or
`dismiss`; an agent may not answer it; 404 once it is gone.

**Where a source's items live (2026-11-04, shape `g161-16`).** `GET /sources/channels/{id}/collections` answers `{channel,
accounts: [{name, provider, count, collections: [{id, name, count, latest}]}]}` for `notes`, `calendar-local` and
`reminders-local`, and no accounts for any other channel the bank knows; an unknown channel is a 404. `notes` adds
`locked`, how many locked notes the last read found (G234; `sync_state.json` moves `sources`, so the ETag moves with it).
**Shape `g161-24` (A.4, G245), additive:** for `notes` and `notion-api` each collection also carries `path` (names outermost
first), `parent` (the holding folder's id or null), `children`, `depth` and `total` (with everything under it), and the
`collections` array is already the tree walked top-down in the owning app's order (`notion-api`: one unnamed account, plus
`unfiled`); `notes` adds `pinsRead` (true/false, null before any read said) here and on its `items`, whose rows carry
`modifiedAt` and `snippet` and list by the modified instant, pinned first (`collection` = a parent folder lists its own
notes and everything under it, so the page's `total` for a folder is the rows it lists; `count` stays its own); `notion-api` lists by last edited. `POST
/sources/sync-notes` takes `noteFolderPaths` and `noteFolders` beside the dump (`capture-and-sleep.md`). Read-only and
engine-free. Its ETag is `sources` + `episodes` with `extra` = `channel_items.SHAPE|collections|<channel>|<digest of the
kept names>`, and `GET …/items?collection=<id>` narrows a page under its own ETag. Neither is a Store domain, so no
`VersionVector` mapping: `ChannelItemsCache` revalidates when a page opens and whenever the channels move, and a 304 or a
failure keeps what it holds (`capture-and-sleep.md`, "Where an item lives").
**Chat source pages (2026-11-03, shape `g161-12`, overview `overview-v12`).** On `GET /sources/channels/{id}/items` for a
chat source (`imessage`, `whatsapp`, `telegram-chats`) each chat row adds `ticked` (now), `pinned` (only when set),
`last_at` (the newest stored message, aware UTC) and `synced_at` (the newest write of any of its sittings), and its
`chat` adds `picture` — an API path on Cicada (`/entities/<id>/picture?v=` or `/photo`) when the chat stands for a page
(the person's own chat → the owner's page; a one-to-one chat → its correspondent's page, `messages_photos.chat_pages`);
pinned rows list first, then the apps' order. A ticked chat with nothing stored yet lists too (no `day`). The pin is
written through each source's own settings route (`PUT /sources/{messages|whatsapp|telegram}/settings`
`{conversation: {id, pinned}}`, the tick's route, one `user` commit of the settings file; a pin never ticks), and the
three settings files ride the `sources` component by mtime (`sync_service.CHAT_SETTINGS_FILENAMES`; client mapping
unchanged, `sources` → `.sources`). `GET /sources/messages/chats/{id}/sittings` (any chat source) adds `ticked` and
lists **no** sittings for an unticked chat (G179's ticked-only rail on the chat page's panel; 404 only when it is not a
chat hash, or holds nothing and is not ticked); its ETag now rides `sources` with `episodes`. Readwise's rows are gone
from the overview (`overview-v12`); the connector routes are the generic ones and stay.
**G191 v4.** `/sources` items gained `leftBrowser` `[{browser, channel, since}]` (shape `saved-why-3`): the browsers a
bookmark has left, read from the bookmark seen-set's `left` map. That file (`sources/bookmark_seen.json`) is not `*.md`, so
the `sources` component's directory fingerprint never saw it — it now rides the component by its own mtime (client
mapping unchanged: `sources` → `.sources`). `GET /sources/channels/{id}/items` for a bookmark channel also lists the links
that left the browser, each with `left` (shape `g161-2`); since ruling 39 (2026-10-24, shape `g161-7`) a row whose item
came in days after its own date carries `received` (that day), and `GET /episodes/{id}/text` carries `receivedAt` on the
same rule (ETag extra `recv1`; the app's `EpisodeText.receivedAt` and `ChannelItem.received`). Sources v3 (2026-10-19, shape `g161-3`): a saved link's row adds `host`, `site` and `why` (the newest *Ask why* answer, read only for the page served), and a channel-less saved import is listed by its Sources row id; `GET /sources/overview` rows carry `intent` (`saved` | `captured`, ETag shape `overview-v3`; `app.md`, "Sources page — v3"). `GET /sources/saved/{media_entity_id}/site-icon` serves a saved link's own site icon, asked of that site only (owner ruling 2026-10-19; `storage.md`); 404 = draw the monogram; `GET /sources/saved/episodes/{episode_id}/site-icon` serves the same for a Waiting row of a saved link with no page yet (2026-10-20), and `GET /sources` items carry `siteKey` (shape `site-key-1`), `GET /sleep/episodes` rows `site` (`episodes-2`) and `device`, the device id that posted it, null for this server (`episodes-3`, G212: the Sleep page's machines strip) — client mappings unchanged, both are in-memory reads. Sources v4 (2026-10-19, shapes `g161-4` / `overview-v4`): an overview row adds `waiting`, `faces` and `facesMore`, and its ETag folds in `photos` (a chat face carries its photo's hash) — `VersionVector` maps `photos` to `.sourcesOverview` in the same PR; a list row drops a trailing " · <its day>", a Messages row carries `chat`, a watched day `videos` (month summaries unlisted). Review of #358 (shape `g161-5`): Messages lists one row per chat (`kind: chat`, `sittings`), a saved row's faces come from the set its list lists and only while its count is above zero, and the items ETag folds in `photos` too (`messages_photos.stamp` hashes every stored photo). New: `GET /sources/watch-history/days/{episode}` (a day's videos, ETag, not a Store domain), `GET /sources/watch-history/days/{episode}/videos/{video_id}/thumbnail`, `GET /sources/saved/{media_entity_id}/still` (marks-2: a saved YouTube video's still by its page's id, the same store; items shape `g161-6` adds `video` on such a row and `host`/`site` on a saved link's waiting episode row; the overview's ETag folds the `siteIcons` sync component — the own-site icon index, mapped by `VersionVector` to `.sourcesOverview` in the same PR — because a saved row's faces put cached icons first), `GET /sources/messages/chats/{conversation}/sittings` (ETag, not a Store domain) and `GET /sources/messages/chats/{conversation}/photo` (404 = no picture; `storage.md`). `POST /sources/sync-bookmarks` gained `leftMarked`;
`removalsProposed` stays on the wire and is always 0 for bookmarks. `GET /sources/saved-why/options` serves the four
reasons and an always-empty `projects`; `POST`/`PUT /sources/saved-why` still accept a retired reason (`technique`) and a
project (an edit may keep an archived one). **The taste ladder (2026-12-05, owner yes):** `POST`/`PUT /sources/saved-why`, a save's `why` and a picture's `why` add `stance` (`like` default, `reject` = "Not for me") and `feels`, `feelsLike`, `ingredients` (at most 5 each, 40 characters each; 422 past that or for an unknown stance); a reject or one pick is a reason on its own. Stored only when said (`stance` only when `reject`), so an answer without them is unchanged; `savedWhy` always carries `stance` and the three lists. The section adds `- Not for me.` first, then `- Feels …`, `- Feels like …`, `- Ingredient: …`; `reason_of`'s line carries the same words. The options add `taste: {feels, feelsLike, ingredients: [{label, uses, last, sites}], designSites, maxItems, maxChars}` (`save_taste.options`: his past picks, his typed words by fixed patterns, `design/techniques/*.md` names; by code, cached on the episodes' headers; Feels' cold start is six plain words, the other two rows stay empty until he has one). A client sends the taste fields only when the options carry `taste` (an older backend refuses unknown fields). A paired phone reads the same body at `GET /capture/save-options` (a capture-token read, ruling 95) and keeps it in its App Group, so the share sheet never waits on the network. Find (`search_service`) and `saved_lookup` rank a save whose reason starts `Not for me.` (index `meta.stance`) below every like, unless the query asks for what he didn't like. project (an edit may keep an archived one). **G191 v7 (2026-10-23):** the options add `more`, the 38-reason bank the panel
suggests from (`saved_why.MORE`; `reasons` is unchanged, so an older app shows the same four); a bank key is accepted and
stored exactly like a fixed one (its key in `saved_why`, its label as the person's line in the section). The two sides
share `api/tests/fixtures/saved_why_reasons.json`. New, read-only (`NONE` in the write-admission table):
`POST /sources/saved-why/suggest` `{url, title}` → `{basis, scores[{key, score}]}` — cosine similarity of each bank
reason to the link's title, host and path (never its query) by EmbeddingGemma **only when it is already installed**
(`onnx_embedder.find(PREFERRED_ID)`; never a download, a bundled-model fallback or a metered embedding service), else
`basis: none`. Nothing written, nothing logged.

**G246 (ruling 81, Track K).** `GET /sources/keep-as-page?url=` (or `?entity=<page id>` for a row of a list, which holds no link; Track 2b: the same on `POST`'s `entity`, one of the two, 422 for neither, the save found as the oldest episode naming the page) → `{state: none|row|kept|page, canUndo, becauseOf[], mediaEntityId}` (always `none` while `saved_posts.HIDE_POSTS` is off) and `POST /sources/keep-as-page {url, kept=true}` → `{status: kept|undone|unchanged, state…, episodeId}`: 404 for a link not saved or a save with no page, 409 in a demo bank, while Sleep holds the pages, or for "Back to a row" when another sign holds the page; `FORWARD` on a replica, `_DEMO_GATE`d, admitted. `GET /graph` gained `hiddenPosts` (an int, 0 while off and with `include_posts`); no ETag moved, since neither field changes while the constant is off.

**G191 v3 bookmark writes** (both 409 in a demo bank and while Sleep holds the pages, both committed alone as
`Cicada-Author: user`): `PUT /sources/saved-why` `{url, at, reasons[], project?, text?}` changes the one answer given at
`at` (404 when there is none; its `at` and `addedAt` kept, `editedAt` stamped; 2026-10-19: an edit that changes nothing —
the same reasons in any order, project and words — writes nothing, stamps nothing and commits nothing, so the panel the
star opens on a saved page can be left as it was); `POST /sources/bookmarks/remove`
`{url}` archives the link's media page (never deleted) and stamps its episode `source_deleted_at` (trigger
`user/bookmark_remove`; 404 for a link not held, idempotent). `POST /sources/saved-why` gained `addedAt` (the moment of
saving it answers) and answers with `history`. The app reaches both through `Store.perform` (`SavedWhyWrite`,
`BookmarkRemove`), refreshing `.sources`. An entity node's hash also folds its derived
`contexts` and `summary`, so `GraphDiff` re-pushes a node whose derivation changed. `/projects` and
`/projects/{id}/timeline` (G141) ETag over `entities`+`episodes`+`inbox` with `extra` =
`projects|<shape>|<author shape>|<machine zone>` (`git_service.AUTHOR_SHAPE` since round 4, R4B-9) — never today, never a viewer zone — and are **not** Store domains
(no `VersionVector` mapping, fetched on demand like provenance). A timeline item carries at most
12 participants plus `participantsTotal`, and a cluster group at most 8 names no page holds yet
(round 4 D6). A list row's `activity` is the window's first day only — the row bar's start, all the list draws from it;
the detail keeps the series (`PROJECT_SHAPE` g141-4, 2026-10-19: 40 % of the list's body at 700 projects). g141-5 (2026-10-22, ruling 36 D4): a row carries `origin` (`repo` | `words` | null — read from the page alone, no conversation), the detail `origin` {kind, stored, why, day, episode, quote, repoName, via}, the six standard `sections` (`project_sections.SECTIONS`: overview · timeline · done · expected · design · people; each {key, title, writtenBy, entries ≤ 40 + more, markdown}) and `people` (every linked person page). g141-6 (2026-10-23): a row and the detail carry `lastRepoDay` (the newest local day an agent session ran in the project's repository, from the hook's observation in episode frontmatter); `momentDays` / `lastMomentDay` are every day a claim about the project was said, a happening's day and those repository days (the list's rule, so list and detail agree, R-PJB19); a moment is listed only where the project is discussed in substance (`project_timeline._substantive`). The person's writes (G141 PJ-3b) —
`POST /projects/{id}/milestones`, `PATCH /projects/{id}/milestones/{slug}`, `POST /projects/{id}/happenings`
(the Log: one time phrase becomes the day, a companion episode keeps the words), `POST
/projects/{id}/threads/{claim_id}` and `POST /projects/{id}/withdraw` (happenings only) — answer **409**
while Sleep runs and each commits alone over its own pages as `Cicada-Author: user`,
`user/companion_app`.
**g141-7 (2026-10-27, ruling 45).** A row and the detail's `project` carry `mine`, `mineVia`, `description` and
`descriptionBy` {by, day, session?}, and `oneLiner` is the person's description when there is one. `GET /projects` (g141-10, ruling 56) sends
only the person's own rows; `project_timeline.list_projects`, which `followups` reads, still holds every page. `suggested`
and `dismissed` are always empty, kept one release for a client built against g141-7..9 (remove after 0.9). A page not
started answers on `GET /projects/{id}/timeline` as before, `mine: false`.
The detail adds `influences` [{id, source, label, url, entity, entityType, tag, how, by, day, claimId, predicate, ref,
page, reversed}], `conversationCount` and `knowledge` [{provider, projectId, name, episode, instructions, start, end,
docs}]. The client mapping ships with the bump: the app's `ProjectsCache` keys both reads on the server's ETag, so the
new shape refetches once. New routes, each **admitted** (409 while Sleep holds the pages), committing alone as
`Cicada-Author: user`: `POST /projects` {name, description, via?: cli, pages?: [id or name, ≤ 100]} (a name a project, concept or tool page
holds starts that page, `action: "started"`, its id, words and history kept; a name only another kind of page holds, or two
pages could answer to, is **409** naming them; since 2026-11-04 `description` keeps its paragraphs, ≤ 4,000 characters, and
`pages` attaches pages of any kind in the same write — each checked first, a 400 naming an unknown, dropped or owner
page writes nothing; a GitHub repository page joins `repositories:` through `github_repos.link`, any other page
`entities_added`; one commit, the new page `created`, each repository page's back-link `updated`; all or nothing —
a refusal that can only be checked once the page exists, such as a `part-of` claim naming the new project, or any other
failure while attaching removes the new page and restores each back-link, `project_ownership.create_with_pages`; the
description is scrubbed on every door, `clean_description`, its count ledgered as `project`), `POST /projects/{id}/accept` {name?} ("Add to my projects": a fallback page is retyped in place; a `g-p-` id is a 404
since ruling 56), `POST /projects/{id}/dismiss` ("Remove from my projects"), `PATCH /projects/{id}` {name?, description?},
`POST /projects/{id}/pages` {entity, remove?} (Pages in this project; a repository page is one of its repositories,
ruling 53, and its removal unlinks it — remembered — and says "Not part of it"; `project_ownership.attach`),
`POST /projects/{id}/conversations` {episode, remove?} (the whole conversation — every episode of its session or source
id — in one page write), `POST /projects/{id}/influences` {url? | what? | entity?, how?,
note?} and `POST /projects/{id}/influences/withdraw` {claimId, page?} | {ref, predicate?}. `GET
/projects/{id}/conversations?offset&limit` (≤ 200) answers {project, total, counts: {repo, named, claims, added, provider,
relay}, conversations: [TimelineConversation + {day, why, relayed, providerLabel, manual}], offset, partial} — the same
ETag folding as the timeline, no ETag while the word index builds or a raw scan answered (`partial`).

**The settings file (2026-10-13).** A developer checkout's settings file is `api/.env`, found by `api/settings_file.py`
from the package's own folder — **never the working directory**, so neither the repo root (the launchd backend's cwd)
nor an agent's project folder (an MCP server's or hook's cwd) can put a `.env` in its place. `Settings.env_file` is that
absolute path, so every process that builds `Settings` reads the file's `CICADA_` fields; **the environment always wins**
over it. The backend's entry (`api/main.py`, before any other import) also runs `settings_file.load()`: it forces
`LITELLM_MODE=PRODUCTION`, which turns off litellm's import-time `load_dotenv()` (it walks up from litellm's own folder,
so it read `api/.env` only when the venv sat inside `api/`, and the main checkout's file from a worktree sharing that
venv), then fills `os.environ` from the file without replacing anything already set — the outbound gates, telemetry,
the API token and litellm's provider keys read `os.environ`. The keys that reach `os.environ` are the ones litellm's
load put there before; every `claude`/`codex` child still runs under `scrubbed_env` (provider keys and plan overrides
stripped). A **release** (G182) has no settings file (`CICADA_DISTRIBUTION=release` turns the lookup off; the bundle
carries tracked files only): its settings are the launcher's and plist's environment, the app's own preferences, and
provider keys in `$CICADA_HOME/secrets.env`. The `cicada` command keeps its own bootstrap (`mcp.md`) and reads no file
through `Settings`. `GET /status` carries `settings`: `file` (`"api/.env"` or null), `fromFile`, `fromEnvironment` and
`replacedByEnvironment` (only where the environment's value differs from the file's; an equal value, as the plist's
memory path or the app-spawned developer backend's copy of the file, counts as from the file) — `CICADA_` names only,
never a value — and `effective`, the four values Sleep's pace and page
writing turn on (`agentMaxConcurrency`, `sleepResolveConcurrency`, `summarySynthesisEnabled`, `pageArticlesEnabled`).
The backend logs the same names once at startup. No Settings page shows them since 2026-10-22 (settings defaults,
`app.md`): they are a developer's to read, here and in that log.

**How long a waiting item has waited (2026-12-02).** A conversation Sleep read that went on afterwards is waiting again
for its new turns only, so its age is not its `timestamp` (when it began) but `waitingSince`
(`episode_waiting.waiting_since`): its first turn after Sleep last read it, else its last capture after that, else when
it was read; one Sleep never read waits from its `timestamp`. When Sleep read it is `read_at`, stamped beside
`processed: true` by the Sleep cycle and kept through a re-queue; an episode read before the stamp answers from the
bank's last `Sleep cycle` commit (one `git log`, 30 days, on its own thread). `waitingSince` rides `GET /sleep/queue`
rows, `GET /capture/queue`'s `mine[]` and `GET /sleep/episodes?processed=false` rows (shape `episodes-13`), and
`sleep_debt` ("Overdue") ages from it. `GET /sleep/queue` also answers `waiting`, the count of its rows that are not
`filed` (`total` still counts them, unchanged for old clients).

**`GET /sleep/episodes` (2026-10-19)** answers a bare list of episode rows, as before. With no query it is every
episode (the original shape, kept for any client still asking); `processed=false` is only the waiting ones — what the
app asks for (`APIClient.fetchEpisodeQueue(etag:)`: the Sleep page's Waiting rows and count fallback, a source's queue
strip) — and `processed=true` with `offset`/`limit` (≤ 1000) pages the read ones; `X-Total-Count` is the filtered total.
The paged call has no app client, and none is needed (checked 2026-10-19): no surface lists read conversations from
this route — Sleep › Past reads runs (`/sleep/history`, `/sleep/runs/{id}`, and a card's items, below), the waiting list is `/sleep/queue` (≤ 200)
and `processed=false`, and a source's conversations are `/conversations/recent` (≤ 200, filtered before its cap). A
surface that one day lists read episodes pages here instead of downloading them all.

**What a run's corrections reached (G104 slice 3, TODO ruling 75).** `GET /sleep/runs/{id}` carries `corrections`
(`SleepRunCorrections`, shape `corrections-1`): `null` when no conversation the run read was revised, never zeros; else
conversations revised, claims withdrawn / superseded, passages rewritten, pages archived (each `{page, episode,
restorable}`, `restorable` read live), aliases dropped, held items dropped (claims and prose of a name not yet on a
page), questions withdrawn, and pages kept with the `revision_cascade.SUPPORTS` enum that kept them — ids, enums and
counts only. `POST /entities/{id}/restore-correction` undoes one archive the cascade made (`{entityId, status,
confidence}`; 404 no such page, 409 a page not archived by a correction or while Sleep holds the pages), committed as
the person so the rule never archives it again; demo-gated and forwarded by a replica. `POST /sources/folders/{id}/sync`
answers `resend` (relpaths): files of a meeting whose held file was deleted, which the app drops from its manifest and
posts again (or reports deleted). A span, provenance row and page citation carry `sourceRemoved` (boolean) when the
source episode was deleted (`source_spans` shape `spans2`, `page_blocks` `blocks-7`, provenance `removed1`).
**`POST /capture/source-edit`** (G244, TODO ruling 76; demo-gated, Awake: no Sleep gate, no model, the capture token or a
device token) `{folder_id, relpath, sha256, harness, session_id, transcript_path?, tool, at}` → `{status: "attached" |
"held" | "refused", episodes, reason?}`: an agent's own file tool edited a file in a watched folder, and its hook posts the
file's hash and never its words; `held` waits for the folder sync to stage that hash (7 days), `refused` names an enum
(`reason`: an unknown folder, a path outside its globs, a session or harness the route will not take). The backend never
opens `relpath` (the `~/Library` rail). A span, provenance row and page citation carry `correctedBy`
(`{harness, model?, at} | null`) beside `sourceRemoved` (`source_spans`); a run's `corrections.revised` entries may carry
`by` (the harness). The route is a capture write, so `/v1` generation and `/mcp` have no tool for it.

**What one consolidation read and wrote (owner 2026-10-26, the run card).** `GET /sleep/runs/{id}/items` (a run's batch
commits, from its `sleep_run` ledger rows; 404 for an unknown run) and `GET /sleep/history/{commit}/items` (one Sleep
cycle's commit; 404 for a decay, inbox or non-Sleep commit) answer `SleepConsolidated`: `conversations` (id, title,
origin, timestamp), `created` / `updated` pages (id, name, type, `gone`), `questionsRaised` / `questionsSettled` (id,
title, kind, entityId, status), whole `counts` and `truncated` (each list ≤ 200). Read from the bank's history — each
commit's own file list (`diff-tree --root --name-status -M`: an episode's `processed` flip, a page added or modified, an
`inbox/inbox-*.md` added, an item moved under `inbox/settled/`) — never a model. Sleep's settles are commits of their own (`Inbox settled by Sleep (<kind>) <date>`, or `(<n> questions)` for a pass's settles together, `inbox_tend`; every record added in one is listed), never inside a batch commit, so the settled questions come from those commits inside the run's window (`started_at` → `finished_at`, or the cycle's commit less its duration → the commit, plus a 300 s grace for the per-drain tidy; `sleep_consolidated.settle_commits`) — a person's `Inbox resolution` is never one; names and titles are read from the bank
now. ETag over `git_head`, `entities`, `episodes`, `inbox`, `telemetry` and `sleep_consolidated.SHAPE`; the client mapping
is `APIClient.fetchSleepConsolidated(_:etag:)` → `SleepViewModel.consolidated` (a 304 keeps its copy). `/sleep/history`'s
`run` gained the whole run's `created`, `updated`, `questionsRaised`, `usageSummary` and `models` (`cycle_usage._run_figures`).
Rows are chosen from `bank_index`'s cached headers (`sleep_cycle.episode_headers`) and only the sent rows' bodies are
read: on a synthetic 8,237-episode bank (10 waiting) the bare call is 4.3 MB / 1.7 s warm before and 0.4 s after, the
waiting list 5 KB / 45 ms, a 304 ~25 ms. ETag over `episodes` with `extra` = `sleep.EPISODES_SHAPE|<query>|<folders.json
mtime>` (a folder file's row copies its path from that registry). Not a Store domain: no `VersionVector` mapping —
`SleepViewModel` holds the rows and the tag in memory, sends `If-None-Match` on every `load()` and drops both on a bank
switch.

**The pages per source (owner 2026-11-24, items-5).** Additive on the run card's body, `sleep_consolidated.SHAPE` bumped to
`items-5`. A page row says `change` (`created` | `updated` | `archived` | `removed`) and `episodes`, the ids of THIS run's
conversations that fed it (its `source_episodes` ∩ the run's own, never another run's); a conversation row says `pages`
(the ids of the listed pages it fed, so every id resolves in a list; a page past the 200 cap is not linked) and the Waiting
row's facts — `device` (`null` is the home), `site` (a saved link's own site key) and `meeting` (`{app, durationS,
attendees}`) — from the one `episode_copy.row_facets` that `GET /sleep/episodes` also builds its rows with. The body gains
`archived` and `removed` beside `created` / `updated`, and `counts` gains `archived` and `removed`; a page is in exactly one
list by its final state in the run (removed > archived > created > updated), and each count is its list's whole length.
**Removed** is a deleted page file (a rename's source counts: `-M` pairs a merged-away page with a look-alike new one); its
name, type and sources come from its last version (`git show <commit>^:entities/<id>.md`, one call a page) and it is
`gone`. **Archived** is read from the diffs, never from the page's status today (a later run may have restored or archived
it): a `status:` line changing to `archived` in a run commit (one `diff-tree -p -G^status:` a commit that modified a page), or
in the batch's own `Sleep cycle … (decay)` commit, which `_finalize` makes first and which the run ledger does not list — it
is tied to a run commit only when it is the first non-`State snapshot` commit before it and no more than 600 s earlier
(`DECAY_TIE_S`); a commit another writer made between them leaves it untied and the page unreported, never wrongly reported.
A page the decay commit only re-scored is not listed (decay is not a read). Cost per run commit: its file list, one
`git log -n 4`, one status diff (skipped with no modified page) and one for its decay commit. (The manifest's `sessions:`
value is comma-split by `parse_cycle_body`, but nothing here reads the manifest, so that truncation does not matter to this
route.) The app's fixture `sleep-run-items.json` is this route's wire over a synthetic bank (`test_sleep_v5_app_fixtures`).

**A count is a count of real changes; every page says what caused it (owner 2026-11-24, items-6).** The owner opened a
run and read "1,864 pages updated" and a raw diff of two JSON lines that differ in a key far off to the right, and asked
what influenced the change. The measured run's main commit touched 1,939 entity files: 1,930 only moved claim
bookkeeping (`decayed_through` on 5,225 claims, `confidence` also on 812: silence), 3 only frontmatter stamps, ~5 changed in
substance. `sleep_consolidated.SHAPE` is `items-6`; **the meaning of `updated` changed** (a client that read "files git
saw" now reads pages really changed).

*One classification* (`page_change`, from each commit's `-U0` patch — git, never a model) of what a commit did to a page:
`created` / `removed` (the file's own add and delete), **bookkeeping** (`last_referenced`, `learned_on`,
`decayed_through`, `version`, `enrichment_attempted`/`enrichment_status`, `read_late`, the ledgers' `claims_ledger` and `facts_ledger` stamps;
on a claim `decayed_through`, `read_late`, `recorded_at`/`recorded_ts`, `session_id(s)`, `authored_by`, `origin`,
`premises`, `date_basis`, `participants`, evidence offsets that move inside the same conversations) — **not a change:
counted nowhere, listed nowhere** (only `counts.bookkeeping`, a diagnostic), **fade** (`confidence` / `faded_by_age` on a
claim or the page, a page moving between `active` and `decaying`: silence alone — its own quiet list) and **substance**
(a fact added, withdrawn or changed in a field a person reads; prose; `status` to archived/restored; name, type, aliases,
tags, sources, decay class; a conversation newly named in `source_episodes` **or taken out of it** (a revision cascade, a merge); a change to `related`, `sources_removed`, `aliases_removed` or `aliases_kept`, which the person or a cascade decided; `decay_rate` alone is derived from `decay_class` and stays bookkeeping). A page's claims are its fence **plus its
ledger file** (`entities/<id>.claims.jsonl`): both patches are read, a claim that moved between them cancels, and a page
whose ledger appeared or went is compared in full. The fast path reads claim lines (JSON) and `key: value` frontmatter
lines and parses no page — a `key: value` line counts as frontmatter only above the page's closing `---` (one `git cat-file --batch` for the few pages that have such a line; a paragraph reading `version: 2 of the plan` is prose); any other changed line (prose, a list item, a fence marker) sends that one page to
`page_change.compare`, which parses both versions (`git cat-file --batch`). A page across a run's commits is in exactly one
list by its final state: removed > archived > created > updated > faded > bookkeeping.

*What changed* on the opened card (`GET /sleep/runs/{id}/items`, `GET /sleep/history/{commit}/items`): `updated` is
substance only; the body gains `faded` (a list of page rows, ≤ 200, the same `CAP`); `counts` gains `faded` and
`bookkeeping` (whole counts: `created`, `updated`, `archived`, `removed`, `faded` are each their list's whole length).
*Why*: every page row (all five lists) gains `steps` — the run's commits that changed it named from a closed set, oldest
first, each once: `reading` (the batch's own manifest trigger `sleep/extraction`, `sleep/promotion`…), `decay`
(the batch's `(decay)` commit, or `sleep/decay`; **every page in `faded` is `decay`**, whatever its commit's trigger says), `conflict` (`sleep/conflict_resolution`), `settled` (a question Sleep
settled: `Inbox settled by Sleep`, `Titled by a nickname by Sleep`), `join` (`sleep/dedup`, a same-name review, an arrival
join, a merge or split, a dedup sweep), `source_check` (`Source refresh`, `Site check`, `Where to check`, `Source links`),
`link_enrichment`, `summary` (`In short`, `Recording notes`), `web` (`Web check`, `Web context`), `expiry` (`Expiry`,
`Follow-ups`), `import` (`LinkedIn connections`, `Contacts`, `Followed accounts`), and `other` — a trigger or a manifest
Cicada cannot name (never a guess). The tail's commits are found in the run's window (`sleep_consolidated.window`, one
`git log` with the `Cicada-Author` trailer; a commit whose author is `user` is never one, whatever its subject; a finished
window is remembered); their page changes join the survey. A client shows `episodes` first (the conversations of THIS run
that fed it) and `steps` only when `episodes` is empty.

*The closed card* (`GET /sleep/history`, `GET /sleep/history/{commit}`): a sleep entry's `entitiesCreated` /
`entitiesUpdated` and its new `entitiesArchived` / `entitiesRemoved` / `entitiesFaded`, and `run.created` / `run.updated`
and `run.archived` / `run.removed` / `run.faded` are `sleep_consolidated.figures` — **the same survey the opened card
counts**, so the two never disagree (before, a plain cycle's number was the manifest's file lines and a run's Stage 2's
resolver tally). Concurrent (3 at a time), a number git cannot give leaves the entry's own.

*One page's change*: `GET /sleep/runs/{id}/pages/{entity_id}/change` and `GET /sleep/history/{commit}/pages/{entity_id}/change`
answer `SleepPageChange` (404 for a page no commit of the run touched, a person's own edit included; an id that is not a
filename stem is 404 before git). It is the run's own commits that touched the page, in the order the run met them, each compared with its own parent and
composed (`page_change.compose`): a fact the run changed and put back, or made and withdrew, is listed (the card never says
nothing changed for a page the list calls updated), and a commit by the person or another writer between two batches stays
out of it. A page the run created or removed is its first version against its last:
`page` (the opened card's row: `change`, `episodes`, `steps`, `commits`), `change` (`created` | `updated` | `archived` |
`removed` | `faded` | `bookkeeping`), `conversations` (the conversations named — the run's own first, then any a fact's
evidence names — each a `SleepConsolidatedConversation` plus `inRun`), `facts` (`added`, `withdrawn`, `changed`: each
`{claim, changes, conversation, inRun}` where `claim` is the one claim wire `transclusion_resolver.claim_to_model`, a
changed fact's `claim` is its NEW state and `changes` is `[{field, before, after, added, removed}]` over `text, subject,
predicate, object, valid_from, valid_to, expected_end, superseded_by, supersedes, status, target, context, source_trust,
observer, epistemic, confidence, sources` (`added`/`removed` conversation ids) and `details` (a field with no sentence);
`conversation` is the conversation its own evidence names — one that exists in the bank, one of this run's first;
`faded` the count of facts that only lost or regained confidence, never listed; `counts`; `truncated`), `prose`
(`blocks: [{op, markdown, heading, level, before, after, segments}]` — the page's own markdown split into headings,
paragraphs and top-level list items; `op` `context` (one unchanged block either side of a change), `added`, `removed` or
`edited` (`before`/`after` and `segments: [{op: equal|added|removed, text}]`, a link kept whole, concatenating `equal` and
`removed` gives the old paragraph and `equal` and `added` the new); `heading` the heading text a block sits under (inline
markdown), `level` > 0 only on a heading block; `counts`; `truncated`), `other` (`[{field, before, after, added,
removed}]`: `status`, `name`, `type`, `decay_class` before → after; `aliases`, `tags`, `sources` added/removed), `otherDetails`
(further changed keys with no sentence, counted never named), `empty` (nothing in substance) and `truncated`. A created or
removed page is its whole text and every fact (`other` is empty). **No bookkeeping key, no frontmatter, no raw diff, no
claim id outside the claim wire.** Bounded: `MAX_FACTS` (80) of each kind, `page_change.MAX_BLOCKS` (60) changed blocks,
`BLOCK_CHARS` (2,000) a block; `counts` stay whole and `truncated` says when something was cut. `/entities/{id}/history/…/diff`
is unchanged and no longer what the Sleep page opens.

*Fast, and remembered.* A commit never changes, so `commit_changes.classify_commit` keeps its answer — ids, enums and
statuses only, no text — as `$CICADA_HOME/sleep/<bank>/changes/<sha>.json` (outside every bank, never in git, rebuilt when
missing, damaged or stale (`VERSION`), never an error), with the commit's `(decay)` tie and, for a finished window or run
(older than its end + grace + 15 min), the window's steps (`window-…`) and the run's figures (`figures-…`). Measured on a
synthetic run of 2,000 touched pages / ~11,000 claim lines (one page with a 5,000-claim ledger; a 13 MB patch), 5 changed in
substance, 285 faded, three fresh processes each: the items body's first call **0.37–0.40 s before, 0.48–0.63 s after**
(once per commit: the patch is read, 2 pages are parsed, the answer remembered), its repeat **0.13–0.17 s before, 0.008 s
after**; `figures` warm 3 ms; one page's change 20 ms (0.25 s for the page whose ledger holds 5,000 claims). A cold run is
three to four git calls a commit (`test_sleep_page_change` pins the calls and that the bookkeeping pages are never parsed). The app's fixtures `sleep-run-items.json`,
`sleep-history-run.json` and `sleep-page-change.json` are these routes' wire (`test_sleep_v5_app_fixtures`).

**Unit tests reach no backend (2026-10-19).** Under XCTest `APIClient.shared` is `APIClient.pointingAtNothing()`: a
session whose transport (`NoBackendURLProtocol`) fails every request with `cannotConnectToHost` before a byte leaves the
process, an unresolvable base and a home that does not exist; and `APIClient.loadToken` reads a token only from a folder
under the temporary directory and ignores `CICADA_API_TOKEN` (`testMayReadToken`). A view model's defaults call `shared`,
so a test that forgets to inject a closure gets an offline answer, never the running backend or the person's token
(`APIClientIsolationTests`). The shipped app is unchanged: both checks key on `AppPasteboard.isRunningTests`.
The same goes for every other default that reads `CicadaRuntime.current` (#348 follow-up): under XCTest it is
`CicadaRuntime.underTests()`, the same code root with a home under the temporary directory
(`cicada-xctest-<pid>/home`, the shell's `CICADA_HOME` ignored), so `ServerConnection`'s files, the device token, the
updater's token file, log and Trash never resolve to the person's; and `SleepProbe.live` answers over
`NoBackendURLProtocol` (`RuntimeHomeIsolationTests`).

`GET /status` has no ETag (the app refetches it whenever the vector's `sleep` component moves). Its `sleep.writing`
(G177) is `sleep_cycle.is_writing()` — the predicate behind every "Sleep is running" 409 — and the SSE `sleep` event and
the `sleep` component carry it too, so the app's write controls follow a drain's write window, not `running`.
**A refused scheduled night is a `notice`, never an `error` (2026-11-26).** `GET /sleep/status` and `GET /status`
(`sleep.notice`) carry `notice: {kind, text, detail, retryAt, tries, maxTries, gaveUp} | null` beside `error`. `kind` is
`scheduled_run_refused` today (a client that does not know a kind shows its `text`); `text` is the one line the page
shows (at most about 90 characters, local times, "last night" only when true); `detail` is the full sentence (the line's
help and VoiceOver hint); `retryAt` is the next try as an aware local ISO time, `null` once every try was spent
(`gaveUp`). It is derived on read from `schedule.json`'s record (`sleep_catch_up.refusal`), absent while a run is live,
and absent whenever `error` is set (a real error wins). The refusal never writes the run's `error`. The app decodes it
leniently (an older backend sends none).
`GET /sleep/status`'s paused run and the compact SSE paused block also carry `engineKind` (`transient | needs_fix`,
null outside an engine pause); legacy engine records default to `needs_fix`. The paused `sleep` component hashes
the kind and diagnosis, and its existing `VersionVector.swift` mapping to `.status` ships with the wire change.
The compact kind participates in SSE equality so a different engine diagnosis category refetches the full record.
The `engine` component (2026-10-08) is `<connections.json mtime_ns>.<size>`, plus `:<engine>/<model>` while a run of the
bank reads (the pair it pinned at its start): `$CICADA_HOME/connections.json` is outside every bank, so a
`PUT /sleep/engine` that did not come from the app moved nothing. No `VersionVector` mapping — the app's
`SleepEngineRefresh` reloads `GET /sleep/engine` on it; that body's `runKeepsEngine` is true while such a run reads on
an engine other than the one its kind (manual or scheduled) resolves to now.

**The four roles of a Sleep (ruling 85, 2026-11-30; `engine_roles`).** Every model call is made
under a `stage`, and one table (`engine_roles.ROLE_BY_STAGE`) says which role that stage plays: `reader` (extraction,
the quick read, link, recording and meeting reads), `writer` (page rewrites, In short, a book's line, a source-grounded
rewrite), `judge` (name and value decisions, the fact fold, inbox tending, skills) or `researcher` (the web check, web
context). `ask` and `catchup` are the person's own questions and have no role. `GET /sleep/engine` carries `roles`:
one row per role with the engine `slot` it follows (`main` or `small`), the `model` it runs on, `chosen` (that model is
the role's own stored choice) and `choosable` (a `PUT` may give it one). **A choice (step b).** The Reader's model is
`model` and the Judge's is `disambiguationModel`, the two slots that existed before roles and mean what they meant. The
Writer and the Researcher take a model of their own: `PUT /sleep/engine` `{mode, roles: {writer: {model}, researcher:
{model}}}`; a role given as `null` (or with a `null` model) follows the Reader's model again, a role not named is
kept, and an omitted `roles` changes nothing. Stored as `roles` in the `sleep-engine` pref, for the mode that wrote it:
a change of mode, or of the key a `byok` model bills, drops every stored role unless the same `PUT` names roles. 422,
with nothing written: `reader` or `judge` in `roles` (the sentence names the field), an unknown role, a model id the
engine refuses, `auto` or `local` (no engine for a role to attach to; one model reads every step), and on a key a model
billed to another key than the main model's (same source only, for now). 409 under a `CICADA_LLM_MODE` pin, where a
stored role would be read by nothing; clearing is never refused. **Routing** is one place, the provider door
(`providers.resolve_llm_fn` asks `engine_roles.model_for(settings, stage)` for every engine family): a chosen Writer
writes `merge` and `rewrite`, a chosen Researcher runs `web_check` and `web_context` (over the Claude plan's lookup
tier); every other stage keeps the model its call site picks, so a step the code reads on the light model (In short, a
book's line) stays there and a second look by the main model is never moved. With nothing chosen every call is sent on
the model it was sent on before. A batch of old bulk saves runs on its one lighter model whatever a role chose
(`light_reads`); on a key a role's model needs a price before the run starts (`sleep_spend.guard_for`); a tool's
pre-flight checks it like the main model (`cli_engines.preflight`). The CLI: `cicada sleep engine --writer MODEL
--researcher MODEL` (`reader` goes back). `GET /sleep/runs/{id}` and `GET /sleep/history/{commit}` carry `usage.roles`: per role, `calls`, `failedCalls`,
tokens, `costUsd`, `equivCostUsd`, `basis` (`mixed` when a role's calls ran on two bills), its `models` (most calls
first) and `stages`; a role nothing called is absent, and a call with no role is in no row, so the rows can sum to less
than the run's total. `GET /sleep/runs/{id}` also carries `writer` (ruling 85a, `writer_tier.Live`): the run's pages
by how they were written, `light`, `main`, `redone` (tried light, written again by the main model) and `redoneWhy`
(`invalid`, `check`, `error`), or `null` when no page was written with the light tier on. The run detail's shape tag is
`writer-1`. A stage a call site names that the table does not know fails `test_engine_roles`.

**`GET/PUT /sleep/engine` and the person's own tools (G49/G50, 2026-10-28).** `mode` accepts `cursor`, `opencode` and
`grok` beside `auto|agent|codex|byok|local`; their model ids pass the CLI id charset, and an OpenCode model off a
subscription provider answers 422 with the sentence (rail 2). Each candidate gains optional, additive fields: `kind`
(`auto|plan|key|local`), `engine` (its `ENGINE_LABELS` id), `mark` (the bundled logo), `billingNote`, `modelNote` (a
saved model the tool no longer lists) and `signIn` (the command the person runs). The three tool cards follow the
ChatGPT plan's, so the order is Auto, Claude plan, ChatGPT plan, Cursor, OpenCode, Grok, OpenRouter, Ollama, API key; a
client that reads by id is unaffected. Their status is probed by `cli_engines.status` (30 s cache, never a call that
spends, 8 s per command, Cursor's two side by side); the GET serves the last known state while a refresh runs, so a hung
tool never holds the Sleep page. A scheduled preview of a chosen Grok is `none` (it reads only when you start one). Previews name `cursor-cli` / `opencode-cli` / `grok-cli` with `billing: plan`; the field is named
`billingNote`, never a cost or price, because prices ride only `usage`/`modelPrices` (ruling 12).

**A Claude key's card (G237, ruling 63; `anthropic_models`).** With a Claude model chosen, the `byok` card's `models` are the
saved choice (first, so a tap keeps it), then the small, standard and top tiers, then every other active model, read from the
key's own Models API answer (`catalogue.source: your key`) or a documented floor (`documented`); `modelNote` says when a saved id
moved forward. `POST /sleep/engine/models/refresh` with `byok` re-reads it when a Claude key is held (422 otherwise, as for any
other key). A key's save reads it in the background, and a run on the key once a day. `modelPrices[…].basis` names where a price
Cicada keeps was read (ruling 12); `providers[…].defaultModel` for Anthropic is the list's standard tier (Sonnet, owner 2026-11-23, as the plan's
`agent_model`); Sleep's judge on a Claude key stays the small tier (`anthropic_models.default_judge`).

**The model catalogue on every card (vision item 4, 2026-10-28; `model_catalogue`).** Each candidate gains an
optional `catalogue`: `{engine, source, asOf, drift, models: [{id, source, asOf, family, firstSeen, new, resolvesTo,
resolvedAt}]}` describing its `models` (unchanged, so an older app and the R-HS7 first-model tap read what they read).
A model's `source` is `harness` (the person's own tool listed it: `claude --help`, `agent models`, `opencode models`,
`grok models`, the ChatGPT plan's app-server `model/list`, Ollama's tags), `documented` (the Claude plan alias the
harness accepts but its help did not name), `default` (a key card's one default) or `saved` (the person's choice no
list names, never dropped — `stale_model_sentence` holds). **Harness-reported only: Cicada fetches no vendor page or
list** (whether it may is the owner's call). The Claude plan's list needs no code edit: `claude --help`'s `--model`
aliases (today `fable`, `opus`, `sonnet`), cached a day in `$CICADA_HOME/model_catalogue.json` (ids, days, times only;
outside every bank, disposable) and refreshed in a background thread — the GET never waits on it, no hook imports it —
beside the documented `sonnet`, `haiku`, `opus`, which keep the card's first model where it was. `resolvesTo` is what a
real run reported an alias served (`agent_engine.response_shim`, written only when it changes). `firstSeen` is null
for every model present the first time an engine is catalogued and the day for one that arrived later; `new` is a
first sight within 14 days. **Drift fails loudly:** a listing that answered with words and no id
(`cli_engines.listing_drifted`), a `model/list` result in a shape with no `model` key (`CodexSnapshot.models_drift`), or
a help text whose `--model` option or quoted aliases moved (`FormatDrift`) sets `drift` to a sentence and logs a
warning; OpenCode and Grok then read as not connected (they always pass an explicit model and cannot pick one blind),
Cursor keeps its own `auto`, the Claude plan keeps its last good list. One fixture per harness pins each parser
(`api/tests/fixtures/model_lists/`, `test_model_catalogue.py`). **Engine picker v2 (ruling 48 part 11):** each row also
carries `familyLabel` — the model line it belongs to (`Claude`, `GPT`, `Gemini`, `Grok`, a tool's own as `"<tool>'s
own"`, else its first word) — and the rows come grouped, families in the order the harness first lists them, newest
first inside each by the id's own version (`model_catalogue.ordered`; no harness lists release dates); the card's
`models` keep the harness's order (R-HS7). `POST /sleep/engine/models/refresh` `{id}` re-reads ONE card's list from
its harness now (`claude --help`, the tool's `models`, `model/list`) and answers what a GET would; 422 for a card with
no list. It is the person's Refresh only: the page never probes (ruling 46). Measured: `GET /sleep/engine` p95 17.6–18.1 →
18.4–19.3 ms in process on an owner-scale bank copy, no plan CLI on the path (30 reads, alternated runs; the cache
file is parsed once per stamp).

**A request runs in one bank, and a write only in the bank it was made in (`bank_binding`, G183(d)).** One
app-wide dependency (`bank_binding.require_same_bank`, beside `require_token` in `api/main.py`) does two things:
- *The pin.* The active bank is resolved ONCE when the request starts and pinned for the rest of it
  (`bank_registry.pin_request_bank`, a ContextVar). `Settings.memory_path`, `bank_registry.active_bank_name`,
  `capture_bank` and the intake's target resolution answer the pinned bank, and the ContextVar follows the request
  into `run_in_threadpool` / `asyncio.to_thread` and into tasks it starts — so a switch while a request awaits a lock,
  a thread or its commit leaves it finishing in its own bank (`test_bank_binding.py` replays a picture upload parked on
  the real picture lock across an activation: upload and commit land in the original bank, nothing in the other).
  Reads are pinned too. Not pinned: the routes that change the active bank (`/banks/{name}/activate`, `/banks/demo`,
  `/banks/leave-demo`), bank CRUD that names its bank (`POST /banks`, duplicate, rename, import,
  `DELETE /banks/{name}` — a rename moves the active bank's directory) and the SSE stream `/sync/events` (it follows
  switches while open). Work that outlives its request is classified: a person-started Sleep run (a
  BackgroundTask of `/sleep/trigger`, `/sleep/parked/retry`) KEEPS the pin — it finishes in the bank it started in,
  and a switch is refused while it reads — and so do background work that is handed an explicit `memory_path` (the
  intake job, the bookmark enrichment, the paper resolver, the search-index / reading warmers; a `threading.Thread`
  starts with an empty context anyway). Unattended work CLEARS it: every scheduler job (`_run_if_idle`,
  `_run_after_intake_if_settled`, auto-continue's `_fire`) calls `bank_registry.unpin()` first, and `register_job` /
  the auto-continue arming call `add_job` through `bank_registry.run_unpinned`, so APScheduler's wakeup and timer
  callbacks never capture a request's pin — a schedule saved in A fires in the bank active when it fires. The remote
  listener's serving task starts in `bank_registry.unpinned_context()` (each request it serves gets a fresh context).
- *The check.* The app names the bank an operation STARTED in, percent-encoded UTF-8, on every POST/PUT/PATCH/DELETE
  (`X-Cicada-Bank`). A mutating request whose named bank is not the pinned one is answered
  `409 {"code": "bank_mismatch", "detail": "Memory switched before this was saved — nothing was written."}` before
  its handler runs. FastAPI parses the body before app dependencies (malformed JSON is a 422 whatever the header says,
  and a multipart upload is read first), so the refusal comes after body parsing but before schema validation and
  before anything is read or written. The name is compared exactly as decoded — never stripped or normalised, since
  two banks may differ only by a Unicode space; a header that is not UTF-8 matches no bank. A request without the
  header (the hooks, the MCP server, curl, an older app) is never checked. Not checked: bank CRUD (above), an intake
  import with an explicit `?bank=` (it names its target; without it the import writes into the active bank and is
  checked), the read-only `POST /intake/sniff`, and an engine connection's login, logout, key and preferences
  (machine-global, in `~/.cicada`). Reads are never checked. `bank_binding.EXEMPT` lists every exemption by route
  template, and a test keeps each pointing at a real route.

**The `cicada` command is a client too (G180 parity).** Its app commands (`api/cli_app.py`; `mcp.md`) call the
routes above as the app does: the bearer token from `CICADA_API_TOKEN` or `~/.cicada/api_token`, and `X-Cicada-Bank`
naming the bank the command pinned on every mutating request except bank CRUD, so the `bank_mismatch` check binds a
shell exactly as it binds the app. It reads the `code` of a 409 (`sleep_writing`, `bank_mismatch`) and never a
sentence. A route a browser front end would need is one the CLI can call: new features land behind a route, and the
app is one client of it.

**A Sleep-window refusal has a stable code.** Every route guarded by `sleep_cycle.is_writing()` raises
`sleep_refusal.SleepWriting` (an `HTTPException`, so a direct caller still reads `.detail`); the handler in `api/main.py`
answers `409 {"code": "sleep_writing", "detail": "<the route's sentence>"}`. Clients key off the code — never off
"sleep" in the body, since other 409s name pages (`claims block on <id>`) — and `detail` stays a string for older
clients. `test_sleep_refusal_code.py` scans `api/routers/` so a new guard cannot raise a plain 409.

`GET /videos/state` and `GET /videos/summary` (G162) ETag over `entities`+`episodes`+`sources`+`videoQueue` with
`extra` = `<name>|video-1` (`video_state.VIDEO_SHAPE`, which also rides both provenance ETags) and are **not** Store
domains (the app's `VideoStateCache` revalidates on `VideoRefresh`, no `VersionVector` mapping). The `videoQueue`
component is `<queue file mtime>:<how many leases, failed rows and finished batches have come due>`: a lease lapsing
writes nothing, yet changes the body, so the count is what moves the tag; both reads carry `nextChangeAt` so the app
schedules one revalidation there. The queue's writes (`PUT|DELETE /videos/queue/{key}`, `POST …/retry`,
`POST /videos/run/handoff`) touch no bank file (an item with a mention ask carries `origin: "mention"`, ruling 78 (e), `mcp.md`): no commit, no 409 while Sleep runs, and none sits under `/capture/` or
`/sources/`, so queueing works in a demo bank (the demo's queue is a picture of the flow: `cicada_video_claim` and
`cicada_record_watch` refuse it). `GET /videos/run/prompt?count=&method=` is the pure preview.

**Skills (the Skills page, owner 2026-10-15; `routers/skills.py`).** The backend owns the logic; the app, the CLI's
person rows and the MCP tools share one set of bodies — `skill_folders` (the agents' folders, read-only), `skill_inventory`
(what the page shows), `skill_sources` (parsing and GitHub), `skill_tools` (uv, a tool's `skill` and `doctor`),
`skill_actions` (what a click does) and **`skill_store`, the one writer**. **The person's agents are one list,
`agent_wiring.AGENTS`** (Claude Code, Codex, Cursor, OpenCode, Hermes, OpenClaw, Gemini CLI — each with the skills
folder its docs name and the folders it also reads; an agent with none is left out of every skill list): the skills
table, the MCP schema's agent enum and the app (through `GET /skills`) all derive from it, and an agent whose home
folder is missing is hidden (`test_the_agent_list_is_one_place`). The rest: (`test_only_skill_store_writes_into_an_agents_
skill_folder`). Nothing is written into a bank: agent folders, and `$CICADA_HOME/skills/{library,drafts,removed}` plus
`requests.json`, `updates.json`, `onboarding.json`, `kinds.json`; write admission classes every route `OUTSIDE`.
- `GET /skills` — installed rows (source, version, `status` — `update|refresh|current|local|unchecked` —, update with
  `from` and its `changes`, agents, tool, permissions, details with an instructions `excerpt`),
  `suggested` (catalog, with `method` `tool|copy|manual|own`), `drafts`, `noticed` (the bank's held and page skills,
  G112), `requests`, `checkedAt`, `uv`, `jobs`. No ETag: not a Store domain. **Additive since G201 slice (a)** (TODO
  ruling 35, 2026-10-22): every installed, draft, noticed and plugin skill carries `kind` (`about-you|generic|unknown`),
  `kindBy` (`person|cicada`) and `kindKey`; `plugins` lists Claude Code's installed plugins (`id` `name@marketplace`,
  `name`, `marketplace`, `version`, `scope`, `enabled` true/false/null, `installedAt`, `updatedAt`, `harness`,
  `canToggle: false`, `note`, and `skills` — `name`, one-line `description`, `userOnly` for
  `disable-model-invocation`); `weight` is `{agents: [{id, label, skills, fromPlugins, userOnly,
  descriptionTokens}], basis, estimate: true}`. Field order is not a contract. **Additive 2026-12-01 (owner, managing
  skills):** each installed row carries `usage` `{lastUsedAt, inUse}` and the rows come **ordered by use** — in use
  (loaded within 30 days) most-loaded first, then the rest by last use, never-used last; `archived` lists archived
  skills `[{id, name, description, archivedAt, folders}]`. A saved `available` the installed tool already meets reads
  `current` (`_settled`), and Update of a tool skill clears its saved result.
- **Use (`skill_usage`), read-only.** The one record any agent keeps is Claude Code's: `~/.claude.json`'s `skillUsage`
  (`usageCount`, `lastUsedAt` per skill; a `plugin:name` load counts for `name`). Only that key is read (never a
  transcript, never another key), cached by mtime, never stored or served as a number. No other agent keeps one, so a
  skill only they have reads "not used lately".
- **Skills are pages (owner 2026-12-14, ruling 114).** Each installed and archived row carries `pageId`, the id of its
  `type: skill` page (`skill_page_ids.page_id_for`: the hyphenated name, or `<name>-skill` when a page of another kind already
  holds that id). `POST /skills/pages` → `{state, created, adopted, foreign}` writes the pages that are missing, one
  `Cicada-Author: user` commit (`skill_pages.sync`; HELD under write admission, `busy` while Sleep writes, `demo` writes
  nothing); with every page there it locks and writes nothing. Plugins' skills get no page. Only the routers that serve the
  person's own action import `skill_pages` (`agent_methods.py`, `skills.py`); no Sleep step does.
- `GET /skills/{name}/text` — `{name, markdown}`: the whole SKILL.md after its frontmatter, for the detail.
- `POST /skills/{name}/archive` — every copy of the skill (links stay links) and its library copy move to
  `$CICADA_HOME/skills-archive/<day>/<name>-<id>/` with a `manifest.json`; it stops loading in every agent.
  `POST /skills/archived/restore {id}` puts each copy back where it was; a place something else now holds is left
  alone and that copy stays archived (`skipped`). Nothing is deleted.
- **Linked skills.** A skill an agent has as a symlink (a repo the person develops it in) is given to another agent as
  a link to the same folder, and a link turned off is unlinked with its target remembered (`skills/links.json`), so the
  skill can be linked again.
- **Plugins (`skill_plugins`), read-only.** From Claude Code's own files under the agent home:
  `.claude/plugins/installed_plugins.json` (v2 `{version, plugins: {id: [entries]}}`, and the older flat shapes), the
  user `settings.json`'s `enabledPlugins`, each plugin's `.claude-plugin/plugin.json`, and its skills' SKILL.md
  frontmatter (`skills/` plus the manifest's own `./` paths). The user-scope entry wins; a project-scoped install's
  switch lives in that project's settings, which the backend never opens, so its `enabled` is null and its `note` says
  so. An `installPath` outside `.claude/plugins` and a manifest path that escapes the plugin are never followed; a
  missing or corrupt file is an empty answer, never an error. Shown only when Claude Code is on this Mac. Cicada never
  installs, removes or toggles a plugin.
- **Kinds (`skill_kind`), no model call.** Third-party text (a plugin, GitHub, `npx skills`, the catalog, a tool) and
  Cicada's own bundles are `generic`; a candidate (a held or page skill Sleep noticed, an agent's draft, a published
  draft) is `about-you` when its evidence pages (`related`, a held line's `evidence_ids`) or its text's `[[links]]`
  name a `person` or `project` page or the owner's page, else `unknown`; a local skill folder of unknown origin is
  `unknown`. `PUT /skills/kinds {key, kind}` (`kind` null clears) stores the person's choice in
  `$CICADA_HOME/skills/kinds.json` through `skill_store.set_kind`, the one writer; it wins over the rule.
- **Weight.** Per agent on this Mac: the skills it loads (its own folder and the folders it also reads; for Claude
  Code also every switched-on plugin's skills) and `descriptionTokens`, an estimate — the characters of each loaded
  skill's name and description divided by 4 (a `userOnly` skill loads no description). No cap is enforced (ruling 35
  §6's ask past 12 is slice (d)).
- `GET`/`PUT /settings/outbound` (2026-12-22, `services/outbound.py`): `{switches: [{id, on, fixed, offWith}]}`, what
  Cicada asks public services for on its own and the usage ledger, each as its gate reads it now. `PUT {switches: {id:
  bool}}` patches one or several in one write (400 for an unknown id). `fixed`: a variable holds it off. Refused to a
  phone. Stable: the ids, `on`, `fixed`.
- `POST /skills/check {auto}` — fetches upstream: a repo-folder skill's newest commits that touched its folder
  (against the commit recorded at install) or a tool's/tag's newer releases, each with its `changes` (≤ 20, titles and
  cut notes) and a compare or release link. `auto` (the page opening) only past an hour, and never while the person's
  *Skill updates* switch is off (`skipped: true`); a click past a minute.
- `POST /skills/preview {source, choose?}` → `{planId, name, description, skillMd, files, scripts, repo}` or
  `{choices}`; `POST /skills/install {planId | suggestion, agents, requestId?}` installs exactly the preview's files at
  its commit (a plan lives 30 min in memory), or a catalog suggestion at its reviewed pin (a tool: a job). A copied
  suggestion installs only when what arrived matches the review — its SKILL.md hash and every file in `pin.files`
  (`skill_actions.check_reviewed`, 2026-10-29); otherwise nothing is written and the reason says so.
- `POST /skills/{name}/update` and `/skills/update-all` (jobs), `PUT /skills/{name}/agents/{agent} {on}`,
  `POST /skills/{name}/refresh`, `DELETE /skills/{name}`, `POST /skills/drafts/{name}/publish {agents}`,
  `DELETE /skills/drafts/{name}`, `POST /skills/requests/{id}/dismiss`, `GET /skills/jobs/{id}`.
- `GET /skills/onboarding` (the four suggestions — the two harnesses ticked, the video skill and hoff not — their
  defaults, uv, the earlier answer; the app's onboarding no longer shows this step, `app.md`) and `POST /skills/onboarding
  {install, agents}` — the answer is recorded (an empty list is "No thanks"), and the rest installs as a job.
- **Fetches** go through `net_guard` (a hook on every hop), 4 s, ≤ 512 KB per response, no cookies, no token, ≤ 64
  files / 5 MB per skill; only on the person's click or the open page, never in Sleep, never an agent's call. A refusal
  is 400 (a source or GitHub problem) or 409 (a write the store refuses), each with a sentence.
- **Never lost, never for an absent agent:** Remove moves the library copy (made first from an agent's copy when
  there is none) to `removed/`, so a skill's only text — a published draft's — is always restorable; a write for an
  agent whose home folder is missing is refused before anything is written (it would create the folder and make the
  agent look installed). A saved onboarding answer is where a later run starts: declined ids come back `default:
  false, declined: true`.
- **Commands** (uv, `<tool> skill`, `<tool> doctor`) are argvs through `connections.base.run_cli` (scrubbed env,
  `CICADA_CAPTURE=off`), bounded; a uv install is pinned to a commit (`git+https://github.com/<repo>@<sha>`).
  `doctor` reports permissions for the app that started the tool — here Cicada — so the page labels them "Checked for
  Cicada" and says an agent in another app may have different ones (owner 2026-10-15).

**Endpoint traps worth knowing before you touch them:**

- `GET /entities/{id}/claims` answers every belief on the page (an owner-sized page's are ~6 MB of JSON, ~90 ms to
  decode in a debug app); `?predicate=` (repeatable) keeps only those predicates. The entity card reads the whole list
  only when a section or tab asks, and a person's Works at / Role cells with `?predicate=` when it opens. Not a Store
  domain, no ETag; read in memory per card.

- `GET /entities/{id}` and `/entities/{id}/context` serve `markdownContent` **without the claims fence** (F4: the
  claims are `/claims`; an owner-sized page shipped its 2.5 MB fence twice per card open). `/provenance`'s
  `pageBodyHash` and section `bodyRanges` describe that same served text (`claims.served_prose` maps the offsets; a
  ```` ```claims ```` example inside another code fence is literal code and stays, as the section scanner reads it; an
  item whose range would cross a removed block gets no ranges rather than shortened ones).
  `rawMarkdown` is the whole file up to `RAW_INLINE_MAX_BYTES` (256 KiB); above it (and only when the file has a
  closed fence) it is the file verbatim *up to its first claims fence* with `rawOmitted: true` — every frontmatter
  reader keeps its input — and the Source view and Copy read `GET /entities/{id}/raw` for the whole file. The fence is
  also withheld when it alone is over 16 KiB, and a page whose older claims live in its ledger sends its frontmatter
  alone (its prose is `markdownContent`; owner page 2026-10-14: 490 KB → ~275 KB on a synthetic page of the measured
  shape). The card's decay pace reads only the page's own conversations' `source:` lines (`episode_time.untimed_among`,
  one awk pass), never a YAML parse of every episode — that scan was 4.4 s of a 4.4 s cold first open there. What the
  pass read is kept per episode file at its stamp (2026-12-04; it was kept per state of the folder, which every captured
  turn moves, so a big page re-read all its conversations on each open while one ran: the card after a turn 0.7 → 0.35 s
  on a 5 MB synthetic owner page). A client
  never treats that head as the file, and never substitutes a reconstruction when `/raw` fails (`RawFile`).
  Neither is a Store domain: no ETag, no `VersionVector` mapping.
- `GET /entities/{id}/facts/older?offset=&limit=` (G290): the facts a very long page keeps beside it, newest first, 200 at a
  time (`{id, total, facts}`). The card's `olderFacts` counts them; the app and the web page read them when the person opens the row.
  `GET /capture/pages/{page}` leaves them out, and with `?whole=1` ends with them.
- `GET /entities/{id}/history/{commit}/diff` — a file's FIRST commit has no parent, so `git show`
  diffs it against the empty tree and it comes back all-adds; a MERGE commit needs `--first-parent`,
  else git emits a combined (`--cc`) `@@@` diff the parser can't read and the endpoint silently
  returns nothing. `truncated` is the UNION of three caps; `linesTruncated` specifically means "the
  ordered list was cut" and is what a client renders its banner on. `?since=<commit>` (Past reads, 2026-11-23) widens
  it to one span — `since`'s first parent (the empty tree for a root) to `{commit}`, through `git diff` — so a page a run
  changed in several batches reads as one change; `since` is hash-checked like `{commit}`.
- `GET /conversations/recent` is **CAPPED** (limit ≤ 200) and is never a membership test; filters
  (`harness`, `origin`, and `q`, a title filter) apply BEFORE the cap; `harness` names an overview row, the partition
  its count uses, never the episode's field (ROR-109). Use `GET /conversations/{id}` to
  resolve one id against the whole bank.
- `GET /search` runs in the threadpool. `mode=prefix` (the per-keystroke pass) is FTS only and never
  loads the embedding model; `mode=hybrid` (the default) fuses FTS with the stored vectors and reports
  `mode: lexical` when no vector index answered. `totals` are exact **lexical** counts — semantic
  neighbours are ranked, never counted. **A described thing (G259):** a hybrid query of four words or more is also matched by any of its content words
  (`search_service.described_terms`: function words and the hint words `post`, `saved`, a site's name … out), so a
  sentence finds what it describes; a site the query names lifts that site's saves (`PLATFORM_LIFT`), never filters;
  a query that asks for a saved thing (`asks_for_saved`) carries the additive `top: {kind: media, id}`, its best saved
  match (absent otherwise). A media hit's snippet is the post's words or the person's reason, never the generated
  "Saved …" line, and a save episode's never its filing lines. An `indexState` other than `ready`/`stale` means entities and
  media only, from the frontmatter cache. **Pictures** (vision item 3, 2026-10-28) are a kind of their own,
  asked for by name (`kinds=image`, or `images` / `pictures`) and never in the default or in "every kind" (`search_service.OPT_IN_KINDS`, outside `KINDS`, so `cicada find` with no `--kind` is unchanged): hybrid only (prefix returns
  none and never reaches the picture index), ranked by their lift over the query's mean across every picture and
  never counted (no `totals` entry); each hit is `kind: image`, `type: image`, with the additive `thumbnail` (the API
  path that serves it) and `imageSource` (`look | capture | preview | still | frame`), `subjectId` its page and
  `episodeId` a watched day; a `frame` adds `fileId` and `atSeconds`. **Recordings** (meaning index 2) are the opt-in
  `kinds=file` (or `files`, `recordings`, `audio`, `video`): `kind: file`, `type` audio or video, `snippet` the
  recording's words with `subtitle` "the recording's words, at m:ss", additive `fileId`, `atSeconds`, `endSeconds`.
  No ETag: it is never a Store domain.
- **`/files`** (meaning index 2, `routers/files.py`): `POST /files/media` (an added recording's description and its
  transcribed segments; the same sha256 again replaces its words; 422 for anything out of shape, nothing written; 409
  in a demo bank), `POST /files/{id}/frames` (≤ 64 base64 JPEGs a call, ≤ 640 × 400 and ≤ 200 KB each, ≤ 1,200 a file),
  `GET /files` (descriptions with the file's `page`, never the words or the sha256), `GET /files/{id}/transcript` (ROR-117: the scrubbed segments with their times, the recording's words, for its page; the app's token only, no remote door), `GET /files/{id}/frames/{ms}` (only a frame the file's own
  list names), `DELETE /files/{id}`. No route embeds: each starts the background refresher (30 s later; a delete at
  once). The app posts derivatives only — never a path or a file's bytes. Its query string (and
  `/conversations/recent`'s) is stripped from uvicorn's access log; a new query-bearing GET joins
  `_QUERY_PATHS` in `api/main.py`. An OAuth callback's query (`/sources/connectors/<id>/callback`,
  `/connections/<id>/callback/<nonce>`) is stripped too: its `code` is a credential (2026-10-16).
- `POST /conversations/{id}/resume` returns a validated descriptor — **transcripts are never read,
  `isfile()` only**.
- `POST /banks/demo` re-opens a demo bank that exists (200, never re-populated); a real bank that happens to be called
  `demo` still answers **409**. `POST /banks/leave-demo` activates the real bank left most recently (else `default`, else
  a new `my-memory`) and changes nothing outside the demo.
- `POST /maintenance/enrich-links` returns `409` both while a Sleep cycle runs and while another
  call is still running (a process-local lock — two overlapping clicks would stage each other's
  half-written pages under their own trailers).
- **Inside Sleep's write window (G177, `sleep_cycle.is_writing()`) these answer `409` with a sentence in `detail`, and
  go through between a drain's batches:** `PUT /entities/{id}/decay`, `PATCH /entities/{id}/repos` (which commits only
  its page, never `git add -A`), every `POST /inbox/{id}/resolve` action — a defer too — and the deprecated
  `/nudges/{id}/resolve` and `/clarifications/{id}` that route through it, and `POST /maintenance/dedup-sweep` (a dry
  run too; G183), `PUT /settings/owner`, `POST /entities/{id}/restore-correction` (G104 slice 3) and every project, backlog, entity source and picture write. Each asks while
  holding the bank's write admission and keeps it through its commit, on the writer loop (a cancelled
  request, or its loop's teardown, does not release it early); Sleep sets its flag and then waits out every holder before it reads a page, and
  pauses rather than read past one it waited 60 s for (`storage.md`, "Write admission"). The sweep asks per merge,
  before the page lock; an inbox conflict answer's prose is synthesized before admission and used only if its
  inputs (item, pick, page, sentence) did not change. The decay and repo rewrites run write → scoped commit as one page-lock section in a worker thread, an edit
  already on the page committed apart first. The sweep answers `stoppedForSleep`, `skippedDirty`, `skippedUnsafe`,
  `failed` and `recoveryFailed` beside its merges.
  `POST /entities/{id}/read` (a ledger row) and `POST /entities/{id}/repos/observed` (a cache outside the bank) write no
  page and are never gated. MCP's `cicada_resolve_inbox` relays a 409's sentence to the agent.
- `GET /sync/version` is the cheap change-detector (<10 ms); `GET /sync/events` is the SSE stream.
  Its idle cost is shared (audit 2026-10-02 A10): `sync_ticker.current` computes the version vector and the Sleep debt
  at most once per 0.9 s per bank, and concurrent streams await that one computation. Its filesystem half runs in
  worker threads under `bank_index.shared_scans()`, which lists each directory once per tick, and `sleep_debt.compute`
  scans in a thread for `/sleep/status` too. `/sync/version` and `/sleep/status` never read the shared tick. Measured
  on generated banks (1,900 entities):
  - 10,000 episodes: 42 → 24 ms per tick for one stream, and 169 → 25 ms for four.
  - 2,000 episodes: 12 → 6 ms for one stream, and 50 → 6 ms for four.
- **A folder's headers carry a generation (2026-10-29).** `bank_index` takes a new number whenever a folder's cached
  headers change (a parse stored, a file dropped, an invalidation); `files()` sorts once per generation, and the same
  listing object again (a `shared_scans` memo, the SSE walk's seed) at the same generation is not compared a second time
  (1.7 ms → ~0 at 8.9k episodes). `bank_index.derived(memory_path, subdir, name, build)` keeps a per-folder index until
  the generation moves — `channel_items`' episodes by origin is the first (`app.md`, the items route's speed line).
- **The start-up heap is frozen out of the cyclic collector (2026-10-29, owner's call).** After the lifespan's
  start-up, the backend runs `gc.collect()` then `gc.freeze()` once (`gc_tuning`), and the stdio MCP server does
  the same before its loop: a full collection never walks the app's own ~450k start-up objects again. Once per
  process only — a later freeze would pin every cache entry replaced afterwards. Owner's bank copy, 2,400 real
  requests: RSS 465–472 MB frozen against 656–660 MB not, flat across the run. `CICADA_GC_FREEZE=off` turns it off
  (the test suite does).
- **A request may answer from the tick's walk (2026-10-29, the coordinator's call on item (e)).** `GET /inbox`,
  `/origins`, `/status`, the card and every `etag_for` outside a request's own block list the bank through
  `sync_ticker.request_scans`: the last tick's listings when `reusable_listings` opens — the same running watcher has
  reported nothing since before that walk, this process has written nothing since (`local_writes`: every write and
  delete through `markdown_parser`, and every request that is not a read, counted as it arrives and as it ends), no
  Sleep run is under way, and the walk is under `FALLBACK_S` old — else one fresh listing per folder. A local write
  also makes the next tick walk at once, so the gate reopens within a second. Another process's write reaches the
  watcher within its debounce (~0.4 s); until then a request sees what the stream sees. Owner's bank copy, load ≈ 20:
  `GET /inbox` 304 p95 68 → 1.1 ms, 200 p95 65 → 5.2 ms with the gate open.
- **Reads that arrive together share one run (2026-12-04, `fresh_flight`).** On 2026-12-04 the live backend (10,000
  pages, 11,000 conversations, ten agents' hooks, the app and a second device) answered `GET /projects` in 28 s, then
  153 s: every caller walked the bank itself and several rebuilt the inbox and `_state.md` side by side, so twenty
  worker threads fought over one interpreter. The rule now: **a caller is answered by a run that started no earlier
  than it arrived** (as exact as running alone; its own earlier write is in it; the order is a counter, never a clock,
  because Windows' monotonic clock steps every 15.6 ms); one run per key at a time, at most one
  queued. It covers a folder's walk (`bank_index._scan_shared`; a walk that finds the same files hands back the same
  listing object, so its fingerprint and the parse cache answer by identity), the inbox build (`load_inbox`) and the
  state refresh (`state_dictionary.refresh`, where only the caller that ran it commits). Never a result older than
  the call: an allowance of a few seconds for `GET /state` served a new ETag over an old body and was taken out.
  `search_index.ensure_fresh` walks for at most one caller at a time (another gets `stale`, the index as it is) and not
  at all while the bank watcher, this process's writes and the index's generation all stand where its last walk found
  the index current. Owner-scale synthetic bank under capture churn, twenty concurrent readers: see the PR for numbers.
  `test_read_stampede.py` fails when concurrent reads walk once per caller again.
- **A folder is listed in bulk (2026-12-11, `folder_list`).** CPython gives the interpreter lock up around every `readdir`
  and `stat`, and beside a thread that is computing it comes back only after the switch interval (1 ms here): one walk of
  16,280 conversations took 58 ms alone and 22.8 s beside one busy thread, so lookups that arrived together, and everything
  while Sleep computed, waited on folder walks. `bank_index` and the capture's session lookup now ask `folder_list.listed`:
  `getattrlistbulk` on macOS, `getdents64` plus a `statx` that keeps the lock on Linux. Names, nanosecond times, sizes and
  order are the walk's. A system or a volume without the call, an error, or an answer that does not add up walks the folder
  from the start: a bulk listing is whole or not used. A file removed during a walk no longer ends it (the rest of the
  folder used to go missing from that listing). A new reader of `entities/` or `episodes/` uses `bank_index.listing` or
  `folder_list.listed`, never its own `os.scandir`.
- **The word index's rows are read in one step (2026-12-11, `search_index.rows_at_once`, `rowids_at_once`).** `sqlite3`
  gives the interpreter lock up around every row it steps to, so a loop over one row per conversation waited as a folder
  walk did: 16,280 rows took 18 ms alone and 8.6 s beside one busy thread, and 28 ms once SQLite gathers them into one
  value. A read whose row count grows with the bank, or with a word's, uses these (`test_index_rows_at_once.py` counts
  the rows Python steps over); one bounded by what a reply shows may loop.
- **The tick walks the bank on a file-change event or every 10 s (2026-10-16, owner decision 2).** `bank_watch` keeps
  one watcher per bank — `watchfiles` (already installed by `uvicorn[standard]`): FSEvents on macOS, inotify on Linux —
  over the bank and its machine-local Sleep folder, counting reported changes except git's own (`.git/`) and the index
  databases at the bank's root. `sync_ticker` walks the bank only when that count moved since its last walk (read
  before the walk, so a change during it walks again) or the walk is `bank_watch.FALLBACK_S` (10 s) old — the net for
  an event the OS dropped. Between, a tick answers from the last walk's listings (`bank_index.shared_scans(seed=…)`,
  and the `backlog`/`captures` stamps walked outside `bank_index`) and reads everything else as before: git HEAD, the
  files outside the bank, every TTL expiry, the Sleep state and the clock. An editor's in-place write is an event like
  any other. No notifier, a failed one (retried once a minute), a bank directory replaced, or
  `CICADA_SYNC_WATCH=off`: every tick walks. A watcher nobody asked about for 60 s stops; shutdown stops them all.
  Owner-scale synthetic bank, 8,791 files (`benchmarks.scale.idle_tick`): 33.2 → 6.3 ms of CPU a second, an idle
  tick 31 → 3.3 ms; an outside in-place edit reaches the stream in ~640 ms either way. FSEvents also reports writes
  made just *before* a watcher started, late (0.4–1.9 s measured on a loaded machine), and under contention any report
  can take seconds (up to ~2.9 s with five watchers, ~10 s with five suites at once; 2026-10-18): harmless here (an
  extra walk, or the fallback walk), but `test_sync_watch.py` failed 1–2 of 12 on every run on a loaded machine.
  2026-12-09: with fseventsd backlogged (21 GB, 140% CPU) a new stream reported nothing for 20 s and more, not even
  to a bare native FSEvents client, and what it did report came out of order across directories, so a test waiting
  on the OS cannot be made reliable. Its tests now play the OS with a fake notifier and wait on the watcher's own
  batch count (`BankWatch.wait_batches`), never a sleep; one test watches the real OS end to end, strict on Linux,
  and on macOS a skip naming the backlog when no write is reported in 30 s; the fallback test drives the ticker's
  clock. The notifier is made in `BankWatch.__init__`, not on its thread: a start slower than the old 5 s wait left a
  watcher marked failed whose thread then opened a stream nothing would stop.
- **Compressed only for another machine (2026-10-16, owner decision 3).** `response_compression.RemoteGZipMiddleware`
  gzips (level 1) a response for a client that asked for it and is on another machine: a non-loopback peer, a request
  a proxy forwarded (`X-Forwarded-For`, `Forwarded`, `X-Real-IP`, `Tailscale-User-Login` — `tailscale serve` in front
  of `127.0.0.1`), or one signed with a per-device token (ruling 28; covers an SSH tunnel, which arrives from loopback).
  Loopback is answered byte for byte as before. ETags are computed by the routes before compression and a 304 has no
  body, so conditional requests are unchanged; the SSE stream, bodies under 1 KB and already-compressed types (images,
  video, audio, PDF, archives) pass through. Owner-scale synthetic bank: `/graph` 10.5 MB → 0.92 MB on the wire
  (~25 ms more server time), `/inbox` 498 → 59 KB, `/sources` 742 → 103 KB.
- **A version stamp is a fingerprint, never "the newest mtime"** (audit 2026-10-05 P2-9). With one file dated in the
  future, an edit to any other file left the max where it was: `/sync/version` stood still, every ETag built on it
  answered 304 and the graph cache served the old page. The `entities`, `hubs`, `inbox`, `episodes` and `sources`
  components, the `backlog` stamp and the graph cache key hash every file's name, size and nanosecond mtime
  (`bank_index.dir_fingerprint`, over the same shared scan; ~2.6 ms of hashing for 10,000 files). The component
  names are unchanged, so the app's `VersionVector` mapping is too — a value is opaque to the client, and each ETag
  moves once when the new stamps first appear.
- `GET /projects[/{id}/timeline]` serve absolute days (`tzName` is the machine zone they are bucketed
  in) and never a relative word; the client derives 'yesterday', 'overdue' and 'quiet' through
  `project_state.timeline_state` (its Swift twin shares `api/tests/fixtures/timeline_state.json`). A
  404 means no page or not a `project`.
- `POST /intake/import` answers **202** with `{job}` when more than 10 episodes would be written; poll
  `GET /intake/jobs/{id}` (process-local — gone after a restart or an hour; the episodes are not). One
  stage runs at a time per process.
- `POST /conversations/upload` is a deprecated shim over the one intake — new callers use
  `POST /intake/import`; its `turns` sidecar is a list, as on Stop-hook episodes since G141 PJ-4 —
  only a Stop-hook episode written before PJ-4 holds an **integer count**, so a reader checks the type.
- `GET /memory/decay-suggestions` / `PUT /memory/decay-tuning` (G147) are not Store domains and carry
  no ETag; both answer one shape (`bank`, `windowDays`, `tuning`, `suggestions` — types and counts,
  never a page id). The PUT merges `{type: multiplier | null}` within [0.25, 3.0], answers **409**
  while Sleep runs, and commits `_decay_tuning.yaml` alone as `Cicada-Author: user`.

---

**Claim-read clocks (G118/G93, 2026-10-07).** Entity provenance and episode
citations include `validity2` and the shared current machine-local day in their ETag
recipes. Closure semantics invalidate an older cached response; a stated end
or future start changes currentness at midnight even if no page was edited.
These are on-demand reads with in-memory caches, not Store domains, and add
no VersionVector component or wire field. Search's Swift decoder now consumes
its already-existing event day/state fields so a closed event stays dated.

**`POST /sensitive/remove` (G235):** Remove on exactly what `scripts/sensitive_removal.py` listed: `{rows, plan}`, both
required, `plan` the dry run's stamp over each row's id, kinds with counts and unsure count. 409 when a row is gone, the
stamp differs, the older version cannot be committed, or Sleep holds the pages; 403 for `via: agent`. Answers counts only:
`{removed, failed, files, committed, left, still_found, stayed}` (`still_found`: files, conversations included, still holding
what it was to take out: a distinctive value anywhere, any other on a line that speaks of a secret, tied or not; `stayed`: tokens left in other files on purpose, unsure or
common in the bank). A row in the card's own resolve that could not be done answers 409 and stays.
**`POST /agent-label-pages/archive` (G264):** the one-time sweep `scripts/agent_label_pages.py --apply` calls: `{plan, keep?}`,
`plan` the dry run's stamp over the ids it would archive, `keep` page ids to spare. Archives the pages Sleep made from an
agent's own label (`agent_label_sweep`) in one admitted transaction and one Cicada commit; 409 while Sleep holds the pages
or when the plan moved since the dry run. Answers counts only: `{archived, kept}`.
**The older saves not read yet (ruling 62, 2026-11-04; the meaning of `kept` changed by ruling 80, 2026-11-24).** `GET /sleep/queue`
and each row of `GET /sources/overview` carry `kept` and **`keptPerNight`** (additive; the fields keep their names for every
other client): `kept` is the number of saves in the older pile (`history_index.save_state == "pile"`, a post of a saved list
too, never a record another service keeps) — Sleep reads about `keptPerNight` of them a night, newest first, and one first when
the person talks about it (`saved_words.pile_line`; `keptPerNight` is `history_index.SAVES_PER_DAY`, the one constant). It
used to count saves "kept for lookup" and read by no model. A save waiting for tonight is an ordinary row of the queue and of
`GET /sleep/episodes?processed=false`, not counted in `kept`. `GET /sleep/kept` lists exactly those (same predicate). A row of
a saved list on `GET /sources/channels/{id}/items` carries `depth`: `read`, `kept` (not read yet), `empty` (nothing to read
yet: a title and a link), `record` (another service's record, kept and never read), `asked` or `watched`; `kept` used to mean
"indexed, no model reads it" (no `SHAPE` was renamed). On `GET /sources/streams` a saved list's `depth` is `read`; `index`
(the wire's word, kept) is a stream Cicada keeps and never reads because the person did not save it (watch history, follows,
connections, owned repositories, tabs open on another device). The hook's `reason` gains `saved`.

**`GET /contributors` folds only new commits (speed, 2026-11-06).** `git_service.get_contributors` keeps the per-author
aggregate and the HEAD it was folded at, per bank, in the process; a new HEAD costs `git log <old>..HEAD` (when the old
HEAD is still an ancestor, else the whole walk) and the same HEAD costs nothing. Warm 200 on a 9,000-page memory
1,415–1,929 → ~180 ms; the first call of a process still walks the history once (~6 s there).

**`GET /sources` is built off the event loop and kept under its ETag (speed, 2026-11-06).** The list parses every saved
page (~2 s at 4,400 links on a 9,000-page memory) and was an `async def` doing that work on the loop, so a page read
waited behind it (2.6 s measured). The build runs in `run_in_threadpool` and the built list is kept per `(bank, sort)`
under the ETag it was built for (the one a 304 already trusts), for five minutes at most because relevance decays with
the day. Warm `?sort=relevance` 1,938 → 128 ms; a page read during a rebuild waits ≤ 565 ms, not 2.6 s.

**Nothing that scales with the bank runs on the event loop in a handler (G238, 2026-11-24).** An ETag walks the folders its
keys name (a listing and a stat of every file, the inbox parsed): 70 to 140 ms at 6,600 pages, 3,500 conversations and
700 inbox files on an idle Mac, and the stack sample of a starved backend sat in exactly that `scandir` loop. An `async def`
handler asks `await sync_service.etag_for_async(...)` (a worker thread, the request's context with it) and a helper that
already is a function goes through `run_in_threadpool`; `test_etag_off_loop.py` fails on a bare `sync_service.etag_for(`
in a coroutine. `GET /sleep/episodes` and `/sleep/kept` read their rows in a function on a thread (a body per row, 200 ms at
3,500), `GET /state` its `inputs_version`, `GET /skills` its noticed pages and `GET /sync/transport` the tailnet probe (a
`tailscale` subprocess, 2 s bound). Found by running a scratch backend on a synthetic memory of that size with a heartbeat on
the loop and a thread sampling its stack whenever the heartbeat was 50 ms late. Left on the loop then: the fork of `git remote
get-url` under `GET /contributors` (about 70 ms, scales with the process, not the bank); gone since 2026-12-06, below.

**The app's polls do no blocking work on the loop, and a poll that finds nothing changed costs almost nothing (event_loop,
2026-12-06).** The Mac app polls about twenty routes every few seconds while it is open. On a copy of the owner's bank and
home (12,000 conversations, 6,600 pages), polled the way the app polls it with its stream open, the loop lost 17 s a
minute: 178 stalls over 100 ms in three minutes, the worst 532 ms, `/healthz` p99 394 ms, with almost every poll a 304.
Four causes. (1) Every poll stat-walked whole folders in worker threads, under the interpreter lock, for folders that had
not moved, and the loop waited for the lock: a **read request** (GET, HEAD, OPTIONS: `local_writes.CountWrites` sets
`bank_index.READS_MAY_REUSE`) now answers a folder's listing from its last walk while the bank's watcher has reported no
change since that walk began, this process wrote nothing since, no Sleep run is under way and the walk is younger than
`bank_watch.FALLBACK_S`: the stream tick's own rule (`sync_ticker.reusable_listings`), for every read. With no watcher
(the app closed, `CICADA_SYNC_WATCH=off`) every read walks, as before. (2) The Sleep debt re-walked every waiting
conversation's times on each `/status`, `/sleep/status` and stream tick: `sleep_debt` keeps the walk while the parsed
episode list is the same object (`bank_index.shared_files`) and works out only the hours anew. (3) `asyncio.create_subprocess_exec`
forks on the loop's own thread, 12 to 40 ms at a gigabyte: `git_service._run_git` spawns its reads in a worker thread.
(4) The consumption folds, the contributors fold, `git_head` and a dozen small settings files were read on the loop: in
worker threads now, and the connections' prefs file is read again only when its stamp moves. After: no stall over 100 ms,
the worst 31 ms, `/healthz` p99 64 ms; an unchanged poll costs 2 to 10 ms (`/sleep/status` was 516, `/inbox` 96,
`/status` 97). **`test_polled_routes_off_loop.py`** runs every polled route on a synthetic bank and fails on a file opened,
a folder listed, a process started or a sleep on the loop's thread; a route the app starts polling joins its `POLLED`.
Not caught there: CPU on the loop with no I/O, such as FastAPI's validation and encoding of a big response (pydantic-core,
tens of ms for the 2 to 6 MB bodies, paid only on a 200). Still slow and left: a cold first call after a restart (each
route's first read parses its folders) and the warm-ups in the first half minute, which starve the loop for up to 0.7 s.

**What that left: big encodes, a restart's full collections, the Sleep figures (loop_rest, 2026-12-07).** Measured the
same way (a scratch backend over a copy of the owner's bank and home, restarted with its caches warm, every polled route
fetched once and then the app's polling for two minutes, `/healthz` probed every 250 ms). Three causes. (1) FastAPI
validates and encodes an `async def` route's value on the loop's thread: 66 ms for the 17 MB `/graph`, 13 for the
5.8 MB `/sources`, 9 for the 3.3 MB `/inbox`. pydantic-core encodes without the interpreter lock, so `off_loop.install`
hands FastAPI's own `serialize_response` to a thread of its own when the value holds more than `BIG_NODES` items: the
same function with the same arguments, so the bytes, headers and ETags are the same (`test_off_loop.py` compares them);
on the loop's thread it now costs 0.1 to 0.4 ms, and a `/graph` 200 on the scratch server holds the loop at most 19 to
24 ms (was 60 to 63; its first after a restart 226 → 32). The remote gzip of a body over 256 KB is made there too. (2)
The 100 to 350 ms stalls after a restart were not the loop's work: they were full garbage collections (31 in the first
minute and a half, each 50 to 180 ms with the lock held, each freeing nothing) while the caches filled, plus several
threads parsing at once while the loop waited its turn for the lock. `gc_tuning.spread_full_collections` waits for 1,000
younger collections between two full ones instead of 10 (a full collection forced after two and a half minutes found 9
objects to free, so nothing piles up), and `off_loop.share_the_lock` makes a thread hand the lock over every 1 ms, not 5. (3) `/status` reads the last Sleep's date from `get_sleep_history(limit=50)`, which counted
every one of the 50 runs' pages (`sleep_consolidated.figures`), classifying any commit not yet remembered on the loop's
thread: after a night's Sleep, or with that cache empty, the first `/status` held the loop for seconds (51 s of stalls
over 50 ms in a restart's first 75 s, the worst 1.7 s). `/status` now asks for `entries_only`, and `classify_commit`
parses, classifies and reads its cache in worker threads (`git cat-file` spawned from one too). **Before → after
(three runs before, one each after):** after a restart's first second, the worst stall 150 to 330 ms → 56 ms, stalls
over 100 ms 11 to 15 → 0, stalls over 50 ms in the first 75 s 22 to 29 (2.9 to 3.5 s of them) → 4 (0.45 s); with the
commit cache empty the worst 1.7 s → 60 ms and the first `/status` 30 s (timed out) → 0.3 s; the first calls' total
12 to 15 s → 10 s; under the polling the worst loop lag 22 to 162 ms → 11 ms, `/healthz` p99 16 ms either way.
**Left:** the lifespan's own start-up before the first answer (up to 0.5 s of the loop, nothing to answer yet), and
stalls of 50 to 60 ms while the warm-ups parse beside the first calls.

**A restart starts from what the last run parsed (2026-12-04, `header_snapshot`).** Every read model starts from
`bank_index`'s cache of each file's header, and that cache lived in memory only: after a restart the first `/projects`,
`/graph`, `/state` and `/inbox` waited while about 21,000 headers were parsed again (17 s of CPU on the owner's memory, 25
to 55 s to the first answers with the warm-ups beside them). The cache is now written every two minutes while it changes,
and at shutdown, to `$CICADA_HOME/cache/headers/<hash of the bank's path>.pickle` (0700 folder, 0600 file, outside every
bank and git), and a cold folder takes a header from it **only when the file's `(mtime_ns, size)` is the one recorded**,
the same stamp rule the cache itself keeps. Other per-file caches ride in the same file through `keep()`:
`project_timeline`'s turn times, `sensitive_hold`'s per-conversation offsets (a kind and two numbers, never a value),
`source_spans`' held offsets for the conversations the inbox cites (keyed on the conversation's body hash; offsets
only), and `graph_builder`'s page reads (a page's summary line and its facts' fields: the same kind of bank data as the
headers, 2026-12-04); each checks its stamp or hash on use. The shutdown save is forced, since these fill after the
headers settle. No conversation text is kept: the inbox's cut excerpts stay in memory. Every part carries a hash of the source files that computed it, so an upgrade that changes
the parser or a finder drops what the older code made. The unpickler takes builtins and `datetime` types only; a
missing, refused or old snapshot is a cold start, never an error; deleting a bank deletes its snapshot. Off under pytest
unless `CICADA_HEADER_SNAPSHOT` is set. Measured on a synthetic 8,800-file bank, the four first reads after a restart all
at once: `/inbox` 9.1 s → 1.8 s, `/projects` 18.1 → 2.9 s, `/state` 16.2 → 5.9 s, `/graph` 18.4 → 6.2 s
(`api/tests/test_header_snapshot.py`).

**A stuck backend says where (2026-11-25).** On the first night's Sleep after a week of merges the event loop spun at 100%
CPU for thirteen minutes: connections were accepted and never answered, the log was silent, and a native sample showed
only the interpreter's own frames (a generator feeding a list, long substring searches), which names no code. Nothing may
attach a debugger to a person's backend, so the process answers a signal itself: `kill -USR1 <pid>` writes every thread's
Python stack (file, line and function names, never a value) to `backend.err.log` and changes nothing else; it works while
the loop is blocked, because `faulthandler` writes from the handler in C (`stack_dump`, installed at start). That night's
cause was not found before the restart: the next time, send the signal first.
**Amended 2026-12-04: the signal's dump reads the stacks under the interpreter lock.** `faulthandler`'s all-threads dump
walks other threads' frames from a C handler without the lock, which Python documents as unsafe: the third of three
dumps sent to the live backend while about twenty worker threads were busy ended in a segmentation fault, mid-line of
the dump. The signal now runs a Python handler on the main thread that reads `sys._current_frames()` and writes with
`os.write`: a loop spinning in Python answers at once, a main thread inside one long C call answers when it returns.
`faulthandler` stays for a real crash only. `test_stack_dump.py` sends forty dumps to sixteen churning threads.
**A stuck loop ends itself (2026-12-04, `loop_watchdog`).** The same day the live backend listened for 47 minutes and
answered nothing, one thread at 95 % CPU and no log line, and launchd saw a running process, so nothing restarted it.
A thread outside the loop now asks it every 5 s to run one callback. A loop that does not run it within
`CICADA_LOOP_WATCHDOG_S` seconds (default 90, `0` off; off under pytest unless set), nor a fresh one within 10 s more,
is stuck. The thread then writes the stacks the signal would (under the interpreter lock), writes
`CICADA_HOME/backend-restart.json` (`at`, `silent_s`: never a path or a bank's word), takes each bank's git writer lock
for up to 20 s in all so a commit in flight finishes, and exits with code 75. launchd's `KeepAlive` and the unit's
`Restart=always` start it again. The second ask is for sleep: a timed wait can end the moment the Mac wakes. A C call
that holds the interpreter lock for the whole stall stops the thread too. The app reads the mark (`app.md`, "A backend that ended itself").
`test_loop_watchdog.py` runs a real process whose loop blocks.

**`POST /sources/site-change` (G221, owner 2026-11-25)** — the same body as the two routes below, for a click that
changed a site's save control when nothing on the page said which way. The record decides (`site_saves.on_list`): a
post held as on the person's list is marked as `site-unsave` marks it, any other is stored as `site-save` stores it.
Answers `{direction: saved|unsaved, save, unsave}` with that route's own body in the matching field; 422 and 409 are
theirs. A guess from what Cicada holds, never from the page; the app teaches itself nothing from it.

**`POST /sources/site-words` (G221, ruling 77e, 2026-11-26)** — a save click on a post its page names by no link
(LinkedIn's feed). Body `{site, words}`: `site` a key of `site_later.SITES`, `words` what the post's block showed, one
run of text a line (never the person's words). A save Cicada holds whose own first words are among them is that post,
and the call answers as `site-change` does for its link. Any other post **is a save at once** (amended 2026-11-30):
stored as `site-save` stores one, under a placeholder address on the site's own host (`?cicada-later=<key>`, never a
post's address; `site_saves.target` takes it), with the scrubbed, capped words as the post's, unread so the night's
Sleep takes it; the answer is `{direction: saved, save}` with that address as `save.url`, and `POST` and
`PUT /sources/saved-why` take it like any saved link's. Outside every bank only a pointer is kept
(`$CICADA_HOME/site_later.json`, 0600: the words, 30 days at most, 40 per memory), and the list is asked for at the
agent's next chance. When `cicada_record_saved_list` shows a post whose words the held block contains, the save is
given that link in place before the rows are written (`later_saves.give_link`: the index row under the link's own
key with the placeholder as its alias, the episode's and the page's address), in the read's own commit, so the row is
a post already in memory; a post already kept by its link is left as a second save, never merged. The same words sent
again are the same post and the record decides the direction (`site-change` by the placeholder address). **While
Sleep holds the pages** nothing is written: the reply's `save` has an empty `episodeId`, `saved-why` keeps the answer
beside the pointer, the same words sent again take the save back, and `land_held_saves` writes the save with its
answers when the pages are free (retried every five minutes, and run at the backend's start); a list read that comes
first attaches the answers to the row it wrote. A placeholder address is never a page for an agent to read
(`reading_hosts.classify`). 422 for another site or fewer than 40 letters; 409 in a demo bank, or for a save already
in the bank sent again while Sleep holds the pages. No model reads any of it, and nothing is fetched.

**`POST /sources/site-save` and `POST /sources/site-unsave` (G221, ruling 77, 2026-11-23)** — a save the person made
inside a site, noticed by the app from the control they clicked (`app.md`, "A save inside a site"). Body
`{site, url, text?, folders?, removeFolders?}`: `site` is `x`, `instagram`, `tiktok`, `reddit` (and any other key of
`saved_lists.PLATFORMS` with a list label), `github` or `youtube` (a video, by `watch_history.watch_url`'s one link,
under `youtube-playlist` — the row `cicada_record_youtube_list` writes; its list label is the first of `folders`, the
playlist the person chose, else Watch later); `url` the post's own link in any spelling; `text` the post's
own words as its page showed them (a preview, scrubbed, never the person's words). `site_saves.target` decides the
row: the site's own origin and list label with `saved_lists.canonical`'s link and aliases — the row
`cicada_record_saved_list` and the site's connector write for the same post, never a second (one Instagram post is
one row by `/p/`, `/reel/` or `/tv/`); a starred repository is a saved link under `github-starred`, which the GitHub
connector's next sync makes the repository's page in place. Nothing is fetched and no model runs; like every save
from a platform's list Sleep reads it (ruling 80), and `POST /sources/saved-why` against the returned `url` adds the
person's own words to it. Answers `{status: created|duplicate, url, title, origin, episodeId,
mediaEntityId, addedAt, folders, reason}`. **Unsave** takes the same body and removes nothing: the save's episode
gains `left_site_at`, served as one more `leftBrowser` entry named for the site and as `unsavedAt`, cleared when the
post is saved again; `{status: marked|unchanged|unknown, url}`. **Ruling 87 (2026-11-30):** a save no model has read
is withdrawn by the same write (`processed_by: unsaved`, `unsaved_from: waiting|pile`: out of the queue and the pile,
never read, nothing deleted) and put back where it waited when saved again; one already read keeps what it taught.
`unsavedAt` (ISO instant, null while kept; shape `unsaved-1`) is one field for every source, on `/sources` rows and
`/episodes/{id}/text`; an unsaved row's `relevance` is half a kept save's. The same mark is
written by a re-read of the site's list (`unsaved_lists`: a whole read, or the top of a list ordered newest saved
first for a save whose click was seen; more than one read may take is a held end, settled by the next full read, G262), by the bookmark sync (gone from every browser) and by the stars sync. Both: 422 for an unknown site or a link that is not a post of it;
409 in a demo bank or while Sleep holds the pages; committed alone as the person (`user/site_save`,
`user/site_unsave`). Tests: `api/tests/test_site_save.py`.

**Folders of a save (G221, 2026-11-23).** `POST /sources/site-save` also takes `folders` (the site's own folder names the
post is filed in, joined to the save's folders on that one episode) and `removeFolders`, and answers `folders` (the post's
folders under that site now) and `reason` (`own`, `folder` or null: a client need not ask again for either); a post saved
before is a `duplicate` that is filed, never a second row. `GET /sources/save-folders?site=x` lists a site's folders —
`{site, origin, saves, unfiled, folders: [{name, saves, indexOnly, reason}]}`, `indexOnly` being what a reason would make
readable. `POST` and `PUT /sources/save-folder-reason` `{site, folder, reasons, text, dryRun, confirm}` give a folder ONE
reason or change it (the earlier words stay under `reason.before`) and answer `{origin, folder, reason, changed, applied,
needsConfirm, counts: {saves, makesReadable, alreadyReadable, noLongerReadable}}`; `DELETE ?site=&folder=` clears it (404
for none). 422 for an empty or unknown reason or a site with no saves, 409 in a demo bank or while Sleep holds the pages;
committed alone as the person. `GET /sources` items gain `saveFolders` and `folderWhy` (the shape version `save-folders-1`).
Design in `storage.md`.

## Reminders (G272, ruling 108)

- `GET /reminders` — open reminders and those closed in the last 7 days, each with `alerts` (open, timed, held by
  Cicada, not held back as an agent's words): the phone app schedules a local notification for each `alerts` row,
  so no push server runs. `noticed` beside it: each project's next dated milestone within 14 days, from
  `_state.md`, shown quietly and never scheduled (decision 2). ETag over the item files, `_state.md`, the shape,
  the zone's name and today's local date; the phone keeps it (its client mapping).
- `POST /reminders/{id}/done` · `/drop` · `/later {due}` — the person's taps, `Cicada-Author: user`, trigger
  `user/companion_app`, one commit each; 409 while Sleep writes. A repeating reminder marked done moves to its next
  time. `done` takes an optional `{at}` (when it was really done; a `taken` schedule counts the next from it).
- Each row also carries its schedule (2026-12-15): `everyMinutes`, `until`, `count`, `doneCount`, `anchor`,
  `endsOnDone`, `lastDoneAt`, and `upcoming`: the next occurrences within 48 h (at most 8) for an `alerts` row, so the
  phone schedules a course ahead and it keeps alerting while the Mac sleeps. A row past its schedule's end has no
  `due` and never alerts. The shape stamp is `g272-4` (2026-12-17: `askedIn` names a texted assistant for an ask heard
  in its chat, and a one-time row another assistant holds leaves the list 12 h after its time); `g272-5`
  (2026-12-17, slice e): `repeat` may be `monthly` or `yearly`, and a dated row carries `on` (the thing's own time in
  the cycle its next alert belongs to: a deadline, a renewal, an event) and `leadMinutes` (each alert's distance before
  it, largest first; 0 is the moment itself). Its `due` is the next alert, and `upcoming` lists every alert from it on
  (at most 8, no 48 h horizon), so the phone schedules the week-ahead alert with the month-ahead one. `g272-6`
  (2026-12-21): `about` and `aboutBy` (what the asking words point at and the assistant that named it) and
  `conversationTitle` (the title of the conversation it was asked in), each a string or null. A client shows `about`
  first, else the title, and always as context, never as the person's words. The ETag also covers each row's title and
  whether it is held back, since both change when a conversation is captured with no item file touched.
- `later` beside the list (slice c): this week's few saves to come back to (`id`, `title`, `url`, `day`, `folder`,
  `kind` watch | read), shown quietly and never scheduled. `POST /reminders/later/{save_id}/done|skip|drop` is the
  person's tap, on the paired phone's allowlist too; the save is never touched.
- The remote scope **`reminders`** (G135 table, off by default) reaches `cicada_reminders` alone (`mcp.md`).
- A paired phone's capture-only token reaches `GET /reminders` and the three taps by id (`auth.CAPTURE_ROUTES`,
  `CAPTURE_ROUTE_PATTERNS`), nothing else of it.


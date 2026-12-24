<!-- Part of ../api.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Chat windows, storage, sources and saves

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

**The person's own accounts (G291, ruling 123).** `GET /sources/streams` gives a source `accounts`: `[{handle, name, count,
profileUrl, lastReadAt, picture}]`, most saves first, absent when none is known (for chat exports, the emails the exports
name, only where one app has two). `GET /saved/items` and the items route take `account` (the person's own; `author` is who
posted), `/saved/items` answers `accounts` for a chosen source, counted before that filter, and a row carries `savedFrom`
(`["@name"]`). `accounts` there is `[]` and `savedFrom` absent while there is one account: nothing to tell apart.
`POST /sources/saves/remove` takes the filter too. `picture` is a path to `GET /sources/accounts/picture?site=&handle=&v=`;
`POST /sources/saved/tiles` takes `accounts: [{platform, account, image}]` and answers `accountCounts`.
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
**Every save, one filter (G260 S2, shape `saved-items-6`).** `GET /saved/items` takes `source` (a `/sources/overview`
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
`descriptionBy` {by, day, session?}, and `oneLiner` is the person's description when there is one. `GET /projects` (ruling 56) sends
only the person's own rows, each since g141-12 with `last`, the newest row of its Work (`project_work.newest`; null with none), and
`finishedOn`; `project_timeline.list_projects`, which `followups` reads, still holds every page. `suggested`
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
since ruling 56), `POST /projects/{id}/dismiss` ("Remove from my projects"), `PATCH /projects/{id}` {name?, description?, finished?},
`POST /projects/{id}/pages` {entity, remove?, undo?} (`undo` takes the person's own removal back, exactly; Pages in this project; a repository page is one of its repositories,
ruling 53, and its removal unlinks it — remembered — and says "Not part of it"; `project_ownership.attach`),
`POST /projects/{id}/conversations` {episode, remove?, undo?} (the whole conversation — every episode of its session or source
id — in one page write), `POST /projects/{id}/influences` {url? | what? | entity?, how?,
note?} and `POST /projects/{id}/influences/withdraw` {claimId, page?} | {ref, predicate?}. `GET
/projects/{id}/conversations?offset&limit` (≤ 200) answers {project, total, counts: {repo, named, claims, added, provider,
relay}, conversations: [TimelineConversation + {day, why, relayed, providerLabel, manual}], offset, partial} — the same
ETag folding as the timeline, no ETag while the word index builds or a raw scan answered (`partial`).
`GET /projects/{id}/calendars` (ruling 119) answers {project, synced, calendars: [{id, title, account, provider, ticked,
missing}]}, the picker's list, from the last sync's own record (it asks macOS for nothing); `PUT` {ids} is the whole list of
ticked ones, so sending the list before undoes it (400 for an id no sync named, at most 50; `project_ownership.set_calendars`,
person only). The timeline (`g141-11`) carries `calendars`, the ticked ones, and `events: [{id, title, day, endDay, at,
calendar, series}]` from yesterday on, soonest first, at most 600; its ETag folds `project_calendars.token`, so a calendar
that goes with no event moving still reaches an open page. Since `g141-13` a row of `pages` has its `group` (people, pages,
files, saves), a save its `origin`, and the files of a watched folder given to the project (`project_id`) are rows too, with
`episodeId`, `folder`, and `by`, the agent whose recorded edit its words are; taken out through `/conversations`. The ETag
folds `project_pages.folders_token`.
`GET /projects/{id}/work?day&before` (ruling 119) is what happened in a project, day by day: {project, total,
conversations, days: [{day, n}], rows: [{id, kind: conversation | line | happening, day, at, kept, text, said, app,
chat, conversations, lines, minutes, conversation, claimId, goal, settled}], nextBefore, working: [{app, since, conversation?}], resume, proposed,
partial}. `days` counts
the same rows `rows` pages through (whole days, newest first; `before` a day for the next page, `day` for one day unfolded),
so a counted day always has rows. The same ETag folding as the timeline, never today or a viewer zone in it, and the
`sessions` component. `working` (first page only) is the sessions at work now, newest prompt first
(`continuity_sessions.working`, `mcp/conversation.md`): the app and when its last prompt came in, never the prompt;
`conversation` once a first reply was kept. A session is the project's when its conversation is; before that, when it runs in
a repository the project's own conversations ran in.
**`sessions` in `GET /sync/version`** is a stamp of who is at work, not of the registry file: it moves when a session starts
or ends its work and when one passes the 30-minute cap, and on no other write.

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

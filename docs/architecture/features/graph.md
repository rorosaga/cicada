<!-- Part of ../features.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Graph explorer and the entity card

### 1. Graph Explorer
Force-directed d3 graph: node color by type, size by how connected a page is (distinct neighbours, confidence a small
second term — G109 2026-10-15, the Obsidian look: small dots, hairline links, a loose halo of unlinked pages, names
fading in with zoom; `app.md`), edge labels, cluster detection, decay/clarification indicators. Hub nodes are the hub tier's files (`hubs/*.md`, Stage 5.6): one per entity type and
one per tag shared by 5+ active pages — never provenance: a playlist, board, collection or bookmark folder is the
saved page's `folder:` / `collections:`, and a media type or capture door is its `media.media_type` / `origin:`
(`storage.md`), so none draws a node or `member of` edges (owner 2026-10-19). **A hub node opens its own page (owner 2026-12-04):** a hub has no page at
`/entities`, so the Graph's detail column draws it from the graph it already holds (`HubPage`, `HubCard`): its name,
"N pages" (or "150 of 459 pages, most confident first" past the tier's member cap) and each `member of` page as the
Clusters row, which opens that page with Back to the hub. Nothing is requested, so it cannot fail to open; a hub none of
whose members is a node is no node (`graph_builder`), and Clusters lists no hub as a row. `test_graph_nodes_open.py`
and `HubCardTests` fail if a node the graph shows has no readable page.
**A saved post is a row, not a node (G246, ruling 81, owner 2026-11-24; ships dark behind `saved_posts.HIDE_POSTS = False`, so nothing below changes until the coordinator flips it).** `saved_posts.is_post` is a pure function of a media page's own saved link, never of the door: a link to a post of X, Instagram, LinkedIn (not an article), Reddit, Pinterest or a TikTok photo post, that is no video the video rail knows and no feed item; an ordinary web bookmark, an article, a paper, a book, a repository, a video, a track and a recording keep their pages, and a Reddit link post is a work (its page is the outbound link). A post is drawn as a row until it earns a page: a note or a why-answer on the save, his words naming it (`named`), a conversation or a claim of his citing it, his edit of its page, a project's tie or a source link he took or an edge a claim of his backs, or "Keep as a page" (`kept_as_page`); never Sleep's or an agent's reading, an agent's note, a folder's reason or a second list. A post's own saves are the episodes its `source_episodes` lists and every save episode that names it by `media_entity_id` (a note given on a link already saved is a new episode a later Sleep lists), found by one map built from the cached episode headers. Everything is decided on read and nothing is rewritten, moved or deleted. With the constant on, a row is no node in `GET /graph` (its edges no longer count toward the degree of what it named; `?include_posts=true` draws it, in a cache slot of its own), no line in Clusters, no member of a hub (the hub files and `_index.md` follow at the next Sleep), no neighbour in `/graph/meaning`, no entry in a page's `## Related` list (filtered on the card, never in the file, so no link opens nothing), and never asked about; an earned post is an ordinary page (media kind `post`, not dimmed, askable). The kind `list` is a list's own small page: never quiet, never a hub member. Search, recall, Ask, the Feed and a row's own card are unchanged. The status page and the CLI keep counting files, so two numbers exist. `python -m api.scripts.saved_posts_dry_run --bank <path>` prints counts only, never a title or a link. **The check stays cheap on a cold start (G246, ruling 81, `saved_posts` digest, dark with the rest).** The verdict reads a few facts out of every page and episode header (about 19,000 files on a 9,500-page memory: 3.7 s in a fresh process against 0.25 s for the graph's change check without the flip), and `/graph`'s ETag is answered before any build, so each file's facts are kept as one small record under the file's own `(mtime_ns, size)`: a page's own signs and the episodes it cites, an episode's kind, the page it names, its signs and the folders it is filed in. `saved_posts._resolve` is the one place a sign is decided, from records alone, so a warm answer, a cold one and one from a stored record cannot differ (`test_saved_posts_digest.py` keeps an oracle of the whole-bank computation). Warm, one listing of each folder (the SSE tick's while it holds the last walk, `sync_ticker.reusable_listings`) decides that nothing moved; a capture reads the one file it wrote. A fresh process finds the records a previous one stored in `$CICADA_HOME/derived/<bank name>-<hash of its path>/saved_posts.json` (`derived_store`: outside every bank and git, 0600, never served, written in the background at most every 30 s once it exists, only while the flip is on, and by the dry run never), reads only the files that moved since, and a missing, damaged, other-version or other-bank file is ignored and rebuilt silently; deleting a bank removes it. The route lists each folder once for the stamp and the ETag together. `lists_stamp` rides the ETag too, for a bank that files saves in a folder: a folder's list page is made of the saves filed in it, which no folder the ETag stats holds, so before it a save filed out of a folder answered 304 over a changed `memberCount`. **A list of saved posts is one node (G246, ruling 81; `list_pages`, same constant, dark until the flip).** Each non-empty list of posts and
each non-empty folder is a node (`media_kind: list`, `origin` the stream's own so the site's real mark draws, `member_count` its count, never
quiet); a list with nothing in it, or a folder the site renamed, is not drawn (derived on read: `list_pages.state`, kept until the pages' or
the saves' cached headers change, its stamp in the graph's cache key and the count in the node's hash). Every post that earned its own page is joined
to the list it is saved in, and a folder's page to its list's page, by an edge computed on every build and never stored
(`list_pages.read_time_edges`, `kind: source`, labels "saved in" and "part of", the mechanism of a source's `entity:` link, which a list of
relationships skips); a list with no earned post is a lone dot on purpose. The list is no hub and takes no meaning-neighbour slot.

**Saved another way (G246, ruling 81, Track 3; dark with the rest).** No door may lead to a post that shows nowhere. A post can reach the bank through a door other than its site's own list: a link pasted, the notch, a browser's bookmark (Chrome's or Safari's), an agent's `cicada_save_url`, the Telegram bot. Such a page carries `saved-link`, a browser's origin or none, which no X, Instagram, LinkedIn, Reddit, Pinterest or TikTok stream names, and `source_streams._on_site` refuses a browser origin on purpose (a folder called "Bookmarks" in a browser is no list of a site), so once posts are rows it would sit under no list. With the constant on each of those six sites gains one stream, `<site>.another-way`, "Saved another way": its members are the site's posts (by `saved_posts.is_post` and `site_of`, never the door) that sit on no other stream of that source, computed in the one membership pass (`_build_members`) beside the others, so a post is on exactly one stream of its site and the streams partition the site's posts. A link that is no post is never there; a post a list read later names moves to that list (its `collections:` gains the label) and leaves this one; the same post still shows under the browser's bookmarks and in the Feed. The stream is a place posts go, not something read: `how: app`, `owner: backend`, `control: setup`, `state: on`, no switch, a check answers `noted`, and the row is left out of the wire while it holds nothing (an empty "0" is never drawn). It has a list page like the others (`list_pages.post_specs`; one fixed sentence, no last-read day) and a tab in the site's Items; the app draws no Reads row for it and says nothing about how the source is read because of it (`SourceStream.isDerived`). The site's own listing (`channel_items._collect`, so the page's "All", its search and its faces) is the union of what its origins brought and this stream, each page once; a card of a source with no channel (Instagram, LinkedIn, TikTok) counts the union too, each post once, and a source with a channel (X, Reddit, Pinterest) keeps its connector's own number, which is what one sync pulled, never a total. A row on the stream says "Saved another way" among its lists. `python -m api.scripts.saved_posts_dry_run` is unchanged; its doors-with-no-list count is what this stream takes. Known: a post bookmarked in a browser first and read on the site's list later stays on this stream and not on the list (a browser origin never joins a list by label), and the same post pasted in two spellings through doors that do not unify them is two pages (the list read and the in-site save write the aliases; a paste and a bookmark do not).

**His words naming it (Track M).** `saved_mentions.wake_mentioned`, after the batch that read a conversation, stamps `named: {why, at}` (`history_index.mark_named`) on every save his own located words name (its link or its whole title; `why` is `said-the-link` or `said-the-title`), whatever the save's state: waiting, in the older pile, already read or holding nothing to read, from a list or a browser bookmark or a pasted link. Frontmatter only under the episode lock: `processed`, `processed_by`, the body and the order are untouched, nothing is queued and no model is called (the wake of a waiting or pile save and the ask for his own agent are separate and unchanged); the first mark stays, a second mention writes nothing. No writer of a save's record pops it (a re-stage pops `read_asked` once the read is done, which is why the mark is its own key), so a post read on the first night and named a week later is a page after the Sleep that reads that conversation, joined to its list, and "Back to a row" is refused while it holds the page. It is written with the batch's commit, always (also while `HIDE_POSTS` is off, so posts he talks about before the flip are remembered), and only for his own turns: never an agent's words, a relayed app's or a note an agent saved, and no route, tool, remote door or read path can write it.

**Joined to his words (G259, `saved_join`).** A save and a line of the person's own words that holds its link are joined whichever came first, and under every spelling of the post (`link_keys`: `/p/` and `/reel/`, x.com and twitter.com, a tracking query): `said_with: [{episode, start, end, hash}]` on the save's episode (frontmatter only, `episode_staging.amend_frontmatter`, plus the `named` mark when absent), at most three conversations, newest first. Only `user` turns count (`evidence.turns` with the episode's declared authorship): never an agent's reply, a page's words or another speaker; a bare link takes the line above it, and a line with fewer than two words once its links and an export's picture placeholders are gone is no reason. Readers resolve the words from the span at read time and drop one whose hash moved (`said_text`): `saved_why.reason_of` (after a reason he gave, before a folder's), the search document and vector of the page (`page_reason`), recall's page block and saved lines. The Sleep tail (`_index_without_model_safely`) joins pairs new since the bank's first join (`$CICADA_HOME/saved_join.json`, ids and times only); older pairs are `api.scripts.saved_join_backfill`'s, the owner's call after `--items`. `saved_mentions` matches a link by the same keys. **Then read (G259 piece 2):** each Sleep leaves the depth-on-mention ask (G245, `mention_asks.offer`) for every save joined to his words whose list is on, newest join first, inside that ask's bounds (5 a day, 50 waiting, a link once): a walled post goes on the reading queue, a provider video on the video queue (`saved_join.ask_deeper`). A read of it may carry `author` and `posted` (`cicada_record_read`), kept on the page as `media.channel` / `media.posted` only where the link has none; the post card then shows the read's title, byline, day and description (`text_from: read`). His reason stays first: it is embedded right under the title, gets its own whole-word vote in a described search (`search_service._by_reason`), and a described query scores names by its content words only, so a stand-in name such as "Post by @x" is never an exact hit for "post".

**Keep as a page (Track K).** `POST /sources/keep-as-page {url, kept}` (`keep_as_page`, `routers/save_keep.py`) stamps `kept_as_page: {at}` on the post's own save under the episode lock (frontmatter only: the words, their hash and `processed` are untouched, so a click never costs a read) and commits it alone as the person (`Cicada-Author: user`, `trigger: user/keep_as_page`); the post is drawn as a page from the next graph read. It is also the way back for a work drawn as a row. `kept: false` ("Back to a row") is allowed only while the stamp is the one sign holding the page: another sign refuses with 409, and the stamp is taken off every save of the page that carries it. The route refuses a demo bank (409), waits Sleep's window out like its neighbours (409), is `FORWARD` on a replica, and works whatever the constant says; `GET /sources/keep-as-page?url=` is what the app may draw (`none`, `row`, `kept` + `canUndo` + `becauseOf`, `page`) and is always `none` while the constant is off, so no control appears before the flip. `GET /graph` carries `hiddenPosts`, how many posts are rows (0 while off and with `include_posts`), for Home's one dated line.

**Quiet nodes (owner ruling 2026-10-20).** A node with `quiet` (a page only an import made, not mentioned yet;
`quiet_pages`) is drawn with a faint fill (`QUIET_FILL_ALPHA`) and a hairline ring in its own type hue — depth is a ring
(DR-9), never the accent (DR-5), the hues unmoved (DR-8); a hover lights it fully. Clusters' rows and tiles dim it the
same way: the name a step down the text ladder (`CicadaTheme.quietName` = `textTertiaryOnFill`, readable on every fill,
DR-2/DR-3), the picture at `quietPictureOpacity`, "Saved, not talked about yet" to VoiceOver; a selected
row is fully lit.

**One bubble per list (G247, owner 2026-11-25).** `GET /graph` carries `bubbles` beside the nodes (`graph_bubbles`, node
shape `+bubbles`): one per whole list of saved things that `list_pages.groups` names (a site's bookmarks, likes or saved
posts, YouTube's playlists, Watch later and likes, a browser's bookmarks, stars, books, feeds, his repositories), each
`{id: "list:<key>", key, name, mark, kindNoun, count, pageId, members, folders, outside}`. `members` are the pages that sit
inside (newest first; `inside` of `groups`, so the graph, Clusters and Home fold by one rule: on the list and not earned),
intersected with the graph's own nodes; a folder is a ring inside its whole list, never a bubble; a page on two lists sits
in the first whose whole list is big enough; a list with fewer than six inside is no bubble; a filtered `/graph` filters
them too. `outside` are its earned pages; `count` is both, what the list holds and its page says. The nodes never change: every page is still a node for find, names and
Clusters; only graph.js folds. The cache key and the ETag fold `list_pages.change_token` (the earned set and the table
of list kinds, never a build of the lists) beside the pages listing they already follow, read inside the request's one
listing. On the canvas a bubble is one node sized like a page with as many neighbours as it holds (never below a
well-linked page's size, so its mark reads), a graphite disc with a ring in the media hue and the source's real mark
(the app draws each mark once into a small PNG, `GraphMarks`, sent with the bubbles); its members are not in the
simulation, the pick or the draw, their links are drawn to it (one line a pair) — so are the list's own page and each
folder's page (a folder's `key` is its page id, `list_pages`), which ARE the bubble on this canvas and reveal it opened
— and an earned page is joined to it by
an "on list" line. A click opens it: the members are packed inside a circle round it (`d3.pack`, folders as rings with
their names on plates, the pages in no folder as one unnamed ring, the list's own order), each member sized as every
other node is (`baseRadius`: its links and confidence; owner 2026-12-01, it was one size for all), at places computed
once and never simulated, so opening or closing reheats nothing (G109); no ring is drawn round the open list, only a
backdrop that fades out with no edge (owner 2026-12-01); the camera fits the circle (400 ms on a sine ease, none under
Reduce Motion); everything else dims; a name sits inside its dot once the dot can hold it; a member opens its page like any
node. A click outside the circle, zooming well out, the chip's × (`GraphBubbleChip`: mark, name, what it holds, ×; the
name opens the list's page when it has one), or Esc closes it: Esc goes to the page, whose order closes find, the
Legend, the Reader and the column first and the bubble last, never animated (`GraphDismiss`). A reveal (find, ⌘K, a
link) of a folded page opens its bubble and lands on it; a search match inside a closed bubble rings the bubble. A
delta that moves a page out of a bubble seeds it beside the bubble. graph.js posts `bubbleOpened`/`bubbleClosed`
(`GraphMessage`). Measured on a synthetic bank of 8,687 pages with 5,105 saves on 8 lists, in the app: 7.3 s to a still
layout today, 3.9 s with the lists folded (`benchmarks/scale/graph_bubbles.py`, `Tests/graph/graph-bubbles.test.js`).
Open ideas live in the backlog.

**The page (Direction D, DS-3a).** The canvas fills the content area under the command bar. Its chrome is one
floating group at the bottom-left — the whose-beliefs text tabs (only with more than one observer; they move
into the Legend under 640 units), Legend, − + fit and the pan toggle — an opaque floating surface, never glass
over the canvas until the G109 frame-time check has run (R-DG2). The Legend is the context legend, the filters
and a key in one: a context click shows only that context, confidence is words, Show unlinked (on by default) and Show logos are
switches. ⌘F
opens find on the canvas as an overlay (⌘K searches everything); the page's own field is gone. A node opens
its entity card as the right-hand column (`GraphColumns`: 560 alone, 480 beside the Reader, never under 440;
the canvas takes the rest and keeps the open node in view by panning, never zooming), and its evidence opens
the Reader beside it. × or a click on empty canvas closes the column with its Reader; Esc closes one thing at
a time — find, Legend, Reader, column; another node swaps the column in place and keeps the Reader. graph.js
posts `backgroundClicked` and `escape` and takes `setSelectedNode` (a neutral ring), read and spelled in one
place (`GraphMessage`, `GraphJS`) and tested on both sides — none of them touches the simulation.

**Closeness by meaning (ROR-134, owner 2026-11-06: "see if for example smth talking about superheroes falls close to the graph in distance to a comic I'm reading").** A switch in the Legend, *Group by meaning*, **off by default**: pages about the same subject sit nearer each other with or without a link. **Distance only — it draws no edge, creates no relation and implies none (ruling 56).** The backend does the comparing (`meaning_neighbors`, `GET /graph/meaning`): from the entity index's own vectors (the ones search uses; nothing is embedded for it), each page keeps its 5 nearest above a similarity floor, a page sits in at most 10 pairs (a generic page near everything would otherwise pull a clump), and a pair's weight is its rank among the pairs (0..1), so a client never needs the model's scale. Held in memory on the index file's signature, so a Sleep that moves a vector recomputes it once; local API only, never the remote connector; `ETag` on the signature, but it is **not a Store domain** (read once when the switch goes on, `GraphViewModel.setByMeaning`, passed to graph.js as the JSON text it arrived as). Measured on a clone of a 9,037-page memory (9,024 embedded): read 1.6 s + nearest 0.9 s cold, 27,063 pairs, 2.1 MB; a book's description is in the page body the entity vector is made from (median 696 characters over 286 book pages), so a comic is comparable by what it is about. graph.js (`setMeaningPairs`, `byMeaning`): body pages get one more alpha-scaled spring that only reaches out past a rest length (`meaningForce`, no push, so nothing rings; the soft type anchors ease to a quarter while it leads); unlinked pages, which the halo places, turn their slot toward their neighbours' direction (`driftHalo`, alpha-scaled, angle only, carried across re-layouts); a pair a recorded link already holds adds nothing; no randomness, so the same pairs give the same positions. Turning the switch on or off relaxes the layout once at 0.3, as a filter does; the release path never bumps alpha. Tests: `Tests/graph/graph-meaning.test.js`, `api/tests/test_graph_meaning.py`.

**The hover card (ROR-135, owner 2026-11-06: "a small card with the picture and title and author … Aim for smth thats
fast and snappy too").** Resting the pointer on a node shows a small card beside it (`GraphHoverCardLayer`, SwiftUI
over the canvas, never taking the pointer): a book its cover, title and author; a person their picture and name; a
company or anything else its logo or picture, its name and the first sentence of its summary (one line, two at most); a
hub its name and "N pages"; a facet satellite none. Everything it draws is already in the app with the graph: the node
(`name`, `summary`, and `byline` — a book's authors, added to `GET /graph` nodes, omitted otherwise, node shape
`+byline`, folded into `contentHash` only when present), the picture the one precedence resolved onto it
(`Store.picture(for:)`, `storage.md`), and bytes already in `ImageMemory`. A hover does no fetch of its own and shows no
spinner: a picture not in memory is read once from the stores' own copy or the local backend, a third party's thumbnail
never (`HoverPictures`), and a page with no picture shows none — a person their initials, any other type nothing, never a
type glyph. After the graph lands `GraphHoverModel.warm` reads the 300 busiest pictured pages into memory at utility
priority. graph.js adds one thing, `reportHover` at the end of `draw()`: `nodeHovered` (id, screen centre, radius) on a
change only, and `hoverEnded` once when the pointer leaves or a pan, zoom or drag moves the node from under the card — a
pan posts nothing per frame, and none of it reads or writes the simulation (G109). The card opens
`CicadaMotion.hoverCardOpenDelay` (0.1 s) after the pointer settles, so sweeping across the graph opens nothing, and at
once while one is up or within `hoverCardWarmWindow` (0.3 s) of one closing; it fades with `CicadaMotion.hover`, a swap
does not. Hidden while the entity column is open (the hover is quiet then, R-DG10), the Legend or find is up, or the
page is. Measured at 9,000 nodes (`Tests/graph/graph-hover.test.js`, `GraphHoverCardTests`): a pointer move with its
report 0.06 ms (p95 0.07), a pan frame's report 0.04 µs, the card's content for a hovered page 2 µs (p95 2.8 µs).
Applies DR-2, DR-5, DR-9, DR-10, DR-12, DR-52, DR-70.

**Layout on a push (item 6, 2026-10-08).** A data push relaxes only the nodes it brings: every settled node is held
where it is for that layout (`holdSettled`/`releaseHolds` in graph.js — never over a drag's or focus mode's pin, and
released when the layout ends), and a push that brings no node (a rename, a confidence, a removal) starts no layout.
A push that lands before a layout ends (running, or held while the page is hidden) joins it — its nodes keep moving
and it keeps its heat — and a full push rebinds a drag in progress to the live node. So Sleep's batches update the
graph live without moving what was there, and a push that lands while the page is
hidden no longer replays whole-graph motion on return. Only a first paint (and a filter change) lays out everything.
Measured in WebKit at 2,000 nodes (`GraphWebKitBenchTests`, opt-in): draw 1–2 ms, a tick 7 ms, a cold layout 135
ticks; 20 new pages settle in 112 ticks with 0 settled nodes moved. At the live bank's shape (3,698 nodes, 41,570 links, the opt-in
bank-shape bench, G109 2026-10-14): a tick 12 ms, a cold layout stops at ~129 steps (1.7 s of tick CPU) at rest. A hold
on a settled graph is a push of its own kind: every node but the dragged page and its neighbours is held the same way. Per-type zones are the existing `typeClusterPositions`
anchors; `graph-zones.bench.js` measures their strength (no overlap at rest at any strength; stronger = more separate
zones, same settle time).

**Pages v2, part B (2026-10-29; ruling 48 parts 5, 6 and 14; DR-77).** *History* is `EntityHistoryView`: DR-45 tabs
All · You · Agents · Sleep · Upkeep (All leaves upkeep out; counts once every change is read), rows grouped Today /
Yesterday / the day, a thin line down the leading edge with one node per change in its writer's picture
(`HistoryWriterMark`: the model's mark, an agent's own mark, Cicada's for upkeep, and for the person the owner page's picture by G146's ladder), Sleep a `Tag` beside the sentence, a Sleep row's
up to four changed lines always shown (DR-81: nothing folds), hover or focus showing who, what changed and when, a click
pinning that card with the change itself (`DiffView`). It reads 30 rows when the tab is first shown and 30 more per
*Older changes*; the card open reads none (`api.md`, part B). *Places:* `LocationHero` is `PlaceMap` — a muted
`MKMapSnapshotter` still (page pin bold and labelled, nearby places small; memory and `Caches/Cicada/place-stills`,
outside every bank) drawn after first paint, *Open in Maps* / a click opening a live SwiftUI `Map` sheet, *Not this
place* under the still. A place with no coordinates is resolved once by `MKLocalSearch` when `GET …/place` says it is
public (then up to five more public places, 1.2 s apart, once a session, so the nearby pins fill in); a private place
says so and waits for *Place on the map*. No Location Services: nothing asks where the Mac is. *In short*
(`InShortBlock`) leads the Content tab with a `Sleep · <day>` Tag and its basis line; part A's layout owns its final
slot.

**The entity card (DS-3a).** One component, `EntityDetailCard` — the Graph's column, Clusters' card. Header:
the type as a `Tag`, status and confidence in words ("Active · very confident", the number in `.help`) — or, when
the page's `lastReferenced` is more than 90 days before the viewer's today, the status and when it was last mentioned
("Active · last mentioned Feb 2025", G194 A2: the confidence word is replaced, the number and the full day go to
`.help`). The three bands behind those words — confidence, fade pace, the old day — are served by the backend as
`bands: {confidence, fadePace, lastMentioned}` on `GET /entities/{id}` (`entity_bands`, G180 parity; not a
Store domain); the app's `EntityHeaderWords` / `FadeWords` twin paints them from the existing fields and is pinned to
the backend by one table, `api/tests/fixtures/entity_bands.json` (`EntityBandsTests`). Words stay in each client. The
name, the page's Summary, **the one "why it matters" line under it** (`relevance.line`, owner ruling 44 — `metaFont`,
`textTertiary`, never on the owner's own page or a graph stub; DR-2, DR-16, DR-37, DR-38), Back ⌘[ and ×; text tabs Content · Perspectives · History · Timeline with counts once
known (the belief counts once the claims are read, when a section or tab asks), Timeline drawn only while a belief is
contested or a belief's clock has it open (no "Timeline 0", 2026-10-17), and — while Content shows — the page's source
toggle and Copy at the end of that same row, never a second tab row (`EntityCardHeader.pageTools`); where the row cannot
hold both, the tools step down to their own line rather than cut a tab label (DR-45). **Content opens on the page (owner
2026-10-09): every type, a person's too, shows its prose first as an article, and everything else waits behind a
click.** Content: the article; its folder or repository in words; then the sections, each a
remembered disclosure (`CardDisclosure`, DR-39) that reads its data only when opened — What Cicada believes (the
claims; shown open on an R-FX11 page, whose beliefs are its content), Where this comes from, a person's *How you know
<name>* (*What you're connected to* on the owner's page) with *What's happening*, and Details. The
article is `WikiArticle`: the served prose without `## Summary` (the header's), `## Description` (a media card's) or
a claims fence, parsed once into flat rows — one per list item or paragraph — off the main actor. `## Article` (G194
articles, `storage.md`) is a container: its heading row is not drawn and its `### ` titles are drawn as level-2
headings, peers of `## Key Facts`, so the article reads as the page's sections under the header's lead; each paragraph
is one row whose range is its `article` provenance item's and cached by text
(`WikiArticleCache`, in memory, not a Store domain). Its first 48 rows are built synchronously, so the page never
draws blank, and `WikiPageView` draws the rows in a `LazyVStack`: only the lines on screen are laid out. Until the full page lands the card says "Reading the page…"; a failed read says "Couldn't read this page." with Retry, never a spinner forever (DR-32). One claims read per card is shared by every section and tab that asks at once. Every line
offers *Where this line came from* on hover and as an accessibility action: the `/provenance` section item whose
`bodyRanges` cover the line opens its evidence in the Reader (checked against `pageBodyHash`); a line no item covers
opens the page's Where this comes from and scrolls to it. A line with web links has a 🔗 beside it (and an accessibility
action) that opens each link's bookmark card and its view menu (also a right-click on the line, and a ⋯ on every card);
a link in a sentence is a mention, a link alone on its line a card row of its own (app.md, *Links show as what they
are*). `/provenance` is read when the card opens — the header's
facts are when the conversations were said (G194) and every evidence chip names its agent from it — but drawn only
when asked; a person's Works at and Role read only those beliefs (`GET /entities/{id}/claims?predicate=…`), never the
whole list. Measured on a synthetic owner page of the real one's size (5.6 MB, 5,921 claims, ~180 KB of prose;
`CardOpenProbeTests`, opt-in, against a scratch backend; debug build): `MarkdownBody` laid the whole prose out at once,
a 2.1–3.2 s main-thread stall when the page landed and ~0.5 s on every graph push while it was shown; the article
costs ~60 ms of first screen and no stall over 16 ms on a push. **Where this comes from ends with *Who wrote it*
(G198):** per part of the page's text, who last changed it, when, and an agent edit's reason ("accepted by you" when the
person applied a proposal), from `GET /entities/{id}/blame` (git, never stored; not a Store domain, cached in memory;
a `pending` answer keeps the copy held and is asked again up to `CicadaTiming.blamePendingTries` times).
**Where this comes from (owner 2026-10-14, G61)** is
one disclosure for where the page's knowledge comes from and how fresh it is (it replaced *Where this came from* and
*Look it up at*, and keeps the former's remembered choice). Closed, it says only "· 3 conversations" (from `/provenance`,
known before the section is read, so the words never change on a first open and never claim a page with unread sources
has nothing). Open: how
many beliefs have a place to check them, when the page was last said and its sources last checked; **Sources and
links** — each G61 source grouped by its fact ("Employs · backs 5 beliefs"), its row leading with the site's name (the
page's own `## Links` title for that URL, or the name of the saved page it is linked to, else its host) over the full
URL, then as before (the fact, how it can
be read, who added it with their mark, "You chose to use this" / "Only you know this", the official site's
confirmation, ↗ and the menu), under each fact group the beliefs its sources back (four, then "and N more"), each a
way into that belief's timeline; then *Named in conversations*, the page's `## Links` lines that are not sources, each
with its title (else its host), its URL, its note and the conversation that named it (mark, app, title, day — opens in the Reader), ↗, and
*Use as a source* in its menu; the add field and the page's open inbox question with Open in Inbox; **Conversations**
— one row per app (mark, name, conversations, beliefs and passages they back, last day), then *Where this came
from*'s writers, conversation rows and coverage. It reads `GET /entities/{id}/sources/overview` (`page_sources`, one
bounded read — ~170 ms warm on an owner-sized page of 5,900 beliefs over 3,000 conversations, pinned under 500 ms by
`test_page_sources_owner_scale.py` — through `ProvenanceCache`, ETag-revalidated, never a Store domain) only when the
section opens or the beliefs list is shown (for its chips), never on every card open, which already reads
`/provenance`; never the claims list. A belief whose fact has a source wears a *Check at example.org* chip beside its
evidence (`PageSourcesOverview.lookUps`: the person's, then a taken or confirmed one, then the rest; never the
official-site or page-wide ones): it opens the section on that source, selected (DR-48) and scrolled to — the way back
from a fact to where to check it. Nothing here says a source WAS checked against a belief (S3 is shadow); Details:
tags, related, dates, how it fades — related as its first 12 names and "and K more" (`RelatedLinksRow`, owner page
2026-10-14: a hub's 2,024 chips, each scanning the graph for its page, took ~1 s a render), which opens the Content
tab at the page's own `## Related` heading (DR-38, DR-5 link); a page with no such section says the count in words.
A page sent `rawOmitted` (its fence withheld, or for a page with a ledger its frontmatter alone) is never shown,
copied or reconstructed from that head — Source and Copy read `/raw` (`RawFile`); the app has no flow that writes a
page body back. Beliefs are rows — the sentence, its evidence chip and its age, the rest in
`.help`. A location page's map is a picture of where it is, never a scroll trap: since part B it is a still image
(`PlaceMap`), so the column scrolls with the pointer over it, and a click or *Open in Maps* opens the live map. A page with
thousands of beliefs stays usable: what the tabs show from the claims is derived once per load,
off the main actor (`ClaimDigest`), Perspectives builds its rows lazily, and a belief list grows twenty rows per
"Show N more" (`BeliefPaging`), never all at once. History: DR-77's line and rows (part B above), 30 at a time;
*Older changes* reads the next 30 with `?skip=N` (`HistoryPager.pageSize`, pinned to `page_history.DEFAULT_LIMIT` by
a test). Timeline: contested beliefs inline; a belief's clock opens its own.

**Pictures and the person card (G146, round 4).** Every entity avatar is `EntityPicture` over the one picture
precedence (`entity_picture.resolve` and its Swift twin `EntityPictureResolver`, one fixture): the person's own upload
or "initials" → a person's Contacts photo → a person's public-profile photo (G159, 2026-10-09; "Photo from their public
profile", served from Cicada's own copy at `/entities/{id}/photo`, with Change and "Use initials instead" like any
detected picture) → a brand's logo → a media page's thumbnail → a person's ring monogram, never a solid
fill — any other page with none draws nothing, never a type glyph (owner 2026-10-28; an empty slot in a list where
other rows have pictures, else no slot, `EntityPictureLayout.isEmpty` / `anyDrawn`); `PictureStore` holds uploads, Contacts photos, public-profile photos and media previews by URL — all on Cicada's own API with the bearer
(a media page's picture is the backend's stored `/entities/{id}/preview?v=…`, and `MediaPreview`, `HeroPreview` and
`VideoThumb` draw the same stored copy through `StoredPreview`; no view loads a provider's thumbnail) —, `LogoStore` the
logos. **The picture is the control (owner 2026-10-29, "you change the picture by pressing on the picture itself"):**
a click on any editable picture offers its choices (`PictureChoices`) — the image picker at once when a file is the only
choice, else a menu under the picture with the right-click menu's own items (*Change picture…*, *Remove picture*, *Use
initials instead*, *Use the logo*…); a saved item's picker also takes a PDF (the backend draws its first page,
`POST /entities/{id}/picture/pdf`, and nothing is painted before that answer); it takes a dropped image, dims under a
camera with a link cursor on hover, and is a button VoiceOver names "Change picture for <name>". Nothing stands under a
page's name about its picture: no blue words and no source caption — where it came from is the picture's hover, its
VoiceOver value and the quiet first line of its menu ("Picture you added", "Photo from your Contacts"); a non-person
page that draws none is given *Add a picture…* in its page menu (•••), never an empty spot. **Only inside the entity page
(owner 2026-11-06, on the Clusters People strip: "i dont like that clicking in the pfp bubbles takes me to change the
pfp. Have that only inside the entity page"):** `EntityPicture(editing:)` is passed only by the page's own header
(`PersonHero` `.hero`, `EntityCardHeader` `.tile`); the Clusters tile, face, lead and name row and Settings → You draw it
plain — no camera, no menu, and a click anywhere on the cell, the picture included, opens the page. The app shrinks the
picture (ImageIO, ≤ 512 px) and `EntityPictureWrite` paints the answer before the server gives it. A `person` opens
with mock C's top (F-12): an 88 pt picture, the name at 24, the Summary as a two-line standfirst (a click unfolds it and the header grows; *Show less* folds it —
a capped Summary or name is never selectable, since a selectable field opens over its neighbours on a click), the
facts strip whose every cell comes from something the card loaded (`PersonFacts`; Works at names every current place,
newest first, each opening its own page, two then "+N" with the rest in its help — 2026-10-14; Known since, Last mentioned and
Conversations are when the conversations were said, over all of them — `/provenance`'s `totals` — with the page's own
dates only as a fallback; Known since gives its span only from two weeks on — a recent day alone, never "Oct 18 · 1 day", say it once 2026-10-19); then the tabs, and in Content the page like every other type, one column; behind its
disclosures, beliefs signed with who wrote them (`SignedLine`: harness, model and effort from the captured turn), Where
this came from, and *How you know <name>* (*What you're connected to* on the owner's own page, by its `owner` flag;
`PersonMapLayout`, the graph's own edges) with *What's happening* (`PersonHappenings`, from `ProjectsCache`). Every
other type keeps this header with a 40 pt picture. In Clusters every card keeps the focus width (the two-column person
card retired with the page-first card); the header adds "Show on the graph".

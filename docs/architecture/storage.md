# Storage, claims, provenance and git

Moved word for word from `CLAUDE.md` on 2026-10-01, when that file passed Claude Code's size limit (it is loaded into every
session). **`rails.md` keeps the rails, `CLAUDE.md` the map; this file keeps the detail.** A rail stated there binds here too. When
a change makes this file wrong, update it in the same PR (repository paths below are relative to the repository root).

## Where the detail is

Read the topic you are touching. A change that makes a topic file wrong updates that file; a new heading
gets its line here. A note elsewhere that quotes this file and a title means the topic file that holds it:
`grep -rn "<title>" docs/architecture/storage/`.

### [Pages, the schema, names and joins](storage/entities.md)

Read when changing what a page holds, its schema, a shared name, or merge, split and undo.

- <a id="markdown-not-a-database"></a>[Markdown, not a database](storage/entities.md#markdown-not-a-database)
- <a id="entity-schema"></a>[Entity schema](storage/entities.md#entity-schema)
- <a id="same-name-different-things--the-qualifier-g227-owner-2026-10-29"></a>[Same name, different things — the qualifier (G227, owner 2026-10-29)](storage/entities.md#same-name-different-things--the-qualifier-g227-owner-2026-10-29)
- <a id="any-join-can-be-undone--merge-split-undo-g227-follow-up-owner-2026-10-29-page_join"></a>[Any join can be undone — merge, split, undo (G227 follow-up, owner 2026-10-29; `page_join`)](storage/entities.md#any-join-can-be-undone--merge-split-undo-g227-follow-up-owner-2026-10-29-page_join)

### [Decay, claims and evidence](storage/claims.md)

Read when changing decay, a claim's fields, who said it or its evidence spans.

- <a id="decay-classes-g66"></a>[Decay classes (G66)](storage/claims.md#decay-classes-g66)
- <a id="claims-evidence-and-provenance"></a>[Claims, evidence and provenance](storage/claims.md#claims-evidence-and-provenance)

### [When a fact changes: conflicts, corrections and merges](storage/corrections.md)

Read when changing how a claim closes, what a correction reaches or how a merge keeps edges.


### [Page prose and frontmatter keys](storage/page-keys.md)

Read when changing what Sleep does to a page's prose, or adding or reading a frontmatter key.


### [Websites, logos, pictures and previews](storage/pictures-web.md)

Read when changing a page's website, logo, picture or media preview.


### [One person across sources, books and phone numbers](storage/people.md)

Read when changing contact identity, project ownership, book pages or phone numbers.

- <a id="book-pages-g39-g233-2026-11-04"></a>[Book pages (G39, G233, 2026-11-04)](storage/people.md#book-pages-g39-g233-2026-11-04)
- <a id="phone-numbers-g81-ruling-55-owner-2026-11-05-behind-its-switch"></a>[Phone numbers (G81, ruling 55, owner 2026-11-05; behind its switch)](storage/people.md#phone-numbers-g81-ruling-55-owner-2026-11-05-behind-its-switch)

### [Backups, backlogs, reminders, groups, traces and the training record](storage/stores.md)

Read when changing one of these stores or adding another.

- <a id="backups-on-another-of-the-persons-computers-g282-owner-2026-12-14-backup-backup_store"></a>[Backups on another of the person's computers (G282, owner 2026-12-14; `backup`, `backup_store`)](storage/stores.md#backups-on-another-of-the-persons-computers-g282-owner-2026-12-14-backup-backup_store)
- <a id="backlogs-g150"></a>[Backlogs (G150)](storage/stores.md#backlogs-g150)
- <a id="reminders-g272-ruling-108"></a>[Reminders (G272, ruling 108)](storage/stores.md#reminders-g272-ruling-108)
- <a id="his-groups-of-saves-g260-s5"></a>[His groups of saves (G260 S5)](storage/stores.md#his-groups-of-saves-g260-s5)
- <a id="activity-traces--sealed-outside-every-bank-g218-ruling-38-2026-10-23"></a>[Activity traces — sealed, outside every bank (G218, ruling 38, 2026-10-23)](storage/stores.md#activity-traces--sealed-outside-every-bank-g218-ruling-38-2026-10-23)
- <a id="training-record--what-cicada-asked-its-models-g283-ruling-115-2026-12-21"></a>[Training record — what Cicada asked its models (G283, ruling 115, 2026-12-21)](storage/stores.md#training-record--what-cicada-asked-its-models-g283-ruling-115-2026-12-21)

### [Design references and site captures](storage/looks.md)

Read when changing looks, design refs or what exploring a site keeps.

- <a id="design-references--looks-on-the-pages-of-the-things-they-show-design-taste-owner-2026-10-14-2026-10-20"></a>[Design references — looks, on the pages of the things they show (design taste, owner 2026-10-14; 2026-10-20)](storage/looks.md#design-references--looks-on-the-pages-of-the-things-they-show-design-taste-owner-2026-10-14-2026-10-20)
- <a id="site-captures--exploring-saved-sites-g166-owner-2026-10-14-d1-b"></a>[Site captures — exploring saved sites (G166, owner 2026-10-14, D1 (b))](storage/looks.md#site-captures--exploring-saved-sites-g166-owner-2026-10-14-d1-b)

### [Live state, the handshake and the vector index](storage/live-vectors.md)

Read when changing `_state.md`, the handshake or embeddings.

- <a id="live-state--handshake-g53--g75"></a>[Live state + handshake (G53 / G75)](storage/live-vectors.md#live-state--handshake-g53--g75)
- <a id="sqlite-vec-vector-index"></a>[sqlite-vec (vector index)](storage/live-vectors.md#sqlite-vec-vector-index)

### [Media indexes, lexical search, derived stores and telemetry](storage/derived.md)

Read when adding a derived index or a ledger row, or changing search.

- <a id="pictures-in-the-meaning-index-vision-item-3-2026-10-28-g195s-first-image-slice"></a>[Pictures in the meaning index (vision item 3, 2026-10-28; G195's first image slice)](storage/derived.md#pictures-in-the-meaning-index-vision-item-3-2026-10-28-g195s-first-image-slice)
- <a id="recordings-and-videos-the-person-adds-meaning-index-2-2026-10-28-g195-stage-2"></a>[Recordings and videos the person adds (meaning index 2, 2026-10-28; G195 stage 2)](storage/derived.md#recordings-and-videos-the-person-adds-meaning-index-2-2026-10-28-g195-stage-2)
- <a id="found-by-the-words-inside-ror-117-g43-2026-11-05"></a>[Found by the words inside (ROR-117, G43, 2026-11-05)](storage/derived.md#found-by-the-words-inside-ror-117-g43-2026-11-05)
- <a id="voice-memos-g43-2026-11-05"></a>[Voice Memos (G43, 2026-11-05)](storage/derived.md#voice-memos-g43-2026-11-05)
- <a id="the-quick-reads-provisional-records-g207-2026-10-22"></a>[The quick read's provisional records (G207, 2026-10-22)](storage/derived.md#the-quick-reads-provisional-records-g207-2026-10-22)
- <a id="sqlite-fts5-lexical-index-g136"></a>[SQLite FTS5 (lexical index, G136)](storage/derived.md#sqlite-fts5-lexical-index-g136)
- <a id="the-derived-store-g246-ruling-81"></a>[The derived store (G246, ruling 81)](storage/derived.md#the-derived-store-g246-ruling-81)
- <a id="continuity-index-and-session-registry-g110-slice-1a"></a>[Continuity index and session registry (G110 slice 1a)](storage/derived.md#continuity-index-and-session-registry-g110-slice-1a)
- <a id="the-catch-up-cursor-and-the-still-answers-vision-item-10-2026-10-28"></a>[The catch-up cursor and the "still?" answers (vision item 10, 2026-10-28)](storage/derived.md#the-catch-up-cursor-and-the-still-answers-vision-item-10-2026-10-28)
- <a id="telemetry-ledger-cicadatelemetry"></a>[Telemetry ledger (`~/.cicada/telemetry/`)](storage/derived.md#telemetry-ledger-cicadatelemetry)

### [Git, history and kept reads](storage/git.md)

Read when changing what is committed, by whom, or a read cached on git.

- <a id="git--versioning-and-provenance"></a>[Git — versioning and provenance](storage/git.md#git--versioning-and-provenance)
- <a id="reads-kept-until-their-inputs-move-bank-perf-2026-11-09"></a>[Reads kept until their inputs move (bank-perf, 2026-11-09)](storage/git.md#reads-kept-until-their-inputs-move-bank-perf-2026-11-09)
- <a id="the-followed-accounts-directory-g245-ruling-79-b-owner-2026-11-24"></a>[The followed accounts' directory (G245, ruling 79 (b), owner 2026-11-24)](storage/git.md#the-followed-accounts-directory-g245-ruling-79-b-owner-2026-11-24)
- <a id="the-arrival-joins-state-g245-owner-2026-11-24"></a>[The arrival join's state (G245, owner 2026-11-24)](storage/git.md#the-arrival-joins-state-g245-owner-2026-11-24)

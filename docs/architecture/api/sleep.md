<!-- Part of ../api.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep runs, engines, change counts and banks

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

**The year, day by day (owner 2026-12-22; `sleep_days`).** `GET /sleep/days?end=&weeks=` (53 weeks ending today unless
asked otherwise) answers per day `count`, `sources` (origin to count) and `runs`, only for days with something on them, plus
the window's `sources`, `first` (the earliest day anything is from) and `began` (the day this memory's history starts).
A day is the person's own (`when.local_day`, the machine's zone). A conversation or save counts on the day it is from, by
its `timestamp`; one with no date of its own carries the day it arrived. Episodes Cicada wrote itself (`origin: sleep`)
are left out. `runs` counts consolidations from the `Sleep cycle` commits: a run's saves count up (`batch k of n`), so one
that does not begins another run, and a run across midnight ran on both days. Before `began`, whether Sleep ran is unknown,
never "did not run". Day counts are folded from the header index and kept until an episode changes; the commits are walked
once and then only from the last head on (whole again after a rewritten history). `GET /sleep/days/{day}` adds that day's
consolidations as `/sleep/history` entries (`history`), `known`, and `cost`: `chargedUsd` (the ledger's charges on that
local day, a stopped run's included), `onPlan` and `onThisMac`, and `unpriced` (calls billed by use, answered with no price
on record: the figure is then partial). A plan has no price per call, so none is sent. `GET /sleep/days/{day}/items?origin=`
(repeatable, 20 a page, `X-Total-Count`) is one source's rows as `GET /sleep/episodes` draws them; only the rows sent are
read. ETags over `episodes` and `git_head` (a day adds `telemetry` and `sleep`) and `sleep_days.SHAPE`; the client mapping
is `APIClient.fetchSleepDays` / `fetchSleepDay` / `fetchSleepDayItems` → `SleepYearModel`.
A day never classifies a commit on a click: its entries carry page counts only where every commit of the run is remembered
(`sleep_consolidated.remembered`), else `run.created` and the rest are null and the card's items bring them.
`sleep_days.warm`, started by the year's read, classifies the rest one at a time, newest first, resting four times as long as
it works and waiting while Sleep runs. `sleep_history.rejoin` gives a `sleep_run` ledger row whose commit a hard delete
renamed its commit again (same save number, within 60 s), for the history, a run's detail and its items.

**What one consolidation read and wrote (owner 2026-10-26, the run card).** `GET /sleep/runs/{id}/items` (a run's batch
commits, from its `sleep_run` ledger rows; 404 for an unknown run) and `GET /sleep/history/{commit}/items` (one Sleep
cycle's commit; 404 for a decay, inbox or non-Sleep commit) answer `SleepConsolidated`: `conversations` (id, title,
origin, timestamp), `created` / `updated` pages (id, name, type, `gone`), `questionsRaised` / `questionsSettled` (id,
title, kind, entityId, status), whole `counts` and `truncated` (each list ≤ 2,000). Read from the bank's history — each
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
**An updater asks a reading run for room (ruling 127, G294, 2026-12-25).** `POST /sleep/update/ask {"version"}` answers
`{"state": "go" | "soon" | "wait", "why": null | "ending" | "tried" | "used" | "too_soon" | "off"}`; `POST /sleep/update/done` (it restarted
nothing) answers `{"state": "going_on" | "none"}`. The server's own token only, `local` on a copy, never forwarded.
`GET /sleep/status` gains `updateWaiting` (asked, not stopped yet) and, on a pause whose `reason` is `update`,
`paused.update {goesOn, blocked}`; the compact SSE block's `autoArmed` is true while it goes on by itself. `POST /sleep/cancel`
on such a pause answers `paused` and makes it the person's own. The rules are in `capture-and-sleep/sleep-pauses.md`.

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

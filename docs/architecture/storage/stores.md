<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Backups, backlogs, reminders, groups, traces and the training record

### Backups on another of the person's computers (G282, owner 2026-12-14; `backup`, `backup_store`)

Owner, 14 Dec: "maybe the backup can be a feature, and we can have a backup sync in one of the machines as an option".
Off by default. Settings > Devices, *Back up to another computer*, or `cicada backup on <computer>`: one of the
person's paired computers that runs Cicada (a full device) keeps dated versions of every memory this one holds, a demo
or a copy of another computer's memory excepted. It is apart from live sync: a copy follows the home, a backup keeps
what the home was.

**Who does what.** The backup computer does everything, on the one schedule a copy runs (`backup.start`, a pass every
10 minutes that acts only while the home names it): it asks `GET /backup/device/plan` (bank ids and names, ref names
and commit ids, each memory's purge generation, restores asked for), fetches what its newest version lacks
(`/backup/device/pack`, a git bundle), records the version, runs the keep rule, and reports (`/backup/device/report`:
stamps, counts, sizes; the home keeps it in `$CICADA_HOME/backup/report.json`). A version is due once a day after
05:00 on that computer's clock, or when the person asks (*Back up now*). The home answers only the computer chosen
(`backup.check_device`) and has no route that changes or removes a version there.

**The store** (on the backup computer): `$CICADA_HOME/backup/store/<bank id>/history.git`, a bare repository, and
`versions.json`. A version is the home's refs at one moment under `refs/v/<UTC stamp>/…`, checked with `git fsck`
before its record is written. Git names objects by their content, so damage or a deletion on the home arrives at worst
as one more version; an older one never changes.

**The keep rule** runs there with that computer's own counts (7 daily, 4 weekly, 6 monthly; the home never sends
them): every version of the newest 24 hours (so *Back up now* never takes the place of that morning's), the newest
version of each of the last 7 days that have one, the last 4 ISO weeks, the last 6 months, and always
the newest. It counts versions, not the clock, so a home that is lost or stops sending never ages its last versions
away. What no kept version reaches is pruned.

**Hard delete (ruling 98 (3)).** Emptying Recently Deleted rewrites the home's history (`history_purge`) and, before
its purge counter goes up, keeps the old-to-new commit map and the replaced blob ids (`backup.record_purge`, in the
memory's `$CICADA_HOME/sync/<bank key>/purges/<generation>.json`; ids only). The backup computer sees the counter,
fetches the map and the rewritten history, moves every version taken before it onto the rewritten commits, prunes, and
checks every replaced blob is gone. So the keep rule and the hard delete meet this way: a deleted conversation lives on
in no version, old or new, and the keep rule never has to wait for it to age out. Two exceptions, both said on the
page: a map that would remove more than max(50, 5%) of a version's files is **held**, nothing changed (that is what
damage looks like, and a backup is there to survive it); a version no map reaches (an emptying from before this
feature) is **dropped**, never kept holding what was deleted.

**Restore.** On the home, the person picks a version of the open memory (*Restore…*, or `cicada backup restore
<stamp>`); the backup computer opens that version alone in a scratch repository, checks it, and sends it in 8 MB parts
(`/backup/device/restore/{id}/part/{n}`, then `/done` with its SHA-256). The home checks the hash, makes a new memory
of it (`<name>-restored-<date>`, a new bank id) and checks it again (`git fsck`, the head asked for); the person opens
it when they choose. Nothing is ever written over the memory open now. On the backup computer, `cicada backup restore
<stamp> --to <folder>` writes a plain memory folder, for when the home is gone.

**Not in a version:** what is outside the bank's git (`~/.cicada`: keys and sign-ins, the numbers vault (ruling 55),
Recently Deleted's list, indexes, which rebuild). **Encryption:** versions are plain on the backup computer, as the copy
that computer may already keep. Nothing in the store needs a key: the keep rule and the purge work on commit and blob
ids, so when stage 2 (G281) seals conversations, versions carry the sealed files as they are and the backup computer
never needs the memory's key. Sealing a whole version for a computer that does not open the memory waits for G281's
key and recovery words (slice 5).

### Backlogs (G150)

A project's backlog is memory, not a table in some repository: **one markdown file per item** at
`<bank>/backlog/<project-id>/<item-id>.md`. Frontmatter: `id`, `title` (the brief task), `project`, `status`
(`open | doing | done | dropped`), `triage` (`apply | research | decide`, optional), `paid` (the 💸 flag), `created` /
`updated` (the machine zone's days), `added_by` (`user` | a harness label | `cicada`), `session`, `links: [{kind:
pr|commit|url|doc|entity, ref}]`, `order` (hand-set), and last a `notes: [{at, by, session}]` sidecar. Body:
`## Description` (the reasoning) then `## Notes`, append-only `### <day> · <who>` entries — a status move is itself a
signed note, and a note is edited only through git history; any heading inside a text is demoted so it can never forge
a note. **Never an entity page**: Stage 1 never extracts one, it never decays, and the writer never touches
`entities/`. Ids are `<PREFIX><n>` like G-ids — the project page's `backlog_prefix:`, else the prefix most of its items
share (an imported G-row list continues its sequence), else the name's initials (`Orchard` → `ORC`) — max+1, claimed by
an exclusive create (the backend and every stdio MCP process mint in one folder). **One writer**,
`api/services/backlog.py`, behind every door: REST (`routers/backlog.py` — `GET/POST /projects/{id}/backlog`,
`POST /projects/{id}/backlog/import`, `GET/PATCH /backlog/{project}/{item}`, `POST /backlog/{project}/{item}/notes`;
409 while Sleep runs; each write commits alone as `Backlog update <day>`, `Cicada-Author: user`, trigger
`user/companion_app`, an import as `Backlog import <day>`, `user/backlog_import`), MCP (`cicada_backlog` read;
`cicada_add_backlog_item` and `cicada_add_backlog_note` record — the harness as author and the conversation as
`Cicada-Session:`, refused while Sleep runs and in a demo bank; a remote connection without `sources` is told the
person's own words exist, never shown them), the importer (`backlog_import.py`, `scripts/import-backlog.sh`: G-row
tables and `### G<n>` sections, ids and statuses kept, an id already filed skipped) and the demo. Every text is
scrubbed (writer `backlog`), and an open item whose title matches a new one exactly refuses the new one — one row per
idea, later findings are notes. Both reads ETag over the `backlog` sync component (a stat walk) and `entities`; neither
is a Store domain (`BacklogCache` in the app, like `ProjectsCache`). A note's model and effort are joined to its turn at
read once round 4's per-turn join lands; until then a note names its harness.

### Reminders (G272, ruling 108)

A reminder the person asked for is **one markdown file per item** at `<bank>/reminders/R<n>.md`, frontmatter only,
written by one module (`reminders`) behind every door: the prompt hook's rule, `cicada_remind` (stdio, remote, CLI,
tool door) and the phone's `POST /reminders/{id}/done|drop|later`. Fields: `id`, `what`, `quote` (the person's words
that asked, scrubbed), `due` (UTC ISO, or null: no time said, nothing alerts), `tz`, `state` (`open | done |
dropped`), `repeat` (`daily | weekly`), `holder` (`cicada`, which the phone alerts on, or the assistant that delivers
it itself), `via` (`hook | tool | app`), `made_by` (the commit's author), `harness`, `session`, `client`, `connector`,
`mark` (the hook's message mark, so an agent's typed message is held back), the timestamps and a capped `log` of
changes. Never an entity or a page, never read by Sleep. Ids are `R<n>`, max+1, claimed by an exclusive create. One
item per ask: the hook's item and the same conversation's tool call quoting the same words fill one file. A
repeating one marked done moves to its next time. Provenance is read back, never stored: the quote located as a span
of the person's turn in the session's stored conversation, else relayed, else not yet stored.

**What "this" was (2026-12-21).** `about` (at most 120 characters, scrubbed) and `about_by`: what the asking words
point at, named by the assistant they were said to. `quote` never changes for it. With no `about`, every surface falls
back to the conversation's title (`reminders.conversation_title`), read live and never written into the item, so a
renamed conversation shows its new name and a deleted one takes its title along. It is null when it would add nothing:
not captured yet, a stand-in such as "Claude Code session", or the asking words themselves.

**Schedules (ruling 108, amended 2026-12-15).** `repeat` is also `every`, with `every_minutes` (1 hour to 7 days): a
course of doses. Its end is `until` (inclusive) or `count`; `ends_on_done` makes a repeat stop on the first done ("until
I tell you I've done it"). `anchor` says what the next time follows: `taken` (an interval's default) counts from
`last_done_at`, so a dose done two hours late moves every later one; `clock` (daily and weekly) keeps the slot, and a
done before it skips that occurrence. An occurrence that passed unmarked counts against `count`. Past its end the
item has no next time (listed, never alerted) and the next done closes it ("done, schedule ended"). A length the
person says ("for 7 days") counts from when they asked.

**Read/watch-later taps (slice c).** `reminders/_later.md` (frontmatter `taps: {save_id: {state, at, until?}}`, same
writer, never an item: ids are `R<n>` only) holds what the person did with a save the weekly pick offered: `done`,
`skipped` for 7 days, or `dropped` from the pick. The save itself is never touched. The pick is derived
(`later_pick`, nothing stored): at most 3 saves a week from the last 180 days, later-style folders first, then a hash
of the ISO week and the save's id. It leaves out a video in the person's own watch history since and every tapped
save. Older saves lapse out of the pick and stay in Saved.

### His groups of saves (G260 S5)

His categories of saves ("Food", "Talks", "Flash lighting") are **his decisions, stored as truth in the bank**: never
an entity page, never a project, never derived. Two files under `<bank>/groups/`, **one writer**
(`api/services/saved_groups.py`):

- `groups.yaml`: every group ever made, in the order he made it. `id` (`g-<slug>-<hex>`, fixed at birth: a rename
  never moves it), `name`, `named_by` (`person` once he made or renamed it; Sleep never renames such a group), `made`,
  optional `description`, `technique` (an ingredient's key: a group made from an ingredient points at
  `design/techniques/<key>.md` and leaves that file alone), `was` (his older names), `split_from`, and two tombstones,
  `merged_into` and `deleted`, so a placement that names an old group still resolves. `other` is reserved: Other
  always exists and is never renamed, merged away or deleted.
- `placements.jsonl`: **append-only; no line is ever dropped.** A placement line puts one save in one group
  (`{save, group, by: person|sleep|look, at, op}`); an op line records each of his actions with the group records it
  changed (`before`) and the saves it moved with their state before (`moved`); an undo appends `by: undo` lines that
  restore exactly those states and one `undo` op naming what it took back (`undoes`). Undo is a stack: it takes back
  his newest action not yet undone, and refuses (409) when the app names an older one.

**Reading.** The ledger is read in order: a `person` line sets a save's group and pins it, a `sleep` or `look` line
(S7) moves only a save no `person` line pinned, an undo line restores. Placements hold ids, never names: a merged
group's saves follow `merged_into`; a deleted group's saves are not in a group again (Sleep may sort them later;
nothing he placed is moved into another group). A save with no line is *not in a group yet*. Memoised on both files'
size and mtime (`saved_groups.stamp`), which the saves routes' ETags ride.

**One vocabulary with the ingredients.** `saved_groups.resolve(name)` is the one resolver a name he types goes
through, across groups and looks_mechanism's technique files, with `design_refs.technique_key` normalisation and the
technique files' `aliases`. A new group named like an ingredient points at it under the ingredient's own name, and its
looks that are saves (a look's `entity:`) join it as `sleep` placements, his to move; a rename or split to an
ingredient's name is refused. An ingredient chip on a look takes a group's spelling when one holds the name
(`saved_groups.spelling` in `design_refs.set_taste`).

**Writes** are his clicks only (`routers/saved_groups.py`): `POST /saved/groups` (create), `PATCH
/saved/groups/{id}` (rename), `POST /saved/groups/{id}/merge`, `POST /saved/groups/{id}/split`, `DELETE
/saved/groups/{id}`, `PUT /saved/groups/placements` (move saves, or take them out of any group), `POST
/saved/groups/undo`. Each runs inside the bank's write admission (409 while Sleep holds the pages), is refused in a
demo bank, and commits `groups/` alone as `Groups: <what he did>` with `Cicada-Author: user`, trigger
`user/companion_app`. No model is called anywhere. Sleep's sorting (S7) will write only `sleep` and `look` lines.

**Sleep suggests groups (G260 S6, `api/services/group_suggest.py`).** Derived and disposable, so **not in the bank**:
`$CICADA_HOME/group-suggestions/<bank>.json` holds the one pending suggestion (its groups with a one-line description for
the sorter, an estimated count over every save, two examples and the sample's saves each would hold), whether he asked
Sleep to look again, and when he dismissed or accepted one. It is made by Sleep's tail (`_group_suggest_safely`, after
the look readings, only with a model) when the bank holds ≥ 150 saves and he has no group, or when he asked, and never
twice while one waits; a dismissal waits for him to ask. **The sample** (no model): the saves' local vectors (the
picture's where the index holds one, else the words') clustered by k-means (`image_index.save_vectors`); about 240 saves
from every cluster (about the square root of its size, newest and oldest first) and every source; a save whose words
may be sensitive (`sensitive_text`) is left out before any engine, and the engine layer holds back what is on record
besides. **The engine** is the person's own (`design_reading.engine_for`: a plan first, a scheduled run on a plan only
through ruling 4b's switch, a plan limit a pause, never a metered key nobody chose) and reads words: title, site, the
list or folder, his own words from the reason he gave, the page's description, under one line per cluster. **Looks** go
as pictures, as contact sheets of 48 numbered cells (≤ 1,280 px wide, at most two sheets), only to an engine that takes
pictures and while `CICADA_LOOK_PICTURES` is not off (the ruling of 2026-12-05 for Looks); otherwise by their words.
**What the answer may not be:** a group about people's bodies, looks, health, sexuality or ethnicity (`barred`, applied
to every name and description whatever the prompt said), one under an ingredient's name or another group's (the shared
resolver), a repeat, or Other; its saves wait for Other; each save in at most one group; 4 to 12 groups or none. Logs
carry counts and enums only. **Acceptance** is `saved_groups.create_many`: the groups he left on the sheet (renamed,
merged, removed or added) are made in ONE action (one Undo), `named_by: person`; an ingredient's or taken name is
skipped and named; nothing is placed in any group (S7 sorts).

**Sleep sorts his saves (G260 S7, `api/services/group_sort.py`).** Placements are his ledger's (`groups/placements.jsonl`),
written only through `saved_groups.sort_saves`: ONE action a night (`action: sort`, `by: sleep`, the op line holds each
save's state before and the count), a commit with the model in its `Cicada-Engine`/`Cicada-Author` trailers (trigger
`sleep/group-sort`); inside the lock a save he pinned (his newest line, taking a save out of every group included), a group
that is gone and a save already there are skipped. A sort op is not in `last_op` (his Undo stays his own);
`saved_groups.undo_sort` takes Sleep's newest night back as `undo` lines, only for saves still where Sleep put them.
**Two votes.** *Local* (no model, every exit): centroids per group from his placements and Sleep's word-voted ones
(never a `look` one), in the picture space and the words space, centred on the space's mean, at least 3 seeds; a save is
voted in its picture's space where it has one, else its words'; nearest centroid by cosine ≥ 0.25 and ≥ 0.05 ahead of the
next. *Engine* (words, the person's engine on its small tier, plan first, a plan limit a pause): batches of 100 saves
(≤ 70 a night) as one scrubbed line each against the group list with descriptions: a group tag, `other` or `unsure`; a
Look's picture goes as a contact sheet only to an engine that takes pictures; a save whose words may be sensitive is not
sent. **The rule:** engine sure of a group or of none → `sleep` (a group, or Other); engine unsure and local sure → `look`
(lighter, tried again by the engine later); neither → Other by `sleep`; the engine did not read it → local alone may
place it as `look`, else it waits unplaced. **Nightly:** the unplaced and the `look` ones never read; when his groups
changed (a hash of live ids, names and descriptions kept outside the bank) Sleep's Other is read again too.
**The one question.** When Sleep's Other holds ≥ 10 % of his saves, or a dense cluster of it (≥ 12 saves and ≥ 3 %,
cosine to its centre ≥ 0.5, ≥ 0.35 when Other is over the tenth) sits outside every group, the engine is shown up to 30 of
its saves and may name a group (1 to 4 words, never about bodies, looks, health, sexuality or ethnicity; not a taken name,
an ingredient's, or one he declined). One derived card (`group_question`, outside the bank:
`$CICADA_HOME/group-sorting/<bank>.json`, which also keeps the groups' hash, the saves the engine has not read, the
declined names and when he last answered): *Make it a group* (his own name in the free text) makes the group his and puts
those saves in it as `look` placements, in one Undo (`saved_groups.make_from`); *Not now* is remembered; nothing is
asked again for 14 days, never while a suggestion waits. No engine, no question.

### Activity traces — sealed, outside every bank (G218, ruling 38, 2026-10-23)

What the person did on this Mac, with times, held so "the video I watched at 15:20" is findable later. **Off by
default**; on only after the consent sheet (`trace_store.CONSENT_VERSION`; an older or missing consent is refused).
The app captures (`capture-and-sleep.md`, "Activity traces"); `api/services/trace_store.py` is the **one reader and
writer** of `$CICADA_HOME/traces/`, beside `captures/`:

```
traces/settings.enc                  the person's choices, sealed
traces/timeline/<YYYY-MM-DD>.log     one sealed line per focus span, by the local day it started (ruling 34)
traces/frames/<YYYY-MM-DD>.log       one sealed line per screenshot: when, which app, its recognized text
traces/shots/<YYYY-MM-DD>/<id>.enc   the screenshot itself (downscaled JPEG), sealed
```

- **Never in a bank, never in git, never on the network, never in the telemetry ledger** (not even ids). Time Machine is
  asked to skip the folder and the key (the sticky `com_apple_backup_excludeItem` xattr, set with no subprocess). No
  index is written: search decrypts and scans in memory (`trace_store.search`), so there is nothing derived to leak.
- **Encrypted at rest** (`trace_seal`): AES-256-GCM per record, a fresh 96-bit nonce each, associated data naming the
  record's kind and day (`timeline/<day>`, `shot/<day>/<id>`, `settings`) — a flipped byte, a line moved to another
  day's file or a screenshot renamed to another id fails its tag and is skipped and counted (`unreadable`), never
  guessed. File names carry only dates and random ids.
- **The policy is applied twice** (`trace_policy`, served to the app at `GET /sources/traces/settings`): never recorded
  at all — password managers and credential sheets, the login window and screensaver, Cicada itself (`com.rorosaga.cicada*`),
  the person's excluded apps; the whole moment dropped — a private window, an excluded site; chat and mail
  (`TITLE_OFF_APPS`) keep the app and times only (no title, no screenshot) unless the person turns titles on for that
  app; a URL only from an allowed Chromium browser, scheme + host + path + content keys (`v` on YouTube), the path
  scrubbed; a browser row keeps a title, and a browser screenshot is kept, only beside such a URL (the one case the
  window is known not to be private — Safari's, Firefox's and Arc's private windows cannot be told apart); every title
  and recognized text scrubbed (`episode_scrub`). **The browser list is a floor, never the test** (B3): the app marks
  every app macOS registers to open `https:` links as a browser (`browser: true` on a row or a frame), and the store
  keeps such a row's title, or its screenshot, only beside a verified URL from a browser the person allowed. Turned off or paused, nothing is written (a span reaching into a
  pause is cut at it).
- **Retention** (a sweep on every write, at backend start and hourly — `trace_store.sweep_if_present` in the lifespan
  scheduler — so it holds while traces are off): the timeline 30 days, screenshots and their text 7 days; the person may
  shorten either, never lengthen. A store whose key is gone is cleared (sealed bytes with no key are noise); a key file
  that is refused (below) records nothing and deletes nothing on its own.
- **Forget the last N minutes** (N ≤ 15, `FORGET_MAX_MINUTES`) drops every span reaching into them — read from every
  day file a span could start in, back to `cutoff − MAX_SPAN`, so a span from 23:40 to 00:19 is reached at 00:20 — and
  every screenshot taken in them. **Nothing younger than the forget window ever leaves the store** (review of #456,
  B1): promotion offers the bank only spans that ended at least `PROMOTE_HOLD` (15 min) ago, from the store, past a
  sealed cursor (`promoted_through`), and a day summary waits until its day's last moments are that old — so a forget
  always runs before anything it covers could reach the bank or git. **Wipe** deletes
  the folder, the settings and the key (crypto-shredding: a copy taken before reads as noise) and so turns traces off.
  What was already promoted into the bank (a watched day, a day summary) stays; the sheet says so.
- **What crosses into the bank** (`trace_memory`, only what the person's switches allow, nothing for a demo bank, one
  `user` commit per sync, trigger `capture/traces`). **Redesigned 2026-10-28** (owner's answers to the redesign, Q12;
  ruling 39b amended by the owner the same day, TODO ruling 39):
  - **What you watch and read** (`watch_and_read`, on with traces; reads `youtube_to_watch_history` as its alias):
    ruling 39b generalised from YouTube to every site. A *video page* of a platform the watch history knows
    (`watch_history.watch_url`: YouTube, TikTok) in front ≥ 20 s becomes a watch in the existing watch-history writer
    (`via: traces`, `dwell_s`); *any other page* in front ≥ 30 s over the day (`MIN_READ`) joins that day's **reading
    record** — one episode per local day, `source: reading-history`, `reading-history:<day>`: the cleaned address, its
    title where the store kept one, its site, first seen and minutes in front, longest first, ≤ 300. Calls
    (`CALL_HOSTS`) are not reads. Both are **index-only** (`history_index.kind` → `history` / `reading`), never read by a
    model, never a mention. The reading record is recomputed from the store for each day new pages touched
    (idempotent; the stager skips unchanged words) and at most every 15 min for today (`READING_EVERY`; a finished day at
    once): rewriting it on every sync doubled the promoting sync's p50 (measured, see G218).
  - **Learn from my day** (`learn_from_day`, **off by default**; the old `daily_summary` + `learn_from_summary` are read
    aliases). One **counted digest** per finished local day (`source: traces-day`), written only while the switch is on
    and read by Sleep — the only model read traces get. It names **no window title, no address and no screenshot text**:
    time on the person's own projects, reading (pages and sites), watching (videos, platforms), calls, and everything
    else as app names plus app switches at the busiest hour. **Project time is attributed deterministically**
    (`trace_memory.attribute`) and only to the person's own projects (`project_ownership.is_mine`, ruling 45): a span is
    a project's when its window title names one of the project's folder or repository names as a whole word (from
    `paths:`, `repos:`, `born.repo`, trusted `path`/`repo` sources; ≥ 4 characters, generic names like `src` never),
    its address is that repository on a code host, or its address is at or under a URL the person tied to the project
    as a source (never a proposal). Two projects matching equally leave the span unattributed. The digest is
    `evidence_kind: assistant` and never a mention (`episode_time.UNTIMED_SOURCES`). **Migration:** a settings file from
    before reads `learn_from_day` on only when both old switches were on; an index-only summary (`daily_summary` alone)
    never widens into a model read — it ends, and its written days stay. A PUT of `daily_summary: true` alone changes
    nothing; `daily_summary: false` turns learning off; `learn_from_summary` maps onto `learn_from_day`.
  - **The preview** (`GET /sources/traces/preview?day=`, yesterday by default) is the same function
    (`count_day` → `render_counts`) on one day, with no model — exactly the words Sleep would read, shown before the
    switch is on (`text`, plus the structured `counts` the page draws).
  - **Remove from memory** (`POST /sources/traces/remove-from-memory`, admitted): every belief and progress note whose
    cited episodes are all `traces-day` digests and that is not already superseded or a retraction — closed or not: a
    done happening is born closed (`valid_to = valid_from`) and is exactly what a digest adds (review of #508, B2) — is
    taken back the way a withdrawal takes one back: superseded by a born-closed `retracts` record beside it (origin
    `traces-remove`), an open one closed today, a closed one keeping its dates; **one commit**. Pages are found by their
    bytes naming a digest (page or claims ledger), whichever writer wrote the claim — each file re-read only when
    its size or time moved (on a copy of the owner's 8,028 pages: ~1.5 s once, then ~50 ms). A claim another conversation also
    supports stays. The removal's `[page, record, target, valid_to before]` is kept in the sealed settings (`removals`,
    newest 20) — written **before** any page moves, and with no key (after a Wipe) the removal is **refused, 409**, so
    nothing is ever taken back that could not be undone (B3). **Undo** (`…/remove-from-memory/undo`) gives each claim
    exactly its dates again, only while it is still superseded by that record, as one commit. `GET /sources/traces/added` counts what is
    left and lists the undoable removals. The digests themselves stay: they are what was read.
- **Managing traces by day** (2026-10-28): `GET /sources/traces/day-cards` — one card per kept day, counts, the screens
  connected (`screens`), and the id of the screenshot that stands for the day (`cover`: one taken during the day's
  longest span, the main screen's; else the one nearest the day's middle — chosen, never random), cached per day by the
  files' size and time. `POST /sources/traces/delete` deletes picked spans (with the screenshots taken of them),
  picked screenshots, or a whole day (`all: true`); a deleted span takes every screenshot in its time range with it,
  on every day that range touches (a span across midnight has screenshots filed under the next day); it never touches
  the bank.
- **Every connected screen** (consent sheet 2, `ALL_SCREENS_CONSENT`): a frame may carry `display`/`displays`
  (1-based, ≤ 8, kept only when consistent); `timeline` answers `screens`. **The store refuses a whole-screen frame
  (`display` > 0) from someone on sheet 1** — policy parity with the app (review of #508). A person on sheet 1 keeps
  front-window frames until they agree to the newer sheet; agreeing while recording keeps their pause. **The sheet
  recorded is the one the app displayed:** `POST /sources/traces/on` takes `displayed_version` (the app's own
  constant, `TraceRecorder.sheetVersion`); an app from before sends none and echoes the served version, so 1 is
  recorded; a version above what the store knows is refused.
- **The one-time note** (`reading_notice`): someone upgraded with the YouTube switch on is told once, on the page beside
  the switch, that it now covers every site; only the person clears it (`reading_notice: false`).

**Key custody — interim, an owner ruling pending (G218).** `trace_keys.KeyProvider` is the one seam; `provider()`
returns **`FileKeyProvider`: `$CICADA_HOME/traces.key`, 0600 in the 0700 home, outside `traces/`**, created with
`O_EXCL` (never replaced silently), refused when another account could read it or another user owns it, overwritten
then unlinked on Wipe. On Windows (G187 W5) `provider()` returns `CredentialKeyProvider`, the key in Credential
Manager under the home's hash (a file there keeps no mode bits to refuse). It protects a copy of the store, a backup or a sync folder; it does not protect against a process
running as the person (nor does anything else that process can ask for — the sheet says so). Why not the stronger
options yet, researched 2026-10-23:
- *A Keychain item* binds its access to the reader's code signature. Every developer build re-signs the app, and the
  backend is a Python process that is not the app, so both would raise Keychain prompts (the owner's open question on
  Keychain-via-a-signed-helper, on the credentials rail, is the same problem); a prompt is never raised by a build
  agent, so it cannot be verified here either.
- *A Secure Enclave key* (CryptoKit `SecureEnclave.P256`) never leaves the chip, so a copied `~/.cicada` is useless on
  another Mac — the strongest answer. Python cannot use it: the app would unwrap a data key (ECIES) at launch and hand
  it to the backend over its token channel, the backend holding it in memory only (traces would then be readable only
  while the app runs, which is already when they are made). It needs the signed, stable app identity of G182's
  Developer ID steps.
- **Recommended for the ruling:** the Secure Enclave–wrapped data key with the in-memory hand-off once Developer ID
  signing lands; the file key until then. Only `trace_keys.provider()` changes.

**Doors.** `api/routers/traces.py`: every route 403s a device token ("Traces stay on the Mac that recorded them"); the
remote listener serves only `/mcp` and `/v1`; no MCP tool, no Ask, no CLI reads the store (a test asserts nothing but
`main.py` imports it); search is a POST (the query never reaches an access log); a screenshot is served `no-store` and
only to the app, which asks Touch ID first. `request_limits` bounds `/sources/traces/sync` and `/frames` at 4 MB. A
threat-model page (Recall's lessons → Cicada's answers) is a later slice.

**`sync_state.json` is committed apart, under `cicada` (G183, 2026-12-06).** Every source sync stamps it (`sync_state.record_*`)
and none of them commits, so it stayed dirty until a `git add -A` writer swept it under its own name (on the live bank, 164 of the
207 commits that touch it were Sleep batches, 42 Notes syncs). `git_service.commit_changes_sync` (the one sweep: Sleep's batch,
the feed and Telegram commits) now commits it first, alone, authored `cicada` (`Sync state <date>`, trigger `sync/state`), so
the sweep carries only its own files; the Notes and bookmark sync routes commit their stamp the same way right after writing it.
A poll that only records a skip or an error leaves the stamp for the next sweep (a commit per poll would be noise). A bank with
no git of its own, or a refused commit, leaves it dirty and never fails the writer. **One inbox allocator:**
`inbox_generator._next_inbox_num` (an open, settled or decided number is never reused); `inbox_service`, `inbox_migration`,
`role_people` and `clarification_manager` call it.

**A claim's decay watermark may live in `_claim_watermarks.json` (G171, 2026-12-07).** A decay pass stamps every open
claim's `decayed_through` with the day it charged through (each interval charged once, ruling 1). When a page's claims change
in nothing else, as for a fact already at confidence 0, the page is not written: Stage 5.56 puts the date in this bank-root
file instead (`claim_watermarks`), as `{claim id: (base, through)}`, grouped by `(through, base)` so a night changes a few
group lines. The rule every reader applies: a claim's watermark is `through` while its page still holds `base`; any other
date on the page is the page's own and wins. `reconcile_stage3` (every door), the claim pipeline's load and the line-level
recompute writers (`age_recompute`, `read_on_time_recompute`, `fact_class_pass`) apply it. On a page Stage 5.56 writes for
another claim, a claim whose line would change only its date keeps its line and gets an entry the same way
(`claim_pipeline._hold_watermarks`, 2026-12-07); any other writer that writes the claims as handed out takes the date
back, which retires the entry. Keyed by claim id, so a merge that moves a claim keeps it. The
file is rewritten after each batch from the pages as reconciled, and committed in the decay commit under `cicada` (else
it rides the batch's commit). Losing it costs dates, never a claim: the page's older dates are charged again from there,
capped as live silence always is. Measured on a copy of the live bank: the decay batch wrote 3,037 pages, now 1,381 and
the file (~130 KB, 4,200 entries).

**A page's exact decay state may live in `_decay_held.json`; a claim's confidence too (G171, 2026-12-08).** A decay
change that moves a page's `confidence` by less than the percent it shows, and changes nothing else but
`decayed_through`, does not write the page: `conflict_resolver.apply_changes` (the one writer) records
`{page id: [base confidence, base watermark, confidence, watermark]}` in this bank-root file, one line per page. The rule
every reader gets: while the page holds both base values, it reads as the newer ones. `markdown_parser.parse` applies it
to every entity page it returns (as it folds a claims ledger), so a reader needs no change; `parse(..., held=False)` is
the file as it stands, for the writer alone. A writer that writes the page writes the folded values, which retires the
entry; the next decay pass drops entries that no longer hold. "Same percent" is `decay_held.holdable`: equal under both
roundings the app uses (half up, half to even), and no line a reader compares with between the two values (0.2, 0.39,
0.4, 0.6 and the bank's own archive and question lines), so a reader that sees the file's value answers as the exact one
would. A claim line is held the same way: its `_claim_watermarks.json` entry carries `[id, base confidence, confidence]`
in its group, and applies only while the line holds the base date and the base confidence. A claim id on more than one line
is never held (one entry per id cannot carry two lines' values). Both files are committed in
the decay commit under `cicada`; a held page gets no manifest line, the file gets one. Losing either costs a little
decay, never a page or a claim: the older, higher values are charged again from their older watermark.

### Training record — what Cicada asked its models (G283, ruling 115, 2026-12-21)

`api/services/training_record.py` is the **one reader and writer** of `$CICADA_HOME/training-record/`, so that local models
can be trained on Cicada's own work later. Off by default; `training-record-on` in `$CICADA_HOME` is this computer's switch
(Settings → Privacy & data, `GET`/`PUT`/`DELETE /settings/training-record`, the server's own token only; or
`python -m api.scripts.training_record on|off|status|wipe`). Four stores look alike and are not: the **activity traces**
(G218) are what the person did on their Mac, the **judge log** (ruling 107) is ids and bands, **telemetry** is ids and enums
and stays so.

```
training-record/<bank id>.db    calls(n, id, at, prompt, body) · prompts(id, body) · forgets(id, body); every body sealed
training-record.key             its own key (trace_keys), destroyed by a wipe
```

Files are 0600 in a 0700 folder. **Windows keeps no such modes**: there the seal is what protects a record, and its key is in
Credential Manager, never in a file (`trace_keys.CredentialKeyProvider`, as for the activity traces).

- **What a record holds:** `input` (the messages as the engine was sent them, so after `sensitive_hold`), `output` (content,
  tool calls, its own web searches), `options` (response format, effort, timeout, output cap), `stage`, `shape`, `engine`,
  `connection`, `asked_model`, `model` (the one that wrote the answer), `tokens`, `cost_usd`, `equiv_cost_usd`,
  `duration_ms`, `run` (`cycle_id`, `drain_id`), `about` (ids: `episodes`, `pages`, `questions`, `mention`, named by the
  caller with `training_record.about`), `cicada` (version and commit) and `prompt`: the id of its system text, stored once
  for the thousands of calls that share it, which is the prompt's version. A failed call keeps its facts and no words.
  Embeddings are not recorded: they answer no words.
- **Where it is taken:** `providers.resolve_llm_fn`, the one door (`test_sensitive_hold` fails on any other way to a model),
  for every engine: a key, a plan, a command line tool, a local model; each attempt is a record. The one session outside that
  door, Cicada's own agent (`harness_agent`), keeps its brief, the calls it chose and its answer, **never what a call
  returned**.
- **It never costs a call anything.** The seam hands over references; one thread packs, seals (AES-256-GCM, bound to the
  record's id) and writes. A failure is swallowed and counted (`missed`); 256 calls or 64 MB waiting is the most it holds.
- **Full:** 2 GB for the folder, or under 2 GB of free disk. It stops, keeps what it has and `status()` says `full` or
  `disk`. It never drops the oldest by itself.
- **Measured** (2026-12-21, a scratch bank, 14 made-up conversations of four short turns, one real Sleep on the Claude plan
  at haiku): 126 calls, 340 KB, about 2.7 KB a call; four Asks, 11 calls, 53 KB, about 13 KB an Ask. A call reading a real
  chunk of 3,000 different words takes 16 KB. At the owner's 1,000 calls on a usual day that is an estimate of 3 to 6 MB a
  day, so the limit is about a year; a day of 3,000 calls, three times that. The call itself is not slower: 13 ms at the seam
  with it on and with it off (the check for what may be sensitive). The thread spends 13 ms of processor time on a call,
  1.6 s of that Sleep's 622. A delete over 440 records took 0.3 s. One conversation of that Sleep
  hard-deleted: none of its words left, and only 3 of 137 records, because the made-up conversations repeat each other's
  sentences. A chat that repeats text common to many takes many records with it.
- **Deletes reach it at once**, not after the 30 days of Recently Deleted (`forget`; a restore does not bring records back).
  Callers: `recently_deleted.delete` (the conversation's words, and every line a forget took out of the bank, read from its
  own commit), `hard_delete.outside`, `sensitive_flags.remove_episode` (the values taken out), `bank_trash.trash` and a copy
  whose home emptied Recently Deleted (the bank's whole file). A record goes whole when it names a removed conversation,
  page or fact, holds a removed value, or repeats six words in a row of removed text, or a whole shorter line with a number in
  it. Six words that stand in Cicada's own source do not count, so a prompt pasted into a chat does not empty the record. The
  job is stored sealed beside the records before the Delete answers and done by the thread; a restart finishes it, a read
  finishes it first, and a call that was open during the Delete is checked when it ends. With the key gone, the file goes.
- **Limits, said plainly:** a paraphrase that repeats no six words and was made by a call that names neither the
  conversation nor its page stays. A reply already sent to a provider is theirs. Time Machine is asked to skip the folder; a
  copy the person makes themselves is theirs, and without the key it is noise.
- **What became of an answer** (`training_outcomes`, slice 2) is **derived when asked for and stored nowhere**, so it cannot
  go stale and a delete has nothing more to reach. `Outcomes(memory_path, records).of(record)` answers
  `[{of, ref, outcome, by, at}]`: `kept`, `corrected`, `undone`, `retracted`, `answered_differently`, plus `changed` (a later
  statement replaced it; it was right when said) and `answered` (no choice to compare). `by` is `person`, `sleep`, `agent` or
  nothing: **`kept` by nobody only means no one has objected**. Read from: the claims ledger (an extraction's sentences are
  matched by their words and conversation; a value check names its claims), the feedback rows (G113) for a question, the
  person's same and different answers for a pair, and git for a page's text (`edited` lines and `Undoes:`), judged only
  until the same step wrote the page again. No label: Ask, skills, a call with no id, a question while telemetry is off.
- **Taking it out** (`python -m api.scripts.export_training_record OUT_DIR`, slice 4): `<step>/train.jsonl` and `test.jsonl`,
  one `{messages, step, written_by, engine, at, prompt_version, outcome, labels, …}` a line, split **by time** (the newest
  tenth is the test set). `--model`, `--not-model`, `--step` and `--outcome` choose; `--traces` adds a file of
  OpenTelemetry-style spans (`gen_ai.*`). By hand only, no route and no tool; 0600; refused inside a memory, Cicada's own
  folder, a git checkout or a folder with something in it. The files are in the clear and **a delete in Cicada does not
  reach them**, which the command says.
- **No backfill.** No past prompt exists. What could be rebuilt: Stage 1's inputs (the conversations, cut as today's code
  cuts them) and, from the bank's git history, the pages before and after each Sleep commit with the model in its trailer.
  Not the exact prompts, the judges' answers, or anything Ask said.
- **Terms.** Some providers restrict training a model on what their models wrote. `model` and `engine` are on every record so
  that an export can leave a provider out; whether one should is not decided here.

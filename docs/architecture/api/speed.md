<!-- Part of ../api.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Speed: caching, ETags, polls and a stuck backend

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

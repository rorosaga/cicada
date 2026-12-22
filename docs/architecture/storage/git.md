<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Git, history and kept reads

### Git — versioning and provenance

**The commit-graph (owner via the coordinator, 2026-10-29; `git_service.write_commit_graph_sync`).** Sleep's
engine-free tail ends by rewriting git's own `.git/objects/info/commit-graph` with changed-path Bloom filters
(`git commit-graph write --reachable --changed-paths`, `_commit_graph_safely`), on every exit path, under the bank's
git write lock (`commit-graph` is a `WRITE_SUBCOMMANDS` member, not a tree writer). It is a git-internal derived file:
never tracked, never a commit, rebuilt from the history at any time, ignored by git when missing or stale, and a
failure only logs. Every path-limited history read uses it — the History tab, `entity_history`, the provenance strip.
On an owner-scale bank copy (8.0k pages, 1.6k commits; 17 pages × 6): History tab p95 224 → 128 ms (p50 137 → 48),
`entity_history` p95 203 → 105 ms, `entity_commit_authors` p95 174 → 75 ms; the first write 423 ms, a rewrite with
nothing new 24 ms.

Every Sleep cycle commits with a **machine-parseable message**:

```
Sleep cycle 2026-03-20

entities/recruiting-thread.md: updated (source: ep_2026-03-20_002, trigger: sleep/extraction)
nudges/nudge_005.md: resolved (trigger: user/companion_app)

Cicada-Author: gpt-5.4-mini
Cicada-Engine: claude-cli
Cicada-Session: <id>
```

**Git's author field is not provenance (G203, 2026-10-22).** A bank commits under whatever identity git is configured
with, and the half nobody configured is the neutral `Cicada` / `cicada@localhost` that `ensure_commit_identity_sync` sets in
the bank whenever it becomes active (never a guess from the account; `headless.md`, "Commits with no git identity"). Who wrote a change is read only from the
trailers. Every reader of a bank's history today takes the trailers and none takes `%an`/`%ae`: the page history and
blame (`git_service._parse_authors`, `page_blame`, G198), the contributors view and its calendar
(`get_contributors`, `consumption_stats`), claim recovery (`claim_recovery`, `%(trailers:key=Cicada-Author)`), the
coexist reopen and the Sleep page's history. Seen 2026-10-22 on a scratch bank where every commit's git author was the
neutral one: blame named `verify` accepted by `user`, contributors listed `cicada`, `user`, `verify` and the model, and
history named `claude-haiku-*`. The one `%an` reader, `repo_context` (and the app's `GitRunner`), reads a declared
workspace repo, never a bank.

**Triggers:** `sleep/extraction`, `sleep/promotion`, `sleep/conflict_resolution`, `sleep/decay`,
`sleep/state`, `sleep/expiry`, `sleep/followup`, `sleep/source-links`, `maintenance/source-links`, `sleep/site-check`, `capture/calendar`, `capture/tab-groups`, `capture/contacts`, `nudge/resolved`, `clarification/resolved`, `user/manual_edit`,
`user/companion_app` (also the Projects page's writes, G141 — `Project update <date>`,
`Cicada-Author: user` — and the Backlog section's, `Backlog update <date>`), `user/backlog_import` (G150's
importer),
`mcp/<harness>` (a local agent's write), `remote/<harness>` (a remote connector's write, G135),
`inbox/page_edit/resolved:apply|dismiss` (the person's answer to an agent's proposed page edit, G198), `sleep/web-check`
(the web check's settles, `Web check <date>` under the model, TODO ruling 27; an agent's is `mcp/<harness>`) and
`inbox/web-check/undone` (the person's undo, `Web check undone <date>`, `Cicada-Author: user`).

**A page edit's commit (G198).** `Page edit <date>` (or `Page edit proposed <date>` for an inbox proposal), the manifest
line `entities/<id>.md: edited (trigger: …)`, then a paragraph with the agent's `Reason: <one line>` and one
`Evidence: <episode> <start>-<end> <kind> <hash>` line per located quote (spans, never words), then the trailers. A reason is
collapsed to one line, so it can never open a trailer. An applied proposal names the agent first and `user` second
(`Cicada-Author:` twice — who wrote the words, who accepted them) and says `Accepted by the person in the inbox.`;
`_build_description` appends the reason to the history row. **Blame** (`page_blame`, `GET /entities/{id}/blame`): one
`git blame --porcelain` over the prose lines (frontmatter and claims fence left out) and one `git log --no-walk` over the
commits it names give, per `##` section (an Article's `###` sections apart), each contributor's line count, last change and
commits, and per commit its author, kind, trigger, reason and `accepted_by`; heading and blank lines count to no one, an
uncommitted line is `uncommitted`, never guessed. Blame walks the page's whole history (0.6 s at 600 commits, 1.9 s at
2,000 on a 600 KB page, review round 1), so it is kept per (bank, page, the newest commit touching the page, mtime, size)
in the process — a commit elsewhere does not empty it — with one computation in flight per key; a request waits ≤ 0.5 s
(shielded) and is otherwise answered `pending: true`, which the app never draws (it keeps its last copy and asks again,
a few times); every git call has a deadline (30 s, the process killed past it), and a failure is never cached. Never
stored.

**Three trailer families, all inert to entity-line parsing — extend them, don't break them:**

- **`Cicada-Author:`** — *which agent authored this*. A model id for agent writes, **a harness
  label** (`claude-code`, `claude-web`, `chatgpt`, …; `agent` when none was sent) for a write that
  arrived through MCP, where the model is not disclosed (G135; the trailer never names a model — since round 4 it is joined at read from the captured
  turn), the
  literal **`user`** for manual/companion-app writes, **`unknown`** for legacy untrailered commits,
  and **`cicada`** for system maintenance with no model and no user in the loop (the one-shot
  migrations, the split-out decay commit, the `State snapshot` commit, the `Expiry` and `Follow-ups` commits, the `Recover dropped claims` commit). Built by
  `git_service.build_commit_message(...)`, parsed by `_parse_authors`.
  `git_service.author_identity` buckets a harness label (and `agent`) as kind `harness`, which the app
  names and marks as that app; the pre-G135 `mcp-agentic-write` claim placeholder reads as `agent`
  through `canonical_author`, never rewritten (F2-back R-B9, R-B10). A read whose body carries an
  author kind folds `git_service.AUTHOR_SHAPE` into its ETag; bump it when the buckets move.
  Powers `GET /contributors`: one `git log --name-only --root --no-renames --no-show-signature` over the whole history (a `diff-tree` per
  commit cost ~18 s at 1,043 commits and ran again on every commit, the ETag being HEAD; 2026-10-16).
  **An agent's commit carries only the agent's change** (owner 2026-10-16, from the backend
  hunt): every door that runs a mutating tool — the stdio MCP server, the tool door (`/tools/call`), the CLI's in-process
  mirrors — snapshots the bank's dirty pages first (`agent_commits.setting_apart`, `git_service.snapshot_dirty_sync`),
  and `agent_commits.commit_write` (and the agent's web-check settle) then commits an edit that was already on a path
  it takes apart, first, as `Uncommitted edit kept apart <date>` with no author (`commit_touched_sync`, trigger
  `agent/kept-apart`), the way the inbox routes do; a path the agent did not change keeps its edit uncommitted.
- **`Cicada-Engine:`** — exactly one per main commit (`claude-cli|ollama|litellm`), **omitted
  entirely rather than guessed** when no LLM ran. Read back via git's own
  `%(trailers:key=…,valueonly)` directive, not a Python parse of `%b` — pulling the whole body to
  extract one line grew the endpoint from 787 B to 378 KB for 8 commits on the live bank.
- **`Cicada-Session:`** — one line per distinct conversation consolidated, capped at
  `MAX_SESSION_TRAILERS` (50) by the call site, not the builder. User-action commits stay
  session-less.

**Event write ownership (G183(b), checked 2026-10-06).** The follow-up resolver commits the retired inbox item,
the event page and any companion-note episode as `user`; `_state.md` follows in its own `cicada` commit.
No current event write, whether from the person or an agent, can merge into an open item:
`claim_reconciler.reconcile_events` emits only divergence nudges, which `write_claim_nudges` always writes
as new files; only conflict nudges merge. `test_followup_manifest.py` covers person answers and agent-over-person
milestone divergence, verifying owned paths, author trailers, unchanged conflicts and clean trees after commits.
The historical missing-merged-conflict report is not reproducible on any current event path. Revisit the progress
helper's created-name manifest if event reconciliation starts emitting a mergeable kind, or divergence items
start merging into open items.

**G85 — decay gets its own `cicada`-authored commit.** Temporal decay runs over entities a cycle
never referenced: no LLM, no source episode, pure arithmetic. Folding it into the main commit
stamped it with whichever model happened to run Stage 1/2, inflating that model's contributor counts
for work it never did. `_finalize` splits `sleep/decay` entity lines into their own commit —
`Sleep cycle <date> (decay)`, `Cicada-Author: cicada` — committed *before* the main commit so the
main commit's `git status` scan never sees them. A split that can't happen degrades back to the old
behavior rather than aborting the cycle. **Known asymmetry, disclosed not fixed:** the split is
path-granular, not hunk-granular, so a subject that is both decay-eligible and claim-touched in the
same cycle lands whole in the `cicada` commit. Narrow in practice; fixing it needs hunk-level
staging.

**A drain's commits.** Each batch is one `Sleep cycle <date> (batch k of n)` commit (k counts batches actually run, n is
recomputed from what is still waiting, so skipped ids shrink it; a lone batch keeps the plain subject — `_cycle_kind` reads
only a trailing `(decay)`). Its manifest lists only that batch's episodes, `Cicada-Session:` only that batch's
conversations (batch size ≤ 50 keeps every one), `Cicada-Author:` the models that batch used. The `(decay)` commit exists
once, in the last batch, before its main commit.

**One git writer per bank (F2-back R-B1 … R-B4).** Every mutating git command — `git_service`'s
commits, a `_run_git` write, the one-shot migrations, the expiry restore — runs in a worker thread
under one re-entrant lock per resolved bank path, so tasks, threads and `asyncio.run` bridges queue
instead of colliding on `index.lock`. **Across processes (G266):** the outermost hold also takes an
`flock` on `<gitdir>/cicada-writer.lock` (`git_service.BankWriteLock`; a worktree's own git dir), so
every process that commits through `git_service` is serialized on the bank: the backend, the stdio
MCP server, the `cicada` CLI (the same tool bodies), repair, sweep and backfill scripts
(`api/scripts/`, `scripts/`), and bench runs. The holder writes its pid there; a waiter past 10 s logs
it. The kernel drops an flock when its holder dies, so a killed writer never blocks the bank (on Windows the
same lock is `oslock`'s `LockFileEx`: [`headless.md`](../headless.md), "Windows"); a bank
with no `.git` yet takes the file lock on its first hold after `git init`. It costs about 40 µs a
hold (a 3,000-page bank: a 1,000-page batch commit about 300 ms and a one-page commit about 70 ms,
the same before and after). Outside it: `install.sh`'s first commit (before any backend runs), bench
seeds of their own throwaway banks, and a terminal's `git`; git's own `index.lock` stays the guard
there, and only its `File exists` refusal is retried (five tries, the lock never deleted). **Lock
order:** write admission, then `page_lock`, then this lock, then `episode_lock`; a thread holding it
that asks for admission or the page lock for the first time is the order reversed (a cross-process
deadlock now), which `git_service.lock_order_violation` logs once in production and fails in the
suite. Reads pass `GIT_OPTIONAL_LOCKS=0`, and `test_git_write_lock.py` refuses a git write spawned
anywhere else in `api/`, `mcp/` or `scripts/`.
A folder, paper or Wispr commit that still fails keeps its paths in `cicada-pending-commits.json`
in the bank's own git dir (a worktree's, never the shared common dir), says so on its channel, and
lands on that writer's next run — or at the start of the next Sleep cycle, before any stage writes —
under its own author (R-B5).

**A git command never outgrows its argv (G181, 2026-11-24).** A Sleep commit's message has one manifest line per
file (~90 bytes), and a path-scoped commit also names every path: ~1,500 pages pass Linux's one-argument limit
(`MAX_ARG_STRLEN`, 128 KiB) and ~9,000 pass macOS's argv-plus-environment limit (1 MiB). `git_service` keeps what
`_spawn` is handed under `ARG_BYTES_MAX` (96 KiB one argument) and `ARGV_BYTES_MAX` (256 KiB whole argv, each string's
bytes + NUL + pointer): a command inside them is spawned exactly as before; one past them is rewritten by `_fitted`
into the same single git command with the message in `-F <file>` (the bytes `-m` carries and its final newline: the
commit object is identical, a test pins it) and the trailing `-- <paths>` in `--pathspec-from-file=<file>
--pathspec-file-nul` (`add`, `commit`, `reset`, `restore`, `rm`, `checkout`; git 2.25), so a refusal leaves the index as
the argv form does and a path-scoped commit still commits only its paths. The files live in a private folder outside
the bank, removed on the way out. A read listing too many paths (`ls-files`, `ls-tree`, `status`) runs in pieces and
joins them (an entry listed once). The same rewrite covers `commit-tree` in the kept-apart and capture commits. An error
names a long argument by its first 200 characters and its length, never whole. The message itself is unchanged
(`build_commit_message`), so every `git log` reader, `_note_commit` and blame see what they always saw.

**One page writer at a time (audit 2026-10-05 P1-2).** A claim write is read → reconcile → write; atomic replacement
keeps one write whole but not two (both reported `written`, one survived). `page_lock.page_lock(bank)` — the same
cross-process, re-entrant `flock` as `episode_lock` (`episode_ids.dir_lock`), on the bank directory itself — is held
by `agentic_write.write_claim`/`retract_claim`, `progress`'s event writers, `fact_sources`' source writers and
`paper_metadata`'s page updates, the dedup sweep's merges (each across its commit), the app's decay-class and
repo-link rewrites, the person's source routes (add, change, remove, cadence, ask: one section from the read through the
commit, so a removal by index forgets the entry it removed), the Contacts sync's page write (re-reading what the person
removed), the inbox's normalization answer (its covered pages, `_predicates.yaml` — written atomically — and
the item, re-read under the lock, through its own `user` commit, inside the answer's write admission and with git's
write lock held throughout; G98/G115), and by the MCP's page-writing tools (`write_claim`, `retract_claim`, `note_progress`,
`add_source`, `change_source`, `record_check`, `record_read`, `edit_page` (G198; its inbox answers are posted after the
lock is released), and `record_watch` around its record) across the write
**and its commit**. Nothing waits on a network call under it: such a tool asks Sleep before it takes the lock and
reuses the answer, and `record_watch`'s link save and queue credit stay outside. Some holders are `async` routes and
the inbox's follow-up resolver, which wait on the event loop — one page operation is milliseconds. **Order:** the write
admission (below), then the page lock, then the git write lock (inside the commit), then `episode_lock` — never the
reverse. **Not under it yet:**
Sleep's own page writes (they run inside the write window, which every guarded writer now waits out or refuses) and
the inbox's other resolvers.
**Write admission (G183):** the window guards are an admission, not a bare check. `write_admission` is one per-bank
admission: an in-process count of holders plus an `flock` (`LOCK_SH` per holder) always on
`$CICADA_HOME/sleep/<bank>/admission.lock` (outside the bank — the bank's stable identity, so scaffolding git under a
live holder does not move admission) and also on the bank's `.git` path when it has one (nothing created, a different
inode from the page lock's; processes that do not share `CICADA_HOME` still meet on a git bank), so the stdio MCP
server, another process, is admitted too. A lock that exists but cannot be opened **fails closed**: the writer gets
`AdmissionUnavailable`, and Sleep does not open its window. A guarded writer asks `is_writing()` only once it holds
admission and keeps the hold through its page writes and its own commit: synchronous code in a worker thread uses
`admitted()` (refuses with the writer's own 409 or sentence) or `shared()` + `holding()` (a writer whose answer changes
shape: folder and Wispr Flow syncs, skill pages, the stdio MCP tools whose in-window write stays uncommitted for
Sleep); **async code uses `run_admitted()` / `route()`**, which runs the transaction on the *writer loop* — one
long-lived loop in a daemon thread, in a copy of the caller's context — with the flock taken off any loop: neither a
cancelled request nor its loop's teardown cancels the transaction, so its hold lasts until its threadpool workers and
its commit are done; a hold that lands after its waiter is gone releases itself in the worker thread (no callback on a
loop that may be closed); the backend's shutdown drains live transactions (30 s) before the process goes; and no
request loop waits on a flock (a lint keeps `shared()`/`admitted()` out of every `async def`). Sleep **sets its flag first, then waits** (`wait_for_writers`, off the loop): every writer that saw the window
shut took its hold before the flag, so it finishes its write and commit before Sleep reads a page, and every later one
sees the flag and refuses. The flip runs at the run's start, at a drain batch's Stage 2 and at the tail; closing the
window takes nothing. The wait is **bounded and honest**: logged past 5 s; past 60 s (or with an unopenable lock) it
answers False and **Sleep reads and writes nothing** — at a batch's Stage 2 the drain stops as a `busy` pause (the
batch's conversations wait, the frozen work is kept for Continue; a scheduled run's `busy` pause is the schedule's to
replace), at the run's start nothing is flushed or read, and the tail is skipped. A timed-out wait is never treated as
an open window. **No admission spans a model call or a network fetch:** the dedup sweep takes it per merge (before the
page lock, through the commit or the put-back, `may_write` asked once inside; only a stale answer before each judge
call); an inbox conflict answer synthesizes its prose before admission and, admitted, re-plans on the page as it is
then, using the prose only if every input it was made for is unchanged — the item, the pick, the entity, the
planned body, the answer sentence, the date (else the dedup-guarded fallback); a link save
(`POST /sources/save`, `cicada_save_url`, a remote `cicada_record_watch`'s save, the reading ask's save) fetches with
no hold (`media_ingestor.prepare_one`) and writes and commits inside one (`write_prepared`, the index checked again) —
refused (409, nothing written) when Sleep holds the pages, since a page written inside the window could ride the
batch commit under Sleep's author; a stdio save the backend refused is never written directly behind its back. The
remote runtime resolves the bank once per call and admits, gates, writes and commits that one bank; a backend POST it makes (an inbox answer) names that bank in
`X-Cicada-Bank`, so the backend refuses it — nothing written — if the active bank moved meanwhile. An admitted
backend transaction is admitted on the request's pinned bank (G177 `bank_binding`; `route()` pins a call made
outside a request) and its context — the pin — rides onto the writer loop, so the admission, every write and the
commit name one bank even if the person switches mid-transaction; admitting any other bank is refused
(`WrongBank`, fail closed). **Disclosed
exceptions (still probes or unadmitted):** `enrich-links` and `verify-sites` refuse up front only — once started they
keep writing and committing after a window opens, and `verify-sites` writes frontmatter it parsed before its fetch, so
it can overwrite an edit made meanwhile; the person's paper-details run checks before each request and before writing
a response and stops, but the pages it wrote before the window stay uncommitted until its end commit and can ride a
batch commit; batch intake (upload, RSS, bookmarks, Safari tabs, feed polls, connector syncs, Telegram saves) creates
new media pages between fetches without admission, so a page written inside a window can ride a batch commit; the
one-shot bank migrations at boot and activation are not admitted (activation is refused only during a person-started
drain), except the predicate-fold clean-up (`dedup_normalization_items`, G98/G115), an admitted transaction that defers
with no marker while Sleep holds the pages. Inside a
window a stdio agent's claim still writes and rides the batch commit (in-window attribution is a DECIDE); Sleep's own
stages take no page lock. `GET /state`'s refresh of `_state.md` (a cursor that commits alone) runs inside admission
and is skipped while Sleep holds the pages — the file is served as it is, and the run's tail refreshes it.
`test_write_admission_sites.py` is the inventory: every non-GET route, every GET whose code names a write, every
MCP tool and every bank migration `run_bank_migrations` runs is classified (admitted, held, per-write, probe, intake,
capture, registry, outside, sleep, banks, migration, none) with its reason, and the admitted ones are checked to take
admission in their code.

**Entity-level history is one `git log` over the page** (`git_service.entity_history`, newest first, bounded
by `MAX_PROVENANCE_COMMITS`): every commit that touched it, enriched with parsed commit metadata — the same commits
the provenance strip counts. It replaced `git blame` plus one `git log -1` per surviving commit (1.0–1.7 s on a
3,500–6,000-claim page, ~30 ms now; `benchmarks/scale`). Past the cap nothing the page still shows is lost:
every commit whose lines survive (the creation row and its conversation) is added after the window from
`git blame --incremental` and one batched `git log`, `EntityResponse.history_truncated` says older touches were
left out, and `GET /entities/{id}/history?skip=N` reads them (review round 1). That blame diffs every revision it walks
back through — 2.3 s on a synthetic owner page with 520 commits of a 5 MB file, paid by the card and its History tab on
every open — so its answer is kept per (bank, page, newest touching commit, file mtime and size) in the process, and a
request waits for it at most `_SURVIVORS_WAIT_S` (0.5 s): past that the window is served while the blame finishes in the
background for the next open (owner page, 2026-10-14). Repo-level history uses `git log`. **No changelog in frontmatter** — git handles all history, zero storage
overhead, no growing fields.

---

**Current beliefs and historical events (G118/G93, 2026-10-07).**
`claims.is_current(claim, now=day)` is the shared read predicate for claim objects
and index payloads, using the machine-local day shared by claim writers and
conditional-response caches: any `valid_to` or successor means closed, including a
born-closed happening. A future start is not current; stated ends are inclusive
and reads stop presenting them as current even before the next expiry commit.
The stated-end parser is shared with `claim_expiry`; milestone targets are not
expiry dates. History remains in markdown, FTS and provenance. Search keeps
closure metadata and sorts current claims first; closed events keep their day
and state and render as past events or earlier states. Episode citations keep
unsuperseded events visible (`current: true` means no obsolete-belief styling
on that wire contract); a successor marks an earlier event state. Vector claim reads recheck the candidate page,
so a stale vector cannot resurrect a closed claim or a deleted page. The FTS
schema version is 5 (stated-end metadata); the cache rebuilds automatically.
FTS candidate claims use a single read snapshot of payload and document stamp.
Matching `(mtime_ns, size)` stamps avoid reparsing on every keystroke; changed
or missing pages are rechecked against markdown once per request, so a rebuilding
or stale index cannot label an already closed claim as current.
The claim-list endpoint, transclusion and graph claim projections share the
same currentness predicate rather than maintaining separate open-window tests.
The paper card applies it to both personal reasons and external context too.

**Time-dependent projection lag.** Read-time claim checks and provenance ETags
use the writers' machine-local day. The persisted graph edges, graph observer
overlay cache and vector membership evaluate starts and stated ends when built:
time alone may leave them behind until the next Sleep or sync (normally at most
one Sleep). A paused Sleep delays that refresh. Read-time vector checks still
exclude expired results, but cannot add a previously future claim until sync.
The graph's Store-domain ETag remains tied to its existing version vector.

**`read_asked` (ruling 62, 2026-11-04).** On a bare save's episode: `{why, at}`, written once by `history_index.wake` when the
person talked about it (`said-the-link`, `said-the-title`, `page-mentioned`). It takes the episode out of the `saved` kind for
good, so its one real read happens once and says why. Since ruling 80 it is also stamped on a save still **waiting** for tonight (no flip
needed: it moves ahead of every other save at the freeze, `saved_order`), and `turn_released_on` (`YYYY-MM-DD`) records the local day a
save left the pile (`history_index.take_turns`), kept when a night puts it back; `processed_by: no-words` marks a title and a link with
nothing to read, and `processed_by: kept` one that holds words and is read only once the person talks about it. A save's page keeps `decay_class: evergreen` and stays quiet
(`quiet_pages`) until a conversation or the person's words reach it; being indexed writes nothing on it.

**Source rows tell the truth (sources-truth, 2026-11-06).** `files` on `GET /sources/channels` counts the media pages the person saved as a link or file (`source_overview.files_media_count`: no origin or `saved-link`, not hidden) — the set the Files & links page and overview card list — never every `url_index` entry, so a saved-list post, bookmark, pin, feed item or a folder's paper never makes it Connected. A `cicada_record_saved_list` read whose every row was not a post of that site is recorded `failed`, not `read`. Every saved-list platform's origin is named by an overview row (a test pins it).

**Failures speak plainly, with a code (sources-truth, 2026-11-06).** A failed connector sync is recorded as plain words with what to do (never an exception's name or message; `connectors.base.describe_failure`) and a typed code beside it in `sync_state` (`last_error_kind`: `sign-in`, `rate`, `network`, `server`, `other`), served as `lastErrorCode` on `GET /sources/channels`. A 403 is a `rate` limit when it carries the limit signals (`x-ratelimit-remaining: 0`, `retry-after`) and a 429 always is; any other 401/403 is `sign-in`. The app says "Needs sign-in" by the code (`SourceCatalog.refusesAccount`), and falls back to reading the sentence only for a line written before codes. An empty saved/YouTube/Substack list is recorded with `items: []` as a read of an empty list; `failed` is for a page the agent could not read.

**A listing never lacks a file that is there (2026-12-22).** `bank_index._files` answers from what the call itself held or
parsed, never from the shared cache alone: another thread's `invalidate`, or a file rewritten under the parse, no longer
shortens it; such an answer is kept nowhere. Tests: `test_bank_index_whole_listing.py`. **A cold folder is parsed by one caller at a time (speed, 2026-11-06).** `bank_index._files` takes a per-folder guard when
more than 32 files need parsing, then re-checks what is still missing: the launch warm-ups and the app's first requests
list the same folders at once and each used to parse every file (9,000-page memory, backend just started: first `/status`
22 → 12 s, first `/graph` 45 → 35 s, the first ten requests 103 → 80 s). What remains cold is the page headers' own
parse (~10 s alone) and `graph_edges.yaml` (~64,000 edges, ~4 s).

**Start-up warm-ups run staged (speed, 2026-11-06; on top of the per-folder guard).** `api/main.py`'s `_staged_warm` reads the
page and conversation headers first, alone, and only then starts the search model and index (G136), the sensitive hold
(G235) and the question order (ruling 70). Backend just started on a 9,000-page memory, first requests in order: `/status`
12 → 6 s, `/graph` 35 → 22 s (under the app's 30 s refresh timeout; it was 45 s before the guard), ten requests 103 → 80
(guard) → 62 s. The app shows its disk snapshot (`Store.hydrate`) meanwhile; what is left cold is the headers' parse
(~10 s) and `graph_edges.yaml` (~4 s).

### Reads kept until their inputs move (bank-perf, 2026-11-09)

Process-local, disposable, never a second source of truth: `GET /entities/{id}/claims` and `/provenance` keep the
last answer per page, valid while `entities/` and `episodes/` (and, for provenance, the git head and the day) stand —
the same stamp the provenance ETag already used; `session_stats._group` (conversation groups) is kept by
`bank_index.derived_over` per state of `episodes/` + `entities/`, and its pages' half (each page's source episodes and
the sessions its claims were written in, `session_stats._entity_links`) per state of `entities/` alone, so a captured
turn regroups without parsing any page's claims (2026-12-04: a `_state.md` rebuild under capture churn 1.7 → 0.5 s,
`/state` 1.5–3.4 → 0.5–0.9 s on an 8,800-file bank); `git_service.head_memo` keeps a whole-history
`git log` walk per git head (`top_written_entities`, `consumption_stats._commit_days`); `telemetry.read_events`
parses each ledger once and then only the bytes appended (a shorter file or changed first bytes re-reads it from the
top; a line still being written waits for its newline); `state_dictionary.refresh` lists each folder once
(`shared_scans`); `graph_builder._read_page` keeps, per page file at its stamp, what the graph reads of the page (its
summary, content hash, and per claim only the validity window, observer, context, predicate, object and id, plus
`quiet_pages.claim_marks`), asking again on every build whether each fact is current today and whether a cited episode
is a conversation, so a rebuild after one page changed parses that page alone (2026-12-04: 4.3 → 1.9 s on a 4,700-page
bank; the parsed claims themselves, ~3.6 KB each, are not kept). None changes a wire shape. Not done: paging `/claims` (the entity card groups and counts contested
keys over every claim, so a first-N page would need the card changed too), and the whole-bank payloads (`/graph`
14.9 MB, `/sleep/episodes` 5.8 MB, `/sources` 4.0 MB — already compressed on the wire).

### The followed accounts' directory (G245, ruling 79 (b), owner 2026-11-24)

`$CICADA_HOME/people/<bank>/follows-<site>.json` (`follows_people`; today `follows-x.json`): the accounts the person follows,
beside `linkedin-connections.json` and `contacts.json`, **outside every bank and git**, 0600, folder 0700, written by a rename
under an `flock` (`.follows-<site>.lock`), wiped with the bank (`people_directory.forget`) and moved with a rename. Shape:
`{v, site, rows: [{handle, name, url, first_seen, since, last_seen, gone_on?, missed?}], read_on, whole_on, whole_count, pass?}`
— a display name, a handle, the profile link, days, and the bookkeeping of "gone" (`missed`: whole trusted reads in a row that did
not show it; `whole_count`: the last trusted whole read's size; `pass`: the open read's `at`, call count, the ids seen so far
and whether it can still be judged). **Nothing else is kept** (no bio, count, picture or who follows back), nothing is
logged but counts, and no model, remote door or agent door reads it; the local API's one list route names an account
(`api.md`), `name_guard` reads the names so they never leave in a query, and Sleep's tail attaches a link and one dated fact to a
page that already exists (`capture-and-sleep.md`). A row's id is a hash of its handle. The file holds at most twice the site's row
cap (`SITES["x"].max_rows` = 2,000), gone rows included, and a row gone for 180 days is dropped.

### The arrival join's state (G245, owner 2026-11-24)

Where the arrival join (`arrival_join`, `arrival_join_write`; `capture-and-sleep.md`) keeps what it knows. **Outside every bank**, in
`$CICADA_HOME/people/<bank>/` beside the directories it reads, wiped with them and with the bank: `contacts-seen.json` (every
Contacts card the book has ever shown, by the hash of its id, with the day it was first seen waiting or `null`, the last sync's
day and how many cards were new in it: ids hashed, never a name), `arrival-join-report.json` (the night's reading, one item per
first-name page, and per held first name (`"route": "birth"`, keyed by a hash, Route H), that has a namesake in a directory: page id, both days, the gap, each directory's freshness stamp, each namesake
row by its hash with the role it played, the conflict and veto answers, the decision and its reason; overwritten nightly) and
`arrival-join-veto.json` (each veto's answers by the digest of what it read, so a candidate is read once, not every night). **In
the bank**, only once a join is live: the first-name page's frontmatter `arrival_joins` (a hash of the folded full name, the
directory rows' hashes, both days, the gap, the commits the join caused, the claim ids it wrote, a hash of each link it added,
`state: joined | undone`; a page born from a held first name (Route H) also `birth: true`, a hash of the said form and the conversation ids it was born with, and its `archived_by` stamp once taken back), the alias itself on the page like any alias, and `_merge_rejected.yaml`'s `arrival_joins` list
(`[{holder, key, on}]`, a hash of the name, until a page of that name exists and the refusal becomes a refused pair). A note's
episode gains `created_at` (frontmatter alone, the aware ISO moment the note was begun, sent by the app beside the dump). No
name, company, headline, link or e-mail of a directory row is in a commit message, a record, a log line or the ledger
(`test_arrival_join.py`'s privacy test).

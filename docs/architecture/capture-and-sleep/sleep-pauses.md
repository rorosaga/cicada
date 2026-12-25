<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: offline, other plan engines and progress

**The network left — the Mac asleep, offline, a request that timed out (G163, 2026-11-03).** Live case: a scheduled
run on a laptop, the lid closed mid-read for about three hours; on wake all four `claude -p` calls answered
`terminal_reason: api_error`, no status, "Request timed out" while the network was not back yet, and the run stopped as
`engine/needs_fix` ("Run `claude auth status`…"), badged the four conversations *could not be read* and drew Sort as the
failed stage. Now: (1) the transport's own timeouts ("request timed out", "connection timed out", "socket hang up",
`ECONNABORTED`, undici's connect timeout…) are `EngineConnectionLost`. (2) `machine_state` reads two local signals and
sends nothing: `has_route()` (a UDP `connect` to a documentation address asks the kernel for a route — no packet, no DNS;
`ENETUNREACH` means offline) and `slept_s(mark)` (a clock that counts sleep minus one that does not:
`CLOCK_MONOTONIC − CLOCK_UPTIME_RAW` on macOS, `CLOCK_BOOTTIME − CLOCK_MONOTONIC` on Linux; never the wall clock).
(3) `sleep_drain.offline_cause` sorts a failed call into `asleep` (it overlapped ≥ 30 s of machine sleep), `no_network`
(no route) or `connection` (a transport failure with a route); a sign-in, plan limit or refused model is never offline,
and an unnamed failure counts only with the machine's own evidence (asleep or no route). A pause-class stop met in the
same batch — the plan breaker, a sign-out, a refused model — outranks an offline one whichever came first, so a plan
limit keeps its `resets_at` (ruling 15 arms on it); the offline ids stay requeued. Stage 1's hook marks each read's
start; a later stage's escaped error is checked against the batch's start, only while nothing is on disk
(`write_started` false). (4) An offline failure is `engine_failed` (never `could not be read`, no attempt or timeout
charged) and dooms the batch before its first write; the drain then **waits in the same run** (`_wait_for_network`):
with no route it polls every 5 s up to 10 min, settles 15 s and reads the same batch again under its own number; with
a route and a dropping connection it backs off 30 s / 2 min / 5 min. Waits count in `asyncio.sleep` steps, whose clock
stops while the machine sleeps, so a closed lid spends none of the bound. At most 3 waits in a row (a committed batch
resets the count); the person's Pause is honoured on every poll; the write window is shut and no engine is called while
it waits; the engine resolved at the start is the one it reads with again (ruling 4). It is not ruling 15's
continue-after-reset — no plan limit is involved and nothing is armed past the run. While waiting the drain's wire
carries `waiting: asleep | no_network | connection` (status and SSE). (5) A network that never comes back pauses as
reason `engine`, `engine_kind: offline`, no `error`, with a sentence about the network ("This computer was asleep and
the network was not back yet… Continue once it is online"; "computer", since the backend also runs headless), and the
record's `offline_cause` (`asleep | no_network | connection`, on the wire too) says which; Past reads records the pause
as `offline`, or `connection` for a dropping connection with a network present. (6) `SleepState.stage` (stages completed) moves to 1 only after Stage 1's
total-failure checks, so a Stage 1 that failed draws Read as the failed stage, never Sort.
An id another writer marked processed meanwhile is `skipped`, and a bank switch between batches stops the run (`bank_switched`; `activate`, `demo`,
`leave-demo` and the active bank's rename answer **409** while `SleepState.drain_run`). **A scheduled cycle drains too**
(ruling 16: both scheduler entry points pass `drain=True`) but with `user_triggered=False`, so automatic engine
selection chooses a plan (ruling 4) **only through "Scheduled runs may use my plan"** (ruling 4b, 2026-10-16:
`sleep_run_prefs.scheduled_use_plan`, machine-wide; `PUT /sleep/run-options {"scheduledUsePlan"}`, Settings → Sleep,
`cicada sleep schedule --use-plan on|off`) — **on unless the person turned it off** (ruling 4c, owner 2026-10-19: "Make
scheduled runs run on the plan by default"; an off is stored as `false` so it outlives the default, a machine that never
chose reads as on). With it on, a scheduled run
resolves exactly as one the person starts would — the Claude or the ChatGPT plan, each only when it is the chosen
engine and signed in (`engine_select.SCHEDULE_PLAN_MODES`, the switch being `SUBSCRIPTION_MODES`' only door besides
the dotfile pin) — and drains like any scheduled run; its plan-limit pause (`plan_window`, `plan_weekly`) is the
schedule's to replace once the limit has reset (the vendor's `resets_at`, else after `ENGINE_RETRY_S`), since on a
server nobody presses Continue; extra usage stays the person's, and continue-after-reset (ruling 15) still never arms
from a scheduled run. The dotfile pin keeps its one batch (ruling 16); on a metered engine it spends until the queue is empty or the person's spending limit, and the engine menu and Details
say so in words. With the switch off, a plan the person chose — or Auto's plan rungs — gives a scheduled run no engine
(`SCHEDULE_DEGRADED`), never the metered key by itself (ruling 31); a key the person chose still reads; an explicit `CICADA_LLM_MODE` CLI
override also reaches the transient retry/pause policy. Such a scheduled engine pause is eligible for replacement
by a fresh unattended run only after six hours (`sleep_paused.ENGINE_RETRY_S`), rather than the next scheduler tick.

**The person's own Cursor, OpenCode and Grok (G49/G50, 2026-10-28).** Three more plan engines beside the Claude and
ChatGPT plans — `llm_mode` `cursor` / `opencode` / `grok`, engine labels `cursor-cli` / `opencode-cli` / `grok-cli`,
ledger connections `cursor-plan` / `opencode-plan` / `grok-plan` (no Plans & keys adapter) — each one headless call per
LLM call on the CLI the person installed and signed into (`cli_engines`, one `EngineSpec` per tool). All three are in
`SUBSCRIPTION_MODES`; Cursor and OpenCode are in `SCHEDULE_PLAN_MODES` (a scheduled run reaches them only through the
switch above), **Grok reads only when the person starts a read** (`SCHEDULE_USER_ONLY`, said in words) until a live
sign-in shows what a subscription call reports. **Ruling 46 (owner, 2026-10-28): Cursor, then OpenCode, close Auto's
ladder** after the two plans (`engine_select._AUTO_LADDER`, `cli_engines.AUTO_SPECS`); **Grok is never a rung**, nor a
scheduled engine, until that live sign-in. **Ruling 46a (owner 2026-10-28):** Auto and scheduled runs use Cursor only
with Cursor's own models (`cli_engines.cursor_own_model`: the Grok line, Composer, its own `auto`) — Auto landing on
Cursor runs `auto` unless the stored model is already Cursor's own, never the tool's config default; a scheduled run on a
person-chosen third-party model (billed separately at list price under The X Subscription) has no engine, said in words
(`SCHEDULE_CURSOR_THIRD_PARTY`), never swapped; a run the person starts keeps any model they chose, which the picker
labelled before they chose it. The guard runs whatever set the mode: a `CICADA_LLM_MODE` pin counts as Auto when it is
`auto` and as the operator's explicit choice when it is `cursor`. A tool is a rung only installed and signed in — OpenCode only with a GitHub
Copilot or OpenCode Go model listed — else skipped, never an error and never a key; an installed tool skipped (signed
out, only key-backed models, no answer) or an app here without the tool it needs is named in the no-engine sentence,
with the line to run; an absent one is not. **The Claude and ChatGPT plans' missing tool (2026-11-06):** `ConnectionStatus` and
the `agent` / `codex` engine cards carry `nextCommand` — the vendor's own installer, from `connections/install_hints.py` — beside
a short `detail`; the Sleep pre-flight and engine errors say the same line in a sentence (`CLAUDE_INSTALL_SENTENCE`,
`CODEX_INSTALL_SENTENCE`), never `npm i -g` (a stranger's Mac has no Node). **Found where it is (ROR-52, 2026-11-04):** `base.resolve_binary` looks on
PATH, then the usual folders (`~/.opencode/bin` added, where OpenCode's own installer puts it), then
`base.APP_BUNDLED_TOOLS`: OpenCode.app carries its tool as `Contents/Resources/opencode-cli` (its Electron build's `process.resourcesPath`, ROR-41) or, in an older build, `Contents/MacOS/opencode-cli`, and a tool on PATH outranks either.
The backend makes this read because it is what spawns the tool: two fixed folders (`/Applications`, `~/Applications`),
fixed app names, never a path a request names and never `~/Library`, like `reach.py`'s Tailscale. A tool found in its app
has its full path in the sign-in line, since the app does not put it on the person's PATH. **Three states, not two:**
`available` still means a tool Cicada can run. `Status.not_ready` (wire `notReady`, additive, with `nextCommand`) is
`available: false` with the app here: Cursor.app with no `cursor-agent`, or a copy of OpenCode older than `--pure`, which
refuses the whole call with its usage text (OpenCode.app 1.3.3, read from the real tool); `--pure` is never dropped to make
it run, and it is read from the tool's own help, once per path and modification time, only on positive evidence. The
message comes before `--file`, an array that takes every word after it. The rungs read #494's
cached status (`cli_engines.ladder_status`): a fresh answer at once, else one background refresh for both tools at once,
waited on at most `LADDER_WAIT_S` (9 s) by a cycle and never by the Sleep page (`cli_wait=0`; its cards warm the cache);
an unknown or hung tool (`Status.timed_out`) is skipped for that run in words. The handshake's Now line and the cards'
POWERS read the cache only (`cached_connected`). A landing says what runs — Cursor's with its billing note
(`CURSOR_USAGE_NOTE`) — on the Sleep page's line and in the run's detail (`engine_select.run_detail`, the landing
sentence before the pre-flight's line). **No MCP context (review of #494):** Grok runs with every Claude/Cursor compatibility cell off
(`GROK_{CLAUDE,CURSOR}_{MCPS,HOOKS,RULES,SKILLS,AGENTS}_ENABLED=false`, `GROK_MANAGED_MCPS_ENABLED=false`); OpenCode gets
Cicada's own `OPENCODE_CONFIG_CONTENT` (set after the scrub) turning off every MCP server its global config names, Cicada
included; Cursor has no documented run-wide switch, so it never gets `--approve-mcps` and its `Mcp(*:*)` calls are
denied. The belt for all three (and Grok's own `config.toml` servers, which nothing turns off): every child carries
`CICADA_ENGINE_SPAWN=1`, and Cicada's MCP server started under it offers no instructions, no tools and no "agent reached
Cicada" row (`mcp/server.py` `in_engine_spawn`). Cicada never installs, signs in or reads a
tool's credentials; the variables that would move a tool off its sign-in (`CURSOR_API_KEY`, `XAI_API_KEY`, an inline
`OPENCODE_CONFIG_CONTENT`/`OPENCODE_PERMISSION`) are stripped (`base.CLI_ENGINE_OVERRIDE_ENV`), and `CICADA_CAPTURE=off`
/ `CICADA_RECALL=off` ride every child, so Cicada's own Cursor and Gemini CLI hooks, and the Claude Code hooks Grok also
runs, stay silent. **No tools:** every call runs in a fresh empty directory under `$CICADA_HOME/engine-scratch/<mode>`,
deleted after; Cursor `agent -p --output-format json --mode ask --trust --workspace <dir>` without `--force`, plus a
deny-all `.cursor/cli.json`; OpenCode `opencode run <message> --format json --pure --dir <dir> -m <provider/model> --file
<request>` with `OPENCODE_PERMISSION={"*":"deny"}` and no Claude Code or project config; Grok `grok --prompt-file
<request> --output-format json --permission-mode dontAsk` with every tool kind denied, `--disable-web-search
--no-subagents --no-plan --disallowed-tools Agent`. **Plan, not metered:** OpenCode counts only GitHub Copilot and
OpenCode Go (`OPENCODE_PLAN_PROVIDERS`); a model on any other provider is refused before a call (the PUT answers 422,
the pre-flight and the call refuse in words, "Nothing was read"). Cursor bills past its included usage only if the
person turned that on in their Cursor account — said on the card (`billingNote`). Grok runs only xAI's built-in
`grok-…` ids (a `config.toml` model with its own provider or key outranks the sign-in, so anything else is refused and
never listed; `config.toml` is never read), and OpenCode and Grok always get an explicit model — never the tool's own
config default. What remains is a key override set on a built-in id in Grok's own settings, said on the card; a reply
carrying a charged cost stops the run (`EngineOverage`) — unverified until a live sign-in shows whether subscription
calls ever report one (the docs say an absent cost never proves a free call). **Pre-flight** (`cli_engines.preflight`, each batch): installed, signed
in (Cursor `agent status`; OpenCode: `opencode models` lists a plan model; Grok `grok models`), the saved model still
offered — a model the tool no longer lists stops the run in words, never swapped — and OpenCode's unpicked model is the
first plan model it lists (Grok's too). Usage and rate-limit words are `EngineThrottled` (the breaker, a pause); signed-out words name
the exact sign-in command. The model a tool reports (Grok's `modelUsage`, OpenCode's `step_finish`) is what the
`Cicada-Author` trailer and the ledger carry; none reported and none chosen is omitted, never guessed. The reserve line
reads only engines that report windows (`RESERVE_ENGINES`: Claude, ChatGPT). **Antigravity (ruling 92, 2026-12-01)** is
the fourth tool engine, chosen only (never Auto's rung yet), on schedules through ruling 4's switch: `agy --output-format
json --settings <ANTIGRAVITY_SETTINGS> --disable-slash-commands [--model m] -p <request>` in an empty scratch folder, the
settings denying every tool action, turning AI credits off and leaving `modelProvider` empty; `agy models` is its status
read (signed out: run `agy` and sign in with Google; the app's *Sign in* opens a terminal on it); its JSON envelope names
no model, so the one chosen is what the trailer says, else none. Gemini CLI still serves no personal Google sign-in
(2026-06-18).
**Before the freeze:** every run that holds the bank first marks what is only ever looked up as read — watch
history, month summaries, list saves and bare saves (*Indexed, not consolidated* and *The lean pass*, above) — so they
are never frozen, batched or counted as read by the model. **A batch is bounded by what it holds too (ruling 62):** at
most the person's count (`sleep_run_prefs`, default 25) and `sleep_drain.BATCH_BYTES` (60,000 bytes of episode files,
never fewer than one episode), because a stop loses the batch in progress and nothing is committed until Stage 5. By count
alone a run of 22 was one batch of 22. A long session now reads alone and short ones keep the count; "Batch 3 of 7" is the
same rule (`batches_left`). The cost is one more `skills` call and a merge per page per batch. **Not built (G163):** a
journal of paid answers, which is what would keep the work of a batch a stop lands in. **Once per drain, not per batch:** temporal decay (both engines,
`decay=False` on `resolve_and_prune` / `reconcile_stage3` / `run_claim_pipeline`) and Stage 5.57's page reads run only in the
batch that empties the queue (a decay-only finishing pass covers a last batch whose ids were read elsewhere), so decay is
charged once (TODO ruling 1) and a stopped drain never decays; **once per run:** the whole engine-independent tail, whose
tree guard reads the *last attempted* batch (a batch that raised after writing keeps every poll off the dirty tree), with the
link backfill skipped after a plan stop. G85's `(decay)` split and the one-git-writer rule are untouched — each batch's
`_finalize` runs under the same per-bank lock. `GET /sleep/status` carries a `drain` block (frozen, batchSize, batch,
batches, filed, requeued, skipped, active, finished, `stop{reason, sentence, resetsAt}`, arrivedSince — measured counts,
never an estimate, G107), the entity/episode counters as the run's running sums, `episodesQueued` the frozen total,
`episodeCap` the batch size of the run in progress (0 with none), `batchSize` the configured one, always served, `readByOrigin` cumulative; the SSE `sleep` event gains a compact `drain`. **The write window
(G177):** `sleep_cycle.is_writing()` is the one predicate behind every "Sleep is running" refusal that guards a page
(projects, entities — the decay class and repo links since G183(a) —, the inbox's every resolve door, backlog, local
sources, memory, maintenance — the dedup sweep since G183(e) —, the remote connector's writes, paper details) and behind
`GET /sleep/status`'s `writing`, which MCP's `_backend_sleep_running` and `BACKLOG_SLEEPING` read. A plain or scheduled cycle
holds the bank for its whole run, as before; a drain holds it only from a batch's Stage 2 (which loads the pages Stage 5
rewrites) through its commit, plus the run's start and its tail. Stage 1's engine calls and the gaps between batches touch no
page, so the *server* accepts page writes there and a stdio agent's claim **commits alone under its own harness** there instead of being
swept by the next batch's `git add -A` under the Sleep author. The refusal is asked **under admission** (G183,
`write_admission`): a guarded writer asks it holding the bank's write admission and keeps the hold through its own
commit (an async writer's transaction runs on the writer loop, so neither a cancelled request nor its loop's teardown can drop it early); Sleep opens
a window (the run's start, a batch's Stage 2, the tail) by setting its flag and then waiting, off the loop, until no
holder is left — so a writer that saw the window shut commits before Sleep reads a page, and every later one refuses.
The wait is bounded: past 60 s Sleep reads nothing — the drain stops as a `busy` pause, a run's start reads nothing,
the tail is skipped. Order is admission → page → git; no admission spans a model call or a fetch. Not covered, and
disclosed in `storage.md`, "Write admission": `enrich-links`, `verify-sites`, the paper-details run and batch intake.
A claim written *inside* a window still stands uncommitted
and rides that batch's commit (minutes, the pre-drain exposure); bank switching, export and delete still answer 409 for the
whole run (the run is pinned to its bank), and `activate`'s sentence is shown as the toast. A batch that commits with the
plan's breaker tripped stops the drain only while frozen ids are still waiting; with none left it is a finished run (the
note is logged, the link backfill still runs).
**Sleep page v5, backend (2026-09-30; TODO rulings 15 and 16; the boards are applied on top of the drain).**
- **Reading options** — `GET/PUT /sleep/run-options` (`sleep_run_prefs`, machine-wide in `~/.cicada/connections.json` under `sleep-run`, snapshotted when a run starts, never 409s): batch size 10/25/50, *Continue after a plan reset* (off), *Leave room in my plan* (off, set in the engine menu). "Read faster" is **not** built (owner, 2026-09-30): no parallel reading and no small-model map.
- **Machine-local state, never in a bank** (`sleep_local`: `$CICADA_HOME/sleep/<bank>-<hash>/`, 0700 dir, 0600 files, ids and counts and enums only, never a title): `run.json` (the run's sidecar), `parked.json`, `runs.json` (one summary per run, the newest 100).
- **Paused is a fact about a run, not a state of Sleep.** A run that stops with conversations still waiting (Pause = the cancel path, a plan limit, the engine going away, the reserve line, or a restart) leaves a `paused` record in its sidecar (`sleep_paused`); `status` stays `idle`, `is_writing()` is false, nothing is held. `POST /sleep/trigger {"continue": true}` rebuilds the drain from it (same run id, the frozen list minus what is filed, the counters carried, batch numbering from what was committed); **a no-body trigger stays a fresh run and clears it** (the documented curl); `POST /sleep/run/end` forgets it (409 while reading); `POST /sleep/parked/retry` unparks and reads exactly those ids (409 while running or paused). **The scheduler reads nothing while a paused run waits** — except a *scheduled* run's pause no person chose: a `restart`, an `engine` pause at least 6 hours old, or (ruling 4b) a plan-limit pause whose limit has reset, is ended (Past nights says `ended`) and replaced by a fresh unattended drain (`sleep_paused.schedule_may_replace`) — it still runs the engine-free tail (`run(tail_only=True)`: expiry, follow-ups, the state refresh, the polls, the link backfill; the after-import probe at most once a day), and the paused record stays on the wire meanwhile — and counts *readable* conversations (`sleep_debt`'s `readableCount` = waiting minus `parkedCount`). `sync_service`'s `sleep` component and the SSE event carry the pause, so the app hears it. Only the Sleep page continues a paused run (the app's doors route to it; the server stays permissive). **A paused run is not in flight**: the record, its sentence, an armed continue-after-reset and the queue all outlive a backend restart (`recover_after_restart` touches only a `running` sidecar; `test_a_paused_record_outlives_a_restart`), so the dev `scripts/dev/auto-update.sh` and the release updater install under it, deferring only for a cycle `running` (a paused run's upkeep tail included), `writing: true` or a drain still reading (2026-10-17: deferring on any `paused` block held every update from a failed 03:00 run until 15:09). **A backend that answers nothing at all is not busy** (2026-11-26: one spun on the event loop for about 100 minutes until it was restarted by hand and every tick deferred): the dev script counts an ask that got no HTTP response (refused, timed out, empty, reset) only while the service's own pid is alive and holds the port asked, across ticks that really asked; past 30 minutes (`CICADA_AUTOUPDATE_SILENT_MINUTES`, floor 10) it asks that pid for its stacks (`SIGUSR1`, `stack_dump`) and restarts it through its service even with no code moved, after the checkout guards, unless a bank's `run.json` says `running` and was written inside those 30 minutes (a drain making progress); a `running` answer is never interrupted, and the run such a restart cuts comes back paused with reason `restart` (`scripts/dev/README.md`).
- **Honest live progress** on `drain` and the SSE event (every key optional): `startedBy`, `firstRun`, `calls` (each spawned engine call; only grows, a discarded batch's included), `elapsedMs`/`pausedMs` (measured, never a remaining time), `batchState`, `stages` (Read/Sort/Decide fill only from finished work; Notice and File carry no number), `byOrigin` (frozen = filed + read + waiting + couldNotBeRead + parked + skipped), a live `arrivedSince`, `ownerPage` beliefs, `reserve`. `GET /sleep/queue` serves the per-conversation rows from frontmatter only (≤ 200). Neither it nor `GET /sleep/run-options` / `GET /sleep/runs/{id}` is a Store domain (no `VersionVector` mapping; in-memory caches in the app, emptied on a bank switch).
- **The reserve is a soft stop** (`sleep_reserve`): Stage 1 stops *starting* reads once a plan window is past the line, what was read is filed, the rest is not an attempt; the run pauses with "Paused to leave room in your plan." A line, not a guarantee: overshoot is unmeasured, a window the engine never reports is served `enforced: false`, and the ChatGPT plan is read from the pre-flight snapshot each batch already takes. Off leaves the Claude rung's own R-E12 90% stop; a reserve lifts it for that run.
- **Continue after a plan reset** (`sleep_autocontinue`, ruling 15): a one-shot job per bank (`job_id`; a trigger or End in one bank never drops another's, and a bank's activation re-arms its own), for a run the person started, only after a 5-hour window (or the reserve on one, or extra usage) that gave a reset time, at most twice, within 36 hours, same engine, never weekly, never scheduled; `run(continue_from=…)` is called from the Continue route, this module and `sleep_update` only.
- **A run makes room for an update and goes on by itself** (`sleep_update`, ruling 127, G294, 2026-12-25). A restart loses the batch in progress, so an update used to wait for the whole run (5.5 hours on the night of 22 December).
  - *Who asks.* The developer checkout's `auto-update.sh` and the released app's *Restart to update*, both with `POST /sleep/update/ask {version}` (the server's own token, never a device's; run on this computer, never forwarded to a home). `go`: nothing of Sleep runs. `soon`: a run is reading and stops at its next step. `wait`: not in this run (`ending`, `tried`, `used`, `too_soon`, `off`). An ask lapses after 15 minutes, so an updater that went away stops nothing.
  - *Where it stops.* Only at a commit: before the next batch, or between two slices of the finishing pass. The run's upkeep after its last batch counts as one last step and is waited out.
  - *What it leaves.* An ordinary paused record with reason `update` and a block `update`: `format`, the versions it made room for, and what a Continue would otherwise do again (fading, links and policy already run, saves left to the pile, pages the finishing pass has seen, the spending guard, the reading options). The tail, the full passes and what a run's end starts wait for the run's real end.
  - *How it goes on.* A minute after the next backend starts, whatever restarted it; at once when the updater says `done`; else 15 minutes after it stopped, however often it is asked again (an updater is told `go` only with at least 4 of them left). It is the same run: same id, engine, options and spending line, and a scheduled run goes on as scheduled (ruling 4).
  - *Never a loop.* At most 3 stops a run, an hour apart, never twice for one version; at most 3 starts that read nothing; not after 12 hours. A process that dies while the run reads again is an ordinary `restart` pause. What stops it is named in `paused.update.blocked` (`format | kept_failing | too_late | bank_changed | moved | engine_changed | no_scheduler`); the run then waits like any pause: the person's for their Continue, a scheduled one for the next scheduled time.
  - *Off, at once.* A file named `sleep-update-off` in `$CICADA_HOME` (`touch ~/.cicada/sleep-update-off`; delete it to turn it on again), read at every ask and every step, no restart: no run stops for an update, one that already did goes on when its time comes, and an update waits for the run's end as before.
  - *What the log says* (`logs/backend.err.log`): `Sleep stopped between two steps to let an update in`; `Sleep: run <id> goes on, from <version> to <version>`, or `goes on, no update went in`; when it can't, `Sleep: the run stopped for an update does not go on by itself: <why>`. The developer updater's side is in `logs/auto-update.log`.
  - *Versions.* `run.json`'s block has `FORMAT`. A version reads the formats in `READS` and refuses any other, losing nothing: Continue still works from the parts every version knows. A key whose meaning changes needs a new `FORMAT` (`test_what_a_run_leaves_for_the_next_version_has_a_number`).
  - *The other pauses.* The person's Pause and a plan limit outrank an ask. Pause pressed while the update goes in turns the record into the person's own (`user`), which nothing but their Continue takes up.
- **Past nights groups by run:** history rows carry `drainId`/`batch`/`batches` and a `run` summary (from `runs.json`; a paused run dropped without a Continue — a fresh Consolidate, an empty Continue, End, the schedule's replacement — is `ended` with its pause closed, and a restart records its open `restart` pause), and `GET /sleep/runs/{id}` (ETag) sums by `refs.drain_id` over every `llm_call` — models with the ledger's own stage names, plan windows per batch (a reset between two batches is never averaged away), pages touched. `SleepEnginePreview.billing` (`plan|charged|local`) lets the app word the spend without naming a provider.

**Link summaries read for the person's reason (vision item 1, 2026-10-28).** When the person said why they saved a link (`saved_why.reason_of`), Stage 5.57's summary and the backfill's are asked to lead with what the page shows or says about that, about the page only (never "the user" or the reason itself), at most two sentences (`link_enrichment._SAVED_WHY`, read by `_summarize_excerpt`; 160 output tokens instead of 100 when a reason rides). A page described before its reason was given is read again **once** for it, as the backfill's third tier after reuse and fetch and inside the same cap (`needs_reason_read`; not a page the person's own agent read): the new `describes` claim supersedes the old one (history kept), Cicada's own summary gives way, a description the page itself gave stays, and the page is stamped `read_for` (the reason's `at`, or its words' hash) whatever the fetch answered, so a reason costs one read; a new reason earns one more. An engine failure leaves the page unstamped. Measured on a copy of the owner's bank (8,541 episodes, 4,027 saved-link pages): 12 saves carry a reason, 11 already described; the haiku dry run read 9 (2 pages returned no text); of the 8 whose reason names something specific, the new description speaks to it on 6, the old one on 2 (2 more in part), and none mentions the person; `scan_backfill` +0.05 s (0.57 → 0.62 s median). **Stage 1 is unchanged:** a saved link's episode already holds its reason section, and a before/after eval on the same 12 saves (haiku, the plan) found the reason recorded faithfully in 12 of 12 without a note; a 130-token note invented one reason and dropped another, an 89-token one changed nothing measurable, so neither shipped. Since 2026-10-29 a save's reason is the only part of it that is the person's writing: its title, header lines and fetched description are `page` words (`authorship.of`, `evidence.SAVE_KIND`), so the reason is what a save adds to promotion (G191 row).

**Disclosed asymmetries (not fixed here):** Stage 5.57's `recommends` person credit reads only the last batch's changes;
Home's "Last read" shows the last batch's pages. The last finished cycle's time, engine and cost come from one record the backend finds (the app draws none of them since 2026-12-22, ruling 122: a day and its card say what it cost), `/sleep/status`'s `lastFinishedCycle` (`last_cycle.latest`, 2026-10-16): it walks the newest 200 "Sleep cycle" commits (trailers only, decay skipped) and takes the first that is a plain cycle or a batch of a run whose summary says it ended (`finished | failed | ended`); a batch of a run still running or paused is skipped — and so is any commit since such a run began whose ledger row is missing — so a long or paused drain filling every history row the app holds no longer hides the cycle before it. A drain is one cycle: the run's `read_ms`, its commits' `Cicada-Engine`, and its cost summed by `drain_id` over every call (a discarded batch's included), the ledger window opening at the chosen commit's day and widening only back to the run's own start. The miss path runs off the event loop; cached per (bank, HEAD, runs-file stamp); a chosen commit with no ledger row is retried after 5 s only while it is under 5 minutes old (a demo or pre-ledger bank is not recomputed per poll). `null` = none in the walk; the app falls back to the newest history row's own figures, titled "last batch", only when the key is absent (an older backend). A plan run's line is its window's before → after with no price. The status's in-memory `lastEngine` (reset at every run start) no longer feeds the row; the page rereads status and history on every visit and when the Store's newest Sleep time or Sleep's state moves — at most every 30 s while a run reads (`SleepPageRefresh`). **Pause and a hard plan rejection mid-batch still discard the batch in progress** (no journal of paid answers — the tail must say "the part it was reading is read again", never "read and kept"). A scheduled drain pins its bank for hours (the same 409 as any run) and, on a metered engine, has no ceiling Cicada sets. The **app's own** Projects and Backlog controls key off `writing` (`ProjectWriteGate`; `/status` and the SSE `sleep` event carry it, and the sync version's `sleep` component moves when it flips), so they are disabled, saying "Sleep is running", only inside a batch's write window and come back between batches; an older backend without the field falls back to `running`. After a stop, Details says how many stay filed and never a batch count (the wire's `batches` is the plan); a cancelled or plan-paused strip and tail retire with the backend's cancel window and the vendor's reset time respectively. A drain on a consumer plan is the largest plan spend Cicada makes; the "leave room" reserve covers every window the engine reports (the 5-hour and the weekly one alike), is a line and not a guarantee, and a window the engine never reports is served `enforced: false`.

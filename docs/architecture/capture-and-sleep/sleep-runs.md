<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: the inbox, engines and the spending limit

**Sleep tends the inbox (owner ruling 2026-10-17, TODO ruling 29; `sleep_cycle._tend_inbox_safely`, `inbox_tend`).**
Every batch, right after `_finalize`'s commit and still inside its write window (so no person's answer lands between
its read and its settle), Sleep: **(1)** reads the open `conflict` / `clarification` / `merge_suggestion` questions this
batch's conversations are about (the ask gate's rule over the person's own turns; at most 8 a batch, one engine call
each, stage `inbox_tend`) and settles one only when the engine copies the person's words and they are found exactly in
the person's own turn (`evidence.verify`, kind `user`) — the conversation that raised a question never answers it; and
**(2)**, once per drain (the batch that runs decay), assumes the small stuff by engine-free rules plus the duplicate
judges on at most 30 questions (`JUDGE_CAP`, 6 until 2026-12-06) — duplicates, conflicts (label-only ones too, first by the person's newest words on them,
`newest_words`), label folds (fading pages left the judge with ruling 105, below) — and a name said once in passing (`in_passing`, part 3) — and then, on at
most 4 questions still open (a clarification, follow-up or conflict), **(3)** looks across the whole record for the
person's own words already answering it (the page's evidence pointers plus the lexical index; located exactly in
their own turn, `said_on_record`; `features.md` has the table). Each settle goes through the person's own resolver and
commits alone as Sleep's (`Inbox settled by Sleep`, trigger `inbox/<kind>/settled:<label>`), undoable under "Settled by
Sleep"; the state projection is refreshed once after. The engine is the batch's own, so ruling 4 holds as for every
stage; a plan limit stops the tending and trips the batch's breaker, so the drain pauses as for a Stage-1 limit. A
cancel requested before the tending skips it. `inbox_settled` counts the run's settles on the wire. The one-time tidy
of an existing backlog (`POST /inbox/tidy`) is the same policy outside Sleep, each settle under write admission.

**Fading checks and quiet names settle by rule (ruling 105, owner 2026-12-07, `fading_close`).** In move (2), every
fading check (`decay`) is settled by an engine-free rule or left for the person; the judge reads none (`JUDGED_KINDS`
no longer holds `decay`: on the owner's bank 24 of a night's 30 reads had gone to fading checks and closed none).
*A concept, tool, company or media page* (`fading_close.ARCHIVE_TYPES`) is never asked: Sleep archives it the night the
check is raised, through the person's own archive resolver (`one_off` when only one conversation and nothing of the
person's rests on it, else `fading_archived`; `unanswered` when ruling 86 (e) parked it first), undoable. A later mention
brings it back: Stage 2 still resolves a name to an archived page (only `dropped` is left out), and the mention's recovery
(`conflict_resolver`, G66 §1.6) sets it `active` at 0.6 at least. *Any other page* (a person, project, skill, place,
directory) waits for the person; after `QUIET_DAYS` (30) from the check's `created_date`, or at once when ruling 86 (e)
counts it unanswered, the check closes with nothing written (`fading_closed`, the page as it is). The closed check's
settled record keeps the confidence it stood at (`priority`), and both decay writers (`inbox_generator`) raise no new
check for that page (`fading_close.held`) until a night's nudge takes it `FADES_FURTHER` (0.1) below that, or a
conversation has named it since the close (`last_referenced` after the record's day); an undone close is no record and
holds nothing. A page the person kept (`kept_on`), an evergreen page and the owner's own are never archived by a rule:
they close as above. *A "what is X?"* (a clarification with no `asks`, no relation, not asked on purpose) about a name no
page holds, raised 30 days ago or more in a dated conversation, that no conversation the lexical index finds has named
for 30 days (fewer than `PASSING_SEARCH` found, else it stays), is dropped as the person's own dismiss would (`name_quiet`):
nothing is written about who or what it is, the name stays in its conversations and the pending store, so recall's
lexical and vector legs still find the conversation; Stage 2 raises a new question when a conversation names it again
(`ClarificationManager.create` dedups against open questions only). Each is Sleep's commit under "Settled by Sleep" and
undoable; an undone settle is `sleep_settle: undone` and never settled by a rule again. Measured on a copy of the owner's
bank, 7 Dec: of 220 open fading checks, 140 archived and 19 closed on the first night, 61 waiting out their 30 days; of 71
clarifications, 43 dropped. A name its own conversation never says (a label made for it) is not dropped: nothing would
find it.

**Conflicts, "same as?" and page edits nobody answered (ruling 105 amended, owner 2026-12-21, `silence_close`).** The last
step of move (2), for a question no rule, judge or record search closed (one the judge has not reached or failed on
waits). `Pass.decide` counts 30 days from `since`: the latest of the day it was raised, the day a "later" ran out, the last
night it was not served (its page gone or quiet) and, for a conflict, the day its last value was said. A question whose
subject the person names in a conversation Sleep has not read waits. *Conflict* (`silence_newest`): the last
said wins (day, then message in one conversation, then turn time); with no order (both in one message too), or with a side
the person said and a newer one they did not, it stays open. So does one with a side no conversation of its says in those
words, a label the model made (`unknown_speaker`): it may be theirs. Whose words a side is, `_kind` judges now, not from the claim;
a bare number or plain word counts only in a sentence that shares a word with the predicate (`_by_chance`). `inbox_service._conflict_plan`
keeps it without raising its confidence or bumping the page, stamps `Claim.unsure` (not on the person's own word, said last,
over another's) and writes the other as history. *"Same as?"* (`silence_apart`) and *page edit* (`silence_dropped`) are retired
with nothing written (an edit whose evidence is the person's own words stays open); `asked_and_quiet` and `dropped_edit` read the settled records so the writers do not raise them again
(a "same as?" returns when a conversation of the close's day or later raises it). An undo is `sleep_settle: undone`, as for
every rule. **The first run is held:** `inbox_silence/<bank>.json` in Cicada's home holds the switch and the nights a
question was hidden (ids and days). With no switch set, a memory with a question of these kinds 30 days old or more is
`held` and settles none; one without starts by itself. `POST /inbox/silence?on=true|false` sets it, and the next Sleep acts.
**A go can carry a list** (`Pass.listed`): the questions somebody read, each by `mark` (its file and its settle); no other
settles, that night or later, until a go without one. **Undo** of a conflict holds after nights of fading
(`inbox_tend._reverse_faded`): what fading alone wrote on the same facts is set aside, the settle taken back, the fading put
back; any other change to those facts still refuses. **Which questions reached the person** (`question_seen`, 2026-12-25):
`$CICADA_HOME/question-seen/<bank id>.json` keeps the days a card was `opened` in the app and the days it was `carried` into
a conversation (the prompt note once sent, `mode="ask"`, recall's block), ids and days only. Nothing decides by it yet.

**Consolidate reads everything (owner, 2026-09-29; TODO ruling 13; scheduled runs too since 2026-09-30, ruling 16).** "I don't want to cap the max episodes per sleep —
it's just progress Cicada has to go through." A **person-started** run (`POST /sleep/trigger`, so every Consolidate door:
the Sleep page, Home's and the intake card's *Read now*, the menu-bar worm) — and, since ruling 16, a **scheduled** one, on the scheduled engine — is a **drain** — `run(..., drain=True)`, one
`run()` that keeps `status == "running"` for its whole length. It freezes the ids waiting when it started
(`sleep_cycle._drain`; episodes captured meanwhile wait for the next run, counted as `arrivedSince`), resolves the engine
**once** ("Auto" must not flip to another, paid, engine at batch 9) and reads them in batches of
`sleep_max_episodes_per_cycle` (default 25; Reading options can make it 10, 25 or 50 — the setting keeps its name and now means *how often progress is saved*). Each
batch is a whole pipeline under its own `<drain id>_b<nnn>` cycle id, breaker scope, models ledger and clock, and **Stage 5
files and commits it** (**off the event loop**, 2026-10-08: Stage 2's page load, `inbox_generator.generate`'s page
writes, Stages 5.5–5.56, 5.6, 5.7 and the processed flags each run in `asyncio.to_thread`; on the loop they froze every
request — `GET /sleep/status` measured at ~4 s on a synthetic 3,600-page bank and ~11 s on the owner's — for as long as
they ran; `entity_resolver._name_tokens` is memoised for the same reason) (`Sleep cycle <date> (batch k of n)`, `sleep_run` refs gain `drain_id`/`batch`/`batches`, ids and
ints only), so a cancel or a plan stop loses at most the batch in progress and the next Consolidate continues with what is
left. **No engine (ruling 31, owner 2026-10-19: "the defaults now are either the Claude plan or the Codex/ChatGPT
plan"):** the shipped `llm_mode` is `auto` — the Claude plan, the ChatGPT plan, a running local model — and when none
of them may read (and no API key was chosen) the resolved copy carries `no_engine_reason`; the batch stops before
Stage 1 with that sentence and its fix (reason `engine`, nothing read, nothing spent, the queue intact), and every call
built from such a copy anywhere (Ask, the link backfill, a rebuild) refuses before it is sent
(`providers.resolve_llm_fn`) — as does a call from an Auto no caller resolved (its label reads `auto`, never
`litellm`; the dedup sweep now resolves first). The sentence names only what the app does (*Connect a plan or choose a key in Settings → Sleep*; the scheduled form, *Scheduled runs may use my plan* in Settings → Sleep) and no shell command: a Mac app person has no server. `cicada sleep status` adds the server's command to that error (`engine_readiness.cli_fix_for_error`, matched by `NO_ENGINE_LEAD` / `SCHEDULE_DEGRADED_LEAD`), the way the schedule warning already takes `CLI_FIX`. A plan limit (`EngineThrottled`/`Exhausted`/`Overage`, the breaker tripped by a swallowed per-episode throttle, or the
ChatGPT pre-flight's used-up sentence, whose snapshot `resets_at` rides along via `codex_engine.last_limit_resets_at`) is a **pause, not a failure**: the vendor's own sentence and reset time
(`agent_engine.breaker_resets_at`) ride `drain.stop`, `error` stays null, and the run does **not** continue itself after the
reset unless the person switched on *Continue after a plan reset* (off by default, ruling 15, below) — otherwise the person presses Continue. A cancel is the
existing cooperative one: a batch before Stage 5 is discarded (its paid reads are lost and it is read again next time — the API's cancel message says so), one already writing commits, then the loop stops. A
conversation that fails **for its own reasons** (an empty answer, a provider request timeout, an unparseable reply — `sleep_drain.classify_episode`)
goes first in the very next batch for **one more try and is then parked**; a failure that is the **engine's** (signed out,
throttled, exhausted, model not found) stops the run after the batch commits what it read and is never counted against a
conversation. **Transient CLI engine failures (G171/G163):** extraction already retries each call once (10 s after
`EngineTimeout`, 2 s after `EngineFailed` or `EngineProtocolError`). Retry eligibility alone does not diagnose an
outage: `TRANSIENT` names only `EngineTimeout`, `EngineConnectionLost` and `EngineProtocolError`. Other CLI calls
inside a drain retry only those positive diagnoses once at the provider seam, releasing the concurrency permit
during backoff. A first exhausted extraction timeout discards the batch before Stage 2, including successful
reads in a mixed batch. Once doomed, the batch starts no further Stage-1 calls; calls already in flight finish.
The sidecar persists timeout observations by episode across Continue and process restarts. Each previously
observed id that times out again can receive its second conversation attempt and be parked (`timed_out`), even
when multiple ids time out together or the batch has no healthy neighbor. A newly affected id still pauses first;
its discarded leg retains observations but charges no content attempt. Connection loss never charges a timeout/content
attempt; it waits for the network within the run before it pauses (below, 2026-11-03).
An unnamed `EngineFailed` during extraction is content `other` only when another conversation was read in the
same batch. It then gets the normal next-batch retry-then-park without discarding healthy reads. A lone retry
may use already-filed work in this run plus its existing attempt as that evidence. When nothing was read and
every input failed unnamed, a fresh singleton or a multi-input batch stops as `engine/needs_fix`: no new content
attempts, no parking, and no calls beyond that batch. Earlier successful batches do not exempt a fresh or
multi-input failing batch from this guard. Generic unobserved failures on every conversation retain the same
engine guard. An unnamed failure escaping a later stage is an error with a
trimmed diagnosis (up to 300 characters), not a transient pause or a promise that retrying will fix it.
A positively transient error escaping a later stage pauses with reason `engine`, no `error`,
reset time or auto-continue. The frozen ids and prior committed batches stay intact; Continue resumes the same run
and reads the interrupted batch again. An empty/unparseable extraction answer still gets the conversation
retry-then-park rule. Positively identified authentication, model and plan errors are never retried by this policy;
an unclassified extraction rejection retains its legacy call retry. Calls outside drains retain their existing policy.
**A provider's refusal is said in words (2026-10-17).** When a metered engine's provider refuses a call, its own text
is sorted (`engine_cause`, text first, then litellm's class names) into a spending or credit limit reached, a refused
key, an unknown model, or a rate limit, and the stop's sentence — the drain's, the paused record's and `error` — says
that cause and its fix in provider-neutral words: raise the key's limit or add credit with the provider; check the key
in Settings → Sleep; choose another engine in Settings → Sleep, or change the model where it was set (Settings no longer edits a model id, 2026-10-22); continue later. A scheduled run that ruling 4
kept off the plan (`engine_select.SCHEDULE_DEGRADED`) also names *Scheduled runs may use my plan* in Settings → Sleep
as a fix — named, never flipped (ruling 4b). The provider's raw text never reaches the wire. A cause outranks G117's
"no engine chosen" guess (a refused key on such an install names both doors); no recognised cause keeps the generic
sentence, and Cicada's own engine errors (the plan CLIs) keep their own words.
**A Claude key (G237, ruling 63, 2026-11-04).** A key whose model is `anthropic/…` or a bare `claude-…` is served by
Anthropic's own SDK (`anthropic_engine`), never LiteLLM: `direct_engines` is the seam, one row per provider, and every other
key stays on LiteLLM. `providers.resolve_llm_fn` routes there only when the completion it was given is LiteLLM's own, so a
test's fake stays the answer. It sits where a plan's CLI sits: the shared semaphore (`agent_max_concurrency`), the scope's
breaker, the drain's seam retry, one ledger row a call (`engine: anthropic-api`, `billing: usage`, `cost_source: table`). The
prompts are the plan's own (`marshal_prompt`, `JSON_ONLY_SUFFIX`) without `CONTEXT_GUARD`: the API attaches no context. A
caller's "reasoning off" is `output_config.effort` at `agent_low_effort`, sent only to a model that takes it; `temperature`,
`response_format` and `extra_body` go nowhere. The fold judge and the value judge ask for it too (2026-12-10, `fact_fold`,
`value_alignment`): naming no effort, they ran at the model's default and spent their output thinking (fold: 1,048 output
tokens a call against 620 on the facts bench, the same facts held). Every call streams, so `max_tokens` is 64,000 (the model's own limit when the list
gives one; output limits count tokens as they are produced, never `max_tokens`), a caller's cap gains 2,048 for thinking, and
`timeout` is checked as a wall clock while the answer arrives. A refusal (`stop_reason: refusal`) is `EngineRefused`: the
conversation's own `refused`, never retried; a cut-off or empty answer is `EngineProtocolError`, one retry.
**Or the person's own sign-in (2026-12-05).** The same engine may run on the person's sign-in through Anthropic's `ant`
CLI instead of a stored key, when they choose it: the Anthropic sign-in row's *Use* in Settings → Sleep stores
`credential: signin` on the key's entry in `connections.json` (`anthropic_credential`; `key` is the default and stored as
absent). The client is then built on their active `ant` profile, named explicitly (`credentials=CredentialsFile()`), so a
stored key (which outranks a profile in the SDK's own chain) never shadows it; the SDK reads and renews the token itself
and Cicada never reads the profile's credentials file. Same fixed host, same seam. Readiness (`engine_readiness
.key_missing`, `anthropic_models.has_key`) follows the choice: a profile on disk is never used unchosen, and a chosen
sign-in with none is no engine. Each credential says its own failure: a 401 or 403 on a key is `EngineKeyRefused` (Ask's
`key_refused`, "the API key was refused"; until this date it read as `engine_unavailable`, "isn't signed in"); a refused
sign-in, or one whose renewal the token endpoint refuses, is `EngineSignInExpired` (Ask's `signin_expired`, "Your API
sign-in has expired"); a renewal that never reached the endpoint is the network's. A 403 that refuses where the request
came from (a region, a VPN, a block page; `forbidden`, not the key's `permission_error`) is `EngineBlocked` on either
credential, and on the plan too (`engine_cause`'s `network_blocked`, 2026-12-22): Ask and Sleep name the network, never the key. Measured on the pinned SDK 2.1.0: a
key also goes out as `Authorization: Bearer` (the open check below).
**Caching.** One breakpoint at the end of the system prompt, TTL 1 hour: the same bytes every call of a stage, and a user
message that differs every call, so anything marked later would be written and never read. A drain's next batch reaches the
same prompt past 5 minutes, so the 2× write pays by its second batch. The first call on a prefix goes first and the rest wait
for its first byte (bounded 30 s): an entry is readable only once its response starts streaming, and parallel calls otherwise
all write. Cache reads do not count toward a key's input-token rate limit. **Limits.** The SDK rides out `retry-after` (4
retries). Past that a 429 trips the scope's breaker with `limit: key_limit` and the rate-limit sentence; a 429 or 400 naming a
spending limit is `EngineExhausted`, and a 401/403 `EngineUnavailable`, each in `engine_cause`'s words. It stops as `plan_limit`
for the drain's mechanics, with a pause reason of `key_limit` that never says the person's plan, and arms nothing automatic.
A limit lifting within 2 minutes is waited out by the batch's later stages, so what was read is filed.
**Effort and batches (the token run, 2026-12-07).** Every Sleep stage on a key runs with reasoning off, the page writes
included (`conflict_resolver.MERGE_EXTRA_BODY`, #1237): before it a page write thought at the model's default and page
writes were half of a key night's spend. **Half-price Sleep** (Settings → Sleep → Labs, pref `batch_api` in `connections.json`,
off by default; `CICADA_SLEEP_BATCH_API` pins it either way) sends Sleep's calls through the Message Batches API at half the price (`anthropic_batch`): calls
made together wait `GATHER_S` and go as one batch, polled until it ends, each caller handed the same `Message` the live
stream gives; a call a batch did not answer (errored, expired, canceled, not sent, or a batch open past `WAIT_S`, then
canceled) goes live once. Only `sleep:` scopes on a direct engine; Ask and links stay live. A batched call takes no
`agent_max_concurrency` permit (that bounds `claude` processes); each stage's own gate bounds it. The cost: minutes a
call, so a night may take hours; the ledger records the halved price. A run reads the switch once, with its engine
(`engine_select._batch_api`); `GET /sleep/engine`'s `batchApi` draws it only when a run you start or a scheduled one is charged on
a Claude API key or its sign-in, and the phone may turn it off, never on. The row says the two costs before it is on: hours
(in one trial a night took 39) and that Anthropic keeps the text for up to 29 days (a batch is stored, and is not covered by
zero data retention). **Timed on a stub** (`benchmarks/scale/batch_night.py`, the trial's latencies, a made-up night of 8
conversations, 115 calls): a few minutes live, 160 to 210 minutes batched over three seeds, because most calls wait on the one
before (62 batches, 35 of them one call). Other writers are refused for about 95% of that time (`write_admission`): captures
keep arriving, agent and app writes to pages answer "Sleep is running".

**What fails, and what it costs.** A raw transport error out of an open stream, or a stream that closes before the model
finished, is `EngineConnectionLost` or `EngineTimeout`, a pause, never the conversation's; only a status is ever called a
refused request. A call that failed after the provider started answering carries what it reported (`exc.paid`, `_paid`) to
the ledger, so Past reads and the limit below see a cut-off or refused call's real cost. The SDK is pinned (`api/pyproject.toml`,
2.1.0): every 2.x sends the key as `Authorization: Bearer` on API version `2026-10-21`.
**The spending limit (ROR-102, ruling 63 (g); `sleep_spend`).** A run on a metered engine snapshots `spend_limit_usd`
(`sleep_run_prefs`, in `connections.json`: unset reads as the suggested $5, stored `0` is the person's off, nonsense reads
as the suggestion) and `providers._emit` adds each call's cost to `ds.spend`. It stops on the reserve's own path:
`DrainStop("reserve", …, limit="spend")`, pause reason `spend`, so what was read is filed and the rest wait. **How far past:**
one read past it when reads cost about the same; if a read costs far more than any before it, every read then out, at most 3 on a Claude key and 10 on another; plus filing what was read. A call in `LINE_STAGES` (a read, In short, the web check, link reads, the inbox's judging) passes
`sleep_spend.turn` after it holds its permit: the run's first call goes alone to learn the price, a later one goes only when
what is spent and what is out leave room, and past the line it raises `SpendLimitReached`, never sent. A refused read goes back
to wait, nobody's failure; one caught part way through its chunks is read again next time. Every other stage files what was
read and is never refused. `batch_size` sizes each batch to the allowance left, at the last batch's cost per conversation, or
at first at the most one read may write. A run past the line skips the tail's paid steps even with nothing left to read;
link backfill runs in `sleep:<cycle>-links` on a drain, so its spend counts.
**A part of the figure is the question steps' (2026-11-27, `QUESTIONS_SHARE` = 15%; the coordinator's reading under the owner's
standing word of 2026-11-26).** Before it, a run that stopped on the line skipped the tail's question steps (the same-name
review, the full-name and typo joins, the second look at open questions, the described landing, the which-one reader) with the
rest of the paid tail, so on an install whose arrivals outrun the allowance they never ran; and on every run on a key those
steps' calls ran **outside** the guard (they opened no drain scope, and their `disambiguation` label is the batches' own
filing, never refused). Now: while the drain reads, the line is the figure less that part and less the dearest call so far
(`SpendGuard._line`; batches are sized to it), so the last read stays out of it. The part is kept only while the steps have
something to read: the first time reading reaches its line, `question_steps.has_work` (each step's own engine-free filter;
questions raised during the run count) is asked once, on a thread of its own (`_start_ask`: the filters read the whole bank and the guard is reached from the event loop; a call at the
line waits for the answer, the drain waits off the loop in `settle_reserve`, and no answer within `ASK_CAP_S` counts as nothing to read); with nothing, reading goes on to the whole figure
(a night with no open question of their kinds reads exactly as before). When reading stops on the reading line,
`_drain` calls `end_reading` (the line is the whole figure again) and returns `_StageOutcome.questions`; the tail then runs
the question steps, **in today's order** (so before the catch-up proposer, as on a full night; the which-one reader after it, as
before), inside `_question_line`: a scope `sleep:<cycle>-questions` registered to the drain, so their calls are counted into
the run and, by scope (`sleep_spend.QUESTIONS_SCOPE`, read by `providers._spend_line`), admitted or refused against the whole
figure whatever stage label they carry. The same scope holds them on a run that read everything under the line. Every other
step that asks a model (In short, the web check and light context, link backfill, a recording's read, the books' read) stays
skipped as at any limit; a stop on a plan's limit, a Pause and a Cancel are unchanged. A refused call is an `EngineExhausted`
(`SpendLimitReached`), which each step already handles as a plan limit is: what it read stands and what it did not read
stays for the next allowance (a Continue is a new allowance; the steps' own marks stop them reading again what they read).
The run's record says it in counts (`questions_room`, `question_steps: {calls, settled}`, `sleep_runs.note_question_steps`)
and the log says "reading stopped to leave room for the question steps" and what they used; the pause sentence is unchanged.
**The bound is unchanged:** the figure plus the one call a line may be passed by (a question call is a few cents), because
the steps' calls are admitted only below the whole figure. A charged call whose cost cannot be read stops the
run like a model with no price (fail closed), before any read when the models are known at the start (`guard_for`), else at the
first unpriced call. A Continue is a new allowance; a scheduled run waits for that click, while one paused on `restart`,
`engine` or `busy` is replaced with a fresh allowance. **Only runs are covered:** Ask, the inbox's tidy and catch-up, a click's
web sweep, repairs and the quick read are not limited (the help says so) and are in the ledger at what they cost. One click's
web sweep on a metered key is capped at `web_check_per_run` (`capped_at`).
**Comparing with the plan.** `benchmarks/engine_parity.py` runs the same synthetic conversations through the production drain
on a scratch bank per engine and compares pages, claims, evidence spans, questions and failures, with what Past reads would
show. The one real run, once a key is entered (about $0.02 on Haiku 5.5, 19 calls, about 94k input of which 16k uncached,
about 26k output, measured from the plan leg):
```sh
api/.venv/bin/python -m benchmarks.engine_parity run --leg plan --model haiku --out /tmp/cicada-parity/plan
api/.venv/bin/python -m benchmarks.engine_parity run --leg key --model anthropic/claude-haiku-5-5 --out /tmp/cicada-parity/key \
    --key-file ~/.cicada/secrets.env --max-input-tokens 40000 --yes-spend
api/.venv/bin/python -m benchmarks.engine_parity compare /tmp/cicada-parity/plan /tmp/cicada-parity/key
```
**Connectivity (owner, 2026-10-07):** failed CLI transport diagnostics (routing discovery, exhausted reconnect
warnings, DNS, refused/reset connections and offline/network errors) become `EngineConnectionLost`, a retryable
`EngineFailed` subtype. The existing one-retry/2-second policy then pauses with Continue; repeated connectivity
loss never consumes an episode's timeout/parking attempt. Detection includes empty/non-JSON failed output and
the reading engine's connection-retry metadata. Completed turns that recovered from reconnect warnings remain
successful; sign-out, model, quota and billing diagnoses outrank old reconnect notices. Raw diagnostics remain
available in Details, while the page speaks provider-neutral pause/fix copy.
Routing-discovery authorization/account errors and the reading engine's authentication/login and low-credit
diagnoses are explicitly non-transient. Failed-turn warning events only inform connectivity detection, not model,
auth or quota matching; a timeout stays a timeout despite an unrelated unsupported-config warning.

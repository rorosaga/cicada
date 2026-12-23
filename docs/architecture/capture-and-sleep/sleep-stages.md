<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: the stages and edited conversations

### Sleep — 5-stage nightly batch
1. **Entity & relationship extraction** — LLM over episode chunks, structured output.
2. **Entity resolution & dedup** — exact name, fuzzy match, embedding similarity, LLM disambiguation
   (bounded concurrency, decisions in order; a recorded alias brings its page to the judge; see below).
   Two people whose names already tell them apart never reach the judge (`given_names.apart`, G209 2026-12-22): both names
   full and no first name of one able to be a first name of the other, or "Jr" against "Sr", or two surnames of which only
   the last differs. A nickname, a short form, an initial, a typo, another language's or alphabet's form, a title and a
   surname ("Professor Rehn"), a description or a name of one word still goes to the judge, and an alias either side carries
   counts as its first name. Its table of name forms only ever opens the question. **Known limit:** a nickname it lacks
   ("Sprout" for an Olaf) heard before anything ties it to the person makes a second page; nothing is mixed.
3. **Conflict resolution & pruning** — each updated page's write call (no prose contradiction check since G98),
   temporal decay applied (pages' calls overlap, results applied in order; see below).
4. **Pattern detection & skill extraction** — recurring patterns distilled into skill entities, each written only
   with the conversations it came from (see *A skill page carries its conversations*).
5. **Nudge generation, clarification queue & versioning** — snapshot, git commit.

**Off the event loop (G238, 2026-11-05).** Sleep runs on the backend's loop, so anything it does between two awaits
holds up every request. A run's bank-wide reads go through `asyncio.to_thread`, and Stage 2 runs whole on a worker thread
(`entity_resolver.resolve_off_loop`) on a loop of its own, because its lookups and its deferred writes are woven between
its judge calls. Only those calls go back to the backend's loop (`_on_engine_loop`), where the engine's clients,
subprocesses and plan-limit state live; the context travels with them. The batch awaits the thread, so the stages' order,
the write window and the clean-tree slot do not change. A cancelled batch tells the thread through its `cancel_check`,
and `resolve` then writes nothing. The pending store answers by name from one index per change of the file
(`pending_store.held_line`, `apart_of`; `load` still parses every line, for a caller that wants them all). A new
bank-wide read in a coroutine belongs on a thread: `test_sleep_stage5_off_loop.py` lists the steps, and `make test-bench`
asks `/healthz` over a socket through a whole batch at 8,500 pages (`test_stage2_off_loop.py`).
**What a stall costs (measured on a real socket, `test_capture_survives_a_stall.py`).** The listener still accepts, so a
hook hears nothing rather than a refusal. A Stop gives up at 3 s and spools; a per-turn post from this machine does not
spool. Both still land once, because the loop serves a request the client abandoned when it wakes, and the writers are
idempotent. Only a backend that dies before it wakes loses an unspooled turn.

**The parts of a long conversation are read side by side (G171, 2026-12-22).** A conversation longer than one part
(`CHUNK_SIZE`) is read part by part, and no part's prompt holds another part's answer, yet they ran one after another: 54
minutes of one day's Sleep. `side_by_side.Lanes` now sends a conversation's further parts while fewer than `PARTS_TOGETHER`
(4) reads are in flight over the batch; conversations start as before, up to `MAX_CONCURRENCY`, and a plan stays under
`agent_max_concurrency`. The prompts are the same and the answers are joined in the conversation's order, so what Stage 1
returns is byte for byte the serial read's. A part that fails fails the whole conversation, as before: no further part
starts, those in flight finish, and of several failures the engine's own (a plan limit) is reported before the
conversation's, so a limit is never counted against it (`test_parts_side_by_side.py`).

**The value checks overlap too (G171, 2026-12-22).** `value_alignment.align`, `value_ended.plan` and
`replaced_relations.plan` asked one question at a time (25 minutes of the same day) though no page's answer rests on
another page's. Each now goes in rounds of at most `side_by_side.TOGETHER` (4) calls: every page's reading, then the checks
it proposed, then the second readings, then theirs. The caps are counted and the audit is written in the pages' order, so
prompts, joins and audit are the serial run's (`test_values_side_by_side.py`). A call that fails starts no further one in
its round; a page with an answer missing keeps its words, the pages already answered keep their joins, and no claim is
lost. The calls run on threads, so nothing they share is changed until the round is over.

**A conversation is never marked read while its facts are lost (G286, 2026-12-21).** Stage 5 writes what Stage 1 read in
several steps, each behind its own `except`, and then marks the conversations read. A failed claim step used to be one log
line: the facts were gone and the run said "Completed". Now (`api/services/facts_owed.py`):
- **Saved first.** Before Stage 5's first write the batch's extraction, Stage 2's name map and Stage 4's held skills go to
  `<bank>/pending_facts.jsonl`, one line a batch. If that write fails the batch stops there: no page is touched and every
  conversation still waits. The line leaves only when every step it covers has landed: held skills, unnamed meeting
  voices, a save's `about` links, the claims (one page or the waiting-names list failing counts), the questions the claims
  raised (a value in conflict may live only there), and book statuses.
- **Tried again at once, then by the next run.** What fails twice stays owed, and the next run of any kind writes it before
  it reads anything (`_write_owed_facts_safely`), in its own commit under the models that read it. No model is asked, so a
  night with no engine or a paused run still pays it. One conversation that can never be written holds up no other.
- **Replayed, not read again.** The pages' prose is already written by then, so a second read would say it twice and pay
  twice. A claim id is a hash of what it says, and one already on a page is skipped (`skip_written`), so facts arrive once.
  The exception is an edited conversation: it stays unread and is read again where it changed, with the usual second try
  and parking.
- **A run that dies.** Killed after the pages were written, the next run finishes the batch and marks it read; killed
  before, the conversations are simply still waiting. A commit git refused is made by the next run, as Sleep's.
- **Said.** `/sleep/status` carries it as `indexWarning` ("Some of what Cicada read in 3 conversations could not be written
  to your pages yet…"), read from the file, so a restart still says it. A correction that could not reach a page's text is
  said the same way for that run.
- **Deleted with its conversation:** `episode_forget.facts_text`, on the file and on its history.

Of the caught errors in `sleep_cycle.py`, only what can be rebuilt may be silent: a derived view, a poll or an upkeep step
that finds its own work again by scanning the bank, a picture, a count.

**An edited conversation is read as a revision of itself (G104, owner 2026-11-03).** Many sources re-stage an episode
Sleep already consolidated — an edited note or meeting transcript, a chat whose 48 h window is re-posted, a re-imported
export upgrading in place, a resumed session — and `episode_staging` rewrites it in place with `processed: false`.
Measured before this (scratch bank, Claude plan at haiku, four synthetic notes consolidated then edited in place): the
second Sleep re-read all four whole (8 calls, 42,142 input tokens); every one of 10 spans into the four read `stale`
and 5 claims gained a second span beside it; the removed line's claim stayed open; the whitespace-only edit asked a
conflict question ("MIT" vs "MIT license"); four names said once in unchanged lines got pages (the link rung, with a
page now existing); the page prose kept the old fact beside the new. `episode_revision` makes the edit a revision:
- **The version last consolidated is git's.** The stager's edit-in-place record (`revised: {count, at,
  previous_hash, consolidated_hash?}`, `episode_staging`, G95) names it: the committed version whose `content_hash` is
  `consolidated_hash` (consolidated by Sleep or an agent). Sleep refreshes `consolidated_hash` to the body it retires
  (`episode_revision.mark_consolidated`, under `episode_lock` in `_mark_episodes_processed`) and never starts a record
  on an episode that was never edited. With no record (a transcript, a writer that does not stage) the prior is the
  version committed `processed: true, processed_by: sleep`. Each loaded batch's waiting episodes are read at the bank's
  `HEAD` in one `git cat-file --batch` (no capture writer commits by default, so `HEAD` holds it until Sleep's next
  commit). With the capture log published (G132 51e) capture commits are newer, and a live session is committed far
  more often than Sleep reads it (2026-12-07: the read 25 to 140 commits back, missed by a 20-commit walk and read
  whole again, unlogged). An episode marked read before (Sleep's `read_at`, kept through every re-queue, or a `revised`
  record) is looked up at any depth (`_read_version` / `versions_around`): the commit after the read version drops one
  of the header lines that make it the read one (`processed: true` with `processed_by: sleep`, or with the record's
  `content_hash`), so `git log -G` over those lines names that commit, a page of 8 at a time, and its parent holds
  the version. One with neither mark (never read, or read before `read_at` existed) is walked 20 commits back, as
  before. A parser's version (`processed_by: parser`) is never a prior. No git, or no such version: read whole, as
  before; a marked episode whose version git does not hold is counted in an INFO line. Reads only.
  `source_edits._prior_body` finds the body an agent's edit replaced the same way (the commit that brought its
  `content_sha` in).
- **The diff is by line, on the words** (`difflib`, whitespace ignored): `changed` ranges in the new body, `removed`
  ranges in the read one. Only whitespace moved is a **no-op**: no engine call, the spans re-anchored, the episode
  retired. A pure removal also reads nothing.
- **Stage 1 reads what changed** (`windows`): each changed range with 2 unchanged lines after it and at least 2 lines and 4,000 characters before it, merged; past 60%
  of the body the whole body, except a transcript's (`capture_kind: transcript`): a session only grows, so it reads
  its new turns however much it grew (2026-12-07). Each window carries `REVISION_NOTE` ("this conversation was edited after it was read…").
  Evidence is still located against the whole stored body. Of the answer, a relationship or value located only in
  unchanged text, and a name said only there, are the first read's and dropped (`keep_changed`): a re-read is never a
  second chance at promotion. One with no locatable span is kept — provenance never blocks memory.
- **Stage 3, before the reconciler** (`reanchor`): every span into a revised episode minted on the read version (its
  hash, or a grown prefix of it) is located again in the matching lines of the new body — exact, whitespace,
  case-insensitive, never fuzzy — and takes the new offsets and hash. An open claim whose only support is spans the
  new body no longer holds is marked; never one another conversation also says, the person's own (`is_human`), an
  agent's write (`recorded_ts`), an event, a record, one with a `reasoning` entry or a span on an older body for that
  episode, nor anything in a transcript (`capture_kind: transcript` drops old turns by its session cap, not by
  revision).
  Before it, a claim the edit would withdraw or cannot place (a `reasoning` entry: its quote never located) has its
  words looked for, on two readings, in the version read and in the other conversations its pages cite
  (`revision_support`, "Where a withdrawn fact is still said" below).
- **The same source revising itself is not a conflict** (`claim_reconciler._place_claim`, `revised`): a new value read
  from that same episode closes a marked claim on its slot (`superseded_by`, the owner's-words rail `may_close` still
  holding) — no question. A value from any OTHER conversation meets the trust table as before: a later conversation
  saying something different is an update or a conflict, which is how memory evolves.
- **After the reconciler** (`settle`): a marked claim stays open when another conversation read in the same batch now
  supports it (its evidence or `source_episodes` cite another episode — an unsent message splitting a Messages sitting
  does this), or when the revision said it again: Stage 3 reports every marked claim it reinforced from that revision
  (`revision_restated`), whatever the evidence kind — an unlocatable quote arrives as `reasoning`, which `_reinforce`
  drops for a conversation the claim already cites (R8), and is still a restatement (provenance never blocks memory). A
  restated claim with a located new span keeps only that span. Every other is withdrawn by a born-closed `retracts`
  record (`authored_by: cicada`, reason "The conversation this came from was edited and no longer says it.", evidence
  `reasoning` on the episode with the revision's body hash) — never deleted.
- **The same conversation.** The episode keeps its id, so the 2+ conversations rule, promotion and decay credit count
  it once; `processed_by` stays `sleep`. A revision Stage 1 failed to read stays queued with its claims untouched.
  The claim pipeline logs the counts (spans re-anchored, no longer in the text, replaced, withdrawn).
- **A span minted on another version** (2026-12-08, `episode_revision.place_older`): a session that grew while Sleep
  read it is committed unread, and an agent's claim can cite a session mid-way, so a span may name a version that is
  neither the one Sleep read nor a prefix of it. Before re-anchoring, the version git holds under the span's hash is
  found in the episode's own history (`minted_versions`, newest first, at most 200 commits) and the words are placed
  from it by the same rule; not found, the span stays and closes nothing. A version git holds is read with the
  newlines a file read gives (`_split`: CRLF to LF, as `Path.read_text` does), so a conversation with CRLF lines hashes
  as its live body did; before, none of its spans was ever on the version read.
- **Measured after** (the same four notes, Claude plan at haiku): the second Sleep made 5 calls, 22,927 input tokens
  (extraction ran for the two edits with new words only), 0 questions, 0 pages, 5 spans re-anchored, 1 claim withdrawn
  (the removed line), 0 duplicated spans. `test_episode_revision_sleep.py` pins the four cases on the engine seam
  (2 extraction calls, the changed value superseded with no question).
- **Left (G104):** a transcript's replaced reply (Cursor's final reply for a generation) closes nothing; a held claim
  only the removed text said keeps its span `stale` in the pending store rather than being closed there. The prose,
  the section rows and the held spans are slice 2, below.
- **A stale date beside the corrected one: measured, three fixes tried and dropped, a fourth built for the date shape (2026-11-24, 2026-11-25;
  `benchmarks/consolidation/revision_e2e.py`).** A claim the first read wrote from one line but dated (or named) from
  another keeps its span on the unchanged line, so the span test never marks it; and the re-read words the
  relationship under another predicate (`is-moving-to`, then `moves-to`), which is another slot, so `redated` never
  meets it. The old date stays current beside the new one. Of 62 stored failures of the consolidation benchmark's own
  edited conversation, 55 have this shape. On 17 invented two-night stories through real Sleeps (plan, Sonnet main,
  Haiku judge; 10 runs): wrong in 49 of 170: a corrected date 29 of 70, a corrected name 18 of 20, a removed sentence 2
  of 20; a corrected number, an added sentence and a fact a second conversation also says, 0 of 60.
  Three designs were built and measured, each was broken by an independent review with scripted readings, and none
  is merged:
  1. *A rule on the words:* close a claim whose day, number or name the removed text says and the new body does not.
     0 of 170 wrong on the stories, and it withdrew claims that are still true: a `Date:` header removed withdrew every
     claim of the conversation; "3 may attend" read as the 3rd of May; a date rewritten in words or another language, a
     corrected spelling and a reformatted number all counted as gone.
  2. *A rule picks candidates; the re-read (same subject and object, another day) or one main-model reading with
     code-checked quotes closes them.* 4 of 119 wrong, and it closed relationships still stated: a correct "the day
     changed" reading closed the relationship when the re-read wrote nothing in its place, and a re-read claim about a
     visit superseded a move to the same place.
  3. *Never close what is still said: a verified reading only takes the stale day off the claim; a name closes only
     beside the re-read's replacement.* Dates 0 of 28 wrong, names unchanged (6 of 8 wrong). The day came off for good:
     a claim's id embeds its day, so the same relationship stated again (the edit undone, or another conversation)
     merges into the dayless claim by id and nothing restores the day; a conversation read the same night that states
     the day lost it too; a held claim released after losing its day was stamped with the run's day; and the record of
     the day taken off lived only in the run's return value. The name path closed a claim beside any same-subject claim
     from the changed lines, and "the name is gone" compared whole tokens, so an inflected form, a translation and a
     script written without spaces all read as gone.
  What the three teach, for whoever takes it next: (a) words in the text cannot decide what a conversation still says:
  a day number, a month's first letters and a name's spelling collide with ordinary text in every language; (b) the old
  claim must never end with nothing in its place; (c) clearing a field in place is unsafe while a claim's id carries its
  day and a merge never restores one; (d) a rule about a name must read the page's aliases and substrings, never whole
  tokens.
  **The fourth, for the date shape only (2026-11-25, `revision_pairs`): act where the re-read's claim meets the old one,
  on two readings.** A *pair* is an open page claim this one edited conversation alone says (`episode_revision._closable`;
  never a value, a number, an event, a record, the person's own or an agent's, nor a capped transcript) and a claim of the
  same revision's re-read with the same subject, object, context and speaker, ANOTHER predicate, and a start or end the
  old one does not carry that the changed lines say (`says_day`, the test `redated` already makes of the new claim),
  while no start or end of the old one that the new one lacks is still said by the conversation as it now stands
  (2026-11-26, `revision_pairs.moved`: "8 December (she first planned 5 December)" says both days, so neither moved and
  no pair is read; a text that keeps the old day as a former plan therefore leaves both claims open, as before this
  rule, even where the readers would have been right). A claim that has since taken another claim's place by anything
  but this conversation's own revision (the person's pick in the inbox, an ordinary update) is never a pair
  (`revision_pairs.won_elsewhere`, the fifth review, below). The cheap tests run first and each day is read once per
  revision (`revision_pairs.Said`; nothing is computed past either cap, and a stop is asked for before each re-read
  claim is compared): on a page of 3,000 claims and a revision of 20 dated re-read claims the step took 39 s, now
  0.1 s. Before Stage 2 opens the write window (pages read only), Sleep's small judge is shown each revision's pairs (at most 8
  a revision, 12 revisions a batch) with the words each fact was recorded from, the edit and the conversation as it now
  stands, and asked whether the two word the SAME relationship or two that can both hold; the cycle's main model is asked
  the same of the pairs the first called the same. One call per reader per revision with pairs, none without; metered as
  `revision_pair` (`sleep_spend.LINE_STAGES`), through `providers.resolve_llm_fn`. Only the answer `"same"` from both
  counts; a "different", anything unreadable or a failed call leaves both claims as they were. After Stage 3 and
  `settle`, `revision_pairs.apply` replaces the old claim the way the same-slot replacement does (`_close`: closed,
  `superseded_by` the re-read's claim, which `supersedes` it; audit `revised` with `why: edited_same_relationship`,
  kept by `telemetry.record_audit` and counted in the batch's Corrections record), every condition checked again then:
  the old claim still open and still this conversation's alone (a conversation read the same night that says it keeps
  it), the re-read's claim open on the same page, not merged into a closed claim, superseding nothing else, citing this
  conversation and carrying the judged day; one re-read claim replaces at most one old claim. Nothing is cleared,
  re-dated or written that the re-read did not write. Held claims are paired too since 2026-11-26 (below).
  **The worst a wrong reading costs** (both readers always "same"): one claim of this conversation superseded by another
  claim of this conversation about the same two things, carrying a day it now states — a move closed beside a visit to
  the same city the edit put in (`test_revision_pairs`).
  **Edited back (2026-11-25, `claim_reconciler._edited_back`): a claim closed only because this conversation corrected
  itself, which a revision of the same conversation now states again, is current again.** Before, an edit undone ended
  on the corrected day alone: the re-read restates the first claim exactly, its id carries its day, and it folded into
  the closed claim (`_reread_twin`, "a re-read never undoes a close") — on the pair rule's path and on the same-slot
  path (`redated`) alike. Now, when the restated claim's closed twin was closed as `superseded_by` a chain of claims that
  rest on this one conversation alone (never the person's, an agent's, a record, an ending, an event, recovered
  history), the chain ends in an open claim, the restatement is heard in that conversation only, and that conversation
  is a revision read in this run that may close, the restatement is born under an id of its own (the closed claim's id
  is taken; `_fresh_id`, the same on every run) and meets the open claim in the ordinary table. **The conditions as they
  stand after the fourth review (2026-11-26)** — the restatement is born only when all hold, otherwise it folds into its
  closed twin as before: (1) the chain above, this conversation's alone, ending in an open claim, **every closed link of
  it, both ways, marked as closed by this conversation's own revision** (`closed_by_revision`, 2026-11-26, below); (2) the text says it
  was edited back: the restatement is not a copy of that open claim (the same slot, object, start and end — a claim is
  never superseded by a restatement of itself, on any route), and where the two carry other days, the restored day is
  said by the changed lines and none of the open claim's days is still said by any line of the conversation
  (`revision_pairs.moved`, the pair rule's own condition) — this strict test where the open claim sits in the
  restatement's own slot and would give way at once; under another wording the restatement is only born beside it
  (the fifth and sixth reviews, 2026-11-26, below); where the days are the same (a value), the open claim's own words
  are gone (`revised`); (3) the re-read states it; (4) the open claim may give way by a rule that already exists —
  the same-slot replacement (`redated`), the removed text's (`revised`) or the pair rule (`revision_pairs.meets`). On
  the pair rule's path the reading comes after Stage 3, so the restatement is born before it: if both readers call the
  two the same the open claim gives way; a "different", a failed call or a split reading leaves both days open, which
  is exactly the end `origin/dev` reaches on the same text (a failed reading settles nothing). Accepted limits: a day
  the date reader cannot find counts as not said, so a day still stated in words it does not read leaves the rule as it
  was. **The fifth and sixth reviews (2026-11-26): the text test is chosen by what a refusal costs.** (a) *A true
  undo was refused* (fifth): the undo test asked the whole conversation whether the edited day was still said; with
  another line saying that day of something else ("My exam is on 8 December"), or the agent's reply to the edit kept,
  the restored claim folded into its closed twin and, where the pair rule had made the correction, the edited day
  stayed current alone — worse than before the pair rule, which left both open. A test of "this edit" instead (the
  changed lines say the restored day and not the edited one, and the text taken out said the edited one) was broken by
  the sixth review: an unrelated line about the 8th replaced by "She first planned 5 December" closed the current
  claim in its own slot with no reading, and "5 December, not 8 December" was still refused. A day's words cannot be
  tied to one relationship, so no test of the words tells a mention from an undo. What stands: **in the open claim's
  own slot** (it would give way at once, with no reading) the strict test, whose refusal leaves what happened before
  this rule; **under another wording, where the pair rule itself closed the twin**, the restatement is born whenever
  the changed lines say its day and the same re-read does not state the open claim too (then the conversation says
  both and nothing was undone), and nothing is closed except by the pair rule's own test and two readings — both open
  is what there was before the pair rule, never the edited day alone. So a true undo beside another mention of the
  edited day ends with both days open under another wording, and on the edited day in the same slot (as before this
  rule); "8 December (she first planned 5 December)" read as both days changes nothing. (b) *A claim that has since won against another is not this
  conversation's to replace.* The person picks the claim that took the correction's place over another conversation's
  claim in the inbox; the pick leaves no word of theirs on the winner (only its confidence), so the edited-back rule
  and the pair rule read it as this conversation's alone and replaced it on a later edit. Every close writes
  `supersedes` on the claim that won, and only a revision's close carries the mark, so
  `revision_pairs.won_elsewhere(claim, conversation, page)` is: its `supersedes` names a claim of the page whose close
  this conversation's revision did not make. Such a claim is never offered as a pair (no reading is spent), never
  replaced by `apply`, and never gives way to an edit back (in its own slot the restatement folds as before; reworded,
  it is born beside it and both stay open). The same-slot rule (`redated`) was unchanged and could still replace such a
  claim, as before this change, until the pick got its own mark (2026-12-06, `Claim.picked`, below). **F3 closed (2026-11-26): only a close the revision rules made is ever undone.** The fourth review found that
  the person's pick in the inbox (`inbox_service`'s conflict answer closes the loser as `superseded_by` the winner),
  Sleep's own settle through the same resolvers, or an agent's, between two claims resting on this one conversation,
  read exactly like the conversation's own correction (the fields coincide), so a later edit restoring the other day
  undid it. Now the revision rules mark their own closes (`closed_by_revision: <the conversation>`, written last by
  `_close_by_revision` for the same-slot, removed-text and pair rules, and by `settle`'s withdrawal; dropped by any
  later write to the close, `storage.md`), and `_edited_back` requires that mark naming this conversation on the closed
  twin, on every closed link up to the open claim, and on every earlier link that names it back; one unmarked close
  anywhere and the restatement folds into its twin, as before the rule. A bank written before the mark has none, so it
  is never edited back (`origin/dev`'s end). `inbox_service` is unchanged; its close goes through `_close`, which
  drops a mark. `test_a_pick_the_person_made_in_the_inbox_is_never_undone_by_an_edit_back` drives the real resolver.
  Recorded then, closed 2026-12-06 (`Claim.picked`, below): the same-slot rule (`redated`) replaced a claim the
  person picked as the *winner* when the same conversation was edited to a third day under the same wording; the
  pair rule and the edited-back rule did not (`won_elsewhere`, above). Nothing is reopened in place: history reads A, then B, then A again, a chain with no loop
  (`supersedes` points back at each step), the closed claims untouched. The departure rule (`_departed_on`) does not
  read this conversation's own chain as a departure. The close is recorded where the correction's was (audit
  `revised`, `why: edited_back`, in the ledger and the Corrections record). A close by another conversation, the
  person, an agent, an ending or decay is never undone, and a re-read that is not such a revision undoes nothing.
  **Measured (2026-11-25, plan, Sonnet main, Haiku judge, `--clock 2026-11-25`).** The 17 stories, 4 runs: a corrected
  date wrong in 9 of 28 (before, 10 runs on the code without either rule: 29 of 70); a corrected name 8 of 8 (18 of 20);
  a removed sentence 0 of 8 (2 of 20); the other three shapes 0 of 24 (0 of 60). The date gain is inside the spread:
  of the 29 before, 1 had its stale claim on a page other than the owner's, the shape the pair rule reads; 24 were
  claims held under a name with no page yet, which neither rule touches, and the rest were the owner's own claims about
  helping with the move, which the re-read does not restate. The pair reading fired 3 times in 4 runs (one pair, two
  calls, "same" twice, replaced each time). The ten review stories, 2 runs: 14 of 14 right on the seven shapes the run's
  day does not touch; `date_words` and `date_language` read "never made" because their text writes an absolute date the
  expectation dates from the run's day (rescored at the day they were written for, no model: 4 of 4 right); `undone`: both days current in both runs — its person had no page, the claims were held. Four
  invented edited-back stories whose person has a page (A, B, A twice; A, B, A, B; A, B, C), 1 run: 4 of 4 right; the
  rule fired 6 times (3 relationships, 3 dated values), the pair reading 4 times. The benchmark's edited conversation
  (`U4`, 3 legs each, the same day): right in 1 of 3 before and 1 of 3 after; its person's page is made the night the
  edit is read, so the old claim is a held claim released onto the page in the same pass and neither rule meets it;
  every other measure within the spread (span rate 1.0). Left then: the held claim (and one released in the same pass)
  whose relationship the re-read words under another predicate — the shape of the benchmark's `U4`, of 7 of 9 story
  failures and of `undone`.
  **The pair rule reaches a claim wherever it waits (2026-11-26).** `candidates` also reads the claims held under a name
  with no page yet (`revision_pairs._held_pool`: as the store holds them before the pass; a held claim whose id its page
  already holds is offered once, as the page's), under the same conditions and the same two readings; the verdict
  remembers the line it waited on and the old claim as it was judged (subject, object, start, end). Where the old claim
  is when the replacement is applied decides how: (1) *on a page* — `apply`, as above; (2) *released onto its page in
  this same pass* (the name got its page tonight, the benchmark's `U4` shape) — `apply` closes the very claim object the
  pass released from that line (`revision_pairs.Moved`, built in `claim_pipeline` from the claims `_releases` offered;
  matched by identity, never a look-alike the page already held), its subject and object re-keyed as the release
  re-keyed them (`pending_store.repointed`), exactly as a page claim is closed; (3) *still held* once the store has
  settled (release, then hold) — `apply_held` takes it off that ONE line (`pending_store.replace_held`, under the
  store's lock) only when the re-read's claim is held in the same line in its place: open, superseding nothing, the same
  subject, predicate wording, object, context and speaker, the judged day, citing this conversation, one new claim for
  one old; and only when the old claim is still what was judged and still this conversation's alone, read after this
  pass's hold merged any other conversation that also says it. Nothing in a held claim is cleared or re-dated; the line
  keeps no closed claims, so the old one leaves whole, as the same-slot rule's held claims do (`_move_held`); its record
  is the ledger's `revised` row with `held` (and `why: edited_same_relationship`) and the batch's Corrections record,
  neither of which a promotion deletes. A second run over the same state changes nothing, held, released or promoted
  in between. An edit undone while the name has no page needs no rule of its own: the old claim left the line whole,
  so the restored wording is a new claim that meets the correction by this rule or the same-slot one.
  **Measured (2026-11-26, plan, Sonnet main, Haiku judge, `--clock 2026-11-26`).** The 17 stories, 4 runs: a corrected
  date wrong in 5 of 28 (9 of 28 on the branch before this step, 29 of 70 on the code without either rule); a
  corrected name 7 of 8; a removed sentence 2 of 8 (the same story, a value on another page, in two runs in which the
  pair rule read nothing or something else; 2 of 20 before); the other three shapes 0 of 24. All 5 remaining date
  failures are held claims the rule's own conditions leave alone: a value dated from the old day (values are never
  paired), the re-read naming the object another way (a factory's name translated: another object), a re-read that
  wrote the day only as a value, and a relationship to another person dated from the move line. The pair reading fired
  in 3 of 4 runs, 6 pairs, 12 calls, "same" at both readings each time, 6 replaced (1 on a page or released, 5 held), no
  story made wrong. The ten review stories, 2 runs: 20 of 20 right, `undone` included (both runs; no pair reading fired,
  the re-read kept its wording and the same-slot rule acted). The benchmark's edited conversation (`U4`, 3 legs each,
  the same day): before (`origin/dev`) both days current / right / right; after right / right / old day only (that
  leg's re-read wrote no claim of the new day at all, so nothing could take the old one's place); no pair reading in
  any leg (the re-read kept the first wording twice, the same-slot rule replaced it); every other measure within the
  spread (span rate 0.99 to 1.0, others' words 7 of 7, pages right 9 of 9 after).
  **Measured with the mark (2026-11-26, F3 closed; plan, Sonnet main, Haiku judge, `--clock 2026-11-26`).** The mark
  only narrows the edited-back rule, which no two-night story reaches, so the stories should not move, and did not past
  the spread. The 17 stories, 3 runs: a corrected date wrong in 3 of 21 (5 of 28 before this step, 29 of 70 on the code
  without either rule), all three held claims out of the rule's reach as written above: the object named another way (a
  factory's name translated), the new day written only on another name (the move as a page of its own), and the new day
  written only as a value; a corrected name 4 of 6 (7 of 8); a removed sentence 2 of 6 (the same value story); the
  other three shapes 0 of 18. The pair reading fired in 3 of 3 runs, 8 pairs, 14 calls, "same" at both readings each
  time, 8 replaced (1 on a page, 7 held), no story made wrong. The ten review stories, 1 run: 10 of 10 right, `undone`
  included. The four edited-back stories, 1 run: 3 of 4 right (4 of 4 before); the fourth's last re-read wrote the
  restored day only as a value under a new name and no relationship at all, so there was nothing to bring back. Every
  close in the other three chains carries the mark, and the rule fired 5 times (2 relationships, 3 dated values; 6
  before, the difference being one chain the pair rule settled instead because the re-read reworded it).
  **After the fifth review's fixes (2026-11-26, plan, 1 run each; the sixth review's change touches only the
  edited-back rule's text test, covered by its engine-free tests and the three reviews' scripts).** The 17 stories: a
  corrected date wrong in 2 of 7 (the new day written only as a value; the object named another way), 3 pairs read,
  3 replaced; the four edited-back stories: 4 of 4. Over every run since the rule reached held claims: a corrected
  date wrong in 10 of 56, against 29 of 70 without either rule. **On the key (the same day, 3 runs of the whole
  benchmark, Sonnet main, Haiku judge, $2.34):** nothing worse — updates 13 / 14 / 13 of 14 (one value restated in
  another language left both current, as in 31 of 175 stored runs before this change; one old value stale, also seen
  before), the edited conversation `U4` right in 3 of 3, every other measure at its ceiling or inside the stored
  spread, 0 integrity breaks, $0.78 a run. The pair reading ran 0 times in those three runs (the re-read kept the
  first wording, where the same-slot rule acts), so **the benchmark shows no gain from this change, only no loss**:
  the gain is what the two-night stories measure.
  The stories and their runner are in the repo: `revision_e2e_stories.json` (17 shapes) and
  `revision_e2e_review_stories.json` (the ten shapes the reviews attacked). Also found and left: a held claim dropped
  because its span went leaves no record of why (`pending_store.drop_held`), and a held name whose spelling is corrected
  loses a claim from an unchanged line.
  **Three shapes closed further (2026-12-06, G104: a corrected name, a day written only as a value, a pick).**
  Re-run first on `origin/dev` with Haiku as the main model and judge (8 runs, `--clock 2026-11-24`): a corrected date
  wrong in 18 of 56, a corrected name in 16 of 16. Sorted by shape, the date failures were (a) the new day written
  only as a value ("move date: …") while the relationship kept the old day, (b) a second relationship the same line
  dates (the person helping with the move, driving the kiln over) that the re-read did not write again, and (c) the
  thing named another way (the move as a page of its own, a subject with a surname added). Every name failure was one
  shape: a claim read off an unchanged line ("she was recommended by Perrin", "the cabin belongs to Oskarsen") whose
  other thing the changed line named, so its span never moved and nothing met it.
  1. **A corrected name: the same words now naming another thing, on two readings (`revision_pairs`, `NAME`).** The
     re-read already wrote the corrected fact from the unchanged line (a debug dump of its answers showed "Perrin
     recommended Dr. Imrie" in each run) and `keep_changed` dropped it as the first read's. Now such a relationship
     (span only in unchanged lines, not dated there, one of its two things named by the changed lines, case folded,
     as a substring) is kept **as a candidate only** (`episode_revision.NAME_KEY`): its names never count as named
     here, and it is dropped before Stage 2 (`revision_pairs.keep_paired`, again at the claim pipeline's door) unless
     both readings agreed. A *name pair* is that candidate, whose object's name the changed lines say, and an open
     claim this one conversation alone says (`_pairable_old`: never a value, a number, an event, a record, the
     person's own or an agent's, nor a picked claim) about the same subject, context and voice, naming another object,
     read off the same words (`same_words`: the old span carried onto the body across unchanged lines by
     `_relocate`, never fuzzy, overlaps the new one), and whose object no line of the conversation names any more
     (the page's or held line's name and aliases as substrings, never whole tokens: a name still said anywhere is no
     pair and costs no call). The predicate may be worded otherwise. The two readers are asked in their own prompt
     whether the edit changed which thing those words are about (`NAME_PROMPT`); only "same" twice counts, and then
     the candidate is written and takes the old claim's place by `apply` / `apply_held`, exactly as a day pair
     (audit `revised`, `why: edited_same_words_other_thing`). **The worst a wrong reading costs:** one claim of this
     conversation, read off words the conversation still holds, superseded by another reading of those same words
     naming a thing the edit put in, while the old thing is named nowhere in it. **Not covered:** a renamed
     *subject* ("the Skarholm cabin is owned by Oskarsen" kept as the cabin's claim) and a value about the renamed
     thing; held claims of two different names cannot be swapped on one line.
  2. **A day written only as a value: the re-read is asked for the relationship (`episode_revision.REVISION_NOTE`).**
     The note shown before each revision window now also says: where a changed line corrects the day something
     happens, write again every relationship that day dates, with the corrected day as its STARTS or ENDS, including
     one on an unchanged line and one about helping with it; a value holding the day is not enough. The rules that
     already exist then meet it (`keep_changed`'s `dated`, `redated`, the day pair). No code decides from the value.
  3. **A pick is never replaced by an edit (`Claim.picked`, `storage.md`).** Reproduced on the live path first
     (`test_revision_picked`: the real inbox resolver, then real Sleep passes): the person picks 8 December over
     5 December; the conversation is then edited to say 10 December under the same wording; `origin/dev`'s same-slot
     rule (`redated`) closed the pick and made the 10th current. The resolver now marks the winner of the person's own
     answer (`picked: <day>`; never Sleep's settle) and no revision rule replaces or withdraws it: the same-slot day
     (`redated`) meets it as a restatement (the pick stands, the edit's span joins it, as before that rule existed); a
     value the edit took out (`revised`) is asked about instead (a conflict question; the table would otherwise close
     a pick as an ordinary update); a removed line keeps it (`settle`, as another conversation's support does); the
     day pair and the edited-back rule read it as a win (`won_elsewhere`). Accepted: an edit of a picked claim's day
     under the same wording leaves the pick current with no question, because a question about two days of one
     relationship would offer two options of the same label.
  **Measured (2026-12-06, plan, Haiku main and judge, `--clock 2026-11-24`).** The 17 stories: `origin/dev` (8 runs)
  against this change (6 runs): a corrected date wrong in 18 of 56 against 7 of 42 (with the first, narrower name
  candidate, the same date code: 1 of 28 in 4 more runs; pooled 8 of 70); a corrected name 16 of 16 against 2 of 12;
  a removed sentence 8 of 16 against 6 of 12, a corrected number 7 of 16 against 4 of 12, an added sentence 2 of 16
  against 2 of 12 (the three unchanged by this change, below); a fact a second conversation says 0 of 16 and 0 of 12.
  The date failures left: the thing named another way at the same time as the day moved (the exam re-read as
  "examen de piano", the factory translated, a subject with a surname added: 4), the day written only as a value
  still (2), and a value about the help dated from the move line (1). Two runs with every pair logged: 16 pairs, of
  which 4 name pairs, every one a true correction (the cabin's owner, the recommendation), "same" at both readings;
  no name pair replaced anything else. The ten review stories, 2 runs: 19 of 20 right against 17 of 20 (`undone` once
  each; `time_format` twice before, a value on another page), the spelling fix and the name taken out right. The
  benchmark (2 legs each, Haiku): updates 11 / 11 against 9 / 11 of 14, the edited conversation `U4` right in 1 of 2
  against 2 of 2, the name pair never read and the day pair once; every other difference falls on a conversation no
  revision touches, where no code of this change runs (`V1`, the value restated in French that leaves both current
  in about one stored run in six, both after legs). Calls: 12 to 18 pair-reading calls a story run, 8 before.
  **Found and left (not in this row's three shapes):** a value whose quote was never located (`reasoning` evidence)
  is never withdrawn when its sentence is removed (`removed`, 6 of 12: nothing tells it came from the removed text);
  a count corrected in the same line ("9 hives" to "14") is mostly never made on the first night; an added sentence
  the re-read reads nothing from. A fact a second conversation also says is withdrawn with the first when that second
  conversation's own read did not credit it (twice, both branches).
  **Where a withdrawn fact is still said (2026-12-06, G104, `revision_support`).** Two of the three left above were
  one miss: where a claim's words are. (a) A value whose quote never located carries a `reasoning` entry, alone or
  beside a span, and the re-anchor never closes a claim it cannot place, so it stayed current after its sentence was
  deleted (`r13`, every run). (b) A fact a second conversation also says ("Ottilie, who lives in Bergen, is
  visiting") was withdrawn with the first when the second's read had not credited it: the bank held the words, the
  claim did not cite them. Now, before Stage 2 opens the write window, each open claim Cicada may close
  (`_closable`) that rests on one edited conversation alone and that the re-anchor would withdraw (`gone`) or cannot
  place (`unplaced`) is looked for: Sleep's small judge copies, word for word, every place that states it, in the
  version read (an `unplaced` fact) and in the other conversations its things are cited in (pages' and held lines'
  `source_episodes`; those citing both things first; the person's own `owner: true` page never a reason to look); the
  cycle's main model is asked the same of every fact the first placed. Each quote is located exactly
  (`evidence.verify`) and **only what both readers agree on counts**: another conversation's words both placed
  (overlapping spans) join the claim with that conversation in `source_episodes`, so nothing withdraws it and a new
  value from the edit meets a claim two conversations hold (an update or a conflict, as ever); the version read's
  words replace the `reasoning` entry, and the ordinary re-anchor then moves or withdraws the claim. One call per
  edited conversation with candidates, a second only for facts the first placed; none without a candidate. **The
  worst a wrong reading costs:** both readers placing a fact on words that do not state it: a claim kept open with a
  span the person can open, or withdrawn only when both put it in removed text alone. The third (a count corrected
  in the same line, "9 hives" to "14", read as never made) was the benchmark's: the bank held "beehives owned: 14"
  and the story matched "hive" at a word start only (the story now takes "beehive" too).
  **Measured (2026-12-06, plan, Haiku main and judge, `--clock 2026-11-24`, the 18 stories, 4 runs each):**
  `origin/dev` against this change: a removed sentence wrong in 4 of 8 against 0 of 8 (`r13` wrong in all 13 `dev`
  runs of this session, right in all 8 of the final code, 4 more on a subset); a fact a second conversation says lost
  in 1 run against 0 (a new story, `r18`, says it only in passing; across those 8 runs the reading found a claim
  resting on the edited conversation alone said in another one 5 times and kept it); a corrected count 0 of 8 both
  (the story's match fixed). Untouched shapes moved within their noise (dates 9 of 28 against 4 of 28, names 2 of 8
  both, an added sentence 0 of 8 against 2 of 8: no claim those stories hold is ever a candidate). Calls: 425
  against 436 over the 4 runs (+2.6%). Of the first reader's wrong quotes (a dog for a job, a supper for a cousin),
  the second agreed with none.

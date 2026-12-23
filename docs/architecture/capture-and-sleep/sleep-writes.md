<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: decay writes, synthesis and catch-up

**Stage 5.56's decay batch writes only the pages a reader would see change (2026-12-07, G171).** The drain's decay batch
stamps every open claim's `decayed_through`, and on the owner's memory most of those claims already stand at 0: on a copy
of the live bank the batch wrote 3,037 pages, 1,710 of them only because such watermarks moved (11,925 claims), each
re-related and committed every night. A page whose claims differ from the file in nothing but `decayed_through` is now
neither written nor re-related; the dates go to `<bank>/_claim_watermarks.json` (`claim_watermarks`, see storage.md: valid
only while the page holds the date it was made from, read by every door that reconciles or recomputes claims), committed in
the decay commit. `refresh_related` also reads each linked page once per version of it within a pass (`reads=`, keyed on
the file's stamp): ~10,000 neighbour fences were parsed again for ~1,400 refreshes. Since 2026-12-22 the write itself takes a
linked page's name and type from `bank_index`, read once per version of the page across batches: the owner's page, written by
every batch, parsed all its neighbours (4,000) again each time. It also cuts a page's text into items once a write, not nine
times (`section_provenance.shared_scans`). The pending-name store keeps its last
read per file stamp (`pending_store.load`: one unpickle, each caller its own lines). Measured on the copy, under the batch
page cache as Sleep runs it, two decay nights and four ordinary batches, old vs new: every reconcile output identical
(counts, nudge and audit ids), 9,057 pages identical, 1,687 differing only by dates the file holds, and 2 whose Related
block the old rewrite refreshed in passing (a neighbour's change; it refreshes on the page's next real write). Decay
batch 44.7 s → 23.0 s and 35.6 s → 16.0 s; pages it writes 3,037 → 1,381 (+ the file, ~130 KB).

**A batch writes only what changed (2026-12-07, G171).** The log's "N pages written" counted every page the claim
pipeline reconciled (~4,100 a batch on the owner's bank), not the files it wrote: the claim layer's line now says
`P pages written, S reconciled` (`pages_changed` beside `subjects_written`, which keeps its meaning). Measured on a copy of
the live bank (three waiting conversations, one per batch, plan engine, the drain's decay on the last batch), an ordinary
batch wrote 49-50 files, and four kinds of churn changed bytes nobody reads differently:
- **Hubs** (`hub_builder._write_hub`): all 39 were rewritten every batch to bump `version`. A hub whose members and words
  are as they stand is no longer written, its `version` and `generated` day with it.
- **Section provenance** (`section_provenance.encode(records, previous)`): source keys were numbered by first use, so one
  fact added near the top renumbered every row after it (72% of the entity diff lines of the owner's 6 Dec night). A
  source now keeps its key (storage.md).
- **Date-only claim lines on a page written anyway** (`claim_pipeline._hold_watermarks`): a page written for one claim
  wrote every claim the decay pass had moved only `decayed_through` on; such a line now stays as the page holds it and
  its date goes to `_claim_watermarks.json`, as for a page left alone. The owner's ledger after a decay night: 17,760 →
  8,362 changed lines (what is left are confidence moves).
- **Claim-edge order** (`graph_builder._in_claim_order`): Stage 5.7 wrote a page's edges in the order its claims sit,
  and a changed ledger line spills back at the ledger's end (`claims_ledger.split`), so a decay night reshuffled ~3,800
  of the owner's claims and with them the edges file: 75,978 changed lines for 13 new edges, now 26. A page's edges are
  in claim-id order; of two rows with one key, the lower claim id's is kept.

Old vs new on the same copy: an ordinary batch 50 → 12 and 49 → 10 files written, its commit 53 → 15 files (386 → 141
lines) and 45 → 5 (113 → 31); Stage 5 to 5.7 wall time unchanged within noise (29 → 20 s, 10.7 → 10.5 s): writes were
never its cost. The decay batch still writes ~2,200 pages: their stored confidence moved, ~46% of them by less than the
shown percent (the 5 Dec night). Deferring a charge until the shown value moves would perturb the read-on-time and
revival arithmetic by up to a point, so it is left for its own measured change. The slow part of a drain's last batch
(~8 of its ~10 minutes) is the inbox policy pass (`inbox_tend.policy`): its model calls, a commit per settled item and a
bank rescan per item, not page writes.

**The decay night writes only the pages whose shown percent moved (2026-12-08, G171).** A decay pass lowers every quiet
page's `confidence` and its facts' a little each night. On the owner's 5 Dec night 761 of the 1,680 pages it wrote
changed nothing a person is shown: their confidence moved by less than the percent the app rounds it to, and nothing else
on them changed. Deferring the charge until the percent moves would have changed the arithmetic (revival, read on time,
the per-pass cap). The exact value now lives beside the page instead:
- **A page** (`decay_held`, see storage.md): a decay change (never a `decay_nudge` or `archive`) whose page would differ
  from the file only in `confidence` and `decayed_through`, with the same percent shown and no line crossed
  (`decay_held.holdable`), is not written, re-related or committed. Its exact state goes to `<bank>/_decay_held.json`.
  `markdown_parser.parse` folds it back into every parse of the page, so every reader (the next decay pass, a revival,
  a merge, the person's keep, the page the app is served) gets what the old code would have written.
- **A fact** (`claim_watermarks`): a claim line that would change only its date and such a confidence keeps its line;
  `_claim_watermarks.json` carries both confidences, read by the same readers as the dates.
- **Unchanged:** the arithmetic. Every charge is computed from the exact value, as before; only where it is stored
  moved. Equivalence: `test_decay_held.py::test_the_same_pages_as_writing_every_page` (seven nights, a revival, a gap
  past the cap), and a replay on a copy of the live bank (below).
- **Not held:** a claim id on two lines (a page and its twin both carry it: 21 on the owner's bank). One
  `_claim_watermarks.json` entry per id cannot carry two lines' values, so those lines are written as before.
- **Measured (2026-12-08, `cp -c` copy of the owner's bank, five nights 9-13 Dec replayed with the same model answers,
  old code and new):** every page's and claim's decay state as a reader gets it (10,904 pages, ~27,200 claims) and
  every decay pick the same, night by night. Nights 10-13 (one day of silence each): decay pages written 1,487-1,520
  → 661-730 a night (52% fewer; ~800 held); entity files written ~2,100 → ~1,130-1,230; the decay commit's new blobs
  17-20 MB → 8-11 MB; Stage 5 to 5.7 30-122 s → 21-102 s; Stage 5.56 12-15 s → 9-11 s; the decay commit and its
  finalize 95-125 s → 26-39 s. The one behaviour that moves is not arithmetic: the inbox judge's "read already,
  nothing it reads changed" mark (`inbox_tend._judge_mark`, G113) hashes the page files, and an invisible decay
  write used to change them, so a capped drain spent judge calls re-reading questions with byte-identical prompts.
  Held pages keep their bytes, the cap reaches other questions, and 1-2 inbox items a night settle differently.
  With the mark also hashing the held state (a harness patch, to prove the point), nights 9-12 match item for item,
  inbox included. 13 Dec still differs by one claim's end and two inbox items, from a reader that was already
  partial: `conflict_resolver._linked_page` reads a neighbour's claims fence without its ledger
  (`claims_ledger`), and a ledger line rewritten with new bytes moves back into the fence, which then spills
  its oldest lines again. Old's nightly writes churned that split; held pages leave it alone. So one Related label
  on one page changed, that page's In short was rewritten and the cap of 10 moved two pages a night later, and the
  judge prompts that read those pages were answered live (sampled), not replayed. Fixed 2026-12-09: every claim
  reader reads the fence and its ledger together (`claim_reads.page_claims`; `storage.md`, the claims ledger).
  Replayed on a copy of the owner's bank over five nights (10-14 Dec, the same recorded answers): 937 of 14,785
  pages' Related read differently once a neighbour's ledger counts (20 pages have one), and the first night rewrote
  478 blocks against old code's 72. After that, a block whose own answer moved with no fact changed: old code 2
  (one flip-flopping between two labels as its neighbour's fence moved), new code 0. A slower effect remains in
  both: Stage 5 builds Related before Stage 5.56 writes the night's claims, and 5.56 refreshes Related only on
  pages whose own claims changed, so a label read from a neighbour's new claim lands when the page is next written
  (old 10 pages, new 6 after the first night).

**Stage 3's and Stage 4's fixed rules are a system message (2026-10-16).** The merge (`_SYNTHESIS_RULES`), the
contradiction check (`_CONTRADICTION_RULES`, removed by G98) and skill detection (`SKILL_DETECTION_RULES`) send their instructions as
the system message — the same bytes on every call, so an engine's prompt cache serves them — and the page, the new
information and the dates as the user message (`*_INPUT`). Every line of the one prompt each replaces is sent once, in
its order within its message (`test_stage_prompt_split.py`); the one wording change is the merge rule's "the LATER
DATE above", now "(under DATES)", since the dates arrive after it. Synthetic owner-scale batch (`sleep_tokens`): the
share of each stage's prompt characters a prompt cache can serve went merge 1 → 45 %, conflict 16 → 37 % (skills is one
call a batch: its 1k-character rules repeat across batches, not within one); ~22k characters (~5.5k tokens) of a
batch's ~360k tokens become cacheable. A 3-batch fake-engine drain wrote byte-identical pages before and after.

**The claim write-back renders only changed pages:** `run_claim_pipeline` keeps each page's claims as read (by value — the reconciler edits claims in place) and skips the parse/render/write of every page whose reconciled claims equal them and that gains no episode credit; such a page still counts as written. On a 2,000-page synthetic bank ~1,940 of 2,006 renders per batch were byte-identical (8 s).

**The question refresh reads only what it asks about:** Stage 5.56's `refresh_open_questions` (and its idle-cycle twin) gets `claim_pipeline.claims_on_demand`, which parses a subject's page the first time an open conflict question names it, instead of every page's claims (a full-bank pass a batch).

**Item provenance (G118 sections, 1a-i).** After extraction, Summary/description and
Key Facts receive transient source-episode `reasoning` records over the full stored body
hash. This adds no prompt instructions, quotes, retries or calls. Stage 2 carries metadata
with the fields it actually selects, from every same-name extraction in the batch (see *Entity promotion*). After G169, it follows the chosen effective Summary,
its description copy, the fact union, and orientation text retained as facts; only exact
selected text receives the original source record. Carry unions unique evidence rows per
selected field/text, so repeated mentions cannot multiply identical records when Summary
and description share the same words. The pending-store limitation remains; earlier pending
facts are not restored by provenance. Stage 5 records exact surviving items
on create and fallback/human-safe updates. The B-update fixture keeps A's usable Summary
and its exact guard; a distinct incoming orientation becomes a Key Fact (its exact text keeps B's row) when the page
does not already say it (see *Page quality*). A's facts keep their links.

**Summary growth (G194; reworked by *Page quality*, 2026-10-09).** Deterministic create/update/dedup merges use one
600-Unicode-character, single-paragraph budget (`summary_policy`). An existing usable orientation stays exact. A machine
Summary keeps its leading whole sentences that fit the budget, once each, and never a second (re-)introduction of the
thing ("X is a CI platform. … X is a CI/CD automation platform." keeps the first: `entity_body.lead`); this also
de-glues an existing Summary on the page's next update. Whatever an orientation loses — a distinct incoming one beside
a usable Summary, the sentences a lead leaves out, a replaced one — goes through `entity_body.retain_orientation`: a
sentence equal to a Summary sentence or a Key Fact (`fact_policy`: the same text up to case, accents, whitespace,
wikilink brackets and trailing punctuation) is dropped; every other sentence becomes a Key Fact (a sentence that leans
on the one before it stays joined to it: *Facts keep their context*). Nothing goes to History any more: the "Undated
background:" bullets this replaced repeated Key Facts word for word (667 on the owner's clean run). Incoming facts the
Summary already holds as the same text are suppressed; existing facts/human prose are never removed. Exact input evidence follows the
surviving Summary or fact via `section_provenance.merge_selected` (a one-sentence orientation that becomes a fact
keeps its row; a split one is unrecorded, never recertified). Multiline carried facts receive stable continuation
indentation. When no sentence fits (an empty or single over-budget one), the Summary is a usable previous one or the
identity line "X is a tool." — it no longer adds "Its present role for the owner is not established.", which read as a
claim against the page's own facts. Human Summary is exempt and never extended or rewritten; incoming context is
added outside it, as Key Facts. Human flags and custom sections are honored by both entity merge and source rewrite.
This is a structural floor, not semantic synthesis: a restatement in other words ("CI platform" / "continuous
integration service") is only caught by the opt-in synthesis below.

**Opt-in orientation synthesis (G194).** `CICADA_SUMMARY_SYNTHESIS_ENABLED` defaults to false.
Off preserves the legacy description/history gate and its call count. On uses effective Summary
(then description) and all incoming structured fields, skips human/custom pages before a call,
and requests one bounded JSON Summary plus two lists (prompt version 2, page quality 2026-10-09): `restated`, the
incoming facts that say nothing beyond the new Summary or an existing Key Fact, and `covered`, the sentences of the
replaced and the incoming orientation (`orientation_sentences`, sent with the call) that do. Code leaves out only an
item the model listed AND that shares two words, beyond the thing's own name, with one sentence of the new or old
Summary or one Key Fact while adding no number, tense or status word or negation that item lacks
(`entity_orientation._confirmed`, `fact_policy.compatible`); nothing already on the page is ever removed this way. This is the one
place a restatement in other words is folded, at no extra call. Every update needs one merge call and
no other: the contradiction check that compared a page's prose with an update's summary is gone (G98, below). A disagreement
about a fact is raised by the claim layer, on its claims (`claim_reconciler`). `entity_orientation` passes dated inputs and
only structurally current claims (`claims.is_current`, excluding withdrawal records). Prose is
labeled unverified background; old statements and intentions must name their own date, never a
page-wide last-reference date. Input over 24,000 characters and invalid output take the deterministic
fallback without a retry. Engine failures/cancellation retain the existing propagation contract.

**Two descriptions of one page are not a conflict (G98, 2026-12-06).** Stage 3 used to ask the engine, five pages a
call, whether a page's prose and an update's summary contradicted, and filed a `conflict` with the literal predicate
`description` whose options were labels the model coined, each with `claim_id: None` and both dated the night it
asked. On the owner's bank (6 Dec, counts only) those were 293 of 360 open conflicts and the inbox grew from about 740
to 906 in five days; still open from each night: 5, 12, 6 on 1 to 3 Dec, then 18, 26, 25, as Sleep read more agent working sessions (claude-code
episodes taken in: 35, 54, 303, 110 on 3 to 6 Dec, after the session recapture of #1140/#1191). Read by hand, a sample
of the newest 30 fell into three kinds, none a question only the person can answer: a state that moved on (a commit,
a credit balance, a run's status; the newer date settles it, and the writer keeps the older in History), two facets
both true (a service's plan and its credits), and a description of a different thing joined to the page (an agent's
role name on a project page; a join error, not a choice between two descriptions). Nothing could ever close one: Sleep's
newest-date rule needs two dates and both were the same; the record judge needs a label tied to a claim and the coined
labels tie to none (`labels_not_on_record`). So Stage 3 makes no contradiction call and files no question; a
disagreement about a fact is the claim layer's (`claim_reconciler`, a value conflict on its claims, settled by the
newest dated statement or the person's words, undoably). The ones already open are tended by Sleep: the person's own newest words
on one side still settle it (`newest_words`, engine-free, never on a person's or the owner's page); anything else is
retired (`inbox_tend.prose_compare`, rule `prose_compare`: a `conflict` with predicate `description`, no option carrying
a claim, not a "still?" question), with nothing written, undoable from "Settled by Sleep". No judge picks between coined
labels. The night it runs, the backend log's `Inbox tending:` line names the rules that settled (`by rule
{'prose_compare': N, ...}`), and each retire is one bank commit with `trigger: sleep/inbox-tend:prose_compare`. Not done: the "different
thing joined to the page" kind is a real signal of a wrong join, now seen nowhere; it belongs to the split work.
Composition changes only Summary and deterministically unions the complete non-Summary sections,
even ones the model did not rewrite. A replaced orientation's sentences become Key Facts unless `covered`. Exact carried
facts retain or acquire exact G118 guards; a rephrased orientation remains unrecorded. The inbox
caller shares this builder and retains its existing pre-call snapshot/write-time fence. The switch
requires owner review of benchmark call counts; fake timing does not estimate provider latency.

**Off: the legacy rewrite keeps every item (page quality, 2026-10-09).** With synthesis off, a page update that carries
a `description` or history still makes the legacy whole-body call. Its prompt now describes the v2 sections (one
600-character Summary that introduces the thing once; Key Facts kept as written, a new one only when no bullet says
it). What it returns is used only for the Summary and the History lines it adds that no line already says
(`entity_body.adopt_rewrite`); every other item is the page's own, then the extraction's key facts, links and open
questions are merged deterministically. Before, its body replaced the page's: the extraction's facts never reached
the page on that path (the prompt is given only the description and history — 12 of 50 extracted facts lost in the
offline eval) and a fact the rewrite left out or rephrased was dropped or doubled. Every exact item now keeps its
source row on this path too. The cost: the rewrite can no longer delete a Key Fact it judged superseded; the dated
History line it adds and the claim layer's own supersede and conflict question are how a superseded fact is resolved.

**The legacy merge asks only for what is kept (perf report 2026-10-24, item 2).** Since only the Summary and the new
History lines were ever kept, the call now asks for exactly those: `{"summary": …, "history": ["YYYY-MM-DD: …"]}`.
It used to rewrite the whole body, about 3k output tokens a call and 26% of Sleep's model time. `_body_from_answer`
builds the page body every caller already takes: the page as it is, every section kept exactly (a hand-written one
included), with the answer's Summary and its new History lines (`adopt_rewrite`). Stage 5 and the inbox's conflict
answer read it unchanged. An answer that is not that JSON is read as a whole body, as before.

**A re-read is not a new mention (page quality, 2026-10-09).** Stage 3 makes no synthesis call for
an update whose conversations the page already credits (a resumed conversation read again, G104) when every sentence
of its summary and every one of its facts is equal to a Summary sentence or Key Fact already on the page
(`entity_body.adds_anything`, the same normalization as the fold): its items merge deterministically. A re-read that
brings anything else still gets both calls, so a change stated in the resumed part is still checked. Either setting.

**Person-started prose repair, candidates only (G194 B).**
`scripts/repair_entity_prose.py --bank <bank> --scratch <outside-bank-directory>` inventories
up to 20 pages without model calls. Repeat `--entity-id` to select a stratified pilot;
otherwise pages are sorted by id. `--generate` additionally requires explicit `--engine`,
`--model`, `--max-calls` and `--token-budget`; it never selects a fallback engine. Each invocation
reserves UTF-8 input bytes + 1,024 envelope tokens + requested output tokens, reports reservations
(not measured charges), and caps calls. Output-token limits are passed to the provider; the
engine-independent hard limit is calls. Resume caps apply per invocation; review total spend
across invocations in the preserved `run-<id>.json` manifests. Each call reservation is checkpointed
before generation. Configuration/bootstrap lives in scratch, with `.env` disabled.
The tool rejects overlapping paths and symlinks, reads a clean existing bank, and writes only
0700 scratch directories / 0600 candidate JSON and a manifest. It never scaffolds, indexes,
commits or applies a bank change. `source_rewrite.generate_prose_candidates` shares the same
orientation builder; the older automatic source-rewrite writer remains a separate entry point.

Human/custom/unreadable/corrupt pages, missing linked episodes and context over 24,000 characters
are deferred before calls. All known page/claim source episodes are dated separately and read in
full; no oldest-first clipping silently excludes recent evidence. The tool cannot recover source
credit already lost by earlier writers. Candidate edits may only prefix a unique existing fact
or history item with an absolute date from a named source containing the exact original wording.
Other wording and all raw claim fences survive. Changed prose loses its exact G118 guard;
unknown metadata is preserved without certification. Page/source hashes are checked again after
generation, and dirty/changed inputs are deferred. Cached output requires matching input, engine,
prompt-version and candidate hashes. Invalid output uses no retry; engine failure checkpoints
earlier candidates and stops. Only manifest entries marked `candidate` or `cached` are eligible
for review; older scratch files may be stale. There is no apply API/flag. The owner-bank pilot,
semantic grounding/readability review and any checked apply are orchestrator work after the drain.

Legacy Sleep synthesis retains exact old items by identity, without changing its prompt/return shape.
Rephrased items become unrecorded; incoming facts not supplied to synthesis cannot gain links.
All refreshes share the existing atomic page write, locks and commit/rollback boundary.
Any open code fence can hide sections from the original or final body: refresh preserves
their stored records and guards, reporting unavailable metadata until the body is readable.
Closed claim fences exclude their machine text even if the claims payload (JSON Lines, or legacy YAML) is malformed or repeated.
Inbox/merge selected-input hooks, other prose sections, Related claim navigation and rephrasing
selection are later scope; existing preserved records still fail closed through exact guards.
The paid quote prompt is **1a-ii (💸), deferred** until owner approval and a reviewed paired
G148 usage/locate-rate pilot; the reasoning-only slice does not authorize that spend.

**Dates in the prompts (G194 A1, 2026-10-07).** Every model call that writes about a conversation is told when it was
said and what day it is now (`api/services/source_dates.py`).
- **Stage 1.** Every chunk, and its one retry, opens with Cicada's date note, after the gap note when there is one. The
  note gives the conversation's own day (its `timestamp` read in the person's zone by `episode_ids.local_day`, else the
  date in its id: `source_dates.episode_day`, the same rule as a claim's `valid_from` and a page's `created` and
  `last_referenced`, ruling 34 — words said at 00:27 local are never dated the UTC day before) and today, which is fixed once per `extract()` run. For a conversation older than `OLD_AFTER_DAYS` (90),
  the note names the month and year to write it as of. An undated conversation gets no note, and nothing is guessed.
  A memory export entry gets `source_dates.summary_note` instead: its date is when the summary was edited, never a
  day to date a fact to, and nothing in it is written as current or recent (the 90-day rule does not apply).
  A message conversation (G179) also gets `entity_extractor.correspondent_note`, after the date note: whose lines are
  the person's (`user:`) and whose are the other side's — an AI agent's `assistant:` lines named by the contact
  ("Instinct"), or a person's `speaker:` lines — and that "I" in their lines is them. After the evidence locate, the
  model's own `observer` on a relationship is dropped, and a relationship whose located spans are all the other side's
  gets observer `external:<name>` (`correspondent_observer`; any other assistant's: `assistant_observer`, *Facts keep
  their context*); one the person's words also back stays `agent`
  (`entities_to_claims` resets it when chunks disagree). Never `user_stated` either way.
  **A group chat** gets `group_note` instead: which member each `speaker:<label>:` (or `assistant:`) marker is, and
  that a member's words and "I" are theirs. A claim resting only on ONE member's lines has observer
  `external:<member>`; one resting on several members' lines (or on a member Cicada cannot name) `external:group` —
  one stable observer, since joined names would split one belief per combination and the spans already say who; a
  group claim is the default reading only when the person's own line backs it; and in a group only the
  person's own `user:` lines count as "the person's own words" for promotion, project birth and an application
  (`promotion.person_kinds`) — a meeting still counts every speaker; the same rule holds for a waiting Contacts card
  (`entity_resolver._said_in_person_turn`), a project's conversations (`project_conversations.person_named`) and the
  inbox tend. `promotion.person_said` and `promotion.claim_cites_person` never count a claim Stage 1 gave to someone
  else (`external:`), so a member's line never reads as the person's words to `page_relevance`, `web_context`'s
  protected claims or `quiet_pages`, nor to `page_quality_repair`'s link rung. The same holds for a one-to-one chat
  with a friend: a claim resting only on their lines is `external:<friend>` and never counts as the person's words on
  pages.
  **Interaction signals (owner 2026-10-28, `turn_signals`).** The extras every chat writer stores beside the words
  (`turn_extras`: `reply_to`, `reactions`, `forwarded_from`; `unsent_turns`) reach Stage 1 as one note per chunk,
  after the source note and before the conversation (the model sees it; evidence is verified against the stored body,
  so no offset moves). `r<n>` names the message a reply answers — quoted from this body, or from the earlier sitting
  of the same `conversation` that holds it (found by `message_keys`, indexed once per Sleep load, `KeyIndex`), or said
  to be unknown, never guessed; a reply reading order already explains (the line above, or the last thing anyone else
  said with only the replier's own lines between) is not noted. `s<n>` is a reaction: who reacted, with what, on which
  turn — a signal, never the reactor's sentence; an agent's routine like is not noted (its doubt or emphasis is).
  `f<n>` says a forwarded line's words are the original sender's; `u<n>` that something unsent was there, never what.
  Edits and attachments need no note (the body holds the final words and the attachment's name). The model may tag a
  relationship or value with the label it rests on (`"signal": "r2"`): the tag is consumed and the quote located inside
  that turn first, so a short "yes" lands on its own line (exact → whitespace → case-insensitive, never fuzzy); the
  tag grants nothing by itself — a quote outside the tagged turn rests on no signal. The person's own reaction on the
  one turn a claim's located spans sit in is read from the stored extras, never the model's word or tag
  (`turn_signals.person_stance`): agreement (❤️ 👍 ‼️) lifts its confidence by 0.1 (capped at 0.95; a 👍 often only
  means "got it"), doubt (❓ 👎) halves it, and the claim records it (`reactions: [{by: user, stance, kind, episode,
  turn}]` — `turn` the reacted turn's offset, the reaction's own key in `turn_extras`, so the reaction is its evidence
  by turn id). **A reaction never changes the observer** (#499 review): a texted agent's claim stays
  `external:<agent>` whatever the person tapped. Measured on the owner's bank 2026-10-28 (76 sittings of one chat,
  read-only, counts only): 828 replies (741 in the same sitting, 87 in an earlier one, none unfound), 195 reactions
  (all the agent's like or emoji), 4 edits, 0 unsends; after the skips, 308 noted signals, ~194 tokens per sitting
  (median 138), ~14.7k in all — about +3.5 % on a call whose system prompt is ~4,750 tokens.
  The system prompt's TIME rules say:
  - write as of the conversation's date;
  - name the month and year for anything changeable from old material, and for every plan or intention;
  - never use "currently" or "recently";
  - resolve relative phrases in the direction the sentence states;
  - keep explicitly stated dates.
- **Merge and contradiction.** The synthesis prompt (both callers: Stage 3 and an inbox conflict answer) gets today, the
  page's `last_referenced` and every day the new information was said. "Newer" means a later date, not a later read.
  Those days are the ones Stage 1 resolved (a conversation's timestamp, else its id's date: `source_episode_day` on the
  extracted entity, `source_episode_days` on Stage 2's change). They are prompt-only: `last_referenced` and `created`
  still come from the stored timestamps, and no timestamp is invented from an id.
- **What this changes, and what it does not.** The note is in the model's message only, never in a stored body, so G118
  offsets and hashes do not move. A quote of the note itself degrades to `reasoning`. **This is prompt guidance:** no code
  path checks or rewrites what the model returns, and pages written before it keep their present-tense prose. The
  code-level floor (A3), the one-off pass over old pages (B) and intention claims (C) are deferred, with their open
  blockers listed in the G194 plan.

An **engine-independent tail** runs on every exit path, idle nights included: the state-dictionary
refresh, claim expiry (first in the clean-tree-guarded slot, its own `commit_paths` commit),
follow-ups (G141 PJ-6, right after expiry, its own `cicada` commit), **the catch-up questions** (below, right after the
follow-ups, their own `cicada` commits), the exact-match source links (G61 S3-a, `source_links`,
its own `cicada` commit, dirty pages skipped), the site check (G61 S3-b, behind `CICADA_ALLOW_CONNECTOR_FETCH`, its own
`cicada` commit), the tracked-source re-check (ruling 26), **the web check** (below), the connector poll, RSS/ICS
polling (opt-in via `CICADA_ALLOW_FEED_FETCH=1`), and the link enrichment backfill (which reads for the person's reason, below) — all in a clean-tree-guarded slot,
after `_finalize`'s own commit so the poll's `git add -A` sweeps only its own files. **What triggers each source's poll
(G245, track C1).** The connector poll and the RSS/ICS poll are no longer Sleep's alone: `source_polls.scheduled_poll`
is the backend's own job, every 3 hours beside the tier-2 job (`network.md`), so a Sleep on `manual`, or a night with
nothing readable, no longer leaves a feed, a calendar feed or Reddit, Pinterest or X stale; a kind that job polled in the
last hour is left alone by the tail (`source_polls.polled_lately`). **A scheduled time with nothing readable still runs the
tail** (`sleep_catch_up.probe` → `run(tail_only=True, engine_free=True)`): the polls, claim expiry and the state refresh run;
every step that would ask a model (the same-name review, In short, a recording's read, the web check and light context,
the link backfill, the books' model read) is skipped like a run stopped at its limit, so no engine starts and no plan is
spent, and no run is recorded (it reads nothing, so there is no drain, no `runs.json` row and no "ran" on Past nights). After them, unguarded (no git),
the episode vectors are synced when an index-only episode is newer than the vector index (owner ruling 2026-10-18).

**Which one was meant (ruling 83, `sleep_cycle._which_one_read_safely`, 2026-11-26).** Right after the catch-up proposers, with a model, Sleep reads the open "were you talking about A or B?" questions about a held mention (`which_one_reader`, `features.md`): two reads by the main model over each conversation the held line holds, code checks on the copied sentence and on what the record ties the mention to inside it alone (`which_one_tie`: the tell attached to the mention by form, no question, negation or contrast, no other candidate's tell), and a filing through the resolver's own merge as Sleep's undoable commit. No such question, no engine and no commit. When the conversations do not all name one page, each conversation's words go to the page its own reading named (`which_one_file`: one landing, one `land-NNN` record and one commit per page, undoable per record; a conversation nobody could tell keeps its words held and the question is about it alone; a page is credited only with the conversations that landed on it, and the question closes in the commit of the filing that leaves nothing to ask; before any read the tail also files, with no engine, a held claim whose conversations were all filed to one page already on that earlier verdict (`which_one_file.refile`, undoable, never refiled after an undo); a person's "someone else" for one conversation holds on every path that takes a claim off the line; `features.md`, *Each conversation to its own person*).

**The catch-up questions (vision item 10, owner 2026-10-28; `sleep_cycle._catchup_questions_safely`).** Two
engine-free proposers feed the person's catch-up chat (`mcp.md`, "Catching up"), under ONE budget of new questions per
drain (`inbox_catchup.Budget`, `NEW_PER_DRAIN` = 3), each in its own `cicada` commit (`Questions to check in <day>`,
`Same-person questions <day>`; dirty pages skipped, a failed commit unlinks what it wrote):
- **"Are you still …?"** (`still_questions`): an open, non-event claim on the person's own page whose predicate is a
  state that ends — a role (`works-at`, `employed-by`, `studies-at`, `lives-in`, `reports-to`) or an interest
  (`is-interested-in`, `interested-in`, `wants-to-learn`, `is-learning`, `learning`, `studies`) — last said in a dated
  conversation (`claim_reconciler._said`; a memory export entry is no mention) at least 180 days ago (a role) or 60–365
  days ago (an interest: past a year it is history), whose object page was not said since either. A role is held back
  when a tracked source on the page was re-read within its cadence (ruling 26 keeps it current); a stale, never
  re-read or dead source is the human reason ("your LinkedIn seems a bit stale"), read from the stored `refresh`
  state, never fetched. An interest is held back while its page has an open decay question. Written as an ordinary
  `conflict` with `asks: still`, `still: role|interest`, `last_said`, `said_in`, the claim as option `a` and the item's
  `claim_id` (picking it grades `agreed`, "Not anymore" — `neither` — closes it today, free text is a new claim), at
  most 4 open and one per `(page, predicate)`; roles first, then the most-used topic, then the most recently quiet.
  The person's answer is remembered in `<bank>/_still_answered.yaml` (claim id → day and an enum, committed with the
  answer; the `_merge_rejected.yaml` pattern) and that claim is not asked again for 180 days (a role) or 120 (an
  interest). Ruling 29's tending never settles one by rule or judge (`inbox_tend.policy` → `needs_person`); only the
  person's own located words do (part 1). Only the person's own page — a third party's job waits on the owner.
  "Still interested?" is claim-level (an open interest claim 60–365 days silent), not a decay question — the page's
  decay is untouched — and rests on the owner's 2026-10-28 item-10 request. "Not anymore" closes that one claim and
  its sentence names only that value (`still_questions.ended_sentence`), never "none of the values are current".
- **"Are A and B the same person?"** (`inbox_catchup.propose_nicknames`): two People pages whose names are a nickname
  and its long form (`nickname_pair`: the short one a single word of ≥ 3 letters, a strict prefix of the long one's
  first word and at most 0.6 of its length) with no open question, no alias in common and no "two people" answer
  (`merge_rejections`), written as an ordinary `merge_suggestion` marked `detected: spelling` on the less-used page,
  at most 3 open. A question only (ruling 41, G209): spelling is a reason to ask, never proof, and only the person's
  words join them.
- **"Is A the same as B?" for the pairs a person spots at a glance** (`person_duplicates`, ROR-136, owner 2026-11-06): a
  misspelling a transcript made ("Texim" / "Tikzim"), a first name beside the full one, a shared account. Engine-free, no
  network, **no word lists of any language** — letter classes only: `sound_key` folds the letters that spell one sound
  across alphabets (`x`/`ks`, `z`/`s`, `c`/`k`, `ph`/`f`, then vowels after the first letter dropped), plus one-edit
  spelling, a one-word name that is a word of the other's longer name, an alias, the same account in both pages' sources,
  and the same *rare* belief on both (a fact on more than 3 people says nothing). An alias counts as a name only when it
  starts with a capital and has no possessive or `@` ("his girlfriend", "she", an address are not names); two pages
  titled by their relation to the owner are `role_people`'s; two fuller names that do not match are two people sharing a
  given name; a pair the person called two people (`merge_rejections`) is never listed. **Being named together lowers the
  score, never raises it** (ruling 65 c), and so do two names that are each well established (4+ conversations); a thin
  page (≤ 2) raises it, since a mishearing is said once. A pair needs a name signal; a shared account (held by ≤ 2 pages) or
  3+ rare shared beliefs between two never named together is the only record-only lead. The drain writes the best few as an
  ordinary `merge_suggestion` (`detected: person_duplicate`, `signals`, the reason in words), the less-used page asked
  about, at most 6 open and inside the drain's shared budget (`_catchup_questions_safely`), so the card's one-tap merge, the
  page's own question list and every undo already work. It is the record's own question (no conversation naming both is
  required, `pair_evidence`'s exemption for a lead the record raises), so "Cicada's guess" stays ≤ 0.4 unless one does; the
  owner's page is never paired. Mostly a question only — the person's words join them — **except two independent kinds
  of evidence (ruling 74, owner 2026-11-07)**: `person_duplicates.joins` marks a pair joinable when the name (sound,
  spelling, a short name in a full one and one page listing the other's name as an alias count as ONE kind — owner
  2026-11-08: a listed alias joined two different people), the same account or a shared rare belief agree in at least
  two different kinds, the pair was never named together, neither page is titled by a relation, neither page is in
  another candidate pair and the score is ≥ 0.6; `inbox_tend`'s `two_signals` rule then settles that pair's question as a
  merge (Sleep's commit, listed under "Settled by Sleep", undoable and never re-settled). A conversation that names both
  pages, or any "two people" answer, keeps the pair a question.
- **A merge closes the question it answers** (`merge_closes`, owner 2026-11-06): `entity_merge.merge_entities`, the one
  merge primitive behind `cicada_merge_pages`, the app's menu, the CLI, an inbox answer, a placeholder person folded into a
  named one and the dedup sweep, removes every pending `merge_suggestion` whose two ends are exactly the two pages (either
  direction, by page id or by the slug of its title) in the merge's own commit (and `merge_footprint` lists them for the
  sweep's rollback). A "Which X is this?" question over several pages and every other kind are left to their resolvers.
  Undoing the join restores the card with the pages.
- **"Two people" takes a crossed alias off** (`merge_rejections.uncross_aliases`, owner 2026-11-06): answering a same-person
  question "no, different" removes, from each person page, an alias that names the other (its name, id or one of its
  aliases) into `aliases_removed`, so no writer adds it back. Why: a page listed a real other person's name as its alias
  since a Sleep extraction read two co-applicants named in one sentence as one person; the guard against a crossed alias
  (`alias_policy.names_another_page`, 2026-10-29) is for aliases Sleep adds and never reached one already written.

**The web check (owner ruling 2026-10-16, TODO ruling 27; `sleep_cycle._web_check_safely`, `web_lookup`).** After the
run's last nudges, up to `web_check_per_run` (8; `CICADA_WEB_CHECK_PER_RUN`, 0 = off) pending questions about public
things (`web_settle.classify`, `mcp.md`) are looked up, one engine call each, and the ones the search answers are
settled with a cited claim and moved to `inbox/settled/` (features.md). **Gate:** `CICADA_ALLOW_CONNECTOR_FETCH`; a
demo bank never. **Engine (ruling 4):** resolved lazily, only when there is something to look up: a person-started run
on the Claude plan gets one `claude -p` whose ONE tool is the plan's web search (`--tools WebSearch --allowedTools
WebSearch`, `agent_engine.ALLOWED_TOOLS`); a scheduled run uses the Claude plan's search only when the person let
scheduled runs use their plan (ruling 4b, `engine_select.scheduled_plan_allowed`, on by default since 4c) — never on an explicit
`CICADA_LLM_MODE` pin alone — and a metered engine whose model litellm lists with web search uses the provider's own search
(`web_search_options: {search_context_size: low}`, one search) at its price, scheduled or not — when the person chose it
(ruling 31; a resolved Auto with no engine skips with `no_engine`) — **only on a provider
whose searches litellm reports with their query** (`web_lookup.SEARCH_REPORTED_PROVIDERS`: Anthropic, whose
`server_tool_use` comes back as a `web_search` tool call). Any other metered engine — OpenRouter (the router bills, so
`openrouter/anthropic/…` counts as OpenRouter), OpenAI's search models, Gemini, xAI — skips with `search_unreported`
before any paid call, since its searches could never pass the pinned-query check; the ChatGPT plan and a local model
get no search, so the step skips. **The lookup tier (2026-10-19):** on the Claude plan a lookup runs on the plan's
`web_check_agent_model` tier (`CICADA_WEB_CHECK_AGENT_MODEL`, default `sonnet`; empty = the person's Sleep model) for
that one call — the same plan, scheduled-plan switch and limits (`web_lookup.lookup_tier`); a metered key's model is
never changed. Measured on synthetic shapes with the person's notes: the cheap tier settled 4 of 10 public things its
own search named outright (8 of 10 with the clearer sure bar below, still inconsistent on arXiv ids), the larger tier
10 of 10; two small local places searched by name stayed unsure on both. The ledger names the model that answered: a
family alias ("sonnet") matches its own `modelUsage` key before the most-output-tokens fallback, since the search's
side-call can out-write the main turn (`agent_engine.model_from_envelope`). **The sure bar:** sure when the results
clearly describe one public thing by the name and the notes point nowhere else (a paper, book, film, quote, method,
event the results name outright); not sure when different things share the name and the notes do not say which
(usual for a small local place), when the results do not answer, or when the subject could be a private person or
someone's own file or project; the quote is the result's words as the search showed them (a search tool shows result
text, not the page). Each call is an `llm_call` of stage `web_check` in the run's own scope (a
drain's tagged with its `drain_id`), so Past reads counts it with its basis (ruling 12). **The pinned query:** the
subject's name plus at most ONE category word from a fixed list (works, tools, companies and startups, places such as
a restaurant, café, bar or clinic; a Spanish form is sent as its English word), read from Cicada's own one-line
description, else — 2026-10-19, a restaurant searched by its bare name found other things — from a mention line where
the word stands beside the name ("the restaurant <name>", "a startup called <name>", "<name>, a small café", "<name>
is a band", "<name> app"; `web_settle.context_category`, no model; only the word leaves, never the line) — never
from a description that only guesses ("possibly", "or"), never "concept", never a word the name already carries
(measured 2026-10-19: "<anime> software", "<film> concept" and "arXiv paper <id> paper" stayed unsure where the bare
names settled), never from the page's type alone, none on a question about what the thing is, none that an option label carries, a bare name
when unsure (`web_settle.query_for`) — and every search the engine reports (the stream's `tool_use` blocks; a metered
response's search tool calls) must be that query word for word, at most two; a call that searched anything else, or
nothing, settles nothing (`query_strayed`). **The local context (ruling 27a, owner 2026-10-16: "Yes, use local
context"):** the prompt also carries what Cicada knows about the subject, for the model to tell which result is the
thing the person meant — `web_settle.local_context`: the description (left out of a type question, where it is one of
the options) and up to two lines where the subject was mentioned (the item's conversation, then each option claim's
evidence span or first mention, then the page's latest conversations), ≤ 600 characters, scrubbed
(`episode_scrub`), links, addresses, handles and paths replaced, every person's name or alias in the bank (the owner's
too, and a person held without a page) replaced by "someone" — whole words, any case, accents folded ("maría" takes
"Maria"), the full name and each of its parts of 3+ letters (a joined part such as "Su-bin" as one unit), a word of the
subject's own name aside. Only a relation-shaped name keeps words (`web_settle.relation_shaped`: a relation plus an
opening article or possessive, a possessive, or "of"/"de" — "his brother <name>", "<name>'s dad", "dad of <name>"):
its articles, possessives and plain relations from one audited list that holds nobody's given name or surname
(`web_settle._NEVER_A_NAME`; re-review of #366: "Her", "Sin", "Via", "Friend", "Doctor", "Sobrino", "User" are
surnames, so in "Pa Her" or "Tom User" every part goes). A relation phrase with no name in it ("his dad") goes as its
whole phrase; a lone pronoun ("her") is no one's name. A person-typed page that is a thing is redacted by every part
like any name and counted by the census for the person to fix (`web_settle.name_shape`; over-redaction is the safe
failure); each line is cleaned whole before it is cut, so a cut never leaves half a name or a code without its cue. It is never searched for; the same engine read those conversations during Sleep. **Order:**
clarifications first, then conflicts with a mention line, then the rest — each by priority, then age
(`web_lookup.select`). **On every plan run (ruling 27b, owner 2026-10-19: "That's not what the inbox is for"):** with
the scheduled-plan switch on by default (4c), a scheduled run looks up on the plan's search too. **The sweep:** the
backlog already open gets a one-off pass the person starts — `POST /inbox/web-check?dryRun=true|false[&limit=N]
[&includeRecent=true]`, `GET /inbox/web-check` for its counts (`web_lookup.sweep`): the same eligibility, query, local
context and citation, on the engine a run the person starts would use (the connector gate reported, never applied — a
person's start is never gated); every eligible question, not eight; one lookup at a time with the model call outside any
lock, each settle under the bank's write admission and page lock with its own `Web check` commit
(`web_lookup._settle_admitted`; an edit already on the page committed apart first), undoable under "Settled by a
check"; its closing `_state.md` refresh is admitted too and skipped while Sleep holds the pages; a dry run looks up at
most 20 unless given `limit`; it stops when Sleep starts, on a plan limit, or after three engine failures in a row; 409 while Sleep, a tidy
or another sweep runs, and `/sleep/status`'s `inboxTidy` is true while it runs so an updater waits. **The dry run:**
`api/scripts/web_check_dry_run.py --bank <path> [--census | --limit N (default 20)] [--include-recent]` (`web_lookup.sweep` with
`dry_run=True`) prints counts only: the census (`web_settle.census` — per kind, how many are `public`, `repo_state`, or
stay and why: `person`, `person_context`, `private_type`, `own_settings`, `no_page` …), then, unless `--census`, the
person's engine on up to N of them (eligible, looked up, would settle, reasons by kind); it writes nothing — no settle,
no memo, no ledger row (a no-op usage sink), no commit. `--trace` (for the person's own eyes) adds, per lookup, only the
pinned query, where its category word came from, the context's line count, how many names it replaced and the outcome
(`no_search` apart from `unsure`: the engine answered without searching); `--trace-raw` adds the searches run, the
links each returned, the model and its raw reply cut to 400 characters — printed only, never written,
plus counts of how the bank's person names are redacted and how many person-typed names read as a thing
(`web_settle.person_name_census` — a page typed person that is a technique or a department is the bank's to fix). **Who the description says it is:** Stage 1's way of naming the
speaker ("the user mentioned it", "the person's") is taken out before the person cues read a page-less subject's
description (`web_settle.person_context`), and a description that says the subject is the speaker's own (built by the
user, the user's project or file, their own) keeps it home. An unsure or uncited answer settles nothing either; a type question's single option without
`others_ruled_out: true` settles nothing (`not_exclusive`), and an option the item lacks never does (`no_option`). A question looked up and left open is not looked
up again for 30 days (`$CICADA_HOME/web_check/<bank>.json`, ids and enums). A page or item someone left dirty waits. A
plan limit stops the step (the rest waits for the next run); a drain stopped at the plan's limit skips it. One commit,
`Web check <date>`, under the model that looked (`Cicada-Engine` its engine), trigger `sleep/web-check`. Every file a
settle touches is snapshotted first; a failed step or commit puts them all back, unstages them and clears their memo
rows (`web_lookup.restore`), so nothing dangles for a later `git add -A` to commit under the wrong author.

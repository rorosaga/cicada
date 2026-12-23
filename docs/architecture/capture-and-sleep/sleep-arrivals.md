<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: held names, one person and arrivals

- **An application the person acted on (TODO ruling 42, owner 2026-10-27; `api/services/application_page.py`)** is a
  fifth rung: a specific event, program, hackathon, fellowship, course or opening gets its page from one conversation
  when Stage 1 marked it with an `application` (status `drafted|filled|sent|registered|accepted|rejected|attended`,
  `by` user or assistant — the model's field, consumed at Stage 1 and never written) **and** the conversation shows the
  act: one sentence of a person's own turn (`promotion.PERSON_KINDS`) names it (exact, `project_birth`'s name
  matching) and says it was done (`application_page.DONE`: applied, registered, signed up, RSVP'd, enrolled,
  submitted, sent the application/form/request, filled in or out, requested to join, drafted, was accepted/rejected,
  attended; a few languages), with no question, plan, wish or negation in that sentence (`NOT_DONE`: should I,
  planning to, going to, want to, thinking of, haven't, not yet…; a sentence ending "?" never counts), or — only in a
  harness transcript (`capture_kind: transcript`, not relayed) — one sentence of the agent's own line does ("The X
  form is filled in"). Never a `person`, `tool`, `skill`, `location`, `directory`, `media` or `deadline`; never a
  save, a bookmark, a mention, a plan, a question, a form named in another sentence, or a texted agent explaining how
  to apply (only a harness agent acts in the person's tools). The
  record (`application_birth`: episode, day, status, `by` = `user` or the agent's product name, the session when an
  agent acted, the name's span) rides on the extraction like `project_birth`. Stage 1 then writes the application on
  the thing (`record_facts`): a dated fact naming who acted ("As of <day>, Claude Code (session 1a2b3c4d) had filled in
  <owner>'s application to [[X]]; sending it was left to <owner>."), the open step as an open question when the status
  leaves one, and the status as a `values[]` entry — a single-valued claim a later conversation's status supersedes,
  observed `external:<harness>` when the agent acted, carrying the session. What the owner's extraction says about the
  thing — key facts, summary sentences (each standing alone), history entries naming it — moves onto it
  (`move_from_owner`); the owner keeps its relationship claim (the link). A thing the model typed `project` with no D4
  birth is written as the fallback `concept` (ruling 36 D4 still holds). Its decay is the event page's own.
  **Once the thing holds its application, any conversation's owner lines about it move (2026-10-29).** The move used to
  run only in a conversation that itself showed the act, so the agent's saved notes, a texted reminder or the person
  mentioning the event later wrote "<owner>'s application to [[X]] lists …" back onto the owner's page (the vetted
  re-run found such lines for an event whose page and status already existed). Stage 1 now also moves the owner
  extraction's lines **about the application** (the act and the paperwork: applied, registered, signed up, enrolled,
  submitted, the application, the form — `application_page.ABOUT_APPLICATION`) that name a thing whose page holds an
  open, **not final** status (`value-of-application-status` other than accepted, rejected or attended;
  `application_page.standing`, read once per page per extraction, only for names the owner's lines mention). The
  owner's own life never moves: "joined <company>", "started a job at <company>", "lives next to its office" stay on
  the owner's page whatever the page holds (review of #548). No new status or birth is written without an act, and a
  thing with no page keeps the lines.
- **The act's object is the event, never its venue or organiser (2026-10-28, `api/services/act_object.py`).** "I
  signed up for an <event> at the <venue>" gave both "<person> signed up for <event>" and "<person> signed up for
  <venue>", the second shown as the person's own words. After every chunk's spans are located, `act_object.hold`
  reads each relationship whose label is exactly an act (`ACT_LABEL`: applied, registered, signed up, enrolled,
  RSVP'd, submitted, requested to join, with at most to/for/in/into/at/on) against the sentence its span sits in: when
  the act word comes first, another object follows it, and the target follows a venue or organiser word (`MARKER`:
  at, in, held at, hosted/run/organised/put on/offered by, by, with, from, through, via; Spanish en, con), the target
  is where or by whom. The relationship then becomes the event's link — "<event> at / run by / with <venue>", the
  person's span kept — when the same extraction has the act on an object named between the act and the marker (in
  this act's own clause: from the last act word before the target, so "I applied to <X> and registered my startup in
  <place>" never links <X> to <place>), is dropped when that link is already there, and otherwise says what the sentence says ("<person> signed up for
  something at <venue>"). A label that already names where ("signed up for workshop at" <venue>, `WHERE_LABEL`) is
  true as written and kept, except beside the act on an event its own words name ("workshop") in its clause, where
  it folds the same way. "Signed up for the <venue> workshop", "applied to <program>", a name before the act or no
  located span are never judged (G118). `application_page` applies the same reading: a name in the act sentence that
  is a venue gets no `application_birth`. The Stage 1 prompt says it too (APPLICATION). Measured in G194's row.
Below the bar nothing is lost: the pending line now carries what was said — summary, key facts, links, open questions,
aliases, their G118 item records and every conversation that named it (`heard_in`) — and a re-park unions instead of
replacing. When a later conversation promotes the name, the line is folded into the create through the same seam a
same-name extraction uses, crediting each earlier conversation (its day too). The line leaves the store only after
Stage 5 has written that page (`promoted_pending`; a line holding claims still leaves through Stage 5.56's release):
a cancel before Stage 5 keeps it, and the next run promotes it again with everything it heard. A line written before this keeps its
old shape and promotes as before. The rail and its numbers are unchanged; only how they are measured. What Sleep hears about a
name before it has a page is not lost (G141 PJ-0b): Stage 5.56 holds those claims on the name's line in
`<bank>/pending_entities.jsonl` (`api/services/pending_store.py`: spans, not copies; at most 50 per name,
the rest counted) and releases them onto the page, first and through Stage 3, in the cycle whose Stage 5
gives the name one — a holding line leaves the store only then, or when the person's "same as" answer on the name
lands its claims on the page they named (G209, *held names* below). A Stage-4 skill seen in one conversation waits in a
store of its own (see *A new skill page needs two conversations*).
**A held name meets the pages its own batch creates (G148, 2026-11-23; `entity_resolver._join_held_to_creates`).** Stage 2
decides the most specific name first, so "Halvard Analytics" said once was held before "Halvard" said twice became a
page, and a held name was never a candidate for a later one: the claim about the long name kept an id with no page and
a job change closed only the other (`benchmarks/consolidation` U1, every model). After the loop, each thing this batch
held — never a person, whose joins keep ruling 74 — is judged once against the creates it shares a word or an alias
with, by the same judge and cache; only `same` folds its mentions and line into that page.

**Every mention in a batch is credited (2026-10-08).** Several conversations in one batch can name an entity by the
same lower-cased name. Stage 2 judges and promotes the name once, on its strongest extraction (first on a confidence
tie). Every other extraction of that name is then folded into the resulting change, whether that is an update, an
in-cycle create or a create made by promotion. The fold goes through the same `_merge_entity_payload` /
`_append_change_source` seam the owner merge (G169) uses, so each conversation lands in `source_episodes`, its
timestamp and day reach `last_referenced` and the Stage 3 prompts, and its facts, links, questions, aliases, tags,
history, an unclaimed `website`/`decay_class` proposal and its G118 item records all survive. A name that stays
pending parks one line carrying the merged history and tags; the line keeps the strongest mention's episode. Before
this fix those extractions were dropped whole: a 25-conversation batch credited 1 episode. Claims and edges were never
affected, because they are projected from every extraction's relationships through `name_to_id`.

**A message conversation's correspondent is its own page, of its own type (G179, owner 2026-10-15/16).** Before this,
a texted agent was resolved by name like any mention, so an existing page with the same letters took it: on the
owner's bank an archived `concept` page about the ordinary word absorbed a 55-sitting agent conversation — its claims,
its source, an article rewritten about the agent — and kept the concept's type and fading state. Now
(`api/services/correspondents.py`, one rule for Stage 1, Stage 2 and the repair):
- **The signal** is the episode's own `correspondent` record with a decided kind (`agent` | `person` — the person's
  mark, or an `identified` detection; `unknown` decides nothing), applied only to an entity Stage 1 extracted from
  *that* episode whose name or one of its aliases folds (`agent_detectors.fold`) to exactly the record's name. Stage 1
  marks it (`correspondents.mark_extraction`, after stripping any mark or pin the model wrote) and gives it its type:
  an AI agent is a `tool` (software the person uses — not a person, not an idea), a texted person a `person`.
  A mention of the same letters in any other conversation never carries the mark and takes the general resolver,
  unchanged — so this cannot widen into homonym handling.
- **Stage 2** (`entity_resolver._resolve_correspondents`, before any other name is judged) takes a marked entity out of
  the by-name path. An existing page of the right type named so (else listing the alias; never the owner's page; a
  dropped one is updated and stays dropped) is updated. Otherwise the correspondent meets the promotion rule like any
  name, unchanged (2+ conversations — this batch's sittings plus the ones its held line heard —, more than 3 exchanges
  with the person's own words, or a link the person made to an existing page). Below it, it waits in the pending store
  under **its own key**: a line named by the id its page will get (`correspondents.free_id`: always `<id>-agent` /
  `<id>-person`, then `-2`…, never the plain same-name id nor another line's slug) and marked
  `correspondent: {name, kind}` (`PendingEntity.correspondent`; found again by that mark, `correspondents.held_line`,
  never by name). Its claims are held on that line by Stage 5.56 (`pending_store.hold` keys by the line's slug), so
  no same-name page and no same-name pending line ever receives them. Once the rule passes, the page is created under
  that id (trigger `sleep/correspondent`) with everything the line held folded in (`_fold_pending`) and its held
  claims released onto it — born like any create (`created`/`last_referenced` from its conversations' days,
  `decayed_through`, `learned_on`, the decay class of its type); decay math is untouched. Every relationship of a
  correspondent episode whose endpoint names them is pinned to that id (`source_page` / `target_page`): its claim
  lands there, held or written (`entities_to_claims` reads the pin before `name_to_id`); its edge is drawn only once
  the page exists (a pin to a held correspondent draws none, and never falls back to the name). `name_to_id` maps the
  name to the page only when the page exists or is created now and no other conversation in the batch extracted that
  name. Observers are unchanged (`external:<name>` is the correspondent's name, not a page id).
- **Not covered:** a mention of the agent by name in another conversation (a coding session that talks about it) still
  resolves by name — with two pages sharing a name, the general resolver's exact match takes whichever it indexed last.
  A type-aware tiebreak would be general homonym handling, a separate decision.
- **Repair for existing banks** (`api/scripts/repair_correspondent_pages.py` → `correspondent_repair`; dry run prints
  counts only, `--apply` one `cicada` commit, trigger `maintenance/correspondent-split`, refused while Sleep runs or
  holds the pages, a page dirty in git skipped, a second run a no-op). **Nothing not attributable to the
  correspondent's conversation is lost or moved:** it starts from the page as it is now and subtracts only the
  conversation's part. It splits a page whose own `name` (an alias alone is `skipped_alias`) folds to a conversation's
  correspondent, that credits its episodes or holds a claim resting on them alone, and whose type does not match.
  From git, the *base* is the page before the first commit that credited the conversation, and every commit since is
  read. Claims keep their current state: one resting only on the conversation (sources and evidence) moves,
  re-subjected; one also backed elsewhere stays and a copy with only the conversation's episodes and evidence goes to
  the correspondent's page. The conversation's `source_episodes` move. Prose and the list frontmatter (`tags`,
  `aliases`, `related`, `sources`) move only when every commit since the base that changed them was a Sleep commit
  crediting the page with the conversation's episodes alone (then the old prose is the base's, the rewritten lead and
  Article move verbatim with their stamp, added items and values move); otherwise they stay and the correspondent's
  page gets its facts from its claims (`prose_left`). Person-set keys (`sources_removed`, `aliases_removed`,
  `corrections`, `picture`, …) never move. Status and confidence come from the page's own remaining history (the
  base, then every later change except the conversation's commits and the Sleep decay charges against its lift);
  `last_referenced` is the remaining conversations' latest day; `dropped` stays. The correspondent's page is an
  existing right-type page (merged human-safe) or a new one under `free_id`, born active at `RECOVERY_CONFIDENCE` with
  its conversations' days. Other pages' claims resting on the conversation alone that point at the old id are
  repointed; claim edges are regenerated (Stage 5.7's `regenerate_edges_from_claims`). A page with no version before
  the conversation, or a bank without git, is counted (`no_history`) and left alone.

**Stage 2's judge calls overlap, its decisions do not (2026-10-08).** After the name and fuzzy matches, Stage 2 asks
the disambiguation judge once per (name, same-type page sharing a name token), first `same` wins. Those calls used to
run one after another — on a ~1,900-page bank a 25-conversation batch made 500–830 of them at ~4 s each, 40–56 minutes
of a batch. The judgments against pages on disk depend only on the name and the bank, so `entity_resolver._Lookahead`
takes them ahead of the per-name loop: at most `sleep_resolve_concurrency` calls in flight
(`CICADA_SLEEP_RESOLVE_CONCURRENCY`, default 3; 1 is the serial loop), and on a plan engine still under the
process-wide `agent_max_concurrency` cap Stage 1 runs under; at most `LOOKAHEAD_NAMES_PER_SLOT` (4) names per slot
ahead of the loop. A name's own candidates stay sequential with the first-`same` exit, and everything that depends on
the loop — a direct match to an in-cycle create, an in-cycle create as a candidate — is still decided inline, in
order, so every decision and every call is the serial loop's. A cancel or a plan limit starts no new call and waits
out the ones in flight (a plan call is never interrupted); the engine error is still what `resolve` raises, so the
drain pauses as before.

**Stage 3's calls overlap, its results do not (2026-10-09).** Stage 3 asks the engine once or twice per page a batch
updates — the synthesis, then (with a summary) the contradiction check — and those calls ran one page after another:
~250 calls a 12-batch run with summary synthesis off, and roughly 750–1,250 more with it on (`summary_synthesis_enabled`,
~2 calls per summary update, 1 per facts-only one), minutes per batch. A page's calls depend only on its own change and
the pages as read before the stage, never on another page's answer, so `conflict_resolver.resolve_and_prune` first
decides in order, with no call, which pages are asked and with what (`_page_job`: a missing page, a hand-edited page
under synthesis, an update with nothing to merge and a re-read are settled there), then runs those pages' calls with at
most `agent_max_concurrency` pages in flight (`CICADA_AGENT_MAX_CONCURRENCY`, default 3; 1 is the serial loop; a plan
engine is held to the same number process-wide by the provider permit; no Stage 3 knob of its own), pages started in
order (`_overlap_pages`). Since G98 (2026-12-06) the write calls (article or synthesis) are Stage 3's only calls; the contradiction checks that
followed them are gone. Once every answer is in, the results (the synthesized body or article) are applied in the pages' order, so `changes`, every page Stage 5 writes
and every inbox item (a second conflict on a page merging into the first's item included) are byte-for-byte the serial
run's (`test_conflict_resolver_concurrency`: randomized per-call latency, concurrency 1 vs 2/3/5/10, both synthesis
settings). Stage 3 still writes nothing and holds no write admission; Stage 5 writes, as before. A cancel is polled
before each page starts: no new page starts and the pages in flight finish. An engine error starts no new page, waits
out the ones in flight (a plan call runs in a worker thread and is never interrupted) and re-raises the error of the
earliest page that failed — the one the serial loop would have met — as the same exception object, so the drain's
plan-limit pause and its error classification are unchanged. Measured on a fake engine through a threading permit
(25 updates, 20 with a summary: 45 calls, 8–12 s per synthesis call and 2.5–3.5 s per contradiction call):
304 s serial (concurrency 1, as before), 110 s at 3 (the default), 38 s at 10 — the measured run's setting, ~4.4 minutes
saved per batch.

**Fewer calls per conversation (2026-10-20).** A scheduled 14-conversation night on haiku made 574 model calls
(owner's telemetry ledger): disambiguation 268, merge 116, conflict 110, extraction 48 — reading was 8 % of them.
What triggered each:

- **Disambiguation** — one call per (extracted name, same-type page sharing a content word or listing the name as an
  alias), one after another until the first `same`. A name sharing a common word ("google", "model", "review", a
  first name) with N pages cost N calls, almost all `different`. Now **one call weighs up to `JUDGE_BATCH` (6) of a
  name's candidates** (`entity_resolver._llm_judge_batch`, `_DISAMBIG_BATCH_PROMPT`): the same guidelines, each
  existing page a numbered entry cut as the one-pair prompt cut it (2,000 characters; an alias entry carries the alias
  note and its page context first, and the name's connections ride along), one decision per entry. Candidates keep
  their judging order; a call holding a `same` ends the name and the first `same` in order is the match, so the
  rule is the one-by-one loop's. A lone candidate keeps `_DISAMBIG_PROMPT` byte for byte. An answer is read only when it
  lines up (`json_parse.numbered_rows`: its numbers exactly 1..n, or no numbers and exactly n rows); 0-based, duplicate,
  missing or mixed numbering, or a short or long list, is `unsure` for every entry (as an unreadable one-pair answer),
  never a decision read against the wrong page; an engine error still raises. The stage keeps its name
  `disambiguation`; its plan schemas take both shapes (`agent_engine.SCHEMA_BY_STAGE`,
  `engine_schemas.disambiguation_schema`).
- **The judge read nothing about the new name.** It was given the extraction's `description`, a legacy field
  Stage 1 almost never fills (1 of 79 entities on the synthetic night) — `summary` is what it writes. So nearly
  every call compared a page with "(empty)", and the guidelines' own rule ("an empty description and names that don't
  obviously line up" → `different`, a bare first name → `unsure`) made every first-name mention a "Possible duplicate
  of …" question. Stage 2 now reads `summary`, falling back to `description` (`_effective_summary`), for the name, for
  an in-cycle create as a candidate, and for the context of the questions it files.
- **Conflict** (removed by G98, 2026-12-06: Stage 3 makes no contradiction call) — one contradiction call per updated page with a summary. Then **one call checked up to
  `CONTRADICTION_BATCH` (5) pages** (`conflict_resolver._check_pages` → `_detect_contradictions`,
  `_CONTRADICTIONS_RULES`): every line of the one-page definition, then each page in its own numbered block with the
  same cuts (4,000 / 2,000 characters) and dates, answered in its own result. A page's check reads only its page as it
  was before the stage and its own update, so the checks run after all the write calls, grouped in the pages' order
  (the groups depend on that order alone, so every concurrency asks the same calls); results are applied in the
  pages' order as before. A lone page keeps `_CONTRADICTION_INPUT` byte for byte; an answer that does not line up (the same
  rule) files no question for any of its pages, as an unreadable one-page answer.
- **Merge** — one write per page with something to write (the article or the synthesis), already none for a stub, a
  re-read or a hand-edited page. Unchanged: its output is the page, too long to share a call.

Not built, and why. *A deterministic pre-filter on names* ("both names have a word of their own" → different): on
the synthetic night every such pair was `different`, but the same shape covers "Personal Site"/"Personal Website",
"ML Pipeline"/"Machine Learning Pipeline", a nickname and a surname — the judge exists for those, and with batching
the pairs it would remove share a call with the ones it must keep, so it would save a call only for names whose
every candidate it removes. *A cross-run decision ledger*: keyed on what the judge reads it never hits (the
description is new every conversation); keyed on less it replays a `different` the new description might overturn —
the first-name case. *An embedding-distance cut*: a threshold that is conservative on the synthetic night is a guess
on the owner's bank. Exact names, fuzz > 85 and a type mismatch were already settled with no call.

Measured (`benchmarks/scale/sleep_calls.py`: a ~290-page synthetic developer bank, eight conversations, one drain on
the plan with haiku for every stage, one call at a time, articles and summary synthesis on, the clock pinned; a
prompt the change did not alter is answered from the earlier run's record, so the bank diff is the change's own):

| calls per conversation | extraction | disambiguation | merge | conflict | skills + inbox | total |
|---|---|---|---|---|---|---|
| before | 1.0 | 4.4 | 5.4 | 4.6 | 0.6 | 16.0 (128) |
| batching | 1.0 | 2.6 | 5.4 | 1.0 | 0.6 | 10.6 (85) |
| batching + the judge reads the summary | 1.0 | 2.6 | 6.1 | 1.1 | 0.5 | 11.4 (91) |

Batching alone: every page, claim and source identical; of 35 judged pairs 33 got the same decision, and the two that
differ flip on the one-pair prompt itself (re-asked three times each: `different, unsure, unsure` and
`different` ×3 against a recorded `unsure`) — run-to-run variance, not the batch; 37 contradiction checks, none found
either way, and on ten labelled pairs (five unresolvable) the one-page and the batched check were both 10/10. The
summary fix then merged six first-name and short-form mentions into their own pages (a colleague, the advisor, a
recruiter, a teacher, a friend, the thesis) — correct on the fixture, the namesake pages judged `different` —
instead of filing six "Possible duplicate" questions (inbox 15 → 9), so six more pages were updated (merge +6,
conflict +1). Stage 2's wall time 137 → 96 s; contradiction-call time 130 → 55 s. For the 14-conversation night
above: disambiguation ≈ one call per name with candidates (≤ 6 each; ~60–90), conflict 110 → 22, merge ~116–130,
the rest unchanged (extraction 48, inbox tend 18, enrichment 12, skills, web check): **~280–320 calls, ~20–23 a
conversation, against 574 (~41)**. The owner's own next night is the measurement that counts.

**An alias brings its page to the judge, never a decision (2026-10-08).** The judge's candidates used to be only the
same-type pages sharing a content word with the name, and Stage 2 never read a page's `aliases`, so a short form or
acronym the bank had already recorded for a page (no shared word) never met it and became a duplicate page or pending
line. Now a same-type page that lists the name among its `aliases` (`entity_resolver._alias_index`) is a candidate
whether or not a word is shared, and is judged **first**, ahead of the token-sharing pages. It is not settled on the
alias: a first name recorded on one person page, or letters a different thing also uses, is exactly the case the
owner ruled out, so no page, a person page least of all, is merged on the alias alone. Instead that call carries the context
Cicada already has: a note that the page records this name and that an alias is a lead, not proof
(`_ALIAS_NOTE`); the page's other names, then its summary, key facts and `## Related` ahead of its history, so the
2,000-character cut keeps them (`_alias_page_context`); and what the name was connected to in the batch — its
relationships and the names mentioned in the same conversations, speaker references left out (`_batch_connections`).
`same` merges and folds every same-name extraction (every conversation credited); `unsure` files the usual "Possible
duplicate of …" inbox item for the person; `different` moves on to the token-sharing pages, then to a page of its own
or a pending line, as before. An alias two pages share puts both in front of the judge. The context is built before
the loop from the batch and the bank, so the lookahead still decides exactly as the serial loop. Calls: one per
same-type alias holder judged (first `same` stops; since 2026-10-20 the holders and the token-sharing pages share one call, the holders as its first entries — see *Fewer calls per conversation*); a name with no shared word went from 0 calls and a duplicate to
usually 1 call; one that shares a word and names its alias holder usually costs fewer calls than before, because the
holder is judged first. A judge call with no alias candidate gets the prompt it always got, byte for byte. Link recon
(`match_existing`) does not read aliases.

**One person, one page: leads, never merges (G209, 2026-10-22).** A live bank held one person three times: a
full-name page already listing a handle as an alias, a page titled by the handle (both born in one Sleep run), and
a pending line `handle (Full Name)`. Measured there: 14 of 277 person pages carried a name that another person page
listed as an alias. Four gaps caused it, each closed:
- **In-cycle alias parity.** `_created_llm_candidates` reads an in-cycle create's aliases the way
  `_existing_llm_candidates` reads a page's. A same-type create listing the name is judged first, with the alias
  note, the create's other names (`_alias_context`) and the name's batch connections. A name with no shared word now
  meets the create, where before it got no candidate at all. Same rule as on disk: `same` merges, `unsure` asks.
- **An exact page no longer hides the alias.** When a name matches its own person page and another person page lists
  that name as an alias or links it as an account, Stage 2 files "Possible duplicate of …" with no model call
  (`person_leads.PersonIndex.leads_for`, `_create_lead_clarification`). The context says the lead in words ("<holder>
  already lists "<name>" among the other names it goes by"). The mention is still credited to its own page: it is
  never a merge. A pair the person called different (`merge_rejections`) is never asked again. A mention of the name
  closes an open duplicate question only when it merged into the page that question proposed
  (`check_organic_resolution(merged_into=)`).
- **A linked account is a lead.** A profile link on a person page (`x.com/<h>`, `github.com/<h>` but not a repository
  under it, `instagram.com/<h>`, `linkedin.com/in/<h>`, in `sources:` or in the body; a `/status/` post link only in
  `sources:` — one written in the body is a post BY that account the subject shared, never theirs,
  `person_leads.account_links`, owner 2026-11-04) makes a new person name equal to that handle a question, never a
  page: the name parks as a pending line, and the question context names the account. A handle is never derived from a
  name; it must already be written on the page.
- **`Full Name (handle)` / `handle (Full Name)`** in a person extraction (`person_leads.split_named_handle`: one side a
  handle, `@x` or one lowercase token that is not a relation word, and the other two or more words) is keyed by the
  full name with the handle as its alias. The raw spelling still resolves edges and claims (`name_to_id`). A pending
  line parked under that spelling folds into the page the full name resolves to, with its text, credits and held claims,
  and leaves the store through `promoted_pending`.

- **A held name meets the page its alias names (W1, benchmarks/newuser 2026-10-22).** Specific names are judged
  first, so a full name said once (aliases the short name and a handle) is held before the short name its other
  conversations promote has a page. After the loop, every held person name — this batch's and the pending store's —
  whose recorded alias is the name of exactly one person page raises "Possible duplicate of …"
  (`_held_alias_questions`); an alias two pages answer to asks nothing. At most three such questions about a name with
  no page are open at once (`MAX_HELD_ALIAS_QUESTIONS`), so a first Sleep over a long pending store never floods the
  inbox; dismissing a "Possible duplicate" card records the pair in `_merge_rejected.yaml`, like "not the same", so
  the line re-read from the store is not asked again.
- **A person met only in saves joins a page on an exact name or alias alone, and asks nothing (G245, ruling 80's plan, Track 2c;
  `saves_bounded`, `entity_resolver._from_saves_alone`).** A person's name every conversation of which — this batch's and
  any an earlier run parked it from (`PendingEntity.episodes()`) — is a saved item with no words of the person's about it (no
  `## Why it was saved`, `## Saved because`, `## User note`, or a person's `## Note` that names it: a reason that does not
  name the person is about the post) skips the judge, the first-name-across
  rule, the same-name planning (`_plan_same_name_people` leaves a save's mention out) and the G209 "account" lead. It joins
  only the page TITLED exactly so, or the one person page that lists it among its aliases (`_exact_person_match`; the guards
  of the direct match stand: a recording's page, a name two pages answer to, a page the person said it is not): a post's
  "Sam" beside the page "Sam Example" matches neither, writes no alias, fact or source there, and is held. A bare name that is
  a page's whole title still joins it: that page IS named so. The held name raises no "who is this?", no "same person?"
  (`_held_alias_questions` skips a line only saves named) and no lead question, and keeps at most 3 held claims
  (`storage.md`, "What a save may add"). A single conversation of the person's own — now, or in the line an earlier run
  parked — makes the name theirs and every rule as it was. Counted as `saves_names_held` (names only saves carried that no
  page took) in the run's report.
- **A held full name meets the page its given name titles (benchmarks/newuser 2026-10-23).** A held name with no alias
  that names a page asks the same question when it is a full name as written (two to four capitalised name words, no
  handle, digit or parenthesis), it has no page of its own, and its given name (folded) is the whole title of exactly
  one person page while no other person page's name begins with that word (`_given_name_pages`): "<given> <surname>"
  held beside a page titled "<given>" asks; two pages for one given name ("<given>", "<given> <other-surname>") ask
  nothing. The owner's page and a page titled by a relation (`role_people`) never count. Same cap, same
  `merge_rejections`, never a merge; the card says the conversation named the full name and the page carries only
  the given name.

- **A number in a chat (ruling 55, behind its switch; `storage.md`, "Phone numbers").** With its switch on, the person's own new
  lines hold a token instead of a redaction (`phone_numbers.tokenise_batch`, before the stager, in both chat ingests),
  for a phone word tied to the digits, an "add" or "save" with a capitalised name at 9+ digits, a change said with a phone word, or a run of 9+ the vault
  already holds; an agent's reply, another speaker's line and a forwarded message are redacted only for a phone word somebody owns or a run of 9+ the
  vault holds. Any other run stays, "Ana N" and a line of only digits included (`storage.md`). A stored line never moves: a stored sitting is rebuilt from its body, and a line posted again keeps its
  stored words, so turning it on re-reads no old chat. Stage 1 gets a note only when the conversation holds a token;
  `phone_numbers.take` keeps an entry only on the person's own located line and takes every token out of the prose.
- **One person across sources (owner 2026-10-28, `contact_identity`).** Stage 1 marks a `person` entity of a chat
  sitting whose name or alias folds to exactly one participant (a group member or a one-to-one chat's person) that
  carries an address-book card (`contact_card`, never the model's). Stage 2 reads it before any name: the one page
  whose sources carry the card's ref is the match (a mention spelled otherwise in the chat lands there, a same-name
  page of someone else never takes it), and a one-to-one correspondent finds that page before `find_page`. With no
  such page, a waiting card is used **only once the usual rules promote the mention** — the page is then born under
  the card's name with its photo and sources (`WaitingIndex.by_id`); below the bar nothing is made (owner
  2026-10-20). Never the owner's card or page, never a relation-only mention.
  **LinkedIn rides the same birth (G245, owner 2026-11-24).** The kept LinkedIn connection that matches a person being
  born attaches in that write, and a waiting card and a waiting connection of one full name are one lead — the page
  born from the card has both. A connection alone never promotes; one full-name mention of one does (its link proposed);
  see *LinkedIn connections* above.
  **A first name heard elsewhere is asked, never joined.** A one-word person name heard outside a chat (a harness
  session, an export, a note, a calendar entry) that begins exactly one full-name person page heard in a chat —
  on disk or born this batch — is never joined on the first name: a judge's `same` or `unsure` becomes the question,
  and a held one asks after the loop (`_held_alias_questions`, `_full_name_pages`). The question records where each
  side was heard (`heard_in: {mention, page}` — words, never ids; a chat is an origin in `chat_live.CHAT_ORIGINS`,
  and the other side is worded by the origin its source really writes: a harness or chat export by its app,
  `apple-notes` "in your notes", the Telegram bot's `telegram` "in a note you sent yourself", `calendar-local` /
  `calendar`, `reminders-local`, `notion-export`, `wispr-flow`), and the inbox says it in the owner's words:
  "Is the <name> in your group chat the same <name> you talked to Claude about?" (`inbox_wording`). A model's trailing
  note on the name ("<name> (unnamed surname)") is ignored for this. Seen on haiku through the real doors
  (`/sources/messages/sync`, `/capture/turn`, Sleep, `GET /inbox`), synthetic chat and session, 2026-10-29.

**A first name joined to the person who newly appeared the same week (G245, owner 2026-11-24: "yes ofc join. and this should
happen accross sources (even chats, conversations, etc)"). Sleep decides and reports; it writes nothing yet.** He met people at
an event, connected with some that week and wrote a few first names in a note. A page titled by one first name
("<given-a>") and the one person who newly appeared the same week ("<given-a> <family-a>", a LinkedIn connection or a
waiting Contacts card) are tied together by Sleep itself, undoably, on two independent kinds of evidence: the NAME (the first
name is the given name of the full name) and the TIME (both first seen within seven days of each other). Name alone never
joins (ruling 74); time alone never does. The code is `arrival_join` (the decision, pure, and the nightly step) and
`arrival_join_write` (what it would write, its record and "Not them"); the step runs in the engine-independent tail after
74a's review and 74b's join and before the catch-up proposers, the write (when it is live) is its own `cicada` commit before
the rematches attach, and a last step records which commits it caused after both rematches.
**It ships `arrival_join.LIVE = False`: every rule runs every night, nothing is written to the bank, and the reading is left
outside every bank for the coordinator** (`$CICADA_HOME/people/<bank>/arrival-join-report.json`; the command
`python -m api.scripts.arrival_join_report --bank <memory> [--run] [--names]` prints it per item: page id, both days, the gap,
each directory's freshness stamp, every namesake row counted by hash, the conflict and veto answers, the decision and its
reason). A one-line change flips the constant, only on the coordinator's reading of the real bank: the rules are checked on
a synthetic battery (`benchmarks/consolidation/arrival_join_battery.py`, a regression net, not a measure) and on the real tail
(`arrival_join_e2e.py`, `LIVE` forced on in the test only), but a rule written with its own test scenes measures only the
author's picture of the world.

*When it joins* (`arrival_join.decide`, in order; the first failure is the counted reason, never a name):
1. not a demo bank, the tree readable, the page not dirty (the step's);
2. the holder is a person page titled by ONE word of three letters or more, not archived, not the owner's, not titled by a
   relation (`role_people`), not a second person of one name (`sam-2`);
3. the given name matches by token equality, never a nickname, a sound, a spelling or an alias; a compound given name is a miss;
4. exactly one holder: no other person page or held line carries the word as its name, an alias or the start of one;
5. exactly one arrival, counting namesakes. Rows of both directories collapse by folded full name (a card and a connection of
   one name are ONE lead); exactly one lead has a day within seven days of the holder's (inclusive: day 7 joins, day 8 does
   not), and no OTHER lead carries a day within 30 days of the holder's, a `week` or `month` precision whose range reaches that
   band, or no day at all with a profile link or a same-name ambiguity (`Connection.dup`). A dormant old namesake with no overlap
   does not block; any plausible same-season one does;
6. the arrival is waiting: no page holds its full name (in practice rule 4 refuses first);
7. no same-name doubt (`same_name_doubts`) and no history: a pair the person called two, an alias or a source they removed that
   names this arrival, their own "Not them" on this pair;
8. nothing already points elsewhere: no full-name alias on the page, no other profile, not in a candidate pair of
   `person_duplicates`;
9. the directory is fresh: looked at on or after the holder's day plus seven (the connections' freshness is the later of the
   export day and the last successful read of the list; the Contacts' is the last sync), else the join waits;
10. the conflict screen (no model): the page's current employer against the row's company, no significant word in common
    refuses (`fact_conflict`). A role that contradicts needs a reader of words and is the veto's, never a word list's;
11. the two-read veto, through the engine door 74a and 74b read through (`same_name_tend.main_engine`,
    `full_name_join.ask_main`, so a scheduled run reaches a plan only through the person's switch, a plan limit is a pause and
    the sensitive hold applies): two differently phrased reads each given the page's facts, the person's own words naming the
    first name and the row's company, position and headline (never its name, link or e-mail) must each find nothing that fails
    to fit one person; one doubt, one "unsure" or an unreadable answer is no join. An answer is cached outside the bank by the
    digest of what it read, so a bank costs one read pair per candidate, not one a night; at most six candidates a night.

*What "newly appeared" means, per source.* A LinkedIn connection: its `connected_on` day at `day` precision only (a `week` or
`month` row is never THE arrival, and blocks when its range reaches the band). A Contacts card: the day the app first saw it
WAITING (`contacts_local.first_seen`, kept outside every bank beside the waiting cards): the first sync marks everything seen
with no day; a later sync stamps a new card only when the previous sync was at most three days earlier and at most five cards were
new in it (a phone restore, an iCloud merge or a vCard import adds hundreds: none of them is stamped); a card that ever matched a
page is never stamped, so one that returns to waiting after a split, an archive or an undo is not new. An unstamped card is
dormant, never an arrival and never a blocker. The first-name side's day is the earliest day of the page's own conversations that
count as time (`episode_time`, never a save, a feed, a tab group or a calendar entry), by the conversation's own `timestamp`
day, never the day it was received or read. **A note** is dated by its CREATED day (`created_at` on its episode, sent by the app
beside the dump as `noteCreated`, Notes' locale-free local ISO time; an older app sends none, so a note it kept has no day) and
only when it was not kept alive past a week: a note's `timestamp` is its last edit, so a line added today to an old note never
makes the note look new. **A file of a watched folder** that is not a meeting gets no day either (its `timestamp` is the file's
modified time when first read and no revision moves it); a meeting is dated by its own day and the report says `meeting`. A page
with no day never joins.

*What it writes when it is live.* The join IS the alias: the arrival's full name is added to the page's `aliases` (one `cicada`
commit, trigger `sleep/arrival-join`, its own path only, restored if it fails; the title stays, no claim moves, no page is
made). The existing rematches then attach: an alias-only LinkedIn match writes the link with `match: alias`, never confident,
so no photo request leaves the Mac until the person takes it (`person_photo.is_own_account`); a card's sources and photo attach
through the Contacts rematch. The commit message and the record carry page ids, both days and the gap, never a directory row's
name, company, headline, link or e-mail. The page's frontmatter keeps `arrival_joins: [{id, alias_key (a hash of the folded
name), refs (the rows' hashes), days, delta, state, commits, claims, sources (a hash of each link)}]`, so a handed-over or moved
bank keeps its undo.

*"Not them"* (`POST /entities/{id}/arrival-join/undo`, on the connection's row and on the page's History row): in one commit
set the name leaves through the removed-alias record (`aliases_removed`, so no automatic writer adds it back), the LinkedIn
link through its tombstone (`sources_removed`) and the claims it wrote are closed by id, the Contacts entries leave through the
refusal rows (`_contacts_rejected.yaml`) with the face, and the pair is refused: against the page of that name when one exists,
else by the holder and a hash of the name in `_merge_rejected.yaml` (`merge_rejections.arrival_refusals`, `refused_by_name`).
The commit carries `Undoes: <sha>` for every commit the record lists. If the person changed the name or took a link since, it
writes nothing and says which name, link and claims remain, each by id. The nightly refusals step (before the same-name
review) turns each refusal whose name now belongs to a page into a refused pair of pages, which every other joiner already
honours. The count of `undone` records is the live false-join measure.

*A first name still held below the promotion bar (Route H, `arrival_birth`, G245, ruling 79 (c)).* The owner's own example: a first
name written once in one note normally has no page, only a line in the pending store (`pending_entities.jsonl`), so the page route
above never sees it. Each night the same step reads every held one-word person line with a namesake in a directory as a case of
the same list, and `arrival_join.decide` applies every rule to it unchanged (two namesakes, a stale directory, a conflict, the
two-read veto, a doubt, a split, a relation title, the owner's own name, a full name already on a page); the veto draws on the
same night's bound (`MAX_VETOES`) and the same cache. What differs for a line: its words must be the person's OWN in a
conversation of its own day (a marked turn of his, or his own unlocked note by its created day; never an agent's reply, a relayed
turn, a save, a tab group, a calendar entry or a feed item), several own conversations more than a week apart are a name that has
been around (no day), and a second person of one name (`title`), a name held against a page, one the person said is none of those
pages, a message correspondent, a self-reference and the owner's given name are never holders. It runs in the tail rather than in
the resolver where a name would be held because the directory must be looked at a week after the name's day: at the moment a name is
first held it is never yet fresh, and the join would wait for a second mention, which promotes the name anyway.
**It ships `arrival_birth.LIVE = False`, a switch apart from the page route's:** nothing is written and the name stays held exactly as
before; the report (`arrival-join-report.json`, version 2) carries the decision as an item marked `"route": "birth"`, `would_birth`,
a held name keyed by a hash (`held-<hash>`; the command prints it with its words only under `--names`, to the terminal). Live, the
page is born in ONE `cicada` commit (subject "Arrival join", trigger `sleep/arrival-join`) under the arrival's full name through the
promotion's own page writer, the said form kept as an alias, a LinkedIn connection of the lead attached in the same write and only
proposed (`match: alias`, never confident, no photo request), the line's words and credits on the page, its held claims landed on
it by the path a person's own "this held name IS that page" takes, and the line out of the store; a Contacts card attaches through
its rematch. The frontmatter record is the page route's with `birth: true`, a hash of the said form and the conversation ids.
*"Not them"* (the same route and record) ARCHIVES the born page (`status: archived`, `archived_by: {reason: arrival_birth, prior_status,
prior_confidence}`, `removed_at`; the commit is in git), takes the said form off through `aliases_removed`, the proposed link and
the claims it wrote as the page route does, puts the held line back as it stood in the commit before the birth (read from the
bank's own history; without it nothing is written), and refuses the pair (`merge_rejections.add_rejected` of the held name and the
page, which the resolver's `_said_different` and every other joiner honour). It writes nothing and says what is left when the
person changed the name or took the link, or when the page has heard another conversation since.

*Out of scope here* (later tracks): two pages (ruling 74's machinery gaining time as a third kind), nicknames, and chats and meetings
as the full-name side.

**What a question between two people rests on (owner 2026-11-04, `pair_evidence`).** "Is <handle> the same as <owner>?"
reached the inbox at "Cicada's guess 0.90" with a chat with someone else, naming neither, as its evidence ("why tf would
<handle> be me?"). Measured on a copy of the owner's bank (real values redacted): a link to a post BY the handle,
written on the owner's page, read as the owner's account; `leads_for` fired whenever any conversation matched the
owner's page, so the question took that conversation; and the guess was the matched mention's extraction confidence.
Three rules, read by every producer through `ClarificationManager.create` (and by Stage 2 before it holds a mention:
a question that may not be asked holds nothing back — the name goes on by the usual rule, `_unaskable_pair`):
- **The owner's page is never paired with another person** without the person's own words naming themselves by that
  name or handle: a located line of their own turn ("I'm <h>", "my handle is <h>", "soy <h>", "me llamo <h>" … the
  name ending the phrase; never an agent's words, never "<h>'s fan"), or the name/handle they gave Cicada for
  themselves (`owner.json`) — `self_named`. A link, an alias Sleep wrote or a shared word is not that.
- **The evidence names both sides:** one conversation naming a spelling of each (name, aliases, the mention as said,
  whole words) — the item's own, then each page's own conversations, then the lexical index — becomes the question's
  `source_episode` (`pair_episode`). For two people none means no question. A question the record raises with no
  conversation (`role_people`'s one-at-a-time relation) is exempt, and so is a first name heard in one place against a
  full name heard in another (one person across sources, below): its evidence is the two conversations, said in the
  question's words (`heard_in`). An older card whose own conversation names neither
  shows one that names both, derived on read (`InboxContext._pair_episode`: each page's six newest conversations,
  then the lexical index as it is, never a wait).

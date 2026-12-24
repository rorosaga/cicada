<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Decay, claims and evidence

### Decay classes (G66)
Why a class and not a bare per-writer rate: a hardcoded float was invisible to the agent, fixed for the person, and
decayed bookmarks that never become less true (moved here from CLAUDE.md's decisions table, 2026-12-03).
One resolver, `api/services/decay_policy.py`. `resolve(fm)` returns `(class, rate)`: an explicit
`decay_class:` wins; otherwise inferred from `type` (`media` → evergreen, `skill` → durable, else
active) so legacy pages keep working. An explicit numeric `decay_rate:` still wins for the three
decaying classes; `evergreen` pins its rate to `0.0` unconditionally.

| Class | Base entity rate/wk | Claim multiplier | Meaning |
|---|---|---|---|
| `evergreen` | 0.0 | 0.0 | Never fades — the *page*. Artifacts (media/bookmarks) + anything the user pins. Its facts fade by their own class, except on media (ruling 94). |
| `durable` | 0.02 | 0.5 | Stable preferences, skills, long-lived concepts. |
| `active` | 0.05 | 1.0 | Default for a belief about the user's life. |
| `volatile` | 0.15 | 2.0 | A thing that is itself short-lived: an event, a trip, an application, an errand, a decision still being made. Never a person, a company or a project (below). |

**Anti-pollution rail** (mirrors `PRODUCIBLE_ENTITY_TYPES`): for a *page*, Stage-1 may propose
`durable|active|volatile` and **never `evergreen`** (`AGENT_PRODUCIBLE_DECAY_CLASSES`, enforced at
extraction AND again in the create branch). Evergreen is reserved for ingest writers and the user,
so an over-eager extractor can never stop the graph from archiving.

**The class belongs to the thing, never to a fact about it** (2026-11-23). Stage 1 used to read `volatile` as "a fact you
expect to change within weeks", so a sister who is moving flats, a friend just promoted and an employer the person had
just joined were each classed volatile for the page's whole life: on the benchmark the employer, the sister and a
colleague of three meetings faded 3x faster than a programming language, a colleague sat below the question line 18 days
after the last meeting, and six weeks of silence would have archived the employer and the sister. A fact in motion is a
claim (a value, a relationship) with its own dates and its own closing (`value_alignment`, `progress`); it never changes
how fast the page fades. The extraction prompt now defines `volatile` as a short-lived *thing* and `active` as the right
class for the people, companies, projects and tools the person has a relation with, and one rule holds it in code:
`decay_policy.agent_class(value, entity_type)` refuses `volatile` for `person`, `company` and `project`
(`ENDURING_TYPES`), at extraction (`entity_extractor.sanitize_decay_class`) and again where a page is born
(`conflict_resolver.apply_changes`; the `project` word is read before ruling 56 writes the page as a `concept`). The
page then takes the type's default (`active`). Rates, thresholds, the floor and the cap are unchanged. **Pages already in
a bank keep their stored class** (the person's own pick through `PUT /entities/{id}/decay` is stored the same way, so a
read-time rule could not tell it from a model's word; nothing rewrites a bank): the rule applies to every page born
after it, and the person can still set any class by hand.

**A fact has its own class (ruling 94, ROR-129).** `Claim.decay_class` (`evergreen|durable|active|volatile`, omitted when
unset) and `Claim.class_by` (`model|user`). The extraction model gives one for every relationship and value (`fact_class`,
any language, no word list; `decay_policy.fact_class_proposal`; required in the plan's schema) and **may say evergreen for a
fact**: what is true for life, and a finished milestone of the person's life story (a school completed, something
founded, a job or internship held; owner 2026-12-02), while a finished everyday act is volatile. A restatement carrying
a class replaces a model's, never a person's (`claim_reconciler._merge_fact_class`). One resolver, `decay_policy.fact_class`:
a media page's facts never fade; otherwise the fact's own class, else its page's, and **an evergreen page that is not media
lends `active`** (the page never fades; its facts do). A fact that never fades keeps its clock at when it was said (the read
day is never stamped), so letting it fade later charges its real age. **"Keep this fact"** (`fact_keep.set_keep`,
`POST /entities/{id}/claims/{claim_id}/keep`, `{keep: bool}`): evergreen as the person's word, confidence at least 0.6, one
commit as `user`; `keep: false` undoes it (or a model's evergreen) and the model cannot propose it again. A kept fact never
holds its page up. **Fading never closes a fact:** `ClaimModel.faded` (`claims.is_faded`, below 0.2, not evergreen, not an
event) is the page's cue to dim it and move it to the page's older part (quiet text at the end of the article, never a fold,
`app.md`; `page_citations` flags `faded` and carries `older`); `cicada_get_perspective` lists it last under "Older, faded".
A page that never fades raises no page-level "No recent mentions" item; a fact on it is charged **weekly**, not nightly
(`FACT_CHARGE_MIN_DAYS`, measured: 1.5 MB against 9.8 MB packed a quarter on a 8.7k-line ledger). **A fact nobody has read for a class** (`class_by` unset: written
before ruling 94, or by a writer that proposes none, such as an agent's claim) **on an evergreen page keeps not fading**
until a model reads it: Stage 1 stamps `class_by: model` on every fact it writes (no class is its default, `active`), a
restatement marks an unread fact read, and **Sleep reads the rest by itself** (owner 2026-12-02, `fact_class_pass.run_tail`,
a tail step after In short): open, non-event facts with no class on an evergreen page that is not media, 60 a call, at most
`CALLS_PER_RUN` calls a run (the rest waits for the next run, so an interrupted run resumes), with Stage 1's own rule. The
same write charges each newly classed fact the silence its conversations prove (`age_recompute.charge_proven`: last said to
the day Cicada read it, `faded_by_age` under the question line), so it fades by its real age, not from the read day. One
commit a run (trigger `sleep/fact-classes`) under the model that answered: the undo. A fact the answer gave no class is read
too, with none. Engine: Sleep's when it is a plan (ruling 4b's switch on a scheduled run) or a local model, else the
person's Claude plan beside it (`engine_select.claude_plan_beside`); with only a metered key the step is skipped, said in
words (`metered_only`), and those facts keep not fading. `api/scripts/read_fact_classes.py` is the report (dry run: the
facts waiting, calls, tokens, engine, estimated cost) and `--apply` runs the same read now (a key only with
`--allow-metered`). Measured on a copy of a real bank (owner's page, 9,414 unread facts): 157 calls on the plan.

**Both engines honor it.** `conflict_resolver.resolve_and_prune` skips evergreen entities outright —
no decay math, no nudge, never auto-archived, so a bookmark can't generate a "still interested?"
question. `claim_reconciler._decay_claims` multiplies its per-epistemic × source_trust rate by the
fact's class multiplier (its own, else its SUBJECT's; see above). Since G147 the class rate is the *base*: both engines multiply it by the
spacing factor and the per-type pace (see Temporal decay).

### Claims, evidence and provenance

**Claims** are the machine-legible half: typed predicates, bi-temporal validity, observer and trust.

**A claim brought in from a second home** (G132, ruling 109) keeps its id unless this bank already uses it anywhere;
then it is re-minted `clm_<day>_m<digest>` (the digest of the source bank's id and the old id) and carries
`merged_from: <source bank id>/<old id>`, which never changes and is omitted on every other claim. Its premises and
supersession links follow the re-mint; its history, `valid_from`, authorship fields, decay class and the person's keep
are unchanged (`bring_in_apply`).

**Whose belief (observer).** `agent` is Cicada's own reading of a conversation (every Stage-1 claim by default), the
owner's id is the person's own word (`user_stated`), and `external:<name>` is someone else's. Since G179 Stage 1 writes
`external:<name>` itself for a claim whose located evidence lies only in a message conversation's other side — a texted
AI agent's `assistant` turns or a person's `speaker` turns, named by the episode's `correspondent` — so "Instinct said
alpha-project launches next week" is Instinct's belief in its own slot (the reconciler's key includes the observer), never
the person's and never superseding theirs. A relationship the model labels with an observer has it dropped; a claim the
person's words also back stays `agent` (`capture-and-sleep.md`, Stage 1). The claims *about* that correspondent live on
their own page — a `tool` for an agent, a `person` for a person, a new one always under `<id>-agent` / `<id>-person` —
never on a same-name page of another type; below the promotion bar they are held on the pending line keyed by that id
(`correspondents`; `capture-and-sleep.md`, *Entity promotion*). The observer stays `external:<name>`, the correspondent's name, whatever id the page has.
**The same for any assistant (2026-10-27, `entity_extractor.assistant_observer`):** a claim whose located evidence lies
only in a harness session's `assistant` turns is `external:<harness>` (`external:claude-code`), only in a chat export's
assistant turns `external:chatgpt|claude|gemini`; a relayed episode (`evidence_kind`) keeps its own rail. Such an
observer — `external:<the agent the claim's own origin names>` — **shares Cicada's own `agent` slot**
(`claim_reconciler.slot_observer`, the reconciler's key `K`): it is the same extraction of the same conversation, so a
newer value closes an older whichever wrote it, a restatement reinforces, and the bank's assistant-only claims written
`agent` before 2026-10-27 stay in step without a repair. The trust table and the owner's-words rail still decide, so
neither closes the person's own claim; a texted agent's or another person's `external:<name>` keeps its own slot. Every
Stage-1 claim read from an episode with a `session_id` carries it in `session_ids` (`capture-and-sleep.md`, *Facts keep
their context*).
`external:linkedin` (2026-10-16) is what LinkedIn listed — a connections export or one profile the person's agent read —
on a page Cicada already had: `works-at`, `role`, `connected-on`, dated, `source_trust: external`, origin
`linkedin/connections|profile`; `linkedin_people` keeps that slot one dated line per predicate, newest wins, and never
touches another observer's claim (`capture-and-sleep.md`, *LinkedIn connections*; `mcp.md`).

**The fence is JSON Lines (DECIDE-1, owner 2026-10-08).** A page's claims live in one ` ```claims ` fence, one claim
per line, each line `claims._jsonl_line(Claim.to_dict())` — the one encoder every writer uses (a raw writer passes its
mapping); `[]` when the page has none. JSON escapes every character a line splitter splits on (NEL, LINE and PARAGRAPH
SEPARATOR included), so a claim is always exactly one line of the page. The reader is dual
(`claims.load_fence_payload`): a fence whose first non-blank line opens an object is JSON Lines, anything else the
legacy YAML list, read exactly as before. A writer that re-renders a fence (`write_claims`) emits JSON Lines, so a
legacy page converts on its first write; `append_claim_entries`, which must not re-render, appends in the fence's own
form. `python -m api.scripts.migrate_claims_jsonl --bank <path>` reports counts (a dry run); `--apply` converts every
remaining legacy fence in one `cicada` commit — never automatically, never while Sleep runs. Its own process cannot see
Sleep's flag, so it asks the backend and fails closed like claim recovery: only a 200 saying `writing: false` and not
`running` lets it write (no backend refuses too; a slow or absent answer is asked again, three tries of 8 s, and a
refusal says whether Sleep was running or the backend was slow, unreachable or unreadable, `backend_problem`; every
maintenance command that imports `backend_running` gets the retries); a page with uncommitted changes, or written again during the run, is
left out of the commit for its own writer. Why: PyYAML builds every
node in Python even on the C loader (~150 µs a claim: 0.5 s for a 3,500-claim page, ~3 s for a 2,000-page bank's
claims, paid by every full-bank reader); a JSON line is ~3 µs (`benchmarks/scale`). Spans are unaffected: a `page`
evidence offset points into the body with the fence stripped, which is the same text in either form.
A predicate the vocabulary marks multi-valued (`predicates.cardinality`) never opens a conflict.

**The facts ledger: a very long page's older facts, beside it (G290, 2026-12-22).** Key Facts only grew, and the longest
pages held thousands of lines that every reader and writer moved and nobody could read. Past `facts_ledger.FACTS_MAX` (500)
a write keeps the `SPILL_TO` (300) that matter most now on the page and puts the rest, word for word, in
`entities/<id>.facts.jsonl`, one JSON line a fact in the page's own order: its text, its source rows (`section_provenance`,
the conversation spelled out) and a hash of the page fact it stood before.
- **Read.** `parse` puts each fact back where it stood and its rows back on the frontmatter, so search, Ask, a merge, a
  revision and the article writer see one list. `parse(..., ledger=False)` is the page alone (the card);
  `ledger=False, facts=True` is the whole prose with the claims left alone (an edit, a revision, the search pieces).
- **What stays** (`facts_rank`, no model; confidence is never read). First the basics: the plainest line of each claim the
  ledger holds as lasting and heard in two conversations or more (where the person lives, what they studied), a third of
  the page at most. Once is enough for who is who to them, for a place or a date true for life on a person's page (when the
  line opens with that statement and little else), and for a fact the person kept (`fact_keep`). A line no claim states has
  no such door. Then every other fact by its age, at the pace of its class (`decay_policy`'s
  multipliers): the class of the claim the line states, else what the memory's own classed claims teach about its words
  (plain counts over the owner's page and this one; no word is listed, so no language is favoured; under 200 classed claims
  every fact ages alike). A thing said over many weeks ages slower, and each further line about one thing counts as older.
  Of near-copies the newest is ranked and the others go after every other fact: nothing is joined or reworded. A bare
  question and one more line introducing the memory's owner go last. A fact with no source row takes the day its words
  name, else 60 days before the fact above it. **A fact said again in a new conversation comes back to the page.**
- **Never a dropped line.** The rules are the claims ledger's below: a write that did not read the whole list leaves every
  ledger fact, what the ledger gains is written before the page and what it loses after, a damaged line is kept, and a
  list this module cannot read as one plain list is left whole.
- **One unit.** `page_ledgers` lists a page's files for git, a settle's put-back, a merge, a rename, caches and stamps, history
  (a move is not a change of the page), forget and hard delete. Sync to another machine, backup and bring-in take the folder.
- **Every memory waits for the person.** While no page has a facts ledger, writes move nothing, however long a page is or
  grows (`facts_ledger.held`), so updating the app starts nothing. `python -m api.scripts.move_older_facts --bank <path>`
  counts; `--apply` moves in one `cicada` commit, refused while Sleep runs, each page read back (same facts in order, prose,
  claims, source rows, frontmatter) or put back as it was; `--undo` returns every fact at any later time. After the first
  run a page that passes the limit splits as it is written.

**The claims ledger — a very large page's older claims, beside it (owner page, 2026-10-14).** A page's claims are
its fence **plus**, once the fence passes `claims_ledger.FENCE_MAX_CHARS` (64,000 characters — a median page holds a
few KB), `entities/<id>.claims.jsonl`: the fence's own JSON lines, oldest first, tracked by git with the page. Why: the
owner's page carried ~5,900 claims, mostly a per-conversation activity log ("<owner> asked about X"), 4.5 MB of a
4.7 MB file every reader and writer moved. The split is invisible above `markdown_parser`: `parse` of a page whose
frontmatter carries the `claims_ledger: {claims, hash}` stamp folds the ledger's lines back in at the head of the
fence (a line in both files byte for byte — a crash between the two writes — is read once), so all ~70 claim readers
and writers see one set; `parse(..., ledger=False)` (a frontmatter or prose read) never opens it. **A claim read never takes the fence alone** (2026-12-09): it reads `claim_reads.page_claims` (the fold, parsed once per version of the page and its ledger) or a folded `parse`. A fence-alone read moved with every spill: a neighbour's Related label changed with no fact changed, and the card's blocks read 38 of a hub's 6,000 claims. `test_claims_one_read.py` finds a claim parse fed by a read without the ledger; four history and format readers are listed there with their reason. `parse` also marks the frontmatter dict it
returns with the hash of the ledger it folded (`claims_ledger.READ`, never written to disk). `write` leaves in the
ledger every line the body carries back byte for byte. A ledger line the body does not carry leaves the ledger only
when the writer handed back that mark for the ledger as it still is — it read the whole set and wrote its change
(a rename re-subjecting every claim, a pass editing each); any other body (read without the ledger, or against a
ledger changed since) leaves every ledger line as it is. Nothing is matched by id: a withdrawn or expired claim and
its restatement share one, and both are the record (review 2026-10-14). Lines the ledger gains are written before the
page and lines it loses after it (`write_plan`), so a crash leaves a duplicate, never a loss. The rest stays in the
fence, and when the fence is over the budget lines move to the ledger until it is
under `SPILL_TO` (half), in order: closed claims, then a log's (`entity_body.is_log`: a predicate the stems positively call
activity, in a family the page holds for more than 3 objects; when unsure, a fact), then the rest, each oldest first — so what stays on the page
is what it says about its subject plus the newest activity. **A write never removes a ledger line** (a body read
without the ledger leaves it as it is); only `page_ledgers.remove` (a merged-away page, after its claims moved) and
`move` (the inbox's rename) take one away. The ledger is written before the page (a crash leaves a line in both, never
in neither) and the stamp changes with every ledger write, so every cache keyed on the page's bytes sees it. A page
and its ledger are one unit to git: `commit_paths_sync`, `commit_touched_sync` and a `checkout --` restore through
`run_git_write_sync` add the ledger of every page they name; a dedup merge snapshots every footprint page's ledger,
there or not, so a failed merge puts back (or removes) a ledger its winner write created; claim recovery reads HEAD's
ledgers as present. `write_new` and `write_document` (raw writers) never split. An existing bank
is split by `python -m api.scripts.split_hub_pages --bank <path>`, re-runnable on a split bank (dry run: counts only; `--apply`: one `cicada`
commit, refused unless Sleep is idle, each page checked to read back every claim id, evidence span and Related link
before it is written; a rerun finishes an interrupted run, committing the pages it left dirty with exactly this
migration's bytes and nothing else; a Related link that is no edge and no `related:` slug keeps its line as it was;
`hub_pages`).

**A standing fact about someone else is a value too (2026-11-23).** The "standing facts" rule in Stage 1's
prompt ended "it is theirs only when they said it of themselves", which the model read as the owner's facts alone: what
the user says of a sister (she is starting a master's) reached her page as a Key Facts sentence and, in 3 of 4 reads of one
conversation, never as a claim, so a later "she changed course" had nothing to replace. The rule now says the value rests on
the user's own line (or a speaker's own, that speaker's) about themselves **or about someone else**, never on an assistant's
guess; the same read gave the value in 6 of 6 and 6 of 6. A fact about a one-off person or thing stays held with the name
(`pending_store`, `held_claims`) until the promotion rule is met: that is a claim waiting, not prose, and the benchmark
reports it apart (`points_held`).

**A value that changes is a claim a later value closes (stated values, 2026-10-17).** LongMemEval knowledge-update
(G148): a count said as three and later as four, and a personal-best time said twice, both stayed as two undated lines
of prose with no claim to supersede — Stage 1 emitted only entity-to-entity relationships, and an unseen predicate
coexists. Stage 1 now also returns `values[]` (`{entity, attribute, value, evidence_quote}`: a count, a time or record,
a price, a size, a version or status in use — one current value of one thing, never a list or an event date), verified
like a relationship's quote and projected as a literal claim `value-of-<attribute slug>` (`claims.value_predicate`,
`entity_extractor._value_claim`). The prefix with a literal object makes it single-valued by its own shape
(`claims.is_value_claim`; `predicates.cardinality` answers `single`), never by a bank's vocabulary, so the trust table
runs as for any single-valued key — a newer value supersedes — under the owner's-words
rail (`inbox_tend.may_close`, review 2026-10-17): a value resting only on the assistant's or another speaker's words
never closes one resting on the person's own (an evidence span in their turn, or their answer), in either order; it is
asked about instead (`value_kept_for_persons_words` in the audit). **Two values of one day (2026-12-07, G98):** the one the person said last in a conversation both are spans of is the newer (`claim_reconciler.said_order`: a value wins only when a span in the person's own turn, evidence kind `user`, comes after every span of the other there), so a number they changed during one working session closes the earlier one (`supersede_said_later`), or, read after but said before, is kept as closed history (`superseded_said_earlier`); the closed claim carries `closed_why` (rule `said_later`, by `cicada`, the conversation as `ref`), a later value in an assistant's, an agent's or another speaker's turn orders nothing and still asks (owner 2026-12-08), and a claim the person picked is never ordered away. Measured on one night with no model: of 16 value questions raised, the first rule closed 7 on assistant turns; the person's turns close none of them. Two conversations of one day, or a value with no span, still ask: a long session can outlast one started after it (measured on the open pile: 2 of 12 such pairs had conversations that did not overlap in time). A question raised before this closes the same way only through a vetted row of `POST /inbox/tidy/apply` (rule `said_later`, `inbox_tend.said_later_decision`), undoable like any of Sleep's settles; Sleep's own policy never runs it. It is stricter than at arrival, because the question kept no span for the offered value: that value is located whole-word, only a held span the conversation still carries orders anything, and a pair whose values interleave, or with a third value, stays a question. Two Stage-1 reads name one attribute in other words, so a value adopts the predicate of
the open value on its slot whose attribute words match (`claims.same_value_attribute`: the same words after filler
such as "number of", or one set inside the other when the smaller has two or more — "age" never meets "dog age").
**A value moves to the thing it measures (G148, 2026-11-23; `claims.route_values_to_their_thing`):** before Stage 3, a value
whose attribute words beyond another page's open value attribute are all words of that page's id, the rest naming the
same attribute, takes that page and that predicate — "half marathon goal time" on the person meets "goal finish time" on
the race — when exactly one page and one value match; else it stays. Stage 1 is also told a value about a thing goes
on the thing, a changed value is the new value, and the person's plans, decisions and scheduled dates are values. **Standing facts are values too (2026-11-23).** A trait of a person that links to no other entity (a diet, an allergy, a
first language, a condition they manage, a job title), what a project or thing does, what someone is going to do (a leave, a
degree, a visit) and a finding of a study were prose only: the extraction had a place for a link and a number, none for them
(measured on the consolidation benchmark: a diet and an allergy stayed in Key Facts in 3 of 3 runs). Stage 1 is now told they are
`values[]` on whoever they are about, the attribute naming the kind ("diet"; "job title", valued "<title> at <employer>", so a promotion or a move closes the old one); a kind a person can hold
several of (allergies) gets one attribute per item, so one never replaces another; and "who someone is to the user" ("my partner")
is a relationship of its own, never only a shared act. It is the person's only when they said it of themselves; another speaker's
own line is that speaker's, an assistant's guess is nothing (the owner's-words rail is unchanged), and a changed trait is a
newer value that closes the old one, which stays in History. Matching and reconciliation are unchanged. A
value said before the one the page holds (a drain reads conversations in any order) is kept as closed history,
`superseded_by` the first value said after it (so history never overlaps), never asked about (`superseded_on_arrival`). The value stays in key facts too — **until a later value replaces it** (owner
2026-11-07, `replaced_facts`): in the write that closes the claim, a Key Facts bullet that says the replaced value (a whole-word
match, never a bullet that also says the new one, never a page a person wrote or edited) moves whole into History with the old
claim's dates, so the page shows only the current value and the old one stays dated. Value claims only: Key Facts is prose, and a
looser match demoted true sentences in a measured copy (a `part-of` name), so a replaced fact of any other kind stays.

**A person holds more than one place at once (2026-10-14).** `works-at` is multi-valued: as a single-valued key, Stage 3
closed the open place whenever another was mentioned, and one measured owner page held 26 `works-at` claims, 25 closed,
flipping between six places 1–60 days apart while two were true at once. The reconciler's oracle
(`predicates.build_cardinality_fn`) applies `cardinality`'s rule too — the committed seed's `multi_valued` wins over a
bank's stale `single_valued` (an uncertain cardinality never auto-closes), and the seed's singles are not imported, so a
bank with no map still coexists everything. The same rule reaches every predicate the seed moved: a bank seeded before
G98 still lists `uses`, `is-a`, `located-in` and `depends-on` single-valued, and in Stage 3 those coexist now too (as
the inbox already said); their values closed under the old rule are not repaired. `runs-on`, `takes-place-in` and `part-of` stay single-valued: no evidence
says they fail the same way. **A place ends only on evidence that it ended:** a stated end (`expected_end`,
`claim_expiry`), the person's own edit or answer, or an ending label (`endings` in the seed, `predicates.build_endings_fn`,
seed ∪ bank, compared slugged, a label two canonicals claim ends nothing). Stage 3 reads the label as said
(`predicate_raw`, else an agent's predicate; `claim_reconciler._place_ending`): `over` ("left", "previously worked at")
closes every open belief on that subject and object, dated when it was said and never before it opened — never the
person's own statement under an agent's word, never one last said after the ending — and keeps the ending as closed
history; with none open, a label that is a synonym ("previously worked at") is closed history and any other ("left")
keeps its own label. **An `over` label also ends its canonical's relatives (2026-10-23, benchmarks/newuser):** the
seed's `also_ends` under a canonical (for `uses`: `depends-on`, `backed-by`, `runs-on`, `hosted-on`, `deployed-on`,
`stores-data-in`, `stores-in`, `authenticates-with`, `integrates-with`; since 2026-11-23 also `written-in`,
`is-written-in`, `implemented-in`, `coded-in`, `programmed-in`, `developed-in`) and any object-qualified label of the canonical
or of one of those (`uses-for-auth-and-data`, `stores-data-in-<x>-postgres`; the longest listed prefix decides,
`EndingFn.ended_by`) close on the same subject and object under the same guards, each keeping its own predicate — so
"dropped Supabase" ends "uses for auth and data Supabase" and "depends on Supabase" too, where it used to end only a
plain `uses`. A predicate two canonicals list ends nothing; a relative said after the ending stays current (the newest
dated statement wins, ruling 26), and one said before it, read after, is closed history like the canonical. **An `over` ending also closes a value naming what ended (G148,
2026-11-23):** an open value on the same subject whose whole literal is the ended thing ("implementation language:
Python" beside "dropped Python") closes with it; a value naming anything else stays.
`past` ("worked at", "interned at") reinforces an open place and never closes it — only the canonical itself, never a
relative; with none open it is closed history, never a current place. **Order never decides:** a mention said on or before a departure already on
the page (a "left" claim, or an ending record's own words) is kept as closed history, whatever order the claims are
read in — and so, since 2026-10-29, is one said on or before the end of the same belief the page holds as having held
and ended (`valid_to` after `valid_from`, not withdrawn), however it was closed: an expiry, the person's edit, a newer
value. Before, only an ending's own words counted, so "enrolled at <school>" read after "graduated" reopened the
studies (`claim_reconciler._ended_span`; `past_roles_repair` asks the same, `ended_since`). Cost: the departure check
now runs for every placement, ~0.4 ms p50 / 1.6 ms p95 on the owner page's 7,490-claim slot. A re-read of a claim the page holds closed (same id, G104) only adds its sources — a page never holds one
id twice. No fold question is raised for an ending. Stage 1's prompt says "works at" means current.
**A filing label is never anyone's words (owner 2026-10-29).** A record's header lines that file it — `**Folder:**`
(a bookmark, a note), `**List:**` (a reminder), `**Calendar:**`, `**Database:**` (Notion), `**Tags:**` (an earlier Readwise episode) —
are `page` in every evidence reader (`evidence.LABEL_FIELDS`, `label_ranges`; `kind_for`, the search snippet), whatever
the episode's authorship: the person typed the folder name once, to file things, and a span in it is no claim of
theirs. Only the header Cicada's own writer put above the body counts; the same words typed in the body are the
person's. `promotion.exchanges` blanks the labels, so a label is no exchange, and Stage 1 marks a name a conversation
carries **only** in a label (`promotion.label_only`) — Stage 2 drops it as a mention, so a folder is never a
conversation for the 2+ rule (on the owner's bank copy: 4 pages existed only because folder names counted, one of them a
`project`, and 59 episode-page pairs counted a folder as a conversation).

**The person's own account a save came from (G291, owner 2026-12-22; `save_accounts`).** A save's episode carries
`save_accounts: {<site>: [<handle>, ...]}`, written only when a read of the list, an export's own account file or a sign-in
named the account; several when the post is on several. Absent is unknown, shown as nothing, never guessed. It is the one
place the name is in the bank (amends ROR-114's "machine state, never a bank"), since only the save can say it for good. A
chat export's conversations carry `account`, the email its account file names, as a mail or a note does.
**The folders a platform's own save is filed in, and a folder's one reason (G221, owner 2026-11-23; `save_folders`).** A
save can sit in several folders on its site (X bookmark folders, Instagram collections, Pinterest boards, TikTok
collections, YouTube playlists), and whichever door sees them reports them: `POST /sources/site-save`, a saved-list read
(`cicada_record_saved_list`, a row's `folders`), later a connector. They are `save_folders: {<origin>: [<name>, ...]}` on
the save's **episode** — keyed by the site's origin, not the episode's own, so a post a browser bookmark already saved is
filed in place — names as the site shows them, named secrets scrubbed, one line, 80 characters, 30 a save. Filing a save
into a folder or out of one is `save_folders.file_save`: one frontmatter edit on that one episode
(`episode_staging.amend_frontmatter`, the episode lock), never a second episode and never a question. The fixed label of a
platform's whole list stays `folder` (`Bookmarks`), because `history_index.LIST_FOLDERS` and `kind` key on it; a YouTube
playlist save's own `folder` counts as its folder too. An Apple Note's `folder_path` and a live Notion page's `notion_path`
/ `notion_database` (A.4, G245) are the same kind of label, in frontmatter and never in the body. A folder is a filing label under the rail above: no page, no claim,
no link, never a conversation for the 2+ rule. **Its name is nobody's words, whoever chose it** (owner 2026-12-21: an agent he
asked named his): Stage 1 reads a save with the label's value blanked (`evidence.mask_labels`, offsets kept), so no fact, liking
or reason is drawn from one, and a question's page is not "named" by it (`inbox_ask_gate.named_in`); it is shown, searched and
filtered by. **A folder's reason** is the person's own words about the folder — one,
the shape of a save's answer (`reasons` keys from `saved_why.LABELS` and/or a few words, `at`, `edited_at`, `before`),
scrubbed (writer `folder-reason`) — in `sources/folder_reasons.json`
(`{"version": 1, "folders": {<origin>: {<name>: <reason>}}}`), committed alone as the person (`user/folder_reason`, the
file and the saves it touched). **Inheritance is read, never copied:** a save with no reason of its own reads its
folders' reasons (`save_folders.inherited`), and every reader says so — `saved_why.reason_of` returns a `Reason` whose
`inherited_from` names the folders and whose text begins `From its folder "<name>":` (the reading queue, link
enrichment), the explore plan's `because` says `from: folder`, a Sources channel row's `why` carries `fromFolders`, and
`GET /sources` serves `saveFolders` and `folderWhy` (always `inherited: true`) while `savedWhy` stays the save's own. A
save's own answer always wins, on any of its episodes. **What a reason does to a save (ruling 80: saving is already a reason, so Sleep reads every save).** A folder's reason is the
person's reason for everything filed there: a save waiting for tonight carries it when it is read, and one in the older pile
or holding nothing to read is queued for the next run ahead of the pile. The stamp is `readable_by_folder` (`{at, folders}`,
in `PERSON_KEYS`, written by `save_folders` only). That is model work now instead of at the pile's pace, so it is counted first and never
silent: `POST|PUT /sources/save-folder-reason` answers `counts.makesReadable`, `dryRun` writes nothing, and more than 100
saves write nothing until `confirm` (`needsConfirm`). A save a model already read is never requeued; a save filed later
into a folder that has a reason is stamped by the step that files it; a clear (`DELETE`) or a removal from the folder takes
the stamp away; since ruling 80 a save that was waiting stays waiting (it is read tonight like any save, as its author's words) and a pile
save or one with nothing to read is queued by the reason (`save_folders.reconcile_fm`). Tests:
`api/tests/test_save_folders.py`.

**When a save was saved (G245, owner 2026-12-21: "looks like newest saved is just a bunch of hella old saved instagram
posts"; `api/services/save_dates.py`).** The moment a list was read never stands in for when something on it was saved, for
any list read in bulk (a site's saved list, a browser's bookmarks, a file). Every reader that orders or dates saves asks
the one module: the source's own date is the day; a save made singly outside a list was saved when Cicada took it in; what
a later read finds on top of a list already held whole is ordered by that read, with no day claimed; everything else was
there before the first read, so it has **no day** and its place in the list orders it, bounded by dates that are real (a
post is saved no earlier than it was published, and no earlier than what sits below it). A save with no date anywhere goes
last, in its list's order, oldest first or newest first. **`sources/list_order.json`** (`{"version": 1, "lists": {<list
key>: {"caught_up_at", "ids"}}}`: episode ids, newest saved first, never a title or a link) has one writer,
`save_dates.note_order`, called by `cicada_record_saved_list` inside its own commit, only for a pass that began at the top
of the list's own page. **The day a post was published** (`posted`) is what the page showed, else the moment inside the
post's own id (X, Instagram, TikTok, LinkedIn: no request; Reddit's and Pinterest's ids hold none). A new save read off a
list with no date writes no `**Saved:**` line. Sleep's pile and its order of saves follow the same rule. Tests:
`api/tests/test_save_dates_g245.py`.

**Past roles (2026-10-27, G121):** a person's whole current state has a past tense, not only a job — the seed's
endings cover `works-on` (endings only — "previously worked on", "no longer works on"…; never "worked on" as a past
tense: "I worked on alpha-project today" reports ongoing work), `lives-in` ("lived in", "lived at"; over: "moved out
of", "previously lived in"…), `studies-at` ("studied at"; over: "graduated from", "dropped out of"…) and `reports-to`
("reported to"; over: "previously reported to"…), with the past and ending spellings as synonyms, so a public figure's
earlier employer said in passing is closed history, never a current place dated the day it was said. `lives-in`, `studies-at` and `reports-to` are canonicals but in neither cardinality list: Stage 3 coexists
them, the inbox still asks. Stage 1's prompt says the same of homes, schools and managers, and that a job someone had
before — what the model knows of a public figure included — is never written in the present tense.
**A start is the belief it starts (2026-10-27):** the seed's `starts` (`predicates.build_onsets_fn`, seed ∪ bank,
slugged, a label two canonicals list starts nothing) names the labels that say a belief began — `works-at`: "started
working at", "began working at", "was hired by", "now works at"…; `lives-in`: "moved to", "relocated to"…;
`studies-at`: "enrolled at" (never "enrolled in": measured, it named courses) — each with the entity types the
subject's and the object's pages must be (a person and a company; a person and a location). **Never a bare "joined",
"joins" or "started at", nor "moved into"** (review 2026-10-27): the closed types file a club, a team, a university, a
lab and an agency all as `company` and an office as `location`, so "joined Chess Club" would have read "Works at: Chess
Club". Stage 1's prompt writes a job that began as "works at" with its `starts` day instead, and says joining a club,
a team, a course or a university is never "works at". Stage 3 writes a listed start under the canonical
(`claim_reconciler._onset_canonical`, audit `started`, no fold question); "<company> was hired by …", or a start to a
page that is not there, keeps its own label. **A start
never closes another current belief** — a person who joins a lab may keep a job (2026-10-14); whether the newer of two
current places should close the older is an open question for the owner, not a rule. A Stage 1 relationship may carry
`starts`, the absolute day it began ("as of yesterday, joined" said on 2026-05-20 is 2026-05-19), resolved by the model
and dropped unless a real ISO date, never on an ending or a past tense; it is the claim's `valid_from`.
**A switch is said about what switched (2026-10-23, owner):** an ending closes only claims on its own subject — "<person>
dropped <tool>" never closes a project's use of it. Stage 1's prompt writes a project's switch on the project
("<project> dropped <tool>", "<project> uses <new>"), in the active voice and never as "replaces" / "replaced by"; the
seed's `uses` endings also read `replaced`, `replaces` and `switched from`, which close only that subject's open use
(newuser replays of the drop conversation, haiku: 18/20 on the project before, 20/20 after); `moved from`,
`moved away from` and `migrated from` too, and the prompt names "moved from A to B" and "replaced A with B" — a
"replaced with <b>" label is no ending, so what replaced the old thing stays current (live test, 2026-10-23).
**One value, several wordings (2026-10-23, live test):** a stated value's attribute matches another by its words
(`claims.same_value_attribute`), and a one-word attribute only itself, so "latest release: 0.3.1" stayed open beside
"released version: 0.6.0". The seed's `value_attributes` declares spellings that are one attribute (`release`: release,
latest release, released version, release version, latest/current version, version;
`predicates.value_attribute_group`); under one name the newer value closes the older on the usual value rules (the
newest dated evidence wins, an older value read late is history, the person's own words never closed by an agent's).
Nothing outside the list is joined **by words**.
**A value said again in other words, or another language (2026-11-23; `value_alignment`):** words cannot join "price per
postcard: 4 euros" to "prix des cartes: 5 euros" (nothing in common) and a list fits one case, so between Stage 1 and
Stage 3 (`claim_pipeline`, after `route_values_to_their_thing`) Sleep's small judge reads the page. For each page that
gains an attribute no open value on it is worded like, and that has another value it could be (same context and
observer, no conversation in common — two values one conversation stated together are two things, in code, not by the
judge's word), **one call** lists that page's values — the claim's own sentence and date, the new ones marked, the new
attributes first, at most 40 lines — and asks, for each new line, which other line states the same attribute.
**Each line carries the person's own words (2026-11-23):** the attribute's wording alone ("core language" beside
"implementation language") left about one true join in six refused, and a refusal was never revisited, because the
sentence says nothing of what the person did; their line does ("I rewrote it in Go and dropped the old version", "j'ai
monté le prix à 5 euros"). Under each line the prompt, and the check, show the located span of its latest claim read back
from the conversation (`value_alignment.Words`, through `source_spans.Source`): only a span of the person's own turn
(`user`) that locates now — offsets inside the text, hash unchanged, no gap line, nothing `sensitive_text` is sure of —
cut to 240 characters; an inference, an assistant's or another speaker's words, a stale span or one with no offsets is
absent, never searched for, never fuzzy, and the line is then what it was (a call with no line carrying words gets exactly the
prompts it got before: the note about the words is added only when some line has them). One read per conversation per batch, never
more than the 40 listed lines. The words are shown to help read what a value is of, and the prompts say they never make
two lines one attribute (two things raised the same way — the rent and the deposit — stay two; the check still decides).
Nothing added per batch: same one call per page, same one check per proposal, same bounds, same door
(`providers.resolve_llm_fn`, where the sensitive hold lives). A re-ask of every pair of unlike values on every
page was weighed and not built (nearly all of them are truly different, so it would multiply calls); the second reading
below asks only about the lines this call itself just refused. **Each
join it proposes is then checked once more, alone** ("is the later a correction of the earlier, or can both be true?"):
a join needs both answers, since a study's start date was once joined to its readout date on one wrong answer and the
newer value closed the older. A new value in a confirmed group takes the predicate of the group's existing line (the
latest said; else the earliest of the batch), and Stage 3 closes the older by the newer as for any same-attribute value:
`valid_to`, `superseded_by`, nothing deleted, the owner's-words rail unchanged. Only a new claim is ever renamed; an
answer naming no real line, a line not marked new, or a check that is not a plain yes changes nothing. Bounds: no call for
a page with no new attribute or nothing to join it to, one per page per batch plus one per proposed join, 24 pages and 40
checks a batch, inside Sleep's spend line (`value_match`, `sleep_spend.LINE_STAGES`); a failed call costs the rest of the
batch its joins and nothing else (`value_aligned` in the audit; the capture path calls no model). A relationship and a
value that say one fact (`lives-in` Grenoble beside `value-of-city-of-residence`: Grenoble) are not joined here: that
needs a value to be recognised as a restatement of a relationship's object, a different write than a rename.
**A refused value is read once more (2026-11-24; `value_alignment.align(reread=)`, `refused`, `REREAD`).** A pair the
join refuses is never seen again: only a NEW attribute is asked about, and once the newer value is on the page the next
restatement is worded like it, so the older one is never judged against anything again (both stayed current: two prices,
two budgets, two languages). On 43 invented true pairs replayed 9 times the first reading and its check missed 23 of 387
(5.9%), 19 of them at the **check**, which sampled "different" on pairs the first reading had proposed (budget / spending
limit 4 of 9, job title / role 4 of 9); the first reading itself missed 4. So after the first reading and its check, a
page that still holds a NEW line no join took gets **one more call** (`REREAD`, the cycle's main model: `judge_for(main=
True)`; "a first reading found no other line, look again", the same lines, the same person's words, the same rails),
and each join it proposes is checked **by the same reader**, alone; a join needs its yes to both. The newer value is then
no longer new, so no later batch asks about the pair again: a pair is read twice at most, ever, and nothing is stored to
know it. A value joined by it carries `"reading": "second"` in the audit. Bounds per batch: `MAX_REREADS` 24 pages and
`MAX_REREAD_CHECKS` 24 checks, never a call for a page the first reading left nothing on, none inside the write window,
the same spend line (`value_match`), a failed call costs the second reading and nothing else; no second reader (no
engine) is exactly the first reading. **Measured** (`benchmarks/consolidation/value_join_battery.py`, 119 invented pairs
+ 4 pages, the small judge first, the person's own words behind each value): true joins 364 of 387 before; with the main
model as second reader 375 of 387; with the small judge as second reader 209 of 215; false joins 0 of 576 (main), 0 of
320 (small), and 0 of 608 more on 12 added look-alikes (home and office speed, daughter's and son's age, outbound and
return flight, current and original mortgage, a ticket with and without fees; main) and 0 of 608 (small). Every miss left
but one is the same pair, "preferred editor" beside "daily editor", which both readers refuse for a stated reason (a
preference and what is in use are two things, so it stays two). The small judge as second reader rejoined as many as the
main model (consistent with most first-check refusals being sampling noise, which a second sample passes), so the main model is not shown
better at joining; it is chosen because its errors are independent of the first reading's, which is what a wrong join
needs to be rare (the owner, 2026-11-24: "performance over price"). **On the real pipeline** (`consolidation` benchmark, 3 runs, 2026-11-24): updates correct 12 / 13 / 13 of 13 (the
2026-11-23 baseline 12 / 13 / 12), the second reading ran on 1 to 4 pages a batch, joined 2 values in 3 runs (the log
names the page, not the claim; the only chains closed there that the first reading plausibly missed are a planned study
replaced by a later one, the older closed on the day the newer was said), cost $0.71 a run against $0.68
and 177 model calls against 168. A small story (four plain values said again in other words, `value_join_battery`'s
cousin) went through real Sleeps: a blog's old host stayed current beside the new one before, and was closed after.
A pair that was doubled before this stays doubled:
nothing sweeps the bank for them (a heal would be a one-time step the person runs, like `fact_fold_heal`).
**A value that names what a conversation dropped (2026-11-23; `value_ended`):** the join above compares two values, and
"core language: TypeScript" beside "implementation language: Python with Pillow" reads, fairly, as a part against a whole
(40 replays of that pair: 24 refused, every reason "scope"; the benchmark's U3, 4 of 12 runs). What settles it is on the
page, not in either value: the conversation also said it *dropped Python*, so Stage 3 had already closed the link to
Python — and, since #779, a value whose WHOLE literal is "Python". For each ending an incoming claim brings (an `over`
label on a node), the open older values on that page whose literal NAMES the dropped thing (its page id's words, whole and
in order, among the literal's own; no attribute words, any language; never one the person wrote against an agent's
ending, never one said in the ending's own conversation) are asked of Sleep's small judge **once each**, with the value's
sentence and the ending's, and the person's own located words behind both (`value_alignment.Words`): does the ending
make the value out of date, or can it still be true (a part, another purpose, a passing mention, it says more than what
was dropped; "when unsure, it can still be true")? Only a plain yes is handed to Stage 3 (`reconcile_stage3(ended_values=)`),
which closes the value exactly as it closes the link (`_place_ending`: `valid_to`, `superseded_by`, the owner's-words
rail, an ending older than the value closing nothing). **Never re-asked:** a candidate exists only while the ending is
incoming, so a refused value is asked again only when a conversation drops the thing again. Bounds: no call without a
candidate, one per (ending, value), 24 a batch, inside `value_match`'s spend line. `benchmarks/consolidation/
value_ended_battery.py` replays the real call on ten invented cases (four that must close, six that must stay: the API
moved off Python while the scripts stay, a reason that mentions it, another purpose, another prototype, two languages at
once, a passing mention). It does not touch V4 (a budget raised, "budget excluding flights" beside "budget"): that is a
value-against-value scope doubt with no ending on the page, and stays the join step's.

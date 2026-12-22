<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: page quality and fact context

### Page quality (2026-10-09)
The owner, on a clean run: "the markdowns of each page are too short and some saved facts are useless." A page should
read like a short wiki article about the thing as it figures in the person's life — what it is, what it is to them,
where it stands, the facts worth remembering once each. What changed, besides promotion and summaries above:
- **Stage 1's prompt** asks for that article: the person's relation first; facts about the thing, never about the
  conversation ("the assistant suggested …", "was mentioned in a conversation", "the user asked about …"), nor a question or
  request in any wording (G290: the conversation holds it; `fact_policy.only_a_question` drops a line that says only that one was asked); no
  implementation trivia of one debugging session (an artifact name, an action version, an error message) unless the
  person said it matters; one fact once, as many as the conversation establishes (the "usually 0-5" was lifted
  2026-10-17, below); a detail of the assistant's answer is not an entity unless the
  person engaged with it. An assistant-said fact stays legitimate evidence (kind `assistant`); the bar is triviality,
  not source. A prompt change is not measurable offline; the deterministic parts below are.
- **Narration is dropped at Stage 1** (`fact_policy.about_the_conversation`): a fact whose subject is the thing itself
  (its name, an alias or a pronoun) and whose only other words say it came up in a conversation, counted in a debug
  line — the page's sources already say so. Any other subject ("Moving to Berlin … was discussed in a conversation")
  is a fact with content and is kept.
- **Only repeats fold** (`fact_policy.restates`; owner ruling 2026-10-09 after two review rounds): an incoming fact
  (or a sentence of a summary that lost the fold) is dropped only when it is EQUAL to an item already on the page, or
  to an earlier incoming one, after trivial normalization — case, accents, whitespace, wikilink brackets, trailing
  punctuation. Never containment, never stopword or preposition removal: "works at Acme" inside "works at Acme's
  competitor", "uses Postgres" inside "uses Postgres or SQLite", "launched" against "will launch" are all kept.
  Paraphrases and more specific restatements fold only through the judged, code-checked step (`fact_fold`, *Facts keep
  their context* below) — never a word rule; with no engine they stay, a duplicate being cheaper than a lost fact. Used by Stage 2's same-name fold, every section
  merge, the re-read gate and the pending store. An existing bullet is never removed or reworded.
- **Offline eval:** `python -m benchmarks.system.page_quality --scratch <new-dir>` runs the production Stage 1
  post-processing, Stage 2, Stage 3 and the page writer over synthetic conversations with recorded Stage-1 answers
  (`benchmarks/system/fixtures/page_quality.json`), with synthesis off and on, and reports pages, one-conversation
  pages, words, facts, near-duplicates, narration, fallback Summaries, background bullets, every extracted fact that
  reaches no page or pending line, and calls and prompt characters by stage per batch.
- **Existing pages:** `python -m api.scripts.repair_page_quality --bank <bank>` (dry run: counts only, never a name)
  counts one-conversation pages, which old proxy let each through (`old_rung_*`, read back from what the page kept)
  and whether the measured bar would have written them, glued/over-budget/fallback
  Summaries, background bullets, narration, restated and assistant-phrased facts. `--apply` (the person's call) repairs
  only what a Sleep update would now write, on machine pages, losslessly — background bullets and displaced Summary
  sentences become Key Facts when they add something, the fallback's clause and narration facts go — in one `cicada`
  commit (`trigger: maintenance/page-quality`), refused while Sleep runs, dirty pages and pages with free prose in a
  list section skipped (`skipped_free_prose`). Near-duplicate facts
  already on a page and one-conversation pages are counted, never changed.

### Facts keep their context (2026-10-27)

A Key Fact is read alone — by recall, by `cicada_ask`, on an owner page of ~2,000 Key Facts — so it must say what it
is about, who did it, and never say one thing twice. Four mechanisms, each engine-free except the prompt:

- **A displaced orientation splits into facts that stand alone (`fact_policy.standalone`).** Before, every writer that
  turned an orientation which lost the Summary into Key Facts (`entity_body.retain_orientation`,
  `merge_sections_fallback`, `entity_orientation.compose`, `pending_store._carry`, `entity_resolver`'s same-name fold)
  split it at every sentence, so "<owner> … is applying to [[X]]. As of <day> he had the application form filled in …"
  became two bullets and the second named no event (owner bank: 322 owner bullets name nothing beyond the owner; 58 of
  them sit, unrecorded, right after a sentence naming a thing — the split's signature). Now a sentence that **leans**
  (`fact_policy.leans`) stays joined to the one before it when that one names something other than the page: it names
  nothing beyond the page (no wikilink, no capitalised word but the first, a month, a weekday or "I"), or it opens with
  a pronoun or demonstrative after a sentence not about the page (one that does not open with the page's name or a
  pronoun). A leading date phrase ("As of 2026-10-21", "In March 2026,") is read past. Lossless: words are only kept
  together. `entity_body.lead` keeps a leaning sentence with the one it leans on when that one leaves the Summary.
  `fact_policy.sentences` (the Summary's own sentence list, dedup) is unchanged.
- **One fact said twice folds when written (`fact_policy.extends`, `fold_extensions`; ruling 23's trigger).** A fact
  folds into another only when every word of it is there, in order, at the start of the other (after an optional
  leading date phrase), and the other goes on past a clause boundary (`, ; : . ! ?` and a space, a dash, a bracket, or
  with / which / who / whose / where / including / via / through) — "Rolling admissions" into "Rolling admissions with
  no deadline, …". Never inside a word or a number ("Acme" / "Acme's competitor", "200" / "200,000"), never past "or",
  "but", "than", "until" or "to", never a dated fact into an undated one. The longer takes the shorter's place, so no
  word, date or number is lost, and the folded fact's G118 rows move onto it (`section_provenance.refresh` and
  `merge_selected`). `fact_policy.union` and `entity_body._merge_facts` apply it — existing bullets included on a
  machine page, never on a page a person edited (`extend_existing=False`). Measured on the owner bank: 109 facts on 79
  pages fold, every one of 25 sampled loss-free. Paraphrase is not touched: ~2,700 facts on 477 pages pair up at
  content-word Jaccard ≥ 0.6, and 2,741 Key Facts on 772 pages re-introduce their page ("X is a …", a displaced
  orientation) — since 2026-11-23 the judged fold below takes the paraphrases (ruling 23's amendment).
- **A link in new text is written under the page's own name (`link_names`, G148, owner report 2026-11-23).** Stage 1
  reads each conversation alone, so it wrote `[[Girlfriend]]`, `[[<nickname>]]` and `[[<owner>'s girlfriend]]` for one
  person; Stage 2 resolved all three to her page, but the text kept the spelling — one page read as three people, equal
  facts stopped being equal, a link naming an alias drew no `mentions` edge (`wikilink_resolver` indexes names and ids)
  and the article writer narrated each spelling as a separate person. At the top of Stage 3 (`conflict_resolver
  .resolve_and_prune`, before any call reads the text) each `[[link]]` in a create's or update's Summary, Key Facts,
  History lines and Open Questions whose target is another spelling of ONE page is **rewritten to the page's name**
  (not piped: every reader unwraps a piped link to its display text, so a piped form keeps the spellings the equality
  check and the writer read; a link the writer piped on purpose keeps its display text, only the target moves). The
  source rows (`section_provenance.INPUTS`) carrying the same text move with it, so no row is lost; the person's words
  are the conversation's and the evidence spans point there. Only a resolution that is certain: exactly one non-dropped
  page answers to the spelling (name, alias, id) and the page's own name resolves back to that page alone (G227: a
  shared title is neither's), **and the spelling is scoped to that page** (`link_names.Scope`): a page holds generic
  aliases ("girlfriend", "partner", "she") that mean someone else in another conversation, and Stage 2 may have
  declined to resolve the very word (`role_people`: a relation-only person is merged only on the person's answer or
  evidence on the record), so a bank-wide match alone never rewrites. It does when (a) Stage 2 resolved that spelling
  to the page in this same batch (an extraction on the page's create/update was named so or listed it as an alias —
  a merged input's name is kept off the page in the transient `_said_as` key of `entity_resolver._merge_entity_payload`,
  never written), (b) the spelling is the page's own name or id in another case or spacing (never an alias), or
  (c) the page being written already relates to the target (its `related`, a link in its body under the target's own
  name — `## Related` included — or a claim naming it). Otherwise the link stays exactly as written. An unknown or
  ambiguous spelling stays as written, nothing is guessed from similarity, no page is renamed or merged. A plain mention with no brackets ("<owner>'s partner's favourite artist") is **not**
  touched and Stage 1 is not told the bank's names: that would send it names per prompt for a model's guess to use,
  and `role_people` already titles a relation-only person. Text already on a page is never rewritten (a bullet's
  rows are keyed by its words), so old bullets keep their spelling and heal only as the fold below takes them. The
  article writer (`entity_article`) is offered one name a page in LINKABLE and, when its inputs spell a page more
  than one way (the record on a page written before this), a `SAME_PAGE` list — only for spellings read inside the
  page's own neighbourhood (its own name or id in another form, a page it already relates to; never a bank-wide alias) — "`as` is another name of `is`" — with a
  rule to write it once under the one name and never as different people.
- **A fact a page already says in full is not added again (`fact_fold`, G148, owner report 2026-11-23; amends ruling 23).**
  The page-merge call was cut to the Summary and the new History lines (2026-10-24), so nothing folded a fact said again
  in other words: one artist's page held 16 bullets stating about 3 facts, and 3,073 Key Facts on 708 pages of the owner
  bank (53,680 on 4,302 pages) restate an earlier bullet (content-word Jaccard ≥ 0.6, a rough detector). A word rule that
  guesses is out (ruling 23: rule folds lost information); a judgement guarded by code is in, built as `value_alignment`
  is (#783). In Stage 3 (`conflict_resolver._fold_facts`, after the link rewrite and before any article or summary call,
  so a page that gains nothing new falls to the "re-read" gate) a page whose update brings a fact **no bullet equals or
  extends** gets ONE call to Sleep's small judge: the new facts and the existing bullets most like them (shared words,
  names, numbers — a bound on the prompt, never a decision; a fact that shares none, another language, is shown beside
  the newest bullets), asked per line which other line already says it **in full**, with the other names of every page
  linked in the lines listed ("Alice Example is also called Girlfriend"). Then **the guard (`fact_fold.covers`) no answer
  can talk past**: the dropped fact's numbers and dates, months and weekdays (six languages), negation and tense words,
  and every name it carries (a capitalised word, a link's target) must be in the line that holds it — the page's own
  names, the owner's and the other names of a linked page excepted; a proposal the guard refuses is never put to the
  second reader. **Who a line means is read in the page's own neighbourhood** (`fact_fold.People`, review 2026-11-23):
  a name — linked or plain, and the form "<owner>'s <alias>" — that is the name or an alias of exactly ONE page this
  page relates to (`link_names.Names.relations`, plus any page its own lines link under that page's own name; the
  owner's page and the written page itself left out) is read as that page, in the guard (both lines are compared with
  each such mention written as the page's name, and a neighbour the dropped line means must be one the holder means too)
  and in what the judge and the checker are told ("Mira Lund is also called: girlfriend, partner, Pip, Alex's
  girlfriend ...; on this page each one means that same person"). It is never bank-wide: "girlfriend" is read among the
  handful of pages this page relates to, two of them sharing an alias make it no one's (no equivalence), a page that
  relates to no one gets none, and a line that means another related page, or any number, date or negation the holder
  lacks, is still refused whatever the judge says. **A fold never loses a link**: when the dropped line links a page the
  holder does not (the link draws the graph edge and the page chip), `orient` turns the pair round if the linked line
  can hold the other (droppable, the guard passing that way, the second reader asked about THAT direction) and
  otherwise drops the pair — no fold. Links are compared by the page they name (a neighbour's id, whatever name the link uses), else by spelling. **The check**: one more call per page lists, per pair, everything the dropped fact says that the other
  does not; a fold needs the list empty and `same` true, and the guard again. What a fold does: the incoming fact is not
  added; an existing bullet a new one says in full is replaced by it (a machine page only — `extend_existing`, never a
  page a person edited, never a pinned correction); the dropped fact's G118 rows move onto the holder
  (`section_provenance.FOLDS`, in `merge_selected` and `refresh`), so the page still shows every conversation that said
  it. A pair that says the same both ways keeps the older bullet; a chain (a held by b, b held by c) is followed to the
  bullet that is kept and the guard and the link rule run on that pair too, so one line ends up holding every
  conversation's rows. Across writes it works the same way: a bullet an earlier write folded into another has moved its
  rows onto the holder, and when a later write folds that holder into a fuller one (an existing bullet replaced) those
  rows move on with it (`merge_selected`/`refresh` read `FOLDS` against the page as it stands). **Cost**: nothing for a page that gains no such fact; otherwise one ask and at most one
  check, at most `MAX_ASKS` (24) pages a batch (the pages gaining most first), `MAX_NEW` 12 new facts and `MAX_LINES` 40
  lines each, at most 24 pairs checked — so at most 48 small-tier calls a batch, and typically one pair of calls per page
  that was updated with a new fact. Small tier on the engine the cycle resolved (`judge_for`, the same bill as Stage 2's
  judge, never a metered key the person did not choose); refused past a metered key's spending line
  (`sleep_spend.LINE_STAGES`); never on the capture path. A cap, a cancel or any failed or unreadable call keeps what
  the writer did before. **Known limits, stated**: the guard's negation and tense words are English and Spanish, and a
  pair that differs only in a relation or a verb with no number, name or date ("favourite artist" / "favourite album",
  "has a sister" / "has a brother") is the model's to tell apart alone — measured below; a fact in another language folds
  only when its names are spelled as the holder's (Europa / Europe does not: a miss, never a loss). **Not covered:**
  History lines (dated, one event each: a repeat there is rarer and an event on another day is another event) and Open
  Questions (a question is closed by an answer, not a repeat); the same module could take them. **Dry run**:
  `api/scripts/fact_fold_dry_run.py` (read-only; per-item rows; `--judge` runs Sleep's judge on a bank copy, `--pairs`
  the invented pair set). **Measured** (`benchmarks/system/fact_fold_eval.py`, invented person, 7 conversations, haiku on
  the plan): 13 Key Facts / 7 favourite-artist bullets / 1 near-duplicate pair before, with links rewritten 13 / 7 / 3
  (the pairs are what the rewrite makes alike), with the fold 9 / 3 / 0, 12 judge calls for 6 updates, every date and
  name kept, all 7 conversations still shown as sources of the favourite-artist facts. **The reported page** (`--scenario
  page`: an artist page that relates to the owner's partner, sixteen conversations each bringing one line, the partner
  named every way — a link under her name, under an alias, an unresolved `[[<owner>'s girlfriend]]`, a nickname,
  "<owner>'s girlfriend's", "<owner>'s partner's"; invented names): 16 Key Facts before (15 stating the favourite-artist
  fact, 18 near-duplicate pairs); with the fold 5 (4 favourite-artist bullets, 0 near-duplicate pairs) when links are
  written under the page's name (#791) and 6 when they are left as written (the page as it was), the favourite-artist
  fact, both vinyl options, the planned gift and "he is a musician" kept, all 16 conversations still shown as sources of
  a kept line, 26-29 small-tier calls for 15 writes. Before the neighbourhood the same page went 16 to 13: every refused
  pair differed only in the name it used for her. A small judge varies run to run (three runs: 5, 8 and 6 Key Facts for the
  as-written page, 5, 6 and 5 for the rewritten one; the last run is the one with the prompt line below), so the count
  is a measurement, not a bound.
  The 18 invented pairs (`tests/fixtures/fact_fold_pairs.json`: reworded, shorter, another language, an alias; an added
  date or month, another month or number, a negation, another person, an added name, a plan for a done thing, artist for
  album, sister for brother; and, in a page's neighbourhood, a nickname, the owner's possessive and another related page)
  with haiku, 2 runs: 0 false folds of 12 a person would keep, 0 missed of 6 that should fold; the code guard alone,
  answered "yes" to everything, folds none of the 9 that a number, date, name, negation or another person tells apart.
  The ask also tells the judge to answer every NEW line first (older lines may only name a new one that says them in full):
  without it a small judge often answered about an older line and skipped the new one.
- **Two tightenings read off real pages (2026-11-24).** The second reader's prompt named no thing, so it listed the page's
  own name as missing when one line said it and the other left it out; it is now told what the page is about and that the
  two read the same. And the code guard gained a floor (`MIN_SHARED` 0.6, lines of `MIN_WORDS` 4+ own words): the keeper
  must use most of the dropped line's own words. Reading 36 folds proposed on a copy of real pages found one that lost a
  fact (a line saying all of a set was of one kind, folded into a count of that kind; shared 0.38) and one that lost a
  qualifier (0.50); every sound fold shared 0.67 or more. The invented pairs never showed it. A translated repeat is
  therefore kept by the guard: a miss, never a loss.
- **Pages written before the fold are healed once, by the person (`fact_fold_heal`, `api/scripts/fact_fold_heal.py`, G148;
  owner 2026-11-23: one-time, per-page result read before anything is written).** The live fold acts only when a write brings
  a fact, and one big ask under-proposes: the reported page replayed as ONE write of twelve new lines had the judge propose 7
  pairs, the second reader turn down 4, 16 → 13. So the heal **replays the page**: its Key Facts arrive oldest first,
  `CHUNK` (3) new lines an ask against the bullets that survived so far — the shape the incremental path asks in — through
  the live module's own ask, guard (`covers`), second reader and link rule (`orient`); a second sweep (`PASSES` 2) asks again
  about what the first left, only when the first folded something. A bullet that resembles no survivor (`MIN_OVERLAP` 3: a
  shared name or number, or three words, names read as the page's neighbours' — `fact_fold.People`) costs no call, so a
  page with none costs none; a translated line sharing no name or number is left (a miss, never a loss; the live path
  finds it only by showing the judge the newest bullets). Equal and word-for-word-extending bullets fold by the rule every
  write applies (`rule-equal`, `rule-extends`), never by a paraphrase rule. A page over `MAX_BULLETS` (300) Key Facts is
  left alone and counted (the resemblance test is quadratic; a page of thousands is a separate decision). **Two steps.** `plan` writes nothing to the
  bank: before the first model call it prints counts only — pages by why they are left alone, pages a rule alone folds,
  pages it would ask about, **the most calls that could be** — then (`--judge`, the Claude plan, `--model haiku`) appends one
  row a page to `<out>/pages.jsonl` and writes `review.txt`, most-repeated pages first, `--limit` pages, `--max-calls` a run,
  `--max-calls-page` (40) a page, resumable (a page already in the file is not asked again; a stop for a plan limit is
  exit 5). `--out` must be outside the repo and the bank: a row carries the line kept, the line dropped, the path
  (`rule-equal` / `rule-extends` / `judged` with the guard path, "turned round", "second reader agreed"), the conversations
  whose rows move, what the judge named and a later stage refused, and the page's bullets before and after; stdout never
  carries a word of the bank. The person strikes a fold or a page (delete it, `"strike": true`, `--skip-fold <page>#<n>`,
  `--skip-page`). `apply` makes **no model call** and writes exactly the folds the file holds, after `--check` (the same
  counts, nothing written): a page whose Key Facts changed since the plan (hash) is skipped and counted, never re-judged,
  as is a page a person edited or one dirty in git, and a fold the guard would no longer pass. **Loss-free by
  construction**: a bullet is kept as a holder only when G118's rows prove Sleep wrote it (as a holder a line with no rows
  could not receive the sources). **A line with no rows may be dropped into a sourced line that says it in full, and
  never holds one (owner 2026-11-24, amending 2026-11-23's "never dropped"):** the judge's pair is turned round when the
  sourced line can hold the other by the same guard, left alone when it cannot; the plan marks such a fold `unsourced`
  and apply refuses any fold whose kept line has no rows. The sample that asked for it: on the reported page 5 of the 9
  lines left after the first heal were such lines; a pinned correction is never dropped; a person's page
  is left alone; every fold passes the live guard and link rule again on the page's whole neighbourhood, and a line already
  holding others moves them on only when the new holder covers every one; the dropped bullets' source rows move to the
  kept line (`section_provenance.refresh`); only those bullets' lines leave the Key Facts section — the claims fence,
  History, Open Questions, the article and every frontmatter field but the provenance rows are as they were (a page write
  through the parser normalises trailing whitespace, as every write does). **Writing**: in process under write admission,
  `page_lock` and the git lock, like `repair_page_quality` (ruling 21a: it asks the backend whether Sleep is idle and refuses
  when it cannot say — exit 3 —, a demo bank is refused — exit 4); one `cicada` commit of only its paths, no `Cicada-Engine`
  (nothing ran an engine at apply), undone by a plain `git revert`. **Measured** (`benchmarks/system/fact_fold_eval.py
  --variants heal`, invented names, haiku on the plan): the reported page rebuilt as it is written today (16 Key Facts):
  16 → 5, 6, 6, 6, 7, 7 in six runs of the shipped settings (13-16 calls a run; 5 with one new line an ask, 30 calls;
  15 with twelve at once, 3 calls), every date, number, name and link of every dropped line in its kept line (a
  reader sharing no code with the guard), all 16 conversations still sources of a kept line; a 64-bullet page (eight facts
  said three to five ways, the rest one-off): 64 → 53 and 49 (21 and 19 calls, at most 40 lines shown an ask, no marker lost) —
  its second reader refused pairs that differ only by the subject's own name (5 of 15 refusals; telling it so, in a trial
  run, gave 64 → 48 with 3 refused: a live-path prompt question, not changed here); the invented pairs as two-bullet pages:
  0 false folds of 12 pairs a person would keep (four runs), 4 or 5 of the 6 they would let go folded (the translated one
  is the limit above; the judge's variance misses one more in two runs). **The article** above Key Facts repeats the same facts in prose: the heal never touches it (a healed
  page keeps its stamp — Key Facts is outside the stamped halves). Sleep rewrites it from the healed record when the
  page next gets an update that brings a source or a fact (one article-writer call, in place of the synthesis call), or
  on demand with `rebuild_page_articles --rewrite --entity <id>` — one call a page at the engine the person chose; on the
  16-bullet page its prompt goes 4,951 → 3,780 characters after the heal.
- **A memory written before two 2026-11-24 fixes is swept once, by the person (`value_sweep`, `name_sweep`,
  `api/scripts/value_name_sweep.py`, G148; owner 2026-11-24, a tentative yes to both).** Two fixes work only from now on:
  a value pair the small judge refused is read once more by the main model when the NEWER value arrives (#840,
  `value_alignment.align(reread=)`; a pair refused earlier is never looked at again), and a person written
  `Name (qualifier)` is a mention of the bare name (#846; a line already held under the qualified title stays so). One tool,
  two passes (`--pass values|names|both`), the heal's two steps: **plan** writes nothing to the bank, **apply** makes no
  model call. Never run by Sleep, never by an agent on the person's memory. **Neither pass joins two people, and the names
  pass never calls a model.** Reviewed 2026-11-24 by an independent run with a judge rigged to always join; every case it
  found is a test (`api/tests/test_value_name_sweep.py`).
  - **Values** (`--judge`, the main model, at most `--max-calls` calls). For each page with two or more open values, every
    value that has an OLDER one of its slot, worded differently and saying a different thing, is shown as NEW to the main model
    through the live module's own second-reading prompt, proposals and check (`value_alignment.REREAD`, `proposals`,
    `confirmed`): a join needs both answers, as live. Before the check, code refuses what the live path's rails refuse and the
    row says which: a value's date less precise than a day (a month sorts before a day in it, so which is newer cannot be
    told); the newer not dated later; **the dates and the days the values were said disagree** (the day is the conversation's
    own, from its `ep_YYYY-MM-DD_NNN` id; a value dated 2025-06-01 but said on 2026-11-28 is never closed in favour of one
    dated and said 2026-11-01); one conversation stated both; a person's own edit; an open inbox question names one (read as
    the inbox reads it: `claim_id`, `claim_ids`, `covered_claims`, either side of a conflict, an option's claim; a deferred
    question is open); both say the same thing; the person's own words would be closed in favour of a machine claim
    (`inbox_tend.may_close`); the trust table would not let the newer close the older (`trust_decision`). **A page whose claims
    do not all parse (`parse_claims(strict=True)`, as every read-modify-write path) is left alone whole**, in the plan and again in
    apply. **A page whose call failed is not finished**: it is listed in `review.txt` as not read and the same command reads it
    again (a page over its own call limit is final). Apply gives the newer the older's predicate and CLOSES the older
    (`claim_reconciler._close`: `valid_to`, `superseded_by`) — kept, never deleted. It changes those two claims' lines **and
    may re-serialise the page's frontmatter** as every page writer does (a YAML comment, an unquoted date), so the commit
    can show more than the two lines; the claims' meaning and the prose are untouched. Two real values of one attribute
    stay two because only the judge's two yeses join them. **The review opens with what to strike**, in plain words: a later
    line that only restates the earlier one more vaguely (the earlier, more specific value would stop being current), and two
    values that are both true at once. Each value shows its `valid_from`, the day it was said and the conversation.
  - **Names** (no model, so `plan` writes every row without `--judge`). A held person line written `Name (qualifier)` is
    turned into the shape #846 writes today and **Sleep decides later** (`same_name_people`, `same_name_tend`, ruling 74a:
    located evidence, two reads, undoable): it becomes **a second person held in doubt** under the bare name — a free
    `<name>-2` key (`same_name_people.free_id`), the bare name its `title`, the written name kept as an alias, its held claims
    kept on its own key (`pending_store._repoint`) — with a doubt recorded against every page and every other held line that
    answers to the bare name **by name or alias**, the bare name's own key included, through the live writer
    (`entity_resolver._record_doubt_pairs`, which also flags the pair for Sleep's tail). **Only when nothing else in the bank
    answers to the bare name** is the line renamed to the bare name, as Stage 2 sends a lone qualified mention. Two qualified
    lines of one name become two second people, held against each other. It never renames a line onto a page's id, never
    merges two lines, never moves a page. Every exclusion Stage 2 applies before it reads a qualified name as a mention of the
    bare name is Stage 2's own function (`entity_resolver.same_name_skip`, extracted from `_plan_same_name_people` and called by
    both): a handle the record paired, a self-reference, the owner's first name (the sweep also folds accents, which Stage 2
    does not), a name that is not one bare word, a non-person, a correspondent. A line the person said is not a page, and one an
    open question names, are left as they are. A page whose id the bare name holds but that is not a person, and the owner's, a
    nickname's or a relation's page, leave the line alone. **A page titled with a qualifier is counted and listed, never
    changed** (moving a page is the page join's, which has its own undo). The review shows, for a line, its own words, what it
    will be titled, and each page or line it will be held against with that page's first summary sentence and status.
    Apply derives the plan again from the bank as it is now and writes a row only when it comes out the same — a hash over the
    line AND everything it is held against (a page's name, aliases, type, status and first sentence; a line's name, title,
    aliases and conversations): anything that changed since the plan is skipped and counted. It refuses (exit 3, nothing written)
    a bank where `pending_entities.jsonl` or `_same_name_doubts.yaml` has uncommitted changes, and a bank with no git.
    - **What the next Sleep does** (`test_the_next_sleep_keeps_the_lines_claims_on_its_own_id…`): the release
      (`claim_pipeline.run_claim_pipeline`, Stage 5.56) finds no page of the line's own key, so its claims stay held on it, and
      a page of the bare name — or one that answers to it by an alias — receives none of them. A following mention of the bare
      name meets the line as one of the people compared (`_same_name_identities`), and a judge that reads it as that person
      puts it on that line by key. Measured on copies of six scratch banks that held qualified lines: after apply and the
      release, every swept line kept its claims (0 released, all waiting), and a second plan found nothing.
    - **When `git revert` of the sweep's commit stops being a clean undo.** Straight after apply, one `git revert` restores the
      bank byte for byte (tested, and run on copies of scratch banks). Once a Sleep has committed a change to the same lines of
      `pending_entities.jsonl` (it released or added a held claim on the swept line, or folded a mention into it) the revert
      conflicts on that file (`test_a_revert_stops_being_clean…`; the reviewer reproduced it), and `git revert --abort` leaves the
      bank as it was. The person then has two ways: leave the line as it is (it is the shape Sleep itself writes, and the doubt
      is Sleep's to settle, undoably, with the person's word standing), or edit the line back by hand — set its `name` to the
      alias the sweep kept (the written name), clear its `title`, point its held claims' `subject` back at that name's key, and remove its pairs from
      `_same_name_doubts.yaml`. Nothing the
      sweep wrote loses a claim either way: they stay on the line's own key. Apply's own output says this too.
  - **Commands, in order.** `plan --bank <copy or bank> --out <dir outside both>` (counts only, and every name row; no model)
    → `plan ... --judge --max-calls N` (`--model sonnet` reads the values; writes `values.jsonl`, `names.jsonl`,
    `review.txt`; resumable; exit 5 on an engine stop) → read `review.txt`, strike a row (delete it, `"strike": true`,
    `--skip-page`, `--skip-group <page>#<n>`, `--skip-line <name>`) → `apply --bank <bank> --plan <dir> --check` → `apply ...`
    (one `cicada` commit of only its paths; refused while Sleep runs, exit 3, in a bank with no git, exit 3, and on a demo
    bank, exit 4; a row whose claims or line changed since the plan, a page dirty in git, a rail that no longer passes —
    skipped and counted; a failure after the first write puts every written file back).
- **Who said it, who did it.** A claim resting only on the other side's words is theirs (`entity_extractor
  .assistant_observer`): a texted agent's (G179), and now a harness session's agent (`external:<harness>`) and a chat
  export's assistant (`external:chatgpt|claude|gemini`); a relayed episode (`evidence_kind`) keeps its own rail. Such
  an observer shares Cicada's own `agent` slot in the reconciler (`claim_reconciler.slot_observer`: the same
  extraction of the same conversation), so a newer value or application status closes an older one whichever wrote
  it, a restatement reinforces, and the bank's assistant-only claims already written `agent` need no repair; the trust
  table and the owner's-words rail keep either from closing the person's own claim (an agent-only status after the
  person's own words is asked about). A
  harness transcript's chunks open with a note naming the agent (`agent_session_note`): what it says it did is its
  act, a step it left to the person is not done. The prompt's KEY FACTS: every fact stands alone and names its thing;
  WHO DID IT — the person's act only from their own lines or a record (a confirmation, a receipt); an explanation or a
  suggestion is never the person's act, a plan stays a plan; an agent's act names the agent, and a step it left is a
  fact, an open question and a status value on the thing.
- **The session rides the claim.** `_get_unprocessed_episodes` passes `harness` and `capture_kind`; every Stage-1 claim
  read from an episode with a `session_id` carries it in `session_ids` (the Sleep claim's `session_id` scalar stays the
  MCP writer's, empty). Owner bank before: 2,147 of 2,150 claims from harness sessions carried none.

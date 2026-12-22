<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: two people with one name

**A title is never joined on the name alone when it could be two things (G227, 2026-10-29).** Stage 2's exact-title
join used to take whichever page held the name (one per title in `existing_by_name`, last writer wins), whatever its
kind: a program said where only an IDE had the name landed on the IDE's page. Now an exact title joins only the one page
of the mention's kind (`_same_title_pick`; a `concept` mention, Stage 1's word for what it could not place, the one page
that is not a saved link). Two pages of that kind, or none, go to the same-title judge (`_same_title_match`): each page
sharing the title weighed with the types allowed to differ (`_SAME_TITLE_NOTE`, the type guideline swapped for "let the
descriptions decide"). `same` joins; `unsure` holds the name and asks — the item points at the page by id
(`merge_target_hint`), keeps every page sharing the title (`same_title`), and asks about that ONE page, the one its
same/different answers act on ("Is this the <name-a> IDE?", the others counted in the reason, `inbox_wording`; the
stored title says the same); `different` on all goes on by the usual rule, and a new page whose id the title already
holds is held and asked, as before. A person mention keeps its own rules (G209; two people sharing a bare first name: `same_name_people`, below). See the G227 row
for the haiku replay.

**Two people with one first name: told apart when the record can, held in doubt when it cannot, split by a later fact
(2026-11-23, `same_name_people`, `same_name_review`, `same_name_tend`, `same_name_doubts`).** Most people in a memory are named by
a first name alone, and first names repeat (a brother-in-law and a colleague, both "Marc"). Stage 2 keyed every mention by its
lowercased name, so inside one batch a name could only be one thing, and across batches a mention joined the page titled so
on the name alone: one page said the brother-in-law was moving to the Berlin office. The owner's words: Cicada's appeal rests
on "detecting when we are talking about different or same people, and to surface when its not sure, but really surface it when
it saw everything it could and there is no context that can correctly clarify … these splits can happen as a new fact comes in
and clarifies." Four rules follow, each in code: a missed split is not a fallback; **doubt is a state the record holds**, never
resolved by choosing "same"; **a question is the last resort**, asked only after everything on record was read; a decision is
**not final**, a later fact can split what was joined and settle what was in doubt.

*The states a mention can be in.* **Joined** (the plain person, or a known page) → **apart** (a located contrast: a person
of its own, `<slug>-2`, the same clean title, G227's `_another_id`, the pair in `_merge_rejected.yaml`'s `split:` list, for
good) or **in doubt** (a person of its own too, but the pair is in `_same_name_doubts.yaml` and never in `split:`). A doubt
becomes **apart** on a located contrast, **joined** by Sleep on a located link two reads agree on (ruling 74a), and otherwise
**waits**; it is **asked** about once only when it reads like one person or like nothing either way. Which facts are
whose while a mention is in doubt: its conversation's beliefs, edges and values are pinned to its own person (a held line, or
a page once it meets the promotion bar), exactly as a split's are; the plain page never receives them, so an agent reading
`marc` is told nothing about the other Marc, and recall, Ask and the page list the two as same-titled pages told apart by
their derived qualifiers ("Marc (cousin)", "Marc (neighbour)", `same_name`).

*Per batch, in Stage 2 (`_plan_same_name_people`, one call a bare name, as before).* The judge (Stage 2's disambiguation
model, at most 20 names a batch, 10 new conversations and 20 lettered descriptions a call) is shown **every conversation on
its own**: this batch's, and what each person already on record says **conversation by conversation** (a page's beliefs and
Key Facts each carry the conversation they came from; `same_name_tend.page_conversations`), newest first, in turn between the
people. A page is no longer one blended summary, which after a wrong join is a mixture of two people. It groups the
descriptions and says how any two groups stand: *different* (two facts that cannot both be true of one person at the same
time, **dates decide**, a life that moves on is one person: the 2026-11-23 false-split rules, unchanged), *cannot_tell* (two
different kinds of person, a relative and a colleague, a child and an adult, with nothing that connects them: it copies the
two facts that make them look like two), or no entry (the same person; a thin description, a different setting, topic or time).
**Every verdict is located in code** (`same_name_people.read`, `quotes_located`): each quoted fact must occur word for word in
its own group's descriptions **and in none of the other's** (a page read conversation by conversation lists a belief two
conversations share under both, so a quote found on both sides is routine and sets nothing against anything), the two must
not be the same words, and each must say more than the name; else the groups are one person (the old behaviour, never a
guess). A verdict joining two groups through a third is incoherent and splits nothing. A new conversation goes where its group's filed conversations are; a group nobody
on record is in is a new person, apart on a contrast and in doubt on a tension; each side of a new person needs 15 words of
description (a thin one is the plain person's, as before). **A second reading** (`plan(..., strong)`, the engine's main model,
`same_name_tend.main_tier`): when the small judge calls two or more of this batch's conversations one person (where a silent
join hides: it reads the speaker being named in both descriptions, or "a later move", as a link), or divides them against a
person on record with three or more filed conversations, the same prompt is put to the main model once and its grouping replaces
the small judge's when it divides them; its answer failing, unreadable or calling it one person leaves the small judge's
reading, so a located split is never lost to it. A single new conversation against a person on record is not read again.
**On a plan the judge is told no answer shape (2026-11-24).** A call's `stage` label picks three things: the model tier
(`model_for_stage`: "disambiguation" is the small one on every engine), the plan guard and the metering. It no longer picks the
answer shape an engine forces. Until now the Claude plan (`agent_engine`) and the ChatGPT plan (`codex_engine`) forced the pair
judge's schema (`decision` / `decisions`) on every call labelled "disambiguation", and the same-name judge, which shares that
label for its small model, was forced into it: its answer (`people` / `pairs`, a verdict, a list of lines) came back as
`{"decision": "same", "reason": "<the real answer as a string>"}`, which `same_name_people.read`, `settle_pair` and `holds_two`
could not read, so on a plan, the default, two people of one first name were placed as one person (measured: a story's aunt and
climbing partner on one page in the one real Sleep run before the fix) and no doubt was held, joined or asked. The benchmark had
only run on a key, where no schema is forced. Now a schema is forced only on a call that **states** a shape
(`resolve_llm_fn(..., shape=)`, `engine_schemas.SHAPES`: `pair` by the two pair-judge calls in `entity_resolver`, `extraction`
and `quick_read` by Stage 1's call, which keep their behaviour: Claude's behind its flag, Codex's strict one for `extraction`
only); every other call, the same-name judge included, is told only to answer JSON, as on a key, and a misspelt shape raises where
it is written. **Ask states `ask` (mcp_speed, 2026-12-02)**, told only to a provider's own API: on a Claude key the call carries
`output_config.format` with `engine_schemas.ASK_SCHEMA` (`API_SCHEMA_BY_SHAPE`; `anthropic_models.takes_format`: the 4.5 models
and later, Opus 4.1), so its reply always parses; the plans keep asking for JSON in words. Ask also runs with reasoning off (`ask_service.ASK_EXTRA_BODY`, R-E11: low effort on the plan and a Claude key; correct held on LoCoMo, `mcp.md` "Remote speed"). The Cursor, OpenCode and Grok engines never forced a shape (their stage label only picks the model). **An
answer that does not have the shape asked for is never a verdict** and is counted: `Plan.unreadable` (the Stage 2 log line
"N same-name answer(s) were not in the shape asked for and were skipped", a count, no name), the tail's `unreadable` skip
(`Report.skipped`, apart from `not_read` which is a real answer that stood on nothing), and a log line for a split's leftover prose.
The name is placed as if no judge had answered, as it is for a failed call. `api/tests/test_answer_shape.py` has the table: every
`resolve_llm_fn` call in the services forces no schema unless it is one of the listed callers that state their shape. **A doubt the small judge could not quote a contrast for is read once by the main model (2026-11-24, `same_name_people.lone_doubt`).** With the plan call made as a key's is (same prompt, JSON only, no forced shape), the small judge still divided one real person in 12 of 92 battery replays (13%; a partner who took a job in another city): every pair of its people stood on `cannot_tell` with quotes located and no contrast. No difference in the call was found to account for it: varying one thing at a time on the failing cases (no `--effort`, `--effort high`, no context guard, no JSON-only suffix, the main model as the judge) gave 0 of 8 each against 1 of 8 for the unchanged call, and the unchanged call itself measured 8, 3 and 0 of 36 in three runs within the hour, so the rate is the small model's sampling on borderline descriptions, not the plan's call (a key's call draws it too; whether it does at that rate is for a key run to say). The fix is a read, not a call shape: when the small judge's whole answer is located doubts and nothing else (`lone_doubt`: no `different`, no unlocated verdict, no two descriptions of one conversation), the main model reads the same prompt once, and **only a reading that finds one person lifts the doubt**; one that divides, fails or is unreadable leaves the small judge's doubt as it was, never deeper. It costs nothing when the small judge says one person or quotes a contrast, and one main-model call when it doubts (17 of 29 two-person replays and 16 of 92 one-person replays made a main-model call, for any of the rules that ask for one). Measured on the plan: one person cut in two 0 of 128 replays (0 of 92 on the 46 one-person cases, 0 of 36 on the nine that had failed; the doubt rule fired 5 times in those 36), two people kept apart 29 of 29, and the three-name Sleep story right in 2 of 2 real Sleeps. `plan`
**never changes a page that exists**. When its re-read shows
that a page's own conversations fall in two groups (`page-holds-two-people`), or that two people held in doubt fall in one
(`doubt-may-be-one`; **also when the whole name reads as one person**, which is the usual way a doubt ends, 2026-11-24:
before that a reading with one group returned before anything was flagged, so the pair was never looked at again), or
that a doubt still stands, it only **flags** the name (`same_name_doubts.flag`, a deferred Stage 2
write like the split pairs, committed with the batch).

*After the drain, in the engine-independent tail (`sleep_cycle._same_name_review_safely`, before the catch-up proposers and
any poll's `git add -A`).* Only what Stage 2 flagged, never a sweep of the pages, and nothing flagged means no engine and no
commit. The engine's **main** model (`same_name_tend.main_tier`: the same engine, its main model, never another bill; a
scheduled run on a plan only through ruling 4b's switch; a plan limit is a pause and the flags stay) reads the whole record
of the people involved (`same_name_review`): `holds_two` reads one page's conversations together and splits it only on a
located contrast; `settle_pair` reads two people held in doubt and answers *different* only on a located contrast, *same*
only with a located link (a fact each side states that is the same fact, or one continues the other), else *cannot tell*. **A split** moves the leaving conversations to a new page
through `page_join.split` (the page's beliefs whose every source is a leaving conversation, the Key Facts whose provenance
(`section_provenance`) names only them, the conversations; what a staying conversation also supports stays; a belief with no provenance is never moved; a sourced line shorter than
`same_name_split.MIN_CHARS` ("Dani is retired", which a sentence number cannot carry) moves as an exact cut, `same_name_tend.short_leaving`;
**what the old page says with no source of its own** (its Summary, History, Related and Open Questions lines, its tags: written
when the page was a blend of two people) is read once by the same main model before the split (`same_name_leftovers.plan`,
outside the write window, an engine failure leaves the flag) and the stretches that state the leaving person move with it
(2026-11-24): a line moves only when the words the judge copies from a leaving conversation's description are there word for word
and in none of the staying ones **and the line's own words share a stretch of a leaving description** (at least 12 letters beyond the name, whole
words, exact; no stretch that size with a staying description, so a name both carry is no tie; a tag is tied by the record alone) — a wrong or
off-by-one number never moves the staying person's sentence, and the judge's proof is the gate, never the tie (`_tied`; a paraphrase shares no stretch, so it stays, the safe side).
A mixed sentence gives up only the clause it names (copied exactly, once in the sentence, between clause edges: `;` `,` `:` `.`
with a space after, or a dash with a space on both sides, never the hyphen of a word, a comma in a number, nor inside a `[...]`,
`(...)` or link: `page_join.cut_edges_clean`). A cut carries the sentence the judge saw and its offset in it and is applied at
exactly that place, re-validated inside the lock against the page as it is then (`same_name_leftovers.still_placeable`: still an
unsourced line, nobody wrote or pinned it since, the sentence once in its section; a short sourced cut is a whole line once in its
section), else not applied. A History bullet moves whole or stays, never cut inside (History is never rewritten). A
line a page edit wrote (git blame, `revision_prose._hand_lines`), a pinned fix, a Summary the person wrote, or anything the
judge cannot locate stays. The cuts are `page_join.split(cuts=...)`, so they ride in the split's own commit and the person's undo
takes them back byte for byte; `related` entries that only what moved points at go with it (`related_follows`); the new page
reads in the writer's own order with its lists as bullets): **one commit** authored `cicada`,
trigger `sleep/same-name`, undone with `page_join.undo`, the pair recorded as split for good. **The person's word stands
over a split.** That commit holds the split and nothing else; what Sleep remembers about having made it
(`same_name_doubts.splits`) is written after it, so an undo reverses the split alone, the next look finds the commit taken
back, and the page is marked as one Sleep never splits (`same_name_doubts.one`). A person page another was folded into on
the person's word (their merge, an agent's on their ask, an answered question: `entity_merge.merge_entities`, every caller
but the dedup sweep, which passes `by_sleep`) carries the same mark, written in the merge's own commit and named in
`merge_footprint`, so a pair they joined is never cut again. **Sleep joins two people it held in doubt when a later
conversation links them (ruling 74a, owner 2026-11-23: "manual joins shouldnt be the priority. cicada itself should do it
automatically").** `settle_pair` must find a located link (one fact each side states, each quote in its own side's
descriptions and more than the name), and because a wrong join is the costly mistake the whole record is **read a second
time**: only two reads that both find a link join the pair, through `page_join.merge` (`by_sleep`: Sleep's own join does
not mark the page as one Sleep never splits, so a later located contrast can still part it), one commit authored `cicada`,
trigger `sleep/same-name`, undone with `page_join.undo`. The doubt leaves the store in the store's own commit first and
what Sleep remembers of the join (`same_name_doubts.joined`) is written after, so the join's commit holds the join alone.
**An undo is the person saying they are two:** `same_name_tend.reconcile` (no engine; it runs in the tail whenever Sleep
has a join or split of its own on record, flagged or not, one `git log` for all of them) finds the commit taken back and
records the pair in `split:` for good, never joined or asked about again; meanwhile `kept_apart` already covers it
(`same_name_doubts.kept`). A page in two doubt pairs is never joined by Sleep, and when only one read finds the link it
is said in the question ("Both seem to be said of one person: …"). **An undo is never refused because of the store:**
`page_join.undo` takes `_same_name_doubts.yaml` back by meaning (`same_name_doubts.reverse`: what the undone commit added
leaves, what it removed returns, everything written since stays). Before this the file's few adjacent lines made the
line-based reverse refuse the person's undo of their own merge of two people once Sleep had rewritten it (a fault of the
first version of this section, on `dev` for a few hours). **Fewer questions (owner 2026-11-23: "the fewer the asks the
better").** A plain *cannot tell* also says how the two read (`leaning`): like **two** different people (different worlds
with nothing in common, a relative and a colleague), like **one**, or neither. Two who read like two **wait apart and
nobody is asked**: each keeps their own facts, the pair stays a doubt (never a split, so a later link still joins them),
and the next conversation that names the name has them read again. **The question** is only for a pair that reads like
one person or like nothing either way, and only when the read gave an answer that can be stood on: a failed call,
an unreadable answer, quotes that are not there, or a side with no conversation of its own on record is not "the record
does not say", asks nothing and does not spend the pair's one question (the doubt stays, and the next conversation that
names the name flags it again). It is only for a doubt both sides of which are pages (a person held on a line has nothing resting on
it, ruling 65), not yet asked (`same_name_doubts.mark_asked`, never again, even if skipped), not answered (`kept_apart`),
with no question about the two already open from any proposer (`question_open`), at most
3 a drain and 10 open (`MAX_OPEN`): an ordinary `merge_suggestion` between the two pages marked `detected: same_name_doubt`,
`fold_page` (yes folds the less-used page into the other, no records the pair as different for good), worded by what each is
known for ("Are Marc (cousin) and Marc (neighbour) the same person?", the first sentence of each page's Summary in the reason,
`inbox_wording._same_name_doubt`). No rule and no judge of `inbox_tend` settles it (`_merge_rule` answers `needs_person`);
only the person's own words do (move 1). `merge_rejections.kept_apart` includes the doubt pairs, so the dedup sweep, the
catch-up proposers and `person_duplicates` never ask about one; a merge of either page (`entity_merge.merge_entities`) folds the
pair away.

*Cost.* Stage 2: one small-judge call per bare name with something to compare, as before (the prompt is longer by the filed
conversations, at most 20 descriptions in all), plus one main-model call (about 13 times the small one's price, $0.004) for a name
with two or more new conversations the small judge calls one person, or a split against a person with three conversations on
record; nothing is added on a batch with no such name. The tail: one main-model call per flagged page
and per flagged doubt pair, at most 8 a drain (`MAX_LOOKS`), and none when nothing was flagged. On a bank with 200 people pages and a
100-conversation batch the Stage 2 bound is 20 names; the tail's is 8.

**Measured (2026-11-23).** *The replay battery* (`same_name_battery.py`, 71 labelled single judge inputs, the small judge on a key
at about $0.0003 a call, the second reading on): the code before (`origin/dev`, 10 replays a case) kept 216 of 240 two-person
replays apart (90%) and cut no one of 460 one-person replays; an established page against a different person's mention was kept
**The judge is told who the speaker is (2026-11-24).** Stage 1's descriptions name the bank's owner ("<owner>'s
brother-in-law", "took part in a meeting with <owner>"), and the prompt's rule that the speaker appearing in two
descriptions connects nothing spoke of "the speaker" without saying which name that is. Both models then joined two
colleagues of one first name "through <owner>": 2 of 17 benchmark runs, and **11 of 80** replays of four such inputs taken
from those runs. The three prompts (`same_name_people.PROMPT`, the pair and the page review of `same_name_review`) now say
which name is the speaker's when the bank has an owner page, that a tie to the speaker (a partner, a relative, the one
they live or move with) is a fact about that person like any other, and that every description is about someone of
that name whether or not it repeats it. The last two matter: told only the name, the judge cut one real person in two in
8 of 30 replays of a thin description whose one link is having moved with the owner, giving "it names no <name>" as
its reason. As landed: those four inputs **80 of 80** apart, the whole battery (75 cases, 10 replays) **0 of 460** one
person cut and **290 of 290** two kept apart (`same_name_cases.json` carries a `speaker` on the 23 cases whose
descriptions name the owner; `--no-speaker` replays the prompt before).

apart in 69 of 90 (77%; an established family page against a colleague's mention in 0 of 10). As landed: **248 of 250** two-person
replays kept apart (99%) and **0 false splits of one person in 460 replays** (one earlier wording of the prompt cut one person
once in 920; that input was not reproduced in 60 more). *The stories* (`same_name_stories.py`, 30 stories in English, Spanish and
French; the code before 20 replays each, as landed 8 each; ok = the expected end state and number of questions): two people new
in one batch 59 of 60 → 24 of 24; two people already joined on one page, then a clarifying conversation **0 of 100 → 39 of 40**
(the page split by conversation, one commit); two people the record never tells apart **0 of 60 → 24 of 24**, one question each
(the code before blended them in 41 of 60 and asked nothing); a doubt a later conversation links: the code before cut one person
in two in 27 of 60 and said nothing; #814 ended all 24 as the one question with the link in it, and with ruling 74a **24 of 24
are joined by Sleep, no question** (both reads found the link each time). **That 24 of 24 was the simulation's, not the
product's (2026-11-24):** the simulated bank reviewed every doubt once any flag was up, where the product reviews only
what Stage 2 flagged, and Stage 2 flagged nothing when the judge read the whole name as one person. The first two real
Sleeps of a three-night story (a cousin, then a new colleague of the same first name, then a conversation that says the
cousin is the colleague; `same_name_e2e.py`) left the two in doubt both times. With the simulation made to review only
flagged pairs, after every batch as a night does, the code as merged joins **2 of 24**; with the flag fixed **24 of
24**, and the same story on the real path joins **3 of 3** (one commit each, no question; the never-linked pair in the
same story stayed two with no question in all five runs; undoing one of the joins restored both pages and
`reconcile` then kept the pair apart for good). All 30 stories on the faithful simulation, 8 replays each: 240 of 240
ok, no wrong join, no wrong split, no question; one person in many settings, one whose life moves on, a thin first mention, an established page re-read: all ok
before and after (240 of 240; 96 of 96), **no question and no split**. The stories replay a simulated bank; **the real path**
(the stager, `sleep_cycle.run`, the tail, a real engine) was run on a scratch bank with a three-phase, twelve-conversation story
of three first names, six times: no real person was cut in two in any run and no bank was left with an uncommitted file; a page
that had taken a second person's conversations was split by the tail into the right two as one commit in 2 runs, and in the
others that person waited on a held line in doubt. Those runs found two defects the simulation could not: the store left
modified and uncommitted when a flag was taken with nothing to read, and **a second person's page answering to the bare name**
while the first person was still a held line (the only page so titled took the name's key in Stage 2's index, so the first
person's held claims were released onto the other person's page). A page recorded apart from the name's own slug no longer
holds the name's key (`_second_person_titles`); the two runs made to hit that path then kept each person's facts their own.
**A person written with a word in front of their name (G148, 2026-12-06, `titled_names`).** Stage 1 writes a relative, a
title or a role as "Aunt Sara", "Tía Rosa", "Dr. Kim", not as the "<Name> (what tells them apart)" it is asked for, and a two-word
name is never a mention of the bare name, so the relative was cut from every later "Sara". Before the same-name step reads the
batch (`entity_resolver._read_titled_names`), **the code finds the shape**: a person written as exactly two words, the second a
bare name, the two found together (case and accents folded, a full stop or one comma between) in one of the person's own turns
(`full_name_join._user_turns`, `kind: user` only); not a name on record (any page's name or alias, any held line's), not one
whose first word is a name on record or in the batch (a full name: ruling 74b's), and passing `same_name_skip` as rewritten.
**The model reads it**, at most 24 names a batch: the small model says per name whether the first word is part of the name or
a word in front of it (a relation, a title, a role) and copies the words that show it; what it called a title goes to the main
model, told to answer "name" whenever the word could be part of one. Both must say "title" and copy words the code finds in that
turn holding both words; anything else, a failed or unreadable call included, leaves the name as written. No word list decides.
The rewrite is "Sara (Aunt)", the name as said kept as an alias (never the rewritten form: nobody wrote it), its edges and values
following; the same-name step then places it like any qualified mention. **Never placed without a verdict:** a rewritten mention
the step does not place by a reading or by the record (`Plan.defaulted`, a name over the cap, a cancelled run, a skipped name, a
thin description) is put back as Stage 1 wrote it (`titled_names.revert`), never sent to the bare name's person. Measured on
the plan: `titled_names_battery.py` (titled 79/80, real two-word names damaged 0/80), `both_named_stories.py --title-read`.

**One conversation that names both people ("X from work met my cousin X"; 2026-11-24, `same_name_people`, `entity_resolver`,
Stage 1's name rule).** The commonest way a person tells two namesakes apart is also the one the step above handled worst: it
worked on one mention per bare first name per conversation, and Stage 1 writes the two with what tells them apart in the
name ("Nico (finance lead)", "Nico (cousin)"), which is not a bare name and was never judged: each waited as a held line
under its qualified name, never matched to the Nico who already had a page, and an agent asking about Nico got half of him.
*What Stage 1 writes* (`both_named_battery.py`, 11 invented conversations in English, Spanish, French and German: two relatives
and a colleague, two colleagues, a friend and a public figure, a boss and a brother, two controls where the two names are one
person said twice; the product's own call, Sonnet): two entities each carrying a parenthesised qualifier in 58 of 90 runs, one
qualified and one written otherwise ("Aunt Sara", "Marie Curie") in 19, both written otherwise ("Luis de ventas") in 13, never one
entity and never a bare name beside a qualified one; each person's facts on their own entity in 87 of 90 (the other 3 carry a
sentence about the other person). The controls stayed one entity in 20 of 20. **Stage 1 now has one exception to "write a name as
it was said"**: two different people of one conversation who share a name are each written `<name> (what tells them apart)`, in
the conversation's own words, never with the qualifier before or after the name (a rule that holds in any language, no
word list): both qualified in 49 of 56 runs, 6 "Marie Curie" (a real two-word name, rightly left alone), 1 "Luis de ventas";
facts on the right entity 56 of 56; controls 12 of 12 one entity. *Stage 2 reads the structure only*: a person entity written
`<one word> (<qualifier>)` (not a handle the record paired, not the owner's first name; a parenthesis on a concept or a two-word
name is untouched) is a mention of the bare name (`same_name_people.stem_of`); its qualifier leads its description in brackets
(`describe`), so the judge reads it and the thin-description count includes it. Two mentions of one conversation are two
people, the conversation said so: they need no located quote and are never one group, and with nobody on record there is no
judge call (`apart_reading`). **How they stand (2026-11-24, second pass, `sibling_relation`):** *apart for good* only when both
were written with a qualifier, which is Stage 1 following its rule (all of 66 replayed two-person conversations; the controls
stayed one entity in 12 of 12 here and 32 of 32 elsewhere); a bare name beside a qualified one is a shape Stage 1 produced in
neither kind of replay, so it is *a doubt*, a person of its own waiting, never decided (the tail joins it on a located link, ruling
74a). **An answer that puts the two of one conversation in one group, leaves one out, or cannot be used (a judge that fails)
says nothing about which of them a person on record is: neither is** (it used to be the one Stage 1 listed first, so the cousin's
facts could land on the colleague's page by mention order and the pair be written as split for good). Each waits as a person of its
own, in doubt against the person on record and against what else was in that group, and the two stay as `sibling_relation`
says (`read`, `sibling_reading`; `Destination.siblings` carries the pair to the resolver, which records it as a split or a doubt,
`_resolve_same_name_people`). A group the judge itself placed with a known person's filed conversations, with the other of the
conversation elsewhere, still goes to that person. Each is otherwise matched to who is on record by what is said of it, like
any mention; a qualified mention is always placed by name: the plain person's page or line (`Destination(kind, ref)`),
another person's, or a person of its own (`<slug>-2`); with nobody to compare it is the bare name's person
(`Destination("plain")`: the entity takes the bare name in place, its edges and values follow), unless its own conversation
also names the bare name (`no_rename`), which keeps the bare name. **A qualified mention is never left under its written name, on
any exit** (`plan` closes with `fallback`, the resolver again for what the plan never saw: over the batch's cap, a cancelled
run): a thin description after the judge said "different" (under `MIN_WORDS`, the qualifier counted) is *cannot tell*, a person of its own
in doubt, never put back under the bare name nor left a held line (a thin bare mention still goes back to the plain name, as it
always did); anything else nothing placed is the bare name's person, as a bare mention always was, or, when its conversation also
names the bare name, a person of its own in doubt. A name the owner's page, a nickname or a relation bears is not for this rule
and is left as it was. The written name stays as an alias, so a `[[Nico (finance lead)]]` link still resolves and no page is
titled with a qualifier. **A conversation a person already lists, read again** (an edited one), goes back to that person with no
judge: one mention and one person who lists it, or, when several do, the person whose aliases carry the name the mention was
written with (the first read wrote it there; a bare name takes the one person left) (`known_for`); a third person is never
minted for the same two. When the judge puts two groups the conversation told apart on the same known page (the page holds
both people: flagged for the tail as before), the group with fewer of the page's conversations leaves it for a person of its own.
The main model's second look replaces the small judge's grouping only when it accounts for every description of a person on record
(`_covers`): one that grouped only the batch's conversations put the person on record nowhere, and a real run made the cousin a third
person that way.
*Measured* (the real
Stage 1 answers above replayed through the real judge calls into a simulated bank in five states: nobody on record, the first
person on record, the second, both as pages kept apart, one a page and one a held line in doubt; then a later bare
conversation of each; `both_named_stories.py`; ok = two people, no blend, no cut): the code before **0 of 120** (every
qualified name a person of its own, never matched), as landed **55 of 60** (92%; the 5 are the one "Luis de ventas" shape),
**0 wrong joins, 0 questions**, 55 of 55 on the shape Stage 1 now writes; six stories of the shape are in
`same_name_stories.json` (engine-free tests; eight since 2026-11-24, two of them the order reversed). *The second pass (2026-11-24, the four defects above):* the eight stories 64 of 64 (8 replays each, 0 wrong joins, 0 questions; 48 of 48 before); the same 38 Stage 1 conversations through the five bank states 183 of 190, the 7 being the 5 "Luis de ventas" shape (not a qualified name, left alone) and 2 of one Spanish case in the state where the second person is on record (the same 6 conversations replayed on the code before: 2 of 6; after: 5 of 6, 5 of 5, and 1 blend in 11); four real Sleeps of the three-phase story (`e2e_run.py`): the cousin and the finance lead each on their own page in 3 of 4, the fourth made the cousin of the two-Nico conversation a third Nico because the main model's second look grouped only that batch's conversations (fixed above, `_covers`, then 2 of 2). *The real path* (`e2e_run.py`, a three-phase twelve-conversation story with
the two-Nico conversation, real Sleeps on a scratch bank): before, the finance Nico of that conversation waited as a held line
"Nico (finance lead)" in 6 of 6 runs; as landed, three runs: two pages, the cousin's and the finance lead's, every fact of
each on its own, the qualifiers as aliases, no held line, no question, 3 of 3 (a first version, 3 runs, joined the two on one
page in 2 of 3: the judge had put a page's conversation with each, and the placement sent both people to the page; fixed above).
*Not done:* a person the conversation names with a title and no parenthesis when Stage 1 ignores the rule is still a name of its own.

*Known limits.* A split no longer leaves the Summary, History, Related or tags of the old page stating the person who left
(2026-11-24; measured below), but what the judge cannot locate stays, and a line with no source that is a fact of both
people stays on both. **A thin conversation** (nothing in it to contrast) goes where the second look's grouping puts it, and
the record may say elsewhere which person it was ("the slides were from the finance lead" in a later conversation that is not
on this page): the tail does not read other pages' conversations for it, so it can stay with the wrong person (1 split of 7
in the replays below); and where the second look finds no contrast at all it stays on the page it was joined to, never a
guess presented as the other person's. A conversation that names both people is handled above; what stays open there is an old
bank's held lines written with a qualifier before 2026-11-24 (`nico (finance lead)`), which are not people on record under
the bare name and are not migrated. *What the old page says after a split (2026-11-24, `benchmarks/consolidation/same_name_residue.py`).* The stories simulator has
no page prose, so this builds a real git bank: the real Sleep, with the same-name judge answering "one person", leaves one page
holding two people with a Summary written from both (three invented stories, English and Spanish; `same_name_residue.json`);
the real tail (`run_tail`, the main model on a key) then runs on copies of it, and each page's whole text is searched for words
only the other person's facts carry. Pages stating the other person's fact, of the pages a split made: before (`origin/dev`)
**9 of 18** (English, 9 splits in 10 replays; each page carried the jam, the age, the street of the other person: Summary,
History, tags) and 2 of 4 (Spanish, 2 splits in 10); with the Summary, History, Open Questions and tags moved: 10 of 20 and
7 of 14, one word each (a short Key Fact the sentence numbering skips; a Related line and `related` entry); with short sourced
lines and the linked pages moving too: **0 of 22** and **0 of 10** (11 and 5 splits). The undo of the split, run on every one
of those 16 replayed banks, put every page and the graph's edges back **byte for byte**. With the stricter gates of the review (a line tied by its own words, a cut placed exactly once, no edge inside a word or a link; 2026-11-24): **0 of 20** (10 splits in 10 replays) and **0 of 12** (6 of 10), undo byte for byte in 16 of 16; the tie measured three ways, honestly: against the judge's own proof it refused 18 of 36 lines in English and left **9 of 18** pages dirty (a proof copied for one fact of a line that states several; a name both people carry read as a conflict); against the leaving descriptions it left English at 0 of 20 and Spanish at 4 of 8 (a Related bullet states nothing but a link); with a page only the leaving conversations name as a tie too it refused none of 67 lines, and the clause-edge gate refused 3 of 3 clauses it was asked about (a clause starting after "and"). A third story (nothing says which of
two people a thin call-back was about) never splits: 0 of 10 before and after, the thin conversation stays on the page it was
joined to. **Not fixed:** a thin conversation the judge groups with the wrong person (the Spanish story: 3 of 5 splits, 6 of 7
before the last change, 2 of 2 earlier: the spread is the judge's) and the case where the second person is held on a line, so
the page is not split and the thin conversation stays on the first person's page (2 of 3 real runs of the three-phase story);
in both a later conversation says which it was, and the tail does not read it. Three real end-to-end runs (`e2e_run.py`): one split
the page, the old page held none of the finance lead's facts and the thin slides conversation went with him; two held him on a
line and split nothing. The 3-run benchmark does not exercise a split (no `Split a page` commit in any of its six banks), so it
shows nothing here but that the rest did not move.

**One pet, one page (2026-12-22, `same_name_people.PETS`; behind `sleep_fewer_name_questions`, off).** A conversation rarely says
what kind of animal a pet is, so a description guesses, and the judge read "a cat" beside "a dog" as two things that cannot be
one: one made-up dog had three pages. When a description speaks of an animal, the judge is now told that its kind is often a
guess and that a home does not keep two pets of one name; somebody else's animal and a person of the name stay others. A
prompt with no animal in it is word for word what it was. `benchmarks/consolidation/one_pet_cases.json`, Haiku on the Claude
plan, three repeats: one pet cut in two in 9 of 15 runs before and 0 of 15 after; two that are really two kept apart in 12 of 12
both times.

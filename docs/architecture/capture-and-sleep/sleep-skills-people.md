<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: guesses, skills and placeholder people

- **"Cicada's guess" is about the pair** (`guess`): each lead's base (`BASE_GUESS`: a named handle 0.8, a profile 0.7,
  an alias 0.6, a given name 0.5, the judge unsure 0.5, a first name across sources 0.4), never above 0.8 — below
  ruling 29's act threshold (0.9), since a question exists because Cicada cannot tell — and never above 0.4 when no
  conversation names both (a thing pair is still asked then). An older card's guess is shown capped the same way.
Sleep retires the open ones that should never have been asked (`inbox_tend`, `owner_unsaid`, `no_pair_evidence`,
engine-free, nothing written but the record, undoable under "Settled by Sleep").
Measured on the copy (210 open "Possible duplicate" questions; dry run, nothing written): 1 paired the owner's page
(retired, `owner_unsaid`); 148 rested on a conversation that did not name both sides (145 named one or neither, 3 had
no conversation); 2 carried a guess ≥ 0.9. Of the 20 between people, 4 are retired (1 owner, 3 with no conversation
naming both) and 16 stay; their cards' conversation names both sides on 16 (10 before); 1 of them is a public handle
a check may answer
(ruling 54, `public_handle`, `features.md`). The other 190 are thing pairs: the plan's judge (haiku) called
125 different or a relation (not the same), 21 the same, 44 unsure — Stage 2's relation judge (2026-10-29) keeps new
ones from being asked; the open ones wait for Sleep's tending judge or the person.

Nothing here settles who a person is (ruling 29): every lead ends in the person's question. A duplicate question about
a name still parked below the promotion bar is live while its pending line exists (`inbox_service._subject_gone`,
`pending_store.waiting_ids`). Before 2026-10-22 it was read as "no longer in your memory", hidden from the inbox and
retired by Sleep's tending the same night. That predated G209 and also hit Stage 2's own `unsure` duplicates.
**The person's answer sticks (review of #421).** A "same" answer on a name with no page adds the name to the target's
aliases and takes its pending line (a line still holding claims stays until they are written there). Stage 2 then reads
the answer's note on the page (`person_leads.answered_same`) as the person's own verdict: the name goes to that page,
with no judge and no question. A "different" answer (`merge_rejections`) drops that page from both the lead and the
judge's `unsure`, so the name promotes or parks by the usual rule and is never held back by a question that will not be
asked again.
`python -m api.scripts.person_leads_dry_run --bank <path> [--json]` lists every lead for a bank: page↔page, a parked
name another page carries, and a parked `handle (Full Name)` line with its page. Each lead shows whether its question is
open or was answered "different". It writes nothing. Proven on a scratch bank (plan, haiku): four conversations naming
`<person-a>`, `<person-a> (<handle-a>)` and `@<handle-a>` in one batch. Before, they made two pages and no question;
after, they make one page, because haiku judged the alias `same`. An agent-added X profile link plus two conversations
naming that handle raised "Is <handle> the same as <person>?", which the inbox served after Sleep.

**Spellings, shared aliases and co-occurring names (G209, 2026-10-27).** A live bank showed one person as three
person pages, and a fourth page — another person's — listing her name and nickname among its aliases. Three
mechanisms, each closed for every type, not only people:
- **A new name's own aliases and close spellings bring pages to the judge.** Candidates were found by the new name
  only (a page listing it, a page sharing a word with it); the extraction's own `aliases` were never looked up, and a
  dictated misspelling shares no word with the real name and scores under the direct match's 85, so it met no page and
  was born. Now `_existing_llm_candidates` / `_created_llm_candidates` also bring a same-type page that shares an alias
  with the new name (its name or one of its aliases is one of the new name's aliases) or whose name or alias the new
  name is a close spelling of (`close_spelling`: both ≥ 4 letters folded, same first letter, at most 1 edit apart, 2 when
  both have ≥ 6 letters; under `fuzz.ratio` 85). The judge is told why (`_lead_note`). A page that is BOTH a close
  spelling and a shared alias is never cleared by the judge alone (`_never_cleared`): `different` reads as `unsure`, so
  the name is held and "Possible duplicate of …" asked; it joins only on `same`. A pair the person called different is
  never brought by a lead. A pronoun or reference alias ("she") is no lead on either side. Measured on that bank: 69
  same-type close-spelling pairs, 8 of them also sharing an alias.
- **Fewer pointless "same thing?" questions (2026-12-22, `candidate_filter`; `sleep_fewer_name_questions`, off until a
  benchmark shows no loss).** Over nine in ten of the judge's answers were "different", most of them about pages that share
  one common word with the new name. With the switch on, a page that shares a word and no lead is left out when that word is in
  the names of more than 12 pages of its kind, unless a second word is shared, the names are much alike (`fuzz.ratio` 65), or
  the page's whole name is inside the new one; at most 12 such pages are asked about, the closest names
  first (the first "same" is taken, and the bank's order is the alphabet's). A page the person said is another thing is not asked about again. Nothing is joined or remembered by it, people's
  lists are never narrowed, and a lead (above) always reaches the judge. Project names weighed after the loop
  (`_unborn_candidates`) are not narrowed: joins there often share no word at all.
- **Two person names the direct match would join are the judge's unless they are one spelling.** `fuzz.ratio > 85`
  joined "<name-a>" and "<name-a'>" (one letter apart) with no judge — a merge on a name's resemblance, which the
  `role_people` rail forbids. For a person, the direct match now needs the names to be one spelling once case, accents,
  spacing and punctuation are set aside (`_near_person`); any other near-spelling goes to the judge as a close spelling.
  Other types keep the direct match, under the distinct-name rule below. (Edges and claims still key a held name
  through `endpoint_id`'s fuzzy rule.)
- **An alias is a name this page goes by, never co-occurrence.** Stage 1 gave one person the name and nickname of the
  other person in the same conversation, and Stage 5 unions every new alias onto the page for good, where it brings that
  page to every later judge call and lead question. Now Stage 2 drops, before anything keys a name, an alias that is the
  name or an alias of ANOTHER entry extracted from the same conversation (`_drop_conversation_names`, before the G209
  handle split) — unless that entry lists this one's name back ("Full Name" ↔ "Nick": the extractor saying they are one
  thing), or the alias starts a word of this entry's own name (its own short form). A nickname two entries of one
  conversation both claim otherwise goes from both. Either way the pair is marked named together (`NAMED_WITH`) and goes
  to the judge with that note, so neither is ever created unjudged. What a page already lists is untouched; removing an
  existing wrong alias is the person's repair. An alias is NOT dropped for being another page's name or alias: a
  nickname the person uses is kept even when others share it (ruling 41, below).
- **Nicknames at scale (ruling 41, owner 2026-10-27).** A nickname never joins on its own: a person page titled by a
  nickname (`nickname_title`), or a name two or more other person pages answer to, is never a direct match — it goes to
  the judge with every page answering to it (`_shared_name`; one other holder stays G209's lead question). More than
  `MAX_NAME_HOLDERS` (5) pages listing one name make it common ("babe", "bro", initials): those alias holders are not
  each judged, but everything more specific still points — the mention's own aliases ("Alex" said as "Alex Kim"), a name
  said with it, a close spelling, and the page titled exactly by the name, which joins on the judge's `same`. A name
  whose page id is another page's that it did not join (judged different, or unsure) is never created over it: it is
  held and "Possible duplicate of …" is asked; once the person says it is someone else, it gets a page of its own,
  "<name> (another)". A held name that an existing page bears has no endpoint (`HELD_ENDPOINT` in `name_to_id`): its
  edges are dropped and its claims never keyed to that page by name: every claim whose subject OR object is the held
  name is taken out of the page path (`claim_pipeline._split_held`) and held on its pending line under the plain slug —
  as its subject, or as another page's claim with it as the object — so no page fence ever holds a `held:` value. The
  line carries `held_against: <page>`: its claims are released onto that page only when Stage 2 joins the name there
  (`decided_names`), never because the page shares its name; an object-side claim is released by re-pointing its
  object and stays on its subject's page (`pending_store.ready`). **The person's answer releases it too (2026-10-27):**
  "same as B" on the name's "Possible duplicate" question lands the line's claims on B in the resolver's own write
  (`inbox_service._release_answered` → `pending_store.answered` → `claim_pipeline.land_answered`: through Stage 3
  against the page's claims exactly as Stage 5.56's release, decay left to Sleep, its questions to the inbox in the
  same commit; an object-side claim re-pointed the same way; the conversation credits the page), the landed claims
  leave the line (`drop_released`) and the pages plus `pending_entities.jsonl` ride in the answer's commit, so Sleep's
  undo (or a revert) takes them back off. A claim whose page is gone stays held. Only a question about the held
  MENTION releases: Stage 2 marks the questions it raises about a name it holds (`held_mention`), because the
  mention's id can be the id of the page it was held against; a question about a page (`fold_page`, a page pair, or an
  older unmarked item) never releases a line held against that page, and Sleep's "same" settle never folds the page a
  held mention shares its id with, nor the page of an unflagged question raised from 2026-10-27 on
  (`UNFLAGGED_FOLD_CUTOFF`) — where the fold is refused Sleep does not settle at all, and the question waits for the
  person. "Someone else", dismiss and skip release nothing: the resolver never mints a page,
  so the name waits for Stage 2's promotion rule ("<name> (another)") and its claims follow there. With no titled page and no lead, the mention
  goes on by the usual rule. The leads are looked up in one
  index built per run (`NameIndex`: name/alias key → pages; folded spelling bucketed by first letter and length), never
  by a scan over every alias of every page: 43 ms to build and 2.3 ms a name for candidates (0.4 ms the direct match) on
  a synthetic 2,500-page bank with ~20k aliases.

**The misread trace (G118, G209, 2026-10-27).** One Claude Code session showed four Sleep-side classes; each is fixed
for every case, measured on the owner's bank copy (numbers in the report, never here):
- **Taking part needs a role in the text.** An agent's memory note called an application answer "the <event>
  story"; the person had not taken part in that event. Stage 1's prompt now says it (TAKING PART NEEDS A ROLE
  IN THE TEXT), and a deterministic guard holds it for any engine (`participation.hold`, right after the G118 span is
  located): a relationship whose label STARTS with a claim of taking part — competed / took part / participated in,
  won, attended, works / worked / interned at, studied at, enrolled in, graduated from — is read against its located
  span's sentence and one sentence either side (speaker labels stripped). **An agent's or a summary's words** (any
  evidence kind but `user`, where the misread came from): kept only when that window says a role of the family, not
  negated ("did not compete"), in English or Spanish. **The person's own words:** kept unless the window positively
  shows a topic marker ("story", "about", "essay on", "topic") and no role word — people say roles every way ("my new
  gig at …", "Me gradué de …"). **No located span:** kept, dates included (G118: provenance never blocks memory).
  A relabel makes it `mentioned`: the link stays, the claim of taking part and its STARTS/ENDS/AT go. "competes with",
  "planned to attend", "works with" are not this rule's (review of #491 narrowed it: 37 of 176 stored claims would
  have flipped, now 7).
- **A fuzzy join never takes a name with a word or number the other lacks.** `fuzz.ratio > 85` joined "<agency> <city>"
  to the city's page, "Amazon EBS" to "Amazon EKS", "Course 2" to "Course 1", "ask" to "dask" — at the direct match
  (an entity merged into the wrong page) and at `endpoint_id` (an edge or claim keyed to it). `distinct_names` now
  refuses a pair when a word on one side has no spelling of it on the other, or the numbers differ; spacing, case,
  accents and punctuation never count, a word spelt two ways is one word (`_variant_words`: a 4+ letter prefix, one
  edit at 5+ letters, two at 8+, a plural), and a word hyphen-joined to a shared word is part of its spelling
  ("browser-use harness" / "browser-harness"). The inbox's question dedup asks the same rule since 2026-10-29
  (`clarification_manager._same_mention`): "<x>stack" / "stack", "GDPR" / "DPR", "G1" / "Go2" are two questions,
  never one the person answers for both. The entity then goes to the judge with the pages it shares a word with
  (`_existing_llm_candidates` no longer skips such a page as "the direct match's"); an edge endpoint resolves to
  nothing, so its claim is held page-less, never landed on the wrong page (`fuzzy_same`).
- **Organisations, labs, projects and tools get people's alias lead.** One lab lived on three pages (company, company,
  project), each listing another's name among its aliases. `person_leads.PersonIndex(pages, ORG_TYPES)` keys the same
  alias lead across `company`, `project` and `tool` (never a person, never a profile handle, never a shared word —
  the alias must be the other page's whole name; archived and dropped pages are not indexed), and a mention that
  matches such a page by name raises the same "Possible duplicate of …" question (`_create_lead_clarification`,
  "could refer to the same thing as"), never a merge. `person_leads_dry_run --family org` lists the groups.

**A reference is not recorded as a new alias (2026-10-08, narrowed in fix round 1).** An alias is another NAME for the
thing; a phrase that only points at it inside one conversation ("the lock", "this project", "la base") is not.
`alias_policy.is_reference` is deliberately narrow: two or more words, all lowercase, no digit, the first an article or
demonstrative (English or Spanish) — or, since 2026-10-27, one all-lowercase personal pronoun ("she", "her", "ella";
"Ella" stays a name). Titles and names keep a capital at least at the start ("La casa de papel", "The
Economist"), a number makes a name ("The 100", "El 47"), and a possessive ("my mom", "mi mamá") is how the person
refers to one thing consistently, so none of those is a reference. Since 2026-10-29 it guards **every automatic
writer of a new alias** through one predicate, `alias_policy.admits`: Sleep's update and create (`apply_changes`), a
page merge (the loser's aliases and name — "she" reached three person pages through merges that carried the merged
page's aliases unfiltered), an inbox answer folding a page-less mention, a relation page's nickname, a correspondent's
or a card's spoken name. Sleep also never adds an alias that is **another live page's own name** by id
(`alias_policy.names_another_page`, a file check): the two are either one thing — a merge question the shared name
already raises — or two, and the alias pulled the other's mentions over (284 such aliases sit on the owner's bank
copy; none is removed — they wait for the merge questions or the fresh consolidation). What a page already lists stays,
and the #249 alias index reads every alias as before; removing one is the person's edit (`cicada page edit
--remove-alias`, a pronoun included). A
real name typed all lowercase and article-led is the accepted false positive: it is only not recorded as a new alias,
and a lowercase spelling of a page's own name already matches by name. The extraction prompt no longer shows `"the db"`
as an example alias and says a part, product, dataset, format or version of a thing is not its alias. An alias a page
already lists that is another page's name is not removed by anything automatic: it may be the lead for a merge (a NEW
one is not written, 2026-10-27, above). For an existing bank,
`python -m api.scripts.repair_skills_aliases --bank <path>` (dry run; `--list` shows what would go; `--apply` for one
`cicada` commit) removes a reference only when the page's git history PROVES Sleep wrote it: the commit that last added it is a Sleep
cycle commit carrying Sleep's own `<page>: create (source: …` line. A Sleep commit runs `git add -A`, so an update
line, or a page it merely swept up, cannot rule out the person's uncommitted hand edit in the same cycle: those are
kept and counted as `alias_references_unproven` (`--list` shows them for the person to remove by hand). Anything any
other writer added — a person's merge included — is counted and kept.

**A skill page carries its conversations (G112 (1), 2026-10-08).** Stage 4 answers `{name, description,
evidence_entities, confidence}`; the old writer kept only the name and description, so every skill page was born
with `source_episodes: []`, `created` = the cycle's day, no section provenance and no `related`, was written only
when absent (a pattern found again never moved its page), and decayed with zero mention weeks. Now
`skill_grounding.ground` matches each evidence name, without a model, to this batch's conversations — conversations
only: a saved item or a calendar entry (`inbox_tend.record_origin`) is a record, never evidence of how the person
works (benchmarks/newuser, 2026-10-22: two bookmarks had grounded a "skill") — (Stage 1's names,
Stage 2's `name_to_id`, the changes' own sources), keeps those where two of the named entities came up together (every conversation of the one, when only one of them
came up in the batch), and hands `apply_changes` an ordinary `create`/`update` change: dates from those
conversations, the Summary's section provenance citing each as `reasoning` (an inference, never a quotation), a
`draws on` edge to each evidence page, and its own commit line with `source:`, `sessions:` and `trigger: sleep/skills`.
A skill with no evidence in the batch is not written (logged as a count) — it fails the detection prompt's own
contract, and a later batch that shows it writes it. A name that is already a `skill` page updates that page (sources
merged, last mention moved, a decaying page recovered, and Stage 3's decay of it this batch dropped; its prose is not
touched, so re-detections do not pile undated History bullets); a page of another
type, an installed agent skill's page, a dropped page, or a page another change of the batch writes is left alone.
`skills_detected` counts the grounded skills. No contradiction check runs on a skill update (owner ruling
2026-10-09: no extra model call).
The same repair script grounds the existing unsourced skill pages from the Sleep commit that created each one.
**A summary that outlived its facts (W6, 2026-10-23).** Because the prose is written once, a skill born before a switch
keeps describing the old stack ("<person-a> reviews the <tool> pull requests" after the project dropped the tool). Such a
skill is left out of the handshake's *How to work with me* on the next cursor rebuild, which every Sleep runs
(`skill_staleness`, `storage.md` "The handshake"), but the row never drops below three: the least stale stay,
marked; only a belief an ending closes counts. No model call is added. Rewriting the summary instead would need
Stage 4 to be shown the stale skills and allowed to replace their prose — a few hundred input tokens on the call it
already makes, and a change to the "prose is not touched" rule above — and is not done.

**A new skill page needs two conversations (owner ruling 2026-10-09).** The bar is entity promotion's. A skill
`ground` finds in only one conversation is not written and not lost: `skill_grounding.settle` (Stage 5, after the
pages are written) parks it in its own store, `<bank>/pending_skills.jsonl` (`api/services/skill_hold.py`, keyed by
the page id the skill would get), with that conversation, its description, confidence and evidence pages. A later
batch that grounds the same skill on another conversation clears the bar: the page is created citing both
(dates, `reasoning` rows, `source_episodes`, the held batch's `draws on` edges joined) and the line leaves the store.
If a `skill` page of that id appeared meanwhile, the held conversation joins its update the same way. A held
conversation whose episode is gone is no evidence. Nothing expires a line, so batch 3 and batch 9 meet. A skill page
that already exists is updated on one conversation as before. **Not Stage 2's pending store** (review of the first
attempt): that store is keyed by name, and Stage 2 promotes any line a Stage-1 entity repeats under the entity's
type, crediting only the new conversation and deleting the line — a held skill there became a concept page and lost
its first conversation, and a skill create taking a same-named Stage-1 line dropped that line's history, description
and tags. Two key spaces cannot consume each other's lines. The cost: a Stage-1 mention of the same name does not count
toward a skill's bar (a name heard is not the pattern seen), and claims about a held skill's name are not held with
it, as before. The file is tracked and committed by the cycle, like the pending store.

**Unsourced skill pages are archived on request (owner ruling 2026-10-09).** `repair_skills_aliases
--archive-unsourced` (off by default; the dry run counts `skill_archivable` / `skill_archive_unproven`, `--list`
names them) sets `status: archived` — never a delete, no inbox item, and decay skips archived pages so no decay
nudge follows — on a skill page that stays without a conversation after grounding, only when git proves the old
Stage-4 writer made it and nothing but Sleep's decay touched it since: added by a Sleep cycle commit with exactly that
writer's frontmatter; every later commit a Sleep commit carrying Sleep's own `sleep/decay` line for it; and the page
now differs from what was added only in `confidence`, `status` and `decayed_through`, body unchanged (a decay commit
stages the whole file, so a hand edit it carried shows). Anything else is kept. Same rails as the rest of the tool:
refused while Sleep runs, dirty pages skipped, one `cicada` commit (`trigger: maintenance/skill-archive`).

**Every engine call sends Cicada's own system prompt (perf report 2026-10-24, items 1 and 3).** `agent_engine.build_argv`
always passes `--system-prompt=`, the replace form and never `--append-system-prompt`. A stage with no system message
gets `DEFAULT_SYSTEM_PROMPT` (one line) instead of the CLI's default coding-agent prompt (~2.3k tokens a call).
Disambiguation and the article writer have their own short ones. Every prompt ends with `CONTEXT_GUARD`, because the
CLI still attaches context of its own. That includes **the signed-in account's email address**: on `claude` 2.1.310
it comes from the plan sign-in, and no flag or variable removes it. In one benchmark Sleep it reached the owner page as
three key facts. In the 2026-10-24 A/B a dev Sleep also gave the synthetic owner an alias made of the address's words
before the `@`. The floor under the guard is `engine_identity`. On the Claude plan only, Stage 1 (link recon's batch
call included) and the merge stage read the account's email from `claude auth status --json`, keep it in memory, and
never log, write or send it. Async code reads it through `aidentities`, on a worker thread, so a cache miss never runs
the CLI on the event loop. Its forms are the address, and the words before the `@` when there are two or more of three
letters or more. The address counts only whole; the name only as its words adjacent and in order ("Anna May",
"anna.may") or last word first before a comma ("May, Anna"), never the same words apart in a sentence. They drop
any item carrying a form (an alias, a fact, a history line, a link, a claim, a summary sentence, an entity named for
it, an article) unless what the model was given says it: the episode, the owner's name and source note in the
extraction prompt, or the merge's own input. An address or a full name the person typed is kept, and the evidence
rail places its span as before. The account's profile name is not filtered on its own, because it is often the
owner's own page.

**An agent's own label is never a page (G264, 2026-12-08, `agent_labels`).** A captured agent session names its
agents: the session's own name, a team worker's window name, an orchestrator's or main session's role. Stage 1 read
them as entities, and on the owner's bank worker labels had become `tool`, `concept` and even `person` pages (the
windowed read of #1255 happened to drop them; a whole-session read made them three times in three). Capture now keeps
the name Claude Code records for a session (its `custom-title` line, from `claude -n` or `/rename`; the last one holds)
as the episode's `session_name`, with the other capture metadata. Stage 1 then gathers, with no model, the labels an
agent session gives (`agent_labels.of_text`: `-n <label>`, `rex window new`, `tmux new-window -n`, `team-tell <project>
<role> <label>`, `tell-<role> <label>`, `briefs/<label>-0215.md`, "You are worker <label>", a team role used in that
syntax), the batch's (a worker named in its orchestrator's session, read the same night) and every captured session's
`session_name` in the bank (`bank_index.derived_over`, cached until the folders change). Beside `engine_identity`'s
scrub it drops an entity named for a label (also "<label> worker", "the <label> session"), a label alias, and a
relationship or value about one, logging only a count. Only an episode with a `harness` is scrubbed: a label means
nothing in a chat or a meeting, so a thing the person names there still reaches its page under the 2+ rule. The name of a
live page the bank already holds (and a project's or organisation's aliases) and the owner's name are never labels: a
worker named after Unity never takes Unity away, while a label the model once added as an alias, or a label's own page
once archived, shields nothing. `scripts/agent_label_pages.py` lists a bank's pages made from labels (ids, types,
source counts; never titles; `agent_label_sweep.plan`) and, with `--apply`, asks the running backend to archive them
(`POST /agent-label-pages/archive`, one admitted transaction, 409 while Sleep holds the pages or when the plan moved
since the dry run), so the commit goes through the bank's one git writer. Each page is archived the way
`list_pages.retire_source` retires a source's pages: `status: archived`, `retired_by: agent-label`, one Cicada commit,
undone by reverting it; a page any of the person's own conversations names is kept. (The owner's bank was swept on
2026-12-08 by an earlier form of the script that committed from its own process under the admission and page flocks
but beside the backend's git lock, which is per process; the bank's git state was clean after it, and the backend
committed on top of it.)

**Every child run is held at the one door (ROR-139, 2026-11-07).** The same account leaked outside Sleep: a scratch
memory's Ask reply and a web search's query named the signed-in account's owner (reproduced; the CLI's `userEmail`
block reaches a child run under every pinned flag, and `ANTHROPIC_UNIX_SOCKET` is the only switch that drops it, so
it cannot be used). `agent_engine.complete` now checks each call's reply and every tool input (a search's query)
with `engine_identity.call_leaks`, against the request text it sent: a form the request did not say voids the call
(`EngineProtocolError`, one retry), so no caller needs its own floor and Ask and the settling agent are covered. The
check is by the address's forms and, at this door only, the **given name alone** (the first word before the `@` when
the part holds two or more; whole word, any case, kept when the request says it), the shape the leak took on a scratch
memory (second pass, 2026-11-08); the profile name is not read. A query already sent cannot be recalled, only its
results discarded: a name could reach a search before the check ran, which is why `CONTEXT_GUARD` says never to put it
in a query and a web lookup pins its query in the prompt and voids the answer on any other. **What reaches a child run
(probed on `claude` 2.1.319, 2026-11-08):** under the pinned flags, `--safe-mode`, `--setting-sources ""`,
`--strict-mcp-config` and `--tools ""` keep out `~/.claude/CLAUDE.md`, rules, auto-memory, hooks, plugins and MCP
(a child asked to list its context named none); what remains is the CLI's own `userEmail` block, the cwd, platform and
shell. No variable (`CLAUDE_CODE_USER_EMAIL` included) and no scratch `HOME` removes the email while the plan is
signed in, and `--bare` would move the call to an API key. `claude -p` is spawned in one place
(`agent_engine.complete` through `run_cli`), and `test_child_run_identity` fails if a spawn loses any of those flags
or `CICADA_CAPTURE=off` / `CICADA_RECALL=off`, or gains a key.

**No text attaches a local file (G277, 2026-12-11).** An agent CLI can treat `@<path>` in a prompt as "add this file", tools
off or not, and much of what Cicada sends is someone else's words (a saved page, a message). Two guards, each at the one
place its calls pass: `base.scrubbed_env` sets Claude Code's documented switches (`NO_FILE_MENTIONS_ENV`:
`CLAUDE_CODE_DISABLE_ATTACHMENTS`, `CLAUDE_CODE_DISABLE_FILE_MENTIONS`) on every child, so Sleep, Ask, a picture's call and
the research sessions (`harness_agent.session_env`, a paired computer's read included) are covered and the words go as
written; `cli_engines.full_prompt` puts a word joiner after each `@` for Cursor, OpenCode, Grok and Antigravity, which have
no switch, and `complete` takes it out of the reply, so a quote still matches its source word for word. Checked 2026-12-11
on the requests themselves: Claude Code 2.1.345 attaches without the switch and not with it; Codex 0.166, OpenCode 2.3 and
Antigravity 1.5 send a mention as plain text; Grok's published source attaches; Cursor's bundled tool adds only `--image`
files. An API engine has no such step. `test_local_file_mentions.py` runs the real Claude, Codex and Antigravity tools
where installed, against a server on this computer, so an update that changes this fails a test.

**No text runs a command either (G277, 2026-12-11).** Claude Code reads a prompt that starts with `/` (`/context`, `/init`)
as one of its own commands and runs it with no model call; there is no environment switch for that (checked 2.1.345). So
`--disable-slash-commands` rides every `claude -p` child (`agent_engine.PINNED_FLAGS`, `harness_agent.build_argv`, and
`base.guard_claude_print`, which `run_cli` and `run_cli_sync` apply to any other caller), and a text that starts with a
slash gets a newline first (`base.plain_slash`: the picture call's words, a research session's question, a plain stdin):
the flag alone makes the CLI answer "isn't available" and read nothing, which would be a lost question. Codex sends a
leading slash as words (0.166); Cursor, OpenCode, Grok and Antigravity lead with Cicada's own instructions, and
Antigravity has the same flag already. `test_slash_commands_off.py` runs the real Claude Code against a server on this
computer, so an update that changes this fails a test.

**The engine's own runtime is never a page.** The `claude -p` CLI still tells the model its cwd, platform and shell despite `--system-prompt` (probed 2.1.x; `--exclude-dynamic-system-prompt-sections` is ignored with it), so the extraction prompt says that is not conversation content and Stage 2 drops, with a text-free debug line, any entity named for `$CICADA_HOME` or a path under it (`agent_engine.is_runtime_path`; the scratch dir is one).

**The owner is never a page of a pronoun (G169).** One closed, language-aware list of self-reference spellings
(`owner_identity.SELF_REFERENCE_FORMS`: "User", "the user", "I", "me", "myself", "the person", "the owner",
"owner", "el usuario", "la usuaria", "usuario", "usuaria", "yo", "mí"; compared NFC, case-, outer-quote-,
trailing-punctuation- and spacing-insensitive) feeds both the resolver and the prompts' wording
(`self_reference_list`), so neither can name a form the other misses. A spelling is the person only when it is a
**speaker reference** — one qualified decision, `owner_identity.SelfReferences`: the name is a person or carries
no type (an edge or claim endpoint, a wikilink) **and** no non-person page, no typed non-person pending line
(`pending_store` — a company heard once is still that company when a later batch names it only as an endpoint), and
no non-person entity in this batch holds that exact name. So a company "Owner", a concept "I", a tool "Me", a company "Yo" keep their own facts,
edges, claims and held claims, while an old duplicate *person* page named "User" reserves nothing. Every step that
keys a name builds it from the same inputs: Stage 2 merges a speaker-reference entity into the `owner: true` page
under its name and type (speaker-reference aliases dropped; several such payloads union their key facts, links,
questions and aliases; each input's one effective summary — `summary`, else the legacy `description` — competes,
the longer is the summary, and every other distinct one is kept once as a key fact) and resolves speaker
endpoints to it; Sleep's claims (`claim_pipeline.subject_resolver`) and holds (`hold_page_less`'s `reserved`) and
Stage 5.5's wikilink `mentions` (`materialize_wikilink_edges(memory_path, extracted, settings)` — the same
`settings` owner tie-break when a bank holds two owner pages: `[[User]]`, `[[the
user|…]]`, `[[mí]]` → the owner page, never an old duplicate; the prose is never rewritten) agree. With no owner
page a speaker reference is dropped — never a page, a pending line or a "Who is User?" question. A link to the
owner page, or to a speaker reference, is **not** the promotion rule's link to a high-confidence page (everything
the person mentions is linked to them). Stage 1's prompt gains an owner block (`entity_extractor.owner_block`) and
the synthesis prompt an owner line (`conflict_resolver._owner_line`) naming the owner page's `name`, read once per
extraction (`owner_identity.owner_name`), so prose says the name, never "the user"; a bank without an owner page
keeps both prompts byte-identical. An older bank's `user` page is not migrated: speaker references stop feeding it,
and folding it in is the dedup merge (`dedup_sweep` / `entity_merge`, loser `user`, winner the owner page) behind
the person's explicit call — not built. Disclosed: a "User" Stage 1 types as a concept is not a speaker reference
and becomes its own page.

**Known limitations (G169, deferred — backlog):**
- *A later collision re-binds earlier wikilinks.* Stage 5.5 re-reads every page's prose each cycle under that
  cycle's decision. A page written when `[[Yo]]` meant the person gets `→ owner`; when a later batch introduces a
  company "Yo", the unchanged page also gains `→ yo`, and both `mentions` edges persist (the non-claim edge merge is
  additive). The fix is to bind a speaker wikilink to the owner when the prose is written (keeping its label), or to
  remember the resolved identity per page revision — never to reinterpret unchanged prose with later type evidence.
- *Synthesis dropped additive fields — fixed 2026-10-09.* The legacy synthesis body used to replace the page's, so
  the unioned key facts, links and open questions of a merged payload never reached the written page on that path.
  It now contributes only its Summary and new History lines (`entity_body.adopt_rewrite`); see *Off: the legacy
  rewrite keeps every item*.

### Placeholder people (2026-10-14)
A conversation often names someone only by role — "my partner", "my dad", "my old roommate". Stage 1 used to title
such a person after the owner ("<owner>'s partner"): measured on the owner's bank, 6 of 251 person pages, among the
most important people in the owner's life; one person split across "<owner>'s friend" (active) and "<owner>'s
partner" (archived), so a fresh session said the partner's name was not recorded; and the owner's name in titles
and ids (a portability bug). `api/services/role_people.py` is the one place that knows what a role-only name is:
- **The vocabulary is closed** (`parse`): a possessive of the owner (the owner page's name, its first word, its
  aliases, "the user's", "my", "mi", "… de <owner>") or "(unnamed)", over a list of relation words with a few
  qualifiers ("former", "replacement", "best") and a trailing "from …". A bare relation ("Partner") is read as one
  only on a page already marked `unnamed: true` — a bare word can be a real name ("Tia", "Mama"), and a name is never
  read as a relation. A name after the role ("friend Alice"), someone else's relation ("<owner>'s daughter's
  teacher") or any word outside the list is not a relation.
  **Singular** relations (partner, spouse, girlfriend, father, mother…) are held by one person; the rest, and any
  past relation ("former", "ex-"), are plural.
- **Stage 2 renames before anything keys a name** (`canonicalize`, first thing in `entity_resolver.resolve`, in
  place on the batch, so promotion, claims and wikilink edges all read the same names): a role-only *person* (a
  company "Partner" keeps its name) and any endpoint that says whose relation it is take the name of the one page
  holding that relation — the named page whose `owner_roles` holds a singular relation (the person said so), else the
  placeholder page for it — or, when none does, the relation's title ("Partner"; "Tia (unnamed)" when another page
  already has that name, so an aunt's mention never lands on a friend called Tia), marked `unnamed: true` with
  `owner_roles` for its page (`conflict_resolver.apply_changes` → `create_fields`). Promotion is unchanged: the renamed
  mentions are counted, parked and promoted as any name. A role-only person below the confidence bar no longer files
  "Who or what is Partner?" (its answer would become prose, not a name). Stage 1's owner block asks the model to
  name such a person "<Relation> (unnamed)" — a marked form; a bare "Partner" from the model stays an ordinary name
  (no mark, no question), because a bare word cannot be told from a name.
- **Stage 5.4 asks** (`ask_after_write`): after the pages are written, each unnamed person page the batch touched
  gets one inbox question, "What's the name of your partner?" (`features.md`), unless one is open or the person
  declined. It rides the cycle's commit like every question the cycle opens. **Only on the second conversation
  (owner 2026-11-24: "someone known only by a description is not asked about on a first mention, only once they come
  up again").** `ensure_question` is the one place a name question is written (Stage 5.4 and the repair script both go
  through it), and it writes nothing until the page rests on two distinct conversations (`role_people.heard_again`:
  the page's `source_episodes` counted by `promotion.conversation_keys`, as the 2+ rung counts them: a session and its
  notes are one, saves the person said nothing about are one together). What was said is kept exactly as before (the
  page or the held line, its title, its claims, the nickname rule); only the asking moved. A question already asked from
  one mention is retired by Sleep with nothing written (`inbox_tend` rule `name_once`, "Settled by Sleep", undoable; an
  undone one is the person's and Sleep never retires it again) and comes back, new, when they come up again. A person
  who declined, a question the person put off, one answered: unchanged. The same holds for every producer: a relation
  ("your partner") and a nickname ("What's <nickname>'s name?") alike; a meeting's unnamed voice (`meeting_speakers`,
  "Who was Speaker 1?") is another question and is not touched. Whether a thing said once is still found by its words
  (an agent asking about "the Portuguese guitar teacher" with no page, no question) is measured in
  `benchmarks/consolidation/findability.py` (2026-11-24); see `mcp.md`.
- **A nickname is the title only until a name is found** (ruling 41, owner 2026-10-27): Stage 1's "<nickname>
  (unnamed)" (no relation word) becomes a page titled by the nickname, `unnamed: true` + `nickname_title: true`, the
  nickname also an alias (`canonicalize`, `nickname_of`), asked "What's <nickname>'s name?" when it holds no relation.
  A name question Sleep finds answered only by a nickname (`inbox_tend._nickname`: the reader marks it one, or it is
  lowercase where the quote has capitals) titles the page by it as its own Sleep commit — the question stays open and
  follows the page, a nickname exactly one other person page answers to asks "Is <A> the same as <B>?", never a merge.
  A name — the person's inbox answer, or a settle that passes `written_as_name` — takes the title through `rename`,
  which keeps the nickname as an alias and drops `nickname_title`; that switch is never asked. The mark is how the page
  shows it is a nickname until a name arrives.
- **Stage 5.4b asks about one relation held twice** (`ask_exclusive`, 2026-10-27): a relation one person holds at a time
  (`EXCLUSIVE`: partner — partner, spouse, girlfriend, boyfriend, wife, husband, fiancé(e) and the Spanish words —,
  mother, father, stepmother, stepfather) held by two or more live person pages (`exclusive_holders`: `owner_roles`, a
  placeholder titled by it, or an open claim or edge between the page and the owner whose predicate names it exactly, as
  the repair reads evidence; a partner word reads the same from either side) raises "Is <A> the same as <B>?" once per
  pair when a page this batch touched is one of them (`ask_same`: subject and candidate by id, `fold_page`, so "merge"
  folds one page into the other). Never a merge without the person's answer; a pair they called different is never
  asked again. Nothing compared pages by the relation they hold before: one person under a name and under a nickname
  both "the owner's girlfriend" raised nothing.
- **The answer** names the page or folds it into the person of that name (`features.md`); after it, a later
  "<owner>'s partner" mention attaches to that named page, because the record says it holds the relation.
- **Never a merge on a guess.** Two people are merged only on the person's answer or on evidence on the record.
- **The repair** for an existing bank: `python -m api.scripts.repair_placeholder_people --bank <path>` (dry run:
  counts only) and `--apply` (one `cicada` commit, trigger `maintenance/placeholder-people`; refused while Sleep runs
  or holds the pages; a page another writer left dirty in git, or one a merge would touch, is skipped and counted —
  what is dirty is read once, before the run writes, so the run's own writes never count; a second run changes
  nothing). Each placeholder page **merges** into a named person only when its relation is singular and exactly one
  named person holds it on the record, and only on the bar Sleep's own fold has (`stated_holder`, 2026-12-25): an
  `owner_roles` entry, or an open claim whose quoted words of the person call them that; a claim or an edge alone still
  makes a second holder, never a merge. What counts as holding it: an open, non-event claim (no `valid_to`, not superseded)
  or a `graph_edges.yaml` edge whose predicate names **exactly** that relation: from the person to the owner "<head>",
  "<head>-of" or "is-<head>-of"; from the owner "has-<head>", or those forms for a symmetric relation ("partner-of").
  Any other token makes it another relation and no evidence: "father-in-law-of", "step-father-of",
  "business-partner-of", "former-partner-of". An `owner_roles` entry also counts; two holders is ambiguous and
  asked. A page whose bare title is a relation word but carries no `unnamed` mark ("Tia") is a name, never a
  placeholder. Every other placeholder is **retitled** by its relation (claims, edges and references follow
  the new id) and **asked**. The merge is `entity_merge.merge_entities`: claims with provenance, sources, history and
  every reference move, the loser's title is not kept as an alias (Stage 2 finds the person by `owner_roles`).
- **Disclosed:** a plural relation's placeholder ("Friend") still gathers every unnamed friend's role-only mentions,
  as "<owner>'s friend" did; the question shows the page's own summary so the person can tell which one, and naming
  it moves those mentions to that person. A relation word outside the list stays a page of its own, as before.
  Claim *text* written before a rename keeps the old title (it is the record of what was said); ids and links move.

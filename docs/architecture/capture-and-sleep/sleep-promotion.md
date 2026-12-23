<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: sensitive text, questions and new pages

### What may be sensitive (G235, ruling 60, 2026-11-04)

`episode_scrub` replaces secret shapes before anything is stored and is permanent, so it stays narrow. `sensitive_text`
finds what ordinary wording gets past it and changes nothing: `Hit(kind, start, end, sure)`, never the words and never a
hash of them. Pure and engine-free. Kinds, the reading per speaker, and the measured figures are on G235. Kind `seed`
(2026-12-08, `DETECTOR_VERSION` 2): twelve to thirty words in a row from one BIP-39 list (`api/data/bip39`, English and
Spanish, sha256 checked by a test, matched without accents), across lines when numbered or bulleted, mostly different
words, never the specification's one-byte test vectors; sure on an aligned window's checksum or a recovery word on its
lines or the two before; an agent's reply or a code fence only on the checksum. **A login typed to an agent**
(2026-12-22, `DETECTOR_VERSION` 3, `typed_login`): the value after or before the word, beside an email or a username, on the
line under one, or alone in answer to an agent that asked for a password, in a coding session too. A name with a number
("iPhone17", "sha256", "PR1551") is never one. A word with no digit counts only beside an email, and is reported, not held.

- **One door to every engine (`sensitive_hold`, inside `providers.resolve_llm_fn`).** Every callable the resolver returns
  masks the messages first, on every engine and for every job: Stage 1, a reply note, a question's evidence, a web lookup,
  a saved reason, a page rewrite, Ask's own model; a hosted embedding model goes through `hold_texts`.
  `test_sensitive_hold` fails on any other way to reach a model. **By value, not offset:** every confident hit on record
  in the bank, minus what the person left, wherever the same value stands, spelled as JSON spells it, a long number whatever
  separates its groups, and a value a length limit cut in half. A value that could be an ordinary word or a short number
  (`distinctive`) only on a line that speaks of a secret; so does a token more than three other conversations hold
  (`Guarded`, `RARE_CONVERSATIONS`): one line calling `gpt-4o` a password never masks it in every prompt. The prompt is also read by itself as a coding session is read,
  for words no conversation holds yet. In memory it keeps per-file offsets keyed on the file's stamp and re-reads the few
  files with a hit, and which conversations hold each value by digest; nothing stores a value. Masking that raises closes
  that text (a mark alone, when it holds a value or a hit or cannot be checked); not being able to read the bank costs only the
  bank-wide half, since every model call would otherwise stop on one bad file. A cold first look (at launch, off the loop) costs about 22 s on 75 MB of talk
  about logins, 12 ms after. **What it does not cover, on purpose:** an agent the person talks to reads the record as
  stored until they remove it (recall, `cicada_sources`, the sources Ask cites), on their own ask, once Sleep has checked it.
- **What Sleep has not checked reaches no agent either (`sensitive_hold.for_agent`, ruling 125, 2026-12-22).** Until Sleep reads a
  conversation nobody has told the person what it holds, so the finished answer of every door to an agent passes one
  function: the stdio server's own run and primer, the tool door (`POST /tools/call`), the remote connector (MCP and
  `/v1`), the note beside a message or at a session's start, `GET /handshake`, and the command line in an agent's shell
  (`AGENT_DOORS`). It holds back, by value as above, the confident hits of unchecked conversations alone: `processed` is not
  true, or an agent or a parser retired it (`processed_by` other than `sleep`). Text, `data` and segments alike, and a value
  an excerpt cut at either end. The unasked note keeps its stricter bar (`may_volunteer`).
  **What an agent can still see:** a password or number in a conversation Sleep has read and flagged, shown as written when
  the agent asks, until the person chooses Remove (ruling 60); and, read or not, an unsure hit such as a password of letters
  only. The person's app, phone and own terminal always show their words.
  **With capture's own check (`typed_login`):** a login handed over to an agent is taken out before it is stored, for good, so
  there is nothing left to hold; a value its narrower bar leaves in is held here until Sleep has read it, whenever Sleep's
  detector is sure of it. A bank that cannot be read: the text is read by itself, closed; a note not checked
  before the hook's client stops waiting (`HOLD_NOTE_BY_S`) is not sent. Whether a token is common is asked of the word index, so no answer waits for
  the bank to be read. `test_agent_hold` sweeps every tool at each door with an unread and a read conversation, and fails
  on a new caller of a tool body that is not a named door.
- **Stage 1's own send** (`sensitive_flags.Guard`, shared with the quick read) records what the read holds and masks the
  same values by offset, so a confident hit reaches the model as `[held back: <kind>]` on the chunk's copy only: `content`,
  its `revision` and every span stay on the stored body. An unsure one is read.
- **What the model answers is cleaned either way** (`Guard.clean`, after the spans are located): a value becomes
  `[removed]`, and a name, a link's end or a value that WAS one is dropped. `sweep_written` passes over the batch's dirty
  pages before `_finalize`, by structure. After a removal the door no longer knows the value, so a revision's removed text
  is masked against the passage it became (`masked_for_engine`, `masked_against`), and a conversation's title on its way
  to an agent's primer or continuation goes through `title_for_others` (a capture's title is its first line).
- **A title shows no value, wherever it is drawn** (`sensitive_titles.title_shown`, 2026-12-08). A capture's title is its
  first line, so it can hold the value. Every list, Find, the notch, the Sleep page, a page's sources and citations, the
  inbox's "where it came up", Recently Deleted, the phone (`/capture/mine`), `cicada_pending` and the header of
  `cicada_sources`, the timeline and Ask's conversations read it through this one helper: the value dotted out
  (`•••`), and what a title cut by its length kept of one too (the detector asked of the place the cut stands, completed;
  a long number or an IBAN's opening; in the person's own title that speaks of a secret, a token with a digit or what
  follows `=`/`:`; a cut word that begins a word describing passwords shows). Read from the title alone, as the record
  says whose words it is, so a list reads no body: a save's title is a page's words, never read; a kind the person left
  shows. The word index (schema 14) and the vector passages' metadata store the dotted title, so a value is not found
  by its title and the conversation still is by its other words; opened, the record is whole (ruling 60). A list's
  preview line (the Sleep queue's first characters, a chat's last line) goes through it too. Guarded by
  `test_sensitive_titles`, which plants values in titles alone on the demo bank and sweeps every GET route, Find and
  every MCP read for them. Not changed: an entity page's name (Sleep's names are cleaned at Stage 1; a media page's is a
  save's) and Find's body snippets, the record read on request.
- **The record** is the episode's `sensitive` frontmatter: `read: [{engine, at, kinds, held?}]` written before the send,
  under `episode_lock`, frontmatter only; `engine` omitted rather than guessed; `kept: {kind: n}`; `removed: {kinds, at,
  pending?}`. Kinds, counts, labels and dates only. A kind the person left (`kept`) is neither held back nor stripped on a
  later read, so a wrong alarm stops costing its word.
- **The review** (`sync_review`, an engine-free tail step before any poll's `git add -A`, a path-scoped `cicada` commit,
  trigger `sleep/sensitive-review`): ONE inbox item, kind `sensitive`, one row per conversation, each checked against the
  body as it is now. `sweep_read` finds conversations already read, once per `DETECTOR_VERSION`, kept outside every bank
  (`$CICADA_HOME/sensitive_sweep/`); it writes nothing on an episode and never runs in a demo bank.
- **Remove** (`remove_rows`, the person's act), in an order that leaves the value findable and the row standing wherever
  it stops. **First the older version is committed** with no author (`Older version kept before a removal`, a conversation
  still waiting has no other copy), and checked against `HEAD`; no commit, or no repository, refuses with nothing changed.
  **Each row's reach is decided before any is written** (`_reach`): only a confident, distinctive value that at most three
  other conversations and six other files hold travels. An unsure one, an ordinary word or a common token never leaves its
  conversation and the lines or claims that speak of a secret in a file naming that conversation by its whole id.
  **Then every file a value may leave**, one atomic replace each (`sensitive_purge`, by what the file is: frontmatter, YAML
  and JSON loaded, walked and dumped; a claim fence written by its one encoder; a wikilink that held it becomes the mark
  alone; a key or id field left; a file that does not parse left and counted; a field whose name says it is a secret,
  `password: <word>`, `wifiPassword`, `contraseña`, speaks of one as its line would, so a common word leaves it in a tied
  file: `sensitive_text.key_names_a_secret`, also on the conversation's own strings). Every text store in the bank is walked:
  pages, ledgers, hubs, backlog, inbox, nudges, clarifications, `pending_entities.jsonl`, `_index.md`. Then **every other
  conversation holding a value that travels**, in its words or beside them, through the same revision path (only beside them:
  the strings are cleaned and Sleep has nothing new to read). **The body last**: `[removed: <kind>]`
  wherever the value stands in it, sidecar `offset` and `reply_to` moved, title and strings beside it cleaned, a `revised`
  record, requeued, `removed.pending`. **A common word is guarded:** it leaves only where it was called a secret, and a
  tied file's line or claim that speaks of one; a page with no tie to the conversation keeps it. Only a value that travels
  has its exact token as its own tie. One failure stops that conversation only: pages done stay done, the row stays, doing it again
  finishes. One commit as `user`. The word index is rebuilt on a new file (`rebuild_fresh`: a dropped table's bytes stay
  readable in the old one); the conversation's vector passages and any holding a distinctive value are deleted
  (`forget_passages`, `secure_delete`); `_state.md` is rebuilt and commits alone. `build` sees a pending removal: nothing to
  read when the removal is all that changed (`same_after_removal` asks the two texts, so a conversation that only repeated
  a value qualifies), and it closes even on a transcript, whose revisions otherwise close nothing. **Git history keeps the
  older version and is never rewritten; the source still holds it; what an engine read cannot be unread.**
- **The words stay out.** `episode_staging` and `transcript_capture.write_session` take them out of what a source re-sends
  before hashing, so an unchanged source hashes unchanged and a changed one never brings them back; `reapply_waiting`
  catches any other writer just before a batch reads. Only the kinds the person removed, and any other line holding a value
  the same source states. **Limit:** no value is stored, so a conversation that only repeated a value flagged elsewhere
  cannot recognise it if its own source sends the words again.
- **`scripts/sensitive_census.py`** counts what the detector would flag on a bank, and **`scripts/sensitive_removal.py`**
  lists what Remove would touch per row (other conversations, files, tokens that stay) and its plan stamp, and `--apply --plan <stamp>` removes exactly that through
  `POST /sensitive/remove`. Neither prints a value, a title or a path.

### What Sleep asks (G239)
A question is worth the person's attention only when they alone can answer it and the answer changes something. Everything
else stays a mention in the index (`pending_store`), never lost, and comes back if it is named again.

- **"Who or what is <name>?" is the model's call (`ask_person`).** Stage 1 reads the whole conversation and says, in one
  clause, what rests on the answer: the entity's optional `ask_person`, kept as the item's `why_asked` and shown as the
  card's reason. `entity_resolver`'s `ask` raises the question on that alone, for a name held below the bar or a new page.
  It used to be raised on a low extraction confidence (below 0.5, 0.3 when absent), which measures certainty about a name's
  attributes and only ever fired for a first mention: a name with a lease resting on it reads confidently and was never
  asked, and a stray first name read as unsure and always was.
- **A question asked on purpose stays with the person:** `why_asked` keeps it out of `in_passing` (`passing_rule`), out of
  a web lookup (`web_settle.classify`, `person_context`), since the model read it as nothing public could answer, and out of
  the organic close (`check_organic_resolution`), since a confident later mention says nothing about the stake. The person's
  answer closes it, or their own located words (`inbox_tend`, ruling 29). A stake said on a question already open is added to
  that card (`ClarificationManager.create`).
- **Ruling 65 (owner 2026-11-05):** a question rests on the model's stake, and a thing still in motion that will matter later is one (an ongoing project whose owner or status is left unclear); a list of names with nothing depending on them is not. A stake on an existing page raises its question under the page's name, never on the owner's page; `ClarificationManager.create` keeps one open per name. An answered question leaves no record, so a later stake on that page can ask again. A public thing with `ask_person` is never looked up, a narrow exception to ruling 27.
- **Two people with nothing tying their names (ruling 65 c):** being named together is evidence they are two. The judge's UNSURE (no lead of its own) on names sharing no spelling, word or close spelling, on no alias, asks only on a line naming both, and the judge is told to say UNSURE only when what is said suggests one person (`pair_evidence.names_tied`, `lines_naming_both`, reason `names_unrelated`). Older questions are not retired by this.
- **"Is A the same as B?" takes a reason on the record.** The judge's UNSURE (`_UNSURE_GUIDELINE`, both prompts) is told it
  puts a question in front of the person, and that names which look alike or little to go on are DIFFERENT: two entries,
  nothing lost, a later conversation can join them. It used to be told "if you are hesitating, return UNSURE", on leads that
  need only a shared word or one edit of spelling. `pair_evidence`'s "a conversation naming both" then passed on a note
  listing two people, which is evidence they are two. So the judge now reads those lines too
  (`_with_said_together`: B's conversations of this batch, the lines naming both, at most two): "A has the keys, not B"
  separates them, and "might be the same" gives the reason.
- **What a Sleep on a key does with a public thing.** A key on a model with a price row runs the ordinary public-thing
  lookup (`web_lookup.engine_for`, `metered`): at most 8 questions a run, about 1¢ a search plus its tokens, against the
  person's limit (ruling 63 (i)). The settling step and a tracked source's read stay plan-only (`_plan_only`, `metered_only`):
  those questions wait, are looked at again each run, and never settle on a key. A key with no price row or another
  provider answers `no_search_tool` or `search_unreported`, so every public question waits. Not raising a question that
  needs none is what stops both piles; rulings 27, 44 and 54 are unchanged.

### Entity promotion
Entities are NOT extracted from every mention — that pollutes the graph. First mention stays in the
vector index only; promotion needs **2+ separate conversations**, OR substantive discussion (>3
exchanges) in one, OR an explicit link to an existing high-confidence entity.

**A memory pasted from another AI app makes pages, quietly (owner 2026-12-03, the onboarding rehearsal's D1).** One
import is one episode, so under the 2+ rule the people and projects it names were all held. Now a name that heads a
`## person:` or `## project:` section of an AI-memory import gets its page (`memory_import.heads_section`, a rung of
Stage 2's promotion rule; a person section only for a person, a project section for anything else, so ruling 56
still makes no project), and an AI-memory import is import evidence (`quiet_pages`), so the page stays quiet until
the person mentions it, as an imported book does (ruling 64). A name only inside a fact line still waits.

**A name nobody said is a label (G148, 2026-11-25; `coined_names`).** Stage 1 returns each thing with a name it wrote; on a real bank 107 of 185 "same as?" questions named a thing no text of the conversation says (`name_revisit.unsaid` retires such a question). `coined_names.said_in` is the one reading of where a name is (`person`, `others`, `nowhere`, by the turn's author, `evidence.locate` then the folded whole-word check, never fuzzy) and `coined` applies it to a Stage 1 entity: a concept or project whose name and every alias no text says, the owner's name and the source note counting as said, the names being exactly the set the promotion rung counts by (`promotion.name_variants`: the name, the name with a trailing "(...)" removed, each alias; so a name the rung counts as said is never a label), never an entity that carries an `application_birth` (ruling 42) or a book the person said a status of (ruling 61, the caller's `book_said` mark). One `Reading` per episode folds and tokenises the conversation once for every entity and alias (`question_revisit.Words`). Stage 1 stamps `coined` from the text (never the model's to say) and drops the entity's `ask_person`; Stage 2 pops the stamp and, when every conversation of the batch that gave the name only described it, leaves the one-conversation rungs (a link to a page, substantive talk) closed: the name is held below the bar with what was said and its claims' evidence, and a conversation that says it, or a second one that gives it, promotes it by the ordinary rule. Nothing is renamed, dropped or moved, so recall and Ask find the description in the conversation as before. `benchmarks/consolidation/coined_labels.py` measures the birth (Stage 1 alone) and the fate (one real Sleep) on invented stories; `coined_bank.py --bank <path>` prints counts only for a real bank's held lines, pages and open questions and writes nothing.

**What was said about a thing nobody named lands on the page the conversation says it is about (G148, 2026-11-25; `described_landing`).** A held line whose name no conversation says (a label) keeps its claims forever, since 1,350 of 1,351 on a real bank cite one conversation. **A rule in code alone landed nothing on a real memory** (dry run on that bank: 953 claims looked at, 0 would land; of the 341 that cleared the turn, span and located-words gates only 22 sat in a sentence naming exactly one eligible page, and the last gate, the label's words beside the page's name, turned every one of those away, as it must: a label is words nobody said that way), so the placement is a read: **code before, the engine's main model, code after.** *Before the read (code):* the line is a label (a concept or project whose name and aliases no text of any conversation it cites says, `coined_names.said_in` is `nowhere` in every one); the label was the claim's subject, the claim is open and not an event; its located span is current (`source_spans.Source.status`) and inside a turn the person's own (`promotion.person_kinds`: a meeting's named speaker, never an assistant, an agent note or a saved page); and the SAME conversation names at least one candidate page in a turn of the person's: a live **project**, never the owner's, a tool's, a concept's, a person's, a company's or one the person said the mention is not (`apart`), by title or alias, located by `evidence.locate` (whole word, never fuzzy), a name only one page bears. **Only a project is a page a fact lands on** (dry run on the owner's bank, 310 claims reached the reader, 33 would land on 17 pages, each judged against its sentence: on a project page 17 of 17 right, on a tool page 2 right and 4 doubtful (a thing built with the tool, an account of theirs in it), on a concept page 3 right and 7 wrong (a specific thing of the person's on the page of a general notion that shares a word with it)); a conversation that names only tools and concepts leaves the claim held, counted `named_pages_not_projects`, before any read. No candidate: the claim stays held. *The read:* one call per line and conversation (at most 6 claims) shows the claims, each one's turn, the 3 turns before and 2 after each (bounded to 9,000 characters) and the candidates (at most 6, nearest the claim first) each with its name and a one-line summary; the model answers which ONE candidate each fact is about (the thing or a part of it) or none, with the sentence it copied from a person's turn. It reads twice: the second time in the reverse candidate order, only the claims the first named, told to look for the reason the fact is about something else or nothing on the list. Both must name the same candidate; each copied sentence (at most 240 characters) must locate exactly, never fuzzy, in a person's turn inside the shown window; the claim's own other end is never the page. A disagreement, "none", an unusable reply or an unlocated sentence leaves the claim held; a "no" is remembered per claim (a hash of the claim, window and candidates, under a hashed key, outside every bank) until one changes, while a failed call, an unusable reply and an unlocated sentence say nothing and are read again. A relation ("the landlord of <Page>", "<Page>'s accountant"), the person's own life and a tool used with the page are the reader's to refuse. *After the read (code):* `land_page` writes the claim on the page with its id, predicate, object, own evidence span, source conversation, observer, trust and dates unchanged and the subject re-keyed to the page, plus the copied sentence as one more evidence span; its text keeps the label's own words and says `(a part of <Page>)` when both readings said a part, `(about <Page> itself)` when both said the label is the page in other words, and nothing when they did not say the same (the weaker wording, never a refusal), so a located span backs every word and no model wrote one; a page that already says it (same predicate and object, or any open value of a single-valued predicate) is left alone and the fact stays held. The page's `source_episodes` and `last_referenced` are NOT moved (the conversation is no new mention); the line loses only the landed claims (`pending_store.drop_released`) and is closed only when it holds no claim, fact, link, question, summary or description. One page, one run, one record `inbox/settled/land-NNN.md` (group `sleep`, rule `land_described`, the copied sentences as spans with their claim ids, the held claims and the landed ones) and one `cicada` commit of exactly its paths; `undo` (`POST /inbox/settled/land-NNN/undo`) removes the claims only while each is as written (its identity, words, evidence spans and still open; the confidence, decay stamps and sessions Sleep keeps moving every night are not a change, so the undo is not refused after the next Sleep), puts them back on their line and marks the page `apart` for the mention. Before anything is written it checks that every claim has a held line with room (a line promotion or a take released refuses it, 409, never a fact written nowhere) and afterwards that the held count is whole, else every path goes back. A page's one landing never takes two values of one single-valued predicate (checked against the claims accepted earlier in the same call), and a failed commit puts back the page, its claims ledger (a file the write created is removed), the held lines and the record; the commit is authored `cicada` with the engine as its trailer. Where it runs: Sleep's tail after the question revisit, once per drain, at most 25 groups of conversations had in the last three days and 25 older ones, the groups whose candidates are read most first (`page_reads`). Out of scope: renaming labels, key facts, persons. Cost: two calls a group when a reading names a candidate, one when it says none; on the battery 1.1 calls a claim (49-50 calls for 44 claims, every claim alone in its group), and one call a reading for several claims gave the same answers as one claim a call at half the calls. **Measured** (`benchmarks/consolidation/described_landing.py`, invented names, 50 claims in 46 cases: 17 must land, 33 must stay held, 16 of them refused by the code (a tool or a concept page included) and 17 by the reader): a reader rigged to always name the same candidate (first or last by name) lands 0 of the 16 and all 17 of the reader-only traps, the honest size of what rests on the reader; always none lands none; haiku on the plan 14 right, 1 wrong, 3 missed, 32 rightly left. The dry run `benchmarks/consolidation/described_landing_bank.py --read --eyes FILE` writes nothing to the bank, prints one line of ids per claim that would land, is resumable (`--max-reads`, `--cache`), and writes the words (the claim, the copied sentence, the label, the page; a sample of 40 held claims with the reason) only to a file the owner names outside the repository.

**Saves alone make no page and no mention (G245, owner 2026-11-24, ruling 80; `promotion`, `episode_time`, `quiet_pages`,
`media_ingestor.inject_media_edges`).** "If I save it, it already has a reason" means a save is read (Track 1); this is what
keeps a pile of them from becoming a pile of pages. A save **with no words of the person's** is one with none of
`history_index.PERSON_KEYS` (`has_note`, `saved_why`, `saved_why_earlier`, `readable_by_folder`: a reason, a why-answer, a
note, a folder reason; `saved_reading.no_words_of_his`, read from the record alone so the card, Sleep and the 2+ rule agree
and a feed item keeps ruling 39's own rule). Talking about a save (`read_asked`) is a conversation of its own, never words
in the save.
- **One source for the 2+ rung.** `promotion.conversation_keys` gives every such save the one key `promotion.SAVES_KEY`:
  two saves naming one thing, or fifty, make no page; one save plus one conversation do, and the page keeps both sources. A
  save carrying the person's own reason, note, why-answer or folder reason keeps its own key and counts as a conversation
  **for what his words name**: his reason on a post is about that post, so for a name only the post's text carries it still
  counts with the other saves (`promotion.conversation_keys(..., names)`: the page's name and aliases, tested against his own
  sections folded and with punctuation collapsed; the four promotion sites in `entity_resolver` pass them; `Saves.of` / `all_of`
  and the held-name checks take them the same way, `promotion.labels`). A caller with no name keeps the old key.
  No other rung can fire from a save alone: `substantive` needs the person's own exchanges (a save yields none outside
  their sections) and a link only counts from a relationship located in their words (`person_said`).
- **No mention.** `episode_time.counts_as_activity` is false for such a save (the bank-wide `untimed_ids`, the card's
  `untimed_among`, whose one awk pass and line reader now read `episode_time._KEYS`, and Stage 1's `untimed` agree). A page it
  creates starts its silence clock the day Cicada learned it (`decayed_through`, no `last_referenced`), a page it names keeps
  its last mention, status and confidence, and it is no week, no said-day and no conversation for decay. Its claims are still
  dated by the post's own day (`valid_from`). **Chosen, not built (plan 1.2):** "touch a page that has other sources at the
  post's day, at most once a day" is not implemented: the update path ties a mention to the decay watermark (`learned_on`,
  `decayed_through`, the read-late mark), so a half-touch would desynchronise them, and a stream of strangers' posts would
  keep a page alive. The rail line "a save is no mention" is the simpler and safer reading; revisit on a measured loss.
- **Quiet.** A page whose only evidence is saves is quiet (`quiet_pages`, derived); a tab group holds no page link, so
  `episode_kind` now calls `source: tab-group` an import too, which makes its page quiet and keeps a group out of the
  conversation rungs (Contacts card, connection) that asked for one. **A saved post that earned its page (G246,
  `saved_posts`, behind `HIDE_POSTS`, off) is not dimmed and the inbox may ask about it** (`quiet_pages.page_is_dimmed`: the
  node's `quiet`, the card's and the inbox's); the mention readers keep `page_is_quiet`, so a note he gave a post still never
  counts as a conversation that lit its page. A list's own page (`media.kind: list`) is never quiet.
- **A link from a save's page** (`inject_media_edges`, amends ruling 56 for this edge only): the media page's `about` edge to a
  page Sleep resolved from the save is made only where the save's own text states that page in full, its exact title or an
  alias as whole words (`saved_reading.named_in_full`; never a first name, the link's address, or a name under three
  characters), at most five per save, in the order the text names them. Any other episode a media page rests on (a
  conversation about the link) keeps the rule it had.

**A skill takes two conversations by either door (G239, ruling 65).** A note's lines are all the person's own, so a
phrase Stage 1 typed `skill` and linked to any page got one from a single note. A Stage-1 skill now waits in the index until
a second conversation names it; the one-conversation rungs do not apply to it. Stage 4 keeps `skill_hold`, and its prompt
now asks for what an agent could follow to work the way this person does: "relationship patterns" (what comes up together)
wrote "<x> as the hub for <y>" pages, grounded on any two notes naming one of their pages. Stage 1 is told a name is a name,
and that what someone does, said as a phrase, is a fact on whoever does it.

**Sleep never makes a project (ruling 56, 2026-11-04, amends ruling 36 D4; `api/services/project_birth.py`).** A project
starts only from the person or an agent on their ask (`project_ownership`). A `project` mention with no page takes the
fallback path below, and Stage 5 turns any `project` create into the concept, whatever a merged payload says. What Stage 1
reads is a **signal**, recorded as `born` and never acted on: it computes, on the conversation it read (no model), a
`project_birth` record and drops any the model's JSON carried. The person's own words clear the promotion bar, a
repository alone never does:
- **repo** — the episode is a harness session the hook observed in a git checkout (`workspace_identity` with a
  `family_hash`, bound to the stored `project_dir` by its `cwd_hash`; G110 D2), and the mention's name or an alias,
  folded (case, accents, punctuation), is the checkout's folder name: the last component of `project_dir`, or the one
  before a `.worktrees`/`worktrees` folder. Read from the two stored strings only — the backend never opens, stats or
  runs git in the path. **The remote, hashed (ruling 22 D2a, 2026-10-29):** when the hook's observation carries
  `remote_hash` (its origin URL normalised and salted per install; the URL never reaches the backend), the birth
  records it as `born.repo.remote`. A remote proves the same repository, **not the same project** (a template
  cloned under a new name, a fork whose origin is the upstream). Stage 2 finds the one project page whose repository
  has that remote — its own `born.repo.remote`, or, for a page born before the remote was read, a remote a later
  session in its `born.repo.family` carried (`project_birth.remote_sessions`, the cached frontmatter index). Only a
  repository's CURRENT remote counts (the one on its latest session, `project_birth.current_remotes`): a project
  re-pointed from a template to its own repository no longer answers to the template. It joins that page before the
  judge only when the page's repository points at the remote now AND the new folder's name, folded, is the page's
  repository name (the same repository moved or cloned again). A different name — a rename, or a template reused
  for a new project, even after the old checkout went quiet — or a remote the page only once had brings the page to
  the judge as a candidate (the W2 precedent) with a note that both share an origin, and its "different" stands
  (`entity_resolver._same_repository_candidate`; two pages on one remote join neither; a pair the person said were
  different is never joined). Project activity and conversation ties never follow a shared remote by itself, Cicada's own `how: origin` link
  included; only a repository the person or a trusted agent named on the project ties by its remote (ruling 56,
  `github_repos.named_urls`)
  (`_Bank.page_repo_families`): they follow the page's judged identity — its born family and a checkout whose folder
  name folds to one of the page's names or aliases. A rename the judge called the same is merged with the new name
  as an alias, so its sessions count; a reused template judged different lends the page nothing. A page born before ruling 22 D2a whose repository was renamed before any later session
  in the old folder carried the remote is not recognised — nothing is rewritten to recover it.
- **words** — one sentence of a person's own turn (`user`, or a meeting `speaker`) names it within five words of
  *project* (or *proyecto*, *projet*, *Projekt*, *progetto*, *projeto*, plurals), inside one clause (no comma, colon,
  semicolon or parenthesis between them — except one colon after the project word's clause that introduces the name,
  "New project with Teo: fernpost", W3 2026-10-22), outside a recorded gap; kept as a span `{start, end, hash, kind}` into the
  episode, never a copy (G118). A name that itself contains "project" does not call itself one.
Stage 2 promotes a `project` exactly when one of the batch's extractions of that name carries a record (the oldest
conversation's wins); everything else is never a project page.
**The fallback page (owner 2026-10-23, amends D4; `entity_resolver._settle_unborn`).** A project mention with no record
and no match is decided after the per-name loop, so the thing shows in the app without breaking D4. Each such name is
weighed by the judge — never by an alias alone — against what it may already be: the project pages on disk and born this
batch, the fallback pages, this batch's other unborn names and the project lines an earlier batch parked
(`_unborn_candidates`: what shares a conversation first, then a word or alias, then the rest, latest first, at most 12;
a pair sharing no word gets a note saying that is no lead either way). "Same" as a page makes it that page's update; the
names judged the same as each other form one group, and **the ordinary rule is read over the group**: 2+ conversations
between its names, or one name substantive or linked on its own. A group over the bar gets ONE page under the name heard
in the most conversations, the other spellings as aliases, every member's pending line and held claims folded in, typed
`concept` — the closed set's general type, the only one of the ten that holds an endeavour that is not a person,
organisation, place, tool, skill or folder — and marked `proposed_type: project`. A group below the bar is held, each
name on its own line, as before. "Unsure" against a page holds the name (never a second page beside it) and asks the
person only when the two share a word or a conversation — the first newuser run asked "Is Epoxy & fiberglass workshop
the same as Cedar-strip canoe?", a pair with no lead, which is no question for a stranger. A later mention judged the
same as a fallback page lands on it (`_candidate_types` lets a project mention meet the page at the judge) and stays a
concept; one that carries a signal rides to Stage 5, which records it as `born` once (`project_birth.note_signal`). Only
the person or an agent on their ask makes **the same page** the project (`project_birth.start_page`, which keeps that
`born`, so the page's repository still ties its sessions). Every project mention with no match is weighed against every
project and fallback page (`_settle_unborn`: aliases count, no shared word needed, the judge decides, a rejected pair
never brought), so "Canoe restoration" lands on a page named "Hull build project" that lists "Canoe" instead of minting
one beside it (review of #441).
"A project" is the type the create will write (`_written_type`: a sibling's `project` overrides a `concept` when the
payloads merge), never only the chosen mention's (W4). A project mention with no match whose recorded alias names
exactly one project page — on disk, else born this batch — brings that page to the judge (W2): "same" makes it the
page's update, "unsure" asks the person, "different" or a pair the person rejected leaves it a held mention. An alias
brings its page to the judge, never a decision (owner 2026-10-08).
**The duplicate judge on questions already asked speaks the same vocabulary (G21, 2026-12-06; `inbox_tend.judge_merge`).**
Sleep's tend (move 2) reads an open "same as?" with both pages, entry A the page asked about, entry B the name: `same`,
`different`, `related` with a relation (`entity_relations.PROMPT_LINES`, the one list), or `unsure`. Before, told only that
a part is "different", the small judge read a feature beside its product, a version beside its line or a stage beside its
project as `unsure` and named the relation in its own reason; on a copy of the owner's bank (real values redacted) 111 of
133 judged same-as questions stayed open that way, two parts came back `same` and were joined, and the 42 that paired two
types (a project name beside a concept page) were never read at all (`judgement`). Now: `same` ≥ 0.9 joins
(`judged_same`), never across two types and never a held name onto an archived or dropped page; `different` ≥ 0.9 keeps
them apart (`judged_different`); two PAGES `related` ≥ 0.9 are kept apart the same way (`judged_related`); a name with NO
page read as two things (related or different, ≥ 0.6), and read so again by a second, sceptical read that looks for why
they are one thing, is **retired with nothing written** (`judged_two`): no join, no "different" stored, the held lines as
they were, so its next mention still meets Stage 2's judge and, for a part, its confirmed landing (`_settle_unborn`,
`part_landing`). Two reads are the alias tending's standard. A relation the names contradict (`plausible`) is unsure; the
settled answer names no direction ("Not the same as <A>"), because the small judge reads "part of" backwards often enough
to state it wrongly; its reason line stays on the record. An undo brings the question back and Sleep never settles it
again. What it found unclear, or where the two reads disagreed, is remembered (G113) until a page changes or 30 days pass.

**Related is not the same (owner 2026-10-29, G21; `entity_relations`).** The judge answers `same`, `different`,
`unsure` — or `related` with a `relation` of B (the name) to A (the page): `part_of`, `has_part`, `made_by`, `makes`,
`alternative_to`, `version_of`, `has_version` (both prompts, both structured-output schemas). A part, a product, an
alternative or a version is never `same` and never `unsure`; two people are never related (a person's `related` reads
as `different`). A related verdict is no match and no question: the name goes on by the usual rule, and Stage 2 returns
the relation (`resolve(...)["relations"]`) as a Stage-1-shaped relationship that Stage 5.56 writes as ONE claim on A's
page — `includes`, `part-of`, `creates`, `made-by`, `alternative-to`, `has-version` or `is-a`, B its object by id (or
its slug while it waits, never a held endpoint), observer `agent`, origin `sleep`, `epistemic: abductive` (an
inference, never a stated fact), evidence the conversation as `reasoning`. **One pair is never both** (review of #545):
a pair the batch asks about or holds as possibly the same — `_never_cleared`'s close spelling with a shared alias
included — writes no relation. **A direction guard** (`entity_relations.plausible`, no model): when one name carries the
other's whole name ("<x> Head", "<x> Cloud" beside "<x>"), the longer is never the line, whole or maker of the shorter —
a relation saying so is dropped (no claim, no question), here, in a landing and in a check's answer. **A part of a project lands on it** (`_settle_unborn`, only when nothing came back `same` or `unsure` — unsure about one page holds and asks, whatever another page read as): a project name with no birth the judge calls a part,
feature, stage, task or pull request of a page is that page's mention, as the owner's canoe rule says ("a canoe, its
hull, the hull build — is one thing"), its own other names never the page's aliases — never "Is <feature> the same as
<project>?", never a page competing with it (measured 2026-10-29 on a copy of the owner's bank: 74 of 160 open
duplicate questions were a project name with no birth asked against a page). **A part lands only after a second reading (2026-11-24, G148; `part_landing`):** one `part_of` answer from the small pair judge is no longer enough. Measured by replaying that judge's own call on stored inputs: a kitchen renovation said to be "a separate job with its own budget" was called a part of the person's flat renovation in another city in 7 of 8 replays when it was weighed beside another page, and in 8 of 8 once Stage 1's one-line summary of it had lost the words "separate job" — the small model reads what such a part usually belongs to, not what the words tie it to, and its summary of the part drops whose house, which town, its own budget; the engine's main model read the same inputs and called none of them a part (0 of 12). So before a name lands on the page it was called a part of, the engine's main model (the same engine's main tier, as the same-name review's second look) reads the part's own conversations beside the page and answers `part` or `no`. Only `part` lands it. Any other answer, an unreadable one or a model that fails leaves the name its own — held or born by the usual promotion rule — and the judge's cached verdict reads `different`, so no `includes` claim is written on that page for a pair the second reading refused. It runs only for a name the judge already called a part of a page (`_part_confirmed`), never on every name; a part verdict beside a `same` or `unsure` match is scrubbed the same way (never landed, but no `includes` claim for a part nobody confirmed). Measured on the plan: the reading accepted 0 of 30 asks about a wrong whole and 24 of 30 about a right one (the six it refused included a hull judged a part of a canoe whose conversations the bench had dated a year apart); in real Sleeps of the eight reference stories it agreed to all 28 landings; it fired 0 to 2 times in a Sleep of 24 conversations that had few parts and 6 to 10 times in one of 22 conversations made of parts, about 5% of the Sleep's calls. What it does not fix: two names the small judge calls the `same` thing (a second kitchen joined to the first, a manuscript to a thesis) are still one answer from that judge. **The judge may read the pair backwards (2026-11-24, `_wholes_called_parts`):** on the consolidation benchmark on a key, a trip's flights (a name with no page) beside the trip's page were answered `has_part` — "the page is a part of the name" — in the 2 of 3 runs where Stage 1 named them apart, in 0 of 6 earlier runs; the second reading never ran (no main-model call in that batch's ledger), the flights stayed a held line of their own, and the trip's page was written "part-of" them. So when nothing matched, a `has_part` answer about a page is put to the same second reading, once; its `part` lands the name and the judge's relation is not written, its `no` leaves the judge's relation as it was (the reading is asked about one direction, it does not overrule the other). It fires only on a `has_part` answer about a name with no page. **A part and its whole named in one batch are one page (2026-11-24, G148;
`_related_unborn`):** when the pair judge calls a name with no page a part of another such name this batch (or of a line an
earlier batch parked), or the whole of it, the two are one group. Before this a relation between two names with neither on
disk had nowhere to be written (`_judged_relations` skips such a pair), so they became two pages with nothing between them
and the part's later progress ("the hull is fully stripped") never reached the canoe's page. The page is named for the whole:
a part never names it, and a part's own names are never its aliases (`_Unborn.part`). A part the pair judge reads as
`different` for lack of evidence (an "onboarding flow" that names no app) is still its own name: a placement over the whole
list of the person's things was measured and dropped, because it also joined a restoration with another restoration and one
kitchen with another's (a wrong join is worse than a missed one). `benchmarks/consolidation/reference_by_part.py` is the measure: its two
fixtures (stories and counter-stories) and the one-story `reference_by_part_canoe.json` this case was measured on (later progress on the whole's page in 1 of 6 real Sleeps before, 6 of 6 after). **An organisation/tool alias lead** (G209,
2026-10-27: a page that lists another page's name as an alias) now meets the judge once before it is asked; only `same`
or `unsure` asks, a relation is written as above. Any other verdict (a relation, `different`, a rejected or related pair)
also proposes removing the alias behind the lead (`wrong_aliases`, a `page_edit` Cicada carries out itself when its own
record proves it, else the person's to apply or leave — `storage.md`): on the bank copy 21 of the 160 open "same?" questions were org/tool alias leads, 14 of them judged two
things. No call for a lead whose pair the person rejected (never asked again), whose question is already open (bumped, as before) or that this process already judged on the same two page versions (a memo in memory, keyed by bank, pages and their files' modification times — never in a bank): on the bank copy 67 org/tool leads, 24 with an open question, so at most 43 calls in a drain's first batch that meets them all and none in its later batches, where before every batch could re-judge all 67. **The record remembers:** a pair one current claim already relates
(`entity_relations.known`: those predicates and `uses`, `depends-on`, `runs-on`, `integrates-with`, `implements`,
`hosts`, `contains`, `contrasts-with`, either page) is never proposed (`ClarificationManager.create`, never a person
pair) and an alias lead between them makes no call. A public pair the judge could not tell is the web check's
(`features.md`, "Settled by a check"). Cost: each judge prompt grows by ~1.36k characters (~340 tokens; one-pair 1,504 → 2,866, batch 1,691 → 3,099
characters before the entries); no new call on the mention path (the same
judge call answers); one call per new organisation/tool alias lead a batch meets, none once the record relates the pair.

Stage 5 writes the record once, as the page's `born:` frontmatter (`storage.md`). A watched folder the person named as
a project (`folder_source.ensure_project`) is born `{origin: words, via: folder}`. Pages that existed before the rule are
never archived or deleted for it; `python -m api.scripts.project_origins_dry_run --bank <path> [--json] [--quotes]` lists
each with the origin the bank can show and why, read only, for the owner before any review list is raised.

**The bar is measured, not guessed (page quality, 2026-10-09; `api/services/promotion.py`).** A clean run of 296
conversations wrote 70% of its 3,588 pages from one conversation (median 85 words, 3 facts): a function in the
assistant's code example, a ride the assistant listed, a credential helper it suggested. The rungs were proxies almost
every extraction cleared — "substantive" was confidence ≥ 0.75 with a 200-character description, or two history
entries, or two relationships in the conversation (the prompt defines confidence as certainty, asks for a 3-5 sentence
summary and for every relationship); "an explicit link" was any relationship the model drew to any page at 0.6. Now:
- **>3 exchanges** is counted by Stage 1 on the conversation itself (`promotion.exchanges` / `measure`, no model):
  an exchange opens at each turn of a person (the owner, or a `speaker:` in a meeting) and runs through the replies;
  what comes before any such turn (a recorder's summary at a meeting's head, an agent's opening line, a page's own
  description) is no exchange at all (2026-11-03, the #579 review: it had counted as one, so a summary naming a
  project turned the person's three exchanges into four and promoted it);
  a document with no turn markers is the person's own writing, one exchange per paragraph — **except a saved item**
  (2026-10-29, `authorship.of`): its title, header lines and fetched description are the page's words and no exchange
  of the person's; only its reason or note section is (`evidence.PERSON_SECTIONS`) — **nor an agent's saved note**
  (ruling 50, `authorship.agent_saved`: a `cicada_save_episode` note is the agent's words, `assistant` throughout;
  Stage 1 is told so and gives its claims the agent as observer). The name or an alias (a
  person's first name too) must come up in more than 3 exchanges **and** in a person's own words at least once
  (`mention_exchanges`, `named_by_person` ride on the extraction; never written to a page).
- **An explicit link** is a relationship to an existing page at ≥ 0.6 (never the owner's) whose evidence is located in
  a person's own words (`promotion.person_said`: kind `user` or `speaker`) — not one only the model's answer made or
  one it inferred.
- **2+ conversations** counts the batch's and the pending line's conversations together, so a resumed conversation
  read again (G104) is not a second one. An agent's saved note counts as the session that saved it, and one with no
  session as none (ruling 50, `promotion.conversation_keys`, like ruling 43's memory notes): three notes one agent
  saved in one session are one conversation.
- **A waiting Contacts card (owner ruling 2026-10-20)** is a fourth rung, on its own: a `person` mention **the person
  made in their own words** — Stage 1 measured it `named_by_person`, in a conversation (not a save, a watch or Cicada's
  own check — `quiet_pages.episode_kind`), and the card's full name stands in one of the person's own *marked* turns
  (`user:` or a meeting's `speaker:`; `_said_in_person_turn`). So never an agent's reply, a relayed connector turn
  (`evidence_kind: assistant`, ruling 32), a body with no turn markers (which promotion reads as the person's own
  writing: a note; a feed item or other save is the page's words since 2026-10-29), a tab group's titles or a calendar entry (`CARD_REFUSED_SOURCES`, review of #391) —
  and its name or an alias must be exactly one waiting card's given + family name, either order, folded as
  `contacts_local` folds (`contacts_local.WaitingIndex.match`). Never a one-part name, a name two cards share, a name an existing person page
  already holds (that card is the page's: the sync or the tail's rematch matches it), a relation-only person
  (`role_people`'s `unnamed`), a mention from a saved link's text, a demo bank, or the person's own card (the app marks
  the "me" card and it is the owner's page's alone, G169). The page is born under the card's name (`sanitize_id` of
  it; the name the conversation used becomes an alias; a merged spelling never renames it), Stage 5 writes the card's
  G61 sources and thumbnail on it as it creates it (`contacts_local.seed_page`), and a second spelling in the same
  batch joins that page (`entity_resolver._card_for` / `_card_entity`). Stage 2 logs a count, never a name.

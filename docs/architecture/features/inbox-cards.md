<!-- Part of ../features.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Inbox: what a question carries and how the page shows it

**One wording on every door (bank-inbox, 2026-11-09).** A conflict's `title`, `question` and `body` carry no predicate slug on `GET /inbox`, the MCP list/ask/catch-up and the CLI (`inbox_wording.without_slug`, the app's spoken question where the stored one is the generic template); a clarification stored with no body is served `Came up in: “line” — from "Title" · harness · age` from its cause (`inbox_service._came_up_in`, the line only when the name was found in it); a duplicate pair where one page already lists the other's name among its aliases (a non-person) is spoken as "Join A and B as one thing" with the reason, never a question that reads as answered, and nothing joins until the person answers (`_listed_alias`).
`present_options(fm, today, claims=, page_name=, untimed=)` is pure and idempotent and is called by all three doors: the
served list (`inbox_service._item_from_file`; the recommended key, the cause and the verdicts keep the stored options),
the catch-up (`inbox_catchup.spoken_for`) and the MCP readers (`mcp_tools._agent_question`). A claim-backed side is dated
by when it was *said* (`source_refresh.said_on` for a claim on the page, else the day of the conversation the option
names), on both `observed_at` and `last_referenced`, never by `valid_from` or by when Sleep read it; with no
conversation it is undated, and a rebuilt `Last mentioned <day> · <age>` carries no stored age and no `ep_` id. A
description conflict's sides hold only the day the question was raised: no date, and the contradiction check's working
words ("Existing description, …") dropped. On a relation predicate a label that is exactly a page's id reads as its
name. The conflict's reason says "same conversation" only when every side has exactly one conversation and it is the
same, "same day" only when every side is dated alike, counts three or more, and with fewer than two dated sides names
no date. A stored question is said to the person (a first-person question turned all or none; the owner named only in a
safe verb frame, from the bank's own name, never on another person's page), a bare `value-of-<noun>` question names the
noun, "You mentioned X" became "X came up" where Cicada cannot know who said it, a decay question's answers are "Yes,
keep it" / "No, archive it" (keys `keep` / `archive` unchanged, served and never stored), and the one page edit Cicada
proposes itself, dropping an alias another thing owns (`wrong_aliases`), is asked "Should “X” stop being another name
for Y?" with its why as the reason and "Yes, stop using that name" / "No, keep the name" as its answers (keys `apply` /
`dismiss` unchanged); every other page edit serves its stored question and no reason. A generic conflict question names
its answers only when there are exactly two and neither is clipped; with three or more, `both` reads "All of these are
true" (key and what answering it does unchanged). A decay answer shows no confidence number. The Inbox draws
`askText`/`askReason` everywhere it shows the question. Forward writers: `inbox_questions.refresh_open_questions` bumps
an option by when its claim was last said (a late read does not bump; a later re-saying does), `claim_reconciler`
writes `Last mentioned <day>` plus `source_episode`, and the contradiction prompts ask for a question to "you" and a
label of what the statement says. The built-list cache (`inbox_service._BUILT`) is in memory only, so a new release
never serves old words from it. The catch-up chat adds two
routes. Neither app has the chat since 2026-12-22 (ruling 120); the routes stay for phone builds made before that. `POST /inbox/catchup/turn` `{itemId, message, history, upcoming}` is one turn of the conversation
(`catchup_chat.turn`): the engine is resolved as Ask's is — `engine_select.resolve_settings(user_triggered=True)`, a
person asking is a person present (rulings 4/31/46: never a metered key nobody chose) — and with no engine to call it
answers `{"engine": false, "why": …}` and spends nothing. The model gets the open question in its plain words with
its answer keys, what Cicada has on the page (`catchup_chat.context_lines`: its type, when last said, in how many
conversations, a few current beliefs), the upcoming questions it may move to, and the chat so far; it answers
`{reply, reading, move, nextId}`. The turn **writes nothing**: a `reading` is kept only when its `quote` is found in
what the person typed (`evidence.locate` — exact, whitespace, case; never fuzzy) and a free `answer` too, its key is
one of the question's, and a free answer only on a question that takes words. **A clear reading applies at once** (owner
2026-11-05, replacing a coordinator's call on #509): the turn returns `readings`, every part the message settled, one per
question (the one asked, a chain's pair, an upcoming question), and the app applies them through `POST
/inbox/{id}/resolve` with each part's located `quote`, `relayedBy: cicada-catchup` and the chat's session, held together
under one Undo; a move to *later* is applied the same way. The model judges clarity in context (a hedge about their own
life is their answer) and says what is unclear in the reply instead of a reading. A question given two different
answers holds neither. "A is C" over a chain with no such pair (a `join`) is carried by a pair the same message parted
whose subject is A, a merge of A into C (`mergeTarget`); no such pair and it comes back in `unjoined`, closes nothing,
and the app says so. `POST /inbox/catchup/record` `{sessionId, turns}` keeps the chat as ONE episode per
session (`episode_staging`, `source_id: catchup:<session>`, `source: companion_app`, `origin: catchup`; the person's
turns as `user`, Cicada's as `assistant`; re-posted in place and re-queued), so Sleep reads a follow-up answered in
passing like any conversation (ruling 29 part 1 may settle a question from their located words); never into a demo
bank. The message is never logged. Write-admission classes: the turn `NONE`, the record `CAPTURE`.

**Same-person chains on the wire (2026-10-29).** `GET /inbox` also serves #501's read-time grouping
(`inbox_catchup.groups`, `inbox_service._mark_chains`): open duplicate questions about people that chain into one
person (three names or more; never a tool, a project or a held name) each carry `chain` (the members' ids, served
order), `chainQuestion` / `chainReason` ("Are A, B and C the same person?") and `chainPairs` (`{id, a, b}`, each pair's
names as said). Additive; nothing is joined by serving it. The app asks the chain once and answers it pair by pair.

**A count is what the inbox serves, never a count of files.** `load_inbox` skips a deferred item and
one whose subject is archived, dropped or (for every kind but `clarification`) gone; those files stay
on disk. **A quiet subject is never asked about either (owner ruling 2026-10-20):** a page only an import made — a
saved link, video or playlist item the person has not mentioned (`quiet_pages`, derived on read) — hides its items
from `/inbox`, the counts, the palette (`search_service`) and every MCP reader (`mcp_tools.nudge_visible` with the
bank's path, the recall hook); the files stay, and the person's first mention brings them back. `inbox_service.served_counts` applies the same `_hidden` predicate over `bank_index`
frontmatter, and it is the only source of `/status`'s `inbox.total`/`byKind` (the menu bar) and the
hub's pending count — on 2026-10-06 the raw file count said 49 while the inbox served 35.
**A read of an unchanged inbox builds nothing (speed, 2026-10-29).** `load_inbox` keeps its built list per bank
(and per `include_deferred`) on the stamps of every input it reads — the day, the fingerprints of `inbox/` (with the
legacy folders), `entities/` with its claims ledgers and `episodes/`, and the files beside them
(`inbox_inputs.side_stamps`: `_predicates.yaml`, `pending_entities.jsonl`, the owner's id from `_state.md`); any of
them moving rebuilds, and each caller gets its own list. The same side stamps ride the `inbox` sync component and a
ledger's stamp the `entities` one (2026-10-29), so the ETag never 304s over a change the read would show; a bank
without those files keeps its stamps byte for byte. `GET /inbox`'s ETag and the read share one listing per directory (`bank_index.shared_scans`), and an ETag computes
only the components it names (`sync_service.components(keys=…)`). A rebuild re-parses only the item files that moved
(`bank_index.file`), reads the predicate map once (the context's vocabulary), and reuses each cut excerpt while its
episode's `(mtime, size)` and span inputs are unchanged (`inbox_context._excerpt`). At the owner's scale (423 questions,
8k pages, 8.5k episodes, a read-only copy) the warm body went from ~515 ms to ~65 ms of CPU (the floor is the ETag's
stat walk), a read after one changed item from ~445 ms to ~245 ms. `/status` counts the inbox from the built list
when it is current (`served_counts`), and `/status`, `/origins` and the card read one listing per folder; `/origins`
is remembered per state of both folders (`origin_stats`). Round 3 (2026-10-29): `/status`'s episode counts are one pass remembered per state of `episodes/`, and its inbox count is remembered on the built list's own inputs (`served_counts`); the `inbox` sync component carries a digest of the owner's page id, never the id.

**The read is one listing, not one per item (inbox lag, 2026-10-17).** Most hidden items name a subject with no page
under any spelling (merged away, renamed), and `resolve_entity_file`'s case-insensitive rung used to glob `entities/`
for each: ~6 s per `GET /inbox` at 4,700 pages and 900 items. It now reads one cached stem index of the folder
(`id_utils._stem_index`, rebuilt when the folder changes), the subject's status comes from `bank_index`, and
`GET /inbox` (and the deprecated `/nudges`, `/clarifications`) run `load_inbox` in a worker thread, never on the event
loop (`test_inbox_load_perf.py`; the 0.5 s budget at that scale is the `bench` tier, `make test-bench`). In the app, an Inbox row's
age and source day parse through formatters built once with each stamp's answer kept (`ISOStamp`), since the question
list is a non-lazy stack that draws every row on each render.

**A rebuild never searches (G209, 2026-11-05).** A person question whose own and pages' recent conversations do not name
both sides asks the lexical index for one that does, on every rebuild of the list, which is any read after an answer or a
Sleep batch. It asks one query per card over one connection (`search_index.episodes_naming_each`, `one_reader`): the sides
may sit in different passages, nothing is built, refreshed or started, and with no index the card keeps its usual tiers
until the list next rebuilds. Fixture: 4,700 pages, 913 items, 221 such cards, no conversations. CPU per rebuild: 0.19 s
before the tier existed; 10.6–15.9 s with four `search_service.search` calls a card and no index yet, 0.52 s with one;
now 0.23 s and 0.24 s. A conversations-only search with no index also returns at once instead of walking every page's
frontmatter. A bank with 5,000 synthetic conversations: 10.4 ms a card before any hit was read, now 4.0 ms, 1.4 ms when
one side names nothing.

**Question object (G60).** Every item carries `question`, `options: [{key, label, description, …}]`,
`allow_other`, `allow_defer`, `predicate` and an optional `hint`. Descriptions lead with the age
phrase ("6 months ago") so staleness is visible before choosing; `age_days` is derived at read time,
never stored. Legacy flat `options: [str]` still render.

**Dedup + time.** Items are keyed `(entity_id, predicate)`. A second competing value **merges** into
the open item as another option instead of writing a duplicate. **A predicate fold is asked once per pair per bank
(G98/G115):** Stage 3 raises `normalization` only when a synonym in `_predicates.yaml` maps a label onto a *different*
predicate — a label kept as its own slug (`uses dataset` → `uses-dataset`) is formatting, never a question. The
reconciler raises one question per `(slug(raw), canonical)` pair *after* the pass, naming the claim each page keeps (a
restatement that reinforced an existing claim names that claim) and listing the rest in `covered_claims`;
`write_claim_nudges` merges a later batch's claims into the open item for the pair, and a pair the person answered
"Correct fold" to (`_predicates.yaml` `confirmed_folds`) is never asked again. "Wrong fold" drops every synonym spelling
of the pair and repoints every covered claim still on the canonical. The answer runs inside the request's write admission, as one
page-and-git-lock section through its own `user` commit, the map written atomically (`storage.md`). Every reader takes the map through `predicates._read_runtime_map`, parsed once per change of the file's (inode, mtime, size) and handed out as a copy (2026-10-16: `GET /inbox` re-parsed it once per conflict item — ~0.6 s of a 240-item read). The question is served on the first covered page still live
(`_fold_anchor`), hidden only when every covered page is gone. The claim write itself never changes. A one-shot bank
migration (`dedup_normalization_items`, marker `inbox/.deduped_normalization`) clears the items raised before the fix:
an admitted transaction (G183) that defers while Sleep holds the pages, under the page and git locks, committing only
the files it changed and restoring them — bytes and index entries as they were — on any failure. Each Sleep,
`inbox_questions.refresh_open_questions` bumps re-mentioned options, auto-resolves questions the
user answered organically, escalates a question whose every option has been silent for
`inbox_stale_after_days` (90) by inserting "Neither anymore", and keeps deferred items out of
`GET /inbox`.

**Resolve is claim-aware.** Picking an option supersedes every losing claim (`valid_to` +
`superseded_by`); "both" keeps them open with a `context` qualifier; "neither"/free text writes a
`user_stated` claim that closes them; `defer` writes `remind_after`. All commit with
`Cicada-Author: user` — **only the files the answer wrote** (the entity's page, every manifest line's file, the item;
audit 2026-10-05 P1-3), never `git add -A`. An uncommitted edit already on one of those files is snapshotted before the
answer runs (`git_service.snapshot_dirty`) and committed first, on its own, with no author claimed ("Uncommitted edit
kept apart", built in a private index so nothing staged rides in — `commit_touched_sync`); an unrelated dirty file
stays dirty.

**Every resolution is a verdict (G113).** The commit trigger names the action taken
(`inbox/<kind>/resolved:<label>`; a deferral stays `inbox/deferred`), decay `archive`/`keep_active`
land as `statusChange` history entries, a decay `keep_active` and a clarification free-text answer
write back to the claim layer, a rejected merge is remembered in `<bank>/_merge_rejected.yaml` so
neither `clarification_manager` nor the dedup sweep proposes the pair again, and `remind_later` is a
7-day defer (shipped with G115 Phase 1). Each of these also records a `resolution` telemetry event —
see Telemetry ledger.

**The page (Direction D, DS-2).** Progressive columns (`ProgressiveColumns`, `ColumnLayout` — DESIGN_RULES §5.3): the
eyebrow's kind tabs show every kind with its count while they fit, else All and the selected kind with the rest under
one "More" menu that lists each with its count (`OverflowTextTabs`, owner 2026-10-16 — never a truncated label); the
questions alone at full width; a click narrows them to the triage column and opens the question as C's focus card;
"Show in conversation" opens the Reader as the third column. Widths are units (÷ uiScale); the list hides before the
question drops under 440, and when neither the question's 440 nor the Reader's 360 fits they share the width, so
nothing is pushed off-window. **One tap answers, and Undo is a send delay** (`ResolveGrace`, in the `Store`): the
answer leaves `visibleInbox` at once and `POST /inbox/{id}/resolve` waits 5 s (`CicadaTiming.undoWindow`), sent
early by the next answer, `Store.activateBank` (before the switch is posted; a new answer is refused while it waits), the window closing and quit (`.terminateLater`,
≤ 3 s) — an undone answer makes no commit, claim or G113 event; a page switch does not send. A refused answer comes
back with a toast; one refused while Sleep holds the pages says Sleep is running (`SleepRefusal`, app.md *Sync engine*). Every kind renders in
the card (`FocusCardVariant`), options come from the server (a follow-up's 30-day "not now" is its own option), the
source is named in a person's words (`InboxSourceLine`, ids in `.help` only), an asserted span is washed and
underlined and a found mention is semibold. Esc closes the Other… field, then the Reader, then the question; keys
never animate. No in-page search field — ⌘K's Inbox group lands in STATE 1. The list takes the
keys when the page appears and after every answer (the question only when DR-27 hides the list), so a
repeated digit never sweeps the queue past its one Undo (DS-3c). An option, an informational value or a merge target
that is exactly a page's id reads as the page's name (`Store.entityNames`, display only). The Sources page's Deletions render the same card and Undo row.

**Groups (owner 2026-10-26).** Under All the list is one collapsible group per kind with its count and its quick review,
and inside a group the questions about one page sit together under its name (`app.md`, *The Inbox in groups*). Display
only: `GET /inbox` and every resolver are unchanged, nothing is answered for a group, and the walk follows the groups.
**Inbox v2 (owner 2026-10-26)** is display only too: kinds in a person's words with one sentence each, the possible
duplicate's two pages side by side with what Merge does, and *Confirm N links* saying what each link is, why it is there
and what confirming changes; every fold eases open on a click and lands in one frame on a key (`app.md`, *Inbox v2*).

**The quick review (owner 2026-10-19).** The app reviews one kind at a time (`app.md`, *The quick review*); every
answer is `POST /inbox/{id}/resolve` through the same resolvers, provenance the person's, after the same Undo window —
there is no bulk accept. To decide without opening the page, `GET /inbox` serves two more fields derived at read
(`api/services/inbox_review.py`, engine-free, never stored, a failure costing the field and never the card): a `decay`
or `normalization` item carries `subject: {summary, conversations, lastSaid}` — the page's lead sentence (frontmatter
`summary`, else its `## Summary`, first sentence, ≤ 200 characters), how many distinct dated conversations its
`source_episodes` hold and the latest of their days (`decay_policy.conversations` / `latest_said`, a memory export entry
or a relay counting as none, as decay counts them); a `normalization` item also carries `fold: {raw, canonical, claims,
pages, example}` — the label as said and the predicate it was filed under (in words), how many claims and pages the
question covers (`fold_claims`) and the anchor claim's sentence. A legacy fold with no recorded pair has no `fold`.
The ETag already moves with `entities` and `episodes`, so no client mapping changes (`test_inbox_review_context.py`).

**Cause (G115 Phase 1, delivers G97).** Every item carries its `cause` — episode, timestamp,
conversation, harness, excerpt, offsets — resolved **at read** by `api/services/inbox_context.py` in
three tiers (item → claim → entity), engine-free. **The excerpt is cut by `evidence_window` (owner 2026-11-24, "chats
should appear as chat bubbles"):** a conversation (the episode has turns a marker wrote, not a feed or calendar entry) is
the mention's own turn with the one before and the one after, whole where they fit (a turn over 640 / 360 characters is cut
at a sentence, around the mention in its own turn, toward it in a neighbour; a thin window grows a second ring, at most 5
turns), stitched into `excerpt` with `turns` saying where each begins, who spoke (`EpisodeTurn`'s shape plus
`cutBefore`/`cutAfter`) and `source`/`correspondent` for naming the other side; anything else is the mention's sentence grown
by whole sentences to about 300 characters, never across a blank line, cut at a word only when one sentence is longer, with
`cutBefore`/`cutAfter` saying words remain. `mentionOffsets` hold every place the mention's words and, on a same-one
question, either side's names are said (the first is the question's); `focus` is the mention's place in the episode's own
text (what "Show in conversation" lands on; a stitched excerpt has no `start`). A turn or sentence overlapping what
`source_spans` holds as a secret (G235) is left out, and a mention that does is no conversation window; the sentence quote honours the same hold (it shrinks to the mention's own sentence, and is empty when even that reaches a secret). **The card attributes a turn as the Reader does:** the cause carries the episode's `relay` (`provenance._relay`: a relayed person's turn is headed "Relayed by <app>", never the agent's name) and `meeting` (`meeting_transcripts.meeting_wire`: every run named; the recorder's summary turn is never a bubble or a neighbour, and a mention in it is a plain quote), the app puts both on the `EpisodeText` it builds, and the first run of the other side is named beside its mark (`ReaderChat.rows(namesOtherSide:)`, the Reader unchanged). A window that raises falls back to the sentence quote, never losing the question. The wire shape rides
the inbox ETag (`evidence_window.SHAPE`); a question stored before it has no `turns` and draws as a quote. **Offsets are
recomputed on every read and never stored**. Nothing resolves →
`tier: none` and a literal `[ no source recorded ]`, served — never a hidden card.

**Who asked (owner 2026-11-24, "which agent and when it was asked").** Every served question carries `askedBy` —
`{step, how, by, agent}` — derived at read by `api/services/question_origin.py` from what the question's own file stamped
(`detected`, `trigger`, `proposed_by`, `asks`, `origin`, `kind`; one table, `STEPS`), never stored and never read from git: a
Sleep batch commits every question of the run under every author of the batch, so a per-file author taken from the commit
would be a guess, and the file already says what wrote it. `step` is the step by what it does (the duplicate check, the
conflict check, the decay check, a read of a conversation ...), `how` whether a model was called for it (`rule`, `model`,
`agent`, `check`), `by` the step in plain words (never a provider or a model), `agent` the harness for an agent's proposal.
The day is `createdDate` (the first asking; `updatedDate` is only "seen again"). A question the record does not name has
`askedBy: null`: the card says only when, never a guess. `question_origin.SHAPE` rides the inbox ETag's `extra` (the
field depends on files the `inbox` component already covers, so the client mapping is unchanged), and
`cicada_check_nudges` ends a question with the same two facts as one line ("Asked 13 days ago by Sleep's duplicate check
(a rule found it; no model read anything for it)."), in list and ask mode, so an agent can say it in its own words. A new
writer of inbox questions adds its stamp to `question_origin`'s table (`test_question_origin.py` pins every writer's stamp).

**Checkability (G61 phase 2 S2).** Every item also carries `check` — `{state:
checkable|needs_source|inform_only|never, reason, locus, targets[], rungs[], settle_eligible}` —
derived at read by `source_check.for_item` from the item, the subject page's `sources:`, `owner:`
flag and claims, and the predicate `locus`: pure, engine-free, zero-network, never stored. Since
G61 S3 an agent can CHECK a `checkable` item (recommend-only, below); nothing settles, holds or reorders one (S4–S8 wait). `GET
/inbox/check-census` and `scripts/check-census.sh <bank>` report it as ids-free counts — the coverage
gate for S3–S8.

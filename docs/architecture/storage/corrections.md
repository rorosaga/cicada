<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# When a fact changes: conflicts, corrections and merges

**What rested on the thing that ended (2026-11-24; `value_ended.scope_candidates`):** a person leaves an employer and
names no new title: "job title at <employer>: data engineer" stayed current, and so did "leads the <employer> migration"
and a page that names them its lead. Nothing ties such a claim to the job except what it names, so the same step reads one
step further, by structure and in any language (the id's words, whole and in order, never a word list). For each `over`
ending of a node ("left", "moved out of", "dropped") the open older claims asked are: the subject's value whose
*attribute* names the thing (the literal case above is unchanged); the subject's other claim to the same object under
another predicate ("runs its shop on Shopify" beside "dropped Shopify"); a claim whose object or sentence names it; a
claim whose object is a page the memory ties to it (that page holds an open line naming it, shown to the judge); and
another page's line that names the subject, on a page so tied (a project's "lead: <person>"). Never a belief Stage 3
closes with the ending itself, a claim said after it or in its own conversation, or the person's own claim under an
agent's ending. One judge call each, the person's located words behind the fact and the ending, and the same "when
unsure, it can still be true" (a skill learned there, a friend who is still there, history, the employer's own fact stay).
Values first, then these, 24 asks a batch together. A yes closes the claim in Stage 3 exactly as it closes the link
(`_place_ending`: `valid_to` when it was said, `superseded_by`, undoable, nothing deleted), on whichever page it lives
(`_on_other_pages`). No new question is ever raised: a doubt stays open. `benchmarks/consolidation/ended_scope_battery.py`
replays the call on invented cases (the title, the project, the page's lead line, Spanish, a manager, a commute, a
landlord, a platform's other use must close; a friend still there, a skill learned there, history, a degree, a flatmate,
a home near the office, a mentee, a lesson, an own-page friendship must stay). A prose summary written from a settled
question (a page's lead sentence) is not a claim and is not reached here.
**One fact took another's place (G289, 2026-12-21; `replaced_relations`):** "it keeps its data in SQLite now" after "stores
its data in Postgres" left both current: the wording gives another predicate, or a predicate that may hold several objects
(a second job never closes the first, owner 2026-10-14), and only an `over` label ("dropped") ended anything. Now Stage 1
marks a relationship or a value `replaces` when the **words say it changed** ("now", "these days", "desde esta semana"), in
any language: what it took the place of, by name or by the part it plays. The mark is read once and never stored on the
claim, and a fact without it closes nothing, so a second job, home or tool that is only mentioned stays beside the first.
For each marked claim, one call to Sleep's small judge lists the open older claims that share one of its two ends (the
named one first, then the same predicate, the same kind of thing, the newest; 30 at most; other pages and claims held under
a name with no page included) and asks which it replaced; each one named is then checked alone, with the located words
behind both, and a yes is asked once more from the other side: read alone, as worded, is the old fact false today? (A
promotion does not end working there, nor a new address living in that city.) **Every answer must be yes**; a no, a failed call or an unusable reply keeps the old fact. Code refuses first and
Stage 3 refuses again (`_may_end`): a change with no located words; an assistant's words against the person's
(`inbox_tend.may_close`); the person's own or picked claim; one true for life, an event, a number; another observer's or
context's; one from the change's own conversation or said again since. A close is `valid_to` and `superseded_by` (audit
`replaced`), on whichever page the old fact lives, or where it is held: it then reaches its page as history. Each leaves
`inbox/settled/chg-<n>.md` (`group: sleep`, `rule: replaced`) under "Settled by Sleep"; its Undo (`Change undone`, as `user`)
reopens the old fact and marks it `picked`, so Sleep never closes it again. Bounds: no call without a mark; 24 lists and 40
checks a batch, inside `value_match`'s spend line. **Not covered:** a mark is not kept, so a change read before the fact it
replaced (an old export brought in later) closes nothing, and nor does one said within a single conversation unless its
words name the ending. `benchmarks/consolidation/replaced_e2e.py` runs the whole Sleep, `replaced_battery.py` the answers alone.
**A stated day (W7, 2026-10-23):** a Stage 1 relationship may carry `ends`, an absolute day the model resolves from the
conversation's day ("my last day is a week from today"); anything but a real ISO date is dropped, so nothing relative is
stored (`entity_extractor._stated_day`). On an `over` label it dates the ending (the job closes on the last day, not
the day it was said); on any other label it is the claim's `expected_end`. **One already past when it was said**
(2026-12-22: "works at Acme, June to August 2024" on a CV) is history whatever its verb, closed on that day
(`claim_reconciler._place_over`): never a second current job, and never a restatement of the same job said since, which is
a later period. An open belief last said by that day is what it ends. An ending still ahead of the day Sleep reads
it sets `expected_end` on what it would close instead of a future `valid_to`, and expiry closes it on the day.
**What rests on a job (W7):** the seed's `dependents` under `works-at` (`reports-to`, `managed-by`, `manages`,
`managed`, and their qualified labels; `EndingFn.depends_on`). Stage 1 gives such a relationship the organisation it
belongs to (`at`) and writes the person's own working relationships from their side; Stage 3 then names the subject's
job at that organisation in the claim's existing `premises` (`claim_reconciler.link_premises`, after every claim of
the pass is placed). When the job ends — an ending, or its stated end passing in `claim_expiry` — each open dependent
naming it closes on the job's last day (`close_dependents`): same subject only, never one said after the job ended,
never the person's own claim unless the job's end came from the person too (the claim that closed it, or the job's own
stated end, `is_human`; a closer missing from the page counts as not), nothing superseded. A relationship with no `at`
names no job and stays open (nothing is guessed from timing).
**Repairing a bank:** `python -m api.services.coexist_reopen --bank <path> [--plan <file>] [--said-since <day> | --all]`
is a dry run (counts by reason, and the places it would reopen — and those the window keeps closed — by when they were
last said; the plan holds ids, paths, commits and reasons, never text). **The window defaults to places said in the
last 180 days**; `--all` lifts it: a place closed once by a new job and never said again passes every check and is as
often a real job change, so read the age groups before widening; `--apply` reopens, in one `Reopen coexisting places <date>` commit as `cicada`, only a
`works-at` belief the old rule alone closed — its successor on the same page has the same slot, a different object,
`supersedes` it back and opened the day it closed; neither is the person's; the close was made by a model's `Sleep cycle`
commit (found by bisecting the page's history, its claims ledger included); no stated end has passed; its own words are
not past tense or an ending and the page does not say the person left that place; and it is the newest closed copy of a
place not already current. Everything else stays closed, counted by reason — when in doubt, history. It refuses unless
Sleep is idle (admission held, the backend must answer `writing: false`), skips a dirty page, writes through the one
claims writer and deletes nothing: the close stays in git. **`--only <claim id>`** (repeated, 2026-12-22) weighs the named
facts and nothing else, and may also name a `runs-on` or `part-of` the old rule closed, or a fact withdrawn as "edited and
no longer says it" when only Cicada's own wrapper had changed: today's rule reads the two versions again (`record_wrapper`),
and one the source did edit stays withdrawn.
**Repairing past roles (2026-10-27):** `python -m api.services.past_roles_repair --bank <path> [--plan <file>]
[--apply]` applies the two rules above to claims written before them, on every page (archived ones too: a mention
brings a page back with its claims). An open claim under one of a person's states (`STATES`: works-at, works-on,
works-with, lives-in, studies-at, reports-to) whose own words carry one of its past or ending labels (for `works-on`
only an ending) and none of its present ones ("worked at", not "works at") becomes closed history (`valid_to =
valid_from`, what Stage 3 writes for a past tense with nothing open) — **only when it rests on one conversation, or
every quote it cites says the past or an ending**: a restatement adds sources and never rewrites a claim's words, so
"worked at" in May and "works at" in two later conversations is one open claim whose words are May's (`restated`,
kept); an ending kept under its own label that is a
synonym ("formerly worked at", "studied at" in a bank seeded before) moves under the canonical, closed the same way; an
open start label between the declared types moves under its canonical, unless the page already holds that belief
current. Never the person's own claim, never a claim whose words are present tense (evidence alone is never read as
an ending), and nothing closed because a newer belief exists. Dry run by default (counts by action and reason; the plan
holds ids, paths, predicates and reasons, never text); `--apply` has `coexist_reopen`'s guards (Sleep idle, page lock,
git's write lock, dirty pages skipped) and commits the pages written alone, as `cicada` (`Close past roles <date>`).
For `works-on` and `works-with` only an ending closes a claim here (`ENDINGS_ONLY`: "worked on" and "worked with"
report ongoing work). Measured on an owner bank (dry run over a copy, 2026-10-27, after review): 17 claims to close on
11 pages (7 by their words, all `works-at` on public figures' pages; 10 ending labels), 1 start, 1 kept (already current).

**Contexts and the fence (F1).** `context` is an open vocabulary whose *shape* is pinned by
`claim_contexts` — a short lowercase slug. Any other value (G60's `as of <date>`) keeps its job as a
claim key but is never a graph satellite, a legend row or an edge colour. `general` means "no
particular context" and is never a facet: a satellite needs two real contexts. The claims fence sits
after a page's last section (`write_claims`, the one writer), so **every reader strips it before
sectioning** — `strip_claims_block` on the server, `EntityProse` in the app.
Stage-5 prose rewrites use `preserve_claims_blocks` only to re-emit closed fences
already read from disk, including unknown fields and unreadable payloads; it never
authors claims. Synthesis, contradiction detection, source-grounded rewriting,
dedup judging (both pages), entity disambiguation and pattern/skill detection
receive prose stripped by `strip_claims_block` before their input budgets are
applied, so truncation cannot expose a fragment of a closed claims fence.
MCP recall's related-page blurbs use the same strip-before-truncation rule;
explicit full-page reads still expose the structured claims for agent reasoning.

**Recovering claims a rewrite dropped (G148 follow-up) — only ever as closed history.** Before that fix a rewrite
sectioned the raw body, so the fence rode in the last section and was rebuilt or lost; the claim pipeline, which runs
after the prose writes, then kept only what it could still read. `python -m api.services.claim_recovery --bank <path>
[--plan <file>] [--apply]` finds the holes from git alone: it replays every first-parent commit that touched
`entities/`; an id in a page's fence before a commit and not after it is a removal, an id on any page at HEAD is no
loss, and the id's **last** removal decides. **A recovered entry is never a current belief:** it comes back closed —
`valid_to` the removal commit's day, or its own stated end (`claim_expiry.stated_end`) when earlier, never before
`valid_from`; an entry already closed keeps its own — and marked `recovered_from: <removing commit>`,
`recovered_by: claim_recovery` (`Claim` fields, omitted when unset). **No writer reopens it:** every writer that
clears `valid_to` asks `claims.is_recovered_history` first (a test lists them — the decay `keep_active` verdict leaves
it untouched; a paper/folder sync that re-sends the same deterministic id asserts a fresh entry beside it), and
every reader's `claims.is_current` takes it as history by its close and by `recovered_by` alone. Excluded, each needing positive evidence to pass:
the removal's writer (`person_edit`, `merged`, `inbox_resolution`, `other_writer`, and `unproven_writer` — a `Sleep
cycle` subject whose `Cicada-Author`s are not all models or `cicada`); `unreadable_fence` (the page's fence was
unterminated, repeated or unparseable at any version read — `claims.fence_state`), `unreadable_elsewhere` (an
unreadable HEAD page is read as its payload decodes (JSON Lines or legacy YAML) — `claims.loose_claim_entries`, every fence to its close or the next
opening — so an escaped or quoted id still counts as present and a `retracts` record there still excludes; a page
whose payload will not load at all makes absence unprovable and excludes every candidate); `retracted` (a `retracts` record named it at ANY version read);
`merged` (a `<id>-from-` copy), `page_gone`, `page_archived` (at the removal or now); and `not_rewrite` — the bug's
signature is required: the section that held the fence when the page is sectioned raw must have had its fence-stripped
prose rewritten. What is left is classed `replaced` (a current claim on the page shares subject and predicate — and
object unless the vocabulary marks it single-valued — or a HEAD claim `supersedes` it), `closed_history` (every
dropped copy was already closed) or `no_current_replacement` (a belief current when dropped with no successor: listed by
id and page only, **never written** — the person decides). The dry run (default) prints counts by class and reason and
writes ids, paths, commits and classes — never claim text. `--apply` writes the first two classes: each entry as the
fence held it (unknown fields kept), in the fence's own form, appended by `claims.append_claim_entries` without re-rendering any entry already in
the fence or the frontmatter (`markdown_parser.write_document`), spans checked with `evidence.span_status` (one that no
longer locates becomes `reasoning`), under admission → page lock → git's write lock. The CLI is its own process, so it
also asks the backend's `/sleep/status` and **refuses on any answer but a clear `writing: false`** (no backend, an auth
or server error, a malformed body). A dirty or unreadable page is skipped; one `Recover dropped claims <date>` commit
of only the pages written, `Cicada-Author: cicada`, put back from HEAD on failure. A re-run finds nothing.

**A close an edited conversation made marks itself (G104, review 4 F3, 2026-11-26).** `closed_by_revision: <episode
id>` (a `Claim` field, omitted when unset, beside `recovered_by`) names the conversation whose revision closed the
claim. Its writers are the revision rules' closes and nothing else: the same-slot replacement (`redated`) and the
removed text's new value (`revised`) in `claim_reconciler._place_claim`, the pair rule's `revision_pairs.apply` (all
three through `claim_reconciler._close_by_revision`, which writes the mark last), and the removed text's withdrawal in
`episode_revision.settle`. **It names that close and no other:** any later write to `valid_to` or `superseded_by`, by
any writer (a reopen, the person's pick in the inbox, Sleep's settle, an agent's withdrawal, a merge re-linking a
renamed successor, an ordinary update through `_close`), drops it (`Claim.__setattr__`), and an entry read open
carries none (`Claim.from_dict`, so a hand edit that reopened it leaves none behind). `claim_recovery` writes raw
entries, but each is recovered history, which the one reader excludes. Its one reader is the edited-back rule
(`claim_reconciler._edited_back`, `capture-and-sleep.md`, "A stale date beside the corrected one"), which undoes a
close only when every closed link of the chain carries the mark naming this conversation; a bank written before the
field has no marks and is never edited back. Where it travels: the page fence and the ledger past 64k characters (as
a key of the claim's own line, only on a marked claim), a held line (`pending_store` writes `to_dict`; a held claim is
open, so none carries it), a page split (the claim moves whole) and a merge (kept unless the successor's id is renamed,
which drops it); the vector index's claim metadata copies `to_dict` (derived, disposable, read key by key). It is bookkeeping (`page_change.CLAIM_BOOKKEEPING`), never on the wire
(`transclusion_resolver.claim_to_model` lists its fields; no wire shape or ETag moves), and left out of the page
writer's prompt (`entity_orientation.context`, whose current claims never carry it). A page with no such close
serializes byte for byte as before.

**A claim the person picked says so (G104 shape 3, 2026-12-06).** `picked: <day>` (a `Claim` field, omitted when
unset, beside `closed_by_revision`) is the day the person's own answer to a question kept this claim over another:
the winner of a conflict pick (`inbox_service`'s conflict resolver, the option the person chose) and the claim a
divergence answer keeps ("keep mine", or the new one on "update"). Sleep's settle through the same resolvers
(`inbox_actor.is_sleep()`) never writes it, nor does any other writer. It is read only by the revision rules, which
never replace or withdraw a claim that carries it: `revision_pairs.won_elsewhere` reads it as a win (a pick whose
loser was already closed writes no `supersedes`), the same-slot rules in `claim_reconciler._place_claim` ask instead
of replacing (`revised`) or let the re-read's day meet it as a restatement (`redated`), and `episode_revision.settle`
keeps it as it keeps a claim another conversation also says (`capture-and-sleep.md`, "A stale date beside the
corrected one"). Where it travels: as `closed_by_revision` (the fence, the ledger, a held line never, a split, a
merge, the vector index's metadata); bookkeeping (`page_change.CLAIM_BOOKKEEPING`), never on the wire, and left out
of the page writer's prompt (`entity_orientation.context`). A claim picked before the field existed has none; the
links its pick wrote (`supersedes`) still count as a win for the pair rule and the edited-back rule, as before.

**Why Sleep decided, and which model (G118 slice 4, 2026-12-07; `decision_why`).** When Sleep acts on its own the
person could see what was said and when, never "Cicada concluded this because ..., by <model>". One shape,
`{why, by, at, rule?, engine?, what?, ref?}` — `why` one line (≤ 240 characters, scrubbed), the deciding model's own
words or an engine-free rule's sentence; `by` the model id, or `cicada` for a rule — is kept **beside what it explains,
by the writer that already decides, in the same commit**; no new file, no new writer:
- `Claim.unsure` (omitted when unset): the day silence kept this value over another (`silence_close`, ruling 105 amended).
  Current claims only: a close drops it, and so do the person's pick, "Still true" and their saying it again
  (`claim_reconciler._reinforce`). `claims.unsure_note` is the one wording every door uses.
- `Claim.closed_why` (omitted when unset): a claim a Sleep settle closed (`inbox_actor.stamp_close`, from the
  conflict, clarification and follow-up resolvers when `inbox_actor.is_sleep()`) or a web check closed (`web_settle`).
  It names THAT close, like `closed_by_revision`: any later write to `valid_to`/`superseded_by` drops it, an open claim
  never carries it. Bookkeeping (`page_change.CLAIM_BOOKKEEPING`), out of the page writer's prompt
  (`entity_orientation.context`). A close Stage 3's trust table makes keeps none: `superseded_by` and the newer claim's
  spans already say why.
- page frontmatter `decided: [row, ...]` (newest last, at most 12; git keeps the rest): `archive` (the decay rule, with
  its numbers, `by: cicada`; a Sleep decay judge's line and model), `merge` (a Sleep "same" settle, `ref` the name
  joined; or a join Stage 2's judge made, `rule: stage2_same`, its own reason and model, carried on the change as
  `_join_why` and written by the page writer in the same write), `fold` (a Key Fact the fact fold took off the page, `ref` the bullet, why "said in full by: <holder>", the
  small tier's model; only when the write really removed it — a new fact folded before it was written keeps no row).
  A page merge keeps both pages' rows.
- `settled.why` on an `inbox/settled/` record, only when a model decided: its own line beside the rule's `reason`
  (which stays as it was), so the full-name, spelling and revisit joins, whose `reason` is a template quoting the
  person, keep the model's reading too.

**A why is the model's words, never the person's:** it is not an evidence row (`Evidence.kind: reasoning` remains the
contributor's unlocated inference, offsets `-1`), and no reader that settles a question, counts the 2+ rule or extracts
claims reads these keys. **Cost: no prompt token** — every model why kept is one the judge already returned and the
code used to discard. **Read:** `GET /entities/{id}/sources/overview` → `decisions` (newest first, at most 20,
`{what, why, by, byKind: model|rule, at, rule?, engine?, ref?, claim?, text?}`, SHAPE `page-sources-3`);
`cicada_sources(<page>)` ends with "What Cicada decided (its own reasoning, not the person's words)" when there is
any. Stage 2's judge returns its `same` as `entity_resolver.Verdict`, a plain `str` to every caller that carries the
reason and model id the reply gave (a cached plain word or a rule's join keeps none). **Not yet kept:** a dedup sweep
and the arrival join (not live) keep none.

**A merge keeps both claim sets (audit 2026-10-05 P1-1).** `entity_merge.merge_entities` — the dedup sweep's and
the inbox's one merge primitive — carries every claim the loser held into the winner's fence: re-subjected to the
winner, a node object that named the loser repointed, and its observer, trust, sessions, evidence, validity and
supersedes/superseded_by untouched (a `page` span that cited the loser keeps naming it — its offsets and hash are
into that text, which git holds). An id the winner already uses is kept as `<id>-from-<loser>` (the loser's own
supersession links follow; a re-run after a crash finds its earlier copy); a claim identical once re-subjected is kept
once; two open claims that disagree stay two — a merge never closes a belief. A corrupt fence on either page aborts
the merge (the inbox answers 409), and two ids for one file (a case-insensitive disk) are refused. **A ref resolves to
the page's own id whatever case was typed (2026-10-14):** `id_utils.resolve_entity_file` returns the path spelled as
the directory lists it (`id_utils.on_disk`; the listing is cached by the folder's mtime, trusted only once it was taken
100 ms past that mtime — git's racy-clean rule, for a filesystem with a coarse clock; its last rung, a ref matched to a
stem ignoring case, reads one index built from that listing, never a glob per call), because macOS finds
`entities/Cicada.md` when the page is `cicada.md` and a caller that took that stem as the id knew no page by it —
`cicada_note_progress(project="Cicada")` called a project "a page". The readers that join a ref onto `entities/`
themselves (`recall_detail`, `sources`, progress participants, the backlog's project page) use the same rule. Before the loser's
page is deleted, `graph_edges.yaml` and every other page's `related:`, `[[wikilinks]]` (with `|label` or `#section`),
source `entity:` links and claims whose subject or node object named it are repointed (`repoint_references`), the
loser's name joins the winner's `aliases`, and the result lists the paths it wrote. **What the person gave either page
survives (2026-10-21):** both pages' `kept_on` days are unioned (oldest first, the newest 52; G147), and the person's
picture choice travels when the winner has none of its own (G146) — an upload's file moves to
`assets/pictures/<winner>.<ext>`, "use initials" is copied, an upload mark whose file is gone does not travel, and a
loser's upload that the winner's own choice outranks is removed (git keeps it), so no file nothing names is left behind;
one plan (`entity_picture._merge_plan`) feeds the footprint and the writer. The file is copied beside the winner's
page write and the loser's removed beside its page's deletion (G146), so a merge that raises part-way, at a door with no
rollback, leaves no page naming a picture that is not at its id. The inbox's
rename-to-the-cleaner-slug branch repoints the same references (`rename_references`), which also moves the page's
uploaded picture to its new id (`entity_picture.carry_on_rename`; the placeholder repair's `_rename_footprint` names
it), and every inbox note lands above the fence. `episodes/` is never rewritten. **The dedup sweep commits its own merges (G183(e)):** `POST
/maintenance/dedup-sweep` with `dryRun: false` runs each merge as one transaction under the page lock **and** the bank's
git write lock, from its footprint check through its commit or recovery (never across the judge's model call). The
footprint — `entity_merge.merge_footprint`: winner, loser, `graph_edges.yaml` when an edge names the loser, every page
naming the loser, found by `_repoint_page`, the same matcher `repoint_references` writes with, and the picture files the
merge moves or removes — is known before any write.
The merge is refused untouched when a footprint path is unsafe to put back (`skippedUnsafe`: unmerged index stages, a
symlink, not a regular file) or dirty (`skippedDirty`), so nothing another writer left uncommitted is ever committed as
`cicada`. Only the footprint is snapshotted (bytes, permission bits, stage-0 index entry or absence). The merge must write
only inside it; the paths it wrote whose bytes changed are committed — `Dedup sweep <date>`, `<path>: updated|removed
(merged, trigger: maintenance/dedup-sweep)`, `Cicada-Author: cicada`, `Cicada-Engine:` the judge's engine. A failed merge
or commit gets the footprint back as found, never HEAD's version, and nothing outside it is read or written (`failed`);
a write outside the footprint, a put-back that cannot be done, or a HEAD that moved inside the transaction stops the
sweep (`recoveryFailed`). `repoint_edges` leaves an untouched graph alone. A dry run writes and commits nothing.

**A merge or rename keeps every edge whole (2026-10-14).** `entity_merge.repoint_edges` — run by every door that merges
or renames a page: `merge_entities` (the dedup sweep, the inbox's merge answers, the placeholder-people name answer and
repair) and `rename_references` (the inbox's keep-the-cleaner-name rename, a placeholder's rename or retitle) — changes
only the `source`/`target` that named the moved page. Every other field (a claim-backed row's `claim_id`, `observer`,
`context`, `valid_from`, or anything else) and every other edge stays as it was, in order. A moved edge is dropped only
when it now runs from a page to itself (the claim projection never draws one) or is now identical, field for field, to an
edge already in the file. It used to dedupe the whole file by (source, target, label): one repair merge on a real bank took
45,786 edges to 31,545 and left 59 of 14,298 claim-backed rows with their fields (the bank commit was reverted). Sleep's
own writer, `inbox_generator._write_graph_edges` (Stage 5's relationships, 5.5's `mentions`, 5.55's media edges), had
the same shape — it rewrote the file as bare triples deduped by (source, target, label), and Stage 5.7 then re-added the
claim rows, so each Sleep write left a bare copy of every claim row behind. It now keeps every existing edge verbatim and
adds a new edge as `{source, target, label}` only when no bare edge of that triple is already there; an unreadable file
is never replaced by the new edges alone. The bare copies already in a bank stay (they are edges, and nothing
automatic removes them). `api/tests/test_merge_edges.py` drives every door over one file of mixed bare and claim-backed
edges. **The file is written atomically, by one function:** all four writers (`repoint_edges`, `_write_graph_edges`,
`graph_builder.regenerate_edges_from_claims`, `graph_builder.upsert_claim_edges`) call `markdown_parser.write_yaml` — a
fsynced temp file beside it, then `os.replace`, the page rule — because a `write_text` cut short left a torn ~4 MB file
that was unreadable or, cut at a line, parsed as a shorter one. **An unreadable file is never rewritten:** when the file
cannot be parsed or is not a mapping, Sleep's writer, Stage 5.7 and `upsert_claim_edges` log it and write nothing, and
`repoint_edges` raises without writing it — a merge then fails, and the dedup sweep's transaction puts the merge's page
writes back (Stage 5.7 used to read such a file as empty and write the claim rows alone, dropping every other edge).

**Evidence spans (G118) — spans, not copies.** Every claim written since that slice carries
`evidence: [{episode, start, end, kind, hash}]`. `start`/`end` are character offsets into the source
document's *evidence text* (the body as `markdown_parser.parse` returns it, with the ```claims fence
stripped for an entity page, so writing a claim never stales its own span); `hash` is
`sha256[:12]` of that text, and a mismatch reads as `stale` rather than mis-highlighting. `kind` is
one of six: `user` | `assistant` | `page` | `speaker` (a meeting participant who is not the owner,
G134) | `media` (what a video said — a watch record's timed `video [m:ss]:` line, G140; its position
in the video is derived at read, never stored) | `reasoning` (the contributor's own inference:
`start == end == -1`, never a faked span); an episode's `evidence_kind: user|assistant` (a folder's
authorship rule, R-F2; a Claude memory export is always `assistant`, its lines being `system:`) overrides the line markers.
**A saved item's words are the page's (2026-10-29).** A bookmark, saved link, saved-list post, feed item, watched
day, tab group or calendar entry — known by its own record (`media_entity_id`, `url`, or a saving door's
origin/source: `authorship.is_saved`, never by what a line says) — reads as `page` everywhere except its
`## Why it was saved`, `## Saved because` and `## User note` sections (`evidence.PERSON_SECTIONS`), which are `user`;
a turn marker inside it (an agent's `assistant:` note) still reads as a marker. It is never stored: `authorship.of(fm)`
returns the declared `evidence_kind`, else `evidence.SAVE_KIND`, and every reader passes that as `override` (Stage 1,
promotion, project birth, ruling 42, the card rule, the Reader, search hits, the inbox tend). Spans already stored keep
their kind; the repair is a dry run awaiting the owner.
**A save a model reads is read as its author's (G245, owner 2026-11-24, `saved_reading`).** Stage 1 is told it is a saved
item whose "I", "my" and "the user" are the author's, dated by when it was posted (`posted`, else a feed's `published_at`;
`source_dates.saved_note`: older than 90 days is written as of its month, no date is never written as current) and not by
the day the person saved it; a claim whose located evidence is only the item's own words is observed by `external:<the
save's channel, else its site, else its link's host>` — per author, so two authors' claims never share a belief slot — and
is dated by the post day (`valid_from`); only a claim with a span in a section of the person's own words (`## Saved
because`, `## Why it was saved`, `## User note`, a `## Note` that is not an agent's `assistant:` line — by heading, never by
a line that reads like a turn marker, which `media_ingestor` quotes when it writes a description) is theirs. Nothing the
post says lands on the owner's page (an owner or self-reference entity is dropped when the save holds no words of the
person's; when it holds some, the entity keeps only the facts, aliases and status quote their own text contains as whole
words and loses its summary, history, links, questions and tags, which nothing locates; an endpoint of a relationship or
value is kept only on the person's own located words), no person page gains an alias from a post unless the person's words
say it (as a whole word, never inside another),
at most 8 entities are taken from one save, and a save raises no question (`ask_person` dropped). **A connector's post is a
description, never a note (X and Pinterest):** the text rides `RawItem.preview` into `## Description`, the episode carries
no `has_note`, and the tweet's `created_at` is its `posted` day. Episodes written the old way (`## User note` + `has_note`,
origin `x-bookmarks` or `pinterest`) are put right by `connector_text.repair`, committed alone before the index's own commit
so a later wake finds no revision; it is **on** (`connector_text.REPAIR`, with ruling 80's switch: it must run before a save is
read, and a bank with no such row changes nothing). `python -m api.scripts.connector_text_dry_run --bank <path>` (counts only;
`--ids` adds episode ids) still changes nothing whatever the constant says.
**What a save may add, and how much (G245, ruling 80's plan, Track 2c; `saves_bounded`).** A claim "rests on saves alone"
when its observer is somebody else's (`external:<author>`, never given to a claim with a span in the person's own words;
a quote nothing locates is the author's too, in a save with a reason as in one without — the safe side: a stranger's words are
never made Cicada's own reading or his, and two authors stating one fact in one run keep the first author's, `entities_to_claims`; and a claim Sleep wrote that every cited conversation of is a save with none of his words — a relation Stage 2's judge drew from two posts' descriptions, `reasoning` evidence — is the first such save's author's, `saves_bounded.attribute_to_authors`, in `claim_pipeline` right after Stage 1's projection)
and every conversation it cites is a saved item, a save he wrote a reason on included (the claim is still the author's);
one conversation of his also citing it makes it his. Three bounds, each one line to undo, derived on read from the episodes'
own records (an episode that cannot be read is no save), nothing stored. (1) **At most 12 open such claims on one page**
(`MAX_OPEN_CLAIMS`, in `claim_reconciler.reconcile_stage3` after the pass's placements, on the subjects a save-only claim
was placed on): the newest by the post's own day (`posted`, else `published_at`, else the save's day) stay, an older one is
closed with `valid_to` the day it was set aside, never deleted (git holds it; a re-read of it stays closed like any closed
claim), and a claim the person stated, or one a conversation of his also cites, is never counted or closed. (2) **The same
fact from several authors is one claim**: a claim's slot is keyed by its observer, so before placement a save-only claim
with the predicate, context and object of an open save-only claim by another author is folded into it (`_reinforce`: every
author's evidence and source, the first author's observer) instead of opening one per author. (3) **A name only saves
carried keeps at most 3 held claims** (`pending_store.hold`, `saves_bounded.MAX_HELD_CLAIMS`): a line every one of whose
conversations (`PendingEntity.episodes()`) is a save with no words of the person's takes a fourth at no price but the count; a
line any conversation of his names keeps `MAX_HELD_CLAIMS` of 50, and a claim already held is never evicted. Nothing is
silent: the claim pipeline returns `saves_folded` and `saves_closed` (the `save_folded` and `save_capped` audit entries) and
`saves_held_capped` (of `claims_hold_capped`, what a saves-only line refused), Stage 2 returns `saves_names_held`, and Sleep
carries all four into the `sleep_run` ledger row; each is also in a log line (the claim pipeline's for folded and closed, its hold summary for held-capped, Stage 2's complete line for `saves_names_held`) — integers, never a name or a word.
**An agent's saved note is the agent's words (ruling 50, owner 2026-10-29).** A note an agent saved through a tool door
— `cicada_save_episode` over stdio (`source: mcp`), the remote connector (`mcp-remote`), or `cicada save` from an
agent's shell (`cli` with the harness or session it ran in; the CLI stamps a Codex sandbox's harness too) — is known by
its own record (`authorship.agent_saved`) and read as `evidence.AGENT_KIND`: every span the markers would give the
person (an unmarked line, a `user:` line the agent wrote) is `assistant`; a `speaker:`, timed video or `attachment`
line keeps its kind. Derived on read like a saved item, so the existing notes read right on the next consolidation;
the person's own `cicada save` in their own terminal (no harness, no session) stays theirs. A claim resting on it is
`external:<harness>` (`entity_extractor.assistant_observer`); a quote of the person located in a captured conversation
still points at that conversation's own `user` span (G118). **Read beside its conversation (2026-12-11, `note_conversation`):** nearly every
such note was saved in a session whose transcript is here too, and each fact was stored twice in two wordings. Stage 1
now sees the note after up to 12,000 characters of that conversation (what was said before the note, held back like any
text an engine reads) and gives only what the note adds. The note itself is stored and searched as before.
One marker grammar, `evidence._marker`, reads
both line families, plus the chat importer's `attachment [<file name>]:` turn — the text Claude extracted from an
upload, every line quoted (`> `) so it can open no turn — which is `page`, never the person's words. One module, `api/services/evidence.py`, does the work for every writer: locate
is exact → whitespace-normalised → case-insensitive and **never fuzzy**; an unlocatable quote
becomes `reasoning` and **the claim is still written — provenance never blocks memory**. Legacy
claims carry no `evidence` and `to_dict` omits the empty key; there is no backfill.

**Prose item links (G118 sections, 1a-i).** `section_provenance.py` stores optional
schema-1 `section_provenance` frontmatter, without changing the YAML emitter:
`sources: {s0: "<episode> <12-character source hash>"}` and
`sections: {key_facts: {<12-character item key>: "<12-character text guard> s0:-1:-1:r"}}`.
Each item/source value is one scalar; span tokens are `s0:<start>:<end>:<kind code>`.
Codes `u/a/p/r/s/m` expand to user/assistant/page/reasoning/speaker/media. Reasoning
has `-1:-1`; spans have `0 <= start < end`. No copied quotes, claim references,
writer/cycle fields or stored `derived` rows. The source table deduplicates document/hash
pairs, including multiple revisions of the same episode, and refresh prunes unused pairs. A source keeps its key from
one write to the next (`encode(records, previous)`, G171, 2026-12-07): a new pair takes a key no longer cited (lowest
first, so a revised conversation's new body takes its old body's key), then the next number; the table is in key order.
Readers resolve keys only through the table, so the numbers mean nothing. Numbered by first use, one fact added near the
top renumbered every row after it: 72% of an ordinary night's entity diff lines were that renumbering.

The item key hashes `_normalize_fact(text)` for lookup; the mandatory exact text guard
prevents normalization from recertifying edited words. Summary is one item; list items
include indented continuations; in `article` (G194) each paragraph — a run of non-blank lines that are not a `### `
title — is one item, the same row the app draws. The article writer records, per paragraph and for the lead, the
evidence rows of the inputs that paragraph validly cites (spans first, at most 16), under its exact text: one click
from a line to the conversations its facts and claims came from; an edit unlinks the paragraph, never recertifies it.
History lines carry no rows (Stage 1 records summaries and facts only), so a paragraph written only from History is
unrecorded and opens the page's own Where this came from. Duplicate/ambiguous normalized bullets are not attributed.
Editing one of 120 bullets leaves 119 links; reordering preserves them. The server parses
headings outside code fences, accumulates duplicate headings and supplies Unicode code-point
body ranges. Claims never enter fingerprints. Any code fence still open at end of the body
makes its opening section and any hidden stored sections unavailable. Refresh preserves
those records with their original guards if either the original or final body cannot be
read; repairing the fence restores only exact matches, without renewing attribution.
Closed malformed or repeated claim fences do not make prose unavailable. Empty/missing
sections with stored records report zero current items and unmatched-record counts.
Unknown/malformed schemas survive writes and fail closed on read.
No backfill: absent, changed or uninstrumented prose stays unrecorded; git retains prior records.

G194's opt-in orientation writer composes facts deterministically, retaining exact surviving
guards and selected incoming fact records. Rephrased Summary and date-prefixed repair items
are unrecorded. The prose-repair dry run preserves raw claims fences and unknown metadata in
scratch candidates only; it has no bank apply phase (see `capture-and-sleep.md`).

The bounded writer selects provenance from the actual surviving Summary/facts: an exact carried
fact kept as Summary retains its source rows there, and a displaced orientation already retained
as a fact gets no duplicate History copy. Normalization alone cannot certify changed text.

The 150-bullet/80-episode plus Summary fixture measures **10,739 bytes / 238 YAML lines**;
three spans per item and three revisions per episode measure **22,518 bytes / 398 lines**
with the production emitter. Gates are 16 KiB primary, 32 KiB dense (no runtime link truncation).
Raw agent detail still includes the metadata, approximately 2,685/5,630 added tokens by
characters/4; this is an estimate, not model usage. Default detail elision remains a decision.

**Events (G141).** Two predicates, `happened` (ongoing | done | dropped) and `milestone` (planned |
done | missed | dropped), with four optional fields omitted when empty — `status` (as of
`valid_from`), `target` (a milestone's planned date; expiry never reads it), `participants`
(`[{role, surface?, entity?, url?}]`, a closed role set; `surface` is an exact substring of the plain
sentence — no wikilinks in YAML) and `date_basis` (stated | turn | episode | person | written). A
done happening is **born closed** (`valid_to == valid_from`), so every reader that treats open as
current stays right; the history readers call `claims.is_event` (a grep gate enforces it). Events are
not records: they stay in FTS and citations, where they read as dated happenings,
never 'no longer current'. A milestone's slot is `(subject, milestone, slug)` across observers — the slug is its
`object`, never its `context`. Event cardinality is multi and lives in code. **Only `progress.py`
writes an event**: `write_claim` refuses the predicates, `claim_pipeline` relabels a stray label.
Dates are decided by `when.py`'s closed table; nothing relative is stored. `companion_app` is a
human origin (G141 R-PJ18): only `routers/projects.py` sets it (and the synthetic demo, which replays
app writes), no MCP tool accepts an `origin`, and `is_human` protects the person's milestones and Log
entries — an agent's different state on them coexists with a divergence item.

**Stated ends (G140).** A claim may carry `expected_end` — the date the fact itself says it stops
being true — and a G17 `due` claim's ISO-date object is its own. An agent writes it through
`cicada_write_claim`; Stage 1 through a relationship's `ends` (W7, above). A restatement carries its end onto the
claim it restates, except an agent's onto the person's own (`is_human`; review of #459), as an agent's ending never
closes it. Never a future `valid_to`, which
every reader takes to mean *closed*. Sleep's engine-free tail closes such a claim the day after its
end (`claim_expiry`), in its own `Expiry <date>` commit (`Cicada-Author: cicada`, trigger
`sleep/expiry`); a failed commit restores the pages rather than leaving them for the next
`git add -A` writer. An agent withdraws a claim IT wrote with `cicada_retract_claim`: the claim
closes and a born-closed `retracts` record keeps the reason and any cited words; a human or Sleep
claim is never an agent's to withdraw.

**An edited source revises its own claims (G104, owner 2026-11-03; `episode_revision`, `capture-and-sleep.md`).** When
Sleep reads an episode it already consolidated, edited in place since, it diffs it against the version git holds as
the one Sleep read. Spans minted on that version are **re-anchored**: the cited words are located again in the matching
lines of the new body (`evidence.locate`: exact, whitespace, case-insensitive — never fuzzy) and take the new
offsets and body hash, so they read `current` instead of `stale`; one whose words are gone stays as it was and reads
`stale`, which is the truth about that source. A claim whose ONLY support was such a span is closed, never deleted:
superseded by the new value the same revision states on its slot (no conflict question — the source corrected
itself), or else withdrawn by a born-closed `retracts` record written by Sleep (`authored_by: cicada`, evidence
`reasoning` on that episode with the revision's body hash, so the record names the revision that dropped it). A claim
another conversation also says (before the read, or in the same batch), one the revision says again even in words that
do not locate, the person's own, an agent's write (`recorded_ts`), an event, or anything a capped transcript's slid-out
turn said is never closed this way. A withdrawn claim restated later is a fresh assertion, as
for any withdrawal. **A span minted on a version Sleep never marked read (2026-12-08)** is placed the same way, from
the version git holds under its own hash (`episode_revision.place_older`, `minted_versions`): a session that grew while
Sleep read it is committed unread, so the version its spans name was never "the one Sleep read", and those spans,
skipped by the re-anchor, read `stale` for good (measured on the live bank: 3,302 of 26,815 spans stale, 836 of them
minted on an unread version). Its words gone, such a span stays as it was and never closes a claim. Spans stale from
before re-anchoring existed were moved once by `scripts/stale_spans_repair.py` (`span_repair`: a per-span plan of ids
and offsets, `moved` / `no_match` / `no_version`, then only the `moved` rows written in one `cicada` commit under write
admission, refused while Sleep runs); one that does not move is left `stale`, never guessed.

<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: decay and delete

### Temporal decay
**A fact fades by its own class (ruling 94, ROR-129):** the page's class is not the fact's (`storage.md`, "Decay classes").
An evergreen page never fades, asks or archives, but `_decay_claims` charges each of its facts at the fact's multiplier
(its own class, else `active`; a media page's never; a fact nobody has read for a class yet, never). It raises no page-level question; a fact the model judged long-term
asks about itself after a year unsaid through `still_questions` (`long_term`). Stage 1 proposes the class per fact in any
language (`fact_class`), on every fact. A fact no model has read for one is read in Sleep's tail on a plan and charged its
real age in the same commit (`fact_class_pass.run_tail`, trigger `sleep/fact-classes`; `storage.md`). A fact that never
fades keeps its clock at when it was said; the read day is never stamped.
Absence of mention IS a signal, and **how often something came up sets how fast its absence
counts** (G147). **Age counts from when it was said** (owner ruling 2026-10-09, amending G170's "an import is not
silence"). Silence is measured from `max(last_referenced, decayed_through)` in two parts (`decay_policy.silence`):
**proven silence** — from the last mention to the day Cicada read it (a page's `learned_on`, a claim's
`recorded_at`) — is charged in full, once: the run that read the mention read everything waiting, so the gap is the
person's, never an outage; **live silence** after that day is charged at most one week per pass
(`MAX_DECAY_DAYS_PER_CYCLE`, the watermark advancing only by what was charged — TODO ruling 1), so a gap between
runs is worked off over several. Both are charged
at **base × f(w) × the bank's per-type pace**: the base is the decay class's rate or an explicit
`decay_rate:` (G66); `w` is the number of distinct ISO weeks among the page's `source_episodes`
dates plus the weeks the person answered *keep* to a decay question (`kept_on`; every unparseable id
together counts once); `f(w) = max(0.25, 1 / (1 + 0.6·ln w))` (`decay_spacing_alpha` /
`decay_spacing_floor`) — fifty mentions in one afternoon are one week, and a page that came up across
twelve weeks fades about 2.5× slower. The per-type pace comes from `<bank>/_decay_tuning.yaml`,
written only when the person applies a suggestion in Settings → Privacy & data; suggestions are derived from
the bank's own decay answers in git history (`GET /memory/decay-suggestions`) and never applied on
their own. One function, `decay_policy.effective`, serves the pass and the entity wire's derived
`decay` block. Claims fade the same way (`claim_reconciler._decay_claims`: weeks from the claim's
episodes and cited `ep_*` documents plus the subject's keeps; session ids carry no date and never
count). **One-offs archive, repeats fade** (owner 2026-10-09, after the first dry run on a real bank would have
archived 79% of it): proven silence alone never takes a page or claim resting on 2+ distinct dated conversations
(`decay_policy.conversations`; a memory export entry and a save with no words of the person's are not one) below 0.39, just under the question line
(`decay_policy.proven_floor` = decay-question threshold − 0.01, applied by `decay_policy.charge`) — it stays
`decaying`, dimmed and on the graph, and only live silence after Cicada read it carries it on to the archive line, at
the normal pace (at the default `active` pace, about 38 days for two conversations in different weeks, 52 for five,
66 for twelve; 27 when both fell in one week). A one-conversation page or claim falls freely. A create stamps
`decayed_through` at the content date and `learned_on` at the cycle's day. **A mention never lowers:** on a page
not yet settled (proven silence still owed — read earlier in this run, or in one that stopped) a later mention moves
`learned_on` and the age counts from it; on a settled page, a mention from a conversation dated on or after its
watermark (one no charge has covered — every live mention) revives it (`max(current, 0.6)` whatever its status —
since the read-on-time ruling an active page below 0.6 is raised too — and `active`) and restarts its clock when it
was said: the gap until Cicada read it is proven silence, charged once by the pass that settles it, never below where
the page stood before the mention (`confidence_before_mention`, kept only until then; never on an evergreen page).
**The day it was said** (ruling 34, follow-up 2026-10-22) is the conversation's local day: a page's `created`,
`last_referenced` and new-mention day come from its conversations' timestamps through `source_dates.stamp_day`
(`conflict_resolver._said_day_string`), a claim's `valid_from` through `source_dates.episode_day`. Only that attribution
moved — no rate, floor, cap or watermark rule changed. A claim id hashes its `valid_from`, so re-reading a conversation
said between local and UTC midnight mints a new id for the same belief; Stage 3 recognises a re-read by what the claim
says, not only its id (`claim_reconciler._reread_twin`: closed, not withdrawn, same slot and object, and every
conversation it was heard in already cited), so a closed claim stays closed and an ending is never recorded twice —
except one closed only by its own conversation's correction, which a revision of that conversation states again
(2026-11-25, `_edited_back`, "A stale date beside the corrected one"). A claim's *said* day (`decay_policy.latest_said`, `mention_weeks`,
`inbox_tend._said`) still reads its episode ids' day: local for every id minted since 2026-10-22, at most one day early
for a hook capture minted before it in the window between local and UTC midnight (left: it needs a header read per
episode inside the decay pass; the trigger is a page seen fading a day early).

**Read on time** (owner 2026-10-16): a conversation dated *before* the watermark and read late — a newly connected
source's history, an export imported after the page was known — counts as if Cicada had read it the day it was said.
Its source and its week count at once; the newest such conversation the page does not already credit is kept in
`read_late` until the decay pass, which places it (`conflict_resolver._revive_on_time`, `decay_policy.on_time`):
revived to 0.6 on the day it was said, less the silence since — proven silence (floored for a repeat) up to the day
Cicada read the page's previous last mention (`learned_on`), live silence after it in full — through the watermark
plus at most one pass of live silence (`decay_policy.through_day`, ruling 1; through today for an archived page, whose
watermark stopped the day it archived). Only raises; the status rises with it (archived → decaying → active), the
watermark moves to where it was charged, `last_referenced` to the newest mention, `learned_on` stays. So a page last
heard 2026-09-01 and decaying, that a newly connected chat mentioned on 10-13, read on 10-16, lands where reading the
chat on 10-13 would have left it: revived on 10-13 and faded for three days. A mention from long ago revives nothing
its age would not have kept alive (an older-than-latest mention never lifts; a 2024 mention placed today lands far
below where the page stands). A lift its age leaves below 0.4, heard more than a week late, is `faded_by_age` (never
asked); one back above 0.4 drops the mark and is asked like any page when live silence carries it across. Because only
the newest late mention matters and it is placed at the drain's final pace, the order late conversations are read in
and the batches they fall in never change the result; across separate runs only the spacing factor can differ (it
counts the weeks known when a silence is charged, G147). When an older conversation makes a one-off its age faded
(`faded_by_age`) a repeat, the page is also lifted to where the two conversations read in one run would have left it:
the repeat floor less the live silence from the day its age was settled to today (`_lift_to_repeat_floor`; only
raises, archived → decaying where it lands at or above 0.2), so how imports split across runs never changes the
result. Claims follow the same rule (`claim_reconciler._reinforce` → `Claim.read_late` → `_place_on_time` in the
decay pass): a late restatement is placed on its day from its own confidence; a settled claim restated after its
watermark but read on a later day is also placed on the day it was said, charged the proven silence since and never
lowered — so a page and its claim from the same late capture land alike. Nothing is charged mid-drain (the batches before the last
run with `decay=False`), and the pass that charges decay also settles the pages its own batch creates or references
(the change's `settle` directive, applied by `apply_changes` on the page as merged, in the commit that writes the
page) — so a page said in 2024 and again in 2026 ends the drain alive whatever the order the two were read in or
where the batches broke, and a one-off from 2024 is archived on the day it is read. **What ruling 1's cap still
protects:** a page nobody mentioned during a gap between runs (an outage, a paused schedule) — its silence is
charged a week per pass. A page first heard of in a conversation from during the gap is charged its whole proven
gap at once (floored if it is a repeat); a page Cicada already knew and that was mentioned during the gap restarts
its clock instead. Claims follow the same rules (`claim_reconciler.claim_silence`, `_reinforce`): a claim minted
from a dated conversation stamps its watermark at that day; a restatement of a claim not yet settled follows the
latest mention; a settled claim restated in a conversation dated on or after its watermark (an agent's live write,
with no dated conversation, counts as said today) gets the higher confidence and a clock restarted today (said on an
earlier day, the restored confidence is placed on that day, as above); an older restatement is placed on its day
(read on time, above); a memory entry adds the source only. A subject read this pass is charged its proven silence only.
Only Sleep charges claims: the agent and progress writers reconcile with `decay=False` (G85), so a restatement they
record from an older conversation is placed by the next Sleep decay pass. A claim with no dated
conversation keeps the old anchor (`recorded_at`, else `valid_from`). **A question fires only when live silence
carries a page or claim across 0.4** (`decay_policy.asks`). One that its own age took below the line — proven
silence charged in a pass, the mention read more than seven days after it was said (`decay_policy.heard_late`) — is
marked `faded_by_age` (a page's frontmatter key, a claim's field) and is never asked about as live silence continues:
it archives quietly at 0.2, counted in Stage 3's one summary line. A page read late but still above 0.4 after its age
is asked when live silence later carries it across; a new mention clears the mark. Existing banks are charged once by the person's own
`api/scripts/recompute_decay_by_age.py` (`age_recompute`), with the same floor: dry run by default (counts by type
and by the age of the last mention, `would_archive`, `would_decay`, `floored_repeats`, `would_be_asked` — only pages
read within a week of being said; everything else it lowers below 0.4 is marked `faded_by_age` — and claims), `--apply` refused while Sleep runs, one `cicada` commit (`trigger:
maintenance/decay-by-age`), the day a page was read estimated from the git commit that added it, only changed claim
lines rewritten, a second run a no-op. What the old late-read rule left faded is placed on its day once by
`api/scripts/recompute_read_on_time.py` (`read_on_time_recompute`): the old rule's one mark is a `last_referenced`
later than `learned_on` (every other path moves `learned_on` to the read day), a claim's latest dated conversation
later than its `recorded_at`; the dry run counts, overall and by type, `read_late`, `lifted` (`to_active`,
`to_decaying`, `still_archived`, `faded_by_age`) and `claims_read_late` / `claims_lifted` (a claim is placed from
0.6, its late restatement's confidence not being stored); `--apply` is one `cicada` commit (`trigger:
maintenance/read-on-time`), refused while Sleep runs, only raises, a second run a no-op. A mention said the very day
its page was last read is indistinguishable from an ordinary one and is left alone.
**Which class a page gets (2026-11-23).** The rate above is `base x f(w) x pace`, and the base is the page's decay class, which
Stage 1 proposes per entity. The class is about the *thing*, not about a fact in it: `volatile` is a short-lived thing (an
event, a trip, an application, an errand, a decision still being made), `active` the default for the people, companies,
projects and tools the person has a relation with. A fact in motion about a lasting thing — a sister moving flats, a friend
promoted, the job the person just started — is a claim with its own dates and closing and never makes the page volatile;
`decay_policy.agent_class` refuses `volatile` for `person`, `company` and `project` (`storage.md`, "Decay classes").
Nothing about the rates, the thresholds, the repeat floor or the one-week cap moved, and pages already in a bank keep their
stored class. The benchmark scores it with no model (`benchmarks/consolidation/fading.py`): the people and things the
person keeps coming back to are not under the question line at the clock, the job held stands above the job left, and the
finished bank is aged forward (a copy, Sleep's decay step alone, a pass a week) to list what a fortnight and six weeks of
silence would raise a question about or archive.
**A memory export entry is facts, not activity** (owner, 2026-10-08). A `source: claude_memory` episode is a summary
of the person dated by the export entry's `updated_at`, not by when anything in it came up. `episode_time` is the one
predicate: such an episode is no week in `w` (page, claim and card alike), and Stage 1 hands Stage 2 its entities
with no timestamp or day and `untimed: true`. A change made only of memory entries creates a page with **no
`last_referenced`** (`created` and `decayed_through` are the cycle's day), and on an existing page moves neither
`last_referenced` nor `decayed_through` and recovers no status; its facts, claims (with their `valid_from`) and
`source_episodes` are written as usual. Any real conversation in the same change dates it as before.
**A feed item is facts, not activity either** (TODO ruling 39, owner 2026-10-24). An RSS/Atom item is dated by when it
was published (its `timestamp` and id day, `published_at`) and records when Cicada received it (`received_at`);
`episode_time.is_feed_item` (`published_at` set, or `origin: rss` for the items written before, dated their poll day)
makes it untimed by the same rule, so a new subscription's back catalogue is neither a burst of mentions today nor a
page started years ago: what decay reads is the page's `last_referenced` / `decayed_through` / `learned_on` and the
dated ids among `source_episodes`, and a feed id is never one of them. Stage 1 is told the item's published day and
that it is the publisher's text (`source_dates.feed_note`), not an assistant's summary.
Below 0.2 → `status: archived` (the page stays in `entities/`); below 0.4 → a decay nudge when live silence carries it across (never for what its age took there).
Mentioned again → promoted back at `confidence = max(current, 0.6)` on the day it was said, read live or late (read
on time); a mention never lowers, and one from long ago revives nothing its age would not have kept alive. Evergreen
entities (the owner's page among them) skip all decay math. **Confidence does not rank recall:** search puts archived pages last and otherwise ranks
by relevance (`search_service._page`'s sort key and the per-kind cut's archived tier); whether
confidence should weigh in is a question for G148's benchmark pass to measure before anything
changes.

**A feed item is an episode and an index row, never a page** (ruling 62, owner 2026-11-04; confirmed 2026-11-07).
`media_ingestor.write_prepared` writes, for an `origin: rss` item with no note, reason or agent behind it
(`is_pageless`), only the episode (`media_entity_id` empty, `processed_by: index`) and its `url_index` row (empty
`media_entity_id`, the poll's `feed` stamp still lands on it). Its Sources row is the episode's (`channel_items._feed_episode_rows`,
filed under its feed by the stamp, opening in the Reader like a watched day); the overview counts and splits it
(`pageless_feed_episodes`). A page an older poll made lists as before. A save that arrives with a reason or note for the
same link makes its page (`existing_hash` treats a page-less row as no page); a bare re-save stays a duplicate. Only feed
items: a bookmark, tab group or saved link keeps its media page.

---

**The person's Delete (ruling 97, `episode_delete`).** One confirm on a Chats row or a Sleep waiting card (the phone's
capture detail too). `sensitive_flags.keep_older` commits the files as they are and checks `HEAD`; then each episode
keeps only `KEPT` (who and when) plus `deleted: {at, by, read}`, with an empty body and the empty body's hash. An unread
one gets `processed: true`, `processed_by: deleted` and is never read; a read one keeps `processed` and gets no
`revised` record, so Sleep never treats it as a revision and what it taught stays (`source_spans.removed_at` returns the
day, `deleted()` says it was the person's, and every door words it "deleted by the person"). `.awake/<id>.json` goes;
`sensitive_flags.forget_in_indexes` rebuilds the word index and deletes the vector passages. Nothing brings it back:
`episode_staging.stage` skips a draft for a deleted episode, and `transcript_capture.write_session` / `turn_capture`
answer status `deleted` (no write, no awake read) for a session that goes on. Tests: `api/tests/test_episode_delete.py`.

**Delete, and forget what only it taught (ruling 98, `episode_forget`).** Delete's second choice. `plan(bank, ids)`
reads only: a page citing the conversation is removed when `revision_cascade.support_of` finds no support once the
conversation is set aside (its claims citing only it ignored; the conversation never counted as an import) and no
other page names it in a line the forget keeps (`named_elsewhere`). The plan holds ids, names and days only
(`Plan.to_dict`). `transform(rel, text, plan)` is pure and is the one rule, for the working tree now and for every older
version in a hard delete: a removed page and its ledger go; a kept page loses the conversation from `source_episodes`,
`related` entries naming a removed page, claims every citation of which is a forgotten conversation or that point at a
removed page, the conversation's citations on every other claim and in `section_provenance`, prose items every source
row of which was forgotten, History lines dated on the conversation's day that name a removed page, and Links/Related
lines naming one (whole-word, case-insensitive, never fuzzy); `graph_edges.yaml` loses rows touching a removed page,
carrying a removed claim's id, or (claim-less) equal to a removed claim's triple, edited row by row so every other byte
stays; hubs and `_index.md` lose their entries; `pending_entities.jsonl` follows `pending_store.withdraw_episode`'s rule;
`_redirects.yaml` loses entries to or from a removed page; an inbox item about a removed page, or raised only from the
conversation, goes. A file no rule touches comes back byte for byte (a cheap text check first, `may_touch`). `apply`
commits the files as they are (`keep_older`), writes, re-stamps a changed ledger, commits as the person
(`chats/forgotten`), rebuilds the word index and deletes the vector passages naming a removed page. Counts only, in
every answer. Tests: `api/tests/test_episode_forget.py`.

**Recently Deleted (ruling 98 (2), `recently_deleted`).** Every Delete — the routes above, `POST /recently-deleted` from
anywhere the app shows a conversation, and the phone's — goes through `recently_deleted.delete`, which leaves one entry
in `$CICADA_HOME/recently_deleted/<bank key>.json` (0600, outside every bank): ids, the deletion's own commits (the
`chats/deleted` commit per conversation and the `chats/forgotten` commit), the forget's plan, counts, and the first
conversation's title and day for the list. It expires 30 days after. **Restore** undoes exactly those commits, file by
file, by a three-way merge of each file's current text with the change undone (`git merge-file`, as `git revert` would),
so what was written since stays; a file that cannot merge cleanly refuses the whole restore with nothing written. It
commits as the person (`recently-deleted/restored`) and withdraws the entry's tombstone. An agent's `cicada_forget`
files a `requested` entry instead; the person's Delete runs it under the same id, Dismiss drops it and its tombstone.

**The tombstone and its mask (ruling 98 (4), (A)-(C), `delete_tombstone`).** A delete tombstones its conversations'
ids, a forget also its removed pages' ids and distinctive names (four characters or more, held by at most three read
conversations), as BLAKE2b keyed hashes of the folded words in `$CICADA_HOME/tombstones/<bank key>.json`, the key beside
them (0600); never a name in the clear. A turn that names one (whole words, one to six) is replaced by `[a turn about
something the person deleted]` under its speaker marker — a paragraph where a capture has no turns — on every path
that builds a body: `transcript_capture` (every recapture again), `turn_capture`, `episode_staging.stage` before the
render and hash (so a source re-sending the same words hashes as unchanged), and `mcp_tools.save_episode`; Sleep runs
`mask_loaded` on each batch before it reads, after G235's re-apply. When a delete is filed, `sweep` masks the
conversations still waiting to be read, moves their turn offsets and content hash, and commits
(`recently-deleted/masked`); a forget then plans again, so a waiting request to forget — or an agent's session about it
— never keeps the page alive. The tombstone outlives the emptying (A); Restore and Dismiss withdraw an entry's hashes,
and a turn already masked stays masked. Tests: `api/tests/test_recently_deleted.py`.

**Emptying is a hard delete (ruling 98 (2), `hard_delete`, `history_purge`).** An entry leaves Recently Deleted on the
person's Delete Now or Delete All, or by itself 30 days after the deletion (a pass a few minutes after the backend
starts and every six hours, never while Sleep writes; an agent's waiting request is never emptied). Emptying removes
the deletion from everywhere Cicada itself keeps a copy:

- **History.** Every commit is replayed (`git fast-export --all --no-data` into `fast-import --force`, same
  repository). Older versions of a deleted conversation become the stub the tip holds. A page the forget removed
  leaves every commit. Every other older version that holds one of the deletion's ids or names goes through the
  forget's own rules (`episode_forget.transform`), the tombstone's mask for every conversation
  (`delete_tombstone.mask_document`), and a line scrub of the removed pages' names the memory no longer holds anywhere;
  commit messages lose those names too. A blob equal to the tip's is never touched, so the memory as it is now is the
  same tree byte for byte. That is checked, and on any difference every ref goes back. Then `reflog expire` and
  `gc --prune=now`, and every replaced blob is checked gone (`objectsLeft`). A file in the bank naming a commit by id
  is brought to the new id in one commit of its own. **Every older version of every conversation** is also checked
  against the tombstone's hashes of what the person confirmed (`settled_index`; an agent's request still waiting never
  counts): a work session recaptured since, whose turns about the deletion have left the capture window, keeps no
  version naming it (fixed 2026-12-04: an emptying first passed conversations it had not masked at the tip; about three
  minutes on a 35,000-version memory). **Delete All with nothing listed** masks any such version an earlier emptying let
  through, the same run with no entries; with none, it changes nothing.
- **Outside the bank.** The word index is rebuilt; the meaning index forgets the passages and is vacuumed. Log and
  telemetry lines naming a removed id or name are dropped in place. The page-read counter loses the removed pages'
  rows and is vacuumed. Sleep's per-commit change cache goes (its commit ids are gone). The derived stores, the
  continuity index, the site lookup cache, the capture-sync record, and the logos, previews and pictures of removed
  pages go too. So does the page-header snapshot a restart reads (`header_snapshot`); every cache kept in it
  writes out only files the bank still holds, at the version read, so a removed page never comes back on its next save. Every other store naming commits by id (Sleep's runs, Recently Deleted, sync) follows the new ids.
- **Copies.** The home republishes its log from the rewritten history (`sync_log.publish_from_here`) and raises a purge
  counter, `/sync/status`'s `purged`. A replica that falls behind it throws its copy away whole (objects, set-aside
  refs, indexes) and copies the home again (`replica._copy_again_if_purged`), never a reconcile, which would set the old
  history aside and keep it. The phone keeps no copy (only its pairing).

**Every file has a rule or a reason (21 Dec 2026, `forget_reach`).** The forget had two hand-kept lists of files, and a
new file joined neither: a held skill (`pending_skills.jsonl`) kept its description, at the tip and in every version, after
the only conversation behind it was deleted. Now `forget_reach.BANK` names every file a memory holds and `HOME` every
store in `$CICADA_HOME` that `home_areas` says can hold words, each with what a deletion does and why, and
`test_forget_reach` fails on one in neither. A bank file nobody declared still loses the records naming a removed id.

| Where | Delete | Delete and forget | Emptying (by hand, or after 30 days) | Older versions |
| --- | --- | --- | --- | --- |
| The conversation; a locked note's words set apart (`sources/locked_notes/`) | words go | words go | nothing more | the stub, or gone |
| Pages, ledgers, hubs, `_index.md`, `graph_edges.yaml`, `_redirects.yaml` | stay (97) | what only it taught goes | nothing more | same rule |
| Inbox, open, settled and decided; `clarifications/`, `nudges/` | stay | its questions go, and any question an answer of which only it gave | nothing more | same rule |
| `pending_entities.jsonl`, `pending_facts.jsonl`, `pending_skills.jsonl` | stay | its lines go, and its items in a shared line | nothing more | same rule |
| `sources/chat-follow.json` | stays | an ask it raised goes; a chat the person said yes to stays, without its words | nothing more | same rule |
| Bookkeeping by id (`_merge_rejected`, `_same_name_doubts`, `_claim_watermarks`, `_decay_held`, `_still_answered`, `_contacts_rejected`, `project_groupings`) | stays | rows naming a removed page or claim go | nothing more | same rule |
| `_chats.yaml`, `meetings/speaker-names.yaml` (what the person said about it) | stay, for Restore (a chat's own Delete clears its marks) | the same | its rows go | same rule |
| `_state.md` (recent titles) | rebuilt | rebuilt | rebuilt first | one naming it becomes today's |
| Word and meaning index, `.awake/` | forget it | forget it | rebuilt, vacuumed | not in git |
| Queues, readmes, people's photos, logos, previews, lookups, Sleep's own runs, answers kept for a resend | stay | stay | the smallest record naming it goes, by file, row or database line | not in git |
| Calls kept for a takeover (`admitted.jsonl`) | stay (8 days at most) | the same | any that carried its words goes | not in git |
| Primers (`handshake/`), page headers with a stopped save's leftovers, derived stores, the continuity index | stay | stay | dropped, built again | not in git |
| The number vault | stays | stays | a number only it said goes | not in git |
| Scratch an engine or an export left over a day ago; the chat's thumbnails | stay | stay | removed | not in git |
| Logs, telemetry | stay | stay | lines naming it go | not in git |

An id or a title another conversation still has (one chat's other days) is never taken as a sign of the deleted one, and
a title is matched only as a whole value, except in a file that is rebuilt. **On a copy** (`replica`), the copy is made
again and this computer's own stores are swept too (`hard_delete.clean_copy`): the home never says what went, so the
pages are read from the two histories. A plain Delete removes no page, so there a copy drops its caches and nothing else.
Backups follow the home's purge map (`storage.md`).
A delete whose commit failed is committed before the rewrite, which keeps what the last commit holds; when it still
cannot be, nothing is emptied and the app says so.
**Nothing runs unless a deletion is due**: the timed pass reads the list and writes nothing while it is empty or inside its
30 days. **Scratch** goes only by the exact names Cicada's own writers give (`forget_reach.LEFTOVERS`): `engine-scratch/codex/call-*.md|json`,
`engine-scratch/<cursor|opencode|grok|antigravity>/call-*/request.md` and `.cursor/cli.json`, and `exports/cicada-<memory>-<time>.zip[.age]`.
Any other file there stays, whatever its age, and a link is never followed.

The tombstone stays, keyed hashes only (98 (A)); the entry and its plan go. **Resumable**: a journal
(`$CICADA_HOME/recently_deleted/<bank key>.purge.json`) holds the entries and the step reached (`rewrite`, `prune`,
`outside`, `publish`). A stop is taken up by the next emptying or the next pass, and the rewrite itself is all or
nothing. **What Cicada cannot reach**, and the app says so: the original source (an export file, the chat app, the
service a conversation came from), Time Machine or any backup the person made of their Mac, and anything already sent
to a model provider (what an engine read while Sleep ran). Tests: `api/tests/test_hard_delete.py` (a synthetic bank
with a long history; every object of the repository checked).

**A deleted bank is one more entry (ruling 98 (2), G139; `bank_trash`).** `DELETE /banks/<name>` moves a bank to
`<root>/.trash/<name>-<UTC stamp>` and drops it from the registry; the stamp is the day it moved and the 30 days count
from it, the same date arithmetic as a conversation's (30 left on the day it moved, emptied from day 30). Before this
nothing emptied `.trash/`. It is the same sweeper: `hard_delete.schedule`'s pass (a few minutes after start, then every six
hours) and the person's Delete All and Delete Now go through `hard_delete.start(root=…)`, which first calls
`bank_trash.purge`. A purge is a plain recursive delete of the bank's folder, its own `.git` included, and the number
vault parked beside it (`<dir>.numbers.json`, ruling 55); it needs no history rewrite because the whole bank leaves.
`GET /recently-deleted` lists each as `kind: "bank"` (title = the bank's name, `counts.bytes`, `day`, `days_left`; never a
page) and the app draws "Deleted bank · 12 MB · Dec 1" with Delete Now and no Restore: no restore route exists (a bank
returns when its folder is moved back by hand, `phone_numbers._restore_parked`), so none is invented. Only a direct,
non-symlink child of `.trash/` named `<slug>-<YYYYMMDDTHHMMSSZ>` is ever touched, and never one a registered bank
resolves to; an unreadable registry empties nothing; a computer that keeps a copy (`replica_guard`) empties nothing. The
purge needs no write admission (no bank is open), but the daily pass, like the rest, waits while Sleep writes. Tests:
`api/tests/test_bank_trash_purge.py` (moved → kept on day 29 → gone on day 30; Delete All at once; the guards).

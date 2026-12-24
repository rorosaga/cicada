<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: pages as articles and reminders

### Pages as articles (G194, 2026-10-09)
The owner: "i dont get yet why the consolidation as wikipedia articles of stuff still doesnt fill like this?" — pages
read as fact sheets (a one-to-three-sentence Summary, then Key Facts bullets), because the merge prompt capped the
Summary by type, the orientation writer rewrote only the Summary under the 600-character budget, and nothing turned
a page's facts into connected writing. The direction (owner, after gbrain and Cognition's agent memory): stop
constraining the prose; git is the safety net, the claims and the dated timeline are the record.

- **Shape** (`storage.md`, *The body*): the Summary lead and a canonical `## Article` of `### ` prose sections with
  inline `[[links]]` above the line, rewritten freely; the record below (Key Facts, History, Links, Open Questions,
  Related, claims), unioned deterministically and never shortened. Key Facts stay: they are not claims (claims come
  from relationships and agent writes), so they are the record the article is compiled from, each with its G118 row.
  The `article` frontmatter stamp marks the prose as the writer's; an edit makes the page the person's.
- **The writer** (`entity_article`, `CICADA_PAGE_ARTICLES_ENABLED`, off until the owner reviews the numbers below,
  like the synthesis switch): in Stage 3, a machine page that gains anything (the re-read gate still applies) and
  that the writer takes (`entity_article.worth_writing`) gets ONE JSON call in place of the synthesis call (and, since G98, no contradiction call). The writer takes a page resting on 2+ conversations once the update lands, or —
  since 2026-10-17 — one on a single conversation whose record already holds `CICADA_PAGE_ARTICLE_MIN_MATERIAL` (4)
  inputs: facts, dated lines, current claims, open questions and what this update said, never the page's own earlier
  prose or its links. **A new page is born an article** on the same test (`conflict_resolver._create_job`: one call,
  no contradiction call — nothing to contradict; Stage 5 composes it with the same `entity_article.compose` from an
  empty page). Below the floor a page is a stub: a lead and a fact or two, which an article would only restate — the
  deterministic merge, no call. A page whose prompt is over `CICADA_PAGE_ARTICLE_MAX_INPUT_CHARS` (60,000) is fitted, never
  clipped mid-input (`entity_article.fit`, owner page 2026-10-14): claims sharing a predicate and an object fold into
  one input (the latest text, how many conversations said it, first and last day, every evidence row); then claim
  inputs are left out — a log's (`entity_body.is_log`: a predicate the stems positively call activity, in a family held
  for more than 3 objects; when unsure, a fact) before a fact's ("studies at") or one about a person page (who is in a life is never a log), the fewest conversations and the
  longest ago first — then History lines, oldest first; this
  update's words, the earlier lead and article, facts, questions and links never; LINKABLE keeps the names a kept
  input mentions. The record keeps every claim and line. Only a page whose own record is still over the budget
  keeps the deterministic merge if it has an article, else today's path.
- **Uncapped (owner 2026-10-17: "It's not that I want a huge page for each thing. It's just that I want to kind of
  uncap what the agents can write to.")** Measured on the owner's bank (non-archived pages, prose words outside the
  claims fence; real values redacted beyond these counts): pages with an article, median 454 words (p90 1,092);
  pages without, median 45 (p90 154); 767 of 4,693 under 40 words. The article writer had no length cap — the thin
  pages were the ones it never ran on: promoted on one conversation, and new pages (a create never got the writer,
  only a later update did). What limited a page, and what was done:
  - *The 2+ conversation gate* → lifted to the material floor above, for updates and creates alike.
  - *Stage 1's "usually 0-5 facts"* and "a short wiki article" → "as many facts as the conversation establishes
    … never pad": the article is compiled from what Stage 1 extracts, so this is the per-conversation lever. Not
    measurable offline (recorded answers); the fixtures' Stage 1 answers give a median of 3 facts per entity (max 7).
  - *Kept:* the Summary's 600-character orientation budget and the type's sentence counts (`summary_policy`, Stage 1's
    SUMMARY): on an article page the writer owns the lead at any length, so the budget only shapes stubs and banks
    with articles off, and what it displaces is kept as Key Facts; the legacy merge prompt's 1-3 sentences (only a page
    over the input budget, or articles off); the input budget (`fit` folds and orders, never clips); the capture caps
    (a capture rail, G110); every writer rail — a paragraph with no cited input is not written, no padding, dated not
    now, provenance per paragraph.
  - *Cost:* one more call per new page over the floor and per one-conversation page update over it; a stub still
    costs none. Offline (`page_quality --articles`, mechanical fake writer): article calls 5 → 9 over 3 batches, pages
    with an article 3 → 4 of 4, median words 219 → 238.5 (p90 258 → 293), no extracted fact lost; `page_articles`:
    18 → 19 calls (the 15-conversation page's create now written), the stub stays a stub.
- **The Writer's light tier, on since ruling 85a (owner 2026-12-01; measured first under ruling 85, 2026-11-30; `writer_tier`).** Rewriting pages is
  the largest part of a run's bill (53% of a week's key spend), and most pages a night of saves touches are pages
  nobody talked about. *The rule, by code* (`writer_tier.tier`): the person's model writes the owner's page, people,
  projects, a page holding words the person wrote or pinned (`has_human_prose`, a G198 correction), and any page whose
  new material came from anything but a save or that a conversation touched earlier in the same run; only a page every
  new source of which is a save by its own shape (`history_index.shape`: `saved`, `list`; a save carrying the person's
  note is theirs) may go to the light model. Every doubt (no source, an unreadable one) is the person's model. *The
  check* (`writer_tier.check`): every `[[link]]`, address and listed record line the page held is still there, and a
  page of 400 characters or more is not cut under 60% of its length. *On* (`writer_tier.Live`, ruling 85a): a page the
  rule makes light is written on the engine's light model (`in_short.small_tier`, stage `merge_light`) in the run's own
  scope, so its calls count on the run's spending line and its throttles stop the run like any other; its answer is
  composed as Stage 5 would and checked, and an answer that is not a page, fails the check or meets an error is written
  again by the main model, whose write is the page's. No light model the engine may use (none lighter, one billed to
  another key, one with no known price) means every page is the main model's, as before. Each batch adds its counts to
  the run's record (`sleep_runs.note_writer`: `light`, `main`, `redone`, `redone_why`), shown on the run's detail
  (`GET /sleep/runs/{id}` `writer`, one line in the app). `CICADA_SLEEP_WRITER_LIGHT_TIER=false` is an operator's off
  switch, never a setting on screen. *The measurement that preceded it* (shadow; only while the tier is off):
  `api/scripts/writer_shadow.py arm --bank` arms the next run (up to 7): every page is still written by the person's model exactly as before, and a page the rule
  makes light is also written on the engine's light model (`in_short.small_tier`; stage `merge_light`, a Writer stage
  no role choice routes), composed the way Stage 5 composes it (`_composed`), checked, and thrown away. The light call
  runs in a workload scope of its own (`writer-shadow:<run>`), so a throttle it meets trips no breaker of the run's, its
  plan signals reach no guard of the run's and its cost reaches no run's spending line; it is bounded by itself instead:
  100 light calls a night at most, 240 s each, none on a key whose light model has no known price or bills another key
  (the row says `light_skipped`). Its cost is in the ledger under `merge_light`. One row per page goes to `$CICADA_HOME/sleep/<bank>/writer-shadow.jsonl`, outside every bank: page
  id, type, tier and reason, both models, both checks, the article writer's own drops, and how much of the person's
  model's prose the light one shares (a number to read by, never a verdict); never a word of a page or an answer. A
  light write that fails or raises is a row naming the class, never the run's problem. `writer_shadow.py report`
  prints the rows of the latest run and totals. *The night of 2026-11-30* (268 pages): 118 save-only; the light model never failed the check where the main model passed; two answers invalid; prose agreement 0.86; about $0.002 a page against about $0.034 on the main model.
- **A private log of the small judges' verdicts (ruling 107, owner 2026-12-09, G237; `judge_log`).** No verdict used to
  be kept, so no cheaper screen could be given a threshold from the real nightly mix. One row per answered call of the
  Stage 2 pair judge (`disambiguation`; one row for a call over several pages) and of value close
  (`value_alignment.align`: `first`, `first_check`, `second`, `second_check`; the ended-value and revision judges are not
  logged), in `$CICADA_HOME/sleep/<bank>/judge-shadow.jsonl`, 0600, outside the bank and its git, never synced or sent.
  A row is the run id, the sides as page ids (a name with no page: `x:` and a hash), per pair a verdict (`same`,
  `different`, `unsure`, `related`, `failed`) and the screen's score as a band of 0.02: the cosine of the two texts the
  judge weighed on the bank's search model, only when it is already loaded in the process (else `null`), with `screen`
  naming the model. Never a word of a page, a conversation or an answer. **Off until the machine's switch**
  (`api/scripts/judge_log.py on|off|status`). It adds no model call, changes no prompt or verdict, swallows its own
  failures, stops at 20 MB, and a hard delete drops its pages' rows. What is trained from it stays on that Mac.
- **A page's prose once per run, not once per batch (cost lever 1, G237, 2026-12-08; `prose_owed`).** A drain's batch on
  the person's model (`BatchPlan.prose = "defer"`) gives a page the article writer would be called for the deterministic
  merge a stub already gets (its facts, dated lines and questions into the record, the update's summary sentences into
  Key Facts) and stamps it `prose_owed` in its frontmatter: the days its deferred updates were said on and a 12-character
  hash of each summary sentence the merge put in Key Facts, never a word. The drain's last batch (`"all"`) writes every
  page still owed, with its own update when it has one, else as an `action: prose` change that moves no mention, source
  or clock; a last batch on the lighter model (`"own"`) writes only its own pages, and the **finishing pass** (the
  episode-less `Finishing ·` pass that already runs decay when the planned last batch read nothing) writes the rest on
  the person's model, unless the person's spending line is reached. The writer is given the hashed Key Facts as what
  the updates said (`entity_article.build(owed_said=…)`, kind `said`, on the stamp's days); those its article carries
  leave Key Facts (`payload["carried"]`, `compose`), the rest stay, so the page reads as if it had been written in the
  batch. The stamp is the queue: a run that pauses, meets a limit or is cut leaves its pages complete and stamped, and
  the next run's last batch writes them; any write of the page (a light-tier write in its own batch, a plain cycle)
  clears it, whatever the answer, so a failed write is never retried in a loop. A page edited by hand since, or one
  with articles switched off, is owed no more with no call. The Writer's light tier still writes its pages in their own
  batch (cheaper there than owed to the person's model). A plain cycle writes as before. *Measured:* see the G237 row.
- **Page text and the check for repeated facts, once per run on every path (G237, 2026-12-22; `run_finish`, behind
  `CICADA_SLEEP_FINISH_ONCE`, off).** Lever 1 above covers pages with an article; with the switch on it covers every page a
  batch updates, and the fact fold too. A batch on the person's model merges by code, stamps `prose_owed` with the day each
  line it added was said (`on`, a hash per line, not capped) and lists the bullets it added under `repeats_owed`; no batch,
  the last one included, makes those calls. The **finishing pass** then does each page once, in committed slices of
  about `run_finish.CALLS` (50) model calls over at most `SLICE` pages, so a limit, a crash or a Mac that shuts down late in it
  makes one slice of calls again and never the pass (2026-12-24; pages alone were counted before, and a benchmark's 51 pages
  were 213 calls in one commit). First the check (`fact_fold_heal.plan_page` with
  `only=` the run's bullets, a few at a time against all the page says, asking only about a bullet the guard would let fold
  with some line), then the text (`_owed_job`: the page as it stood before the run, and beside it every line the run added
  with its day, oldest first; past `OWED_INFO_CHARS` the oldest are left out of the input and stay on the page). A page the
  person edited is checked in its batch, as before, and never folded or rewritten later; a page whose article waits for a
  read keeps that mark through its check. A page the calls run out on, as one with many new facts does by itself, is committed as
  far as it got: `repeats_owed` keeps the facts not reached, `repeats_checked` the ones that were, until the check is through,
  so the rest is judged as in one go; its text waits for that. **The marks are the queue:** a run that is stopped, meets a limit or dies leaves
  them, and the next run finishes them, with nothing to read too; with a spending or reserve line set it does so before it
  reads, or a line reached every night would starve them. A check whose call failed stays listed; a text that came back
  unusable is tried by one more run. On a batch read by the lighter model a page keeps today's in-batch work unless the run
  already owes it its text. Off, nothing is stamped and every call is as it was.
- **Habits and open questions, once per run (G237, 2026-12-22; the same switch).** A batch only notes which conversations it
  read, before its first page is written, in `finish_owed.json` beside the bank (`sleep_local`; ids by batch, never in git);
  one that never finished being read, or is gone, is dropped when the list is read. After the last page slice the finishing
  pass makes one more commit for both. **Habits** (`run_habits`): the run's conversations in the order said, each with the
  dated lines it left on the pages (`section_provenance`), about `CALL_CHARS` a call, beside the habits already on a page,
  the held ones and the ones the person removed. A known habit in other words comes back under its own name, so it
  strengthens that page; a found one must name the conversations that show it, and `skill_grounding.ground` keeps only
  those that left a line on a page the habit names. Two are still needed for a page, one is held. **Open questions**
  (`inbox_tend.run_pass`): each question the run touched is read once over all the person said about it, tagged by
  conversation and in the order said; a conflict only over conversations read after the batch that raised it, so an older
  line never settles it. The small stuff is assumed after that (`policy_pass`), so words still come before silence. What a
  limit cuts stays on the list for the next run. A question read is noted there as it is read (`asked`: its id and a hash of
  its file and the lines it was read against), so a pass that was stopped reads only the rest and what something new was said
  about; more than `CALLS` calls of habits go on in a commit of their own.
- **An article waits for a read (G256 step 3, ruling 70 amended 2026-12-09; `lazy_articles.LIVE_RULE`).** On top of lever 1,
  in every mode: a page the writer would be called for whose reads (`page_reads.last_read`, up to and including the
  night, so a page opened today is written tonight) are under `lazy_articles.FAINT` (the shadow's `faint` rule: not
  opened in about a month, shown by recall or Ask at most once) gets the merge and the `prose_owed` stamp, marked
  `waits` on its change so the run's finishing pass does not count it; the `"all"` sweep passes over an owed page still
  unread, stamp kept. A read brings it back: the next `"all"` batch or finishing pass writes it once, as lever 1 writes
  any owed page. Nothing on the record side waits (facts, History, claims, questions, decay, links). The Writer shadow
  logs before the rule drops a page, so its seven nights keep measuring the miss rate. With the read counter off for the
  bank, nothing waits; `page_articles_lazy` (`CICADA_PAGE_ARTICLES_LAZY`, default on) off writes every page as before.
- **A hub's Related rolls up** (`entity_body.RELATED_MAX`, 60 linked pages; owner page 2026-10-14): `## Related` is a
  view of `graph_edges.yaml` rebuilt on every write, so on a page linking more pages than that, the block is **never
  more than 60 lines, family lines included**; lines go, in order of right, to its **strong facts**, then its weaker
  facts (the latest) — facts take at most 40, and strong facts past that go on one `facts` line, never dropped —
  then its latest people in the room left; every other link is one line per **family of meaning** (`- asked or
  learned about: 1,203 pages, latest [[A]], [[B]] … and 1,195 more`), the people who did not fit on a `people`
  line. Labels are free-form — the real owner page had hundreds of verbs, the commonest three times each, so
  grouping by exact verb left 1,676 of 2,024 lines (2026-10-14). `entity_body.relation_family` reads a label in this
  order: activity when it **starts** with an activity or intent verb ("considered studying at", "planned to move
  to"; received or got a degree, a job or a role excepted), whatever follows; `strong` when it folds (the bank's predicate map, else the seed's synonyms) to a fact predicate
  (`STRONG_PREDICATES`: works-at, studies-at, located-in, part-of, family relations…) or says one in another
  inflection ("studying at", "got a job at", "received a degree from", "graduate of"); then an activity family
  (`asked`, `planned`, `built`, `used`) when an activity verb says so, whatever preposition follows ("learned from"
  is activity); then `relation` for a weaker fact word ("colleague", "joined"); else `other`. **When unsure, a label
  is a fact** (reviews 2026-10-14): `is_log` is true only for an activity family the page holds for more than 3
  objects — the same rule orders the ledger's spill and the article's inputs. Each rolled-up
  link is still an edge, still on the linked page's own Related (inbound edges are mirrored there), and its claims
  are still the owner's, in the page's ledger. Per-conversation activity is not a fact about the person: its home
  is the linked page, the claims ledger and the timeline, not the person's article or its Related.
  **Each link is named by what is true now** (`conflict_resolver.related_edges`, benchmarks/newuser 2026-10-23, on
  every page, hub or not): `graph_edges.yaml` keeps every relationship ever extracted and never closes one, and the
  first edge used to name a link for good, so after a job change the person's page read "<old employer> — works at"
  and "<new employer> — interviewing with" though the claims said otherwise. Each label is now read against the claims
  on the page the edge starts from (this page's, or the other page's for an inbound edge) with that object and the
  label's normalized predicate: the newest open one names the link; with none open, the first label no claim speaks
  to, as before; a link whose every label's claims are closed keeps its first label marked "(until <day>)" and goes
  after the rest. An event (born closed) and a withdrawal record never count as an ending (R-PJ3). On a hub, an ended
  link yields every kept line to a current one and counts as the oldest in its family line's "latest". No link is dropped, confidence plays no part, and a page with no claims renders as it did. Stage 5
  rebuilds Related before the batch's claims exist, so the claim pass renames the links of each page whose claims it
  changes from the claims it writes (`conflict_resolver.refresh_related`, only the Related block); an inbound link on
  the other page follows at that page's next write. A page with a stamped article is
  never handed to the orientation or legacy rewrite, whatever the settings: both replace the lead the writer owns; an
  inbox answer on it takes the fallback append.
- **Inputs**, numbered: the record after this update's deterministic union (`f` facts with the days their rows'
  conversations were said, `h` dated History lines, `q` questions, `l` links), this update's summary sentences (`s`),
  the page's earlier lead and paragraphs (`p`, unverified background), current claims (`c`, with `valid_from` and
  their evidence), today, the owner's name, the pages it already links to (the only names it may link) and suggested
  sections for the type (a project, a person, a tool and a place get different ones; the model uses what the material
  fills). No length caps: "length follows the material".
- **Rails in code** (`entity_article.parse`): each paragraph lists the inputs it was written from; a cited input must
  share a word with the paragraph. A paragraph with no valid citation is the model's own knowledge (G121), one with a
  relative time word is not written as of its date (G194), one saying "the user" breaks G169 — each is dropped and
  counted; a `[[link]]` to no page is unwrapped. A lead that fails rejects the article (no retry; the deterministic
  merge). Nothing the record holds can be lost: Stage 5 writes the record merge first. The two kinds of prose that
  are not yet record — this update's summary and, on a page's first article, its old Summary — have each sentence the
  article does not visibly carry (cited by a paragraph holding three in five of its words, every name in it and every
  number, negation and tense word, `fact_policy.compatible`) kept as a Key Fact. The writer's own earlier prose is
  rewritten freely; git keeps every version.
- **Provenance** is per paragraph, not per sentence: the app draws a paragraph as one row, so one click from a line
  is one click from its paragraph; per-sentence citations would multiply output and failure for no finer click. Each
  paragraph (and the lead) records the evidence rows of the inputs it validly cites under its exact text guard
  (`storage.md`); an edit unlinks it rather than recertifying it.
- **What the old machinery is still for.** The equality-only fold (`fact_policy`) keeps the record free of exact
  repeats — still needed, it is how Key Facts union. `entity_body.adds_anything` (the re-read gate) still saves both
  calls on a resumed conversation. The guards that protect claims (fences preserved, never parsed into prose) and the
  timeline (History merged, never rewritten) are untouched. The prose-only machinery — the 600-character lead budget
  (`bound_summary`, `lead`, `retain_orientation`) and the orientation `restated`/`covered` fold — exists because the
  Summary was capped and was the only prose; on an article page it no longer runs (the merges keep an article's lead
  as written), and it stays only for stubs and for banks with articles off. With articles on, the orientation call
  serves only a page over the article budget that has no article yet (stubs take the deterministic merge), so
  retiring `summary_synthesis_enabled` is the next simplification once articles are the default.
- **Measured offline** (`python -m benchmarks.system.page_articles --scratch <new-dir>`; a 15-conversation project, a
  5-conversation person and a one-conversation tool, one conversation per batch, fakes only): calls are equal — 36 over
  15 batches either way (18 write + 18 contradiction; today's write is the orientation call) — prompts grow 42%
  (129,365 → 183,993 characters, median batch 8,392 → 12,481) and answers about 11× (2,380 → 27,326 with the
  mechanical fake; a recorded article for the 15-conversation page is 2,479 characters from an 8,413-character prompt).
  Modelled plan-engine time (2 s a call, 5,000 input and 70 output tokens a second, assumed): Stage 3 over the run
  67.9 s → 149.2 s, the largest batch 5.0 s → 13.4 s — output-bound, so the cost is per rich page per batch, not per
  call. Every extracted fact and dated line is on its page in both runs; the stub stays a stub.
- **Existing pages:** `python -m api.scripts.rebuild_page_articles --bank <bank>` (dry run: counts only — pages,
  skipped as archived/media/human/stubs (`one_conversation`: one conversation, under the material floor)/already
  articles/over budget, selected and how many of them rest on one conversation, prompt characters, estimated calls,
  batches; never a name). Pages go **newest-mentioned first** (`last_referenced`), so a stopped run has done the pages
  most likely to be opened. `--limit N` / `--entity <id>` narrow it; `--preview-dir <outside-the-bank>` makes the calls and writes
  `<id>.before.md`/`<id>.after.md` there, touching nothing in the bank; `--apply` is refused before any call unless the
  backend says Sleep is idle, makes the calls outside the write admission, then writes **`--batch-size` (25) pages a
  commit** (`trigger: maintenance/page-articles`, the model as `Cicada-Author`), checking Sleep again before each
  batch, skipping a page written since it was read. The engine is the one a person-started Sleep resolves (a plan
  allowed; a metered key only with `--allow-metered`); a plan limit is a pause, never waited out here (ruling 15).
  `--rewrite` also rewrites article pages, counting one written today as done, so a rerun continues. One page's
  trouble is that page's (2026-10-13, after a malformed answer aborted a 1,056-page run): a malformed, empty or
  unparseable answer, a timeout, a lost connection, a failed or refused call, a page too long for the model — the
  page is skipped and counted under `page_failures`, as Sleep's article path falls back on the same answer. What
  every later page would meet — a plan limit, an unreachable engine, a missing model, a metered key's quota or
  outage — or 5 engine failures in a row (counted across batches), or Sleep starting between batches, stop the run
  (the backend is asked three times, 8 s each, before a slow or absent answer stops anything, and the stop says which
  it was — "Sleep started", or the backend slow, unreachable or unreadable; `migrate_claims_jsonl.backend_problem`):
  no new page starts, the pages in flight finish, and what was written is kept (the preview files, or every batch
  committed so far with the stopped batch's finished pages), with `stopped` and `not_attempted` in the counts and exit
  5. Running it again continues: finished pages are already articles.

### "Remind me" in the prompt hook (G272, ruling 108)

The UserPromptSubmit hook runs a no-model rule (`reminder_rule`) over the message the person typed, after the
recall note is built: "remind me / ping me / nudge me / set a reminder ..." in the future sense, never the recall
sense ("remind me how ...", "remind me of X" with no time), the noun, someone else ("remind us"), a refusal, or text
they did not type in this message (a harness-written prompt, fenced code, a quoted line, a tagged paste). The time
is resolved with no model: exact for clock times, "in N units", weekdays and dates; documented defaults for the
loose ones (a day with no hour is 15:00; "later" three hours on; "this weekend" Saturday 09:00; "end of <month>"
three days before its last). The item is filed through `reminders` under `Cicada-Author: cicada`, trigger
`hook/<harness>`, committed after the answer; the note gets one line so the agent says the time back. A message
another session's agent typed carries that session's sent mark: the item is held back from every list once the
sender is captured (`chat_marks`). Measured: on synthetic phrasings every ask found and no look-alike; replayed
privately over the person's real asks to a texted assistant, 42 of 45 caught (0.93), none outside them.

**Heard where no hook runs (slice d, 2026-12-17).** Most asks never pass a prompt hook: they are texted to an
assistant over Messages or typed into an AI app whose window Cicada reads. `reminder_heard` runs the same rule, with
the same schedule reading (`reminder_hook.plan`), over the person's own new lines as their capture route stages them:
a ticked Messages conversation whose other side is an agent (the person's mark or an identified detection; a chat
with a person is never read for reminders), and the window reader's live `user` turns (`window_capture.APPS`). The
time counts from when the line was written. A line older than 6 h is history (a first sync's back-read) and files
nothing; each line is filed once (`heard`, a hash of where and the line's key, checked across closed items too).
Items carry `via: capture`, `Cicada-Author: cicada`, trigger `capture/messages` or `capture/<harness>`, committed
after the conversation. **Who holds it:** a texted assistant answered the ask and brings it back itself, so its item
is held by it (ruling 108 (5)): kept, listed with its name, never alerted by the phone; one-time held items leave the
lists 12 h after their time (`reminders.lapsed_elsewhere`; the file stays). A window app does not bring reminders
back, so Cicada holds the item and the phone alerts; that app's own `cicada_remind` with the same words fills it.

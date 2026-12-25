<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Page prose and frontmatter keys

**The prose follows (G104 slice 2, owner 2026-11-03; `revision_prose`, `capture-and-sleep.md`).** On a page where the
revision closed a claim, or whose passage was written from the version Sleep read and says a word the revision took
away, Sleep makes at most one call to rewrite or remove only those passages (Summary, Article, Key Facts, Open
Questions — never History, which gains a dated line saying what changed). This is a dated exception to "the record
sections are unioned, never shortened": a Key Fact the source itself stopped saying leaves the list, and git keeps it.
Only a passage whose `section_provenance` rows prove Sleep wrote it from the edited conversation — and cite no other
source still saying the removed word — is rewritten; a passage with no rows (legacy prose, an edited or typed line, a
line a page merge carried) never is, and is at most asked about. `section_provenance.refresh` never gives rows to an
item that was on the page with none before the write — not by exact text, not by fold — so repetition by a later
conversation never makes such a line rewritable. A Key Fact Sleep cuts off a summary — Stage 2's losing summary, Stage 5's bounded
Summary — carries that summary's rows (`merge_selected(split=True)`, `conflict_resolver._split_fact_inputs`), so it is
correctable; one written before 2026-11-04 has none and stays as it is. A passage the person or an agent wrote or fixed (`has_human_prose`, a pinned
`corrections` row on the changed words, a line git blames on a `Page edit` commit) becomes, instead, one `page_edit`
inbox item per page, `origin: revision`. `section_provenance` rows into a revised episode move onto its new body (`remap`): spans located
again never fuzzily, whole-conversation rows restamped — except on a passage still saying a removed word. The pending
store's held claims take the same re-anchoring (`pending_store.reanchor_held`), only their `evidence` replaced.

**Reading provenance back (G118 slice 2, server half).** Three engine-free, bank-only reads, all
built in `api/services/provenance.py` and fetched on demand — none is a Store domain, so each ETag
serves the client's in-memory cache and there is no `VersionVector` mapping: `GET
/episodes/{id}/text` (the whole evidence text, capped at 400,000 chars, with `turns[]` from the
same marker lines `speaker_kind` reads — `speaker:<label>:` included, role `speaker`; a timed
`video [m:ss]:` line is role `media` with its `t` in seconds, as a span's `t` is — each turn's
role the `evidence.kind_for` answer, so an `evidence_kind` override relabels every turn — and an
asserted `start/end/hash` or derived `focus=<entity>`), `GET /entities/{id}/provenance` (contributors from claim `authored_by` plus one
trailer-only `git log` of the page — ETag includes `git_head` — conversations grouped by
`session_id`/`source_id`, the best quote per conversation — the 50 rows with the most claims —, coverage over current
claims, and `totals.firstSaid`/`lastSaid` with `firstConversation`/`lastConversation`: when the earliest and newest of
*every* conversation was said, an episode's `timestamp` else its id's day, G194's basis — a memory export entry
(`episode_time.counts_as_activity`, #242) still counts as a conversation but never dates one — so does an agent's
relay of an inbox answer (`source: agent_relay`, 2026-10-14; it carries its conversation's `session_id`, so it groups
with that conversation); the person card's facts read
these, never the page's `created`/`last_referenced`, which are write dates), and `GET
/episodes/{id}/citations` (every claim citing the document, through `source_spans`' index of the raw text of
`entities/` and its ledgers). `/ask` citations also carry `claimId` + `evidence`, read from
the cited page rather than the index. Every claim on the wire is built by one function,
`transclusion_resolver.claim_to_model`, and carries `authorKind`/`authorProvider` from
`git_service.author_identity`. **Freshness is one rule, `evidence.span_status`:** `current`,
`grown` (an episode that was appended to after the span was minted — the Stop hook and G20 both
rewrite that way — and a turn-boundary prefix still hashes to the stored value, so the offsets are
exact) or `stale`. A stale span travels without wash offsets; a `derived` span (found by name,
`inbox_context.locate_mention`) exists on read payloads only — never in `EVIDENCE_KINDS`, never
written. The chat importer and every Local-sources draft keep each turn's time as
`turns: [{offset, ts, speaker}]` in frontmatter, written by `episode_staging` outside
`content_hash`; the Stop hook writes the same list (G141 PJ-4), and a reader treats any non-list — an
older Stop-hook episode's count — as no times. **`bank_index` never caches the sidecar (2026-10-16 perf):** it is the
key its writers keep last, and on 3,850 synthetic episodes it was 99,844 rows — 53 MB of the header cache and 3.1 of
3.6 s of a cold scan (the slow first `/status`). `markdown_parser.header` parses every other key exactly as `parse`
does (the cut block runs to the next top-level key, so a hand-edited key after it is kept); an `IndexedFile` says
`has_turns`, and a reader that places a span in its turn reads the file's sidecar through `bank_index.with_turns` (a
small memo keyed on the file's stamp) or from a parse it already makes. First `/status` on that bank: 1.4–1.8 s →
0.5 s. **Nor an entity page's `section_provenance` (2026-12-09, Neon):** the cache
reads headers lean (`header(lean=True)`), leaving out the per-line provenance block, which only a reader of one page's
prose needs; such a reader gets it from `IndexedFile.frontmatter_with_provenance` or a full parse. In the test suite a
lean header holds a stand-in that raises on any use (`markdown_parser.LEAN_GUARD`), so a reader or writer that took the
block from a cached header fails there instead of reading no provenance or writing a page without it. The header
snapshot's format moved to 3: a process on older code rebuilds its headers from the files once.

**One standard for a part of a source (ROR-16, `source_spans`).** A stored span is coordinates; whether they may be drawn is
decided on read, against the source as it is now, by one judge (`Source.status`) answering in one shape (`SourceSpan`):
`{source, status, kind, hash, at, claimId, current}`. `status` is `current`, `grown`, `derived` (each with `at`) or `stale`,
`held`, `unlocated` (never with `at`; the citation opens the source and draws nothing). `current` is the claim's: whether
it is still believed. **`sourceRemoved`** (G104 slice 3, TODO ruling 75 b) is a boolean beside `status`, never a status:
true when the source episode carries `source_deleted_at` — the claim stays open and counted, and every door says
"Removed from its source, kept as evidence" (`source_spans.removed_sentence`); provenance and page citations carry it too. **`correctedBy`** (G244, TODO ruling 76) sits beside it, `{harness, model?, at} | null`
(`model` omitted when unknown, never guessed): an agent edited the words this span points into, derived on read from the
episode's `contributions` frontmatter — a span of an episode whose current `content_hash` equals a contribution's and that
overlaps its `ranges` carries it; once the body moved on the episode-level "edited by" stays and no span is marked. It
never changes `status`, `kind` or the speaker. `at` is `{type: "text", start, end}`, code points into `/episodes/{id}/text`; a recording's time
range or a PDF's page is a later `type`, which an older client decodes, leaves undrawn and still opens. **`held`** is a
span touching what `sensitive_text` is sure of (G235), minus what the person left: no offsets and no excerpt on `/text`'s
focus, `/span`, `/citations` or a popover's quote, and an excerpt whose neighbourhood holds a value carries no words. The
source itself opens as stored: the person's own read, and what the sensitive review opens. Only an episode is checked; a
held offset is kept in memory per body, never a value. A locked note is no document (`evidence.source_document`), so its
kept file never reaches any of this. `kind_of` says what a source is (`conversation`, `note`, `meeting`, `book`, `save`,
`page`, `web`, `video`, `item`), from its record, never its words. **The index** (`pages_citing`): which pages name which
source, per page file and ledger stamp, from raw text with no YAML, so `/citations` no longer misses a claim in a ledger
and no longer reads every page per call. Coordinates parse on the first read needing a page and stay until its stamp
moves. Measured on synthetic pages at 9,500 conversations, 21,000 claims, 4,700 pages (one owner-sized page holding a
third of the claims): first read of the bank 347 ms; first read of the owner page 177 ms; a warm `for_source` p50 17 ms,
p95 20 ms over 200 sources; one page changed 64 ms.

G110 A2's `reply_gaps: [{offset, omitted_chars}]` records clipped final-reply gaps outside `content_hash`.

**What made a conversation a conversation (2026-10-20, `turn_extras`).** Beside the words, never in them: two
frontmatter keys written by `episode_staging` alone (the one writer of a source-keyed episode), before the `turns`
sidecar, outside `content_hash`. `turn_extras: [{offset, reactions?, reply_to?, attachments?, edited?, forwarded_from?,
code_runs?}]` — one entry per turn that has any, keyed by its marker-line start (the sidecar's offset):
`reactions: [{by, kind, emoji?}]` with `by` a turn marker (`user` / `assistant` / `speaker:<label>`) and `kind` one of
love · like · dislike · laugh · emphasize · question · emoji · sticker; `reply_to` the target turn's offset, or `{ref}`
(a source's opaque message key) when the target is in another episode; `attachments: [{kind, name, size?, mime?,
generated?}]` (kind image · video · audio · file · sticker — a name and a size, never a path or a byte; the chat
panel shows the file itself by resolving that name at view time, app-side, against what the chat app holds on this
Mac — nothing more is stored for it, 2026-11-04, `app.md` "Chat images");
`edited: true`; `forwarded_from`; `code_runs`. `unsent_turns: [{at, speaker, ts?, ref?}]` — where an unsent message
was (`at` = the offset of the turn it preceded, or one past the body's end) and who sent it, never its words. A draft
carries them as `Turn.extras` (a reply's target an index into the draft's turns) and `EpisodeDraft.unsent`; the stager
renders the offsets against the scrubbed body, scrubs every string, and drops a malformed value rather than raising.
**No span can move:** the body, its hash and the sidecar are byte-identical with or without extras
(`test_turn_extras`). A draft whose words did not move but whose extras did (a reaction, an unsend, a reply's target,
a re-imported export) is written frontmatter-only (`_set_extras`, counted `extras_updated` and `skipped`): never
re-queued, so a reaction never makes Sleep read a conversation again. Reactions are never turns: no body line, so never
a person's statement, an episode or anything Sleep reads. `/episodes/{id}/text` serves them per turn as `extras`
(`reply_to` as the target turn's `index`, `reply_elsewhere` when it is not here) and the episode's `unsent: [{before,
speaker, ts}]` (`before` a turn index).
Evidence readers accept only the exact marker at that recorded offset. Reader head/gap/tail blocks keep their
block indexes; the reply fragments retain the original timestamp, model and effort. Evidence `turn_at` counts
the head and tail as one original turn; a marker or touching quote is nobody's words
and becomes `reasoning`. Offsets into retained text remain exact; see `capture-and-sleep.md` for the caps.

Round 4 (C2–C4):

- Every claim on the wire also carries `recordedTs` (stored on MCP writes only), and
  `authorModel`/`authorEffort` for a harness write. These are joined by
  `turn_authorship.TurnAuthorship`: the claim's session → its capture episode → the last person's
  turn at or before `recorded_ts` → the agent turn that answered it, with both sides floored to the
  second.
- An `assistant` span carries its turn's `model`/`effort`.
- A harness contributor lists `models: [{model, effort?, beliefs}]`.
- `/episodes/{id}/text` carries `agent` (the most recent agent turn's, null when that turn names
  neither) and per-turn `model`/`effort`.
- A watch episode's `/episodes/{id}/text` also carries `watch: {basis?, engine?, fidelity, authorModel?, authorEffort?}`
  (G162; `fidelity` is `approximate` for `video_link`, `other` and an absent engine, else `verbatim`; the model is the
  same turn join, from the `describes` claim that cites the episode) and each `media` turn its `fidelity`; `/citations`
  rows of kind `media` carry it too.
- `claim_to_model(claim, *, turns)` takes the request's join as a required keyword.
- `AUTHOR_SHAPE` also rides `/episodes/{id}/text` and both `/projects` ETags.

G118 slice 3 — trigger traces (`write_trace`): which turn made an agent write.

- A harness names each tool call; Claude Code sends it as `_meta["claudecode/toolUseId"]` (`toolu_…`). The door
  that runs the call (stdio `tools/call`, the remote runtime, the HTTP tool door, which a client's stdio server
  forwards it to as `caller.call`) holds it in `write_trace.calling` for the call. Every write it makes stamps it
  where its other provenance already lives: a claim's optional `call` (beside `recorded_ts`, through
  `write_trace.call_for`, so an in-process writer never stamps one), the `Cicada-Call:` trailer of the write's
  commit (after `Cicada-Session:`), and a saved episode's `call` key (`ToolContext.session_frontmatter`).
- The capture (the only reader of a transcript) records each Cicada tool call it sees in the session episode's
  `agent_calls: [{call, tool, by, at?}]`, a capture `META_KEYS` entry (outside `content_hash`, before `turns`, at most
  400, newest kept). `by` is who began the agent turn the call was made in: `typed` (the person; `chat_marks.origin_of`),
  `command` (the person's slash command, no kept line), `headless` (a script), `peer` (another agent), `none` (a
  background task's notice opened the turn), `unknown` (before any message). `at` is the offset of that person turn's
  `user:` line in the body; absent when the session cap dropped it. Ids, enums and offsets; never words.
- The join is at read, in the request's `TurnAuthorship` (`trace(session_ids, call)`): session → capture episode →
  `agent_calls` → the span of the person's words on that line, accepted only when a `user:` line starts exactly at
  `at` (a moved body never highlights the wrong line). `ClaimModel.trace` and `EntityHistoryEntry.trace` carry
  `{status, call, tool?, by?, episode?, start?, end?}`, null when the write named no call. `status`: `asked`,
  `agent`, `unasked`, `pending` (the Stop that captures the turn comes after the call), never a guess from the clock.
- Sleep's side today: each page's manifest line in a Sleep commit names the stage (`trigger: sleep/extraction`,
  `sleep/promotion`, …), the source episode and its sessions, so a page's history leads from a change to the stage
  and the conversation. Missing: no commit names the cycle (the subject carries the date and batch only, so a History
  row cannot open its Sleep run), and a claim cannot name the commit or stage that wrote it except through page history.

**Optional frontmatter keys**, each with a narrow meaning — don't conflate them:

- `lat:` / `lon:` with `coordinates_by:` (`geocoder|person|unfound|none`) and `coordinates_at:` — a place's position, stored
  once (ruling 48 part 6, 2026-10-29; `place_coordinates`). The app resolves it with the Mac's own geocoder and posts
  it; the backend never geocodes. `coordinates_by: unfound` (the geocoder found nothing; Cicada's upkeep) or `none` (the person took the pin back) stops every
  automatic resolve; only the person's click places it again. A private place (address-shaped, a home word, failing
  ruling 44's local test) is placed only on that click. The shared name rule (`org_sites.proper_name`) reads the
  particles da, do, das, dos, di, du, van, von, der and le as part of a name (owner, 2026-10-29), so "Jardim da Estrela"
  is a public place; a person with a particle still needs the encyclopedia test (the local test never says public). `page_blocks.coordinates` serves the pair; the long forms
  `latitude:`/`longitude:` are read too and dropped when a write stores `lat`/`lon`.
- `in_short:` — `{text, written_at, model, conversations, article}`: "In short", the 2–3 sentences Sleep's tail
  writes for a page with ≥ 400 words of article and ≥ 5 conversations in 30 days (ruling 48 part 5, `in_short`).
  Derived and regenerated when the article's hash (`article`) changes; never prose, never hand-edited (no editor
  offers it; `cicada_edit_page` changes only the prose). Committed alone as Sleep (`In short <day>`,
  `sleep/in-short`, the model as `Cicada-Author`).

- `repos:` — links a project/directory entity to local git checkouts. The page only ever *declares*
  which repos; **the backend never runs git, stats or resolves a declared path**. `GET
  /entities/{id}/repos` serves the declarations (path exactly as written), `this_device`, and per repo
  `on_this_device` — `local_refs.is_this_device`, the one device rule: no device or a word like `Mac` is this
  Mac, else any of its host, local host or computer names, folded (case, `.local`, punctuation); the app's
  `GitRunner` runs one fixed read-only list (`repo_context.REPO_COMMANDS`, pinned on both sides by
  `api/tests/fixtures/repo_commands.json`; CLT/Xcode/Homebrew git, never the `/usr/bin/git` shim) in the
  ones on this Mac and posts the raw outputs to `POST …/repos/observed`, which refuses any undeclared path
  and parses them with the one parser, `repo_context.parse_snapshot` (a refusal is `denied`, and the card
  names Files and Folders). Only the last observation per `(path, device)` is kept —
  branch, dirty, ahead/behind, status, when — in `$CICADA_HOME/repos/<bank>.json`, **never in a bank**.
  `_state.md` renders that cache: `repos_probed_at` is the oldest observation shown, one older than 7
  days reads `state: stale`, and no time sits inside a block (R1). The MCP tool `cicada_repo_context`
  still probes live, in the process the agent harness launched.
- `sources:` (G61) — *where to look a fact up*, distinct from `source_episodes` (where a belief came
  from) and from the body's `## Links`. Keyed on `(ref, predicate)`, so one link can serve two facts.
  A conflict card's `hint` is **derived at read** from them (`fact_sources.served_hint` — the wire,
  the MCP render and the lexical row), never stored since G61 phase 2 S0, and its voice follows
  `added_by`: "You said …" only when the person added it; "Claude Code added …", "Cicada found …",
  "An agent found …" otherwise, the ref always in the sentence. An older item whose sources no longer
  match keeps its stored hint. Each entry is `{ref, kind: url|path|note|app|repo, predicate?, access?,
  added_by, added_at, accepted?, only_me?}` (phase 2 S1): `access` (`public|signed_in|local|unknown`)
  is stored only when stated, else inferred at read (`fact_sources.effective_access`: a refused or
  login host is `signed_in`, a path or repo `local`, an app `signed_in`); `accepted` marks an
  agent-found source the person took; `only_me` is the person's "Only I know" for one predicate —
  never a hint. The person's repeat of an entry applies those three; an agent's never changes one.
  Stage 5.56 attaches a URL found verbatim in a new Stage-1 claim's cited span as a source for that
  predicate (`added_by: <model>`, zero LLM) when the predicate's `locus:` is `world` or `artifact` —
  the vocabulary's where-the-truth-lives marking (seed + bank map, the most conservative winning:
  `person` > `artifact` > `world`; unseen is `unknown`). Nothing is fetched. An `addressbook://` ref reads
  'Their card in your Contacts (…)' (R-SR16), and the entity card names it "Their card in Contacts", the id only in
  the tooltip (DR-54).
  **A living set (G61 S3-a, 2026-09-30).** A page holds MANY sources, per fact, capped (`MAX_SOURCES` 30, `MAX_PER_PREDICATE`
  8; past a cap an agent's add is refused in words, the person's never is). `fact_sources.rank` is the one function every
  reader that must pick uses (the person's, then one they took or Cicada's read confirmed, then Cicada's, then an agent's;
  the owner's own page counts only what the person added or took); `source_trusted` is the trust rule. Three more optional
  keys on an entry: `origin: remote:<id>` (a connection's own entry — what ownership compares), `entity: <page id>` (the page
  that knows more about this source — its own memory node; validated, never creates a page, a stale id reads as none) and
  PR2's `verified`. **Ownership:** an agent (`cicada_change_source`) changes or removes ONLY an entry it added
  (`fact_sources.owns_source`); never the person's, one they took (`accepted`), an `only_me`, Cicada's own or a Sleep model's,
  and the unidentified `agent` label owns nothing; a connection owns exactly its `origin`, a local agent never a remote app's
  and the reverse. **Removal is remembered:** the entry leaves `sources:` and a row joins the page's `sources_removed:` (≤ 20,
  newest kept; `{ref, predicate?, by, at, reason?}`; git keeps the history, the row is what makes it stick; a replace
  (`new_ref`/`new_predicate`) tombstones the old key too). Today the writers that respect it are `attach_cited_urls`, `cicada_write_claim(sources=)`,
  `cicada_add_source` and Cicada's own DOI/skill-page adds (a refusal there never fails the page write); and (G61 S3-b) Stage 1's site proposal (`fact_sources.propose_site`) and the website backfill (`site_sources`).
  `website` matches by site. An agent's
  add (`cicada_add_source`, `write_claim(sources=)`) is refused what the person or Cicada removed but may put back what an
  agent removed, and the reply says who removed it and why; the person's add clears the tombstone, and the person's removal
  (`POST /entities/{id}/sources/change`, or the older index DELETE) writes one too. A ref the scrub would alter is REFUSED, not
  stored redacted. `entity_merge` carries `sources` and `sources_removed` to the winner and repoints other pages' `entity:`.
  `entity:` is filled for existing sources by exact match only (`source_links`: a URL whose `url_hash` is a saved page's, a path
  equal to a directory page's own frontmatter `path:` exactly — not a path found in its body), never over a set link or one the person
  or an agent explicitly cleared (`entity_unlinked: true`, stamped by an unlink, removed by a later link or replace), on the Sleep tail and `POST /maintenance/link-sources`, one
  `cicada`-authored commit (`Source links <date>`, triggers `sleep/source-links`, `maintenance/source-links`). The graph draws a
  linked source as a read-time edge labelled by its predicate (never persisted, like `has repo`; `kind: "source"` on the link,
  which the person map and "What's happening" skip — a source is where to look, not a relationship); the card's row wears the linked
  page's picture and offers "Open page ›". The person's three source routes answer 409 while Sleep runs; `cicada_add_source`
  is refused then too (it used to write uncommitted). The card reads a page's sources with the beliefs each backs (the
  page's current claims of the source's predicate), its non-source `## Links` and its conversations by app in one
  read, `GET /entities/{id}/sources/overview` (`page_sources`, owner 2026-10-14; `api.md`). A Contacts card row offers only Remove on the card.
  **Every page's added sources in one read (G61, owner 2026-10-26).** `GET /sources/where-to-check` (`source_roster`)
  lists the sources the person (`added_by: user`) and their named agents (a `source_overview.HARNESS_LABELS` harness)
  added on live pages, newest first, capped at 500 with the total — Cicada's own, a Sleep model's citation, the
  engine-free step's `agent` proposals and Contacts cards stay on their pages. Engine-free, read from the frontmatter
  cache, ETag over `entities` plus `source_roster.SHAPE`; it writes nothing — the Sources area adds and removes through
  the page's own routes, so `fact_sources` stays the one writer.
  **A plan run reads a changed page first (54a, 2026-11-04):** a tracked public page marked `changed` is read by the settling
  step's model through `source_refresh.apply`, its quote checked on the bytes opened, and keeps waiting for the person's agent
  if it cannot be read. A conflict on the page may be answered from its tracked sources too (`features.md`).
  **Re-checked, dated, the newest evidence wins (G61, TODO ruling 26, owner 2026-10-14).** A tracked source (trusted, not
  `only_me`, a `url`) keeps its re-check state on its own entry: `refresh: {at, outcome, good, episode, hash, changed?,
  asked?, tries?, blocked?, misses?: [{at, outcome}], dead?: {since, at, outcome}}` and the person's cadence
  `recheck_days` (7–365; 30 when absent). `source_refresh.due` lists what is due (asked, changed, never, a failed read's
  retry, cadence) from the frontmatter cache — no fetch, no model; `GET /sources/due` serves it with who works each and,
  for the agent's, the switch it waits for; `GET /entities/{id}/sources` adds `refresh`, `recheckDays`, `tracked`,
  `refreshChecker`, `refreshDue`. A reading that states the fact writes a `source-refresh` episode (processed from birth,
  untimed in `episode_time`: a re-check is not a mention) and a claim `{origin: source-refresh, source_trust: external,
  observer: cicada|agent, valid_from: <capture day>, evidence: a page-kind span into that episode}` whose text says what
  changed, from where and when ("role updated <day> from <host>: …, was …"). **The fold** (`source_refresh.fold`): a
  belief is dated by the day it was last said (`said_on`: a re-check's own by its capture, a conversation's by its latest
  dated episode, a live write by `recorded_at`; a memory export entry alone is undated); a capture after that day closes it
  (`valid_to` = the capture, `superseded_by`), **the person's own words included**; a belief said after the capture stands
  and the page gains nothing; the same day or no date asks ONE `kind: divergence` question (trigger
  `sleep/source-refresh`, both sides and dates; keep / update / both). Closing an older value needs a predicate the
  vocabulary KNOWS is single-valued (Stage 3's own oracle, `predicates.build_cardinality_fn`); any other (`works-at`, and
  every unseen one such as `role` or `studied-at`) gains each value the page states beside the others, and a value
  closes only on the page's own `ended` evidence under the same dating. **Dead:** two
  visits in `MISSES` (`not_found | gone | parked | moved`) at least 7 days apart set `dead` (the first strike's day as
  `since`); `good`/`episode` keep the last good capture; a good visit clears the strikes; a dead source is due only when
  the person asks. The card's overview serves `updates` (≤ 8, newest first: value, was, day, site, current, ended;
  `SHAPE` page-sources-2). The tail's commit is `Source refresh <date>` as `cicada`; the person's click
  (`POST /entities/{id}/sources/refresh`) commits as `cicada` with trigger `user/companion_app`, its cadence change and
  a walled source's "asked" as `user`; an agent's reading as its harness.
  **A citation is not a source (owner refinement, 2026-10-16; TODO ruling 27).** A web lookup that settles a question
  about a public thing (`web_settle`, features.md) cites the page it found — the URL and a short quote — on THAT claim
  only: a `web-check` episode (`source: web-check`, `processed: true`, `checked_ref`, `checked_host`, `item_id`,
  `entity_id`, `checker_kind`; body `assistant: Looked up <name> on the web.`, then `attachment [<host>]: as <checker>
  read it at <url>` and `> <quote>`; untimed in `episode_time` — a lookup is not a mention) and the claim's `page`-kind
  span into it, so the link shows wherever the claim's
  evidence shows. It is **never** written to `sources:`: it joins no re-check set (`source_refresh.due` never sees it),
  makes no site trusted (`fact_sources.trusted`) and drives no logo (`logo_service.domain_for` reads only a trusted
  `website` source). The person may promote it with one tap ("Track this source" under "Settled by a check"), which is
  the person's own `POST /entities/{id}/sources` for the claim's predicate — never automatic. The claim is observer
  `agent`, `source_trust: external`, `origin: web-check`, `authored_by` the model or harness that looked, confidence
  0.8, its id `clm_<day>_web_<hash>`; for a conflict the other open option claims close the same day
  (`superseded_by` it) and the winning option's own claim is left as it was — a type question settled on the item's
  own `both` option writes one such claim per option and closes nothing; a name with no page is held on its pending
  line (`pending_store.hold`), never given a page. The question moves to `inbox/settled/<id>.md` (its frontmatter and
  body kept, plus `settled: {at, by, by_kind, scope, ref, host, quote, answer, predicate, entity_id, entity_name,
  claim_id, claim_ids, episode, held, closed: [{id, before, after}], option_key?, engine?}`); every inbox id allocator
  counts those numbers, so the undo can put the question back under its own (`web_settle.undo`, which takes back only
  the claims in `claim_ids` — from the pending line or the page — and the closures whose claim still reads as `after`;
  the episode stays; the question returns with `web_check: undone`, so no check settles it again).
  **Light web context (TODO ruling 44, owner 2026-10-27; G121; `web_context`).** A public page gets cited, dated
  world-tier claims, kept current. *Who:* `company`, `tool`, `location` on the local test (a public proper name, no
  person's or project's name in it, not the person's own — `org_sites.proper_name`, `_OWN_THING`, an owner claim that
  founded/built/owns it, or a claim on the page saying the owner or one of their projects leads, owns or contains it —
  `led-by`, `part-of` … pointing at them, `_OWNERSHIP`); a `concept` or a `person` only when, after the local test, Wikidata has exactly ONE item that
  IS the name, of the right kind (a human for a person, not one otherwise), with a Wikipedia article. A person's local
  test, with nothing sent: a full name, not relation-shaped or role-only (`unnamed`, `owner_roles`); no relation to the
  owner on either page that says they know each other — met, talked or messaged, friend, family, partner, colleague
  or classmate, a contact, invited by, interviewed by, taught or supervised (`_ACQUAINTANCE`; being inspired by,
  reading, watching, quoting, citing, following or admiring their public work is not acquaintance); no sentence of the
  prose naming the owner (a surname the subject shares excepted) or "the user"/"you" with such a word; no conversation
  from a personal channel (`imessage`, `email`, `linkedin` …); and a public cue on the page — a public role (founder,
  author, researcher …) or public work (a talk, a tweet, a book, a video, a role at a company). A Wikidata error body
  or a failed request is `lookup_failed`: private for now, never cached.
  Failing it, the name reaches no service. Never the owner, a `project`, `skill`, `directory`, `deadline` or `media`
  (ruling 30's saves). Wikidata's answer is cached outside every bank 90 days. *What:* one engine call per page on the
  plan's own web search (`web_lookup.engine_for`'s plan branch; a metered key is `metered_only`, skipped in words), every
  reported search one of the pinned queries — the name plus at most one category word from Cicada's own description
  (never for a person), and for a deep lookup the name plus "dates" / "deadline" — or nothing is written. Facts come back
  as `{predicate, value, as_of, url, quote}` from a closed vocabulary per type (`description`, `works-at`, `role`,
  `known-for`, `headquartered-in`, `founded`, `led-by`, `industry`, `status`, `owned-by`, `made-by`, `latest-version`,
  `license`, `pricing`, `located-in`, `part-of`; deep adds `deadline`, `starts`, `ends`, `application-opens`, `edition`,
  `takes-place-in`); a fact citing a walled or refused page (`web_settle.check_ref`) or naming a person of the bank is
  dropped. *Depth by use* (`use` = conversations + 2 per current stated relation + 2 for a mention in the last 30 days):
  a line (≤ 2 facts, one search), `standard` at use ≥ 4 (≤ 4), `deep` for a current commitment relation — applied,
  attending, registered, a deadline (≤ 8, three searches). *Write* (`apply`, one commit `Web context <date>` under the
  model, trigger `sleep/web-context`, or `person/web-context` for the click): a `web-check` episode (`check_kind:
  context`) with one `attachment` + quote per fact and each claim's `page` span into it (never `sources:`); claims
  observer `agent`, `source_trust: external`, `origin: web-context`, confidence 0.8, id `clm_<day>_ctx_<hash>`,
  `valid_from` the source's full date or today; an open world claim of the same predicate whose value the lookup does not
  name is closed today (`superseded_by`) — history stays on the page and in git — unless it points at the person (its
  object is the owner's page or a project page: protected whatever its evidence) or is the person's own words
  about their own life (it cites their words — `user`/`speaker` evidence, `user_stated`, their own origins — AND its
  object is the owner's page, its text names the owner, or its predicate is `locus: person`): then the predicate is
  `protected` and nothing is written for it. What the person said about a public thing's world fact (a public figure's
  employer) is replaced like any dated world fact. A fact on file that the results say is over with nothing in its
  place comes back `ended: true` and is closed (`valid_to` the source's date, never before the claim began) with no new
  claim — a value that only says something ended ("Left X") is dropped; an end the person takes back is remembered too.
  An unchanged value is `confirm` (memo only). One record `inbox/settled/ctx-<n>.md` (`kind: context`,
  `settled: {group: check, …, claim_ids, closed}`) lists it under "Settled by a check"; `POST
  /inbox/settled/ctx-<n>/undo` (`web_context.undo`, `Web context undone`, as `user`) withdraws the claims, reopens what
  is still as it left it, and remembers each value as a hash so no lookup writes it again. *When* (`plan`, `due`): a page
  never looked up first (`unchecked` when it holds model-knowledge world facts, else `new`), by use; then `recheck` when
  the memo's day is older than the most volatile predicate's base (role, price, deadline 30 days; description,
  headquarters 180; founding: never) ÷ (1 + log2(1 + use)); no conversation in 180 days → only on request. The memo is
  `$CICADA_HOME/web_context/<bank>.json` (page ids, days, enums, hashes). *Budget:* `web_context_per_run` (default 6)
  lookups and ≤ 20 Wikidata public tests a run, behind `CICADA_ALLOW_CONNECTOR_FETCH`; `POST /entities/{id}/web-context`
  is the person's "go deeper" (deep, one page, ungated by the connector switch, same test). Telemetry: `web_check` rows
  with `action: context | context_skip | context_undo`, ids and enums only.
  **Why it matters to you (ruling 44; `page_relevance`)** is derived on every read, never stored: a stated relation
  between the owner and the page (either page, the owner's ledger included) or a claim citing the person's own words,
  tense from the claim (closed → was, starts later or a plan/intent predicate → will be, else is; an event (G141)
  from its own status — a done happening "<what> on <day>", never "until", a planned milestone will be, only its head
  counts); else "No personal relation on the record" with the conversation count and last day. Served as `relevance`
  on `GET /entities/{id}` and as one line at the end of `cicada_recall_detail` (not on the owner's page).
  **Sleep's own settles (ruling 29)** share `inbox/settled/`: `settled: {group: sleep, at, by, by_kind: sleep, rule,
  reason, answer, entity_id, entity_name, predicate, evidence?: {episode, start, end}}` — a span into the person's words,
  never a copy — committed in the resolver's own commit, which is what `inbox_tend.undo` reverses (three-way); the
  question returns with `sleep_settle: undone`.
  **Where to check (G61, G208, ruling 36 D5, 2026-10-22).** The name sources carry in every surface: *a link where the
  current state of this thing can be checked — a profile, a personal site, a publication list, a repository or any
  page; Cicada re-checks it on a schedule and agents check it before answering about the thing.* The key stays
  `sources:`. **Proposals:** an entry inferred rather than named carries `proposed: true` and `evidence` (`{episode,
  start, end, kind?}` — a span, never a copy — or `{page: true}`); `fact_sources.is_proposed` is the one test. A
  proposal is never trusted, never the person's own account (`person_photo.is_own_account`), never tracked
  (`source_refresh.tracked`); taking it (`accepted`, from the question or the card's `sources/change`) drops `proposed`
  and keeps `evidence`. Two writers: an agent's `cicada_add_source(inferred=true, evidence=[{episode, quote}])` (`mcp.md`;
  a profile ref stored in its canonical form, the quote located or dropped) and **Sleep's tail step**
  `source_proposals.propose` (`_where_to_check_safely`, after the LinkedIn and Contacts rematches, before any poll):
  engine-free, no fetch, per active page — a **person** page's GitHub, X, Instagram, LinkedIn, Google Scholar or ORCID
  profile URL (`source_proposals.profile_of`, one canonical form each) written in the page's own text, or in a line of
  the person's OWN turn (`user`, not an agent's saved note) in one of the page's newest 40 conversations that also
  names the page (never by a short name alone when a LinkedIn address itself names somebody else, `somebody_elses`,
  2026-12-25; a held guess of that kind is taken back, `withdraw_on`); a **project/tool** page's GitHub repository whose name is the page's own; and (vision item 1,
  2026-10-28) on a **project, company, concept, tool or place** page, every **link the person saved whose read is about
  the page** (`source_proposals.saved_link_hits`): a saved-link episode (`url` + `media_entity_id`) that one of the
  page's live claims rests on, or a saved-link page whose live `about` claim (link recon) names it (`about_index`, one
  substring-gated pass over `media-*.md` a run). The saved URL as it is on the record, filed under no predicate (where
  to check the page as a whole), `entity:` the saved-link page, its evidence the person's reason when they gave one
  (`saved_why.reason_span`: `{episode, start, end}`, read "in your own words") else `{episode, kind: "save"}` ("a
  link you saved"). Its `entity:` draws no graph edge while it waits (`graph_builder` skips every proposal, ruling 36
  D5). Never on a person page, never a link `reading_hosts.classify` refuses or calls walled (a private
  workspace, a secret-bearing link, a video, a paper, an AI app's page), never a search engine's results page. Never a URL from a name,
  never a handle off a saved post's path. Skipped when the ref (in any spelling of the same profile) is already a source
  or in `sources_removed` under any fact, or past a cap; ≤ 4 a page a run; pages dirty before the run are skipped; one
  `cicada` commit `Where to check <date>` (trigger `sleep/where-to-check`), restored on a failed commit. **Cicada adopts what
  the record backs; nothing is asked (ruling 90, owner 2026-12-01, amends ruling 36 D5's review).** After proposing, the
  step runs `source_proposals.adopt_on` over every waiting entry on the page, an agent's too, and takes one itself — drops
  `proposed`, sets `adopted: <reason>`, keeps `evidence` — only when `adopt_reason` holds: a person's profile whose account
  name is the page's name or an alias, squashed, a LinkedIn id suffix ignored, a name of one short word never enough
  (`named_account`, `handle_is_named`); an ORCID or Scholar id the person's own located line gives while naming exactly
  this one page (`your_words`; never a handle — "<page-a> told me to follow <someone else's link>" names one page and
  carries another's account); on the owner's page, the GitHub login that owns most of their synced repositories
  (`your_github`, `github_repos.owned`); a repository named as its project or tool (`repo_name`); a saved link about the page
  (`saved_about`); an agent's entry whose located words name this one page and carry the link (`agent_found`). An entry
  carrying `match:` (a connection or follow matched by alias or name) and a `website` short of its homepage read
  (ruling 40) are never adopted here. **One account per kind** (GitHub, X, Instagram, LinkedIn, Scholar, ORCID) on a
  person's page: the best-backed one (named, then your GitHub, then your words), never beside a trusted one of that kind;
  the rest stay held. **`fact_sources.trusted`** counts `adopted` like `accepted` (`fact_sources.taken`), so an adopted
  link is the person's own account for a picture and tracked for ruling 26 — except `saved_about`
  (`source_proposals.UNVISITED`): a reference whose read is already in the bank, listed and never re-visited
  (`source_refresh.tracked`). **Held** entries stay `proposed: true`: never drawn (the page block leaves them out and
  counts them in `proposed`), never asked about, adopted by a later run once the record backs them. **The person's no is
  the row's Remove** (`sources/change` `action: remove`): a `user` tombstone no writer re-adds, and on that page that kind
  of link then needs both a named account and the person's own line (`_removed_by_person`); for a saved link, one saved
  with their own reason. **Older items retire:** the step removes every pending `asks: sources` item (the grouped
  "Confirm N links" review, `review: true`, and each one-row question) except one the person took Sleep's settle back on
  (`sleep_settle: undone`, still answered by `inbox_service._resolve_where_to_check` and settled by nothing) and one dirty
  before the run; a link such an item holds is never adopted (`held_refs`). The log line is counts only.
  **Wire:** `GET /entities/{id}/sources` adds `proposed`, `adopted` (the reason, or null), `evidence`, and — derived for the card's chip row —
  `linkKind` (`github | x | instagram | linkedin | scholar | orcid | repo | contacts | website | app | path | note`,
  `source_proposals.link_kind`), `label` and `iconSite` (the site key `…/sources/icon/{site}` serves, null wherever that
  route 404s — always on a person's page, G159). A dry run (`scripts/where_to_check_dry_run.py --memory <bank>
  [--summary]`) lists what the step would propose, reading files only. The page block's row `state` adds `listed`
  (trusted, nothing to visit: a note, a path, an app, a saved link), which the app draws with no word, as it does
  `unconfirmed` (ruling 90 retired "not confirmed yet").

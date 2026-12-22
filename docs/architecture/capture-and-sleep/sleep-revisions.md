<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Sleep: revisions and agents' edits

**A page's prose follows the revision (G104 slice 2, owner 2026-11-03: "Sleep regenerates a page's prose from its
corrected claims when a revision closes one, limited to the pages a revision touched").** Measured before (the same
four notes plus a fifth whose city changes and a person's pinned fix on it; Claude plan at haiku): after the second
Sleep, Key Facts said Friday twice beside Thursday twice, "targets Linux only" twice, Lisbon twice beside Porto twice
— the claims were closed, the prose was not. Stage 5.58 (`revision_prose`, after the claim pipeline, before the hubs):
- **What changed** (`changes_of`): each replaced or removed block of the line diff that took a word away — the tokens
  of its old lines the new body no longer has anywhere (`gone`), and those its replacement brings (`fresh`). An
  addition, a reworded line saying the same things, whitespace, and a capped transcript's slide are no change: a no-op
  revision costs nothing.
- **Which pages:** one where this batch's revision closed or withdrew a claim (`run_claim_pipeline`'s
  `revision_closed`), or one with a passage written from the version Sleep read (a `section_provenance` row into the
  revised episode at its old hash) that says a gone word. The second rung exists because the claim layer is the
  extractor's choice: #581's haiku run held the meeting as a node, never as a day, yet its Key Fact said Friday.
- **Which passages — provenance only** (review of #589): in Summary, Article, Key Facts and Open Questions, a passage
  saying a gone word is offered only when its rows name the revised episode (on a version before this one) and no other
  source it cites still says that word — a passage resting also on another conversation that says it is that
  conversation's word too, never settled by this edit (#581's settle rule). **A passage with no rows is never
  rewritten**: legacy prose, the person's typed or edited line (an edit drops its rows), a line a page merge carried
  (where `git blame` names the merge, not the person) — protection by default. **Rows are never handed to a line that
  had none** (`section_provenance.refresh`, review of #589 B3): a Sleep write that meets a conversation saying the same
  words — exactly, or as a shorter fact the line extends — leaves the line rowless, so a merged-in or typed line never
  becomes rewritable by being repeated. Only a line a write adds, or one that already had rows, is recorded. Beside the
  offered ones, the passages
  this batch wrote from the revision's fresh words (rows at the new hash), so the writer keeps the current fact once.
  **History is never rewritten.**
- **Held, never rewritten:** a passage in a Summary or Article someone rewrote (`has_human_prose`), one carrying a
  pinned fix (G198 `corrections`) about the changed words, or one with a line `git blame` puts on a page-edit commit
  (any door). Its proposed rewrite becomes ONE `page_edit` inbox item per page (`origin: revision`, Cicada's own;
  never a second while one waits), applied or left with one tap. A passage with no rows that says a removed word is
  held the same way — nothing proves Sleep wrote it — so it reaches the person only as this question. If git cannot
  answer the blame, the page's
  passages are all held. A word-level pinned fix elsewhere is applied again over what is written (`apply_corrections`).
- **One call per touched page at most** (stage `merge`, the cycle's engine and consolidation model, ≤
  `agent_max_concurrency` at once, ≤ 40 pages and 40 passages), inside Sleep's write window, committed with the batch
  under Sleep's trailers. The answer: passages rewritten or emptied (removed), and a History sentence per change.
  **Rails in code:** a rewrite keeps no gone word its passage had, adds no capitalised word, number or `[[link]]` that
  neither the passage nor the change gives, holds no heading, fence or relative time word, and never empties the lead;
  a rewrite that now repeats another passage of its section word for word is removed; a removal that would take the
  last passage carrying a fresh word is undone. A History line must name what was there before; one that does not
  gives way to Cicada's plain line ("An edited conversation changed “…” to “…”"). It is dated the day the conversation
  was edited (the stager's `revised.at`, local), merged by date. A change History already records — a line with the
  old and new words that does not call them a conflict, or for a removal one that says the words went — gets no line.
  A failed call or a refused answer leaves the page as it was.
- **No conflict question when the source corrected itself.** Stage 3 used to drop a prose contradiction it found when
  the old side was only words the revision itself took away (`_answered_by_revision`, review of #589); since G98
  (2026-12-06) Stage 3 raises no prose question at all, and the claim layer still closes a corrected value without a
  question (#581).
- **Provenance moves** (`section_provenance.remap`, `episode_revision.provenance_row`): on every page citing a revised
  episode, a span row is located again on the new body (never fuzzily) and a whole-conversation row takes the new hash,
  except on a passage still saying a gone word (it rests on the old version). A rewritten passage keeps its rows into
  other conversations plus the revision. **Held spans move too** (`pending_store.reanchor_held`, before any release):
  only a held dict's `evidence` is replaced.
- **Measured after** (the same notes plus the pinned case, run on the provenance-only rule): every passage whose rows
  prove it came from the edited lines was corrected (Friday, Linux and the unpinned Lisbon fact removed); the pinned
  Key Fact kept and asked about; History gained the three changes, dated; one prose call, 2,086 input / 1,215 output
  tokens; no conflict question. Two Key Facts Sleep had cut off a summary with no rows still said Friday and Linux —
  closed by the next bullet: rerun, nothing outside History says Friday, Linux or Lisbon but the pinned fact (kept,
  asked once), with 22 of 23 Key Facts carrying rows before the edits. Case by case on the G104 row. `test_revision_prose.py` pins the cases end to end through `sleep_cycle.run` on the engine seam,
  plus a pinned fix, a blame-only edit, a merge-carried edit, a passage citing a second conversation and one with no rows.
- **A Key Fact cut off a summary keeps that summary's rows (2026-11-04).** Two places cut a summary into Key Facts and
  used to drop its provenance, so the provenance-only rule could never correct them: Stage 2's merge of two extractions
  of one page (the shorter summary loses; its sentences become facts — `entity_resolver._merge_entity_payload`, now
  `section_provenance.merge_selected(split=True)`), and Stage 5's bounded Summary (`bound_summary` →
  `retain_orientation`, `merge_sections_fallback`'s displaced sentences — `conflict_resolver._split_fact_inputs`). A fact
  that is a contiguous part of an input summary or description, or of the page's old Summary, carries that text's rows
  (its conversation and body hash), through the same `section_provenance.refresh` writer. Only a fact new in that write:
  a Key Fact already on a page keeps what it had — **facts written before this change have no rows and stay untouched
  by the revision pass**, as does a fact cut off a summary a model rewrote (its words are no input's).
- **Left:** two passages the same batch's merge wrote that say the current value in different words are not always
  folded into one.

**A correction reaches everything it touched (G104 slice 3, owner 2026-11-23: "if it consolidated a mangled
transcription, and then we update it, the info that that file affected, can be detected and patched in a way so as not
to cascade, but being aware tho. This is smth that should extend to all sources"; TODO ruling 75; plan
`docs/plans/2026-11-23-g104-corrections-propagate.md`).**
- **One meeting, one episode** (`meeting_transcripts.file_key` / `winner`, `folder_source._meeting`): in a `meetings`
  folder, files whose names carry the same date **and** time are one meeting (a date alone never joins). The episode
  holds the greatest `(mtime, relpath)`; a newer file takes it over in place (`EpisodeDraft.replaces`, same id, a
  `revised` record, `previous_source_ids` kept) and the file it held is recorded in `replaced_files` (capped at 20), never
  read as its own conversation; a replaced `(relpath, sha)` never wins again while the held file stands, so a rescan
  after a lost manifest cannot flip it back. Deleting the held file stamps `held_gone_at` and the sync answer asks the app
  for the next newest (`FolderSyncResponse.resend`; the app drops it from its manifest and posts it, or reports it
  deleted); until it arrives the episode keeps its words. Every file gone: tombstoned as before. Two live episodes that
  already share a stamp are never guessed between.
- **An edit to a file that still exists is a revision**, a split note's sections too: a renamed H2 is matched to its
  episode by `section.index` (exactly one vanished and one appeared at that position), a removed section or a file that
  crossed `SPLIT_CHARS` revises the lost section to an empty body (`episode_revision.attach` builds a revision for an
  emptied episode), never a tombstone.
- **A source deleted outright keeps what it taught, marked** (ruling 75 b): its claims stay open and counted; every door
  that draws their evidence carries `sourceRemoved: true` beside the span's `status` (`source_spans.Source.removed`,
  provenance, page citations, recall detail, `cicada_sources`), derived on read, nothing written.
- **The cascade** (`revision_cascade`, Stage 5.575, once per batch after the revision claims settle and before 5.58):
  a page whose name was in the version Sleep read and is gone from the revision, and that nothing else supports
  (`support_of`: another conversation — waiting ones included, found by the lexical index — an open claim the revision
  did not close, a person's or agent's commit by `Cicada-Author`, a pinned edit or alias, a project, a Contacts card, a
  source the person added, an import), is archived (`archived_by: revision`, the episode recorded), its open questions
  settled by `inbox_tend`'s engine-free `source_corrected` rule; `POST /entities/{id}/restore-correction` puts it back,
  committed as the person, so it is never archived again by this rule; a later real mention revives it too. A kept page
  is listed with the support that kept it. An alias said only in the removed text, on no owner, project or media page,
  is dropped (never added to the person's removed aliases). A held name (`pending_store`) loses the revised conversation
  from `heard_in` and every held claim only the removed text said (`drop_held`) before release, so a page born in the
  revising drain never carries the old value; the same goes for the held line's first-read prose (summary, key facts,
  history) that says a removed word (`pending_store.drop_prose`). A page that lost a claim but whose name the revised
  conversation still says is kept (`still_named`). **A claim whose date came from a corrected line** (its span on an
  unchanged line, its start or end said by the changed lines — `episode_revision.says_day`, ISO or a day near its month,
  six languages, no model): the revision's re-read item is kept by `keep_changed` and supersedes the old-dated claim in
  Stage 3 (`redated`, no question); a held old-dated claim is dropped before release. A relative date moves nothing.
  **A revision is the same conversation's people and things:** before `keep_changed`, a re-read name whose bare form
  (`entity_resolver._bare` — a trailing note in brackets stripped — then case, accents and spacing folded) equals
  exactly one name or alias of an entity the first read of that conversation made (a page citing it in
  `source_episodes`, a held line heard in it) is rewritten to that entity's name (`episode_revision.canonical_names`);
  none or several, nothing is rewritten.
  **Removed words** (`revision_prose.tokens`) count any word with a digit, but a numeral counts as removed only when a
  number replaced it ("5 December" → "12 December"), never a timestamp or list number on a removed line.
  **Nothing cascades past independent support.**
- **Told, not asked** (ruling 75 f): each run's detail carries a `corrections` object (null when nothing was revised):
  conversations revised, claims withdrawn / superseded, passages rewritten, pages archived (openable, with Restore),
  aliases dropped, held claims dropped, questions withdrawn, pages kept and why — ids, enums and counts only; every
  touched page gains one dated History line naming the corrected conversation; the Sleep commit body lists the revised
  and archived ids.
- **Left:** a later conversation resolved to an archived page is independent support, so it is never second-guessed;
  events (`happened`/`milestone`) stay `progress.py`'s; the live bank's one pre-existing duplicate meeting is not
  repaired.

**An agent's edit of a source is a contribution (G244, owner 2026-11-23: "if you come and change something in the
transcript for example … that 'contribution' should be documented, with your model, harness, etc. even if it is the raw
file directly"; TODO ruling 76; plan `docs/plans/2026-11-23-agent-source-edits.md`).** An agent that edits a raw file in a
watched folder was invisible: the app posts the new bytes, the folder stager records a revision, and the corrected words
read as the recorder's. Now the edit is recorded by a hook, never by the agent's memory (G105's rule):
- **The door.** Claude Code's `PostToolUse` on `Edit|Write|MultiEdit|NotebookEdit` runs `cicada-hook source-edit`
  (`api/hooks/source_edit.py`, stdlib, run by path). It matches the edited file against `GET /sources/folders` (cached in
  `$CICADA_HOME/state/source-edit-folders.json` for 60 s, so an edit outside every folder costs no request and no log
  line), requires a regular file under a folder's resolved root (a symlink is never followed; the longest root wins; a
  file the folder's globs exclude or past the app's 2 MB sync cap posts nothing), hashes its bytes (sha256, the app's
  `FolderScanner.sha256`) and posts `{folder_id, relpath, sha256, harness, session_id, transcript_path?, tool, at}` to
  `POST /capture/source-edit`. The backend never opens the path and the post carries no word of the file. The log line is
  an outcome and a count (`attached: 1 episode`), never a path. A shell command's edit is not seen by a hook: the agent
  declares it with `cicada source-edit <file>` (the CLI names the calling session). Never a heuristic over mtimes: a wrong
  attribution is worse than none.
- **Matched by content, either order** (`source_edits`): the record waits outside every bank and git keyed by
  `(folder_id, relpath, sha256)` for 7 days; the stager attaches it to the episode(s) it writes for that file's bytes, or,
  when the sync landed first, it attaches at once to the episodes whose `content_sha` and folder match and whose version
  was staged around the edit's time (2 minutes before to 15 after; a no-op write or a declared edit of bytes staged long
  ago attaches nothing) — one commit, the agent as `Cicada-Author`, its session as `Cicada-Session`. A split note's
  contribution lands on each section whose body changed. A body with no earlier version is wholly the agent's only when
  its tool wrote the whole file (`Write`); an `Edit` of a file Cicada had not seen yet names the editor and claims no
  span. A run names an editor only for the body it read (the contribution's `content_hash` is the episode's). The episode keeps `contributions: [{harness, model, effort, session, at, content_hash, ranges}]` (`storage.md`).
- **Said where the words are drawn.** A span that overlaps a contribution's `ranges` while the body is still the one it
  edited is `correctedBy {harness, model?, at}`; the app notes it beside the citation, "Corrected by <harness> · <model>",
  and the Corrections section of a run says "Edited by <harness>". The line stays its speaker's words: trust, evidence
  kind and speaker are unchanged, and the agent is named, never trusted more or less.
- **Left:** Cursor (`afterFileEdit`), Codex and Gemini hooks post the same record (G244 follow-ups); an agent's direct
  edit of the bank itself is already forbidden by the contract and is not detected here; a folder added in the last
  minute is seen after the hook's cache expires.

<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Capture: imports, turns and the awake read

**Whose export it is (G291, 2026-12-22; `save_accounts.from_export`).** The one file of an export that names its account is
read for that name alone: X `account.js`, Instagram `personal_information.json`, TikTok `user_data*.json`, Reddit
`statistics.csv` (the handle, on each save); ChatGPT `user.json`, Claude `users.json` (the email, as the conversation's
`account`). No phone number, birthday or real name is kept, and a drop naming two accounts of one site, or a team's file,
names none. Importing the same export again labels what was already held. A folder the app walks sends lists alone, so its
saves stay unlabelled; the zip does not.
**Another import** compares with `imported_hash`, so the same export is a skip. A newer one replaces the imported part (an edit in
place, `merge_relayed_tail`): the later turns it holds are the person's own now and go, matched in order; the rest stay after it.
The person sees each later turn in the Reader as "Relayed by Claude", never "You". **Ruling 60 on a relayed chat:** a person's
turn, relayed before or after the import, is read as theirs when looking for a password, so it stays out of an engine's read and can
be removed, though its provenance stays the model's. A Remove moves `tail_at`, and text taken out stays out of a re-sent turn.

**Per-turn capture (`api/services/turn_capture.py`, `POST /capture/turn`).** The hook posts `{harness, session_id,
messages: [{speaker, text}], turn_id?, retry?, model?, cwd?, hook_event, utc_offset_minutes?}` — one turn (Cursor) or one exchange (Gemini
CLI), each text trimmed by the hook to 256k characters, never `transcript_path`, attachments, an email or a thought.
The writer is the Stop hook's (`transcript_capture.write_session`): one episode per session (G104), the same body,
`content_hash`, `turns` sidecar, G110 metadata and `capture_kind: transcript`, so continuity, titles and the Reader
read it unchanged. A posted turn is cleaned like a transcript turn (`transcript_extract.clean_turn`: code fences
stripped, `episode_scrub`, 16k a turn: a person turn's head, a reply's head or head+gap+tail; ruling 100). **The episode
is the state:** `hook_turns` (outside the hash, before `turns`) records each kept turn's offset, speaker, hook turn
id, time, model and reply gap, so the next firing splits the body back into turns; a body that does not re-render
byte for byte from it — or whose index was hand-poisoned (a missing key, a non-integer or infinite offset) — is
refused unwritten (`state_mismatch`), never a 500. Cursor turns are keyed by `generation_id`: a re-fire
with the same text is `unchanged`, a later reply for the same run replaces the earlier one (only the final reply is
kept), and a reply lands after its own prompt even when a follow-up was queued. Gemini CLI exchanges carry no id:
the same exchange again is `unchanged`, a `stop_hook_active` retry of the last prompt replaces its reply, and
anything else appends. The session cap is gate B2's (`transcript_extract.window`): once the middle is dropped it
cannot be re-read, so the head stays fixed and the tail sheds its oldest turns a block at a time into the counted
gap. The demo rule is the Stop hook's: the turn goes to the real bank left most recently, or `409`. A turn's time
is the backend's arrival time (Cursor's payload has none).

**Cursor's hook** (`api/hooks/cursor.py`, one command): `sessionStart` is startup context (`mcp.md`);
every output carries `{"continue": true}` — even for a payload it cannot read (oversized prompt-first JSON, bad
UTF-8), so a prompt is never held back by Cicada — and `beforeSubmitPrompt` posts with a 1.2 s bound (it holds the
person's message); `afterAgentResponse` posts with 3 s. `CICADA_CAPTURE=off`, a remote session (`CURSOR_CODE_REMOTE`) and
a payload over 1 MiB post nothing. `cursor_registry --hook startup|capture` makes them two switches in
`~/.cursor/hooks.json`, every other tool's entries kept; `/agents/wiring` reports capture as Cursor's `autosave`,
with its install in `connect` and its removal in `autosave_off`. **Gemini CLI** runs the capture script as
`capture.py --harness gemini-cli` under `AfterAgent` (registered by the setup prompt the person's own agent runs;
`registry.py` writes its timeout in milliseconds), prints `{}` and posts the exchange. **Antigravity** (G248) runs
`capture.py --harness antigravity` under `Stop`: the script reads `conversationId`, `transcriptPath`, `hookEventName`
and `cwd` as Claude Code's four fields (never `lastUserInput`), prints `{}` (Antigravity parses a hook's stdout) and
posts to `/capture/transcript`. The backend reads only `~/.gemini/<surface>/brain/<conversation id>/.system_generated/
logs/transcript[_full].jsonl` for a surface of `antigravity-cli`, `antigravity` or `antigravity-ide` — that exact
depth, the id the conversation's own folder (`transcript_capture._antigravity_log`), the compact log read as its full
sibling. `extract_antigravity` keeps a `USER_INPUT` step from `USER_EXPLICIT` (its `<USER_REQUEST>` only, never the
harness's metadata blocks) and the last `PLANNER_RESPONSE` before the next one; a response carrying `tool_calls`, and
every other step type (`GENERIC` tool results, commands, browser steps), make what came before narration; the
harness's own steps (`SYSTEM_MESSAGE`, where Cicada's injected note lands) are counted and never kept. All three
log one line per firing to `capture.log` in the Stop hook's shape (`<harness> <sid8> <event> <outcome>`), never content: a
validation error's echoed `detail` is logged as `invalid request`.

**A session from another machine (G181 phase 2, owner ruling 2, 2026-10-16 — the transcript rail amended).** When
`CICADA_API_BASE` names a server elsewhere, the backend there cannot read the session (it never opens a path a client
names), so the session is read **on the machine where it lives, by Cicada's own extractor**, and only what the
extractor keeps crosses the wire:

- **The client's half** (`api/hooks/capture.py` → `hook_client.py` → `session_post.read_local`): the same path rules
  as the backend's own read (`transcript_capture.validate_transcript_path`: under the harness root, `.jsonl`, a regular
  file, `<session_id>.jsonl` for Claude Code, within the size cap — a stray path is refused unread, `refused:
  outside_root` in the log), the same `transcript_extract.extract` (scrub, fences, 16k turn caps, the 1M session cap's head,
  tail and marker; the agent's replies always kept here), then `POST /capture/session` with `{conversation,
  transcript_bytes, transcript_size, cwd, hook_event, effort, workspace, utc_offset_minutes}` and the device's token —
  never the path. `utc_offset_minutes` (ruling 34, additive: an older server ignores it, an older hook omits it and the
  server's zone decides) is this machine's UTC offset at the session's first turn (`hook_client.utc_offset_minutes`), so
  the id the server mints carries the person's day; a client's per-turn post (Cursor, Gemini CLI) carries it too.
  This is the hooks' one exception to "stdlib only": it imports Cicada's extractor from its own checkout, lazily,
  only in client mode. The extractor reads about 11 MB/s (a synthetic 27 MB transcript: 2.4 s for the whole firing),
  so a transcript over 16 MB is handed to a detached child of the same hook (`start_new_session`, its own 120 s
  budget) and the firing returns at once.
- **The server's half** (`transcript_capture.capture_posted`, `session_post.from_wire`): every field re-validated,
  every turn cleaned again (idempotent on what the extractor sent), a turn over its cap refused (`turn_over_cap`, 400 —
  never trimmed into something the extractor did not keep), the session cap re-applied, counts recomputed, replies
  dropped when this server's owner turned them off. Then `write_session` under the same `_lock` and `episode_lock`:
  one episode per session (G104), ids minted here, the same body, hash, sidecar, G110 metadata and demo redirect. The
  device id from the token is recorded as `device:`. **Superseded** uses the client's numbers: a post that read fewer
  bytes than stored while the client's file (stat'ed when it sends) holds at least that much is `superseded`; a file
  that really shrank is still captured.
- **The spool** (`hook_spool.py`, `$CICADA_HOME/spool/capture/`, 0700/0600): a post that does not land (no answer,
  401/403, 409, 5xx) is kept; 400/404/413/422 are dropped (a resend cannot fix them). Each entry names its target
  — the server's address and, once heard, the bank id a capture answer gave — and is sent only there, carrying
  `bank_id` so the server refuses it for another bank (G202; `headless.md`). A session keeps one entry per server, its
  newest (posts are cumulative); a live post that lands deletes the one for that server and bank. A successful MCP
  call or `cicada` command also flushes what waits for its server. Each firing that lands then flushes the rest,
  oldest first, inside the hook's 4 s client budget (under its registered 5 s; a SessionEnd flush never flushes), one
  flusher at a time (`flock`), refreshing a session's `transcript_size` from its file. No answer or a refused token
  (401/403) stops the flush; any other answer that is not final (a 5xx, a 409) is about that post: a session's entry
  is skipped and kept, so one stuck session never holds back the turns behind it (backend hunt, 2026-10-16). Per-turn
  posts (Cursor, Gemini CLI) are FIFO and a new turn waits behind any waiting turn (a turn that does not land holds
  the turns after it), so the episode keeps their order; Cursor's prompt hook
  never flushes (it holds the person's message). Bounded at 2,000 entries / 128 MiB, oldest dropped and counted in
  the log. The recall hooks read the same base and token; they do not spool (a read).
  **What a second machine's captures need to reach the home (B3, 2026-11-24).** (1) *A 202 is not a write*: a
  session post the server answered `202 accepted` (`routers/capture.py::answer_within`) stays in the spool marked
  `accepted_at` and is sent again after `hook_spool.ACCEPT_CONFIRM_S` (30 s); only an answer with the finished write
  (200/201) drops it, so a write that failed after the 202, or a home that restarted between the two, loses nothing (a
  resend is `unchanged` when it had landed). The same on the home's own loopback path (`_flush_local`). (2) *Nothing
  waits for the next firing*: a plain client (`CICADA_API_BASE`, no process of its own) starts one detached retrier
  when a post did not land (`capture.retry_spool`, one at a time by a lock in the spool folder, backing off 20 s to
  5 min, gone when nothing waits for the server or after 2 h; the child that reads a session over 16 MB starts one too —
  the retrier's own marker is `CICADA_HOOK_RETRIER`, never the long-read child's `CICADA_HOOK_DETACHED`); a machine that keeps a copy has its backend's follower
  send the spool through the same transport as every other request to the home (`replica._flush_hook_spool`, session
  and turn routes only; an entry whose target names the bank the copy follows goes whatever address it was captured for,
  and a computer that becomes the home drains its own bank's entries into itself, `home_move.drain_own_spool`).
  Marking an entry (accepted, held) or removing it re-checks, under one short spool-wide `flock` that `put` also takes
  around its rename (`.mark.lock`, never held across a post, a hook never waits past 1 s), that the file is still the
  one that was sent (`hook_spool.signature`: mtime + inode), so a newer snapshot of the session is never overwritten
  and a dropped entry never comes back — in `_flush_local` too. (3) *Said, not silent*: the spool counts what was refused for good or dropped by its bounds
  (`.counters`), and every session post carries `unsent` (`{waiting, held, rejected}`, counts only). An entry that
  leaves without landing is counted **before** it is unlinked, under the same lock (`hook_spool.remove(rejected_home=)`):
  it is never gone and uncounted, and a count that cannot be written keeps it for a later pass. An entry that could not
  be read this once (an `OSError`) is left, never deleted; only one that was read and is no entry goes. (4) A hook that
  posts a path to a copy's own backend is answered by `replica_gateway` instead of `409 replica_read_only` (`headless.md`).
  (5) *A local entry never waits for a hook (2026-11-25)*: the entries `_flush_local` resends (`/capture/transcript`, the
  loopback port) are also sent by the backend itself once it is up (`local_spool`, a thread from the lifespan: first pass
  5 s after the start, each minute while one waits, three a pass), through the route's own writer on the home or a single
  computer and `replica_gateway` on a copy; an entry for another address or port is not taken, and one whose transcript is
  gone, refused or empty is removed and counted in `rejected` (`_flush_local` counts a refusal too). `headless.md`.

**After capture: the awake read (G207, ruling 36 D2, 2026-10-22).** A captured conversation is usable before Sleep
reads it, through a separate job that never runs inside the capture write. `/capture/transcript`, `/capture/session`
and `/capture/turn`, the relay (`cicada_capture_turns`) and an inline import call `awake_read.after_capture` /
`after_import` once their writer has returned. That call only queues a job on one daemon worker
(`cicada-awake-read`), keyed by bank, episode and kind, so a burst of turns debounces into one job. Only a `created`
or `updated` write queues anything. A job held back by Sleep, a re-embed or the admission is retried after
`RETRY_S` (120 s).

- **Step 0, no model** (`index_now`): `INDEX_SETTLE_S` (3 s) after the capture, the episode's passages are embedded
  into the episode table (`vector_index.index_episode_stems`). That is a targeted upsert: the same cut and model as
  the table holds, no other episode's rows touched, and a table it cannot diff (another model, another width) is
  `skipped`, never rebuilt from part of the bank. It gives way to Sleep within one chunk of `STOPPABLE_CHUNK` (64) texts (`should_stop`, review of #423), writing nothing
  of the batch and freeing the index's write lock for Sleep's own sync, and is retried after; a big import is queued in
  jobs of `IMPORT_INDEX_BATCH` (64) conversations so finished ones stay. It does not start while Sleep runs, while a search-model re-embed is
  running, waiting or due (`embedding_models.pending_switch`), with a hosted embedder (`runs_on_device`), or in a
  demo bank. The word index needs no job: it is fresh on every read (`search_index.ensure_fresh`, a 1 s TTL).
- **Step 1, the quick read** (`quick_read`): when the conversation ends. A Stop fires every turn, so "ends" means a
  `SessionEnd` flush (`ENDED_S`, 5 s), an import of at most `IMPORT_READ_MAX` (5) conversations, or `QUIET_S`
  (600 s) with no new capture; a relayed conversation has no end event and waits for the quiet window. The read is
  Stage 1's own extractor (`entity_extractor.extract(..., stage="quick_read")`), run once, with the person's engine
  resolved like a scheduled run (`resolve_settings(user_triggered=False)`, rulings 4 and 31) and its small model
  (`agent_disambiguation_model` / `codex_disambiguation_model` / `litellm_disambiguation_model`). It keeps only the
  claims whose subject is a page that exists (the pages' names and aliases, plus the owner's self-references,
  through `claim_pipeline.subject_resolver`). A name with no page is *held* in the record for Sleep's promotion,
  never minted and never parked in `pending_store` (Sleep reads the conversation itself, so nothing is counted
  twice). The output is one provisional record, `<bank>/.awake/<episode>.json` (`storage.md`). It is written under
  `write_admission.admitted`, off the event loop, never across the model call, and not at all when Sleep read the
  episode meanwhile. The same body revision is never read twice. At most `READS_PER_HOUR` (20) reads per process;
  past that a conversation waits for Sleep, which is logged. Nothing provisional writes a page, a claims fence, a
  pending line or a commit.
- **Sleep settles** (`awake_read.settle`, right after `_mark_episodes_processed`): each provisional claim of a
  retired episode is **confirmed** (the same deterministic claim id is now on its page), **corrected** (the page
  holds a claim from that conversation with the same subject and predicate) or **dropped**. The counts are logged as
  numbers only, then the record is deleted. A record whose episode was edited again stays for the run that reads
  the new revision.
- **`CICADA_AWAKE_READ`** = `off` | `index` (step 0) | `on` (steps 0 and 1). When unset: step 0, plus step 1 when
  `awake_read.QUICK_READ_DEFAULT` says so. There is no Settings switch (owner D2). The suite's conftest sets `off`.
  The default was decided by `benchmarks/awake_bench.py` (the numbers are in the PR and below).
- **Measured (2026-10-22, saga-01, Claude plan, haiku for answer, judge and quick read, 3 repeats, 12 questions;
  11 answerable only from a new conversation, 1 control):** easy set (6 new conversations): (a) today **1/12** every
  run (only the control), (b) step 0 **12/12** every run, (c) step 0 + 1 **12/12** every run. Hard variant (the same
  plus 30 unslept distractors): (a) 1, 1, 1; (b) 12, 12, 12; (c) 12, 12, 12, and 12, 12, 12 again on the final ranking of the provisional block. Today's recall states the stale fact on
  9–11 of 36 answers (contradicted); (b) and (c) on none. The quick read costs **1 call per conversation** (1.01 with one retry in 108), about
  10.8k input tokens (mostly Stage 1's own prompt) and 1.0–1.6k output, 6–8 s. In the verify run, Sleep's settle
  of one quick read was 3 confirmed, 1 corrected, 1 dropped. **(c) does not beat (b), so step 1 is built but off**
  (`QUICK_READ_DEFAULT = False`): step 0 alone closes the measured gap. Revisit when a set where (b) is below its
  ceiling exists (more new conversations than recall's 3 excerpt slots can hold on one topic, or questions that need
  a fact joined across conversations).

<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Capture: from every agent

- **Reads everything, still (rulings 13, 16 as amended by 62).** A lean read is a read: everything waiting when a run starts is
  consolidated by the end of it, the lean part with no model.
- **Measured.** All on scratch banks, Claude plan at haiku, the connector gate off, input tokens gross of cache. **25 bookmarks:** before 56 and 57 calls, 269k and 272k input tokens, about 2.5 minutes; after 0 calls, 0 tokens, 2 seconds. **The owner's 22-item shape** (7 coding sessions of which 2 long, 5 short chats, 6 bookmarks, 4 tab groups), fresh bank: before 62 calls, 421k tokens, 1 batch, its first commit after 54 calls; after 59 calls, 383k tokens, 4 batches, its first commit after 11 calls, its largest batch 19. The same again on a bank that already has those pages: before 92 calls, 522k tokens, 1 batch, first commit after 66 calls; after 75 calls, 461k tokens, 3 batches, largest 34. Conversations are most of a mixed run, so the lean pass saves little there, and more batches mean more merges (5 to 16 on the fresh bank) and a `skills` call each: the bound buys what a stop can cost, not fewer calls. **Retrieval** (15 messages about 25 bookmarks, 12 sharing words with the title and 3 only meaning; 4 unrelated; real doors, with vectors): recall 12/12 and 3/3 both when Sleep had read them and with the lean pass; the hook's note 3/12 before, 12/12 after, 0/3 by meaning both; Ask 3/4 before, 4/4 after; unrelated messages: the note 0/4 both, Ask 0/1 both, recall 4/4 both (its top-one rule shows the nearest page in a bank that holds nothing else). Words only, read by Sleep: recall 11/12 and 1/3. Nothing woke a save in all of it. **At scale:** 3,000 titles drawn from the same 70 technical words, a worst case: the leg's p95 is 3.9 ms, and 6 of 15 unrelated coding messages drew a line. Real titles have far more words; count `reason: saved` in the ledger on a real bank. **The read back:** a conversation naming one link and one whole title woke those two and not the link only the agent said; the next Sleep read them in 9 calls, and they are read for good. **Lost, disclosed:** the `covers` claims and the page's edges to concepts that a read made from the title's words, so a lean page draws unconnected until it is read. `test_lean_pass.py` pins each case.
- **What reading a save costs, measured (G245, 2026-11-24).** `benchmarks/consolidation/saves_battery.py` (fixture `saves_fixture.py`, invented saves, scratch bank, the verify skill's isolation; its README paragraph has the method and what it does not prove) woke 87 saves of one bank and read each alone, once, with today's reading, on the Claude plan at haiku, twice: on top of the baseline a save costs **2.0 to 2.2 calls, 13.1k to 13.6k input tokens gross (10.7k to 11.2k from the prompt cache) and 1.8k output tokens** (Stage 1 one call, 10.5k in, about 1.0k out; merge, fact fold and disambiguation most of the rest), about 5.7 to 5.8 s of a run's wall time (573 s and 582 s against the 113 s baseline, over 81 extra saves), the ledger's model seconds adding up to about two calls at once. Today's reading also puts a stranger's words on the owner's page (10 to 11 claims, "saved X" acts apart), makes a quiet page for each post author (8), and writes 31 to 36 claims on the one page 50 posts name, none `external:`; those are the content tracks' gates, not a verdict on reading saves. Output tokens had never been measured before this.

**Indexed, not consolidated (owner ruling 2026-10-18; G71, G94).** The owner's Takeout with history brought 45,879
watches as 2,532 day episodes and 3,156 playlist saves, and every one was queued for a full Stage-1 read — hours of
plan usage to fill the graph with channel and video pages and "who is X" questions. Owner: "maybe overanalyzing the
watch history is too much … Maybe just have it there and then maybe the metadata has it as embeddings or something."
So watch history and list saves are a record to look up, never a conversation to read:
- **What is index-only — one predicate, `history_index.kind`.** A watched day (`source: watch-history`), a month's
  summary (`source: watch-history-month`), and a save from a platform's saved list: origin `youtube-playlist` (a
  Takeout playlist, Watch later included, or the agent's read of Watch later), `instagram-saved`, `tiktok-saved`,
  `x-likes`, `x-reposts` (the browser read of the person's own reposts, `mcp.md`), `linkedin-saved`, and `reddit-saved` / `x-bookmarks` only under the folder the export reader names
  (`Saved posts`/`Saved comments`/`Upvoted`, `Bookmarks`) — the Reddit and X connectors share those origins under other
  folders. G245's browser lists write under the same labels (`x-likes`/`Likes`, `instagram-saved`/`Liked posts`,
  `reddit-saved`/`Upvoted`, `youtube-playlist`/`Liked videos` or the playlist's name), so an export's row and the browser's
  are one row, and a gate test walks every list through this predicate; a post on two lists is one page whose
  `collections:` names both (`mcp.md`, "More lists, folders, catching up and a post's own day"). A save carrying the person's own note is read (no list door carries a note; one that did is stamped
  `has_note` and queued). Every other bare save is lean, the same way (*The lean pass*, ruling 62, below). **The
  person's words always win:** a list save whose frontmatter carries `saved_why`, `saved_why_earlier` or `has_note`
  is never index-only, so when they later say why they saved it (`saved_why.attach`/`edit` — e.g. a bookmark of a
  video already in their imported Watch later) or a repeat Telegram `/save` adds a reason
  (`history_index.mark_person_words`: `has_note`, re-queued when the index had read it), it goes back to the model;
  and `retire` never flips a queued list save whose body holds such a section (`## Why it was saved`, `## Saved
  because`, `## User note`) — it stamps it theirs instead.
- **Read without a model.** Capture writes them read (`processed: true`, `processed_by: index`: the stager's
  `queue_for_sleep=False`, or `media_ingestor.write_media_episode`). `history_index.waits_for_model` is the one
  "waiting for Sleep" predicate — the drain's freeze and its waiting map, the one-batch cycle, `/status`'s
  `unprocessed`, the state queue depth, sleep debt, a paused run's remaining ids — so an index-only episode never
  enters a model batch, a frozen list or a run's progress. **A bank that imported before the ruling** is handled by
  Sleep without re-import: at the start of every run that holds the bank (drain, one-batch cycle, the scheduler's
  tail-only run), before anything is frozen, `sleep_cycle._index_without_model_safely` marks every queued
  index-only episode read (`history_index.retire`, under the episode lock, re-checked before it flips) and writes
  the month summaries, in `cicada` commits of at most 500 files (`Indexed without a model <date>`, manifest lines
  `episodes/<id>.md: indexed (source: n/a, trigger: sleep/index)`, no engine trailer); a file dirty before it ran
  keeps its own writer and is skipped (it stays out of every batch meanwhile); a failed commit restores what it
  wrote. Measure first with `api/.venv/bin/python -m api.scripts.history_index_dry_run --bank <path>` (counts only,
  writes nothing: waiting, for the model, index-only by kind and origin, months against summaries).
- **The month summary is the signal, counted with no model** (`watch_history.rollup`, one episode per platform per
  month, `source_id` `watch-history-month:<platform>:<YYYY-MM>`, through the stager, read by the index): how many
  videos over how many days, the channels watched most (videos and days), the channels come back to across
  different ISO weeks, the videos watched on more than one day, and each day's count. Deterministic — the same days
  give the same words whichever order the doors brought them — and rewritten only when a day's words moved (the
  stager's hash). The import doors write the months they touch; Sleep writes any a bank lacks.
- **Found by lookup.** The files stay in `episodes/`: the lexical index covers every episode, and the episode
  vectors — synced at the end of a model batch, which these never reach — are synced by the tail's
  `_embed_indexed_episodes_safely` whenever an index-only episode is newer than the vector index (incremental by
  content hash; with the model the table holds; a bank with no vector index waits for its first). Recall's excerpts
  and search find a day or a month by its titles and channels; **Ask** reads the record for a question about
  watching (`watch_history.lookup`: a range — this/last year, a named year, since or between, the last N days, ever,
  "the most", "when did I first/last watch" — answers with a table counted from the watched days at read, no model
  (`watch_history.summarize`, bounded whatever the range; `mcp.md`); a named month with its summary; otherwise the
  watched videos whose title or channel holds the question's words, whole words, dated, the newest 40; only for a
  caller with the person's `sources`, and the answer may rest on it with no page retrieved); the **timeline** counts a
  watched day on its own day ("Watched N video(s) on YouTube") and never lists a day or a month as a capture.
- **A watched day is not a mention (decided 2026-10-18).** A channel page is never written by history: no claim, no
  `source_episodes`, no `last_referenced`, no lift, no decay-clock move, no page minted, no inbox question. Why:
  decay counts *conversations* (`decay_policy.conversations`) and a watch is not one — like a memory export entry,
  it is a record the platform kept, not the person's words; a watch is often autoplay or background; and at 45k
  watches, up to 400 a day, any page sharing a channel's name would be held at the repeat floor for good, which
  would make "absence of mention is a signal" meaningless for it. What the page gains instead is read-time and
  derived: `cicada_recall_detail` on a page whose name or alias IS a channel in the history (exact, case and spacing
  folded, never fuzzy) appends one line — videos, days, first and last day — computed from the days' frontmatter
  (`watch_history.channel_line`, cached in memory per change of the day files), never stored.

**Conversation identity (G48).** An MCP episode carries `session_id` plus `harness` and
`project_dir` when exposed — minted once per MCP process from `CLAUDE_CODE_SESSION_ID` →
`CICADA_SESSION_ID` → a `ses_*` fallback that groups but never resumes. Entities credit to
conversations transitively via `source_episodes`. A conversation row's `model` stays null. The
model lives per turn instead (round 4, G49's reservation lifted for harness writes, TODO ruling 11):

- the Stop-hook episode's `turns` sidecar records each agent turn's `model`/`effort`;
- a claim written through the MCP seam carries `recorded_ts`;
- `turn_authorship.py` joins the two at read (`authorModel`/`authorEffort`), never guessed and
  never self-reported.

An app with no capture hook (the Claude app, ChatGPT, a remote connector) has no turn to
join, and neither does a Codex MCP write, because Codex gives an MCP server no session id; nor yet does a Cursor
or Gemini CLI MCP write, whose captured episode exists but whose MCP session is not tied to it. The app
then says the model wasn't shared.

#### An agent's own memory notes (ruling 43, 2026-10-27)

Owner: "yes 100% cicada can read claude memory notes." Claude Code keeps auto-memory notes per project —
`~/.claude/projects/<project>/memory/*.md`, each with a YAML head (`name`, `description`, and `type`,
`originSessionId`, `modified` at the top level or under `metadata`) — plus a `MEMORY.md` index. They are agent-written,
curated summaries, often a cleaner record than the raw turns. The transcripts beside them keep their own rail.

- **Who reads: the harness's own hook.** `api/hooks/memory_notes.py` (stdlib, run by path) reads every project's
  `memory/*.md` on the machine where they live and posts their bytes to `POST /capture/agent-memory`; the backend parses
  bytes (`api/services/agent_memory_notes.py`) and opens no path for this source. Why not the backend: its one read
  under `~/.claude` stays the validated transcript read, and a client of a server elsewhere (ruling 28) or a headless
  server could not reach the notes anyway. Why not the app: Linux and a plugin-only install have none. The hook fires
  inside a session, which is when notes change. Only `<project>/memory/*.md` regular files are read — no symlink at
  any level, no `.jsonl`, nothing over 256 KB; `$CLAUDE_CONFIG_DIR/projects` when the harness sets one.
- **When.** After a Claude Code `Stop` or `PreCompact` (never `SessionEnd`, whose time is the person's exit) the
  capture hook stats every note and compares a fingerprint (each note's path, mtime and size) with the last post that
  landed (`$CICADA_HOME/state/agent-memory-notes.json`). Only when a note changed, appeared or went away, the server
  changed, or an hour passed (a bank switch, the switch turned back on) does it start a detached `--sweep` child, so the
  harness never waits; a lock keeps two sessions from sweeping at once. The first firing after install has no
  fingerprint, so it back-fills every note once; every later post is idempotent. A post that does not land is not
  spooled: the fingerprint stays, and the next firing sends again. One `capture.log` line per sweep: counts only.
- **The post** is a full snapshot (`complete: true`), newest first, at most 2,000 notes and 8 MB of note text
  (`request_limits`: 12 MB); past either, or with any note skipped rather than read (a symlink, over 256 KB, unreadable),
  it is sent incomplete and tombstones nothing. On a client it goes to the
  server with this device's token, and each device's notes are keyed under its own id
  (`agent-memory:<harness>:<device>:<project>/<file>`, `local` for the server's own token), so two machines never
  tombstone each other's.
- **A repository renamed, moved or cloned again (ruling 22 D2a, 2026-10-29).** Claude Code names a project's notes folder
  after the checkout's path, so a new path starts a new folder; notes the person brings along (moving or copying the
  folder) arrive under a new key. Each draft carries `content_sha` = sha256(file name + note bytes)[:16]: a note whose
  old key left a complete snapshot and whose bytes reappear under a new one is repointed by the stager's rename by
  content — same episode, same id, not re-queued, `previous_source_ids` kept; a note whose bytes a live note already
  holds (a copy, or a partial read) adds no episode (the post's answer counts `moved` and `copies`). Measured on a
  scratch bank: a moved folder of two notes went 2 created + 2 tombstoned → 2 repointed; a copied one 2 duplicate
  episodes → 0. A note edited before its first sweep in the new folder is still a new episode (its bytes changed);
  the remote is not used here, because the hook cannot tie a notes folder to a checkout without reading git in a
  path it was not given. Episodes held before carry no `content_sha`: the first sweep stamps it (frontmatter only).
- **The episode.** One per note through `episode_staging`: an edit updates it in place with `processed: false`; a note
  missing from a complete post is tombstoned (`source_deleted_at`), never unlinked, and cleared if it returns; the body
  is scrubbed (writer `agent-memory`); a demo bank answers 409 (`refuse_capture_into_demo`). `source: agent-memory`,
  `origin` and `harness` the harness. The body is one `assistant:` turn (the description, then the note) and the
  episode declares **`evidence_kind: assistant`** — the ruling-32 relay precedent: stored, searchable and read by Sleep,
  never the person's own words (not promotion's own-words rung, not ruling 29's settling; a claim resting on it never
  closes one resting on theirs, `inbox_tend.may_close`). `timestamp` is the note's own `modified` (else the file's
  mtime), `received_at` is stamped by `create_episode` (ruling 39); an edit moves `timestamp` in place
  (`EpisodeDraft.redate`). `agent_memory: {project, file, type, description}` carries the head.
- **Which agent and session.** `origin_session_id` is the note's `originSessionId`; `origin_episode` is that session's
  captured episode (`capture_kind: transcript`) when the bank holds it — linked on a later sync, frontmatter only, once
  the session lands after the note. Never `session_id`: that key means the episode IS the session (G104).
- **How Sleep reads it.** `episode_time.UNTIMED_SOURCES` includes `agent-memory`: a note's date is when the summary was
  last edited, not when anything in it came up — the same rule as a chat export's memory entry — so it is no mention for
  decay and never a page's activity; its facts are kept, and the session that wrote it is captured on its own. Stage 1
  prepends the memory-summary note (`entity_extractor.MEMORY_SOURCES`): older, lower trust, prefer a conversation's
  newer statement. A note's value claims are dated by the note, so newer conversation evidence closes them, never the
  reverse. **Not a conversation of its own:** promotion's "2+ conversations" (Stage 2, every rung that counts, the
  pending store's `heard_in` included) and a skill's (`skill_grounding`) count `promotion.conversation_keys` — a
  captured session is `session:<id>`, a note is its `origin_session_id`'s session (else its `origin_episode`'s key), a
  note with neither counts as none — so a session and its notes, two notes of one session, or a note and its index
  never make two. `heard_in` keeps the raw episode ids: they are the page's source credits.
- **The note's `type` (2026-10-29).** Claude Code types each note `user`, `feedback`, `project` or `reference`;
  a `feedback` note (guidance on how to work) or an untyped one may hold a standing rule; `user` (who the person is),
  `project` and `reference` notes are read by Sleep as before and never ride the handshake.
- **The standing rules (G274 goal 2, 2026-12-11; `working_rules.run_tail`, Sleep's tail after the Look readings).**
  Counted on recorded conversations, a quarter of what the person told an assistant twice was a rule some note already
  held, most often written in another project's folder; the handshake took the two newest notes of any project, so a
  rule about one game reached every session and the rule they were about to repeat reached 2 of 16. Sleep now asks the
  person's engine two things, only about notes that changed: whether a note holds in any folder or only for that work
  (in doubt, only that work), and which of those answer the same question, the later day winning. Beside them it shows
  what the person said in their own words since (claims resting on their turns that name the same tool or model) and the
  rules they wrote or removed, which win. The answer is checked by code: a rule the answer lost stays as it was, one
  used twice counts once, and one is dropped only when the person's words were there to say so. Batches of 12 notes, at
  most 12 a night; a plan limit keeps what was read. Nothing changed, nothing is asked: on one real bank a note changed
  on 15 of the last 30 nights, and such a night costs about $0.04 at the API's price, the first one about $0.09. No page and no claim is written.
  A note is read to its end (2026-12-15, `working_rules.excerpt`): whole up to 2,400 characters, past that its first 800
  and its last 1,600. Agents add to a note at its end ("Update …", "Superseded …"), and the question says to read it as
  it stands after its last addition. The first live night (13 Dec, 10 calls on the person's small model, $0.02) read
  each note's first 700 characters: 90 of 100 notes were cut, 20 lost a dated addition, and 4 of the 26 rules said what
  an addition had replaced. The changed question reads every note once more (about 31k tokens in).
  Until Sleep has read a note it is shown only if it was written in the person's home folder, where it can belong to no
  project. The store and the person's own word: `storage.md`, "The standing rules".
- **The index.** `MEMORY.md` is mostly one link per note, each captured on its own; a line that links to a note file
  is dropped (its note says it, or the note was deleted and the pointer is stale), and an index with nothing else is no
  episode.
- **The switch.** `sources/agent_memory.json` per memory, on unless the person turned it off (`GET`/`PUT
  /capture/agent-memory/settings`; Settings → Privacy, "Your agents' notes"). Off, the route answers `{"status": "off"}`
  and stores nothing; episodes already captured stay.
- **Other harnesses.** Codex keeps a global (not per-project) `~/.codex/memories/` — a `MEMORY.md`, a
  `memory_summary.md`, `raw_memories.md` and `rollout_summaries/*.md`, itself a git repository. Not read yet: the
  `capture --harness codex` hook would need the same reader pointed there, with its own head format.

#### Capture from every agent (capture-everywhere, 2026-10-14)

Owner, 2026-10-14: "The idea is for this to be an all-rounded capture and use of all providers." Every agent is
captured by its own documented hook, never by a model choosing to call a tool (G105), keeping only the person's
turns and the agent's final reply. Where a hook carries the words themselves, the hook posts those strings and
the backend opens nothing; where it carries only a transcript path, the backend reads the transcript under the
harness root (above). Docs checked 2026-10-14; "unverified" means built from the documented payload with synthetic
fixtures, not yet run against the installed app.

| Agent | Documented hook or export | What it carries | What Cicada captures |
|---|---|---|---|
| Claude Code | `Stop` (+ `PreCompact`/`SessionEnd` flush) | `session_id`, `transcript_path` (JSONL) | Every session (G105), verified |
| Codex | `Stop` in `~/.codex/hooks.json` | `session_id`, `transcript_path` (JSONL) | Every session (G105); payload R9-unverified |
| Cursor | `beforeSubmitPrompt`, `afterAgentResponse` in `~/.cursor/hooks.json` | `prompt`; `text` (final reply); `conversation_id`, `generation_id`, `model`; `transcript_path` nullable, format undocumented | Every local chat, per turn (`turn_capture`); unverified |
| Gemini CLI | `AfterAgent` in `~/.gemini/settings.json` | `prompt`, `prompt_response`, `stop_hook_active`, `session_id`; `transcript_path` format undocumented | Every session, per exchange (`turn_capture`); unverified |
| Antigravity (G248) | `Stop` in the Cicada plugin's `hooks.json` (`~/.gemini/config/plugins/cicada`, installed by `agy plugin install`) | camelCase: `conversationId`, `transcriptPath` (JSONL, one step a line), `hookEventName`, `cwd`, `lastUserInput`; no reply field | Every conversation (G105's path: the backend reads the log under `~/.gemini`), verified on agy 1.5.18 |
| T3 Code (G228) | none of its own: the harness it drives fires Cicada's hooks (Claude Code through the Agent SDK with the person's user settings; Codex's `app-server` with `~/.codex/hooks.json` in its "existing login" setup; Cursor's SDK with user settings) | the driving harness's payload; the host is read by the hook from its own launch chain (exec paths only) | Every thread, as its harness's one episode labelled `host: t3code` (below); Claude Code verified only as far as T3 Code's recorded SDK fixtures (SessionStart hooks fire), the rest unverified |
| Claude app (desktop) | none; MCP only | — | Connected (ruling 96, below): every turn read from its window, the person's bubble their own words. Else every turn its model relays through `cicada_capture_turns` on its local connection (ruling 57, below), stored as relayed; an export upgrades either |
| Claude on the web and phone, ChatGPT, Grok | none; remote connector (G135) | — | Every turn its model relays through `cicada_capture_turns` (ruling 32, below), stored as relayed; an export upgrades it |
| Windsurf (Cascade) | `pre_user_prompt`, `post_cascade_response` in `~/.codeium/windsurf/hooks.json` | `user_prompt`; `response`; `trajectory_id`, `execution_id` | Not yet: the same shape as Cursor, so it is a registry and an adapter on `/capture/turn` (G197) |
| GitHub Copilot CLI | `userPromptSubmitted`, `agentStop` in `~/.copilot/hooks/` | `prompt`; the reply only inside `transcriptPath`, format undocumented | Not yet: the reply needs a transcript reader (G197) |
| OpenCode | JS/TS plugins only (`~/.config/opencode/plugins/`) | events (`message.updated`, `session.idle`) with undocumented payloads | Not yet: needs a plugin, not a command hook (G197) |
| Hermes, OpenClaw | no hooks documented | — | MCP saves only |

**Host apps: T3 Code (G228, 2026-10-29).** A *host* drives a harness Cicada already captures without being one.
T3 Code (an open-source GUI for coding agents; source read at commit 3748c5c2) runs Claude Code through the Agent SDK
with `settingSources` left at its default — user, project and local settings, the CLI's own — so Cicada's Stop,
flush and recall hooks and the Cicada plugin (its MCP server, skill and hooks; T3 Code's docs say enabled plugins
load) run inside every T3 Code Claude thread; a thread is one SDK session id, resumed under the same id, so it is one
episode (G104). Codex runs as `codex app-server`; with T3 Code's "use an existing Codex login" setup its
`CODEX_HOME` is `~/.codex`, so `hooks.json` applies; its managed ChatGPT sign-in gives Codex a T3-owned home, which
Cicada's hooks never reach (not captured; Needs the owner on G228). Cursor runs through Cursor's SDK with user
settings loaded (unverified that `~/.cursor/hooks.json` fires there). T3 Code's own model calls (thread titles,
commit messages) pass `disableAllHooks` / `codex exec --ephemeral`, so they are never captured. **Nothing is read
from T3 Code's database** (`~/.t3/userdata`): the harness's hook is the one door, and the backend opens only the
transcript it already validates. **The label:** T3 Code sets no variable of its own on the agent's environment,
so the hook observes **its own launch chain: parent pid and exec path only, bounded, in-process, never another
process's arguments or environment** (`api/hooks/host_identity.py`: at most 10 ancestors; `proc_pidinfo` and
`proc_pidpath` on macOS, `/proc/<pid>/stat` and the `exe` link on Linux; no `KERN_PROCARGS2`, `cmdline` or
`environ`, no subprocess; never logged). It matches the desktop app's bundle path (`…/T3 Code*.app/…`) and an exec
named `t3` (the CLI, `t3 service`, the Linux app). **Not detected, by decision (PR #543 review):** `npx t3`, an
npm-global install or a checkout, whose exec is `node` — those threads are still captured under their harness, only
the label is missing. The hook posts `host: t3code` beside the harness (`/capture/transcript`, `/capture/session`,
`/capture/turn`; additive, an unknown value dropped, never a refusal). The episode keeps `harness`, `origin`, the
transcript rail and `external:<harness>` claims — the agent really is Claude Code — and gains `host: t3code` outside
the hash, kept once written; there is **no source row** for T3 Code (ROR-114: a session files under the harness it drives, `source_overview.source_key`; `t3code` is not a harness label), and a capture that kept
something stamps the last-seen registry (`agent_seen`, via `hook`), which is how the Agents page sees T3 Code.
**What T3 Code writes into a turn is not kept as the person's words — only under its host, only on its full shape**
(`transcript_extract.host_envelope(text, host)`, through `_Builder._add` on every path). It runs only when the
capture's host is `t3code`: the hook named it, or the session's episode already carries it
(`transcript_capture.envelope_host`, read from the frontmatter's top lines; a client applies only the host its own
hook named). A provider switch or a fork the provider cannot resume starts a new harness session whose first message
replays the thread; it is cut to the request only when the whole fixed shape is there — the "Context handoff (…)"
header naming `t3_thread_read`, T3 Code's fixed "Selected N intact items; omitted M items. …" sentence, at least one
full "[Historical <role>; <kind>; thread=…; run=…; item=…; provider-thread=…; status=…]" block, and a "\n\nUser
message:\n" line, the cut at the FIRST such line after the last block (a request that itself holds the line keeps
its head). A provider given history natively gets the header-and-sentence message alone and each full block as its
own message (dropped, counted `host_handoff`/`host_replay`); an ACP prompt's `<t3_code_instructions>…<user_request>`
wrapper keeps the request. Anything unsure — no host, a missing sentence, block or split line — keeps the whole text:
losing the person's words is worse than keeping a replay. A provider switch inside one T3 Code thread is two harness
sessions and two episodes (linking them would need T3 Code's thread id, which only its database holds). Hook cost (this Mac, after the review fix):
one whole Stop firing p95 56.4–57.3 → 57.1–57.7 ms (60 runs each, origin/dev and this branch alternated twice, a
refused loopback post); `detect()` alone p95 0.015 ms warm (1,000 calls), 1.2 ms cold with its import (60 runs).

**Hookless apps, through the remote connector (ruling 32, owner 2026-10-19; amends G105 for apps with no hook).**
Owner: "Exports should only be a starter seed for users; the usual should always be real-time captures." claude.ai,
ChatGPT and their phone apps run no hook, so the one capture path they have depends on a model calling a tool — the
exception G105 names, taken knowingly and disclosed. The remote handshake's contract (and the tool's own description)
asks the app's model to call `cicada_capture_turns(message, previous_reply, conversation)` on every turn, before it
answers: the person's message word for word and its own previous reply word for word. The body
(`api/services/relay_capture.py`) is the per-turn writer below (`turn_capture.capture_turns(relay=…)`): the same
cleaning, scrub and caps, one episode per conversation keyed by the handle the handshake minted (a call without one
falls into the connector's day bucket), a re-sent turn `unchanged`. It is `record` scope, and behaves like a hook rather than a remote write: no commit of its own and no Sleep gate
(an episode written while Sleep runs is read by the next one), the demo guard and the remote write lock still apply.
**Relayed, not heard** (the coordinator's conservative default until the owner rules otherwise): the episode carries
`relay: {app, connector, channel: remote, first}` and `evidence_kind: assistant`, so its words are stored, searchable
and read by Sleep but never counted as the person's own — not for promotion's own-words rung and not for ruling 29's
settling — because a model may paraphrase. **An export upgrades it:** importing the app's export stages each
conversation through `episode_staging`; a Claude or ChatGPT conversation whose `source_id` is new and whose first
person message, cleaned the same way, matches exactly one not-yet-upgraded relayed episode of that app within two days
(`relay.first`, `turn_capture.relay_match_key`: letters and digits, case-folded, the first 400, at least 24) rewrites
that episode in place — same file and id, re-queued, `evidence_kind` and `hook_turns` dropped, `relay.upgraded_at` and
`upgraded_by` stamped — instead of adding a second copy. Two candidates, a short first message, another app or a date
too far apart upgrade nothing (a second episode, as before). A later relay into an upgraded conversation stays in that
one episode, marked as relayed (ruling 58, below).
**A date the person must act by is a value on them (2026-12-11).** A permit's filing window or a lease's deadline used to
land on the office or firm named beside it, often a name with no page, so nothing showed it. Stage 1 now writes one value
per date (opens, deadline, ends) on the person's own page, whoever read it out; a project's dates stay on the project.
**Who speaks in a relay (2026-12-11).** The whole episode is declared `assistant`, so Stage 1 is told which lines are the
person's and which the app's (`relay_note`: advice, plans and options are the app's own), and a claim resting only on
the app's lines is `external:<harness>` (`relay_observer`, by the line's own marker). Ruling 32 stands: the person's
relayed lines are still never counted as their own words.
**A chat Cicada joins midway (2026-12-11).** A model first calls when Cicada comes up, so such a chat used to start at
its middle, and its export, matched on the first message alone, became a second copy. The first call now carries
`earlier` (`[{speaker, text}]`, what was said before its two turns, kept only when that call starts the episode), and an
export matches a relay on **any** of its person turns said within two days of the relay's start (`relay_for`, as
`window_for` does), so a model that sends no `earlier` is still upgraded in place. **What a relay never holds: the last
reply.** It travels with the next message, and a chat has no end event; the window reader (ruling 96) and the export do.

**The Claude app's window, read by the Mac app (ruling 96, owner 2026-12-03: "i would favor the window reader if
possible, and first i would support the website reader, if the desktop apps are not possible. exports should be a one
time thing if the person chooses to do this."; widens G221; G255).** In the app's unified Chat and Cowork experience a
plain chat runs as a cloud session, so no plugin hook fires on the Mac (spike, 2026-12-03), and the relay below depends
on a model choosing to call a tool (G105). Once the person connects the *Claude app* source, the Mac app reads the
conversation from the window by Accessibility (`app.md`, "Chat text from the window") and posts each turn to
`/capture/turn` as harness `claude-desktop` (the relay's own, ruling 57): one episode per conversation (keyed by the session id the window names), cleaned
like a transcript, keyed turn ids so nothing repeats and a regenerated reply replaces its predecessor. **Whose words:**
the person's bubble is their own (`capture: window`, read verbatim); a reply is the assistant's. **What it does not
see:** turns never rendered while the window was visible (a long thread is windowed; a minimised or hidden window is
frozen), turns said before a conversation was first seen (they are history, not live; the export's), attachments
beyond their names. While the window reader is on, the local relay below is not offered to the Claude app, so one
conversation is never kept twice. An export the person imports later upgrades the episode in place (ruling 58).
**The backend's half (`window_capture`).** The switch is one file, `$CICADA_HOME/chat_window_switch.json`, written only by
`PUT /sources/chat-window` (`{app, on}`, this Mac only; a device token is refused) and read by every process: while it
is off `turn_capture` refuses this Mac's `claude-desktop` turns (`window_off`); while it is on
`relay_capture.local_relay_allowed` answers no to the local server. A window episode records `capture: window` and
`window: {app, first}` (the match key of the first person turn it holds). `episode_staging.window_for` matches a Claude
export conversation to it when one of the export's person turns has that key, never one that began after the window
episode; `upgrade_window` writes the export's body and keeps the window's turns the export lacks after it
(`window.tail_at`), and later window turns append there as `user:`/`assistant:` (`turn_capture._after_import` with
`key="window"`). The ruling-58 helpers (`has_relayed_tail`, `append_relayed`, `merge_relayed_tail`) take the record's
key. Tests: `api/tests/test_window_capture.py`.
**claude.ai and chatgpt.com in Chrome (G255, 2026-12-06).** The same reader on Chrome's front window (`app.md`, "Chat
text from the window": front window only, never a private one, the measurements). Each site has its own switch
(`claude-web`, `chatgpt-web` in `window_capture.APPS`) and its turns go under the harness its remote connector already
stamps (`claude-web`, `chatgpt`), so one app keeps one name; the episode records `window: {app}` as above. A Claude
export upgrades a Claude app or claude.ai window episode, a ChatGPT export a chatgpt.com one (`WINDOW_UPGRADES`). Not
read: the ChatGPT app (its window exposes no page). **gemini.google.com (2026-12-09)** has its own switch
(`gemini-web`) and harness (`gemini-web`, the Gemini connector's, so a Gemini relay ties to the window's episode,
`window_join.RELAY_WINDOWS`). Its page leaves turns off screen out of its tree, so a read is only what is on screen and
is never passed off as the whole chat: the Mac app sends a turn there only when the chat was started in the window, or
it follows a turn already sent, or the reader watched its answer change (`app.md`); each post adds turns under the one
episode id and never replaces what is there. Gemini's export (My Activity, one prompt per record) never upgrades a
window episode.

**One chat heard and relayed is one episode (G255, 2026-12-06, `window_join`).** A chat the window reads (the Claude app,
claude.ai, chatgpt.com, gemini.google.com) can also be relayed by the app's model, through the remote connector or the local connection
(rulings 32, 57). The relay is not withheld, because the same connector is the only door on the person's phone. The two
doors share no conversation id (the window names the conversation it shows, the relay a handle its handshake minted), so
they are tied on the person's words: a message long enough to tell two chats apart (the match key's 24 characters) in the
other door's episode within two days, a shorter one only as its last person turn in the last ten minutes, and only when
exactly one episode fits; once tied, by the handle (`window.relays`). **The window wins**, because its words are the
person's own with no model between. A relayed turn the window holds writes nothing (the model is told "Captured." and keeps
calling, so the phone is still heard). A relayed turn it does not hold (said on the phone, or relayed a moment before the
window read it) is kept in the window's episode, the person's line as `relayed [App]:` (never their own words), the reply
as `assistant:` (`hook_turns` take that marker as a speaker). A window turn whose relayed copy is already there takes that
line's place, verbatim. A relay episode started before the window saw the chat, and that nothing has read yet, is folded
in: its turns the window lacks keep their order before the window's, and the relay episode is **marked, never replaced
or deleted** (same file, id, words and hash; `relay.kept_in`, `processed_by: kept_in_window`), so nothing reads it a
second time; Chats, conversation search, both indexes and the export matcher skip it. The person's Delete of the window
episode takes its kept copies too, counted unread (ruling 97: they were never read). One already read by Sleep stays as
it is (what it taught stands); only its later turns go to the window's episode. An export then upgrades the window's episode as above, and the relayed lines it holds
become the person's own.

**The Claude desktop app, on its local connection (ruling 57, owner 2026-11-04; amends ruling 32 and G105 for hookless apps
only).** The app has no hook and keeps no chat history on disk for a claude.ai account (measured by counts on 2026-11-04,
never content: no cached `chat_conversations` response among 64,273 HTTP cache entries; a 536 KB key-value store of drafts;
Cowork's settings), so its stdio server now does what the remote connector does.

- **Telling a client apart** (`relay_capture.local_relay_allowed`, one predicate behind `tools/list`, `tools/call`, the
  primer and the tool door). `initialize`'s `clientInfo` gives a self-reported `name` and `version`, nothing else. The tool
  is offered only when the name is exactly the desktop app's (`claude-ai`, `claude-desktop`, `handshake.CLIENT_VARIANTS`),
  no session is named (`SESSION.harness` is G48's `unknown`; no `CLAUDE_CODE_SESSION_ID`, `CICADA_SESSION_ID` or
  `CICADA_SESSION_HARNESS`) and `CICADA_CAPTURE` is not `off`. Before `initialize`, or for an unknown or unnamed client, it
  is not offered: such a client hears the same "Unknown tool" it always did and writes nothing. Claude Code calling itself
  `claude-ai` still carries the session id it injects, so it is refused; a client that lies the other way is simply not
  relayed. What cannot be told apart: a harness with a hook that both names itself `claude-ai` and injects no session
  would write a second, relayed episode, which still never counts as the person's own words.
- **One episode per conversation.** One stdio process serves all the app's chats, so a chat's handle comes from the tool:
  `conversation` is required, `"new"` on the first call, whose reply gives `lc_<day>_<hex>`, passed on every later turn (a
  chat outlives the process). The stdio process mints it where the call arrives (`relay_capture.begin`), before the call
  goes anywhere, so a queued call has one and a late answer written again is the same conversation. The home stays the
  writer. Any other string is refused, nothing written; there is no day bucket here.
- **Stored as relayed.** `harness: claude-desktop`, `evidence_kind: assistant`, `relay: {app: claude, channel: local, first}`
  (plus `device` from a client machine); never the person's own words; the same writer, scrub, caps and demo refusal as the
  remote relay. `app: claude` is why a claude.ai export upgrades it in place.
- **Both doors in one app.** A connector added on claude.ai also shows in the desktop app beside the local connection, and
  both ask. A conversation's first call on a door writes nothing and is told to stop (`elsewhere`,
  `turn_capture._kept_elsewhere`, under the episode lock) when one of the other door's person turns, written within 10
  minutes of when this turn was said, is this message whole, by the episode's own offsets: a reply offering a prompt to paste, or a turn quoting it
  inside a longer one, is another conversation. A message under the match key's 24 characters cannot be matched, so it may
  be kept twice, and a model that calls the second door first on a later turn starts a partial copy there. **Disclosed
  trade-off:** a person's message repeated exactly, as the first message of a new chat on the app's other connection, within
  10 minutes of saying it there, is read as the same conversation, and the new chat is not kept. Nothing tells them apart
  without a second tool call on every turn. A malformed episode among those scanned says nothing and never stops a turn.
- **Where it runs.** The backend that holds the bank, through `/tools/call`. On the home: this computer's, so its index
  worker follows; with that backend down the stdio process writes the file, queues no index job, and Sleep's own sync
  covers it. On a replica: its outbox, which answers "Queued for the home" with the handle, and with its own backend down the turn is
  refused, never written into the copy. On a client machine: the server's, refused when it cannot be reached. Every call
  carries when it was said and this machine's offset (rulings 34, 39), so a chat that waited days lands with its own day in
  its id and `timestamp`, and `received_at` the landing.
- **What the person sees, and the switches.** The tool's description says what it does in the app's own tool list, and the
  app asks before a tool's first use unless they allowed it always. The first reply of each conversation asks the model to
  say so once, in a few words; connecting the app says it in one line (`agent_wiring`); the remote connector's Record scope
  says it too. **No new setting.** To turn it off: in the app, set that tool to never run; or disconnect the app where it
  was connected; or `CICADA_CAPTURE=off` in the server's `env`, the switch every hook answers to, which also drops the
  primer's line. On the remote connector: untick Record or revoke it. `capture_assistant_replies` still keeps the replies out.
- **Why not the browser.** Anthropic's Consumer Terms §3 bar access "through automated or non-human means" except by API
  key or where explicitly permitted, so an agent paging claude.ai's list is what the ToS rail stops, unlike G166's reads.

**Reaching claude.ai on the web and phone** needs a public address for the remote connector: one click since ruling 59
(`network.md`). A connector added on claude.ai also appears in the desktop and phone apps. The local connection covers the
desktop app alone; the relay there needs no address.

**Exports are one-time (ruling 58, owner 2026-11-04).** A new memory's start, or what an AI provider holds; `app.md`, "An
export is one-time". The official export (web or desktop, never the phone apps) comes by email with a link that expires in 24
hours and has no schedule or API; its staging is per conversation and idempotent, and upgrades a relayed episode in place.

**Choosing what an export brings in (ruling 58b, ROR-126).** `POST /intake/sniff` gives every listed chat a `key`
(`import_choices.key_for`: the source's name and its conversation id — a hash of title and date only when the parser gave no
id, never the title), what an import would do to it (`new`, `grown`, `unchanged`) and `deselected` when the person left it out
of an earlier import into this bank; the delta never counts those. `POST /intake/import` takes `since` (`YYYY-MM-DD`; an
undated chat is kept) and `exclude` (a JSON list of keys) as form fields and applies them to the parsed episodes before
`plan` and the stager, so nothing is written for a chat left out. `exclude` is remembered in the bank
(`<bank>/import_deselected.json`, keys and a day, atomic, one writer): each upload replaces the decisions for the chats its file
holds and keeps every other file's, so ticking a chat again forgets it; with no `exclude` (the CLI shim, a relay door) the
remembered ones still stay out. The start date is not remembered.

**A chat that goes on after its import (ruling 58, owner 2026-11-04).** The later turns stay in the same episode: one
conversation for every count, found by the same `lc_`/`rc_` handle. `episode_staging.append_relayed` adds them after the imported
part, whose offsets never move (`relay.tail_at` is where they start, `relay.imported_hash` what the export wrote). The imported
part stays `user:`/`assistant:`, the person's own; each later person turn is `relayed [Claude]: …`, which `evidence._marker` reads as
`assistant`, the model's words, so a span, a promotion exchange and the Reader each resolve to the right kind with no episode-wide
`evidence_kind`, which could not say both. Any line of a relayed turn that would open a turn is quoted (`> user: …`), so a model's
words can never read as the person's own. Stamped in `turns`; a revision of itself (`revised`), so Sleep reads only what grew;
Stage 1 is told what the marker means (`relayed_note`). A re-send is `unchanged`: a reply the episode holds, and a message that is
its last person turn with no new reply, even one the export brought. Over the session cap on what grew, a turn is refused in words.

# The rails

Moved here word for word from CLAUDE.md on 2026-12-04 (text audit: an ablation showed this text did not change agents' work on the tasks tested, so it left the context every session loads; nothing in it changed). Code that cites "CLAUDE.md, <section>" means the section of the same name here.

**This file holds the binding rails.** Read the section for the area you touch before changing it; `api/tests/crucial.txt` lists the tests that guard them. A rail changes only with a ruling ([`docs/goals/TODO.md`](../goals/TODO.md)), in one or two lines that point at the area doc.

## Branches

- `main`: production/stable branch
- `dev`: active development branch — all work goes here first

PRs open against `dev`. **A release is a PR from `dev` to `main`, and merging it is the release** (TODO ruling 19,
2026-10-06): CI builds it, waits for the owner's approval (the GitHub environment `release`; an agent approves it only
when the owner explicitly told it to release, and then only that one deployment), then
tags `VERSION` at the merge and publishes the GitHub Release. Nothing but a release reaches `main`.

## Backlog and handoff (`docs/goals/`)

**Read these before proposing work.** A proposal that duplicates a `G` row or re-opens a settled
ruling is wasted effort. Detail belongs in the backlog; state belongs in TODO.md. After finishing
work, update both.

- **[`memory-evolution.md`](../goals/memory-evolution.md) — the backlog.** One row per idea,
  `G<n>`, numbered in the order raised and never renumbered, so a `G` id is a permanent address:
  cite `G74a` in commits and PR bodies the way you would cite a ticket. A row carries the
  *reasoning* — the problem, the evidence (file:line, a measured number, a reproduction), and the
  design constraint any fix must respect. Triaged **APPLY** / **RESEARCH** / **DECIDE**; 💸 marks
  paid LLM spend. When you learn something that changes a row's argument, edit the row — never open
  a second one.
- **[`TODO.md`](../goals/TODO.md) — execution view + handoff.** Same work ordered by what to do
  next. Its header is written for an agent picking the project up cold: current state, open PRs,
  the verified live environment, and a "Pick up here" line. Above all it carries the **rulings** —
  decisions that cost real measurement, each with the evidence that settled it. **A ruling is
  binding.** Revisit one only on the trigger its row names, and only after reading why it was made:
  several were reached by disproving the obvious answer, so re-deriving them from first principles
  reliably gets them wrong.
- **[`working-method.md`](../goals/working-method.md) — how the work is run.** The bar a change
  clears (plan → critic → per-task implement+review → two-lens final review → verify yourself → PR
  to `dev`), the test baselines that are *not* failures, the rails that override convenience, and
  the paused queue with the reasoning for its order.
- **[`feature-status.md`](../goals/feature-status.md) — one line per feature, its status and PR; every PR updates its line, with its own number once `gh pr create` has returned it (a lint refuses `PR open`, `pending` and `(this PR)`).**

## The rails (binding — each is stated in full in its area doc)

### Capture (Awake)

- **No LLM at capture time** — capture is file I/O into `episodes/`; the pipeline is source-agnostic. **Amended (ruling
  36 D2, 2026-10-22):** a separate quick read after a conversation ends may write provisional claims Sleep confirms or
  drops — never on the capture path, on by default only if measured better, no setting (G207).
- **The app reads `~/Library`, the backend parses bytes.** The launchd backend has no Full Disk Access and never opens
  those paths, never stats a path a request names, never runs git in a declared repo; the app reads (browsers, Notes via
  its own `osascript`, Calendar, Contacts, Chrome tab groups, watched folders; Wispr Flow's reader is off for now, `app.md`) and posts bytes. A browser is
  read only after the person turned it on. An unreadable file shows the exact fix in the app. Chrome's history is read
  from a copy, YouTube video pages only; watch history is one episode per day, never a save (G71, `capture-and-sleep.md`),
  indexed and never read by a model (ruling 30), as are records the person did not save and, as coded, feed items. **Ruling 80 (owner
  2026-11-24, "if i save it already has a reason"; withdraws 62's index-only rule and 30's saved-list half):** every save
  (bookmark, tab group, link, like, upvote, repost, list post) is read by Sleep after conversations,
  its words the author's, never theirs, and no page or mention from saves alone (`capture-and-sleep.md`). **Built (G246):** a single save waits
  for tonight; bulk, late and already-kept saves wait in a pile, 100 released a day (amends 13, 16).
- **Books (G39, G233):** a scanned ISBN (`/capture/isbn`) resolves at the home behind the connector
  gate, cached outside every bank; Apple Books is read by the app once turned on; Goodreads through the person's own agent
  and browser first, its export second (ruling 72); one `media` page per work across doors (identical title and authors join, a doubt asks; ruling 67; a door's rename follows, the person's stands; 69), status as dated claims, imports quiet (`capture-and-sleep.md`, "Books").
  **Ruling 64:** each highlight and note is a claim word for word with no model (`book_marks`, gated like the person's own
  words); Sleep reads a marked book in one bounded chunk for what its marks share; an unmarked entry is never read.
  **Ruling 61:** the person's own located words in a conversation change a status too, judged by Stage 1 in context, never
  by keywords: one clear title or held on the episode, dated as said, undoable, through the same writers (`book_said`).
  **Ruling 71 (amends 61/62/64):** a book the person added with no ISBN is found by exact title + author on one work (marked, undoable); its description is `external`, boxed, and Sleep may read it once — never the text, a question, or a co-mention link.
- **Two ways in for what the person consumes (ruling 47, owner 2026-10-28):** by default their own browser and Mac,
  through the browser and macOS harnesses (G166, G206, G218 rails unchanged); an official API only for a specific source
  where it gives what the harness cannot (history, metadata, reliability) — the person connects each one (off by default,
  said in words, one-click revoke), read-only, the normal capture path, no private name sent. 47a: Telegram (`network.md`);
  ruling 49: never from the Mac's own store, connected by a QR the phone scans.
- **Capture never depends on a model calling a tool where a hook exists (G105; ruling 57 for the apps with none).** Claude Code, Codex and Antigravity sessions are captured by the
  harness's own Stop hook; the backend reads a transcript only when it resolves under the harness root and
  names its session id. Only the person's turns and the agent's final reply are kept, plus each agent
  turn's model and effort, hashed marks of who typed (ruling 92), capped after scrubbing at 16k a turn (G110 A2, ruling 100).
  Cursor and Gemini CLI hooks post the turn's own words to `/capture/turn` (no transcript read). **One episode per session** (G104). Cicada's own `claude -p` / `codex exec` spawns run with
  `CICADA_CAPTURE=off` and `CICADA_RECALL=off` (separate switches, `mcp.md`). Stop is the trigger; PreCompact and SessionEnd run the same hook as an idempotent
  flush (G110 gate A). A session is kept whole up to 1M characters, Sleep its compaction; over that cap the head and the latest turns are kept (gate B2, ruling 100). Recall is the same move (G149): the
  SessionStart/UserPromptSubmit hooks inject Cicada's note; a note the harness records as a separate non-person record
  is never captured, and one that arrives inside the person's own text is kept, counted and disclosed (G110 gate C).
  **Apps with no hook** relay each turn through `cicada_capture_turns`, by default (rulings 32, 57): claude.ai, ChatGPT
  and their phone apps on the remote connector, the Claude desktop app on its local connection — offered by exact client
  name to no session a harness named, so a hook-captured harness never is. One episode per conversation, stored as
  relayed (`evidence_kind: assistant`), never the person's own words until that app's export upgrades it in place. **Exports are one-time (ruling 58):** a new memory's start or an import from an AI provider;
  nothing reminds a person to repeat one or watches for one. **58b:** a one-off wait the person starts, their agent requesting it in their own browser (`cicada_export_requests`), never a repeat or a mail watch. Turns after an import stay in that episode, each marked as relayed.
- **An agent's edit of a watched source file is recorded by a hook, never by the agent (G244, ruling 76, owner 2026-11-23):**
  Claude Code's `PostToolUse` posts the file's hash, never a word; the backend never opens the path; the line stays its speaker's, marked `correctedBy`.
- **Transcripts under `~/.claude/` are never read anywhere else** — the MCP seam and resume only `isfile()` them.
  A client of a server elsewhere reads its session there with Cicada's own extractor and posts the capped turns (ruling 28).
  **Agent memory notes (ruling 43):** Claude Code's `projects/*/memory/*.md` are read by its own hook, never the backend
  — the backend's one `~/.claude` read stays the transcript —
  posted as bytes, one agent-worded episode per note, one switch, on by default.
- **One id rule** (`episode_ids`): max-suffix+1 per date — the conversation's local day, never renamed (ruling 34) —
  aware UTC timestamps; `processed_by` says who flipped it. **Both dates (ruling 39):** `timestamp` is the item's own
  date, `received_at` when Cicada received it — stamped once by `create_episode`, never backfilled; a feed item is
  dated when published and is no time signal (`episode_time`, `capture-and-sleep.md`).
  A new episode never replaces a file (`create_episode`); dedup, edits and Sleep's revision-checked retirement share
  `episode_lock`, and every page write is atomic (audit K01/A01/A02).
- **Every writer scrubs, every source-keyed writer stages through one module** (`episode_scrub`, `episode_staging`:
  hash over the scrubbed body, edits in place with `processed: false` and a `revised` record Sleep reads as a revision
  (2026-11-03), deletions tombstoned, never unlinked).
- **The person's Delete (rulings 97, 98):** one confirm; unread is never read; read keeps what it taught, or
  drops what it alone taught; 30 days on it leaves history and all copies (`episode_forget`, `hard_delete`); every bank file and home store
  has a row saying what a deletion does with it (`forget_reach`, a lint); a deleted bank in
  `.trash/` goes on the same 30 days and Delete All (`bank_trash`).
- **Meetings are conversations (G95):** a recorder's transcript (Hex's Markdown folder, any
  folder of transcripts) is an episode Sleep consolidates — one per meeting, its own date, through the folder stager;
  unlike a `media_files` recording. Only a line the recorder labels `You`/`Me` is the person's (52a); every other is
  its speaker's (`speaker:<label>`), the summary the recorder's model's.
- **An added recording, video, memo or photo is a quiet `media` page** (`media_pages`, ruling 68); its words stay outside every bank (`storage.md`).
- **Capture never writes into a demo bank** (`demo_guard`, by `_bank.yaml`, never by name): every capture/sources
  POST/PUT answers 409; the Stop hook redirects to the real bank left most recently.
- **The Contacts page's faces (G154, owner 2026-11-04):** every card's names and thumbnail, outside every bank, per
  device, for the app's grid alone; no match reads them, no agent door reaches them, every forget wipes them (`contacts_book`).
- **A ticked chat's attachments show at view time (G179, 2026-11-04):** the app opens the file the chat app holds on
  this Mac (Telegram's through the person's own session); the bank keeps names only; thumbnails outside every bank,
  gone on untick (`app.md`).
- **Locked notes are never read (G234, owner 2026-11-04):** the app asks Notes only for unlocked notes, inside Notes, so a
  locked note's body is never requested; the app reads a locked note's title, inside the app only, and only its hash
  leaves, compared and never stored, to find what was kept under the id it had before the lock; the backend drops a
  flagged body and keeps only a count; what it kept leaves `episodes/` for one file no engine or agent door reads (only the person's review and Remove, no model), destruction the person's call; what Sleep
  already derived from it stays until they decide; a pin (ROR-15) is `Z_PK` of unlocked rows alone, never `ZICNOTEDATA` (`capture-and-sleep.md`).
- **Messages are read only for conversations the person ticked (G179) or follows (G251)**: the app reads them, the backend refuses any
  other; a `user:` turn an agent typed is marked at capture or before Sleep reads it, by a sender's record or by the way a script types, never by its wording alone, and is never the person's (`who_typed`; doubt leaves it theirs), and an older claim's label is judged by today's record (`evidence.whose_now`); a texted agent's words are its `assistant:` turns and its claims `external:<name>`, never the person's own —
  as are a harness session's or a chat export's assistant's (`external:<harness|app>`, 2026-10-27; relayed apps keep
  their own rail); **a project shows only the calendars the person ticked, read only (ruling 119):** never one guessed from
  a title, nothing written to a calendar; an explanation is never written as the person's act, and a claim carries its episode's session.
  **Ruling 50 (2026-10-29):** so is a note an agent saved (`cicada_save_episode` by any door, `cicada save` from
  an agent's shell) — `assistant` throughout, never a promotion exchange, its claims `external:<harness>`
  (`authorship`, `storage.md`).
  **G264 (2026-12-08):** nor is an agent's own label a page: a session's name (Claude Code's `-n` / `/rename`, kept at
  capture as `session_name`), a team worker's window name, an orchestrator's or main session's role. Stage 1 drops,
  with no model, an entity named for one, a label alias and what is said about one, in agent sessions only; a live page's
  own name (a project's or organisation's aliases too) and the owner's name are never labels (`agent_labels`, `capture-and-sleep.md`).

### Sleep

- **Five stages** (extract → resolve/dedup → conflicts/decay → patterns/skills → nudges + commit) plus an
  **engine-independent tail** on every exit path, in a clean-tree-guarded slot, each step committing only its own paths.
  **What was read is never lost (G286):** a batch's extraction is saved before Stage 5's first write and leaves that file only
  when every step landed; a failed step is written by the next run, with no model, and said on the Sleep page. An error that
  would lose memory is never only a log line (`facts_owed`, `capture-and-sleep.md`).
  **A stop to let an update in is not an exit (ruling 127, G294; amends this rail):** the run is not over, so its tail runs once, at its real end.
  **An update goes in between two steps (ruling 127, G294; amends ruling 66):** an updater asks (`sleep_update.ask`, the server's own
  token, on this computer), the run stops at its next commit and goes on by itself on the version then running: the same run, engine, options and
  spending line. At most 3 times a run, an hour apart, once per version; it waits 15 minutes at most for the update and goes on by itself for 12 hours. A Pause, a plan limit or an error keeps its own reason and never goes on through this.
- **Consolidate reads everything** (rulings 13, 16; 80's older-saves allowance awaits the owner): every run — the person's and a
  scheduled one — is a drain over the ids frozen at its start, in committed batches (ruling 62), so a stop loses at most the batch in progress. Decay and the
  page reads run once per drain. A plan limit is a pause, not a failure (only saves left: finished). **Ruling 4: a scheduled run uses a Claude or ChatGPT plan only
  through the person's "Scheduled runs may use my plan" switch, on unless they turned it off** (4b 2026-10-16, 4c
  2026-10-19; `SUBSCRIPTION_MODES` the one guard); on a metered engine it spends up to the person's spending limit, then pauses in words (ROR-102, ruling 63 (g), `sleep_spend`; 15% is kept for the question steps); a model with no known price stops the run.
  **Plan-first engines (ruling 31):** the default is Auto — Claude plan, ChatGPT plan — never
  a metered key nobody chose; a key (OpenRouter included) reads only when chosen.
  **Ruling 36 D1 (2026-10-22):** with nothing chosen, Auto uses a signed-in plan (Claude Code, then Codex) and
  says in words what runs; a key secured properly is an equal option; a local model runs only when chosen, never as Auto's rung.
  **Ruling 113 (2026-12-08):** a local model Cicada ships and runs by itself (a classifier, an embedder) runs on Apple-silicon
  frameworks only (Core ML, MLX, on-device Foundation Models), never on Ollama, a llama.cpp server or a runtime the person keeps
  running; Ollama stays an engine the person may choose.
  **The person's own Cursor, OpenCode, Grok or Antigravity (G49/G50, ruling 91)** are plans under ruling 4's switch (Grok user-started
  only), headless with no tools or MCP context, on their own sign-in; a key-billed path is refused or stops the run (`cli_engines`).
  **No text attaches a file (G277):** a child run of any agent CLI starts under `base.scrubbed_env`, and a tool with no switch for it gets
  its prompt through `cli_engines.full_prompt`, so an `@` mention in the text stays text; every `claude -p` child also runs with `--disable-slash-commands`
  and a text that starts with `/` gets a newline first, so a command named by outside text is not run (`capture-and-sleep.md`).
  **Ruling 46 (2026-10-28):** Auto is Claude plan → ChatGPT plan → Cursor → OpenCode (subscription model only), each
  read from cached status, an unknown or hung tool skipped in words, never a stall; Grok and Antigravity never on Auto (`capture-and-sleep.md`).
  **Ruling 63:** a key whose provider has an official SDK row (`direct_engines`) is served by that
  SDK, every other key by LiteLLM; a key's limit is a pause that never says the person's plan (`capture-and-sleep.md`, "A Claude key").
  **Ruling 85:** a role's own model routes only its stages, at the one door (`engine_roles`, `api.md`); **85a:** a save-only page is written light, redone on the main model if it fails a code check (`writer_tier`).
  **46a:** Auto and schedules run Cursor only on Cursor's own models; a third-party one there is labelled "billed separately at list price", never auto-picked. Continue-after-reset is opt-in (ruling 15). A scheduled time the Mac slept through runs once, after a short settle, as a scheduled
  run — never over a pause or a running cycle (`sleep_catch_up`, owner 2026-10-19, `features.md`).
- **The write window (G177):** `sleep_cycle.is_writing()` is the one predicate behind every "Sleep is running" refusal,
  read only through `write_admission` (G183): a writer holds it shared through its own commit,
  Sleep sets its flag then waits holders out — past the bound it pauses, never reads; never held across a model call or a fetch. Sleep's bank-wide work runs off the event loop; Stage 2's judge calls alone go back to it (G238).
- **Sleep tends the inbox (ruling 29):** once per run, after the last batch's commit, it settles questions the person's own words
  answer (spans in their own turns that say it, never a guess nor a passing mention) and the small stuff by rule, through the person's own resolvers
  as Sleep's commit (`inbox/<kind>/settled:`), each undoable; never a person's identity without their words, bar rulings 79 (c), 82 (`features.md`).
  **Ruling 73:** no question loses a value; its own counters are never asked. **Ruling 74 (2026-11-07):** two people pages
  join only on two independent kinds of evidence, the name (an alias included, 2026-11-08) counting once (`person_duplicates.joins`), else a question; **79 (c):** time is the second kind for a first name and a same-week arrival, report-only.
  **74a (2026-11-23):** a same-name pair Sleep holds in doubt it joins itself on a located link read twice, undoable; one that reads like two is not asked.
  **74b (2026-11-24):** a name held in full joins its short-name page on the person's own located words naming both as one, read twice; an undo keeps them apart.
  **74c (2026-11-24):** a plain misspelling is assumed, not asked: joined on one located same-fact line per side, read twice, else held quietly (`typo_join`); a question the record already answers is closed (`answered_questions`).
  **121 (2026-12-22, off by default; `api/scripts/two_names.py on|off`):** two names for one person or thing join on words that present them as one, or on one rare fact of each side
  plus names code sees as forms of one name that fit nobody else, read twice; never a person with a thing, a part with its whole;
  else the doubt is on record (`names:`), read again when something new is said, asked once with what was said of each (`two_names`). Undo holds after the night's own steps wrote on the page; anybody's later words in the same place refuse it (`join_undo`).
  **A person's name (2026-12-21):** words, or a page, that say a name is a company's, a product's or a place's never name a person (`name_or_thing`); the question stays open.
  **Ruling 82:** the main model re-reads open questions against the record (`question_revisit`): located, read twice, undoable.
  **Ruling 105 (2026-12-07):** silence settles what words cannot: a fading concept, tool, company or media page is archived
  without asking (a mention brings it back); any other page's fading check closes after 30 days unanswered, the page as it
  is, asked again only if it fades a further 0.1 or fades again after a mention; a "what is X?" about a name no page holds
  and no conversation has said for 30 days is dropped, the name still findable, asked again if it comes up. All undoable,
  engine-free; the judge never reads a fading check (`fading_close`, `capture-and-sleep.md`).
  **Amended (2026-12-21, `silence_close`):** after 30 days a question could have been answered and was not, a conflict keeps
  the value said last, marked unsure at every door (`Claim.unsure`); a "same as?" keeps the pages apart; a page edit
  suggestion is dropped. The person's own words are never closed by silence for someone else's. Undoable; not asked again
  without a new conversation; the first run on a memory with an old backlog waits for a go.
  **One fact closes another only when the words say it changed (G289; owner 2026-10-14):** a second job, place or tool
  never ends the first by being mentioned. Stage 1's mark, then every answer yes (a wider fact stays when a detail inside it changes) (`replaced_relations`), never the person's
  words on an assistant's say-so, always undoable (`storage.md`).
- **An edited conversation is a revision of itself (G104, owner 2026-11-03):** diffed against the version Sleep read
  (git), only what changed is read, spans re-anchored never fuzzily; what only removed text said is superseded by the
  same revision's value (no question) or withdrawn by a record, never deleted; still one conversation for every count;
  a wrapper line Cicada itself dropped, moved or renamed is no edit, and a dropped one is listed (`record_wrapper`);
  another conversation's word stays an update or a conflict (`episode_revision`, `capture-and-sleep.md`). **Slice 2:** the
  passages that said the removed words are rewritten or removed, one call a page at most, never History (it gains the
  change, dated) and never a passage the person or an agent wrote or pinned — that is one inbox question a page (`revision_prose`).
  **Slice 3 (ruling 75, owner 2026-11-23):** a newer file of the same meeting (same `YYYY-MM-DD HHMM`) revises its one
  episode; a page, alias, held claim or question only the removed text supported follows (archived undoably, dropped,
  withdrawn), nothing past independent support; a deleted source keeps what it taught, marked; the run says what changed (`revision_cascade`).
- **What may be sensitive (G235, rulings 60 and 125):** found with no model before an engine reads it (`sensitive_text`: offsets and a
  kind, never a value nor a hash of one); a confident hit is held back as a typed mark, the stored body untouched, an unsure
  one reported; a page never repeats either. **One door:** by value, inside `providers.resolve_llm_fn`, so no engine Cicada
  runs reads it, on any job (`sensitive_hold`); an agent the person talks to reads
  the record as stored until they remove it, but only once Sleep has checked it: before that every agent door holds the
  same confident values back (`sensitive_hold.for_agent`, `AGENT_DOORS`, 2026-12-22). One review, one row per conversation, the person's alone. Remove (`sensitive_purge`)
  commits the older version first; git history is never rewritten, and the copy says so. **A wrong alarm never rewrites something unrelated:** only a confident, distinctive value rare in the bank
  travels; a token more than three other conversations hold is not masked by value either (`capture-and-sleep.md`).
- **Entity promotion:** a first mention stays in the index; a page needs 2+ conversations, >3 exchanges with the person's
  own words, or a link the person made to a high-confidence page other than the owner's — counted on the conversation
  (`promotion`), a name nobody said excepted (`coined_names`) — or the person's own words naming in full exactly one
  waiting Contacts card, never the "me" card or a relation-only person (owner 2026-10-20).
  **Ruling 56 (owner 2026-11-04, amends 36 D4 and 45): Sleep never makes a project and nothing is suggested. A project
  starts only from the person (app, shell) or a trusted agent on their ask; a name a page holds adopts that page, its
  history kept, never a second page; another client asks in the inbox. Only what they started is listed; every other page
  stays a page, never archived or retyped in bulk (`project_ownership`, `storage.md`). Things link by a recorded fact or
  an agent's stated reason, never a co-mention; a removal holds against every writer (`mcp.md`).**
  **Ruling 53 (2026-11-03):** every repository the person owns is a `media` page on sync, never added by hand and
  never a project; a project lists its repositories, linked by the person, a trusted agent or D2a's origin hash, never
  a name (`github_repos`). GitHub connects by a code (`network.md`). What Stage 1 calls a
  project with no page gets, over this rule counted across the spellings the judge joins (the person's own located words
  clear it, a repository alone never), one `concept` page recording what Sleep read, which a start makes the project in
  place (`capture-and-sleep.md`). What is said about a
  name with no page yet is held (`pending_store`), never lost. A page only an import made (an unmarked book, 64; an AI memory's person or project section makes one, 12-03) is quiet — dimmed, never
  asked about — until the person mentions it, derived on read (`quiet_pages`).
  **Ruling 42 (2026-10-27):** one conversation is enough for a specific event, program or application the person
  — or a harness agent, for them — acted on (applied, registered, filled its form), measured on the conversation; the
  application lives on that page, the owner's keeps only the link (`application_page`, `capture-and-sleep.md`).
  A skill needs 2+ conversations too (two notes count, ruling 65); one is held in its own store, `skill_hold` (G112, owner 2026-10-09).
  A speaker's self-reference ("the user", "me", "yo"…) is the owner's page, never a page of its own (G169).
  **"Same person?" (2026-11-04):** never the owner's page without the person's own words naming themselves so;
  two people only on a conversation naming both, its evidence, and names sharing nothing only on a line that suggests one person (ruling 65); the guess ≤ 0.8 (`pair_evidence`, `capture-and-sleep.md`).
  **Two people a name tells apart are never put to a model (G209, 2026-12-22):** one surname and first names that cannot be one
  name ("Vera Alsen" / "Teodor Alsen") is two people, in code (`given_names.apart`); only what could be one name is judged.
  A person known only by a relation to the owner is titled by the relation, never the owner's name, and asked their
  name on a second mention (41a); merged only on their answer or recorded evidence (`role_people`, `capture-and-sleep.md`).
  Sleep folds one by rule only on the person's own quoted words calling the one holder that ("my girlfriend <name>"), and
  never when the record makes them another relative or partner too (`already_named`, G274); a claim alone joins nobody.
- **Temporal decay is a signal; age counts from when it was said** (2026-10-09/13, amends G170): what the
  conversations prove silent is charged once, when read; a one-off may archive by age, a page or claim on 2+ dated
  conversations floors at 0.39 and only live silence archives it; ruling 1's one-week cap governs live silence; a
  mention never lowers; a decay question only when live silence crosses 0.4. **Read on time** (2026-10-16): a
  conversation read late counts as read the day it was said — when it is read never changes the result. Evergreen
  never decays; a memory export entry or a watched day is no mention. Below 0.2 archived. **Confidence does not rank recall.**

### Storage, claims and provenance

- **The filesystem is the single source of truth**: wikilinked markdown with YAML frontmatter, git-versioned; the API
  and Sleep read and write the same files. No changelog in frontmatter — git holds history. The folder is the person's
  alone, 700 and 600, from creation and at every start (`private_folder`, G276). Cicada's state
  beside it, named by the folder's hash, follows a move or a rename (`memory_place`, G278): name a new store the same way.
- **A page's claims are its fence plus, past 64k characters, its ledger** `entities/<id>.claims.jsonl` (owner page,
  2026-10-14): `markdown_parser` folds it on read and splits on write; a write never drops a ledger line; a claim
  read never takes the fence alone (`claim_reads.page_claims`, lint `test_claims_one_read.py`); git commits and
  restores a page with its ledger (`storage.md`).
- **A page's facts are its list plus, past 500, its facts ledger** `entities/<id>.facts.jsonl` (G290): folded and split by
  `markdown_parser` too, never a dropped line; what stays is what lasts and what was said
  last (`facts_rank`: the claims' own classes, no model), never by confidence. A page and
  its ledgers are one unit, listed once in `page_ledgers` (lint `test_facts_ledger.py`). A memory
  moves nothing until the person runs `api.scripts.move_older_facts`.
- **Entity types are a closed set of 10**; Stage 1 never produces `deadline` or `media`; a model's word is mapped into the
  set at extraction and again where a page is born (`entity_types`). Status: active → decaying → archived → dropped.
- **Decay classes (G66):** one resolver; Stage 1 proposes `durable|active|volatile` for a page, **never `evergreen`**,
  nor `volatile` for a person, company or project; a fact has its own class, the person's keep wins (ruling 94).
- **Evidence spans, not copies (G118):** offsets into the source's evidence text with a hash; locate is exact →
  whitespace → case-insensitive, **never fuzzy**; an unlocatable quote becomes `reasoning` and **the claim is still
  written — provenance never blocks memory**. Judged on read, one shape (`source_spans`): held or stale never draws. Six evidence kinds; every claim on the wire is built by one function.
  A record's filing label (a folder, a list, a calendar) is never anyone's words nor a conversation for the 2+ rule
  (`storage.md`).
- **Events (G141):** only `progress.py` writes `happened`/`milestone`; a done happening is born closed; nothing relative is
  stored.
- **Sources (G61) are a living set:** many per fact; an agent changes or removes only what it added; a removal is
  remembered (`sources_removed`) and respected by every automatic writer; a source may link to its own page (`entity:`),
  never creating one. A site is trusted only when the person added or took it, or Cicada's own read confirmed it; a
  destructive verdict needs positive evidence. Agents check sources before a question reaches the person only on sites the
  person allowed, and **an inbox check never settles, reorders or changes a belief** (S3 is shadow) — **except a question
  about a public thing (ruling 27):** a web lookup settles it with a cited claim (a citation, never a tracked source),
  undoable under "Settled by a check"; never a person's name, their files, projects or life (`mcp.md`); it is the default
  path on every plan run, and Cicada's own settings are never asked (27b, 2026-10-19).
  **Ruling 44 (2026-10-27) amends 27 and 40:** a public page — a public figure only by the public test (one
  encyclopedia match, no acquaintance on the record; err private), a company, program, tool or place — gets cited, dated
  world facts on plan runs (never a metered key), re-checked by use and volatility, never over the person's own words
  about their own life; a private
  person's name never reaches any service; every page says why it matters to the person, derived on read (`web_context`,
  `page_relevance`, `storage.md`). **Ruling 54 (2026-11-04):** a handle vs a named person is worked like an
  agent on the Claude plan only: a tool-less model, every query and link it asks for passes `name_guard` (a name known only from the person's record never leaves; a tie blocks); cited, undoable, never a merge (`settling_agent`; ruling 84 amends). **54a:** a page's tracked
  sources come first, opened directly, never a search for a private person; a walled one only by the person's agent. **A tracked source's
  dated re-check does (ruling 26):** a new dated fact; the newest evidence wins, even over the person's own words; the same
  day or undated asks once; walled pages only by the person's agent (`storage.md`, `network.md`).
  **Where to check (ruling 90, 2026-12-01, amends 36 D5):** a link on the record (never guessed from a name) that it ties to
  the page beyond doubt — an account named as the page, its repo, a save about it, an agent's located find — Cicada adopts
  itself: trusted, drawn, re-checked. The rest is held quietly; nothing is asked. A Remove is remembered and raises the
  bar; one account per kind; co-occurrence is never proof, nor is a short name when the profile's address names somebody else (`storage.md`).
  **An organisation's own site (ruling 40, 2026-10-26):** for a company, tool or public place — never a person (a
  public figure's context is ruling 44's, never a site), a project or a private name — Sleep trusts a site the record ties to the page or ONE unambiguous Wikidata match, only
  when its homepage names it — a site Sleep itself first proposed included (D) — anything less is held quietly; a removal is never re-added (`org_sites`).
- **Pictures:** one precedence (the person's choice → Contacts photo → the photo a ticked chat holds (Messages, WhatsApp, Telegram) → a
  person's public-profile photo → a brand's logo → a media thumbnail → a person's monogram; any other page with none draws
  nothing, never a type glyph — owner 2026-10-28). **A logo comes only from a trusted
  `website` source — never a domain guessed from a name; a person never gets a logo and no service is sent a private person's name (G146/G159).** A public figure ruling 44's test matched gets its encyclopedia portrait, asked by item, never by name; a project its trusted site's mark or, only when an organisation owns its repository, that organisation's avatar (`storage.md`). A public place with a ruling-40 site draws its mark. A saved link's own site may show its icon, asked of that site only (or the host its homepage declares; `network.md`, `storage.md`); a saved YouTube video its still, from YouTube's host for that id only; a book its own copy's cover, else Open Library's, never found by title (ruling 61). A person's photo is asked only
  with an identifier already on the page or record and given as their own account — the owner's hashed email, a GitHub,
  X, Instagram or LinkedIn profile link (2026-10-09), never a proposal the person has not taken (`network.md`); a LinkedIn connection's link counts as given
  on a confident match only (2026-10-17). A chat's shared photo is its page's picture, gone on untick (`storage.md`).
  Logos, pictures, media previews (fetched once, then served from the store) and repo observations are caches outside
  every bank.
- **Link views (owner rulings 2026-10-14):** a view is a word in a link's markdown title (`[T](url "bookmark")`), one
  grammar both sides (`link_views`); Sleep writes plain links, the person's switch is a pinned edit, no linked page is
  fetched to draw a card, and the app loads no picture a page names from the web (`storage.md`, `app.md`).
- **Numbers (G81, ruling 55, owner 2026-11-05, behind its switch; `storage.md`):** a number the person gave is a token in
  the bank, the digits in a vault outside it, one switch file every process reads; only `POST /people/numbers/reveal`
  turns one back, on this Mac alone, to anything holding its API token; an unclear line asks, it never closes a number; what
  stays in clear is listed at the ruling. On one Contacts card, by hash, it is that card's and names it (`card_links`).
- **Backlogs (G150):** one markdown file per item, one writer behind every door, never an entity page.
- **Backups (G282, owner 2026-12-14; `storage.md`):** off by default; dated versions on one of the person's own
  paired computers, pulled by that computer over the paired route, never a public service. Only that computer changes a
  version: its own keep rule, and a hard delete's commit map (ruling 98), held when it would empty one. The home has no
  route that removes a version; a restore is a new memory beside the open one, never over it (`test_backup.py`).
- **Reminders (G272, ruling 108):** one file per item, one writer (`reminders`), never an entity; the person's own
  words start one (the hook's rule reads only what they typed; an agent's words never do); no model when it is made
  or due; only the phone app alerts; one held by an assistant is never alerted by Cicada (`storage.md`). Amended
  2026-12-15: one line in the prompt hook's note for one made in that harness that is due and not done, once per
  occurrence (`mcp.md`). What "this" was is context, always marked as not the person's words: named by the assistant
  they asked, else the conversation's title read live (`storage.md`).
- **Save groups (G260 S5):** his groups of saves are files in the bank (`groups/groups.yaml` plus an append-only
  `groups/placements.jsonl`), one writer (`saved_groups`), never an entity page or a project; his placement always wins
  over Sleep's; undo appends, no ledger line is dropped; no group sits under an ingredient's name, and one resolver
    Sleep only suggests groups (S6): a suggestion is a derived file outside the bank, never a group until his one click;
  none is about people's bodies, looks, health, sexuality or ethnicity (`group_suggest.barred`, whatever the engine
  says); a save whose words may be sensitive never enters the sample. Sleep sorts (S7) only into groups he has made
  (`group_sort`): its placements are one `sort` action a night through `saved_groups.sort_saves` (inside the ledger's
  lock a save he pinned is skipped, so his move, keep or rename wins even when it lands mid-night; one `undo_sort`
  takes the night back and never his hand); a save whose words may be sensitive is never sent to an engine; the
  engine's small model reads words, only a Look's picture goes, only to an engine that takes pictures; the local vote
  needs no model and runs on every exit; Sleep asks at most one question about a new group, never beside a
  suggestion, and a no is remembered. Guarded by `test_saved_groups.py`, `test_group_suggest.py` and `test_group_sort.py`
  in the crucial tier.
- **Site captures (G166, ruling 25):** one append-only dated record per visit, a thumbnail in the bank only
  when the look changed, full images and page text outside every bank; one writer (`site_captures`).
  Depth follows the person's reason through a plan Cicada computes with no model (`explore_plan`); each site's map is
  append-only in the bank beside its captures (one writer `site_map`; `storage.md`).
- **Activity traces (G218, ruling 38):** off by default; the app alone captures and the backend keeps them sealed — outside every bank and git, never on
  the network, a remote door or another device, 30-day timeline / 7-day screenshots, Wipe shreds the key; a trace is not
  a mention; only the person's switches promote (what is watched and read on any site, index-only — 39b generalised,
  2026-10-28; behind "Learn from my day", off, a counted day digest with no title or address, the one thing a model may
  read, removable from memory as one undoable commit) (`storage.md`, `capture-and-sleep.md`).
- **Training record (G283, ruling 115):** what Cicada asked its models and what they answered, whole, to train a local
  model on later. Off by default, this computer's own switch; sealed under its own key in `$CICADA_HOME`, outside every
  bank and git, never on a route, a tool, a sync, a backup or a bug report. It never costs a call anything: a failed, slow or
  full write drops the record, never the call. Every delete reaches it at once (`training_record.forget`): the person's
  Delete, a forget, a hard delete, a removed sensitive value, a trashed bank. Telemetry stays ids and enums
  (`training_record`, `storage.md`).
- **Design references (2026-10-14):** one markdown file plus its screenshot per look, in the bank, one writer
  (`design_refs`), never an entity page; palette and vectors are computed here; the index is derived
  and disposable (`storage.md`).
  **Owner 2026-10-20:** a look lives on the page of the thing it shows — the record's `entity:` plus a `## Looks` section
  on that page that only `design_refs` writes (never a page invented); the Looks page is gone (`storage.md`, `app.md`).
  **Why a look works (G196, owner 2026-12-05):** a look's `reading:` (what it does, the moves that do it, why, what it
  says) is written by Sleep on the person's engine or by the agent that saved it, never at capture; the move names
  emerge from the person's looks (no category list ships); a move two looks share is a file under `design/techniques/`
  that `design_refs` alone renders, never an entity page; a look's `projects:` are project pages that exist, never one
  made. Its pictures go only to an engine that takes images, at most 4, ≤ 1,280 px (ruling 68 (e) amended).
  **A phone picture he tagged is a look too (owner 2026-12-05 evening):** only the tagged one, only after the no-model
  `picture_check` passes (a chat, an email, a number or a password-like word keeps it out and its card says so), and the bank
  keeps a ≤ 1,280 px JPEG copy with no EXIF; the original stays outside every bank.
- **`_state.md` is a cursor, never a copy**; it commits ALONE, the read path too (the G85-class smear). **The handshake is
  ≤ 1,800 tokens, and R12 holds: every argument a primer names exists in the tool schema.**
- **Derived indexes are disposable** (vectors, FTS): rebuilt, never an error; never tracked by git; **the query is never
  logged**. The caller always passes the active bank (the split-brain rule). **Pictures are a kind of the same index
  (2026-10-28):** only pictures already on this Mac, embedded outside Sleep in the picture child, never on a search;
  a search embeds words only; the remote connector never sees picture hits (`image_index`, `storage.md`). So are the
  words and kept frames of a recording or video the person adds — read by the app, posted as derivatives, stored
  outside every bank, the recording's words and never the person's, read by Sleep only as a prose note (`media_files`, ruling 68).
- **The telemetry ledger is ids and enums only, never text, never in a bank or git.** Nothing learned from it is
  auto-applied.
- **Git:** every Sleep commit is machine-parseable, with three trailer families (`Cicada-Author`, `Cicada-Engine` — omitted
  rather than guessed — `Cicada-Session`). Decay gets its own `cicada` commit (G85). **One git writer per bank**: every
  mutating git command runs under one per-bank lock, held across processes (an `flock` in the bank's git dir, G266);
  git's lock is never deleted. A write that commits commits alone,
  under its true author.

### MCP and agents

- The handshake rides `initialize`; recall fuses vectors, words and claims. **An agent's write carries provenance** (the
  harness as `Cicada-Author`, the session trailer) and an agent withdraws only what it wrote.
- **One tool-call contract on both doors (G199):** a call is checked once against the schema that door advertises; a
  refusal keeps its sentence and answers `isError` with its code; an exception names its class, never its message, in
  any reply (the log gets its file:line, never its message); a read reply is fenced whatever its code, Cicada's own
  directions outside the markers (`tool_contract`, `mcp.md`).
- **Prose is no longer Sleep's alone (G198, owner 2026-10-14):** `cicada_edit_page` changes a page's words or aliases, never
  its claims, with a reason that is the commit message; only a harness on the person's trust list writes at once (Claude Code
  and Codex until the person changes it, owner 2026-10-14; never remote, never `agent`), any other proposes in the inbox; pinned fixes and removed aliases outlive Sleep; blame is read from git (`storage.md`, `mcp.md`).
  A device holding a per-device token the person issued counts as local (ruling 28); a G135 connector never does.
- **The inbox is ordered by the expected change in what gets read (ruling 70, owner 2026-11-06):** `question_order`, derived on
  read, never stored; the stored priority no longer moves it. It rests on a per-memory **read counter** (`page_reads`,
  outside every bank and git, never served, wiped with its bank) that is **not** the telemetry
  ledger; the hook's injection, Sleep and Cicada's own spawns never count. A fact said
  long ago scores lower (age from when it was said, never `last_referenced`; merges and name questions never fade, but what came up lately lifts); the owner's page never dilutes its facts; at most one question of a type in a row; every queue uses this one order, never the stored priority (a gate test)
  (`features.md`, "The order is the expected change in what gets read"; `storage.md`, "Page-read counter").
- **Questions come up naturally (2026-10-14):** only about their subject (`inbox_ask_gate`), in the agent's words; an
  answer only with the person's words, never guessed; the whole inbox on request. A choice of pages never offers an archived one (`which_one.offerable`).
  **Rulings 92, 112:** an agent's decision comes up only where the person is talking about it, and expires; any door answers; Home does not draw them and its badge does not count them: it counts Sleep's questions (2026-12-05).
- **The CLI (G180, ruling 21)** is a second door onto the same bodies: in-process from one bootstrap that reads no
  `.env` (`--bank` asserts, never selects), names from one
  tested CLI↔MCP table (`cli_map`), one JSON envelope (`mcp.md`). **Ruling 21a (owner,
  2026-10-13):** a command on state the running backend owns (Sleep, engine, search model, bank switch, settings, the
  app's page writes) calls the backend's own route with the token and its pinned bank, only after `/healthz` confirms the
  root; with the backend down it refuses. Commands that act as the person refuse from an agent's shell.
- **The remote connector (G135)** is off by default, serves only MCP and the G213 agent API (`/v1`, owner 2026-10-22,
  ruling 36 D3) on its own listener, through a tunnel **the person** runs; capability tokens are hashed, scoped (`sources` gates every verbatim word of the person's), expiring and
  revocable; a remote claim is never the person's own words. **Ruling 108:** the `reminders` scope (off by default) reaches only `cicada_reminders`, and a reminder's asking words ride under it.
  `/v1` is generated from the remote tool table — one operation per remote tool, the shipped names frozen — with `/mcp`'s scopes and G199 contract; no third door (ruling 38, `api.md`); a client library
  speaking only `/v1` with an agent token, like `clients/memory-tool`, is not a door (38a, 2026-10-29).
  Apps sign in through the listener's own OAuth 2.1 server (ruling 32): consent only in the app, by typing the code the
  person's own page shows, never a click or the public page; a self-registered app is never named by its claim (`network.md`).
- **Cicada's own agent (ruling 84, 2026-11-25; amends 54 and 44's name guard for it alone):** a harness session on the
  Claude plan, after the cycle and outside Sleep's window, works a few open questions read-only in **compartments that
  never meet**: private (files, masked conversation copies; no web, no shell, never the bank), web (search, fetch; no file
  tool), signed-in (their own browser: connected sites only, one launcher, a page read and never loaded, a followed link
  names the question in its address; `CICADA_HARNESS_SIGNED_IN` off) and device (ruling 89:
  another computer). It finds, **Cicada's code writes**: located evidence read by sentence, one `found_by_agent`
  settle, undoable, no session words kept; only document kinds in folders they turned on, nothing key-shaped kept.
- **Reading with the person's own agent (G166):** Cicada's backend never spawns a browser and never signs in to a site; it only asks
  (only ruling 47's tier 2 — an official API the person connects — signs in, never as a browser session, `network.md`). Only a
  link the person asked about, or a wall page of a site they allowed, can be recorded — and (G71) the
  person's YouTube Watch later or history page, a standing ask once they turn that list on, stdio only; their saved list on X, Instagram or LinkedIn the same way, one site at a time, each item a
  save (G206, 2026-10-22, `mcp.md`; X reposts too, from the person's own profile, ruling 79 (a)) — and on Reddit, Pinterest or TikTok the same way, off by default until the
  person turns it on (G232, 2026-11-04; Spotify and Goodreads too, ruling 72: a site's terms don't decide this, 2026-11-06); one person's
  LinkedIn profile only through the link their page lists, on the person's ask, stdio only (2026-10-16,
  `mcp.md`). A LinkedIn connection, or an X account they follow (ruling 79 (b)), alone makes no page; the person's own full-name mention of a connection does, its link proposed (ruling 79 (e); also read by their agent, listed to the app on the local API, ruling 78 (c)). The backend never fetches a
  login-walled page. **`cicada read pages` (owner 2026-12-25)** runs in their agent's shell alone: ticked sites only, never a page that tells somebody who looked (a LinkedIn profile waits for the person's word), it scrolls and never clicks, a sign-in or a refusal
  stops that site, only a browser already connected, never while Sleep runs (`mcp.md`). **Exploring saved sites (ruling 25):** only the person's click or a trusted local agent they asked
  starts a run; the agent uses their signed-in session unless they turn it off, every capture says which (`mcp.md`).
- **Skills (2026-10-15):** third-party skills install only on the person's consent, pinned to the commit they saw;
  one writer (`skill_store`), never a bank, hook or setting; agents only ask or draft. Use is read from
  `~/.claude.json`'s `skillUsage` alone, never a transcript; Archive keeps every copy (`api.md`).
  Since 2026-12-14 (ruling 114) skills are `skill` pages like any other type: Cicada's code writes one per skill the person has
  (`skill_pages.sync`, never Sleep), the Skills page is gone and Clusters' Skills tab and each skill's page manage them.
- **Video (G162):** Cicada never downloads a video or derives a stream; its state is derived, never stored; the
  queue lives outside every bank.
- **Continuity (G110, slice 1a/1b):** SessionStart carries a light pointer inside the whole 1,800-token note;
  previous working history is retrieved on demand via `cicada_continue`, from captured episodes over a disposable index;
  workspace state is not checked; the registry outside every bank holds ids, hashes and times only (`mcp.md`).
  D2 permits the hook alone to observe git identity with a bounded fixed read-only pair; the backend only parses
  supplied values, never inspects a declared workspace. Sibling workers never replace the root session's role (`mcp.md`).
  D2a (ruling 22, owner 2026-10-29): the hook alone may also read `remote.origin.url` in the same bound and send
  only its normalised, per-install-salted hash — the URL is never stored, logged, sent or shown (`mcp.md`, "Identity").
  G228 permits the capture hook to observe its own launch chain to name a host app (T3 Code): parent pid and exec path
  only, bounded, in-process, never another process's arguments or environment (`capture-and-sleep.md`).
  Ruling 119: the registry also keeps when a session's turn last ended, and a project's page may show that a session is at
  work, by its app and its time only: never the prompt, nor why a turn stopped (`mcp/conversation.md`, "At work").

### The app

- **The app is not the primary surface — the chat is.** The app makes the graph observable. **New features live behind
  the backend API; the app is one client of it** (the CLI and a future browser front end are others):
  the app keeps only Mac readers that post bytes, per-viewer chrome and presentation.
- **Design direction D is binding** (`docs/design/DESIGN_RULES.md`; a UI PR cites the DR ids it applies; a departure needs
  a dated ruling). SF only; the accent in six uses; depth is a ring, not a shadow; painted art is retired, the pixel study room the one
  illustration and never behind data or text (2026-10-16);
  Liquid Glass only in the chrome layer; a keyboard action never animates; every duration is spelled in `CicadaMotion` (sprites within `CicadaMotion`'s caps, TODO ruling 18).
  **The redesign (ruling 48, owner 2026-10-28):** a page is an article carrying its beliefs as citations, never a stacked
  fold; the Inbox lives on Home and each page, off the rail (DESIGN_RULES §9 2026-10-28, DR-77…DR-81).
- **Saves inside a site (G221, ruling 77):** the app sees the person's own click on a site's save control
  by Accessibility: that control and its row, or its menu (77a), only, on a connected site (77b: or to offer it at a save click, kept on Yes), no word matched, any language;
  unknown layouts ask nothing, direction by record; 77e: a post no link names goes by its words, saved at once; 87: unsaved unread, never read; else marked; the front
  page offers only with Accessibility granted, never prompted (`app.md`, "A save inside a site").
- **Chat text (ruling 96, widens G221):** Accessibility reads chats only in the Claude and ChatGPT apps and claude.ai,
  chatgpt.com, gemini.google.com, opt-in, read-only; the person's bubble is theirs (`capture: window`), a reply the assistant's (`app.md`).
- **Bookmarks (G191 v3, 2026-10-15):** the app removes a bookmark from the person's browser only on their click, after
  asking in words — Chrome through Apple Events (the Automation prompt only then, or from the Permissions row's own click, owner 2026-11-03), never Safari, never the backend; it
  sees Chrome's bookmark bubble from window bounds alone (no title, no permission), only after the person's own click,
  never on a timer (G191 v4, `app.md`). An answer given is never dropped for a dismissal or a late sync, and a touched
  panel closes only on the person's act; the star on a saved page never prompts for Automation (2026-10-19).
- **Copy is provider-neutral** (2026-09-30): never name a provider or model as the one doing a job — describe the
  step; a name appears only where it shows the person's own current choice. **Cicada names the agent** (ruling 106,
  2026-12-08): a past conversation or an agent's write is said by the harness or
  app it came from, from the episode's own fields ("Claude Code (Opus)", "Codex", "ChatGPT"), or "an unknown agent"
  when the record names none; never "an agent". One helper, `agent_name` (backend) and `AgentName` (app), feeds every
  surface. This is no exception to the rule above: that rule is about Cicada's own UI claiming a provider does
  Cicada's work, this names where a conversation happened. The person stays "you"; Cicada's own agent and a Sleep
  model's stamp stay "Cicada".
- **Prices and plan usage show only on the Sleep page's Past sleeps run detail and engine menu** (ruling 12), each figure with its basis. **One
  exception (ruling 51h, 2026-12-08):** the opt-in hosted service's own price, on that service's sign-up and settings screen.
- **Sync:** one Store, hydrated from disk, SSE deltas, **never blank**; writes are optimistic with rollback. **Ship an
  ETag and its client mapping together.** A read that is not a Store domain says so and caches in memory.
- **The app lock guards the window, nothing else (G275):** off until the person turns it on; no watcher, reader, panel,
  backend route, hook or agent reads it, and a locked window is covered, never hidden or torn down, because its views run
  the capture readers. It is not encryption, and the Mac's password always opens it (`app.md`, "The app lock").
- **d3-force stays (G109)**; every custom force multiplies by alpha; the release path never bumps alpha.

### The network

- **Three gates, not one:** `CICADA_ALLOW_CONNECTOR_FETCH` (opt-out) gates every fetch Sleep starts on its own — a click
  the person made never is; `CICADA_ALLOW_FEED_FETCH` (opt-in) gates RSS/ICS; `CICADA_ALLOW_LOGO_FETCH=off` disables
  logos and media previews.
  Every server-side fetch of someone else's URL goes through `net_guard`.
  **Each has the person's Off (2026-12-22):** Settings → Privacy & data, one switch per thing asked (`outbound`), read at
  the gate each time; a variable's Off fixes it, never its On; an unreadable file is Off. A new fetch Cicada starts on its
  own gets a row or goes behind one (`network/gates.md`).
- **Update check (G182):** release builds only, behind *Install updates automatically* (on by default); a download installs only after its sha256 and Ed25519 signature verify and, for a copy signed by an Apple team, only
  from that same team (`AppleTeam`). A download that went on after a drop is checked whole, from its first byte, and bytes of two different files are never joined.
- **Search model download (2026-10-09):** EmbeddingGemma 2 is fetched only on the person's click or command — one pinned
  revision, every file sha256-checked, never bundled (`network.md`). A model change re-embeds in the background, never during Sleep (`storage.md`).
- **Study room weather (G176):** its own opt-out app gate reads only public city weather while the room is visible (`network.md`).
- **The ToS rail — not negotiable.** A fetched page is 4 s / ≤ 512 KB / no cookies / never behind auth. Consent
  interstitials and login walls are classified and retired **without a byte fetched**. **A block is never retried with
  different headers**, and link enrichment never asks a refused page again (2026-12-11, `link_enrichment.SiteRecord`).
  A refusal or captcha answered with status 200 is a block, and a sign-in page a wall, decided before any text is looked
  for; the reader's second extractor reads the same answer, never a second request (2026-12-23, `page_text`).
  No scraping behind authentication, ever. **One dated exception (2026-10-09):** a person's
  photo through unavatar.io from an X, Instagram or LinkedIn link already on their page, behind its own gate — **on by
  default since ruling 36 D5 (2026-10-22)**, shipped with sources on people (G61); `off` still closes it.
  **Ruling 47 tier 2 (2026-10-28):** an official API or sanctioned connector the person connected, for ingestion, is not
  scraping; an unofficial client that breaks a service's terms or risks a ban never is (WhatsApp stays local, `network.md`).
- **Credentials** — **no site passwords (ruling 128, 2026-12-25): Cicada never asks for, keeps or fills in a password for a site**; a site is
  reached by its own sign-in page in the person's browser, a scoped token or a file they made (Telegram's two-step password, typed once while linking and never kept, is the one exception; `test_no_site_passwords.py`). The rest live in `~/.cicada/secrets.env` (0600), its sealed form, or the keychain where the app holds them (a
  connection's session too, ruling 47) — never in a bank, a log or the repo. **Sealed (G281, ruling 111d):** where the
  person turned it on in Settings → Privacy, the same lines are in `secrets.age` for a key this Mac's Secure Enclave
  holds, and `connections/secrets.py` stays the only door to them; it is never on by itself. Keys that can't be opened
  are never read as no keys and never written over; nothing reads with another engine instead. A sign-in the person makes with a vendor's own tool
  (`claude`, `codex`, Anthropic's `ant`) stays in that tool's store: Cicada asks the tool its status and never reads,
  copies or prints the token (2026-12-05, `capture-and-sleep.md`, "A Claude key"). **On Windows (G187 W5)** the
  keychain's form is Credential Manager (`api/services/wincred.py`, one generic credential per name, under a hash of
  the Cicada home): `connections/secrets.py` keeps every key there, and `secrets.env` only with
  `CICADA_SECRETS_STORE=file` (a server) or when Credential Manager refuses; a hand-written `secrets.env` is read and
  moves in at the next write. Mode bits mean nothing there (`osproc.others_can_read` is always false): a file is private
  by its place under the person's profile.
- **Headless (G181):** the bank's **home** (a server or any computer; ruling 51 (1), phase 2) is its one writer and binds its API to 127.0.0.1 only; reach from another machine is an
  overlay the person runs (never a public port, never funnel — only the G135 listener may be, by the person, ruling 32, 59), and no installer creates or copies a credential (`headless.md`).
  **One click (2026-10-29, amends G132 (c)):** Settings → Devices may run exactly the shown `tailscale serve --bg
  --https=8443 <port>` (tailnet only) or that one mapping's off — argv built by the backend, never `funnel` or `up`.
  **Ruling 59 (2026-11-04):** the person's click, or their shell, may run exactly the shown `tailscale funnel --bg --https=<443|10000> <the
  connector's port>` or that one mapping's off: no port or argv from a request, never over a held port, never 8443, never `up`. The mapping outlives the listener, so the connector's switch closes it too (`network.md`, "One click opens it").
  Another machine is a client (`CICADA_API_BASE`, ruling 28) with its own revocable device
  token and no bank of its own; what it posts records `device` (`headless.md`).
  **Ruling 51 (2026-10-29, G132; decided, amends this rail as each phase ships):** one movable home writes, mints, commits and runs Sleep; other devices hold replicas and send writes as
  transactions; all dial out to an E2E relay that never sees plaintext; nothing merged by git. A second bank enters a home only by a reviewed bring-in that the home writes through its own tool bodies; git never merges it (ruling 109; its history on `refs/cicada/merged/<bank id>`). **Ruling 51f (2026-11-03, amends c):** nothing rented, no cloud mailbox, no Tailscale requirement; **51g
  (2026-12-04, amends 51f):** the person's own tailnet is the first route, joined by a node Cicada embeds (`tailnet_node`,
  started only on their Connect, admitting only their own untagged devices, never funnelling, no log upload; WireGuard's
  UDP socket its one wildcard), the rest of 51f its
  fallback (`headless.md`, "Cicada's own tailnet node"); each device
  tries an ordered route list (the relay only under Advanced) and else queues, an unsent outbox item never expiring (`headless.md`, "The route list and the home-network door"). **51h
  (2026-12-08, amends 51f):** one opt-in hosted service is allowed, an encrypted off-site backup plus a relay mailbox
  for the phone: off by default, end-to-end encrypted, never Sleep, never required to sync; nothing of it is built.
  **The door** is the one listener besides
  loopback: sealed frames only, never the HTTP API or a token, open only while a memory is shared; **it binds loopback
  and each of this computer's own private and Tailscale addresses, one socket each — never a wildcard, a public or global address, nor a carrier's 100.64/10**
  (`network.md`); a first packet that proves no pairing key is dropped without a byte.
  Identity is the pairing keys, never an address. Away-from-home reach waits behind an off switch.
  Built (`headless.md`): the home may publish its log (off by default, never a demo); a client may run in **replica mode**, every bank writer refused but the apply;
  the home moves, the term fences two homes, a take-over only on the person's OK, a returning old home's later commits set aside, never merged.
- **Video:** only a provider's own player URL is loaded; an oEmbed response is read for its fields, never its HTML.

### Rulings

The binding decisions live in [`docs/goals/TODO.md`](../goals/TODO.md), each revisited only on its own trigger.

## Installation & Setup

**Testers install a release** with `scripts/install-release.sh` (curl | bash; G182) — releases, the signing key and
the later Developer ID steps are in [`docs/RELEASING.md`](../RELEASING.md). From source:
`install.sh` is the source of truth; `install.md` is the paste-into-your-agent path for a fresh Mac
(clone → `./install.sh` → `make install-app` → open the app; G76).
`scripts/install-backend-agent.sh` is the one source of the `com.cicada.backend` plist (`install.sh` calls it; the app
runs it from Settings → General, G143). The app's switch is the supported login item. **A release app (G182) carries its own backend** and every agent, hook and plist runs the
`~/.cicada/bin` launchers it rewrites on launch — never a path inside the app; a developer build is unchanged
(`docs/architecture/app.md`, "The release app").
**Claude Code (2026-10-19): the plugin is the canonical Claude Code door; `install.sh` the canonical machine
install.** `plugins/cicada` (id `cicada@cicada`) carries the MCP server, the skill and the
capture/recall hooks; only when it is enabled, installed and able to run a Cicada does `install.sh` stop registering
them for Claude Code and remove its older ones — never both, never neither (`docs/architecture/mcp.md`, "The Claude
Code plugin").
**Without the app (G181):** a Linux server installs with one `curl | bash` line (`scripts/install-server.sh`) and any
Homebrew with this repo's tap; both end in the checkout's own `install.sh` and
the two service scripts stay the one source (`docs/architecture/headless.md`).

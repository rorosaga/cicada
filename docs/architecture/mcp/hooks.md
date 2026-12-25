<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# The plugin, hooks and notes

**The Claude Code plugin (owner 2026-10-19: "a Claude Code plugin … so the agent can use the Cicada MCP and
conversations get stored and captured").** The rule: **the plugin is the canonical Claude Code door; `install.sh` is
the canonical machine install** (the venv, the memory folder, the backend, the app, and the Codex, Cursor and Gemini CLI
wiring stay `install.sh`'s and the app's).

- **Layout.** This repo is its own marketplace: `.claude-plugin/marketplace.json` (name `cicada`) lists one plugin,
  `./plugins/cicada`, so its id is `cicada@cicada`. The plugin holds `.claude-plugin/plugin.json` (its `version` is a
  `VERSION` stamp: `release.sh bump` moves it and `check_version.py agree` holds it), `.claude-plugin/icon.png` (a copy
  of the app icon's 1024 px PNG, `app/CicadaApp/Art/AppIcon/Cicada-1024.png`; `claude plugin validate` warns
  `ICON_MISSING` without it), `skills/cicada/SKILL.md` (a
  byte-for-byte copy of the root `SKILL.md`, which stays the source; a test fails on drift), `.mcp.json` (the stdio
  server `cicada`, which Claude Code lists as `plugin:cicada:cicada`), `hooks/hooks.json`, `hooks/turn.json` and two POSIX scripts in
  `scripts/` — never a top-level `bin/`, which makes claude.ai and Cowork refuse a plugin.
- **Hooks.** The same five events and the same scripts install.sh registers: `Stop`, `PreCompact` and `SessionEnd`
  run `scripts/cicada-hook capture --harness claude-code` (G105, G110 gate A); `SessionStart` and `UserPromptSubmit`
  run `scripts/cicada-hook recall --harness claude-code` (G149), each with install.sh's 5 s timeout. The script execs,
  with the hook's stdin and environment unchanged, the checkout named in the plugin's `cicada_repo` setting
  (`<repo>/api/.venv/bin/python <repo>/api/hooks/<name>.py`, a developer build) or else the app's
  `$CICADA_HOME/bin/cicada-hook` launcher (a release, G182). With neither it writes one line to stderr and exits 0 —
  nothing on stdout, which would become the agent's context. Every capture rail stays in the scripts it runs:
  `CICADA_CAPTURE=off` stops capture and `CICADA_RECALL=off` recall (Cicada's own spawns set both; Sleep's `claude -p`
  also runs `--safe-mode`, which disables plugins), one
  episode per session, the transcript read by the backend only under the harness root. After a `Stop` or `PreCompact`
  the same capture script also starts the memory-notes sweep (ruling 43, `api/hooks/memory_notes.py`, detached, only
  when a note changed), so the plugin carries it with no new hook. The plugin's `recall` setting
  (*Remember automatically*, on by default) silences only the recall hooks.
  **A turn's times (ruling 119):** `Interrupt` and `StopFailure` (it ended with no reply) and, in the background,
  `PostToolBatch` (it is still going) run the recall command too, and it sends the time only (`conversation.md`, "At
  work"). In the plugin they live in `hooks/turn.json`, a file of their own named by
  `plugin.json`: a Claude Code that does not know an event drops the whole file naming it (2.1.120 then ran no hook of the
  plugin). In a settings file an unknown event is a warning at every start, so `registry.py install` writes these only for
  a version that knows them (`TURN_MIN`: Claude Code 2.1.335, Codex 0.179.0; Codex has `Interrupt` and `PostToolUse`) and says
  `unsupported` otherwise. The wiring's on/off state never depends on them.
  **The source-edit hook (G244, ruling 76):** `PostToolUse` on `Edit|Write|MultiEdit|NotebookEdit` runs
  `cicada-hook source-edit --harness claude-code` (`api/hooks/source_edit.py`; the shim and the release launcher map the
  dashed name to the underscored script; timeout 5 s; `install.sh` registers it with a matcher when the plugin is off and
  `registry.py uninstall` removes it with the others). It posts the hash of an edited watched source file, never its
  words (`capture-and-sleep.md`, "An agent's edit of a source is a contribution"); the *Remember automatically* setting
  does not silence it. For a shell command's edit the agent runs **`cicada source-edit <file>`** itself (a CLI command on
  the same body as the route; it names the calling session).
- **The skill the handshake names.** The Claude Code prelude names the `cicada` skill that is there
  (`handshake.claude_skill`, part of the primer's cache key): `cicada:cicada` when the plugin is on (the same
  `registry.plugin_state` test), else `~/.claude/skills/cicada` when `install.sh --skill` or the Skills page put a copy
  there, else no policy file at all.
- **The engine the Now line names (2026-10-26).** "engine claude-cli (haiku)" is the engine a Sleep the person starts
  would run — the Settings picker's choice and its model, Auto's first connected plan, never a leftover API model on an
  unresolved Auto — read when the primer is built (`state_dictionary.with_live_engine`, `engine_select.expected_settings`,
  no probe) and part of the primer's cache key, so a choice made after `_state.md` was written reaches the next primer.
  An Auto nothing has resolved says "engine auto (decided when Sleep starts)". Same line in `cicada handshake`
  (`storage.md`, "The engine it names").
- **The MCP server.** `scripts/cicada-mcp` execs the same checkout's `mcp/server.py` or the app's `cicada-mcp`
  launcher; the `memory_path` setting, when set, becomes `CICADA_MEMORY_PATH` (the memory root — the server resolves
  the active bank itself, as install.sh's own registration does).
- **Settings.** `cicada_repo`, `memory_path` (both optional directories) and `recall` are `userConfig`, saved by Claude
  Code under `pluginConfigs["cicada@cicada"]`; nothing sensitive is asked (the API token stays in `~/.cicada`).
- **No double fire, and never no door.** `registry.py plugin --settings ~/.claude/settings.json` (read-only; the one
  test, `registry.plugin_state`) answers `on` only when the plugin is enabled (`enabledPlugins["cicada@cicada"]`, user
  settings), installed (`~/.claude/plugins/installed_plugins.json`) and able to run a Cicada by its scripts' own order
  (a `cicada_repo` checkout with its venv — never falling back past one that isn't — else an executable
  `$CICADA_HOME/bin/cicada-hook`); `broken` (exit 4, with why) when enabled but it would run nothing — a settings file
  synced from another machine, no app and no checkout. With `on`, `install.sh` registers no Claude Code hook or MCP
  entry and removes the ones it registered before (`registry.py uninstall`, Cicada's entries only; `claude mcp remove
  cicada -s user`), skips `--skill` and says so; with `broken` it keeps its own entries and warns with the fix.
  `make doctor` reports which door is active, fails a `broken` plugin, a leftover settings hook or user-scope `cicada`
  entry (each would run twice), and names what the plugin runs; `GET /agents/wiring` reads Claude Code as on with
  `capabilities.via = "plugin"` and no argv only for `on` (a `broken` plugin leaves the row probed as before, with why
  in `detail`), names leftover settings hooks in `detail`, and `GET /agents/setup?harness=claude-code` hands back a
  prompt that runs nothing. The app's *Remembers automatically* row reads the plugin's own `recall` setting, on or off,
  and says it is switched there.
- **Recall off stays off.** The plugin's recall hooks do nothing under its `recall` setting off or `CICADA_RECALL=off`.
  When `install.sh` hands Claude Code over, a recall-off choice — `CICADA_RECALL=off`, or the app's switch (a capture
  hook in the settings file and no recall hook) — is written into the plugin's own setting first
  (`registry.py plugin-recall-off`: `pluginConfigs["cicada@cicada"].options.recall = false`, merged, atomic).
- **Installing it.** In Claude Code: `/plugin marketplace add rorosaga/cicada`, then `/plugin install cicada@cicada`
  (or, on 2.1.275+, `/plugin install cicada --marketplace rorosaga/cicada`), then re-run `./install.sh` once on a
  source checkout so its older Claude Code entries go. A GitHub marketplace follows the default branch (`main`, so a
  release); a checkout can add itself with `/plugin marketplace add ~/code/cicada` to try `dev`.

**T3 Code: the harness's door is its door (G228, 2026-10-29).** T3 Code drives the Claude Code, Codex and Cursor
installed on the machine and adds its own MCP server per thread beside theirs; it has no hook or plugin API of its
own to register Cicada in. Its Claude threads are Agent SDK sessions with the CLI's user settings loaded, so the
plugin above (MCP server `plugin:cicada:cicada`, the skill, the capture and recall hooks) or `install.sh`'s
user-scope entries reach every thread unchanged — and T3 Code's own `setMcpServers` replaces only servers it added
itself, never settings-file or plugin servers (Agent SDK docs). The recall note arrives through the same
SessionStart/UserPromptSubmit hooks (G149); `cicada_continue` and the handshake see the harness's session id. A
Codex thread gets Cicada's `config.toml` server and `hooks.json` only under T3 Code's "existing Codex login" setup
(`CODEX_HOME` = `~/.codex`); a T3-managed ChatGPT sign-in runs Codex in a home of T3 Code's, which has no Cicada (Needs
the owner on G228). A Claude instance T3 Code points at another `CLAUDE_CONFIG_DIR` reads that folder's settings, so
Cicada must be connected there too (and its transcripts sit outside the root the backend accepts, so they are
refused unread, `outside_root`). Nothing is installed in T3 Code and nothing of T3 Code's is read; the agent's
`clientInfo` names the harness, so its writes carry the harness as `Cicada-Author` and its page-edit trust is the
harness's (G198). The capture label is the hook's (`host: t3code`, read from its own launch chain's exec paths only, `capture-and-sleep.md`). **T3 Chat** (the hosted
chat app) documents no MCP connector — its FAQ, read 2026-10-29, names none — so it cannot reach the remote connector
and is not listed; its link to T3 Code is T3 Code's own account relay, not MCP.

**Implicit recall (G149).** G105 stopped capture depending on a model's tool call, and recall now works the
same way.

- **The hook.** `api/hooks/recall.py` is stdlib only. One command is registered under both `SessionStart` and
  `UserPromptSubmit` in `~/.claude/settings.json` and `~/.codex/hooks.json`, owned by its own marker in
  `api/hooks/registry.py`. It posts to `POST /capture/hook-context` and prints
  `hookSpecificOutput.additionalContext` (the one shape both harnesses parse) or nothing. It always exits 0,
  never 2 (which erases a prompt), under a 0.9 s client timeout.
- **The note.** `hook_recall` answers engine-free from the derived FTS index. SessionStart gets the primer (Claude Code:
  the short text, `recall.md`). A prompt gets at most three pages it **names**: a whole name or alias, and one word only for a person, project,
  company, tool or place. Each page comes with its summary and at most two current claims with their dates —
  only claims about what the message is about (2026-10-27, below) —
  plus at most one open inbox question — only one the message is ABOUT (the ask gate below), the first in the app's
  order (`question_order`, ruling 70; never the stored priority; ordered only when more than one passes the visibility
  rule, its tables warmed at launch), worded as a statement
  the agent can act on naturally ("if the message already answers it, it is recorded … and not asked"), with a
  pointer to `cicada_check_nudges(mode="list")`. A follow-up never rides a note. The note is ≤ 400 tokens or
  nothing, sent within a hard 300 ms: what of it is finished then (below, *What is ready*).
  **Only for a message someone typed (2026-12-09).** Claude Code runs the prompt hook for text it wrote itself too:
  a background task reporting back arrives as a prompt that carries `<task-notification>`. Its words are an agent's
  report, and the pages they name are ones nobody asked about, so such a prompt gets no note and no vector ask
  (`hook_recall.typed`, reason `not_typed`; the tag set is capture's own `transcript_extract.UNASKED_TAGS`, looked
  for in the first 1,000 characters so a paste that mentions it far down is still a message). Seen in a worker
  session: four of five notes were on such reports, up to 400 tokens each, kept for every later step.
- **The note arrives (ruling 86 (a), 2026-12-01).** On the owner's bank the 300 ms budget timed out on 200 of 203 prompts
  that day (`~/.cicada/logs/recall.log`, reason `timeout`). Measured on a copy (22,000 indexed files): the first prompt
  after half a minute's quiet took ~1.3 s, of which `count(*)` on the passage and claim tables (~210 ms each on a fresh
  connection), the unread-conversation scan (~140 ms), the saved tab groups' `LIKE` scan (~150 ms) and the freshness
  stat-walk (~90 ms). Now: a table's row count is reused (`search_index.row_count`, ten minutes, served whatever its
  age inside a note: it only weighs rarity); the unread and saved scans are kept per index generation; a prompt's note
  serves the index as it is (`search_index.serving_as_is`) and the background worker catches it up and re-warms those
  reads (`warm_reads`), also at launch. Same copy: 25–110 ms after a pause, under 40 ms warm. A conversation captured a
  moment ago can reach the note one message later.
- **Its own process (G149, 2026-12-06).** After that fix the live rate stayed at 97% `timeout` (5,047 of 5,220 prompts
  over six days): a note costs 30–100 ms of Python, but as a thread of the backend it shared one interpreter lock and
  one event loop with the app's polling (about twenty routes every few seconds, some holding the loop for 0.2–5 s), the
  captures and Sleep. On a copy of the owner's bank and home: 60 ms p50 and 0% timeouts on an idle backend, 65% under
  app-like polling with the note's own CPU time still ~60 ms. So the note is built in **the recall process**
  (`api/hook_server.py`), a child the backend starts, restarts with a growing pause, and stops (`hook_worker`): the
  route's own body (`capture.hook_context_answer`, so both doors answer the same), on a unix socket only the person can
  open (`$CICADA_HOME/sockets/hook-recall.sock`, folder 0700, the backend's own token), never a TCP port. The hook asks
  it first and falls back to `POST /capture/hook-context` when the socket is missing or refuses; a hook on another
  machine never looks for it. It exits by itself when its backend is gone. It loads no search model: a prompt's vectors
  (R-H4's order, the topic leg, ruling 86 (d)'s questions) come from the backend's already-loaded model
  (`POST /capture/hook-embed`, the backend's token only, never a load and never a hosted API) within what is left of the
  budget, else the word order stands: they are asked once, when the answer starts, beside the word work, and waited for only while 120 ms are left for the rest of the note (a wait down to 30 ms, while the backend ran at 80% CPU, timed out nearly every note on the owner's Mac after #1233). Every 20 s without a message it reads one light note on a fixed text (no vector, no walk), because the machine pages an idle process out: on the owner's Mac (swap 13.9 of 14.3 GB) it sat at 19 MB resident and the first note after a pause paid ~350 MB of page-ins. It starts no bank walk beside an answer (`search_index.deferring_catch_up`): a
  stale index is caught up once the answer is built. ~280 MB resident on the owner-sized bank.
  `CICADA_HOOK_SERVER=off` runs none (the suite).
- **Long messages (G149, 2026-12-07).** After #1236 the live notes still timed out (9 of 9 in 30 minutes, p50 321 ms):
  the messages were long. On a copy of the owner's bank a 2,500-character message took 680 ms with nothing waiting on
  the process: the unread leg asked one word query per word of the message and parsed up to 12 whole transcripts
  (~330 ms), the open question scored every inbox item against the message (~150 ms), the named pages' claim rows took
  ~140 ms, and a capture between two messages made the next one rescan the unread conversations, the saved tab groups
  and the common name words (each capture writes the index). Now each optional part stops at its own time: the unread
  leg gives up 30 ms before the deadline (`UNREAD_FINISH_S`), no further page is built with less than 80 ms left
  (`PAGES_FINISH_S`, the pages already built go out), the question's pointer is looked for only with 120 ms left
  (`QUESTION_RESERVE_S`); and inside a note those three scans serve their last answer and are renewed after it
  (`search_index.request_catch_up`, then `warm_reads`). With no vector in time, on the copy: notes over 300 ms went from
  16 of 24 to 4 of 32 at 500–6,000 characters, and short messages were never over.
- **Read once (G149, 2026-12-07).** Live after #1239 still 9 of 9 timed out, at 306–310 ms: the note finished just after
  the route stopped waiting. Through the recall process on a copy of the bank, the unread leg's time was nearly all
  parsing transcripts (their frontmatter, the turns sidecar: 2–20 ms each under load, up to 12 a message) and a big
  named page's claim rows took ~140 ms. The recall process lives long, so it keeps both per file and its stat
  (`ask_sources._unread_doc`: the person's own quotable turns, at most 32 M characters, least recently used out;
  `hook_recall._live_claim_rows`: 128 pages) and reads a file again only once it changes; and the note aims
  `HANDOFF_S` (15 ms) before the route's wait ends, the time its answer takes to come back from its thread. Long
  messages (300–4,000 characters) on the copy: 8–9 of 40 timeouts → 0 of 40, p50 270 → 154 ms.
- **What is ready (G149, 2026-12-08).** Live on 7 Dec 17 of 20 long messages still timed out and sent nothing: a long
  message's optional legs run to their own stop times, so its note ends a few ms before the deadline, and on a loaded Mac
  (load 6-12, swap 9-10 GB, a process read back in after a pause) one more step lands past it. Now the note is kept as
  it is built (`hook_recall.Ready`): the pages it names (or the topic lines), then the saved hits, then the unread
  conversation's lines; when the route's wait ends, the last whole part goes out with its own reason, and the session's
  window and asked questions count it as shown. Only with nothing whole is the answer `timeout`.
  The same 40 made-up messages, 66 s apart, on two recall processes over clones of the owner's bank run side by side
  under background QoS (a stand-in for a loaded Mac): a page in the note 11 → 16 of 40 (long messages 7 → 12 of 20),
  `timeout` 15 → 7; on a quiet machine both 23 of 40. Tried and dropped: a keep-warm tick that read the last message
  again instead of the fixed text: under the same load it held the interpreter while the next prompt came and pushed
  notes to 445-513 ms.
- **Rows at once (G149, 2026-12-22).** The page lookup read up to 400 rows one by one, and each row gives Python's
  interpreter lock up: on a made-up bank of the owner's size it took 11 ms alone and 921 ms beside one busy thread (a
  catch-up, another note). It now gets its rows in one step (`search_index.rows_at_once`, as `docs`, `inbox_docs` and
  the topic leg's claims), and the recall process gives the lock over after 0.5 ms, not Python's 5 (`SWITCH_S`): 29 ms.
  The notes say the same (80 of 80 messages). Under a simulated load on the whole process the late answers barely moved
  (68 to 60 of 291, within chance): there the note waits for a core, not for the lock. Of dev's 68, 46 had nothing to
  say on that message in another arm, so `timeout` counts more than notes lost. Tried there with no gain to show, and
  left out: building the pages before the vector comes, and the catch-up done by the backend.
- **What a late note was doing (G149, 2026-12-22).** The ledger said only `late_in: note`. A prompt's row now times the
  parts of that stage (`steps`: `hook_recall.STEPS`, milliseconds; `vector` is counted inside `question` and `topic`
  too), and the row of a note the budget cut off is written when its thread ends (or after 10 s): `late_step`, the part
  running at the cut; `would`, the reason the whole note came to (`no_match`: nothing to say), `would_show`, how many
  pages and conversations it held; `done_ms` and `done_cpu_ms`. Names of steps, enums and numbers, never words.
- **A note's turn on a busy Mac (G149, 2026-12-25).** On 24 December 60 of 498 messages lost a note they would have had,
  and up to 83 more notes were built and then thrown away, in rows that read as sent. What they waited for: (1) *a turn.*
  Its threads ran at the same priority as 40 compilers, so ~100 ms of work took ~900. The recall process now runs every
  thread as work a person waits on (`osproc.for_the_person`, macOS; `hook_server.every_thread_for_the_person`), the
  background ones too, since one of them set aside while it holds the interpreter holds every note. (2) *Each other.*
  40 of the 60 came in groups: 4 to 10 agent sessions written to within a second. The first answer's catch-up of the
  index ran beside the rest; now it waits until no answer is being built for `QUIET_S` (at most `CATCH_UP_WITHIN_S`,
  `hook_server.CatchUp`). (3) *The secret check* (`sensitive_hold.for_agent`, since 23 December): each note listed all
  16,000 conversations by itself. Notes finished together share one look (`_LOOKS`), and only a look that began after a
  note was built may answer for it, so it is as complete as before. **A note is never sent unchecked: no answer in time
  is no note.** (4) *The vector's lookup*, ~45 MB of an index the Mac had dropped from memory: it stops with the wait for
  the vector (`RANKS_RESERVE_S`) and the word order stands. The pages already built are kept before the open question is
  looked for. No limit was raised. A note thrown away says `dropped` in its row, and its pages, question and rule do not
  count as shown.
- **The primer goes out whatever the rest of a session start costs (G274, 2026-12-11).** On one machine 708 of 1,178
  session starts since the hook shipped were answered `timeout` (179 of 191 from 9 December): the note first walked
  the captured conversations for where the last session in that folder stopped, and a late walk lost the primer too.
  The primer (a cached read, 7-9 ms on a copy of that bank, the walk ~120 ms on a quiet machine and 4 s in a cold
  process) is now built first and kept as the note's ready part (`hook_recall.Ready`); past the 800 ms the session
  gets it without the pointer (`continuity: deadline`), and `cicada_continue` still has the pointer. It comes before
  the session registry too, and the recall process reads it once when it starts and while it idles, so the first start
  after an update does not pay for it. The primer is also fitted to what the note leaves it: its header and, when
  there is one, the pointer (`HEADER_RESERVE`, `handshake.POINTER_ROOM`). Fitted to the whole 1,800 it went over with
  them and was swapped for one line, in about 190 of the 470 starts that got a note. `cicada status` and the problem
  report say how the last 7 days' starts went, per agent: how many got the whole note, how many went without the
  pointer, how many got a line with no primer and how many got nothing (`hook_recall.session_starts`, counts from the
  ledger's enums, never the note).
- **The pointer to the last session is kept ready (G274, 2026-12-11).** With the primer safe, the pointer was late in
  every live Claude Code start counted (6 of 6), and before that it or the list of choices had gone out in only 167 of
  1,166. A start looked at every file of `episodes/` (16,267, of which 630 are sessions) and then read the whole
  conversation it named. Walking files the machine remembers takes ~40 ms, but its table of files (263,168) is full on a
  Mac where agents work, and the same walk then took 0.4 s on a quiet disk and 1-2.5 s under load. Now a start lists the
  names and looks only at sessions and new files (`continuity.refresh_index(quick=True)`), checks the head of the one it
  names, never its text (`continuity.pointer`), and leaves writing the index to the recall process, which brings the
  list and both primers up to date while it idles (`hook_recall.keep_start_ready`). Each better note is offered as it is
  ready: the primer; with the pointer from the list as last read (ledger `kept`, its text says "Search incomplete"); with the one just
  looked up; then with the reading sentence, whose counts walk the pages.
  A late start says in the ledger how far it got (2026-12-15): `kept_none` when the list was asked and holds no session
  for that folder (a new worktree: no pointer is the right note, and it is not counted late), `kept_cold` when the
  process holds no list yet (warming up after a restart) or the one it named changed, `deadline` when the primer or the
  registry write took the budget before the list was asked. The note sent late keeps the registry write's status: 36 of
  the 37 late live starts after #1430 said `registry: none`, which hid where they were held up.
- **Where a note's time goes, and nothing that walks the pages inside it (G274, brief start_latency, 2026-12-15).**
  Every live start took over 300 ms, most ran to the full 800, and during a Sleep 38% of prompt notes timed out. Each
  `hook_recall` ledger row now carries a stage clock: whole milliseconds per stage (`queue`, `bank`, `primer`,
  `registry`, `kept`, `walk`, `reading`, `continues`; a prompt's `rule` and `note`), the stage a late note was held in
  (`late_in`) and its thread's CPU (`cpu_ms`). Wall time far above that CPU means the thread was waiting its turn, not
  doing a slow step. Numbers and stage names only. On a copy of the owner's memory and settings it showed the time
  in the reading sentence. With agent reading on, the queue's count judged all 6,182 saved pages again on every
  request (~600 ms with every page already parsed), and the tracked sources due listed the 15,000-page folder twice
  (~70 ms). A caller with a budget now reads the derived count the background run kept
  (`reading_queue._derived_kept`) and never walks for it. The person's own asks are still counted live, from a link
  index read once until its file changes. A count older than a minute, or one from before an agent recorded a read, is
  counted again after the answer. A change of the person's sites is counted at once, as before. The sources due are
  kept the same way (`hook_recall.KEPT_REFRESH`, recounted at once when the person's switches change). Starts that
  arrive together share one walk of the session list (`fresh_flight`), and the recall process readies a start
  (primers, session list, then the counts) before it walks the search index. Before and after, on that copy under a
  real load (Python processes reading the
  pages, a writer editing pages, adding conversations and committing every 15 s): a quiet start 728 → 55 ms (p50);
  under load ~50, 743 → 95 ms (p90 900 → 255); prompts timed out 8 → 1 of 16; six starts at once 840 → 600 ms, with
  none sent unfinished (20 of 24 before). A CPU load alone (load 33, nothing writing) did not slow a start: the
  machine favours a thread that waited. Still open: in the first ~15 s after a restart the session walk takes 500-700
  ms on ~150 ms of CPU. On the copy that is a freshly cloned folder the disk has not read yet; a handoff of the
  interpreter lock every 1 ms and a warm-up that waits for answers did not change it, so neither shipped. The live
  ledger's `walk` against `cpu_ms` says whether a real restart waits the same way.
- **A rule learned while a session runs is said to it once (G274 goal 2, 2026-12-11).** A note an agent writes in one
  conversation reached no session already running: the person said the same rule again eight minutes later. When a note
  that may hold a rule is captured (`agent_memory_notes.ingest`, written within the hour, its line new), its one line is
  kept beside the standing rules (`working_rules.learned`, 48 hours, 0600), and the next prompt of each other session
  carries the newest one it has not heard (`hook_recall.rule_news`), marked as that agent's note. No model and no bank
  walk. Only a note from the person's home folder or from the session's own folder is said: whether another project's
  rule holds everywhere is Sleep's to judge. A rule the person rewords (`cicada rules change`) reaches running sessions
  the same way. It is the first part ready, so it goes out when the page note runs late, and it stays inside the 400
  tokens: with no room it waits for the next message. Which session was told is process-local.
- **One card for a question, on every door (ruling 86 (b), (f), (g), 2026-12-01).** `nudge_card` builds what a nudge
  hands the agent: the question as a person would ask it (`inbox_wording`) and why, when it came up in words ("in
  February", "on 3 Nov") and how long ago, where, the words said there with who said them (never on a door that may not
  quote the person, R-R22), the answers with their keys and Cicada's guess; the id only in the record call.
  `cicada_check_nudges(mode="ask")` and `cicada_recall`'s inbox block (the same thing for apps with no hook) render it
  whole. The prompt note carries its one-line form, read from a card built off the request path (one background worker,
  keyed by the question file's stamp: serving a question with its cause took 0.1–14 s cold on the owner-sized bank); the
  first time a question qualifies the note carries the plain line and the card is ready for the next. **Never nag (f):** a
  question rides a session's notes at most once in 12 hours and a session gets at most three (`hook_recall.ASKED`,
  recorded only when the note reached the session in budget). **Recall leads with a decision (g):** the soonest open
  agent's decision **about the recall's own query** that this conversation has not been shown, once per conversation.
- **A date the person must act by (2026-12-11).** Every contract says to offer a reminder once when one comes up, and to
  make it (`cicada_remind`) only on their yes: ruling 108 stands, the person's word makes a reminder, never an agent's.
- **A decision comes up only on its own topic (ruling 112, 2026-12-11).** Three doors used to hand an agent the soonest
  decision whatever the person was talking about: the primer's Now line, `mode="ask"` and every recall. The line now
  says they wait in the app, never how many (ruling 120: nor how many questions do), and asks for none to be raised; the other two pass a decision only when
  `inbox_ask_gate.decision_relevant` says the topic is its subject: the search model's margin (`question_meaning.MARGIN`),
  else two shared subject words that are a third of the shorter text, Cicada's own name never one. `mode="decisions"` still lists them all when the person asks.
- **Lines about the message, or none (2026-10-27).** A trace showed a city named in a message about a job carrying
  a line about a stranger's company and, in another trace, an unrelated 2025 line; the note took a
  page's newest two claims whatever the message said. Now a claim rides only when it shares two subject words with
  the message beyond its page's own name (`hook_recall._claim_fits`; one when the message has only one), or names
  another page the message names ("<A> works on <B>"). The message's subject is its words minus the hook's stopwords
  and the names it says (`message_subject`); a message that only names the page ("how is alpha going?") keeps the
  newest claims. A page keeps its summary either way: no claim beats an unrelated one. **A common noun is no name:**
  a one-word alias (after stopwords: "the hackathon") whose word is in three or more page names
  (`common_name_words`, from the index, cached ten minutes) names nothing — "hackathon" no longer names one event's
  page in every message about any hackathon.
- **A message that names nothing: the topic note (2026-10-29).** Supermemory's write-up of Claude Code's memory
  scored it down on recall nobody asked for; ours had the same gap — a prompt *about* something with no page name
  got no note. Now, when the message names no page, `hook_recall.topic_lines` adds at most three current claims
  its words find, under its own header ("no page is named in this message; these beliefs share its words") and
  always ending with the pointer to `cicada_recall(query)`. Lexical and engine-free: the message's subject words
  (from its end, stemmed as `text_fold.subject_terms`) weighed by their rarity over the bank's claims (a word in
  more than 2% of them finds nothing); a claim rides only when it holds every rare word up to three of them — in its
  own words, its page's name or its predicate/object — carrying ≥ 40% of the message's rare-word weight, re-checked
  on its folded words. At most two lines per page, newest first among equals; the person's own page counts (what
  they said about themselves is about them); a page the session was just shown steps aside; a page changed on disk
  since the index read it is read again so a closed claim never rides (a stat per page — the person's own page, the
  largest, parsed only when it changed). The stored claim vectors re-order lines only when the embedder is already
  warm, never add one. No inbox question rides a topic note. It starts only with 80 ms of the budget left; ledger
  reason `topic`. Measured: on a labelled synthetic set (`test_hook_topic_recall.py`: 23 topic prompts naming no
  page, 16 everyday coding asks) the needed fact reached the note for 0/23 before and 22/23 after, with 0 unrelated
  lines over 22 notes and 0/16 coding asks given a note; on a read-only copy of the owner's bank (19k claims) 20
  everyday coding asks got the same 2 notes / 3 lines as before (no topic note), 12 personal-topic asks went from 6 to
  8 notes, and the hook's p50 rose 14 → 21 ms with p95 inside the noise (44 → 33 ms). Precision over reach: the
  three-word rule turns down "fix the failing test in the parser" (a claim holding "test" and "parser") and also
  some real hits whose claims say a word differently ("running" vs "runs").
- **What the person sees (2026-11-06).** The note is between Cicada and the agent; the person now gets one line when it
  shaped a message ("◪ Cicada added 1 page to this message: <ids>", `hook_recall.shown_line`, `systemMessage`, Claude
  Code only until Codex's parser is checked). Counts and ids, never the words; never for the session's primer.
- **A conversation waiting for Sleep (G207, 2026-11-06).** The page and topic notes read pages and claims, so the hook
  held nothing from a conversation Sleep had not read. Now `hook_recall._with_unread` adds at most two lines below whatever
  else the note says, inside the same token cap: the person's own turn from an unread conversation
  (`ask_sources.rare_word_turns`), marked "not yet read by Sleep" and quoted as said, never a claim. The bar is strict
  because a wrong line in every message costs more than a missed one: the message's words must be rare (in at most 1% of
  passages), at least two held within 240 characters, covering 60% of the message's rare-word weight, in a turn of at most
  1,500 characters said by the person. Never this session's own conversation, an index-only record or a save with no reason
  (ruling 62). `docs.meta` carries `unread` (`Reader.unread_episodes`), which is why the search schema moved to 10 and every
  index rebuilds once. Ledger reason `unread`. Measured with no model on banks with nothing slept: LongMemEval_S 0 → 16 of 88
  questions with an answer turn in the note, 1 note with none among 17, 0 of 14 abstention questions spoke; LoCoMo 0 → 37 of
  375. Everyday coding asks on clones of two real banks: 0 of 36 got a line (an earlier, looser version got 16 of 36 on the
  bank with 713 unread); p50 45 / p95 62 ms on the largest. Personal-topic reach on a real bank was not measured.
  A line nobody asked for holds a stricter bar than a search (2026-12-22, `ask_sources.may_volunteer`): nothing the
  conversation door leaves out, nothing whose source was deleted, no conversation marked as sensitive, and no turn
  `sensitive_text` finds a value in, since these lines come before Sleep has checked them. Whatever built it, the whole
  note then passes `sensitive_hold.for_agent`, as every tool's answer does (`capture-and-sleep.md`, "What may be sensitive").
  Measured on a clone of a 16,539-conversation memory, 156 notes each way, interleaved: p50 46 to 72 ms, p95 67 to 91 ms,
  the same number of notes sent; most of it is the folder's walk.
  An agent that asks can still see a flagged value in a conversation Sleep has read, until the person removes it, and a
  password of letters only in any conversation.
- **The vectors.** They only re-order pages already named, and only when the on-device embedder is already
  loaded. A hosted embedder is never sent a prompt.
- **Repeats.** A per-session window keeps a page from being re-sent on consecutive turns.
- **The bank.** It reads the bank a capture would write into: the real bank while the demo is open, and
  nothing when there is none.
- **When it is skipped.** `CICADA_RECALL=off` (the person's switch, and every CLI Cicada spawns, which sets it beside
  `CICADA_CAPTURE=off`: Sleep's own model calls never get memory injected) and a Codex sub-agent's prompt. Since
  2026-10-23 `CICADA_CAPTURE=off` alone no longer silences recall — saving a session and reading memory into it are
  different consents, so a test or worker session run with capture off still shows the note. Codex also runs a new
  hook only after the person trusts it at startup.
- **Codex's AGENTS.md (2026-10-23).** Codex attached to the server but given no note never called a Cicada tool. One
  short block between `<!-- cicada:begin … -->` and `<!-- cicada:end -->` in `~/.codex/AGENTS.md` tells it to call
  `cicada_continue()` and `cicada_recall` first (`registry.py agents-md-install`: idempotent, an older block replaced in
  place, the rest of the file byte for byte, unpaired markers never touched; a symlinked `AGENTS.md` — a dotfiles copy —
  is never written through or over: every verb refuses it with the block to paste by hand, the wiring reads `invalid`
  and offers nothing, and `install.sh` warns and goes on). `GET /agents/wiring` reports it as
  Codex's `agents_md` and lists the `agents-md` step in `connect` while it is off or stale (never on a timed-out probe),
  so the Agents page's Connect and `cicada setup` add it — setup runs whatever `connect` lists, even for an agent that
  already reaches Cicada, and the Agents page offers a wired Codex that one step alone (`AgentQuickSetup.actions`);
  `install.sh` adds it with Codex's hooks and `--uninstall` removes it. Codex's SessionEnd
  flush is registered with `--timeout 3` (Codex's cap; it warned on every start at 5).
- **The ledger.** One `hook_recall` ledger row per firing, ids and enums only, filed beside `read`.
- **Waiting reads (G166).** While agent reading is on, a session hears once — at SessionStart, or on its first prompt —
  "N links are waiting in Cicada's reading queue for an agent to read" (`hook_recall.with_reading_note`), and again only
  when more of the person's own asks wait than it was told, or pages of allowed sites grew by ten or more. The derived
  part is counted only when the bank's page cache is warm (a cold cache counts the asks and warms in the background), so
  the hook's 300 ms budget never meets a bank parse. One sentence beside the page note (its 400-token budget is the page note's own), per request,
  never stored, dropped from a captured transcript like every "From Cicada" note.
  **A list that is due is named (G245, track C1):** "Due for a read in the person's own signed-in browser: your X
  Bookmarks" (no verb, so a plural name like "X Bookmarks" and a singular one like "YouTube Watch later" both read right) — a site and a list's name from `reading_queue.lists_due` (never an item, handle or count), said in place of
  counting the list as a link. **Only to a harness that has recorded a list read before** (`saved_lists.readers`, the
  harness name and a time kept beside the lists' status, outside every bank): Cicada has no table of which harness can drive
  a browser and cannot see an agent's tools (ruling 14), so a recorded `cicada_record_saved_list` / `_youtube_list` /
  `_substack_list` read of `read` is the one thing it knows. **Every other harness hears what it always did** — "N links are
  waiting", a due list one of the N — so a list nobody has read yet is never silent and a first read can start from normal
  use (the owner's case: lists on, never read), as well as from the person's own "Check now" or hand-off. A list that
  stays due repeats on a later prompt of the same session only after `READING_SEEN.LIST_REPEAT_S` (15 minutes); a different
  list newly due is said at once; a list that was read or paused is forgotten so the next one counts as new.
- **Remote.** Remote connectors have no hooks.

**Continuity (G110 slice 1a plus 1b A1/A2/B2, owner ruling 2026-10-07).** A session started (`source`
`startup` or `clear`, which the recall hook forwards; a missing or unknown `source` gets no block — fail closed) in the
same folder or hook-observed checkout as an earlier captured session receives a light history pointer inside the SessionStart note,
even before Sleep. Rich working history is read on demand through `cicada_continue` when the person asks.

**Cursor local IDE startup (1b-c, docs checked 2026-10-08).** The small registered adapter in
`harness_integrations.LOCAL` supplies setup/status separately from transcript and engine providers.
The [Cursor hook reference](https://cursor.com/docs/hooks) specifies a user-level v1
`~/.cursor/hooks.json`, flat `sessionStart` command entries and `additional_context` output.
`cursor_registry.py` merges/updates only the parsed Cicada command, preserving other hooks/keys;
uninstall removes only its commands, leaving other configuration and the v1 header intact. Invalid,
oversized (>256KB), symlinked or unknown-version files are untouched and require repair. Source
installation adds the hook when `~/.cursor` already exists and `CICADA_RECALL` is not off; the app
offers it separately under Remembers automatically. Release commands use the stable
`cicada-hook cursor` / `cursor_registry` launcher verbs, not bundle paths. MCP uses its existing
install link or [global MCP config](https://cursor.com/docs/mcp); enabling MCP never implies hook delivery.
`/agents/setup?harness=cursor` also carries a paste-able prompt (2026-10-14) asking Cursor's own agent to add the
same server to `~/.cursor/mcp.json` at `mcpServers.cicada`; it adds MCP only and names no hook, so the startup hook
stays its own click (R-H11).

`api/hooks/cursor.py` is stdlib/run-by-path; for startup it accepts at most 64KB of synthetic-schema-equivalent
input (capture events up to 1 MiB), allowlists `sessionStart`, uses equal stable `conversation_id`/`session_id` (never generation id), and
skips background/remote sessions. A single valid absolute `workspace_roots` entry supplies the cwd;
the user-hook process cwd is `~/.cursor` and is never substituted. Missing/multiple/invalid roots get
only the primer, without a continuity selection or git observation. Optional identity uses the same
bounded D2 observer. The existing authenticated hook-context route/compositor keeps the light
≤240-character pointer inside the whole≤1,800-token note; the hook maps `additionalContext` to
`additional_context` and fails open with `{"continue": true}` alone on empty/error/disabled/unsupported input
(every output carries `continue`, so the capture events never hold a prompt back). HTTP timeout
is0.9s and the config timeout2s. Email (including the environment value), model fields, transcript
pointer and arbitrary extras never leave the hook or enter its logs. Only the existing registry's
ids/hashes/times are recorded; no episode is created. Pass the episode in the hint to
`cicada_continue(session=…)` on demand, including when GUI MCP cwd is unknown.

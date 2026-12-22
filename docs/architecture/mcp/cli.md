<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Skill proposals, clients and the CLI

- **`cicada_propose_skill(action, reason, source?, skill?, agents?)`** — `install` (a GitHub link, `owner/repo[@skill]`
  or an `npx skills add …` line, parsed by `skill_sources.parse`) and `update` **always** become a request the person
  approves on the Skills page, where they see the files first: an agent never installs third-party code through
  Cicada. `on`/`off` (one agent) and `refresh` (a tool's skill text from the tool the person installed) bring in no new
  code, so a harness on the G198 trust list (`page_editors.is_trusted`) applies them at once; any other files a request.
  Requests live in `$CICADA_HOME/skills/requests.json`, not the bank inbox: the inbox is bank files, and nothing a
  skill does is written into a bank. The reply tells the agent to mention it in one line.
- **`cicada_create_skill(skill, description, body, reason?)`** — an agent's SKILL.md for a workflow (G112), held in
  `$CICADA_HOME/skills/drafts/<name>/` with its author and session; it reaches an agent's folder only when the person
  publishes it, choosing agents (`POST /skills/drafts/{name}/publish`). Another agent's draft of the same name is refused.

The person's side is the CLI's app rows (`cicada skills check|add|install|update|update-all|on|off|refresh|remove|
publish`), all person-only (`require_person`) and all through the backend's routes (`api.md`); `skills add` shows the
preview and installs only with `--yes`.

**Cicada's own skill, generated and placed (`cicada skill`, G76, owner 2026-12-05 after `rex skill`).**
`cicada skill status|setup|remove|show` (`agent_skill`, app rows with `via="local"`: in this process, opening no
memory, reading this shell's `CLAUDE_CONFIG_DIR` / `CODEX_HOME`).
- **The text is generated.** Root `SKILL.md` is a template: hand-written traversal notes plus three marked blocks
  rewritten from the code: the contract (`handshake.contract()`, what every local MCP client gets on connect), every
  MCP tool with what it takes and its command (from `cli_map`, itself held to the stdio schema by `test_cli_map`),
  and the command-line section (`cli_map.skill_block`). `show` prints the rendered text; `setup`, the refresh and the
  Skills page's install of `cicada` (`skill_store.own_bundle`) all write it, so no stale file reaches an agent.
  `test_agent_skill` fails when the committed `SKILL.md` or the plugin's copy differs from the render, and checks the
  tool index against `TOOLS` directly. Regenerate with `agent_skill.write_committed()`.
- **Where it goes.** Each agent on this machine (`skill_folders.AGENTS`) gets it in one folder it reads: one already
  holding Cicada's copy, else the shared `~/.agents/skills` when it reads that, else its own; a folder is written
  once. No agent found: the shared folder alone. Claude Code with the Cicada plugin on gets no copy, and a copy Cicada
  wrote there is taken out (never both, never neither). A `cicada` skill with no Cicada marker is a conflict, left
  alone unless `--force`, which sets it aside in `removed/` (never deleted); a pre-marker `install.sh --skill` copy
  carries the generated block and counts as Cicada's. `remove` takes out only Cicada's copies, keeping a folder an
  agent not named still reads. Every write is `skill_store`'s (`place_own`, `take_out_own`, its lock).
- **Hooks are read, not written.** `status` gives each agent's capture-hook state (the Agents page's reads);
  `setup` names where to turn an off hook on. Registering a hook stays Connect, `cicada setup`, `cicada connect` (an agent's own) and install.sh.
- **The person's.** `setup` and `remove` refuse from an agent's shell (`--dry-run` does not). **Updates:** the
  backend's start runs `agent_skill.refresh_at_start`: every copy carrying Cicada's marker whose text differs from
  this version's is rewritten; nothing is added and nothing else touched.

**This computer's backend runs a session's calls (G181, Neon's R1, 2026-12-09).** Every agent session spawns its own
stdio server, and one that loaded the bank's indexes held 300 to 550 MB (29 sessions held 11.4 GB on 9 Dec). The stdio
server now starts small (the tool bodies' modules are lazy modules, run only if a call runs here) and sends each call to
this computer's own backend through the tool door (`POST /tools/call`, the same bodies, the session's state riding
along), **only when that backend is proven to serve the same memory**: its `/healthz`, asked with this computer's token,
names this process's memory root and active bank by path (`realpath`), and the bank's id. A copy of the root (a bench, a
verify run, a clone: the same `banks.yaml` ids) is another path, so it stays in its own process even when the person's
backend answers on the same port; an id overlap is never enough (the split-brain class). Each call also names its bank
and the bank's id (`X-Cicada-Bank`, `X-Cicada-Bank-Id`, `bank_binding`), so a bank switch after the probe is refused
before anything runs, and the call is asked again. The probe holds 30 s (`PROXY_TRUST_S`).
- **Anything short of proof runs here, as before**: no backend, no token, another root or bank, a refusal, or
  `CICADA_MCP_IN_PROCESS=1`. A relayed turn (`cicada_capture_turns`) follows the same proof; unproven, its words are
  written here and Sleep's own sync covers them.
- **A backend that does not answer** (the 100% CPU hang): a read waits `PROXY_READ_TIMEOUT_S` (15 s), then runs here at
  once; a call that never went out runs here; a write that went out and was not answered may have run there, so it is
  never run twice: the agent is told it may have been saved (`tool_client.TIMED_OUT_WRITE_TEXT`). After any of these,
  calls run here for `PROXY_PAUSE_S` (60 s) before the backend is asked again. A slow read (`tool_client.SLOW_TOOLS`:
  Ask's model, a git job) keeps its own timeout and is never run twice either.
- **What the stdio process did itself is the door's now**: the handshake record and the primer (built there, cut for
  `initialize` there: `options.for_initialize`), the sighting (`agent_seen`: the door stamps a call `tool`, and the
  primer asked at `initialize` `mcp`, a connect, never a call), the write's harness, session and G118 call id (the
  caller block), and `agent_commits.setting_apart`. The schema check stays here, before anything is sent
  (`tool_contract.check`), so both doors check once.

**A client of a server on another machine (G181 phase 2, owner rulings 1–3, 2026-10-16).** With `CICADA_API_BASE`
set (the address the person's own overlay gives the server: `https` for any host, plain `http` only to a loopback
tunnel; `runtime_layout.api_base`), this machine holds no bank. Unset, every door behaves exactly as before.

- **The stdio MCP server** never touches a local bank: every tool goes to `POST /tools/call` (`tool_client` →
  `api/routers/tools.py` → `tool_door`) with the device's token, the caller's G48 identity and client name, and the
  stdio process's per-session state (skipped inbox ids, the once-per-conversation now-view, the revisions
  `cicada_pending` listed), which comes back updated. The primer on `initialize` is built on the server. The server runs
  the **same body** a stdio process on the server would (`tool_door.DISPATCH` mirrors `handle_tool` argument for
  argument; tool names come from `cli_map`, and a test pins the two sets equal). The door runs no `tool_contract.check` of its own and
  advertises no schema: the stdio server checks a call against its `tools/list` before it sends it, the command line
  types every argument through `cli_map`, and a replica forwards a call checked where it was made, so G199's "checked
  once" holds (`test_tool_door_arguments.py`, crucial). Two things stay on the client: a
  picture, screenshot or specimen the agent names by path is read there (`mcp_tools._design_read_file`'s identity rule)
  and sent as base64 — a door call never opens a path a client names (`ToolContext.local_files=False`); and
  `cicada_repo_context`'s git probe runs where the repository is (the door answers only the page's declared repos).
- **A device counts as local (owner ruling 3).** A door call is not a remote connector (`connector_id` stays None), so a
  harness on the G198 trust list (Claude Code by default) edits a page at once, exactly as on one machine; an agent's
  claims keep G71's derivation. The server knows a call came through a per-device token because `auth.require_token`
  looked the bearer up in `device_tokens` and set `request.state.device` — nothing a client says can claim one — and the
  device's id is recorded as `device:` on what it writes (episodes, captured sessions). The G135 connector (its own
  listener and tokens) and the `agent` author stay off the list.
- **The `cicada` command** on a client resolves no root and opens no bank. Its pin is the server's active bank — name
  and `id` from one authenticated `GET /banks`, cross-checked with `/healthz`'s `bankId` (`cli_app.client_probe`) — and
  every mutating request names both (`X-Cicada-Bank`, `X-Cicada-Bank-Id`; `bank_binding` refuses either mismatch, 409
  `bank_mismatch`). The tool mirrors (`recall`, `get`, `project`, `continue`, `save`, `handshake`, `timeline`,
  `skills list|propose|create`) run through the door's command-line surface (`read_surface="cli"`, the exposed tools
  only, `mcp_only` rows refused); every `backend` row goes to its route as before; `bank list` reads `GET /banks`; a
  command that reads the memory folder in-process (`page list|history`, `graph`, `find`, `inbox all`, `sleep history`,
  `feed list`, a platform export's import) refuses `on_server` (exit 1). With the server unreachable every command but
  `status` refuses `backend_down` (exit 6); a refused token is `unauthorized`.
- **Devices** (`cicada device add <name>|list|revoke <id>`, person-only, `via="backend"`, run on the server): the
  token is printed once; only its hash is kept (`api.md`, "Device tokens"). `cicada device pair [--url <address>]`
  (G212) draws a QR in the terminal, with the address and the one-time code each alone on a line to copy, a local
  time and what the device may do, all within 50 columns (`api/cli_pair.py`, 2026-12-11; `cicada setup` shows the
  same); `--json` keeps the machine's answer, its `text` included (`api.md`, "Pairing a device"). A write that finds
  the backend too busy to answer within 25 s says so in those words (the code stays `root_unverified`).
- **`cicada ui`** (G187, person-only, `via="backend"`): prints the web UI's address (`<backend>/ui/`), never with the
  code in it (ruling 32), and a one-time code for a full device to type there (`headless.md`, "the web UI"). It opens
  nothing itself: no Cicada module starts a browser.
- **Agents on the HTTP agent API** (`cicada agent add <name> [--scope …] [--days 7|30|90] [--url <address>]|list|revoke
  <id>`, G213, person-only, `via="backend"`): prints the paragraph to give the agent, token inside, once (`api.md`,
  "The agent API").
- **`cicada connect`** (G76, 2026-12-22; `via="backend"`, `api/cli_connect.py`): the agent whose shell runs it
  connects itself. It is the one command that wires an agent and is not person-only, because it does neither thing the
  rule is for: it makes no credential, and it sends only GETs, so nothing is recorded as the person's. The agent is read
  from the shell (`CLAUDECODE`, Codex's variables, `GEMINI_CLI`, `CURSOR_AGENT`, or a session identity); naming another
  one is refused, and so is naming Claude Code, Codex or Gemini CLI from a shell that is not theirs. Without `--yes` it
  prints the commands and the files they change and runs nothing; `--yes` is the agent's word that the person agreed. It
  runs that agent's own `connect` steps and capture flushes from `GET /agents/wiring` (Gemini CLI's from `GET
  /agents/setup`), hands back the words when only the agent can write its settings (Cursor's MCP file, OpenCode), asks
  the backend again before it says "connected", and ends with what is left for the person. The startup note stays the
  person's click (R-H11). On a client of a server it refuses `on_server`. For a NEW memory (no page but its owner's,
  nothing saved) it writes `$CICADA_HOME/setup.json`, `{"made_by": <agent>, "at": <time>}`, once: the app reads it to
  open that memory and say who made it.
- **`cicada setup`** (G213, owner 2026-10-22; person-only, `via="backend"`, `api/cli_setup.py`): finds the server
  (`/healthz`), the agents on this machine and whether each reaches Cicada (`GET /agents/wiring`), and a way in from
  outside (`GET /remote/status`, detection only), prints a checklist, then asks before each step — run an agent's
  `connect` commands exactly as shown (`display == shlex.join(argv)`, else never run), pair a device (a code, its QR
  payload, a wait with a spinner), make an agent token and print its paragraph. Without a terminal it asks nothing and
  reports, unless `--pair` / `--agent <name>` name a step (`--url` gives the address). `rich` and `questionary` are
  imported by this command only; without them it prints the same steps plainly. It fetches nothing and starts no
  tunnel.

**The CLI (G180, TODO ruling 21; plan revision 3, build unit 1, 2026-10-07).** `cicada` is a second, thin door onto the
same bodies as the MCP server, for agents with a shell: they run a command and read `--help` only when they need it,
instead of loading every tool schema up front. The MCP stays for clients without a shell, and stays registered beside
the CLI.

- **Entry point.** `python -P -m api.cli` (`api/cli.py`). A developer checkout runs it through `scripts/cicada`, which
  follows its own symlink chain back to the checkout, runs the checkout's venv and passes `CICADA_CHECKOUT`. It is never
  a venv console script (G88). The release launcher in `~/.cicada/bin` and the Settings button that links
  `~/.local/bin/cicada` are later units.
- **In-process, like stdio MCP.** It calls `mcp_tools` bodies with a `ToolContext` whose `read_surface` is `cli` (read
  ledger rows say `cli-recall`) and whose `available` is the set of MCP tools the CLI exposes
  (`cli_map.exposed_tools()`). A reply therefore never names an action the command line lacks.
- **One bootstrap, before any service import.** In order:
  - The caller's folder is recorded and is never used to find configuration.
  - `LITELLM_MODE=PRODUCTION` is forced, so litellm's import-time `load_dotenv` stays off, and with it
    `LITELLM_LOCAL_MODEL_COST_MAP=True` (`api.pin_litellm`, `network.md`). Both are forced again after every overlay: no
    config file can set them, or the root keys.
  - The memory root is resolved as **one field**: caller `CICADA_MEMORY_PATH` > caller `CICADA_MEMORY_ROOT` > a
    developer checkout's `api/.env` PATH > ROOT > `~/cicada/memory`. The checkout file's other keys are overlaid (the
    file wins, as in the app-spawned dev backend).
  - The root is canonicalised once (`realpath`) and published as the only root in the environment.
  - `api.config.disable_dotenv()` then makes every `Settings` read **no** `.env` file, so neither a project's `.env` in
    the cwd nor one in `CICADA_HOME` can steer it. (Elsewhere — the backend, the MCP server, the hooks — `Settings`
    reads only the checkout's own `api/.env`, found from the package's folder, never the cwd; `api.md`, "The settings
    file".)
  - Provider keys load from `secrets.env` as the backend's lifespan loads them.
  - The active bank is pinned once (`bank_registry.pin_request_bank`) in a context every command runs in. The settings
    root is asserted equal to the pinned root, so `get_settings().memory_path` answers the pin through a mid-command bank
    switch.
- **Cross-check, not authority.** `GET /healthz` (1 s, no proxy) gives one of the states below. The memory is compared
  by **identity** (G181 phase 2, ruling 21a amended 2026-10-16): the pinned bank's `id` from `banks.yaml` among the
  backend's `bankIds`; only when either side has no id yet (an older backend, a registry not yet given ids) is
  `memoryRoot` compared after `realpath`. A path means nothing across machines or containers; an id does. (A memory
  folder copied by hand keeps its ids, so a copy and its original look like one memory — `duplicate_bank` mints new
  ones.) The states:
  - `confirmed`;
  - `mismatch`: reads proceed with `warnings: ["root_mismatch"]`, and writes will refuse;
  - `backend_down`: connection refused, and the bootstrap above is the authority;
  - `unverified`: a timeout or an error answer, with a `root_unverified` warning.
- **`--bank NAME`** (or `CICADA_BANK`) asserts the active bank, compared exactly. It never selects another bank. A
  mismatch exits 3 before anything is read.
- **Output contract.** Text by default. `--json` / `--format json` (before or after the subcommand) prints exactly one
  envelope, `{schema: "cicada.cli/1", command, ok, code, bank, data, text, warnings, version}`, and nothing else on
  either stream. Library output is sent to `/dev/null` at the descriptor level while the command runs.
  - Exit codes: 0 ok, 1 refused, 2 usage (unknown or abbreviated flags are rejected, never ignored), 3 bank/root
    mismatch, 4 demo bank, 5 sandbox denied (also a permission denial during bootstrap), 6 the app's backend is not
    running or did not answer (only for a command that acts on it), 70 internal or bootstrap. The outcome types live
    in `api/cli_types.py`, shared by `api/cli.py` (run as `__main__`) and `api/cli_app.py`.
  - Dates (2026-12-22): on a terminal, text says a day as a person would ("May 17th", "today
    14:02"; `day_words.for_terminal`, in `cli._emit` alone). A pipe, a file and `--json` get the exact text, byte for
    byte, and so does a command that prints a stored text or an agent's instructions (`_AS_STORED`: `get`, `continue`,
    `handshake`).
  - Help with JSON selected is an envelope too: `command: "help"`, `data: {topic}`, with the usage text in `text`.
  - An internal error carries the exception's class name only, never its message.
  - The envelope is additive-only within `cicada.cli/1`.
- **Names: one tested table** (`api/services/cli_map.py`). Every stdio tool has exactly one row, a short grouped command
  (`recall`, `get`, `claim add`, `inbox resolve`, …) with each schema property mapped once to a positional (required) or
  a flag (optional), and kinds that match the schema. CLI-only options (`get --from`) are catalogued apart.
  - `test_cli_map.py` checks the table against `TOOLS`. The parser, `--help` and `cicada commands` are generated from
    it.
  - MCP tool names keep their `cicada_` prefix. Grouping them is the lean-MCP slice, with the old names kept as aliases.
  - No row takes a tool name: there is no generic dispatcher.
- **Commands (slice 1: units 1 and 2).**
  - `recall <query>`: the MCP body's text.
    - `data` is the generated hints payload the body returns beside its text (`mcp_tools.Reply`, a `str` subclass
      carrying `code` and `data`, so stdio and remote send the same bytes). It is never parsed out of the text, where a
      memory's own words may contain a `cicada-hints` fence.
    - An empty graph (no entity page at all, whether or not `entities/` was scaffolded) is a refusal: `ok: false`,
      `code: empty_graph`, exit 1, typed at the body's return site. The root cross-check's warnings ride along, in the
      envelope and on stderr in text mode. No match in a populated graph is still a success.
    - A missing vector index adds `warnings: ["degraded:vector"]`.
  - `status`: root path, source and verification; bank name, path and demo flag; the unconsolidated count; backend
    version and `writing`; the vector index state; distribution; the caller's folder.
  - `commands`: the full table in `data.commands`, with `exposed` per row.
  - `import <path> [--preview] [--include-history] [--no-wait]` (CLI-only, 2026-10-09; one command for two kinds
    of export, an app row: `via="both"`, person-only except `--preview`). The path is sniffed in the backend's own
    order: a file the intake's chat reader (`intake.parse_export`) finds conversations in is a **chat export** and goes
    to the backend's intake like the app's drop (`cli_app.import_chat_export`: `/intake/sniff` for `--preview`,
    `/intake/import`, `/intake/jobs/{id}` until done, `--no-wait` returns once queued; the confirmed-root rule below).
    Anything else, a folder included, is a **platform's data export** — a `.zip`, an
    unzipped folder or one file — read by the command line itself (the backend never opens a path), parsed by the
    upload's own reader (`saved_exports` / `media_ingestor.parse_upload`) and written by `media_ingestor.ingest_chunked`
    into the pinned bank, deduped on `url_index` against every channel. Demo bank exit 4; a mismatched backend root
    exit 3; a file that is no export `not_an_export`, exit 1; `--preview` writes nothing and reports
    `data: {source, platform, total, collections}`. See `capture-and-sleep.md`, "Platform data exports".
  - `get <entity>`: `cicada_recall_detail`'s page, verbatim, with `data: {entity_id, type, status, from, count,
    total_lines}` (over the budget it comes in parts, as for the tool; a bounded read below slices the whole page).
    - Bounded reads: `--from N` / `--count N` / `--line-numbers`, or the shorthand `ENTITY:START[:END]` (lines START
      to END, 1-based).
    - The argument is read **literally first**: a display name or legacy stem containing a colon (`Alpha: Beta`)
      always reaches its page, and the shorthand is tried only when the literal finds nothing.
    - A bad range is exit 2. An unknown entity is `not_found`, exit 1.
  - `project <project> [--since --tz]`: `cicada_project`'s body. Its "open a page" action is spelled
    `cicada get <entity-id>` (`project_text.render(detail_call=…)`), and progress and backlog actions are gated off.
    No project, a dropped project, or a page that is not a project is `not_found`, exit 1.
  - `continue [--session --before]`: G110's on-demand working-context read, one body shared with
    `cicada_continue` (`api/services/local_tools.continue_text`, never imported by `api/remote`).
    - The same selection and current-conversation rules apply. The folder is the harness's project dir, else the
      caller's working folder. The caller's own `(harness, session id)` is always passed, either part possibly unknown: `continue_text` requires it, so a no-argument read always applies #229's current-conversation rules (exact match, else the newest session's lineage and chronology), with nothing minted or stored.
    - Every follow-up read it prints is spelled through `continuity.Spelling` (`cicada continue --session …
      --before …`, shell-quoted) and runs as printed. The MCP keeps its literal calls by default.
  - `save <text|-> [--title]`: the one write. It is Awake capture through `cicada_save_episode`'s own body: scrub, dedup
    by hash, `episode_lock`, atomic create, demo refusal (exit 4), into the pinned bank.
    - Like every Awake capture it takes **no** write admission (capture is allowed while Sleep runs;
      `write_admission`).
    - A backend that serves another memory root refuses it, exit 3, nothing written. An unverified backend saves with
      a warning.
    - Provenance comes from the harness (`session_identity.cli_identity`, never minted, ruling 21):
      `session_id`/`harness` only when given, `project_dir` the folder above, `source: cli` (with `origin: mcp`, G9's
      closed vocabulary), default title `Agent note`. A shell only a harness's own variables mark (Codex's sandbox,
      `cli_app.agent_shell`) records that harness too — one caller identity (`cli_app.caller`) for the local path and
      a client machine's door, so a client's `cicada save` names the same harness. A shell stamped `codex` is therefore
      on the G198 trust list (Codex by default): its CLI page edits write at once rather than proposing. **Ruling 50:** a save from an agent's shell (a harness or
      session on record) is the agent's words, like every `cicada_save_episode` note over stdio or the remote
      connector (`authorship.agent_saved`, `storage.md`); one from the person's own terminal stays theirs.
    - With no session id the reply says so (`warnings: ["no_session"]`). A duplicate is `ok: true, code: duplicate`.
      A read-only bank is exit 5.
  - `handshake`: `handshake.build_cli`, a primer like the remote one that names only the commands the CLI holds,
    spelled from `cli_map.spell`. It sits within the same ≤1,800-token aim, is built per call (never cached), and its
    ledger row has `delivery: "cli"`.
- **`timeline [--since]`** is exposed too: `cicada_timeline`'s body, read-only, gated by nothing a reply names.
- **The app's commands (G180 parity, 2026-10-09; `api/cli_app.py`).** What the app does, from a shell. Each is a
  CLI-only row in `cli_map` (`app=True`, no MCP tool, so `exposed_tools()` and every reply's gating are unchanged)
  with `via` saying where it runs:
  - `via="bank"` — read in process from the one bootstrap, like every read (ruling 21), so it works with the backend
    down: `page list [--type --status]` and `graph` (`graph_builder`, pages only), `page history <entity>`
    (`git_service.get_entity_history`), `find <query> [--kind --limit]` (`search_service.search`, every kind unless
    `--kind`), `inbox all [--kind]` (`inbox_service.load_inbox`: every kind, deferred hidden), `sleep history`,
    `feed list`, `bank list`, `coverage pictures|sources|saves [--ids --archived]` (`coverage_report`, vision items 1-2,
    2026-10-28: counts and enums, a few page ids per bucket only with `--ids`; `saves` is G260 S1's per-origin picture
    coverage).
  - `via="backend"` — the running backend's own routes with the token, because the state is the backend's: `sleep
    status|start [--continue]|stop|end|schedule [--mode --at --every]|engine [--mode --model]|options [--batch-size
    --continue-after-reset --reserve]`, `index status|rebuild|use <model>|install [--model]`, `feed add|remove|poll`, `saved tiles <manifest>` (G260 S1:
    the files the agent wrote, read here, posted to `POST /sources/saved/tiles`),
    `connector list|connect <id>|disconnect <id>|sync <id>` (ruling 47 tier 2: `connect` reads the token from standard
    input only — a hidden prompt in a terminal — never an argument, and the backend checks it before saving; the
    three that act are the person's, refused from an agent's shell),
    `import`'s chat-export branch (above), `settings
    owner [--name --handle --email]`, `engine list`, `page decay <entity> <class>`, `inbox answer <id> [--option
    --answer --defer --days --reject]`, `picture set <entity> <file>|initials|clear`, `bank use|create|rename|delete`.
    The CLI never starts a second Sleep, never writes state the backend holds (the scheduler, the run, the engine
    choice, a re-embed). Every mutating request names the pinned bank in `X-Cicada-Bank` (bank CRUD excepted), so a
    switch mid-command is refused by the backend (exit 3). With the bootstrap's probe at `backend_down` it refuses
    before sending (`backend_down`, exit 6); `mismatch` refuses (exit 3). **A write (any non-GET, bank CRUD included)
    is sent only to a backend that confirmed this command's memory root:** the backend checks the bank's *name*, and a
    fresh root's bank is `default` too, so an `unverified` probe (a slow `/healthz`, an error answer, no `memoryRoot`)
    is asked once more with a 5 s timeout and, unless that confirms, the write refuses (`root_unverified`, exit 3,
    `warnings: ["root_unverified"]` kept on the envelope). A read from an unverified backend proceeds with the
    warning. A 409 maps by its `code` (`sleep_writing`, `bank_mismatch`), `demo_guard.REFUSAL` as its detail is
    `demo_bank` (exit 4), any other 409 `refused`; 404 `not_found`, 413 `refused` with the server's sentence (the CLI
    does not shrink a picture), 400/422 usage with the backend's sentence, 401/403 `unauthorized`, 5xx
    `backend_error` (70). A schedule, engine, options or owner change reads the current value and sends it back
    merged. `index install` with no model named and none recommended refuses without sending; an `import` job still
    running when the wait ends is `backend_timeout` (exit 6), never "Imported".
  - **Person-only rows** (`person=True`) act as the person: a page or picture write the backend commits as
    `Cicada-Author: user`, an inbox answer, a run on the person's engine, a schedule change, a search-model switch or
    download (only on the person's command), a feed fetch, an import, a bank switch, rename or trash. They refuse
    (`person_only`, exit 1, nothing sent but reads) from an agent's shell (`cli_app.agent_shell`): one where
    `session_identity.cli_identity()` names a session or a harness, or that carries `CODEX_THREAD_ID`,
    `CODEX_SESSION_ID` or `CODEX_SANDBOX` (set by Codex in the commands it runs). An agent's write carries the agent's
    provenance, never the person's. The rule is a guard, not a lock.
  - `import` refuses any path that resolves under `~/.claude`, file or folder, on both branches (transcripts are
    captured by the Stop hook only). `picture set` uploads as-is; the app's shrink to 512 px is not done here, the
    server's bound applies.
  - `cicada commands` lists them apart, marked *needs the app's backend* / *the person only*; `catalog()` adds
    `via` and `person` to each entry (additive). The skill's table keeps to the agent commands and names `cicada
    commands`.
- **Spelling.** Generated actions (recall's hints, the state cursor, project's page action, continue's reads, the
  primer) are spelled by `cli_map.spell(tool, **values)` from the table, with every concrete value shell-quoted. A test
  parses each printed command back through the real parser. Memory's own text is never respelled.
- **Identity.** `api/services/session_identity.py` parses `CLAUDE_CODE_SESSION_ID` (strict UUID, `CLAUDE_PROJECT_DIR`)
  then `CICADA_SESSION_ID`/`CICADA_SESSION_HARNESS`. `stdio_identity` is G48's minting policy, re-exported by
  `mcp/server.py` as `resolve_session_identity`. `cli_identity` never mints and keeps a harness named without an id.
- **Gating.** `_hints_block` has a `can_open_hub` argument and names no action when the caller holds neither the detail
  tool nor the hub tool. Recall drops the state cursor's `refresh_with` when the caller lacks `cicada_handshake`.
  `render_question` (`can_answer`) drops `skip=true if unanswered` for a caller without `cicada_resolve_inbox`, and
  keeps the question and its choices. A remote connection keeps its current rendering until the G135 owner decides. Stdio holds
  every tool, and remote always holds the handshake and holds the hub tool whenever it holds recall, so both are
  byte-identical. Memory's own text is returned untouched (a page quoting a tool name or command-looking code stays as
  written).
- **Packaging (unit 3).**
  - A release's inner launcher `bin/cicada` comes from `scripts/release/write-launchers.sh`, which
    `build-backend.sh` calls. It sources `cicada-env`, then runs `exec "$CICADA_PYTHON" -P -m api.cli "$@"` with no
    `cd`, so the caller's folder is kept.
  - The app's `LauncherInstaller` writes the stable `~/.cicada/bin/cicada` beside the other four.
    `runtime_layout.LAUNCHERS` and `CicadaRuntime.launcherNames` list it.
  - A developer checkout has `scripts/cicada`. `make cli` / `./install.sh --cli` (`scripts/install-cli.sh`) link
    `~/.local/bin/cicada` to it.
  - The app's the Agents page *Install the command-line tool* (General until the Hyrum audit's B11) links `~/.local/bin/cicada` to the runtime's own
    launcher (`app.md`). The script and the button share the never-replace rules.
  - A Swift end-to-end test runs outer shim → inner launcher → CLI in a synthetic bundle: caller's folder kept, a
    moved app exits 127 with the repair sentence, and the next rewrite works.
- **The usage skill.** `SKILL.md`'s *From a shell* block sits between `cicada-cli:begin/end` markers and is generated
  by `cli_map.skill_block()` (`agent_skill.write_committed()` rewrites it with the other generated blocks and copies it to the plugin; a test fails on drift).
  - It teaches the exposed short commands, `--json` and the envelope, the exit codes, session grouping, what is
    MCP-only, and the fallback `"${CICADA_HOME:-$HOME/.cicada}/bin/cicada"`.
  - Every command in it parses with the real parser (R12 for the CLI half). The retained MCP instructions are checked
    against the MCP schemas (R12 for the MCP half).
  - `handshake.build_cli`'s prelude names the same fallback, and stays within 1,800 tokens.
- **Not yet built:** the overhead and latency measurement (T9). Its later slices are in the G180 row.

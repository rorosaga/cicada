<!-- Part of ../headless.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Windows, and what is decided but not built

## Windows (G187, in progress)

Native Windows, not WSL. The backend, the CLI, the MCP server and the hooks are being made to run there in slices;
the Mac app does not run there and a web UI served by the backend replaces it (decided 2026-12-08; chat, search and
pages built 2026-12-09, and a Tauri shell around it, both below). Windows is tested on a GitHub `windows-latest` runner
only.

**Built: the web UI (`/ui`, `api/web/`, `routers/web_ui`).** Chat, search and pages in a browser, for any machine
without the Mac app: Windows, a Linux server, or a browser on the person's tailnet through their own serve. Plain files
with no build step (ES modules and one stylesheet, no dependency), under `api/` so every install carries them (the
Homebrew formula ships `api/`). It is a client of the same routes the Mac app calls: `POST /ask`, `GET /search`,
`GET /entities/{id}` (its `blocks` in the server's order, DR-78; citation markers at their code-point offsets, DR-80)
and `/entities/{id}/context` for the names of the pages it links.

- **What is open, what is not.** `GET /ui/` and its files need no token (`auth._OpenPaths`): they are code and hold
  nothing of the memory. Only a file under `api/web/` with an allowlisted suffix is served; `test/`, hidden names and
  anything that leaves the folder are a 404. Every route the page reads still needs a token.
- **Reach.** A content security policy lets the page talk to this origin only (`default-src 'none'`, `connect-src
  'self'`, no inline script, never framed, no referrer). The page loads nothing from outside: no font, no script, no
  picture (a page's picture is fetched with the token and shown as a `blob:` URL). The backend still binds 127.0.0.1.
- **Pairing (ruling 32).** `cicada ui` makes a one-time code (`POST /devices/pairing`, kind `full`), prints the
  address and the code (it opens nothing: no Cicada module starts a browser); the person opens the address and types
  the code. The page trades it at
  `POST /pair` with `browser: true` for its own device token, kept in that browser's storage for this origin. The
  device row is marked `browser` (wire: `browser`, icon `globe`): it lists in Devices like any other and `cicada
  device revoke` ends it, and the page then asks for a code again. A browser reaches the API only, so its pairing
  opens no home-network door (`sync_net._door_wanted` passes over it; ruling 51f's door is for devices that send
  captures or keep a copy).
- **Tests.** `test_web_ui.py` (routes, policy, pairing, the door), `api/web/test/markdown.test.mjs` (`node --test`:
  the renderer escapes every tag, links only web and mail, wikilinks as names; `graphdata.test.mjs`, the graph's
  payload), and `api/web/test/smoke.py`: a scratch backend on a synthetic bank, then a headless browser pairs by code,
  searches, opens a page, follows a link, opens the graph and clicks a node, and asks,
  saving light and dark shots. CI's `web-ui-windows` job runs all three on `windows-latest` in Edge and keeps the shots
  as an artifact.
- **The graph (`#/graph`, `views/graph.js`).** The Mac app's own `graph.js` and d3, never a second graph, so d3-force
  and every custom force (each scaled by alpha) are the app's. `GET /ui/graph/<graph.js|d3.v7.min.js>` serves them
  from `api/web/graph/` where an install packaged them (the Homebrew formula and the release backend copy them in; the
  folder is ignored in git) and otherwise from `app/CicadaApp/Sources/CicadaApp/Resources/graph/` in the checkout (a
  git install, as on Windows). They run in `graph.html`, the one page that may be framed, and only by this origin
  (`frame-ancestors 'self'`; the page allows `frame-src 'self'`). `graph-bridge.js` stands in for WebKit's message
  handler there, so graph.js posts what it posts in the app, and the view answers through the same functions the app
  calls: `updateGraph` with the payload `GraphViewModel.encode` builds (`graphdata.js`, from `GET /graph`),
  `applyFilters` with the app's default filter, `setTheme`, `setSelectedNode`, `revealNode`, `setFocus`. A node's click
  opens its page beside the canvas (`#/graph/<id>`, at least 360 px, DR-27), swapped in place by the next (DR-29);
  Esc or Close shuts it (DR-28), and the canvas keeps its layout throughout. Not yet: source marks on list bubbles and
  page logos (the app sends them as data URLs it fetched), the filter bar, and live refresh after a Sleep.
- **Questions (`#/inbox`, `views/inbox.js`).** Cicada's questions in a sentence, in the served order, each with the
  one-tap answers the server works out (`GET /inbox/catchup/queue`, the Mac's and the phone's words), sent through
  `POST /inbox/{id}/resolve`. A tap is held five seconds with Undo, then sent; leaving the view sends it at once.
  Other… takes the person's own words where the question allows them. Nothing guesses an answer.
- **Sources (`#/sources`, `views/sources.js`).** The services read through their own sign-in (`/sources/connectors`):
  Connected first, with Read now and Disconnect (a second click confirms; what was read stays). A sign-in connector
  is one click: its consent opens in the person's own browser (in the shell, the opener plugin) and the backend's own
  callback finishes it, while the row waits for it. A token connector's fields open under its row. One that needs
  the app (`appSignIn`, `clientNeeded`) says it connects from the Mac app for now. No reader of a private folder is
  offered here: those are the app's alone.
- **Settings (`views/settings.js`).** A centred panel over the open view (DR-33), from the rail's gear or Ctrl/⌘ comma,
  closed by Esc or Done: the devices that hold a key to this Cicada, each revocable with a confirming second click,
  and in a browser "Disconnect" for this browser (moved here from the rail's foot, which now holds the gear, DR-22).
- **Not yet:** a questions count on the rail, Sleep, Clusters, Projects, and the settings only the Mac app shows today.
**Built: the desktop shell, Cicada for Windows (`desktop/`, Tauri 2).** The web UI above in a window of its own, with
a tray and starting at sign-in: the Windows app (the 2026-12-08 plan; not WinUI, not GPUI for now). About 170 lines of
Rust and a waiting page; every screen is the web UI's, so the shell adds no fourth design.

- **No pairing: the shell is the app.** It reads Cicada's own token (`<CICADA_HOME>/api_token`, `CICADA_HOME` else
  `%USERPROFILE%\.cicada`) at launch and hands it to the page through an initialization script that writes it to
  `sessionStorage` only when the page's origin is the backend's (`http://127.0.0.1:<CICADA_PORT or 8000>`). Nothing
  of it is written anywhere else; `api.js` reads `sessionStorage` before `localStorage`, and inside the shell the rail
  has no "Disconnect this browser".
- **The window shows two things only:** the bundled waiting page (`desktop/launcher/`: it waits for `/healthz`, then
  moves to `/ui/`; past a few tries it says Cicada starts at sign-in) and the backend's own pages. Any other address,
  a navigation or a new window, opens in the person's own browser (the opener plugin) and never in the window. No IPC
  is exposed to any page: the shell declares no capabilities.
- **Tray:** Open Cicada, Start at sign-in (the autostart plugin; it starts the window hidden in the tray, off until the
  person ticks it), Quit Cicada. Closing the window keeps Cicada in the tray; a second launch shows the open window
  (single instance). The backend itself still starts from `install.ps1`'s sign-in task; the shell starts nothing.
- **The window fits the screen.** It is built hidden, then sized and placed inside its monitor's work area (the
  screen less the taskbar) before it shows: never wider or taller than that area, so the chat composer is never behind
  the taskbar on a 1024x768 screen. A first launch is centred; after that the size and place the person last gave it
  come back (`window.json` in the shell's config folder: the size in logical pixels, the place in physical ones, and
  whether it was maximized), only pulled as far as it takes to be fully on a screen that is there now. It is written
  when the window closes to the tray or Cicada quits; a window never shown writes nothing.
- **Built only on CI** (`.github/workflows/desktop.yml`, on a change to `desktop/` or `api/web/`): the shell's Rust
  tests, then `tauri build --bundles nsis --locked` on `windows-latest`. An unsigned `cicada-desktop.exe` and an
  unsigned per-user installer are kept as artifacts for 14 days; nothing is signed and no release is published.
  Icons are made on the runner from the Mac app's own art (`tauri icon`). The job then starts the built window against
  a scratch backend on a synthetic bank (`smoke.py --hold`), captures the screen, and fails if the window exits, never loads `/ui/`, falls outside the work area, or
  does not come back at a size picked before a relaunch (`desktop/test/window.ps1`).
- **Not yet in the shell:** Credential Manager for its own needs (it holds no secret today), the readers only an app
  may run (they post bytes to the backend, as the Mac app's do), signing, and an update channel.

**Built: one file lock for every system (`api/services/oslock.py`).** Every cross-process lock in Cicada is an
`flock`, and Windows has no `fcntl` module, so nothing that imported it could load. `oslock` is the only module that
imports it (`test_oslock.py` lints the rest):

| | macOS and Linux | Windows |
|---|---|---|
| `oslock.flock` | `fcntl.flock` itself | `LockFileEx` on one byte far past the end of the file. Windows locks are mandatory over the bytes they cover; a byte nobody reads keeps the lock advisory, so a waiter can still read the holder's pid |
| A second lock call on the same open file | converts the lock | released, then taken: the same result, and it never waits on itself |
| A blocking wait | in the kernel | polled (2 ms, doubling to 50 ms), so Ctrl-C and a test's timeout still interrupt it |
| `oslock.open_dir`, to lock a folder (the episode id lock, the page lock, a bank's `.git` for write admission) | the folder's own descriptor | Windows cannot open a folder for this: a file stands in for it, `%LOCALAPPDATA%\Cicada\locks\<hash of the folder's real path>.lock`. Outside every bank, and not under `CICADA_HOME`, so two processes that disagree about `CICADA_HOME` still meet |
| A holder that dies | the kernel drops its lock | the same |

One difference to know: the Windows stand-in is named by the folder's path, so a folder renamed while it is locked is
a new lock. A POSIX lock follows the folder.

**Built: a file holds the same bytes on every system (`api/services/winmode.py`).** Files are the truth, evidence is
a span of its source, and a memory moves between machines, so a page written on Windows must not differ from the same
page written on a Mac. Left alone it would, three ways. `winmode.install()` removes each for the whole process, on
Windows only; `api/__init__.py` calls it, so the backend, the CLI and the MCP server are set up before they open a
file, and a hook (which loads no backend package) gets the same file by path through its sibling `api/hooks/hook_os.py`.

| What Windows does alone | What a Cicada process does |
|---|---|
| A text-mode write turns every `\n` into `\r\n` | A file opened for writing in text mode with no `newline` named gets `newline="\n"`. A caller that names one keeps it |
| Text is read and written in the system's code page | A text-mode `open` with no `encoding` named is UTF-8; the standard streams are UTF-8; every child Python starts with `PYTHONUTF8=1` |
| `os.open` gives a text-mode descriptor, on which `os.write` itself adds `\r` | `os.open` is binary unless `O_TEXT` is asked for |
| A pipe to a child decodes in the code page | Not reachable from one place: each `subprocess` call with `text=True` names `encoding="utf-8"` (43 did not), and `test_winmode.py` lints it |

`open`, `io.open` (so `pathlib`, `os.fdopen` and `tempfile`) and `os.open` are wrapped, which reaches libraries in
the same process too: no code path in a Cicada process writes a CRLF it was not handed. One edge: a file opened to
read and write at once (`r+`, `w+`) then also reads without folding `\r\n`.

**Built: a bank's repo never converts line ends.** Git for Windows installs `core.autocrlf=true`: a checkout, a reset
or a stash pop would hand every page back with CRLF. The first time a process holds a bank's writer lock on Windows,
`git_service.keep_bank_bytes` writes `core.autocrlf=false` and `core.longpaths=true` into that bank's own git config.
Never the person's global config: their other repos keep their own choice. Not yet covered: a bank cloned by hand
with plain `git clone` is converted by that clone before Cicada ever holds its lock.

**Built: the file calls Windows lacks (`api/services/osfiles.py`).** `open_nofollow` (POSIX asks the kernel with
`O_NOFOLLOW`; Windows has no such flag, so a symlink or junction at the path is refused by a check before the open,
which is weaker than the kernel's and bounded by Windows needing an administrator or developer mode to make a link),
`make_private` (`fchmod 0600`; Windows keeps no mode bits and a file under the person's profile is already theirs
alone) and `disk_bytes` (`st_blocks`; Windows reports none, so the file's length).

**Built: child processes (`api/services/osproc.py`).** Cicada starts children it must stop whole (an agent session,
a device job) and children that must outlive the hook that started them (the capture hook's sender). `osproc` is the
only module that signals a process or asks for a session (`test_osproc.py` lints the rest); the hooks load it by path
through `hook_os`.

| | macOS and Linux | Windows |
|---|---|---|
| `osproc.group()`, the `Popen` arguments | a new session: the child leads a process group | a new process group with no console window. Either way the child outlives its parent |
| `osproc.kill_tree(pid)` | `killpg` | `taskkill /T /F`, which follows parent links: a grandchild whose parent already exited is missed |
| `osproc.alive(pid)` | signal 0 | the process is opened and its exit code read. `os.kill(pid, 0)` is never called there: on Windows it ENDS the process |
| `osproc.identity(pid)`, to tell a process from a later one with its pid | its command line (`ps`) | its start time and program path |
| `osproc.mine(stat)`, a key or session file's owner | `st_uid` is this account | always yes: Windows keeps no owner there, and the file is under the person's profile |
| `osproc.program(path)` | a file with the execute bit | the path, or the path plus the first `PATHEXT` ending that names a file (`claude` finds `claude.cmd`) |

Four things are narrower on Windows, each on purpose:

- **An engine installed as a command script.** A `.cmd` or `.bat` is run by `cmd.exe`, which rereads its arguments as
  its own language: a line break ends the command, `%NAME%` is replaced, and past a quote an `&` starts another
  program. `osproc.batch_refusal` refuses such a command line before it starts (exit 126, with the reason); it is
  never rewritten. A tool that takes the request on standard input or from a file is not affected. One command line
  is also capped at 30,000 characters there (`cli_engines._ARG_LIMIT`; Windows allows 32,767).
- **The recall process is not started** (`hook_worker.usable`): it listens on a unix socket, which Python does not
  have on Windows. The recall hook asks the backend's own route, as it does wherever the socket is missing.
- **The tailnet node is not started** (`tailnet_node.binary` is None), for the same reason.
- **No SVG is drawn** (`svg_raster`): the renderer's lock-down is POSIX resource limits, and a file from a site is
  never drawn without them. A site with only an SVG icon shows no icon.

**Built: git, the bank watcher, the port check and `cicada setup` (W6).**
- One git command line stays under Windows' 32,767 characters: `git_service.ARG_BYTES_MAX` and `ARGV_BYTES_MAX` are
  28,000 and 30,000 bytes there, so a long path list goes in a file (`--pathspec-from-file`) or a listing is read in
  pieces, as on a Mac past its own limit. A UTF-8 byte count is never below the UTF-16 length Windows counts.
- The bank watcher holds no folder handle there: Windows cannot open a folder that way, and an NTFS file id carries a
  sequence number that changes when the id is reused, so a bank made again is still told apart.
- `reach.port_accepts`: Windows refuses a connect to a closed loopback port only after about 2 s of retries, so a
  timeout there is settled by an exclusive bind on the port (it fails while any program holds it).
- `cicada setup` runs a connect step only when its argv, joined by `osproc.join`, is what the backend showed: the
  same quoting on both sides, Windows' own there.

**Built: a bank path is written with forward slashes.** `settle_guard.Mark.rel` and eight importers stored
`str(path.relative_to(bank))`, which carries a backslash on Windows and then matches nothing git reports;
`test_osproc.py` lints that form out. The continuity hook's workspace check (`api/hooks/workspace_identity.py`) names
its hint files by path where a folder cannot be opened as a descriptor, reads git's answer without a selector, and has
0.4 s instead of 0.1 s, since starting a program takes several times longer there.

**Built: a harness permission rule names a path the way the harness reads it.** Claude Code turns a Windows path into
POSIX form before it matches a `Read(...)` rule (its permissions guide: "On Windows, paths are normalized to POSIX form
before matching. `C:\Users\alice` becomes `/c/Users/alice`"), so a rule written with `C:\...` matched nothing and a
granted folder's denials did not hold. `harness_files.rule_path` writes every rule's path in that form
(`Read(//c/Users/alice/Notes/**/.env*)`); on a Mac and Linux it is the path as it was. Whether a link stays inside a
granted folder is judged by the system's own separator.

**The Windows CI jobs (`crucial-windows` and `backend-windows` in `dev-ci.yml`).** `crucial-windows` runs the crucial
tier on `windows-latest` on every PR and push to dev; `backend-windows` runs the whole suite there on a push to dev, in
the same six shards as Linux's `backend-shard` (11 to 19 minutes each at `-n 4`). Each runs its tests without the
files `api/tests/windows-pending.txt` names, and that run must pass. It then runs the pending files apart, and
`api/tests/_windows_pending.py` fails the job when a pending file has no failing test left, so a line leaves the list
as soon as its file is green and the list only shrinks. The crucial job judges only a file the tier runs whole
(`--crucial`): a file listed for a failure outside the tier passes there and is still pending. A line starting with `~`
names a file that fails on Windows only on some runs, with its measured rate: it is not held to pass, and never asked
back. A new test file is held to pass on Windows from its first day.

**Built: `install.ps1`, Windows' installer for a source checkout** (`.\install.ps1`, `-DryRun`, `-NoService`,
`-Uninstall`). It does what install.sh does on a Mac, with Windows' places: the venv by `uv sync`
(`api\.venv\Scripts\python.exe`, which `agent_wiring.venv_python` also finds), the memory folder as a git repository
(line ends kept as written), `api\.env`'s missing keys, launchers in `%USERPROFILE%\.cicada\bin` (`cicada.cmd`,
`cicada-mcp.cmd`, `cicada-hook.cmd`, `cicada-backend.cmd`), Claude Code's MCP entry and hooks (Codex's when `codex` is
there), and a task that starts the backend on 127.0.0.1 when the person signs in. Its hook command is
`runtime_layout.hook_command`'s, character for character (`test_install_ps1.py`), since Claude Code runs a hook's
command in Git Bash on Windows. The Cicada plugin for Claude Code does not run there yet (its MCP server is a shell
script Windows cannot start): install.ps1 registers Claude Code itself and asks the person to turn the plugin off.
The plugin's hook script, which Git Bash can run, finds a Windows venv and `cicada-hook.cmd`.
A command line shown for the person to paste is quoted for their shell (`osproc.quote`/`join`: POSIX quoting, or on
Windows double quotes only where needed). The Mac and Linux shell tooling (install.sh, install-server.sh, the release
and signing scripts, the launchd agent) is not tested on Windows: those tests skip there with the reason
(`_stubs.posix_tooling`).

**Not built yet:** Windows Credential
Manager for credentials, scrubbing of Windows-shaped paths, and the embedding path (ONNX Runtime on the CPU, as on
Linux). Python's own 260-character path limit still applies unless Windows' long-path setting is on. Mac-only sources (Messages, Notes, Books, Contacts, the window reader, the
notch, Caffeinate) stay the Mac's.

## Decided, not built (G132, ruling 51)

Everything above describes what ships (the home's publishing, just above, is phase 1's first half). This section
records what the owner decided on 2026-10-29
([TODO ruling 51](../../goals/TODO.md), [the plan](../../plans/2026-10-29-g132-sync-engine.md), the G132 row's phases); none of
it is built, and until each phase ships the topology above is the one that runs. Unset or off, nothing here changes a
single-machine install: no relay, no replica mode, no new process.

**The home and its replicas.** The "one primary" above becomes **the home**: exactly one replica of the bank applies
writes, mints ids (the id rule unchanged — at apply time, under the same lock), commits and runs Sleep. It may be a
server or any of the person's computers. Every other computer may hold **a full replica** — the bank's git checkout and
its derived index — and answers reads from it (recall, the graph, `cicada_ask`'s retrieval, the app's pages, the MCP
read tools), so memory keeps working with the home asleep or the network gone. A replica only **fast-forwards**: it
asks for the home's commits since its own sequence number and never commits, so a fast-forward always succeeds and
nothing is ever merged by git or a file syncer. Its derived index updates from the changed paths, as it is rebuilt from
files today.

**Writes are transactions.** On a device that is not the home, every write — a capture, a save, an inbox answer, a
claim written or withdrawn, a page edit, a backlog item — is `{idempotency key, device, bank_id, base_seq, tool, args}`,
kept in that device's outbox (the hook spool and the app's outbox, generalised) and applied by the home **through the
same tool body it runs today** (`/tools/call`). Scrub, staging, the demo guard, authorship and write admission therefore
apply at the home by construction; a transaction is a tool call, never a file diff. One that no longer applies (the
inbox item was answered elsewhere) is rejected with a reason. Capture never blocks on the network: an unreachable home
queues, it does not fail.

**Capture commits on the home, replicas are a mode, history only grows (ruling 51e).** Today the session, turn and
relay capture paths write the episode file and leave the commit to Sleep's batch or a poll's sweep; a replica follows
commits, so while the home publishes its log a debounced background step commits only the episodes those capture
writers themselves wrote: each writer records the path and content hash it wrote, and the step commits a path, settled
≥ 10 s, only while its hash still matches — as `cicada` with trigger `sync/capture`, holding write admission shared,
skipped while Sleep is writing, never another path and never `_state.md`. Any other dirty `ep_*.md` (the person's own
hand edit, another writer's) keeps its edit uncommitted or is set apart as `agent_commits` does ("Uncommitted edit kept
apart"), never committed as `cicada` — a write commits alone, under its true author. The capture path itself still makes no commit and runs no
model; with publishing off, nothing changes. **Replica mode** is a third runtime mode beside local and client:
read-only, never Sleep or a schedule, never a commit of its own, with a backstop guard that refuses every bank writer;
reads write nothing there, so `GET /state`'s refresh-and-commit is a no-op on a replica and refreshes at the home. If
the home's published history is ever rewritten (a hand amend or reset in the bank), publishing freezes and says so in
words; only the person's "publish from here" resumes it, and the replicas re-copy. **A demo bank is never published or
replicated.**

**The bank's state is the bank's.** The consolidation queue (the replica's `processed: false` episodes), the inbox and
Sleep's status (running, its stage, the last run, the schedule — a small frame the home publishes) read the same on
every device at the same sequence. "Sleep now" pressed anywhere is a transaction to the home. What is still on its way
— this device's outbox, the relay mailbox's count per sending device — is shown beside the queue, never mixed into it.
Ruling 4 is untouched: Sleep runs only on the home, a scheduled run under the person's switch as today.

**Moving the home** is built (phase 2): see "Moving the home" above.

**Reach and the phone.** Every device dials out to the relay (`network.md`, "Decided, not built"), or reaches the others
directly on a LAN or tailnet; no device listens on a public port, and the backend's own loopback bind is unchanged.
The phone becomes a full device with a partial replica (its scope is open; the plan proposes the inbox, the entity
index and recently opened pages, the rest on open), its writes transactions like a computer's, its token still bound to
its Secure-Enclave key; revoking any device rotates the device-group key.

**Open, decided in the build (the G132 row's phase gates):** what happens to a transaction the home rejects while its
device is offline; the phone's
partial-replica scope. **Decided in phase 4 (2026-12-01), built on localhost and not deployed:** a device's certificate for its relay-issued name comes by ACME TLS-ALPN-01 through the relay itself, which stays blind ([`network.md`](../network.md), "The connector's public address through the relay"). **Decided in phase 3a (2026-10-29), built on localhost and not deployed:** the mailbox's bounds
and expiry, the device-group key's distribution at pairing and its rotation on revoke, and the relay's stack — one
small Python websocket relay with a SQLite mailbox ([`network.md`](../network.md), "The relay: built on localhost, not
deployed"). The relay is not yet wired to the follower or the outbox (phase 3b), so the topology above still runs.

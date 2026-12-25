# Live-check helpers (macOS, the orchestrator's tools)

Synthetic `osascript … click at` and plain keystrokes do not reach SwiftUI rows in Cicada's window, so
the live checks after a merge use these three instead. Build each once with `swiftc -O <file> -o <name>`.

- `winall` — lists on-screen windows as `<id> <owner> | <title> | W x H @ X Y`; the app window is the line
  containing `Cicada | Cicada`. Capture it with `screencapture -x -o -l <id> out.png` (2× pixels).
- `axfind "<text>" [press]` — lists accessibility elements whose description, title or value contains the
  text; with `press`, AX-presses the first matching button (rail items, inbox rows, "Show in
  conversation", menus).
- `cgclick <x> <y>` — posts a real mouse click at SCREEN points (the graph canvas is a web view, which
  AX cannot reach); window points are window origin + offset.

They need Accessibility permission for the terminal. Never point them at a real bank for screenshots —
README images come from a freshly generated demo bank only (the privacy rule).

## Keep privacy grants across rebuilds

`app/CicadaApp/install_app.sh` signs ad hoc unless it finds something better, and macOS keeps a privacy grant
(Documents, Contacts, Calendar, Apple Events) against the app's designated requirement. An ad-hoc signature's
requirement is the build's own code hash, so every rebuild — `make install-app`, `make dev`, or the auto-update after
each merge to `dev` — looks like a new app and asks again. A certificate-signed build's requirement is "this bundle id,
signed by this certificate", which a rebuild keeps.

Measured 2026-10-14: Full Disk Access granted to an ad-hoc build read "Needs Full Disk Access" again after the next
dev auto-update — TCC keys an ad-hoc app's grants to its cdhash, so Full Disk Access, Contacts, Calendar, Automation
and Screen Recording are all dropped silently by every update.

Once per Mac, make a self-signed code-signing certificate (free, no Apple account):

1. `make signing-identity` (`scripts/dev/make-signing-identity.sh`), at the keyboard. It (1) creates **Cicada Local**
   in the login keychain with `openssl` and `security import … -T /usr/bin/codesign`, keeping one already there;
   (2) authorises codesign to use that key without a dialog — sets its partition list to `apple-tool:,apple:`, what
   `security set-key-partition-list` writes, asking for the login password once on the terminal; (3) signs a throwaway
   copy of `/usr/bin/true` under a 30 s limit to prove it. Each failure names its step and the reason. Step 2 names the
   key by its public-key hash, read from the chosen certificate, and changes it with `authorise-signing-key.swift`
   (built with `swiftc`): `security import` labels every key "Imported Private Key", so the old
   `set-key-partition-list -l "Cicada Local"` found no key, and matching that label would change every other imported
   key. A re-run after that failure keeps the identity step 1 made and authorises it.
2. `make install-app`, then grant Full Disk Access (and any other permission) once more, to this first
   certificate-signed build.

The auto-update installs with `CICADA_UNATTENDED=1`: `install_app.sh` then signs under a time limit
(`CICADA_CODESIGN_TIMEOUT`, 120 s; `cicada_codesign_bounded`), and a key prompt nobody answers skips the update — the
installed app kept, a log line naming `make signing-identity` — instead of hanging the job.
Its relaunch (only when the app was running) is `open -g … --args -CicadaLaunchKind background`: the app comes back
behind whatever the person is doing and takes no focus. `make dev` is the person's own launch and still comes forward.

The install then says `Signed and verified with "Cicada Local" (<hash>)`. It finds the certificate in
`security find-identity -p codesigning`, where an untrusted self-signed one is listed only without `-v`, and signs by
its hash. `CICADA_SIGN_IDENTITY` overrides the choice (`-` forces ad hoc). The chooser is
`app/CicadaApp/sign_identity.sh`.

Grants given to the last ad-hoc build do not carry over: macOS asks once more after the first build signed with
Cicada Local, and from then on a rebuild keeps them. This is a local signature, not a Gatekeeper-trusted one.

## The auto-updater waits out Sleep

`auto-update.sh` asks the backend (`GET /sleep/status`, 10 s, the bearer token from `$CICADA_HOME/api_token`, port
`$CICADA_PORT` or 8000) before it fetches. A running cycle, an open write window, an unfinished drain (paused
included) or a running inbox tidy (`inboxTidy`, ruling 29) logs `deferred: Sleep is running` and changes nothing — no fast-forward, restart, app build or stamp move; the
next tick retries. An HTTP error or an unreadable answer is a busy backend too. Only a backend that is **down** (the connection is *refused* and the service's own process either does not exist or holds no
listener on the port asked) or a missing token proceeds. An empty reply, a reset or a timeout while the service's own process
does not hold the port defers too (`no backend process of ours holds port N`): something is listening and not answering,
and it is not our service.
`CICADA_AUTOUPDATE_FORCE=1` skips the check. The backend restarts only when runtime code moved (`api` outside
`api/tests`, `mcp`, the dependency files) or when it is frozen (below); a test-only or benchmark-only merge never restarts it.

**A run that is reading makes room (G294, 2026-12-25).** When the run in the answer is reading and what waits on `dev`
changes something that runs (`api` outside its tests, `mcp`, `app`, `tailnet`, `enclave`), the tick asks
`POST /sleep/update/ask {"version": sha}` and defers. The run stops at its next committed step. A later tick finds it
stopped (`paused.reason` is `update` and `goesOn`), asks once more right before anything moves, and goes in. A run waits 15 minutes
in all, however often it is asked; `touch ~/.cicada/sleep-update-off` turns this off at once. The new backend goes on with the run a minute after it starts. A tick that asked and
restarted nothing (a failed sync, an app-only change) says so (`POST /sleep/update/done`), so the run goes on at once.
`wait`, a backend from before the question (404) and a computer that keeps a copy are waited out as before. See
`docs/architecture/capture-and-sleep/sleep-pauses.md`.

**A backend that answers nothing is frozen, not busy (2026-11-26).** A Sleep run once spun on the event loop for about
100 minutes, the process alive at 100% CPU, until it was restarted by hand. Its accept queue was full, so it **refused**
connections at once; the ticks in that window read that as "nothing is listening", found nothing new on `dev` and said
nothing, so nothing would ever have restarted it. **Silence** is now: the service's own process (launchd's `pid =` for `com.cicada.backend`, the systemd unit's
`MainPID`; never a process-name match) is alive **and holds the port that was asked**, and the ask got no HTTP response
(curl exit 28 timeout, 7 refused, 52 empty reply, 55 send failed, 56 reset). The holder is read with `lsof -nP -a -p PID -iTCP:PORT
-sTCP:LISTEN -t` (macOS, and Linux when `ss` cannot say) or `ss -H -ltnp 'sport = :PORT'` (Linux). A pid that does not
hold the port (down, still starting, or on another port than the one asked) is never silence, so a misread port never
restarts a backend every 30 minutes; with no tool at all (`no ss or lsof` in the log, once) the older reading holds: a
timeout is silence, a refusal is nothing listening. An HTTP answer of any kind is an answer, but **one answer does not end the stretch: two answered ticks in a row do**
(2026-12-07: the backend hung 7.5 h in an OpenBLAS deadlock with its accept queue full; asks that ended in curl 55,
"failed sending data", read as busy and started the count over every few ticks, so the 30 minutes never came). A
backend that answers only now and then while its run record does not move is frozen. Another curl failure (a TLS
error) is neither an answer nor silence: the stretch stays as it is.

| the backend is | the tick |
|---|---|
| down (no pid, or a pid holding no listener on the port, and the ask was refused) | nothing to protect: fetch, fast-forward, install, restart only if backend code moved |
| something else holds the port (a timeout, empty reply or reset while the service's own pid does not hold it) | defers, changes nothing, the stretch ends and nothing counts (`an ask failed (curl N), but no backend process of ours holds port P`) |
| answering, idle | the same; the stretch ends on the second answered tick in a row |
| answering, busy (`running`, writing, a drain reading, an inbox tidy; an HTTP error) | defers, changes nothing; the stretch ends on the second answered tick in a row |
| alive and silent, under the bound | defers like a busy one: no fetch, no fast-forward, no restart (`deferred: Sleep is running (the backend has not answered for N of 30 minutes)`) |
| alive and silent, past the bound | after the checkout guards: `SIGUSR1` to the pid (its stacks land in its error log), 2 s, restart through the usual door even with no code moved, the stretch cleared |
| past the bound, but a run record moved | defers and keeps counting (`a run record was written N minutes ago: not restarted`) |
| past the bound, the run records cannot be read | defers and keeps counting (`the run records could not be read`): a failed read is never "no record protects" |

The stretch is kept in `logs/.auto-update-silent` (`<first> <last> <pid>`, epoch seconds, read as decimal) and counted only
across ticks that really asked: a gap of more than 15 minutes between two unanswered ticks (a closed lid, a timer that
did not fire, a checkout that failed a guard and asked nothing), a clock that went backwards, or a different pid (someone
restarted it) starts it over. The bound is `CICADA_AUTOUPDATE_SILENT_MINUTES`, default 30, **floor 10** (a smaller number
is raised to 10; a non-number is 30). **The run record guard:** the backend writes `$CICADA_HOME/sleep/<bank>/run.json` at the
start of a run, after every batch commit and at each stop; if any bank's says phase `running` and was written within the
bound, a consolidation is making progress and the backend is not restarted (the release app's `BackendSilence` reads the
same file for the same purpose, ruling 66; only the time bound differs). A record that is older, or not `running`, protects
nothing; records that cannot be read at all (no interpreter, a folder the job cannot open) are not "none": the tick defers. A checkout that fails a guard (not on `dev`, tracked changes, diverged) restarts nothing; the normal steps (fetch,
fast-forward, dependency sync, app build) run as for any update, and a backend that comes back frozen is restarted again
only after another full stretch. A `running` answer is never interrupted however long the run is. A run the restart cut
comes back paused (reason `restart`) by the backend's own recovery.

## The app build takes the team's heavy lock

`auto-update.sh` ran `install_app.sh` (a full Xcode build) on every app change, outside the lock the agent team's Xcode
builds and full suites share (`~/code/cicada-work/bench/bin/heavy`), and on 2026-12-05 it stacked on workers' builds and
overloaded the Mac. Now, when `app/` moved and the lock's parent folder (`~/code/cicada-work/bench/locks`, or the folder of
`CICADA_HEAVY_LOCK`) exists, the update takes the lock the way `heavy` does (`mkdir`, an owner file `auto-update <pid>`),
holds it through the update and frees it on exit. A lock held by a live process defers **only the app install**
(one log line, `deferred: the heavy lock is held (...)`): the tick still fast-forwards, syncs the Python env, builds the
node and restarts the backend for `api`/`mcp` changes, because workers hold the lock back to back for long suites and a
backend fix must not wait behind them. The installed stamp stays, so the app installs on a later tick; what the backend
side has done is kept in `logs/.auto-update-backend` (the commit it was done for) so a waiting app does not restart the
backend every tick. When the app has waited 2 hours, each tick logs one `WARNING: the app update has waited N minutes`
line (the first deferral's time is `logs/.auto-update-app-deferred`, cleared when the app installs). A lock whose holder
is gone is cleared. A `priority` file in that folder names the job whose turn is next (`heavy` yields to it): the app
gives way to it too, until it has waited 2 hours itself. Without that folder, or for a change that builds no app, nothing changes.

## The auto-updater builds the tailnet node (G132, ruling 51g)

`scripts/release/build-backend.sh` puts `cicada-tailnet` in a release's backend, and `make tailnet` builds it by hand, but a
developer Mac that only follows `dev` had neither, so Settings > Devices said `missing` (2026-12-05). Now, once a tick has
fast-forwarded, the update builds the node when `tailnet/` moved or when `$CICADA_HOME/bin/cicada-tailnet` is missing:
Go's own `build` with `make tailnet`'s flags and `tailnet/build-tags`, from the pulled commit, into a temporary file in
`$CICADA_HOME/bin` (the folder `tailnet_node.binary()` reads after the release app's), moved over the old program in one
step, so an older or failed build never replaces a working one. If the node was running, the backend is restarted (the node
is its child) so it starts the new program. No Go on the PATH (or in `/opt/homebrew/bin`, `/usr/local/go/bin`,
`/usr/local/bin`; `CICADA_AUTOUPDATE_GO_DIRS` overrides that list) is one log line, and a failed build one more
(`fail: tailnet node build`); neither fails the tick. It never touches the node's sign-in, its switch file or the person's tailnet.

## The auto-updater on a Linux server (G181)

`scripts/dev/install-auto-update.sh` on Linux writes a systemd **user** timer instead of the launchd job:
`cicada-dev-autoupdate.timer` (`OnCalendar=*:0/5`, `Persistent=true`, so a mark the machine was off through runs once at
boot) starts the oneshot `cicada-dev-autoupdate.service`, which runs `auto-update.sh` with uv's folder on its `PATH`.
The installer starts one run at once (launchd's `RunAtLoad`); `--uninstall` disables and removes both units.
`SYSTEMD_USER_DIR` overrides the unit folder, as for `install-backend-service.sh`. The job's own output goes to
`logs/auto-update.systemd.log`; what it did goes to `logs/auto-update.log`, as on a Mac.

`auto-update.sh` keeps every guard (on `dev`, no tracked changes, fast-forward only, waits out Sleep, the installed
stamp). On Linux it then restarts the systemd user unit `scripts/install-backend-service.sh` installs
(`cicada-backend.service`, or `CICADA_BACKEND_UNIT`) when runtime code moved and the unit exists; re-syncs the venv in
its own shape when the lock moved — `scripts/sync-server-env.sh` for a server venv (no sentence-transformers), `uv
sync` for a full one; and moves the stamp, since there is no app to build or sign — only when the sync and the restart both worked, so a failure is retried on the next tick (a failed sync also skips the restart: new code on old dependencies is not started). It asks `/sleep/status` on the port and `CICADA_HOME` the backend unit itself names (`--port N`, `Environment=CICADA_HOME=`), so a server on another port is never restarted under a running Sleep; `CICADA_PORT`/`CICADA_HOME` in the job's environment still win. A user timer stops at logout unless
lingering is on (`sudo loginctl enable-linger <user>`, the person's step).

## Install tests in Docker (G181)

- `scripts/dev/test-install-linux.sh [ubuntu|fedora]` — the one-line Linux install (`scripts/install-server.sh`) on
  real systemd: missing prerequisite, install, loopback-only listener, CLI, token never printed, re-run no-op, update
  restarts, `--uninstall`.
- `scripts/dev/test-install-brew.sh` — the Homebrew formula on Linuxbrew: `brew style`, `brew audit --new --strict`,
  install, `brew test`, `cicada-setup`, upgrade, uninstall.

Both serve the committed HEAD from a local bare repo (commit first), never fetch Cicada from GitHub, and remove every
container and image they build. `CICADA_TEST_CACHE` (Linux) shares uv's and the model's downloads between runs.

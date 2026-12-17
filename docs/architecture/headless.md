# Headless: Cicada on a server, without the app (G181)

The backend, Sleep, the CLI and the MCP server run on a Linux (or macOS) machine with no companion app. The topology,
the options it was chosen over, and the later phases are in
[`docs/research/2026-10-15-headless-server.md`](../research/2026-10-15-headless-server.md). This page describes what
ships.

## The topology

**One primary.** The server's backend is its bank's only git writer and runs its Sleep. Every other device is a
client of its API (phase 2: hooks, MCP and CLI; phase 3: the app). Nothing syncs a bank by git merge or by a file syncer: two writers break the episode
id rule (max-suffix+1 per local directory), the read-modify-write state files and Sleep's single mind.
What the owner decided next — a movable home, replicas on every computer, a relay — is not built; it is at the end of
this page ("Decided, not built").

**Nothing listens beyond loopback.** The service binds `127.0.0.1` only. Reaching it from another machine is an
overlay the person runs and Cicada never configures: on a tailnet, `tailscale serve --bg --https=443
http://127.0.0.1:8000` (tailnet only; never `funnel`), or an SSH tunnel. **The one public exception is not this
port (ruling 32, owner 2026-10-19):** to let claude.ai or ChatGPT sign in, the person may funnel the G135 remote
listener (`127.0.0.1:8765`, MCP and OAuth only — `network.md`), never the API; `cicada funnel on` in their own shell is
the app's one click (ruling 59), and with the serve above on 443 it goes to 10000 rather than replace it. The API token is still required on every
route but `/healthz`, and `/healthz` without the token says only `status`, `version` and the bank ids — the memory's
path, its counts and the index's state need the token (owner decision 3, 2026-10-16: through the overlay, any device
on the tailnet could otherwise read the server's account name from the path; `auth.bearer_admits`; the CLI's 21a probe,
`doctor.sh` and the app send it). Tailscale's identity headers are not a substitute for it: tagged devices get none, and anyone
the device is shared with gets them.
Responses to another machine are gzipped at level 1 (`/graph` ~11× smaller); the app on the server's own Mac is
answered uncompressed. Who counts as another machine — a non-loopback peer, a forwarded request, a device token — and
why ETags are unaffected is in [`api.md`](api.md) ("Compressed only for another machine"); the headers only choose
compression, never access.

## Install

### One line, on Linux

As the user who will own the memory (not root), on a machine with systemd:

```sh
curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-server.sh | bash
```

`scripts/install-server.sh` is a bootstrapper; everything it installs is the checkout's own `./install.sh`:

| Step | What happens |
|---|---|
| Prerequisites | `git`, `curl`, `uv` (also found in `~/.local/bin`, where uv's installer puts it) and a reachable systemd user manager, checked together; each missing one is named with the line that fixes it, and nothing is installed (exit 2). Root and non-Linux are refused (a Mac is pointed at Homebrew and the app) |
| The code | `CICADA_REF` (a branch, tag or commit; validated as a name), else the newest `vX.Y.Z` tag from `git ls-remote` — CI creates a tag only when it publishes a release, so that is the latest release, resolved as a tag only (a branch of the same name never stands in). Cloned into `CICADA_DIR` (default `~/.local/share/cicada`) and checked out detached. A folder there that is not its own checkout (another origin) is left alone; a checkout with local changes is never overwritten |
| Python | `scripts/sync-server-env.sh`: `uv sync --frozen --no-dev` from `api/uv.lock` minus `sentence-transformers` and what only it needs (torch, the CUDA wheels, transformers, scipy, …) — the release app's set. Measured on Linux arm64: a 338 MB venv |
| The rest | `CICADA_REPO=<dir> ./install.sh --cli`: search model, memory folder (`~/cicada/memory`, `CICADA_MEMORY_PATH`), `api/.env`, MCP and hook registration, the systemd unit below, `~/.local/bin/cicada` |
| Update | The same line. Same ref: nothing changes (the backend keeps its PID). A new ref: the code moves, the Python environment re-syncs, and `install-backend-service.sh` rewrites the unit and restarts it |
| Check | `/healthz` on `127.0.0.1:8000` within 60 s, then `cicada status`; the summary says where the backend's own token lives (never its value) and prints the `enable-linger` line when lingering is off. On a client (`CICADA_API_BASE` or `$CICADA_HOME/api_base` set) there is no unit to wait for and an update starts none: the check is `cicada status` against the server, a warning with the fix when it does not confirm |
| `--uninstall` | `install.sh --uninstall` (unit, MCP entry, hooks) when the unit is this folder's, the `cicada` link when it points here, and the code folder (its venv and logs) only when this script cloned it (a mark in its `.git`). Another install's unit is left alone. The memory folder and `~/.cicada` stay |

The script is one function called on its last line, and every child reads `/dev/null`, so `curl | bash` runs nothing
until the whole script has arrived and nothing it starts can read the rest of it from the pipe. The `main` URL works from the next
release on (`main` is 0.3.1 and has no `install-server.sh`); testers before it: `curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/dev/scripts/install-server.sh | CICADA_REF=dev bash`.

End to end, on real systemd: `scripts/dev/test-install-linux.sh [ubuntu|fedora]` (Docker; this checkout's HEAD served
from a local bare repo). `api/tests/test_install_server.py` holds the orchestration rules with fakes.

### A release bundle (Linux x86_64 and arm64, macOS arm64)

`cicada-headless-<version>-<os>-<arch>.tar.gz`, built by `scripts/release/build-server-bundle.sh` on a machine of
that platform (CI: `.github/workflows/downloads.yml`). It carries its own relocatable CPython 3.12
(python-build-standalone, pinned in `scripts/release/inputs.env`) with the server set already installed — the
`sync-server-env.sh` set, exported from `api/uv.lock` with its hashes, wheels only, no torch — the code (the formula's
files, no tests), and a prebuilt tailnet node in `app/tailnet/bin`. So the person's machine needs no uv, no compiler,
no Go and no PyPI: only git, curl and (on Linux) glibc 2.28+ and a systemd user manager. The search model still
downloads at install (sha256-checked, as everywhere).

```sh
curl -fsSL <release>/cicada-headless-linux-x86_64.tar.gz | tar -xz
./cicada-headless-*/install          # again with a newer bundle to update; --uninstall to remove
```

| Step | What happens |
|---|---|
| Checks | not root; the bundle's platform is this machine's (else it names the right one, exit 2); git and curl; on Linux glibc ≥ 2.28 and a reachable systemd user manager (unless `CICADA_API_BASE` makes this a client). Nothing is written before they pass |
| The code | `CICADA_DIR` (default `~/.local/share/cicada-headless`, apart from `install-server.sh`'s checkout), marked by `.cicada-headless` holding the version. A folder without the mark is refused. An update stages beside it, carries `app/api/.env` across and swaps `python/` and `app/` |
| Python | `python -m venv --system-site-packages --without-pip app/api/.venv` on the bundle's Python, then an import check |
| The rest | a new version: `scripts/cicada-setup.sh --cli` (install.sh against `CICADA_DIR/app`, the Homebrew path, which also restarts a running service of this install); the same version: `install.sh --cli` alone, so a running backend keeps its PID. `install.sh` skips uv when `api/.venv` is already there and takes the prebuilt tailnet node when there is no `tailnet/go.mod` |
| `--uninstall` | `cicada-setup.sh --uninstall`, the `cicada` link when it points here, then `CICADA_DIR`. The memory folder and `~/.cicada` stay |

Tested end to end in CI on clean Debian 12, Ubuntu 22.04 and 24.04 and Fedora 41 containers under systemd, on both
architectures (`scripts/dev/test-headless-bundle.sh`: install, a no-op re-run, an update that restarts and keeps
`api/.env`, uninstall), and on a macOS runner. Not offered: musl systems (Alpine), 32-bit ARM, Intel Macs, and
FreeBSD/OpenBSD (see `docs/RELEASING.md`, "Downloads"). No `.deb` or `.rpm`: the install is per user (a user unit,
`~/.cicada`, settings in `api/.env`), which a root-owned system package would fight; Homebrew on Linux (below) is the
package-manager route.

### Homebrew (macOS and Linux)

This repository is its own tap; the formula is `Formula/cicada.rb`:

```sh
brew tap rorosaga/cicada https://github.com/rorosaga/cicada
brew install rorosaga/cicada/cicada        # --HEAD follows dev
cicada-setup                               # memory folder, search model, hooks, background service
```

The formula is named in full: Homebrew 7 refuses to load a formula by its short name from a tap the person
has not trusted — "Refusing to load formula rorosaga/cicada/cicada from untrusted tap"; the full name installs it (so does `brew trust rorosaga/cicada`, once).

- **What it installs:** the backend, the MCP server and the `cicada` command (`api`, `mcp`, `scripts`, `skills`,
  `install.sh`; no app sources, docs or tests) into `libexec`, with a venv built by the same
  `scripts/sync-server-env.sh` on Homebrew's `python@3.12` (`UV_PYTHON_DOWNLOADS=never`, so nothing points into
  the build's temporary HOME). `bin/cicada` is the checkout launcher; `bin/cicada-setup` runs
  `scripts/cicada-setup.sh`.
- **`cicada-setup`** is `install.sh` against `$(brew --prefix)/opt/cicada/libexec`, the path that survives
  `brew upgrade`, so every hook, MCP entry, plist and unit it writes names that path, never a versioned Cellar folder.
  Run again after an upgrade, it restarts a service that already runs this install (and only that one). `--uninstall`
  passes through.
- **No `service do` block.** The background service keeps one source per platform —
  `scripts/install-backend-agent.sh` (launchd `com.cicada.backend`) and `scripts/install-backend-service.sh`
  (systemd) — so `brew services` never writes a second plist or unit for the same port. `brew services` has nothing
  to start for `cicada`. The launchd plist carries `ProcessType` `Interactive` (G238, 2026-11-24): with no key a launchd
  agent runs at priority 20 under a terminal job's 31 and loses the CPU first on a busy Mac; Background and Adaptive
  are never used (they throttle the search model's load, 9.7 s against 2.3 s). The systemd unit has no such default to
  fix (a service starts at the normal priority) and is unchanged. Re-running the script rewrites the plist and restarts
  the backend (`bootout`, then `bootstrap`); that is how an installed agent takes the key.
- **Settings and logs outside the keg:** `api/.env` is a link to `$(brew --prefix)/etc/cicada/api.env` (0600, kept
  across upgrades); `CICADA_LOG_DIR` is `$(brew --prefix)/var/log/cicada`.
- **The version:** the stable `url` is the git tag `v$VERSION`. `make release` stamps it and `check_version.py agree`
  holds it equal to `VERSION`, so the formula on `main` names the release that merge creates. The tap is the repo's
  default branch (`main`), so the formula is live from the next release on; until then, tap a clone of `dev`
  (`brew tap rorosaga/cicada <path-to-a-dev-clone>`) and `brew install --HEAD rorosaga/cicada/cicada`.
- **No cask.** The release app carries its own backend and is installed by `scripts/install-release.sh`. A cask for
  the not-yet-notarized zip would be quarantined by Homebrew's download, and Gatekeeper would block it on every
  machine until the person clicks Open Anyway — exactly what the curl installer avoids. A cask follows notarization
  (G182's Developer ID step).
- **Beside the app, on one Mac:** there is one backend on `127.0.0.1:8000` and one launchd label
  (`com.cicada.backend`), never two. `install.sh` skips the service when a backend already answers (the app's), and the
  app spawns none when one answers (it then uses the Homebrew one, on the same `~/.cicada` and bank); whichever
  installs the agent last owns the label. `cicada-setup` restarts, and `cicada-setup --uninstall` removes, only a
  service that runs `opt/cicada/libexec`; another Cicada's service, hooks and MCP entry are left alone. On a Mac whose
  memory lives on a server (`CICADA_API_BASE` or the app's `~/.cicada/api_base`, phase 3) `install.sh` installs no
  local backend at all: the hooks, MCP and `cicada` already talk to the server. Use one install per Mac.
- **Known limit:** the backend computes its own repo path with `resolve()`, so the app's the Agents page, run
  against a Homebrew backend, would register hooks under the Cellar path; use `cicada-setup` to connect agents on a
  Homebrew install.

End to end on Linuxbrew: `scripts/dev/test-install-brew.sh` (Docker, `homebrew/brew` plus systemd): `brew style`,
`brew audit --new --strict`, install, `brew test`, `cicada-setup`, upgrade, uninstall. A macOS install is not run in
CI or by that harness (it would need this Mac's own Homebrew prefix); the formula's macOS path differs only in
`install.sh` step 6 choosing the launchd agent, which `test_install_backend_agent.py` covers.

### From a clone

From a clone, on Linux: `./install.sh`. It is the same installer as on a Mac. On Linux:

- step 6 installs the **systemd user unit** `cicada-backend.service` through `scripts/install-backend-service.sh`
  instead of the launchd agent, behind the same "a backend already answers `/healthz`" skip;
- `--uninstall` disables and removes the unit and keeps the memory directory and `~/.cicada`;
- step 2b's Neural Engine model is skipped (no `sw_vers`); the small ONNX model is fetched as on a Mac.

`scripts/install-backend-service.sh` is the one source of the unit, the twin of `scripts/install-backend-agent.sh`:

| | |
|---|---|
| Unit | `${XDG_CONFIG_HOME:-~/.config}/systemd/user/cicada-backend.service` (`SYSTEMD_USER_DIR`, `UNIT_NAME` override it) |
| Runs | `api/.venv/bin/python -m uvicorn api.main:app --host 127.0.0.1 --port $CICADA_PORT` (never the venv's `uvicorn` script) |
| Environment | `CICADA_MEMORY_PATH` (else `api/.env`'s, else `~/cicada/memory`), `CICADA_HOME`, `PYTHONPATH`, `PATH`, `CICADA_ALLOW_FEED_FETCH=1` |
| Hardening | `UMask=0077`, `Restart=always` |
| Logs | `<repo>/logs/backend.{out,err}.log`, as on a Mac; also `journalctl --user -u cicada-backend.service` |
| Flags | `--dry-run`, `--no-start`, `--uninstall`; refuses on a Mac (exit 5), a non-numeric port, or a path with a quote |

A user unit stops at logout unless lingering is on. The script checks `loginctl show-user` and prints
`sudo loginctl enable-linger <user>` when it is off; it never runs it, because it needs root and is the person's step.

The script creates no credential. The backend writes `~/.cicada/api_token` (0600) on first start. A metered key for
scheduled Sleep goes in `~/.cicada/secrets.env`, written by the person.

**A developer server that follows `dev`:** `scripts/dev/install-auto-update.sh` installs the same 5-minute auto-update
the Mac's developer checkout runs, as a systemd user timer (`cicada-dev-autoupdate.timer`, `Persistent=true`): it
fast-forwards the checkout to `origin/dev`, re-syncs the venv in its own shape and restarts `cicada-backend.service`,
never under a running Sleep, and a backend whose own process is alive and holds the unit's port but has answered no HTTP request (refused, timed out, empty or reset) for 30 minutes of ticks that really asked (`CICADA_AUTOUPDATE_SILENT_MINUTES`, floor 10) is not a busy one, unless a `running` run record was written inside that time: it is sent `SIGUSR1` for its stacks and restarted through the unit even when no code moved; one that is down, or whose pid does not hold the port, is not silent (`scripts/dev/README.md`). Developer tooling only; a person's server follows releases by
re-running the install line.

`make doctor` (`scripts/doctor.sh`) checks `systemctl --user is-active cicada-backend.service` on Linux in place of
the launchd agent. Where there is no `make` (a minimal server) or no Makefile (a Homebrew keg), `install.sh` names
`bash <repo>/scripts/doctor.sh` as the next step instead (`doctor_hint`).

## `~/.cicada` on a server

The same layout as on a Mac, created by the backend and the CLI. The ones that matter headless:

- `api_token` (0600): the master token. It never leaves the server; another device gets its own (`devices/`).
- `devices/devices.db` (0600): the person's device tokens, hashes only (phase 2).
- `secrets.env` (0600): provider keys, the person's.
- `remote/`: the G135 listener's token store and settings (off by default).
- `sleep/<bank>-<hash>/`: runs, pause sidecars and the write-admission lock.
- `models/`: the search model.
- Per-bank queues and caches: video, reading, captures, previews.

`~/.cicada/bin` launchers are a release-app thing (G182) and do not exist on a source install.

## Sleep on a server

The schedule runs inside the backend (APScheduler, `sleep_scheduler`), from the bank's `sleep_schedule.yaml`, so it
needs no app and no timer unit — and neither does the 3-hourly poll of feeds, calendar feeds and the tier-1 connectors
(`source_polls`, G245; `network.md`), which runs on the home only (a replica or a moving home skips it) and, on a server, needs
`CICADA_ALLOW_FEED_FETCH=1` in the service's environment for the feeds. A run the person starts (`cicada sleep start`, or a client's click) may use a plan.
**A scheduled run uses a plan only when the person said so** (TODO ruling 4b, owner 2026-10-16: "The server should be
allowed to use plans too. Just have to set them up somehow"; "Yeah chat too"): the machine's switch — **on unless the
person turned it off** (ruling 4c, 2026-10-19) — is `cicada sleep schedule --use-plan on|off` here and Settings → Sleep →
*Scheduled runs may use my plan* in the app, beside the words that nightly runs count against the plan's limits. With
it off, a server Sleeps on its schedule with a local model, or with a metered key only when the person chose it as
Sleep's engine (`cicada sleep engine --mode byok`; ruling 31: Auto never falls to a key by itself;
`capture-and-sleep.md`).

### Setting a plan up on a server

```sh
cicada engine connect claude-plan     # Claude Code's own sign-in: `claude auth login --claudeai`
cicada engine connect chatgpt-plan    # the Codex CLI's own device sign-in: `codex login --device-auth`
cicada sleep engine --mode agent      # or --mode codex: what Sleep reads with
cicada sleep schedule --use-plan on   # and let scheduled runs use it
```

`engine connect` runs in the person's own terminal on the server (it refuses from a client, from an agent's shell,
without a terminal and under `--json`, which would hide the prompts). It runs the plan CLI's own sign-in — its link,
its code, its storage — with Cicada's scrubbed environment (a provider key in the shell never turns it metered; the
Codex CLI signs in to Cicada's own `CODEX_HOME`), then asks the backend to probe the plan again. Cicada never sees,
prints or stores the token. Where `claude auth login` cannot finish, `claude setup-token` on any machine prints a
long-lived token the person sets as `CLAUDE_CODE_OAUTH_TOKEN` in the unit's own environment (`systemctl --user edit
cicada-backend.service`); Claude Code reports it as `authMethod: oauth_token`, which reads as a signed-in plan.

**Readiness is said, not guessed** (owner decision 2, 2026-10-16). `cicada engine list` says each engine's state in
words — `key set` / `no key`, `signed in (<plan>)` / `not signed in` / `not installed`, `running` / `not running` — then
what a run you start and a scheduled run would use, and whether scheduled runs may use the plan. While a schedule is
on and a scheduled run would have no engine it may use, `GET`/`PUT /sleep/schedule` carry `warning` and `warningCode`
(`engine_readiness`: `no_engine`, `plan_signed_out`, `plan_not_chosen`, `local_down`), and `cicada sleep schedule`,
`engine list` and Settings → Sleep say it with the fix — connecting a plan first. `ask` on a machine with no engine
says so and names the pages it found, never a keyless call.

## Commits with no git identity

A fresh server has no `user.name`/`user.email`, and git refuses to commit; a fresh Mac has none either, and git guesses
one from the account (its full name and `user@hostname`), so every commit of a bank handed to someone else would carry
both (G203). `git_service.ensure_commit_identity_sync` runs for every bank that becomes active: `scaffold_bank` (startup
and every new or copied bank) and `run_bank_migrations` (every runtime switch, the demo's two doors included, before any
migration commits). It fills, in the bank's own config, **only the half nobody configured** with the neutral value
(`user.name Cicada`, `user.email cicada@localhost`). Each half is asked of git with `user.useConfigOnly=true` and the
other half stood in, so a guessed half counts as missing; `EMAIL` counts as a configured email, since git honours it.
A configured half is the person's choice and stays: a global `user.name` with no email commits as that name with the
neutral email, rather than having the name hidden in this bank. It never writes `~/.gitconfig` and never rewrites a
commit already made: a bank's older commits keep the author they were made under. `install.sh`'s first commit asks the
same way, half by half. Who wrote a change
is the `Cicada-Author` trailer's job, not git's author field, so nothing about provenance changes (the readers are in
`storage.md`, "Git — versioning and provenance").

**A verify run on a headless host (2026-10-22).** The verify skill (`.claude/skills/verify-cicada/`) runs Sleep on the
plan through `claude`. On a Linux host with no keychain the plan signs in through `CLAUDE_CODE_OAUTH_TOKEN`: export it
in the shell that runs `cv launch`, and `cv` hands it to the engine's `claude` child alone, through a 0600 file in the
run dir, never the scratch backend's environment; `cv cleanup` deletes the file and masks the value in the evidence.

## Clients on other machines (phase 2)

**A phone or another machine pairs by code (G212, 2026-10-22):** `cicada device pair [--kind capture|full]` (or the
app's QR) shows a one-time code; the device trades it once at `POST /pair` for its own token — a phone's is
capture-only (`api.md`, "A phone is capture-only"). The QR names Cicada's own tailnet node's HTTPS address when the
node serves (ruling 51g, "Cicada's own tailnet node" below); else this machine's tailnet address for the backend only
when the person already serves the backend port to their tailnet themselves, e.g. `tailscale serve --bg --https=8443
8000` — tailnet only, never funnel; the backend still binds 127.0.0.1 and Cicada runs no tunnel command except that
one serve and its off, on the person's click (below), and the connector's own funnel and its off (ruling 59, `network.md`).

**Guided, checked and key-bound (G212, 2026-10-29).** Settings → Devices reads the overlay's state (`GET
/devices/reach`: Tailscale missing, not running, signed out, off, serving or funnelled) and shows the one next step,
the serve as a command to copy — and, since the owner's "Yes, one click" (2026-10-29, `network.md`), *Run it for me*
runs exactly that command and *Stop serving* that one mapping's off, never a funnel; *Check again* fetches the served address the way a phone would and names the step that
failed (the name, the overlay, the backend, something else answering). A phone pairs with a proof of its Secure-Enclave
key, so its token is useless off the phone (`api.md`, "Key-bound device tokens"). A computer client stays unbound for
now: its hooks, MCP server and CLI share one token and the hooks are stdlib-only, so none of them can sign yet.

Owner rulings 2026-10-16 (TODO ruling 28): per-device tokens; the transcript rail amended; a tailnet device of the
person's counts as local for the G198 trust list.

**On the server**, once: `cicada device add <name>` (the person's own terminal; `POST /devices` with the master token
does the same; its answer's `sameName` lists the active devices already called that, and the command warns — two
devices may share a name, but the list then cannot tell them apart). It prints the device's token once and keeps only its hash. `cicada device list` shows each device and
when it was last used; `cicada device revoke <id>` ends it at once. The master token (`~/.cicada/api_token`) never
leaves the server, and a device token can neither issue nor revoke one.

**On the client** (the person's Mac, say), two settings and nothing else — set by the person, or (phase 3) by the
app on the person's click in Settings → Devices, which puts `$CICADA_HOME/api_base` in place when Cicada next opens
and writes `device_token`, both 0600:

- `CICADA_API_BASE` — the address the person's own overlay gives the server (`https://…` for any host; plain `http://`
  only to a loopback address, i.e. an SSH tunnel's local end). Set where the hooks, agents and shells inherit it.
- the device token in `~/.cicada/device_token` (mode 0600), or `CICADA_API_TOKEN`.

A Linux client gets the code, the hooks and the command with the server's own one line, run with `CICADA_API_BASE`
exported (`install.sh` then installs no backend; the summary names the device token, not a master token). On a Mac,
the app's Settings → Devices → *A server*, or Homebrew's `cicada-setup` with `CICADA_API_BASE` set.

Unset, every client behaves exactly as on one machine. Set, the machine holds no bank — and gets none: `install.sh`
on a client makes no memory folder, writes no `CICADA_MEMORY_PATH` and registers the MCP server without one (owner
decision 4, 2026-10-16); the app in client mode spawns no backend, the only thing that ever made the folder. Every client sends its token
straight to that address: no proxy from the environment, and no redirect followed (`runtime_layout.opener`,
`hook_client.opener`) — urllib would re-send a redirected post as a GET, token included, to wherever it points, and its
200 would read as delivered. A 3xx is the answer: a hook keeps the post in its spool (its log line names the redirect), and a tool call, the
command and `cicada status` say in words where it pointed (scheme and host only) and to set `CICADA_API_BASE` to the
server's own address — an `http://` base the server sends to `https://` is the case a person meets
(`runtime_layout.redirect_text`).

| Client | What it does with a base set |
|---|---|
| Claude Code / Codex Stop hook | Reads the session here with Cicada's own extractor and posts the scrubbed, capped turns to `/capture/session`; ids are minted on the server (one episode per session). A server that is away: the post waits in `~/.cicada/spool/capture/` and a later firing — or any MCP call or command that reaches the server — sends it (`capture-and-sleep.md`, "What waits goes only where it was meant" below) |
| Cursor / Gemini CLI hooks | Post turns to `/capture/turn` as before, spooled in order when the server is away |
| Recall hooks (SessionStart, UserPromptSubmit) | Ask the server's `/capture/hook-context` |
| stdio MCP server | Every tool runs on the server through `POST /tools/call` (the same bodies); pictures named by path are read here and sent as base64; `cicada_repo_context` probes git here (`mcp.md`) |
| `cicada` command | Tool mirrors through the server, `backend` commands to its routes, the bank pinned by name and id; commands that read the memory folder refuse `on_server`; refuses `backend_down` when the server is away |

**Identity, not paths.** Every bank has an `id` in `banks.yaml` (minted by the backend at startup, new for a copy,
kept by a rename). `/healthz` reports the ids, a client pins the server's active bank by name and id, and every
mutating request names both (`X-Cicada-Bank`, `X-Cicada-Bank-Id`), so a write meant for one memory never lands in
another that happens to share a bank name. Ruling 21a's check compares these ids (path only when a side has none).

**What waits goes only where it was meant (G202, 2026-10-22).** The two-device test found a session split across
two memories: a hook's capture waiting offline was delivered to whichever server the client pointed at next. Now:

- Each hook spool entry names its **target** — the address (`runtime_layout.api_base`) and, once heard, the bank id the
  server's capture answer gave (`bankId`, kept per address in `spool/capture/.servers`). A flush sends only the entries
  for the address in use — and, on a computer that keeps a copy, those whose target names the bank it follows, so a
  session follows its bank when the home moves (an entry for another bank, or for no known bank at another address,
  still waits for its own server); a resend carries `bank_id`, and `/capture/session` and `/capture/turn` refuse it with 409
  `bank_mismatch` only when no bank of that server's memory has the id — the address now leads to another memory. A
  bank switch on the server itself files the resend where a live capture of the same session goes (a session is never
  split between two banks of one memory). Entries for another server wait, never dropped; the hook's log line says how
  many and for which host. A session keeps one entry per server. An entry from before (no target) goes where the
  client points, as it did.
- A refused entry is **held** for its own memory (review of #408): counted as waiting for another memory, never in
  front of this server's turns, retried at most every 10 minutes; the address's remembered bank is forgotten, and a
  turn queued behind waiting turns is stamped only after they were flushed, so new captures never carry a refused
  bank. The next capture that lands teaches the address its bank again.
- The app's outbox posts carry the same target (`base`, `bankId` beside the bank's name); a flush sends only this
  connection's, and every write on a server names `X-Cicada-Bank-Id` (ids learned from `/banks`). This Mac sends names
  only, as before.
- Waiting captures are said: `cicada status` (client and local) and Settings → Devices count the hooks' spool and the
  outbox, for this server and for a server this machine no longer uses. A successful stdio MCP call (in the background)
  or `cicada` command flushes what waits for its server, not only a hook's next firing.
- The handshake's Now line names the bank as the roster does (`default`, never the folder) and, on a client,
  `on <host>` (host and port only); a running MCP session whose server or bank changed says so once, in one line, on its
  next reply (`tool_client.where_changed`).

Not fixed here: a device on claims and commits (G181's open item), queued MCP/CLI writes while the server is away, and
two primaries (G132: both mint the same episode ids and both call their bank `default`, and nothing warns).

**What did not change.** Only the server commits (one git writer per bank); the server binds 127.0.0.1; reach is the
person's overlay; no installer creates, copies or logs a credential; the demo guard and the split-brain rule are the
server's, per request. The G135 remote listener is still the door for apps off the person's devices, never trusted to
edit a page. **Sign-in on a server with no app (ruling 32):** an app's sign-in waits for a yes the app would give; on a
headless server the person gives it on the server itself, through the loopback API with the token —
with the code the app's sign-in page shows: `POST http://127.0.0.1:8000/remote/oauth/match` with `{"userCode": "<code>"}`
(and `-H "Authorization: Bearer $(cat ~/.cicada/api_token)"`) says who it is and where it returns, and
`POST …/remote/oauth/approve` with `{"userCode": "<code>", "scopes": ["search","read","record"], "expiresInDays": 30}`
approves it; `GET …/remote/oauth/requests` lists what waits (times only) and `…/requests/deny-all` clears it.

## The Mac app as a client (phase 3)

Settings → Devices → *Where your memory lives*: **This Mac** (as always) or **A server** — the address the person's
overlay gives the server and this device's token from `cicada device add`. Nothing is written until the server
answers: `GET /healthz` (open) proves it is Cicada, `GET /devices` with the token proves the token and names this
device. Then the app writes `device_token` and the address to `$CICADA_HOME/api_base.next` (0600) and offers *Restart
Cicada*; at the next launch, before anything resolves, `ServerConnection.applyPending` moves it into `api_base` (or
removes `api_base` for This Mac) and the app resolves once (`ServerConnection`, like `CicadaRuntime`), so the Store, its
disk cache (one per connection), the event stream and every reader switch together. `CICADA_API_BASE` in the app's
environment wins and locks the choice. `api_base` makes this Mac's hooks, stdio MCP server and `cicada` command clients
(`runtime_layout._raw_base`, read on every call), which is why the click never writes it directly: the agents and the
app switch at the same launch, never one before the other. A file that is not UTF-8 still makes the Mac a client with an
invalid address (capture spools), never This Mac. Choosing This Mac again removes the address and keeps the token.

On a server the app:

- talks only to that address, with the device token (never the master token); an address that breaks the rule
  (https, or http to loopback only) sends every request to an unresolvable name — never falls back to this Mac's bank;
- starts no backend of its own, offers no *Keep memory working* install and repairs no service after an update; a
  background service left from This Mac is stopped at launch (`launchctl bootout`, plist kept, so This Mac again, the
  next login or *Turn on* brings it back), so nothing keeps serving this Mac's bank while everything here points
  elsewhere;
- sends the readers' bytes (bookmarks, Safari tabs, Notes, watched folders, Calendar, Contacts, tab groups, YouTube
  history, Messages, Wispr Flow) to the server, and keeps a post the server did not take in `$CICADA_HOME/spool/app/`
  (`ReaderOutbox`: 0700/0600, named by route + memory (server, bank name and id, G202) + body hash, ≤ 200 posts / 64 MB / 7 days; no answer, 401/403,
  409 and 5xx wait, 400/404/405/413/422 are dropped; a stopped run's post — the person's Cancel, or a bank switch
  replacing a reader's run (G183(d)) — never waits). A newer post on the same route and memory never overtakes one
  that waits: those go first, and while one still cannot land the newer waits behind it (a snapshot replayed late would
  put the server back to an older state). It is flushed oldest first when the event stream connects again
  (and by *Send now* on the Devices page), **lane by lane** (route + memory, owner decision 6, 2026-10-16): no answer
  or a refused token (401/403) stops the flush, but a post the server answered and did not take — another memory's
  409 after a bank switch, a 5xx — waits with the newer posts of its own lane while the other lanes, the active
  memory's among them, still go; the readers keep their cursors and read again, so the outbox is the fast
  path and the server's dedup makes a resend harmless;
- refuses the demo (`ServerLinkError.demoStaysLocal`, before any request): a demo is a This Mac thing.

**Settings → Devices** (Customize, after Agents; From anywhere is its last group since the Hyrum audit's B1): *Where your memory lives* — the choice above and, only while
this app runs on a server, "This app is using <host> now.", reachable or not and as of when (`/healthz`, every 30 s
while open), and how many captures wait on this Mac (the outbox and the hooks' spool, G202) — plus, on either mode, those kept for a server this Mac no longer uses — and *Your devices*: each
device's name, when it was added and last seen, and *this Mac* on its own row. On This Mac (the master token) the page
adds a device (its token shown once, with where it goes) and revokes one; on a server's client it reads the list and
names the two commands to run on the server (ruling 28.1). Not a Store domain: `/devices` is outside every bank.

**Where memory came from.** What a device posts is stamped `device: <id>` on the server (`device_context`, `api.md`).
The app says so in one quiet word (`DeviceOrigin`, names from `DeviceDirectory`): *from laptop* on a Saved item's
"Saved from" line, in the Reader's header and on each conversation under the entity card's *Where this came from*; on a
server's client, what the server's own machine wrote reads *from this server*, and this app's own posts *from this Mac*.
On This Mac, what this Mac wrote says nothing. The bank picker's menu says *on <host>* above the memories.

## What works headless today, and what waits

| Works on the server, for the server | Works from another of the person's machines (phases 2–3) |
|---|---|
| The REST API, `/healthz`, SSE | The REST API with a device token |
| Claude Code and Codex on the server, captured by their Stop hook | Claude Code and Codex on a client, read there, posted as turns |
| Cursor and Gemini CLI on the server (`/capture/turn`) | The same hooks on a client, spooled when the server is away |
| The CLI and stdio MCP on the server | The stdio MCP and the CLI on a client, through the server |
| Scheduled Sleep on a metered key, a local model, or the person's plan when they allow it (ruling 4b) | The app (Settings → Devices → A server), its readers and their outbox |
| The G135 remote listener, behind the person's overlay | Settings → Devices, and the device on every conversation and save |

Known limits of phase 2: the skills tools (`cicada_skills`, `skills list|propose|create`) act on the server's agent
skill folders, not the client's; `cicada_continue` reads the continuity registry the server keeps (the client's hook
posts its workspace observations with each capture); a client command that reads the memory folder in-process
(`page list`, `graph`, `find`, `inbox all`, …) refuses rather than reading over HTTP.

Linux gaps: `sips` is macOS-only, so image decode and site-capture thumbnails fail with `DecodeError` and those
features degrade. The Neural Engine model is Apple-only. Every app-side reader (browsers, Notes, Calendar, Contacts,
Messages, watched folders) stays on the Mac by design.

## The home publishes its log (G132 phase 1, ruling 51a/d/e — built, off by default)

The first half of phase 1: the machine that holds the bank (the home) can publish its history so a replica (phase 1's
second half, not built yet) can follow it. **Off by default**: on only with `CICADA_SYNC_PUBLISH=on` or
`$CICADA_HOME/sync/settings.json` `{"publish": true}`, which `PUT /sync/publish` writes (the server's own token only;
the Settings → Devices switch arrives with the replica). The environment wins over the file both ways. Off, `/sync/log`,
`/sync/pack`, `/sync/status` and `/sync/publish/from-here` answer a plain 404, nothing is written under
`$CICADA_HOME/sync/`, the capture writers record nothing, and the lifespan, the MCP door and every client route never
read the switch (`test_sync_off_unchanged.py`). **A demo bank is never published**, nor a bank that is not its own git
repository. Every route takes a full device token or the server's own; a capture-only device gets 403.

- **The log** (`sync_log`, `GET /sync/log?since=<seq>&limit=≤1000`): `{bankId, head: {seq, sha}, entries: [{seq, sha,
  parent, at}], more}`. A commit's **seq** is its position on the first-parent chain from the root (the root is 1):
  derived, no trailer, the same on every device holding the same history, and it only grows (no bank writer rewrites
  history). The sidecar `$CICADA_HOME/sync/<bank key>/log.db` is disposable (rebuilt from `git log --first-parent`);
  it catches up from loose commit objects read with zlib (a just-made commit), else one read-only `git log`. The log
  never carries a subject, a path or a title. **A rewritten history freezes it** (51e3): when the last published commit
  is no longer the first parent of what follows it on HEAD's chain (a hand amend, a reset, a rebase), every route answers
  409 `history_rewritten` with its last seq and sha and a sentence, and stays frozen — new commits heal nothing —
  until the person's "publish from here" (`POST /sync/publish/from-here`, the server's own token), which starts the
  sidecar over; replicas then copy the bank again. A failed git read answers 503 and freezes nothing.
- **The pack** (`sync_pack`, `GET /sync/pack?have=<sha>`): a git bundle of `have..HEAD`, or the whole history without
  `have`, built with `git bundle create` into a private temporary folder outside every bank and removed once sent —
  read-only on the bank (no ref, index or lock), and since a bundle holds only committed objects, never a derived index
  or an untracked file. Headers `X-Cicada-Seq`, `X-Cicada-Head`, `X-Cicada-Bank-Id`; 204 when nothing is new; 404
  `unknown_base` for a `have` this home never published (ask again without it); 413 past `CICADA_SYNC_PACK_MAX_MB`
  (2 GB). Only its size and seq are logged.
- **The status frame** (`sync_status`, `GET /sync/status`): `{bankId, seq, log, home: {device, name}, sleep, schedule:
  {mode, enabled, hour, minute, intervalHours, nextAt}, queue: {waiting, parked}, engine: {label}}`. `sleep` is the SSE
  `sleep` event's payload, built by the same function (`sync_status.sleep_event`, which `/sync/events` now calls);
  the queue is episode ids only, never a title; the engine label is `plan`, `key`, `local`, `auto` or `none` (never a
  provider's or model's name).
- **The primer** (51e): `/sync/log` and `/sync/status` bring `_state.md` current first (`state_dictionary.refresh_admitted`:
  it still commits alone, and is skipped while Sleep holds the pages), so a replica never serves an older primer than
  the home's.
- **The capture commit** (`capture_commit`, 51e1): only while publishing, `transcript_capture.write_session` — the one
  writer behind the session, turn and relay capture paths, at the point its write completes — records the path, the
  sha256 of what it wrote and the hash of what the path held before its chain began (`$CICADA_HOME/sync/<bank
  key>/captured.json`: paths, hashes, times). A daemon thread (it ends when nothing waits) commits a path once it has
  settled 10 s, at most once a minute per bank (all due paths in one commit), and only while the file still hashes to
  what the writer recorded: the bytes it checks are the bytes it commits, through a private index
  (`git_service.commit_contents_sync`), so nothing else staged or dirty rides in. `Capture <date>`, manifest lines
  `episodes/<id>.md: created|updated (source: n/a, trigger: sync/capture)`, `Cicada-Author: cicada`, under write
  admission shared, skipped while Sleep writes. A path someone else changed after the writer is dropped and left
  uncommitted; when what the writer wrote over was someone's uncommitted edit, that edit is committed first, alone, as
  `Uncommitted edit kept apart <date>` with no author (trigger `sync/kept-apart`). Kept apart is only ever bytes that
  are neither committed nor a capture writer's: each record keeps every hash its own chain wrote, so when another
  writer's `add -A` (a poll, a Sleep batch) committed one of them meanwhile, the path is clean and nothing older is put
  back on top of it (review of #565). Measured cadence (an owner-bank copy,
  28 captured sessions, 1,090 reply gaps, p50 211 s): a session's busiest hour makes p50 8 / p90 24 / max 41 commits.
  The capture path itself still commits nothing and runs no model. Each capture commit moves `git_head`, so the app's
  `version` event and the ETags keyed on it move with it.
- **Idempotent tool writes** (51a): `POST /tools/call` takes an `Idempotency-Key` on a mutating tool (cli_map's
  `mutates`), scoped by the device (or `server`) and the pinned bank id, under the route `/tools/call:<tool>`, kept 8
  days (`idempotency.TOOLS_TTL_S`; every other route keeps a day). A resend replays the first answer; a refusal (a
  `REFUSAL_CODES` code) or an error is never kept, so it runs again. A read is never keyed. While publishing, the reply
  adds `seq` — the home's head once the write committed — and a body's `base_seq` is recorded beside it in the sidecar
  (`bases`), never enforced. Off, the reply is byte-for-byte what it was.

## A computer keeps a copy (G132 phase 1 B, ruling 51a/d/e2 — built, off unless set)

**The mode.** `runtime_layout.mode()` is `local`, `client` or `replica`. Replica: `CICADA_REPLICA_OF` (else
`$CICADA_HOME/replica_of`, one line, 0600 — `PUT /sync/replica` writes it with the device token after checking the
home answers with that token and publishes a memory that is not a demo), the same address rule as `api_base` and the
device token in `$CICADA_HOME/device_token`. **A copy sends its home that device token and nothing else**
(`runtime_layout.replica_token`): never `CICADA_API_TOKEN`, which can hold this computer's own master token, and never
the master token itself — the follower, its event stream, the outbox, the forwarded app writes, `GET /sleep/status` and
the hooks' capture all read the one function. With no device token (or one that is not a `cic_dev_` token, or is the
master token) the copy fails closed: status `no_token`, in words, and nothing is copied or sent
(`test_replica_tokens.py`, set up by environment and by file). Both a client address and a home set: **client**, and
`mode_conflict()` says so
in words (logged at start, shown by `GET /sync/replica`). Unset, nothing changes (`test_replica_off_unchanged.py`): the
mode is what it was, the lifespan schedules as before, the route table and the guard are inert, no thread starts, and
a home that does not publish adds no header.

**What a replica runs.** Its own backend on loopback, with a lifespan of its own (`main._replica_lifespan`): no
scaffold, migration, owner seed, schedule, catch-up, poll, connector sync, remote listener, Telegram or reindex job —
only the query embedder's warm-up, the words index and the follower. **The backstop** (`replica_guard`) refuses every
bank writer outside the follower's apply (`replica_guard.applying()`): git's write subcommands and `.git` writers
(`git_service._git_sync`, the private-index commit), `markdown_parser.write` / `write_new` (and so
`episode_ids.create_episode` and every capture writer), with `ReplicaReadOnly` (a `PermissionError`; under git also
a `GitError`, which every caller handles); `state_dictionary.refresh` is a no-op (`reason: replica`), so `GET /state`
serves the home's `_state.md`. Every GET route walked on a copy writes nothing and none answers 500
(`test_replica_get_routes_write_nothing.py`).

**Bootstrap and follow** (`replica`). With no copy: the home's `/sync/status` (bank id and name), the whole
`/sync/pack`, `git_service.bootstrap_from_bundle_sync` into `<root>/banks/<name>` (`-copy` when the name is taken),
registered in `banks.yaml` **under the home's bank id** with `replica: true`, and made active; every other bank on the
computer is left as it was, inactive. The marker `$CICADA_HOME/sync/<bank key>/replica.json` (`{home, bankId, seq,
sha, appliedAt}`) is this computer's alone. Then a reader thread holds the home's `/sync/events` open: a `version`
whose `git_head` is not the copy's wakes the follower, and each `sleep` event is kept as the home's frame. The follower
also wakes every 10 s by itself, and on a write's `seq`. It asks `/sync/pack?have=<copy's sha>` and
`git_service.fast_forward_sync` applies it under the bank's write lock: fetch into `refs/cicada/home` (`fetch` is now
a write subcommand), **the ancestry checked by the copy itself** (`merge-base --is-ancestor`, never a seq trusted),
a dirty tracked file refused, each changed file written atomically (a temp file beside it, fsynced, `os.replace`) and
each removed one unlinked, then `update-ref HEAD <new> <old>` and the index brought to it. The page cache and
`bank_index` are invalidated, the words index catches up inline (`ensure_fresh(wait=True, max_age_s=0)`), and the
meaning index catches up in the background from the changed episode stems only (`index_episode_stems`; a changed
entity page runs the hash-skipping sync). Offline it backs off 1 s doubling to 60 s. A 401/403 (a revoked device)
stops it at once: status `revoked`, nothing more fetched or sent. A rewritten home (409 `history_rewritten`) or a
head that does not descend stops it (`home_rewritten`, `diverged`) and says so — unless the home's `purged` counter
(ruling 98, an emptied Recently Deleted) is past the copy's: then the copy is thrown away whole and made again, so the
old history cannot come back; otherwise only the person's "Copy again"
(`POST /sync/replica/recopy`) writes the home's tree over the copy. Only seqs, counts and timings are logged.

**Writes are transactions** (`tx_outbox`, `$CICADA_HOME/spool/tx/`, 0700/0600, oldest first). Three doors:

- **The tool door.** cli_map's `replica` column says where a tool runs on a copy: every `mutates` row and the reads
  of the stores the home keeps outside every bank (`cicada_video_queue`, `cicada_reading_queue`,
  `cicada_explore_queue`) are `home`, every other `local`. The stdio MCP server and the `cicada` command send a `home`
  row to this computer's own backend (`tool_client.call(local=True)`; the CLI after its ruling 21a probe and
  `require_person`), whose `/tools/call` keeps it in the outbox and sends it to the home's `/tools/call` with its
  `Idempotency-Key` and the bank id. The home's answer comes back; its `seq` wakes the follower and the reply waits up
  to about 2 s for the copy to reach it (read-your-writes). Unreachable: "Queued for the home…" (`code:
  queued_for_home`), sent in order when the home answers again. A replica's transaction (it carries `base_seq`) that
  saves an episode — a note, a link — commits alone at the home under its harness, as a remote save does (R-R11
  widened to a copy's writes: **ruling 51e4**, acting owner 2026-10-29, pending the owner's confirmation), so the copy
  can read it back; a save made on the home itself (its stdio MCP, its own command line) stays uncommitted until
  Sleep, byte for byte.
- **The app's REST writes** (`replica_routes`, hand-written, every non-GET route; `replica_forward`, one ASGI
  middleware): `forward` (the same route at the home, keyed, naming the home's bank id; 503 `home_away` when the home
  is unreachable, nothing changed), `capture` (the same, but kept in the outbox and answered 202 `queued` while the
  home is away), `refuse` (409 `replica_read_only`: bank lifecycle, devices, the remote listener, publishing,
  maintenance runs, the home's source sign-ins), `local` (this computer's engine sign-ins, search model, skills
  folders, sealed traces, reads computed here). The app's bank name is checked against the copy first; only this
  computer's own token is accepted. A home that publishes adds `X-Cicada-Seq` to every write's answer, so a forwarded
  write waits for the copy to catch up too. `test_replica_routes_inventory.py` fails on a route the table misses.
- **The hooks.** On a copy, capture goes to the home the way a client's does (`hook_client.captures_elsewhere`,
  the existing spool and its targets); recall reads this computer's own backend, the copy. **What waits is sent by the
  backend, not by the next firing** (B3, 2026-11-24): after every catch-up the follower sends the hooks' spool to the
  home through `replica.request` — the same transport as the outbox and the follower itself (direct, the door, the
  relay) — session and turn entries only, in order, and tells the home what is left. **A hook that does not know it is
  on a copy** (its `$CICADA_HOME` is not the folder holding `replica_of`, or the copy was set in the backend's
  environment alone) posts a transcript path to this backend; `replica_forward` hands that to `replica_gateway`, which
  reads the one transcript under the harness root and keeps the session in the same spool (`200 queued`) instead of the
  old `409 replica_read_only`, which the hook logged and let go. `test_machine_capture_sync.py` pins both, on a copy and
  on a plain client: one waiting episode at the home, `device` the capturing machine's, exactly once, after a home that
  was away, a 202 whose write then failed, and a home that restarted after its 202.
- **A session its own hook kept for this backend goes when the backend is up** (B3, 2026-11-25). The follower sends
  `/capture/session` and `/capture/turn`; an entry of `/capture/transcript` (the hook's own request to this computer's
  backend, kept while the backend restarted — the dev auto-update does it every few commits) names a file the home cannot
  read and used to wait for *another session to end here* so a hook could resend it: on a copy it held the machine's
  `unsent` count, and so the chip's light, for weeks. `local_spool` (a daemon thread started with the backend, in either
  mode: first pass 5 s after the start, then each minute while one waits, three a pass) takes an entry only when its target
  is this backend's own loopback address and port (another port or address waits for its own server). **One path, two
  ends:** on a copy `replica_gateway.keep_session` (what the route answers a live request with) reads the one transcript
  under the harness root and keeps the session as a `/capture/session` entry for the follower, which is woken; on the home
  or a single computer `routers.capture.transcript_job` (the writer the route runs) writes it into its own bank. They differ
  only in where the session lands, which is what the mode already decides for a live request; neither opens a path the
  harness-root check refuses. A gone, refused or empty transcript finishes — removed, counted in `rejected`, never retried;
  a demo-only bank or a failed read leaves the entry for the next pass. The marking rules hold (removal under the spool
  lock, only the file that was sent), so the hook's own later resend and this thread may meet on one entry: one episode.
  The counts fall as entries go and the follower re-announces them at once. `test_local_spool_drain.py` and, with a real
  backend restarted on the measured state, `test_machine_capture_sync.py` pin it.
- **What a device says it holds (`unsent`).** A copy adds `unsent` (`{waiting, held, rejected}`: its outbox and its
  hooks' spool, counts only) to `POST /sync/devices/me` whenever the numbers change; a plain client adds it to each
  `/capture/session` post (the others it still holds, not the one being sent). The home keeps it beside the device rows
  (`device_unsent`, `$CICADA_HOME/sync/device_unsent.json`, outside every bank) and `GET /devices/status` serves it per
  device as `unsent` (waiting + held; `null` = that machine never reported, always for the server's own row).

The outbox keeps hook_spool's rules: no answer, 401/403, `sleep_writing` and 5xx wait (and stop the flush, so order
holds); 400/404/405/413/422 are dropped and counted; 409 `bank_mismatch` is held aside and retried every 10 minutes;
any other refusal (the item was answered elsewhere) leaves the outbox and is kept in `rejected.json` by id, tool or
route and code, never its arguments (the G132 g1 gate's first answer: shown, never silently lost). An entry expires
after 7 days, a day before the home's key.

**Reads are local; §3a holds.** MCP read tools, the handshake (built from the copy, R12 and the budget unchanged), the
app's pages and `/search` answer from the copy. `/sync/status` on a copy is the home's frame (Sleep from the home's
own events, schedule, engine label, name) with the copy's seq and queue and an `outbox` block beside it (counts: this
device's transactions, held, rejected, and its hooks' captures waiting); the SSE `sleep` event is the home's payload
plus the same `outbox`; `GET /sleep/status` is the home's (503 `home_away` with the last frame when it is away); the
inbox and the queue are the copy's files, so at the same seq they are the home's (`test_replica_two_machines.py`).
"Sleep now" pressed on a copy is the home's `POST /sleep/trigger`.

`GET /sync/replica` (a full device or this computer's own token) says the mode, the follower's words, seqs and how far
behind it is, and the outbox counts; `PUT`/`DELETE /sync/replica` and `POST /sync/replica/recopy` are this computer's
own token only (`auth.MASTER_ONLY_WRITE_PREFIXES`). A change of mode takes effect from the backend's next start.

**Entering and leaving safely (reviews of #566 and #567).**
- *The mode is the one the backend started in* (`replica_guard.freeze()` in the lifespan): writing or removing
  `replica_of` while it runs changes nothing until `POST /sync/replica/restart`. `PUT /sync/replica` answers 409 while
  Sleep runs or a write is in flight, before anything is written; the restart waits for an apply in flight (the
  follower stops taking work and the bank's write lock is taken before the process image is replaced).
- *Leaving.* The bootstrap records the bank this computer had open (`previous`, in the marker and on the copy's
  registry record). `DELETE /sync/replica` — and, at the latest, the first start in local mode (`replica.leave_copy`)
  — makes it active again (else the first bank that is not a copy, else the root's own memory). A copy is never
  written outside replica mode: `replica_guard` also refuses every writer while the active bank is a `replica: true`
  one, and `bank_registry.activate_bank` refuses to open a copy unless the computer is in replica mode. The follower of
  a backend whose `replica_of` was removed stops at once (`stopping`) and never copies again.
- *An apply cut short* (the process killed, a restart, a git refusal) is finished by the next one: the apply journal
  `.git/cicada-apply.json` (`{old, new, whole}`) is written before the first file; `finish_interrupted_apply_sync` — run
  before every apply and by the follower first — rewrites `old..new` from `new`'s blobs with no dirty check, moves HEAD
  to `new` from wherever it is, resets the index and drops the journal. A first copy cut short is taken up again
  under the same bank and id, never a second `-copy`; the follower asks for what is new since the copy's own HEAD.
- *A forwarded write that timed out* answers 503 `home_unsure` ("may or may not have been saved there"), and the same
  write sent again within an hour reuses its `Idempotency-Key`; only a home that was never reached answers
  `home_away` ("this was not changed").
- *Keys outlive the outbox.* `/capture/note`, `/capture/file` and `/sources/save` keep their keys 8 days, as the tool
  door does (`idempotency.LONG_ROUTES`); every other capture route is one write by its own content (a session's id, a
  source's items), which `test_tx_outbox.py` lists route by route.

Known limits of phase 1: a copy's media files and pictures posted from it live at the home (outside every bank) and
are not copied; `cicada_continue` reads this computer's own continuity registry; `cicada_ask` uses this computer's
engine; an interactive app write made while the home is away is refused, not queued (phases 4/5).

## Moving the home (G132 phase 2, ruling 51a — built, only while a memory is shared)

Owner, 2026-10-29: *"Changing the 'main machine' should be easy"*; *"Sleep page on the app should show the selected
device running consolidation and you should be able to easily switch."* One concept, **the home**: the device that
orders every write and runs Sleep. `home_move` moves both together, or neither. **Unset or off, nothing changes:** a
computer that publishes nothing and keeps no copy writes none of the files below, starts no thread, and answers
`GET /sync/home` with `{"shared": false}`; the app draws nothing new. **A demo bank never moves** (it is never published
or copied, and a move on one is refused).

**The record** (`home_record`, `_home.json` at the bank's root, committed alone through `commit_contents_sync` — exactly
its bytes, nothing staged rides in — under `Cicada-Author: cicada`, trigger `sync/handoff`): `{v, bankId, term, kind:
move|take-over, seq, after, from: {device, name}, to: {device, name}, at, signer, key, sig}`. `term` grows by one per
hand-off (no record is term 0). `seq`/`after` are the last commit the old home ordered — on a take-over the taker's own
head, the take-over point. `sig` is ES256 over the canonical JSON of the rest, by the signer's key; a reader accepts the
record only when the signature holds **and** the key's thumbprint is the one the registry holds for that signer. Ids
and the names the person gave, never an address or a token. Every device learns the new home **from the commit
itself**, at the same seq.

**The signing key** (`device_key`): a P-256 key in `$CICADA_HOME/sync/device_key.pem` (0600), made the first time this
computer needs one; its public half is registered in the device registry (`sign_jwk`, set once, never moved). **Why a
file and not the Keychain or the Secure Enclave:** the backend writes the record, and it runs headless too (a Linux
server, the launchd agent with no app open), so a hand-off must not wait on the app; a Keychain item that a background
process creates or reads raises the person's Keychain prompt; and the master token, which already lets its holder do
anything on this computer, is a 0600 file in the same folder, so the key adds no weaker point. A full computer's
*token* stays unbound (`FULL_DEVICE`, unchanged): its hooks are stdlib-only and cannot sign each request; the record
needs one signature per hand-off, which the backend makes. The app may later wrap the key in its own Keychain item.

**The registry moves with the home** (`device_tokens`, outside every bank). Tokens are issued by a home, so a new home
must accept the devices the old one issued: every full device mirrors the group's registry from its home
(`GET /sync/devices`, full devices and the server's own token, only while shared; kept in `$CICADA_HOME/sync/<bank
key>/devices.json`, 0600) — ids, names, kinds, revocations, each token's **sha256** (a verifier of a 256-bit secret,
never the token), the phone's bound-key thumbprint, the public signing key, the address, how far its copy is. A replica
asks again whenever the home's answer to its announcement carries a different registry digest. A new home takes the
mirror into its own store (`import_rows`: upserted by id, a revoke never undone, `is_self` only its own row), so every
token keeps working there. **The home has its own row** (`is_self`, made on the first share, never listed among "your
devices"): the id the record names, the key it signs with, and the token it sends once it follows another home
(`$CICADA_HOME/sync/self_token`, 0600). Pairing codes are never shared: a new device pairs with the current home.

**How a replica learns the new home's address (phase 2, before the relay):** from the registry, never from the bank.
Each replica announces itself to its home after every catch-up (`POST /sync/devices/me`: its signing key, its address,
the copy it keeps and its seq). Its address is `CICADA_DEVICE_URL` when set (checked like `CICADA_API_BASE`), else the
address this computer serves on the person's tailnet (the Devices page's reach step, read at most every five minutes),
else none — and a device with no address is never offered as the home. Addresses stay out of the bank's history, so
phase 3's relay replaces them without a commit.

**The move** (`POST /sync/home/move {device}` on the home — the person's own token or one of their full devices; a
copy's Sleep page forwards it; `cicada home move <device>`). Checked first: shared, not a demo, this computer is the
home, nothing pins its part in the environment (`CICADA_REPLICA_OF`, `CICADA_SYNC_PUBLISH`), the target keeps a copy of
this memory, has an address, and answers `/sync/peer` with the home's own token. Then, in the background:

1. The target catches up — to within 25 commits, for at most 5 s (a copy that streams forwarded saves never reaches the
   head exactly; it takes the rest after the record anyway).
2. **The doors close:** `$CICADA_HOME/sync/handoff.json` `leaving` (fsynced). From that instant no new write is admitted
   here: the app's writes and the tool door's answer 503 `home_moving` with the sentence, Sleep starts no run, and the
   stdio MCP door refuses a write in words. A device's outbox and the hooks' spool keep a 503 and send it again — to
   the new home, once they follow it.
3. **Sleep parked** (51a): a running Sleep is cancelled at its next safe point (never mid-write; what it filed stays
   filed); a paused run is ended (its record lives on this computer only); the queue is untouched. Not at a safe point
   within 10 minutes: the move is called off.
4. Writers admitted before the close finish their whole write and commit (`write_admission.wait_for_writers`, Sleep's
   own wait, ≤ 60 s) — as under Sleep's window, a write is never cut mid-way. **Then the bank is sealed**
   (`handoff.json` `sealed`): every bank writer is refused (`replica_guard.blocks`, in the writers themselves) but the
   hand-off's own commits.
5. What is still uncommitted is carried: every capture record committed (`capture_commit.sweep(everything=True)`), then
   any other uncommitted file — a save made on this computer, which stays uncommitted until Sleep, a hand edit, a tracked
   root file changed by hand — in one commit of its own, **with no author** (`Uncommitted edits carried to the next
   home`, trigger `sync/handoff-carry`, the kept-apart convention), so the next home has it and this computer's tree is
   clean when it starts following. `_state.md` is put back to what HEAD holds instead (a cursor the next home
   regenerates, which commits alone and never travels as an edit); the schedule and an untracked file at the root (a
   migration's marker) stay this computer's.
6. The record naming the target (term + 1), signed by this computer, **is the last commit this home makes**;
   `handoff.json` says `left`.
7. The target fast-forwards to it like any commit, verifies it (signature + the registry's thumbprint for the old home)
   and **promotes** itself: `promote.json` first, then the registry taken into its own store, its copy made its own
   bank (`replica: false`, the marker removed), publishing on, the old home's schedule adopted (Sleep moves with the
   home), `replica_of` removed — and it starts again in place (`os.execv`), as the home. What it queued in its own
   outbox while the old home was closed is then applied here, in order, through its own doors (each keyed once), and
   the hooks' `/capture/session` and `/capture/turn` entries naming its own bank go the same way
   (`home_move.drain_own_spool`, at start, whether or not `spool/tx` exists); another bank's entries wait.
8. The old home, once the target answers `/sync/peer` as the home of that term, **demotes** itself: `demote.json`
   first, then its own token as `device_token`, its bank marked a copy (in place, with a marker), publishing off,
   `replica_of` = the new home's address — and it starts again in place, following it.
9. Every other replica re-points the moment the record reaches it (`home_move.after_apply`, after every catch-up):
   the registry gives the new home's address, written to `replica_of` (read on every request), so its follower and its
   queued transactions go there. A replica that was off finds the new home itself: its home answers 404 (it no longer
   publishes) or not at all, and after `PEER_AFTER_OFFLINE_S` (20 s) it asks every device of the group with an address
   (`GET /sync/peer`) which one is the home under a newer record.

**One orderer at every instant.** A computer admits only while it is the home *by its own durable evidence*: local mode,
publishing this bank, no `handoff.json`, and its history's last record not naming another device. Every step that
changes that evidence is written before the step that depends on it, so a crash anywhere leaves at most one device that
may admit: cut before the record committed, the old home's next start undoes `leaving`/`sealed` (`finish_at_start`,
before its mode is read) and it is the home again — the target never saw a record, so it never promoted; cut after (or
an error after the commit landed), the record names the target, the old home stays closed and goes on demoting
(`resume_after_start`); the target cut mid-promotion, or the old home mid-demotion, finishes its journal first thing at
its next start (idempotent), and until then it is still a replica and admits nothing. Between steps 2 and 7 nobody
admits — that is the write downtime. **A target that never comes** (it died for good after the record): after a
minute the old home's Sleep page offers to take the memory back — only while the target does not answer as the home,
on the person's OK; nothing is behind (it made the last change), and it commits a take-over record of the next term
naming itself, so a target that does come back later is fenced like any old home. **The person's
confirmation stands in for a quorum Cicada does not have:** with two devices that cannot see each other, only the
person can say the other is gone; the term makes sure the history never forks into two that are both kept.

**A lost home** (`GET /sync/home/take-over` then `POST /sync/home/take-over {behind, confirm: true}`, this computer's own
token only; `cicada home take-over`). Only on a copy, only while its home does not answer (a fresh 3 s ask; an answer
means a move instead, said in words), and only on the person's OK after they were shown how far behind it is — "This
computer is N changes behind the last home it saw, <home>, <when>" (the last seq it heard of minus its own; when it
last heard, or caught up) — and only on that number (`behind`; a changed one is shown again, 409 `changed`). It commits
the take-over record itself (term + 1, the take-over point = its own head, signed by its own key; the apply's
exception) and promotes as in step 7.

**The old home comes back.** While it publishes, a home asks every device of the group with an address, at its start
and every minute, whether another holds this memory under a newer term (`check_peers`). The first that does: its doors
close at once (`handoff.json` `superseding`), Sleep is parked, its admitted writers finish, it is sealed
(`superseded`), carries what is uncommitted (step 5) and demotes.
Its follower then meets a home whose history does not hold its head (404 `unknown_base`, or not a fast-forward) and
**reconciles** (`home_move.reconcile`): when the home's record is newer than its own, verified, and its take-over point
is in this copy's history, the commits past that point are **set aside** on `refs/cicada/set-aside/term-<n>` — never
merged, never dropped — and the copy takes the home's history. They are **offered back as transactions**, in the
outbox, applied by the new home through its own bodies:

- **every other change as the call that made it** — the mutating tool calls and the app's writes this computer admitted
  as the home after the take-over point, which a publishing home journals (`admitted_log`, `$CICADA_HOME/sync/<bank
  key>/admitted.jsonl`, 0600, outside every bank, 8 days, only answers that landed; never the video or exploring
  leases, a hand-off, Sleep's controls, devices or banks, and never a route that changes no memory: a saved list's tile
  pictures or the picture search, `NOT_OFFERED_ROUTES`, which once held 123 MB of base64 pictures in 8 days, G273);
- **every episode the range added or changed, as the episode** (`POST /capture/offered`, `offered_episode`): its file
  through the new home's own writer — scrubbed, its id minted there under the id rule, `processed: false` for Sleep,
  never into a demo bank, `offered_from`/`offered_term` recorded — once: its conversation (same `session_id` and
  `source`) or its words already there answer `already`. Calls go first, so a save they make again is not written twice.

What Sleep wrote from those conversations is not replayed: the new home writes it again when it reads them. A copy that
was never that home (another replica that had received commits the taker had not) sets them aside the same way and
offers their episodes; it has no calls to offer. **Counted in words** on the Sleep page and in `cicada home status`
(`set_aside.json`): "N changes made on this computer after <home> took over are kept aside here, never merged. E
conversations and notes and C other changes were sent to <home> to apply; what Sleep wrote from them, <home> writes
again when it reads them."

**Surfaces.** `GET /sync/home` (`home_move.overview`): `{shared, role, term, home: {id, name, me, online, seq, sleep},
devices: [{id, name, me, online, keepsCopy, behind, lastSeenAt, canBeHome}], moving, takeOver, setAside, note}`.
`GET /sync/peer` (an open path that checks the bearer itself against this computer's store and the registry it
mirrored; ids and numbers only). The command line: `cicada home status`, `cicada home move <name or id>`, `cicada home
take-over [--yes]` — ruling 21a's door (the backend's own routes after `/healthz`), refused from an agent's shell
(`require_person`); a take-over shows the lag and asks, `--yes` confirms the number it showed. The app: the Sleep page's
strip (`app.md`). `POST /sync/replica/recopy` that races "Stop keeping a copy" answers 409 `no_longer_a_copy` with a
sentence (review of #567), never a 500.

**Measured** (owner-scale synthetic bank, two real backends on loopback, this Mac at nice 10; see the PR):
12 hand-offs alternating between two computers on an 8,000-entity / 9,000-episode / 470-question bank, a save posted
every 100 ms to each computer's own door throughout. **Hand-off, the request to the new home admitting: p50 6.0 s, p95
6.6 s** (max 7.8) — closing, parking, carrying and committing the record p50 1.1 s / p95 2.5 s; the new home's
fast-forward, check, promotion and restart p50 3.8 s / p95 4.0 s (most of it the backend starting again). **Write
downtime, no write admitted anywhere: p50 8.7 s, p95 10.5 s** (max 11.3) — longer than the hand-off because the copy's
own door is also restarting and its first forwarded saves wait for read-your-writes; through the old home's door p50
8.0 s / p95 9.2 s, its own restart included. Nothing is lost in that window: the doors answer 503 and the outboxes and
spools send again. A write on a publishing home pays for its journal line: `/tools/call` (a backlog item, commits alone)
p50 88.2 / p95 104.9 ms with the journal vs 87.5 / 102.8 without it, 85.0 / 98.3 ms with publishing off (interleaved,
n=80 each, in process).

**Review of #569 (the rules that close the gaps):**
- *Two homes at one term.* A higher term wins; at an equal term (two take-overs at once, a take-over racing a move) the
  lower device id wins (`home_move.outranks`) — the same answer in the peer watch, a copy's search for a home and a
  reconcile, so the loser supersedes itself. A take-over first asks every device of the group and is refused while
  any answers as the home at its term or later.
- *A claim is verified before it is followed.* `GET /sync/peer` returns the device's HEAD record with its signature;
  a copy re-points and a home supersedes itself only on a record that verifies (the registry's key, a signer not
  revoked, this memory, that device, that term). A revoked signer's record never holds.
- *A home never trusts a mirror*: the mirrored registry is consulted only by a copy, is never created by a read, and is
  dropped at promotion (its store holds the group then).
- *What a set-aside home offers.* Each journal line records the commit the call produced (`headAfter`); at a reconcile
  every call whose commit the new home's history does not hold is offered (never a seq compare), the set-aside range is
  where the two histories part (their merge base). The command line's writes on a home are journaled; the remote
  connector's are counted by tool and named in words, never replayed (another device's door would give them that
  device's trust); the remote door refuses writes while the home is closed. An offered conversation that continues one
  already at the new home updates it in place (its later turns kept); one that diverged is kept as its own episode.
- *Crash-safe reconcile:* the set-aside ref, then every offer kept in the outbox (a refused keep stops it, nothing
  rewritten; an offer kept again is kept once), then the rewrite.
- *Applied once across a move:* the home exports its idempotency keys (their sha256 and the answers they replay,
  `GET /sync/keys`); a copy takes them with the registry, and a target takes the closed old home's final set before it
  promotes, so a write sent again after the move replays its first answer.
- `cicada home take-over --yes` needs `--behind N`, the number it showed; a Sleep run that claims its slot after the
  doors closed lets go at once, and a move that finds one running once sealed is called off.

Known limits of phase 2: a phone paired with an old home keeps sending there; its captures reach the new home only
while that computer is up and follows (a copy accepts only its own token for a write, so a phone's post is refused —
phase 4 re-pairs the phone with the group). A transaction a copy queued and the old home applied after the take-over
point is offered back by the old home only if it returns. The remote connector's writes are named, not replayed (they
their episodes are offered like any other). Commits a lost home made that no device received are gone with it — the
lag the person was shown.

## Bringing in a second home (G132, ruling 109 — built: the plan; apply, journal and undo; the seal and the stores; the paired path)

Two homes are two banks of **different bank ids** that hold one person: two computers set up on their own (pairing one
to the other leaves its own bank inactive in `banks.yaml`), or a fresh server beside a Mac that already had a memory. A
copy of the same bank (same root commit) is not this case and is refused with a sentence; a demo bank is never a source
or a target. Ruling 108: the second (B) is brought into the home (A) once, reviewed and undoable, and **A is the only
writer before, during and after**. B is sealed with the move's own states, carries its uncommitted work into its own
history, freezes its head and sends one git bundle over the paired transport; A puts it in through its own writers,
under its flock and `write_admission`, with **zero model calls**; git never merges content. B's history is kept on
`refs/cicada/merged/<bank id>` (never a parent of A's line); packs, backups and moves carry it. B then follows A as a
device, its bank renamed `<name>-brought-in-<date>`, read-only, kept for the 30-day undo.

**The plan** (`bring_in.plan`; `cicada home bring-in <bundle|bank folder> --plan [--sha S] [--bank-id ID]`) is
read-only on both banks and writes only `$CICADA_HOME/merge/<merge id>/plan.json` and `episode_map.json` (0700/0600,
outside every bank). Per item:

| B's episode | Test | In A |
|---|---|---|
| `already` | same `session_id` + `source`, same or fewer words; or the same words anywhere | nothing; mapped to A's id |
| `continues` | same session, one a prefix of the other | `update` when B heard more: A's episode revised in place |
| `diverged` | same session, neither a prefix | its own episode, a new id |
| `new` | none of these | a new id (A mints it at apply: its own day, max + 1) |
| `deleted_here` | A's person deleted that conversation | refused, mapped to nothing, never named |
| `deleted_there` | B's person deleted it | its emptied record; listed when A still has it, for the person's own Delete |

A turn naming something A tombstoned is masked as at any capture. Every B page enters first under its own id, or
`<slug>-<n>` when A holds or retired it; then each **ticked** pair is one `page_join.merge`, its own commit, undoable
alone. Pre-ticked: the person's own page, and the same id after A's redirects with the same type and a shared title or
alias. Never pre-ticked: a shared name only, or a person by name only (same-name people hold doubt). A pair either
bank keeps apart is never offered. Every B claim comes over: sources and evidence through the episode map, a span
re-checked on the text A will hold (same offsets, else located exact, whitespace, case-insensitive, else `reasoning`;
never fuzzy), an id A already uses re-minted `clm_<day>_m<digest>` with `merged_from`. Ledger: per page, after = A's
lines + B's, never fewer. Every other tracked file of B is listed with the writer that carries it, or as regenerated
(`_state.md`, hubs, `_index.md`), or as staying on B.

**Apply** (`bring_in_apply.apply`, run by the home's backend: Sleep's state is its process's own, so only it can park
Sleep; reached through `POST /sync/bring-in/<id>/apply`, below) writes the plan once, from the
folder the plan read at the sha it froze (a moved source or a moved home is refused: plan again). **The window:**
`$CICADA_HOME/sync/merging.json` closes the doors first (`home_move.writes_closed`; the tool door answers 503
`home_merging` with a sentence, an outbox sends it again afterwards; Sleep does not start; `write_admission.holding`
refuses every guarded writer but the merge's own thread), a running Sleep is parked at its next safe point, and the
writers admitted before are waited out. Then one commit per step, authored `user`, trigger `merge/<step>`, trailer
`Cicada-Merge: <id>`: **episodes** (A mints the ids, `received_at` kept, `processed` as B had it with
`processed_by: merge/<id>`, scrubbed and masked by A's tombstones, `merged_from: <bank>/<B id>`; B's longer text of a
conversation A has updates it in place with a `revised` record and re-queues it); **pages** (each under its import id,
claims re-pointed through the episode, page and re-mint maps, each span re-checked on A's text, never fuzzily);
**choices** (kept-apart pairs and redirects, union, re-pointed, then everything beside the pages, below); **joins** (one `page_join.merge` per ticked pair, each
its own commit); **history** (`refs/cicada/merged/<bank id>` fetched through `git_service`, then the closing commit
`Brought in <name>'s memory` with `Cicada-Merged-From: <bank>@<sha>`). The journal (`merge/<id>/journal.json`, fsynced
around each step) makes a crash resumable: a backend that starts with the window open finishes the merge, or takes it
back, before the doors open; every step is idempotent (episodes and pages found again by `merged_from`). **Abort and
undo** put every file the merge wrote back as it was before it, in one commit that names every commit it takes back
(`Undoes: <sha>`, so each join reads as undone in its page's History); when a commit not the merge's also wrote one of
those files meanwhile, they go one commit at a time instead (a join through `page_join.undo`), so that edit stays.
Never a reset; the ref is deleted. The whole undo refuses before writing anything when a file the merge wrote changed
since, naming those pages.

**What comes beside the pages** (`bring_in_choices`, the **choices** step; slice 6). Each kind goes in through its own
store's `carry_in`, ids re-pointed, words scrubbed and masked like any writer's:

| Kind | Lands | When its id is taken |
|---|---|---|
| relationships (`graph_edges.yaml`), held names (`pending_entities.jsonl`) | the page the ticks end on | the same row is left; a name held in both is heard again, its held claims re-minted |
| uploaded pictures, looks (`design/`) with their files | the page's import id: a join moves them, undoing that join moves them back | a look gets `<id>-<n>`; the same picture of the same link is the one here |
| backlog items, site captures and maps | the page the ticks end on (a join moves none of them) | the project's next item id; a capture's id is its lease's, so the same one is left |
| open questions | the page the ticks end on | the next `inbox-<n>`; one already open here, or answered by a tick, is left |
| reminders, groups of saves, the saved-links index, `_preferences.md` | the bank | the next `R<n>`; a group of the same name is that group; a link saved here keeps its page; lines not said here yet |

An answered question needs no carrying: the answer is a claim and an episode. What stays on B, and the review says so:
the records of B's own connections (`sources/` but the index), what its Sleep settled and closed decisions (their undo
reads a commit of B's line), full-size captures (outside every bank) and any file nobody named. **Cut short,** the step
puts back what it had not committed and runs again. **The undo and daily use:** a page or a backlog item the person
changed since stops it; a file everything writes to (the index, groups, edges, held names, maps, preferences, open
questions, reminders, a look Sleep has read) does not: `take_back` removes the merge's own part and keeps what came
after, in the one commit unless another writer came between two of the merge's.

**The source's side** (`bring_in_source`, slice 3): B is sealed with the move's own states (`handoff.json` `leaving`,
then `sealed` once its admitted writers finished, `kind: bring_in`), so every bank writer there raises
`ReplicaReadOnly` with code `home_merging`; its uncommitted work is carried into its own history first and its head
frozen. It hands A a bundle at the frozen sha (`git bundle create`: a read) and its stores (`stores`): the tombstone as
a key set (key and hashes, no word), the vault as token to number, and Recently Deleted. A keeps them in the merge
folder until the **stores** step (first, doors closed, no commit): B's key set joins A's mask as a further set
(`delete_tombstone.carry_in`; `Index.names` checks every set), B's numbers are minted in A's vault and every imported
`[number:<id>]` re-keyed (same length, so spans hold), the digits leave the merge folder, and B's Recently Deleted
entries arrive with their `expires` (restored only where they were deleted). The undo takes the key set, the new tokens
and those entries back. `finish(done)` marks B's bank `broughtIn` in its registry (kept, inactive, never written; not
renamed, since its vault and tombstone are keyed by its name) and this computer follows A (`replica_of`, publishing
off, a restart copies A); `finish(aborted)` unseals; `restore_home` makes B a home again at its frozen sha after a
whole undo. **Packs** carry `refs/cicada/merged/*` in a first copy and in the one pack whose range holds the closing
commit (`Cicada-Merged-From`), and a copy's apply fetches them, so the next home after a move holds them too.

**The routes** (`routers/bring_in.py`, `bring_in_remote`; slice 4). On A, master-only: `POST /sync/bring-in/plan
{device}` (B seals, sends its bundle and stores; A plans; 202), `GET /sync/bring-in` (the running or last job, with its
step), `GET /sync/bring-in/<id>` (the review: counts, the page pairs with both names, the deletes, what comes beside the pages and what stays on B),
`POST .../<id>/apply {ticks}` (B page id to A page id or null; absent, the pre-ticked), `.../cancel`, `.../undo`, and
`GET /sync/bring-in/history` (the Sleep page's History rows, each with `undoUntil` for 30 days). A copy refuses them.
One job at a time, in a backend thread. On B, open paths that check the caller themselves (`home_move.peer_caller`,
as `/sync/peer`) and serve a bring-in only to the device it sealed for: `POST /sync/bring-in/source/seal`,
`GET .../source/bundle`, `GET .../source/stores`, `POST .../source/finish {outcome, token}` (done: B follows A with a
device token A minted; aborted: B a home again), `POST .../source/restore` (after a whole undo). **Which memory B
brings in** (`bring_in_source.source_path`): on a home, the one it serves; on a computer that already keeps a copy of
A (the common case: two computers set up on their own, then paired), its own earlier bank, inactive since
(`banks.yaml` `previous`), never the copy. That one is frozen by a mark (`$CICADA_HOME/sync/bring_in_source.json`),
needs no seal (nothing writes an inactive bank) and no token, and B follows A throughout. Any failure before the apply
tells B to unseal. B out of reach when the bring-in or its undo ends is told by the home's minute peer watch
(`retry_pending`); a home until then stays sealed, admitting nothing. **The offer** (`GET /sync/bring-in/offer?device=`
on A, `GET .../source/offer` on B) says `ready` with a count of conversations, `none`, or `unreachable`, so the app
offers a bring-in only for a computer that has a memory of its own; it writes nothing on either side. **A plan that
aged:** the home may keep writing while the person reviews. An apply the home moved under plans again (three times at
most) and keeps the person's ticks; a pair they never saw is never joined. A plan nobody answered is dropped by the
next plan, and after 12 hours B is told (`PLAN_KEPT_S`), so a computer never stays sealed for a review nobody
finished; the same home may ask again over its own earlier seal, another home is refused `busy`. **Nothing is left
outside a bank:** B's checkout and its stores leave the merge folder after an apply, an undo and a cancel
(`bring_in_apply._tidy`), or a hard delete could not reach them (ruling 98). **The real run:**
`python -m benchmarks.bring_in.two_homes <empty folder> [direct cut-short relay crashes]` starts two real backends on
their own homes and ports with made-up banks, pairs them, and checks the whole path, `kill -9` at each of 15 points,
B down at each end, and the relay, asking both every 100 ms who is a home. CLI: `cicada home bring-in-device <device>`, `bring-in-apply <id>`, `bring-in-undo <id>`.

**Afterwards** B's own bank stays, marked `broughtIn`, for the 30-day undo; then `GET /sync/bring-in/kept` calls it
`removable` and Devices offers to remove it (`POST /sync/bring-in/kept/<bank>/remove`: to the trash, as any bank;
refused before the 30 days). A hard delete's rewrite of every ref, the kept history included, masks by B's carried key
sets too (`delete_tombstone.settled_index`). Logs of the whole exchange carry ids and counts, never a name or a line
(test 13, `test_bring_in_remote`).

**In the app** (`BringInSheet`, `BringInHistoryRows`): Settings > Devices > a computer's Edit sheet > "Bring In…" opens
the review (counts, the pairs ticked where surely the same); the Sleep page's History shows "Brought in <B>'s memory"
with Undo while it lasts.
**The 13 acceptance tests** (synthetic owner-scale pair, `benchmarks/bring_in/acceptance.py`): one writer; episodes;
ledger; spans; joins; whole undo; crash at every journal step; vault; deletes hold; no model; downtime p95 ≤ 120 s;
replicas fast-forward and moves carry the ref; privacy (ids and enums only).

## Direct first, the relay as fallback (G132 phase 3b — built, off unless a relay is set)

Everything a copy says to its home, and every home-move peer call, goes through one transport (`sync_transport`):
direct to the address the person configured — exactly phases 1–2's request when no relay is set — and, with a relay set
(Settings → Devices → Relay, or `CICADA_SYNC_RELAY`; off by default; `wss://`, `ws://` only on loopback), over the
relay when direct does not answer within 2 s or dies mid-request. A read asked again while its first ask is unanswered
waits for that answer (a sleeping home finds no pile of copies) for 20 s, then twice as long after each unanswered ask,
10 minutes at most: the other side may have taken the question and lost it in a restart. The home's link pushes each commit to every device's
mailbox, so a copy catches up while the home is asleep; a write is a sealed transaction the home runs through the same
route and the same idempotency key, so a write sent both ways is applied once. A computer paired over the relay with
no direct address follows `https://home.relay.invalid`. A move works over the relay alone (the three-machine test
moves the home with every direct path cut), and so does a first copy. The backend still binds 127.0.0.1; reach from
another machine is the person's tailnet or the relay. Details, the measured numbers and the threat model:
[`network.md`](network.md), "One transport". `GET /sync/transport` shows the path the last request took, the counts,
the last fallback's time and the bind.

## Cicada's own tailnet node (G132 ruling 51g, 2026-12-04 — the home's node built)

Owner 2026-12-04: *"i think we should go with tailscale as default."* The person's own tailnet is the first route, joined
by a Tailscale node Cicada embeds, so no Tailscale app is needed: `cicada-tailnet` (`tailnet/`, Go on `tsnet`), a child
of the backend (`api/services/tailnet_node.py`). On the person's *Connect* (`POST /devices/tailnet/on`, the master
token's alone) it starts and asks Tailscale for a sign-in link (`authUrl`), which the person opens and signs in with
their own Tailscale account; from then on it starts with the backend until *Turn off* (`/off`, keeps the sign-in) or
*Sign out* (`/logout`). `GET /devices/tailnet` says the state in words: `missing`, `disabled`, `off`, `starting`,
`needs_login`, `running`, and `https` (`pending`, `available` with `url`, or `off` with `httpsError` when MagicDNS or
HTTPS is off for the tailnet).

- **The card after Rex's (owner 2026-12-05).** `login` (the Tailscale account the node last ran as, display only) is
  kept in the switch (`on.json`) so the Mac's card still says who is signed in while serving is off, and is dropped on
  sign-out; signing out while serving is off starts the node just long enough to sign out, so the next sign-in really
  asks. `PUT /devices/tailnet/hostname {hostname}` (master token) is the *Preferred Hostname*: lower case letters,
  digits and inner hyphens, up to 63, `""` back to `cicada-mac`; a running node restarts under it with its sign-in
  kept, and the same name again changes nothing. Every write of the switch is one locked read-change-write through its
  own temporary file (two saves at once once lost the race on a shared `on.tmp`, a 500).

- **A dev Mac gets the program from the auto-update (2026-12-05).** `scripts/dev/auto-update.sh` builds `cicada-tailnet`
  from the pulled commit (`make tailnet`'s tags and flags) into `$CICADA_HOME/bin` when `tailnet/` moved or the program is
  missing, replaces the old one in one step, restarts the backend when the node was running, and logs (never fails) when
  Go is absent (`scripts/dev/README.md`). Before this a Mac that only followed `dev` read `missing` on Settings > Devices.

- **What it serves.** The backend's HTTP API on its HTTPS name (`:443`, Tailscale's certificate), bytes forwarded to
  `127.0.0.1:<port>`, the shape of the person's own `tailscale serve`: the backend still binds loopback and still asks
  every request for its token. And the door's port, forwarded to the loopback door (sealed frames, pairing keys).
  Nothing else; it never funnels. Its one OS socket is WireGuard's UDP socket, on every interface as Tailscale binds
  it, answering only packets sealed with the person's tailnet's keys (the stated exception to the door's "never a
  wildcard"; ruling 51g, g3). No TCP port opens on any interface.
- **What it tells Tailscale.** Coordination (node name, keys, endpoints) and, without a direct path, relayed WireGuard
  it cannot read. Log upload, the peer API and router port mapping are compiled out (`tailnet/build-tags`, which
  `make tailnet`, `make test-tailnet`, CI and `build-backend.sh` all read; a Go test fails a build without them) and
  switched off at start.
- **Who it lets in.** Only untagged devices of the Tailscale user who signed it in, decided by a WhoIs on every
  connection before a byte reaches the backend: another user's device, a tagged device and a device shared in from
  another tailnet are closed. Tested on Tailscale's in-memory control server (`make test-tailnet`).
- **A scratch tailnet, for development.** `tailnet/cmd/scratch-control` runs Tailscale's test control server and a relay
  on loopback (no Tailscale account, no auth key; `POST /scratch/approve?url=<authUrl>` stands in for the person's
  sign-in); `tailnet/cmd/scratch-device` joins it as a phone and pairs by a QR's payload. With
  `CICADA_TAILNET_SCRATCH_TLS=1` and a loopback control server the node serves a self-signed certificate (refused for
  any other control server), which is how verify-cicada drives the row end to end.
- **Its name.** `cicada-mac` / `cicada-server` (`CICADA_TAILNET_HOSTNAME`), never the computer's own name: with HTTPS
  on, a node's name is published in the certificate logs.
- **Its state.** `$CICADA_HOME/tailnet/` (0700, outside every bank): the node key, `on.json` (the switch, a control
  server the person named), `ctl.sock` (0600, the backend's only way to talk to it), `node.log`. An auth key in the
  backend's environment never reaches it (every `TS_*` variable is dropped). `CICADA_TAILNET=off` keeps it shut (the
  suite sets it).
- **Headscale.** `controlUrl` (`https://` only) on `/on` names the person's own control server instead of Tailscale's.
- **A copy runs one too (g2, 2026-12-05).** The same program, switch and routes on a computer keeping a copy (its
  lifespan starts it when the person turned it on there; `/devices/tailnet/*` are `local` in `replica_routes`). The
  home's door says its node's name (`node`, beside `lan` and `tailnet`, in its `R` frame and its registry `door`), and
  the copy's `node` route dials that name on the door's port through its own node: `CONNECT <name>:<port>` on the
  control socket, which the node opens only to an untagged device of the user who signed it in (a WhoIs, the same rule
  as who may come in) and refuses for anything else (this computer, the LAN, the internet, another user's device). The
  sealed door handshake runs inside that stream as on any other route; `/sync/routes` names the route `node`.
- **Where it comes from.** `make tailnet` (and `install.sh` when Go is there) builds `tailnet/bin/cicada-tailnet`; the
  release app carries it in its backend's `bin/` (`build-backend.sh`, from the pinned `go.sum`).

## The route list and the home-network door (G132 ruling 51f — built; on while a memory is shared)

**Amended by ruling 51g (2026-12-04): the tailnet comes first, by Cicada's own node (above); everything below stays
as the fallback.** **Amended by ruling 51h (2026-12-08):** one opt-in hosted service (an encrypted off-site backup
plus a relay mailbox for the phone; off by default, end-to-end encrypted, never Sleep) is allowed; none is built, and
the list below is what runs. A copy's list, in order (g2): **`node`** — the home's door through the tailnet, dialled by the copy's
own node to the name the home's node has there (listed only while the copy's node runs and the home's door named its
node); `lan`; `tailnet` (the Tailscale app's address, when it runs on both); `configured`; `relay`; then the queue. Owner 2026-11-03: no rented server, no cloud mailbox, no Tailscale requirement — *"most people … will not have an always
on server, so only phone and their mac, and i want that to work perfectly"*. A copy (and the phone, for now a capture
device) keeps an ordered list of routes to its home and uses the first that answers: the home's **door** on the LAN,
the door on a tailnet when Tailscale already runs, the configured address, the relay only if set under Advanced — and
otherwise **queues**: reads come from its own copy, writes wait in its outbox and never expire until they reached the
home (*"we sync when a machine is on"*). Earlier routes are re-checked every minute and at once on a network change,
and it moves back as soon as one answers; switching Wi-Fi never re-pairs and fetches only what was missed.

The door is a sealed-frame endpoint a computer opens only while it shares a memory or has a paired device: never the
HTTP API (which still binds `127.0.0.1`), never a token; a device proves its pairing key in its first packet and
anything else is closed without a byte; only loopback, private and tailnet peers; rate-limited. A phone pairs in the
same room through it with the QR's one-time secret. On a server, the door binds loopback and the server's own private
and tailnet addresses only — **never a wildcard, never its public IPv4 or global IPv6** — rebinding when its
addresses change (`CICADA_SYNC_DOOR_HOST` to name them, `CICADA_SYNC_DOOR=off` to keep it shut); its port is kept in
`$CICADA_HOME/sync/door.json`. Details, numbers and the threat model: [`network.md`](network.md), "The route list and
the home-network door".

**What a laptop home and a phone experience (the target household).** With the Mac awake on the same Wi-Fi, a capture
lands in its episode queue at once (~10 ms on loopback) and a copy is told of each commit by the door's watch. With the
Mac asleep (lid closed — the normal state), the phone's captures and a copy's writes wait on that device, reads come
from the device's own copy (as fresh as its last contact), and nothing is lost however long it stays shut; the
moment both are awake and a route answers, everything waiting lands once, in order, and a copy fetches `cursor..HEAD`.
Away from home, nothing reaches the Mac until slice 2 (router port mapping, IPv6, the DHT address record) or the
person's own tailnet; until then, away-from-home captures land at the next time the phone is home with the Mac awake.
No push wakes the phone (that needs a server holding Cicada's push key): it learns of new inbox questions when opened.

## Backup to one of your computers (G282 — built, off by default)

A Linux server that keeps a copy can also keep the backup: on the home, `cicada backup on <its name>`. Its backend's
backup pass (`backup.start`, started with the copy's follower) then pulls dated versions of every memory the home holds
into `$CICADA_HOME/backup/store/` on the server, under the service's own user, and nothing else changes there: no
schedule, power or system setting. `cicada backup status` on the server lists what it keeps; `cicada backup restore
<stamp> --to <folder>` writes a plain memory folder from one version, for when the home is gone. Design, the keep rule
and how a hard delete reaches the versions: `storage.md`, "Backups on another of the person's computers".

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
([TODO ruling 51](../goals/TODO.md), [the plan](../plans/2026-10-29-g132-sync-engine.md), the G132 row's phases); none of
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
partial-replica scope. **Decided in phase 4 (2026-12-01), built on localhost and not deployed:** a device's certificate for its relay-issued name comes by ACME TLS-ALPN-01 through the relay itself, which stays blind ([`network.md`](network.md), "The connector's public address through the relay"). **Decided in phase 3a (2026-10-29), built on localhost and not deployed:** the mailbox's bounds
and expiry, the device-group key's distribution at pairing and its rotation on revoke, and the relay's stack — one
small Python websocket relay with a SQLite mailbox ([`network.md`](network.md), "The relay: built on localhost, not
deployed"). The relay is not yet wired to the follower or the outbox (phase 3b), so the topology above still runs.

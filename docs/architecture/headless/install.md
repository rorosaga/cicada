<!-- Part of ../headless.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Installing a server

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
why ETags are unaffected is in [`api.md`](../api.md) ("Compressed only for another machine"); the headers only choose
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
| `--no-agents` | Passed to `install.sh`: no MCP entry and no hook for any agent. The setup prompt uses it, and the agent then connects itself (`cicada connect`, `mcp/cli.md`) |
| `--fetch-uv` | When `uv` is missing, and only once everything else is here: one pinned build from uv's own GitHub release, its sha256 checked, kept in `~/.local/share/cicada-tools` (found there again by an update, removed by `--uninstall`). No script is piped to a shell and no profile or PATH is changed. The pin is `UV_VERSION` and two hashes at the top of the script |
| `--uninstall` | `install.sh --uninstall` (unit, MCP entry, hooks) when the unit is this folder's, the `cicada` link when it points here, and the code folder (its venv and logs) only when this script cloned it (a mark in its `.git`). Another install's unit is left alone. The memory folder and `~/.cicada` stay |

The script is one function called on its last line, and every child reads `/dev/null`, so `curl | bash` runs nothing
until the whole script has arrived and nothing it starts can read the rest of it from the pipe. The `main` URL works from the next
release on (`main` is 0.3.1 and has no `install-server.sh`); testers before it: `curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/dev/scripts/install-server.sh | CICADA_REF=dev bash`.

**The prompt for an agent (G76, owner 2026-12-22).** `install.md`, the README and the site carry one prompt a person
pastes into their agent. `scripts/dev/test-agent-setup.sh` reads its commands out of `install.md` and follows them on
throwaway machines with the real, signed-out `claude`, `codex` and `gemini` programs: Ubuntu on both architectures, and a
Mac whose developer tools and Homebrew are hidden (`.github/workflows/agent-setup.yml`, a push to `ci/agent-setup`; no
secret, nothing published). No model runs there: it proves the commands, not what an agent decides.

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
- **The app is a cask, not this formula.** `Casks/cicada.rb` installs the notarized release app, which carries its own
  backend (`brew install --cask rorosaga/cicada/cicada`). Removing it stops `com.cicada.backend`, whoever installed
  that service last; it never removes `~/cicada/memory` or `~/.cicada`.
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

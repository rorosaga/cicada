# Install Cicada

Cicada is a memory for your AI agents that lives on your own computer. The easiest way to install it is to let an agent
you already use do it for you.

## Ask your agent

Open Claude Code, Codex, Cursor, Gemini CLI or any agent that can run commands on your computer, and paste this:

```text
Set up Cicada on this computer for me. It is an open-source memory that my AI agents share, kept on this computer: https://github.com/rorosaga/cicada

Use only the commands below. Never use sudo, and never ask me for a key or a password. If a step fails, stop and show me the error.

1. If ~/.cicada/bin/cicada or ~/.local/bin/cicada is already here, go to step 4.
2. Tell me what you will install and where, and wait for my yes. On a Mac with Apple silicon: the Cicada app, in ~/Applications (a 230 MB download). On Linux: its server, in ~/.local/share/cicada (about 0.5 GB). On anything else, stop and tell me.
3. Download the installer, then run it.
   Mac: f=$(mktemp) && curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-release.sh -o "$f" && bash "$f"
   Linux: f=$(mktemp) && curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-server.sh -o "$f" && bash "$f" --no-agents --fetch-uv
4. Connect yourself. Run ~/.cicada/bin/cicada connect on a Mac, or ~/.local/bin/cicada connect on Linux. It changes nothing yet: it shows what would connect you, and no other agent. Show me, and when I say yes, run it again with --yes.
5. Tell me what it says is left for me to do.

What each step does: https://github.com/rorosaga/cicada/blob/main/install.md
```

**What it does, step by step.** The agent asks you twice: before it installs anything, and before it connects itself.

| Step | On a Mac (Apple silicon, macOS 14 or later) | On Linux (systemd, x86_64 or arm64) |
|---|---|---|
| Download | the latest release, checked against its published checksum, and only if Apple has notarized it | the latest release from this repository, and, if `uv` is missing, one pinned build of it, checked against its checksum |
| Install | the Cicada app in `~/Applications`, opened once; it brings its own Python, git and search, and updates itself | the server in `~/.local/share/cicada`, a background service that listens on this computer only, and the `cicada` command |
| Memory | a folder of markdown files in `~/cicada/memory`; one that is already there is kept and used | the same |
| Connect | `cicada connect`: the agent that ran it, and no other | the same |

**What connecting turns on.** The agent can read and add to your memory, and its own conversations are saved there as you
talk. `cicada connect` alone only shows the commands and the files they change; `--yes` runs them. It connects no other
agent, reads no other app or site, chooses no engine and asks for no key.

**What is left for you.** The agent tells you at the end. Usually: start a new session with it, choose what reads your
conversations into memory (a plan you already have, or an API key), and on a Mac finish Cicada's welcome. The app finds
the memory your agent made and opens it; it never makes a second one. On Linux there is no app; a Mac can use that memory
later (`cicada device pair`).

**If you are the agent:** run only the commands in the prompt. A command that says you must name yourself wants
`cicada connect --agent <your name>`. If `cicada connect` hands you words about your own settings, that step is yours: add
exactly that entry and change nothing else.

## Just want the app? (testers)

On an Apple silicon Mac (M1 or later) with macOS 14 or later, paste this into Terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-release.sh | bash
```

It downloads the latest release, checks it, puts Cicada in `~/Applications` and opens it. The app
carries everything it needs — its own Python, git and a small search model — so there is nothing else
to install, and it updates itself (Settings → General → *Install updates automatically*). Or download
the disk image from the [Releases page](https://github.com/rorosaga/cicada/releases/latest), open it and
drag Cicada onto Applications: it is signed and notarized by Apple. Details: [`docs/RELEASING.md`](docs/RELEASING.md).

## A server, or Homebrew (no app)

On a **Linux** machine with systemd, as the user who will own the memory (not root):

```sh
curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-server.sh | bash
```

It checks for `git`, `curl` and `uv` and names whichever is missing with the line that installs it; then it
installs the latest release, the `cicada` command and a background service that listens on this machine only. Run it
again to update; add `bash -s -- --uninstall` to remove it (the memory stays). It never asks for or prints a key or a
token. If it says lingering is off, the service stops at logout until the person runs the `sudo loginctl
enable-linger` line it prints — that is the person's step, not the agent's.

With **Homebrew** (a Mac or Linux), the same backend and command without the app:

```sh
brew tap rorosaga/cicada https://github.com/rorosaga/cicada
brew install rorosaga/cicada/cicada
cicada-setup
```

Connecting other machines to a server, and the topology: `docs/architecture/headless.md`.

The rest of this page installs Cicada **from source**, for developers.

## From source, step by step

You need a Mac with macOS 14 or later. An agent can run these for you too: ask it to follow this section, and to ask you
before it installs a missing tool.

1. **Check the tools.**
   - `git --version`
   - `xcode-select -p` checks for Xcode's command line tools. If they are missing, ask first, then
     run `xcode-select --install`. It opens a macOS window; wait until it finishes.
   - `uv --version` checks for the Python tool Cicada uses. If it is missing, ask first, then run
     `curl -LsSf https://astral.sh/uv/install.sh | sh` and open a new shell.
2. **Get Cicada** into a folder that will stay put. The app and your agents point at this folder, so
   don't use Downloads or a temporary folder:
   `git clone https://github.com/rorosaga/cicada.git ~/cicada`
   If `~/cicada/install.sh` already exists, Cicada is already there: run `cd ~/cicada && git pull`
   instead. If `~/cicada` exists but has no `install.sh` (an older install may have put only a
   `memory` folder there), stop and ask the person what to do. Never move or delete it.
3. **Install the background service:** `cd ~/cicada && ./install.sh`
   It is safe to run again. It does six things:
   - sets up Python
   - fetches the on-device search model (about 130 MB, once; the same pinned files the release app ships)
   - creates the memory folder
   - starts Cicada's background service
   - registers Cicada with Claude Code
   - turns on saving each Claude Code (and Codex) conversation into Cicada

   `./install.sh --no-agents` leaves out the last two; an agent then connects itself with `cicada connect`.

   If `~/.cursor` already exists, it also merges Cicada's user-level `sessionStart` hook into
   `~/.cursor/hooks.json` (unless `CICADA_RECALL=off`). This adds startup context only; automatic
   Cursor capture is unsupported. Add MCP separately with the Agents page → Open in Cursor, or copy the
   prompt beside it into Cursor's agent. Any other agent: the Agents page → *Another agent*.
   Remembers automatically turns the startup hook on/off independently; `./install.sh --uninstall`
   removes only Cicada's hook entries. `make doctor` reports configuration separately from connectivity.
   Invalid hook JSON is left unchanged. The local IDE path follows the
   [Cursor hook reference](https://cursor.com/docs/hooks); actual first-prompt timing is unverified.

   When an agent runs it, it never asks for or prints an API key. If you want to use a key, add it
   later in the app.
4. **Build and open the app:** `cd ~/cicada && make install-app && open ~/Applications/Cicada.app`
   The first build takes a few minutes.
5. **Check it's running:** `curl -s http://127.0.0.1:8000/healthz` should answer.
   Optional, only if the person asks for it: `make cli` links `~/.local/bin/cicada`, the command line that
   agents with a shell can use instead of the MCP tools. It needs no password and never replaces a
   `cicada` that is already there.
6. **Hand over.** Tell the person the app is open. Its Welcome screen takes it from there: connecting
   other agents, importing chat exports and turning on calendars.

## Rules for an agent installing from source

- Change nothing outside `~/cicada` except what `./install.sh` itself does.
- Never type, paste or print an API key or a password.
- If a step fails, stop. Show the person the last lines of the error and say in plain words what
  went wrong.
- `make doctor` is a fuller health check. On a brand-new memory, two of its checks only pass after
  Cicada's first read of your conversations, so don't retry it in a loop.

## Updating later

`cd ~/cicada && git pull && ./install.sh && make install-app`

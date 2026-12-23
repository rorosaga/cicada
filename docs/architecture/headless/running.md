<!-- Part of ../headless.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Running a server and its clients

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
| Recall hooks (SessionStart, UserPromptSubmit; a turn's times: Interrupt, StopFailure, PostToolBatch) | Ask the server's `/capture/hook-context` |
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

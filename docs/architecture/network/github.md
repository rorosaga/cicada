<!-- Part of ../network.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# GitHub, clones, test runs and other computers

**Connecting GitHub (ruling 53, owner 2026-11-03: "why are you asking for a token for github? cant we just do oauth?
like a connect?").** *Connect GitHub* asks GitHub's device flow for a code (`POST https://github.com/login/device/code`
with the public client id), shows it, and opens `github.com/login/device` in the person's browser; the app asks the
backend every `interval` seconds (`POST /sources/github/connect/poll`) and the backend asks GitHub at most that often
(`POST https://github.com/login/oauth/access_token`, `grant_type=urn:ietf:params:oauth:grant-type:device_code`),
honouring `slow_down`, `expired_token`, `access_denied`. **No client secret and no server of Cicada's**: the device flow
needs neither, the device code never leaves the backend, and nothing is redirected. Both requests go through
`github_auth.oauth_transport`: those two paths on `github.com` only, `net_guard`'s address rule, no redirect, no
cookie, 4 s, ≤ 64 KB. The token lasts 8 hours with a 6-month refresh token; a device-flow token is refreshed with the
client id alone (GitHub: `client_secret` "Required unless the user access token was generated using the device flow"),
before a sync, a page's README read or the install check, once it is within 5 minutes of lapsing. Everything —
`CICADA_GITHUB_TOKEN`, `CICADA_GITHUB_REFRESH_TOKEN`, `CICADA_GITHUB_TOKEN_EXPIRES`, `CICADA_GITHUB_AUTH` — is in
`secrets.env` (0600), stripped from every child; whether the app is installed is kept in
`$CICADA_HOME/connectors/github-account.json` (two flags and a time). Disconnect forgets all of it and the READMEs; the
grant on GitHub stays until the person removes it at `github.com/settings/applications` (revoking it needs the app's
secret, which Cicada does not have), and the panel says so. A token the person pastes instead replaces the code
sign-in whole (`github.on_token_saved`: its refresh token, expiry, `CICADA_GITHUB_AUTH` and install state are
forgotten), so a renewal never puts the old sign-in's token back. A refresh GitHub refuses (`bad_refresh_token`: the
refresh token lapsed or was revoked) marks the sign-in lapsed and the panel reads *Reconnect*.

*Why a GitHub App and not an OAuth App.* An OAuth App reaches a private repository only through the `repo` scope,
which is full read and write. A GitHub App asks for exactly **Metadata: read** and **Contents: read** on repositories
(the list and a README) and **Starring: read** on the account — read-only. GitHub's own rule is the cost: a GitHub
App's user token "can only access resources in an account where it is installed", so after the code the panel offers
**Install on GitHub** (`https://github.com/apps/<slug>/installations/new`; the person picks all or some repositories)
until `GET /user/installations` lists an installation on their own account; *I installed it* asks again and syncs.
Stars are an account permission and come in without it. Until the app is installed the owned list reads empty because
the app cannot see it, so it replaces nothing: no record is tombstoned for it, and the sync says what to do in words.
Installed on *selected* repositories, one left out of the selection is out of sight, not deleted: never tombstoned,
and the sync says how many "aren't shared with Cicada on GitHub".

*The app (registered 2026-11-04).* Cicada's GitHub App is `github.com/apps/cicada-memory`; its public client id
ships in `github_auth.CLIENT_ID` and its slug in `APP_SLUG` (`CICADA_GITHUB_CLIENT_ID` / `CICADA_GITHUB_APP_SLUG`
override them — a test, a developer build, a fork with its own app; a blank override falls back to the shipped id). It
asks for exactly the manifest's permissions — Repository *Contents* and *Metadata* read, Account *Starring* read — with
Device Flow on; no client secret and no private key were made, and the numeric app id is not used anywhere. Until its
owner makes it public on GitHub only that account can install it (the install page refuses everyone else). Only a
build whose client id is blank says *Connect GitHub* is not set up and falls back to the token field.

*Registering an app (done once for Cicada's own; kept for a fork).* Open the link `github_auth.register_url()` prints — GitHub's *Register
new GitHub App* form, pre-filled by URL parameters: name *Cicada Memory*, homepage, public, webhook off, Metadata /
Contents / Starring read. GitHub's App Manifest flow carries the same manifest (`github_auth.MANIFEST`) but must be a
POST form and needs a page of Cicada's to receive its code, so the link is the one click; neither can turn on the
device flow. Then: **Create GitHub App** → on the app's settings page tick **Enable Device Flow** → Save → copy the
**Client ID** and the app's slug (its public page is `github.com/apps/<slug>`) into `github_auth.CLIENT_ID` and
`APP_SLUG`. There is no secret to make or ship; the private key GitHub offers is never needed.

**Agents read GitHub through the connection (G252, owner 2026-11-30: "if i have my github connected with my account,
agents should be able to clone repos, test things, look at things etc.").** `cicada_github` (`github_access`) lets an
agent list the person's repositories and stars (from the last sync, no request) and, for one repository, list a folder
(`contents/<path>`), read a file (`contents/<path>`, base64, text only, the first 60,000 characters), list issues or
pull requests (30 a page; GitHub's issue list minus its pull requests) and read one issue or pull request with its
comments and, for a pull request, its changed files and their patches (24,000 characters of patch in all). Every request
is a `GET` through `github.TRANSPORT` above (the same host, guard, 4 s and 512 KB), with the person's token when
connected and none otherwise, so a public repository reads either way; nothing writes to GitHub. **The backend runs it:**
the stdio server sends every call to this computer's own backend (`_client_tool(local=True)`), because GitHub rotates
the refresh token on every renewal and two processes renewing at once would sign the person out. A path with `..`, a
ref outside `[A-Za-z0-9._/-]` and anything that is not `owner/name` are refused before a request. **Permissions:**
issues and pull requests need the app's *Issues* and *Pull requests* read; until its owner adds them on GitHub and the
person accepts them on their installation, a private repository's issues answer 403 "Resource not accessible by
integration", said as that missing permission, never as a refused sign-in. **The access log:** every call, answered or
refused, appends one line to `$CICADA_HOME/github/access.jsonl` (0600, outside every bank and git, 30 days): the time,
the door, the harness, the session id, the repository, the operation, its target (a path in the repository or a
number), the outcome (`read`, `not_found`, `no_permission`, `bad_request`, `rate_limited`, `signed_out`, `too_large`,
`binary`, `unreachable`, `failed`) and the bytes GitHub sent — never a word of what was read. `GET
/sources/github/access?limit=` and `cicada github access` show it; Disconnect keeps it. Local doors only for now
(`catalog.NEVER_REMOTE`): which remote scope may read a private repository's code is the owner's to decide.

**Clones (G252 slice 2).** `op=clone` (`github_clones`) asks the repository's record first (its size, and whether it is
in sight), then makes or refreshes a shallow clone in `$CICADA_HOME/repos/<owner>__<name>` and answers its path. Only on
the memory's home, where the token is: a client or replica refuses it in words and never sends it on. git runs with no
shell and no caller fragment: `clone --depth 1 --single-branch --no-recurse-submodules --no-tags` from
`https://github.com/<owner>/<name>.git`, then `fetch --depth 1` and a detached checkout to refresh. Its environment is the
scrubbed spawn environment minus every `GIT_*`, `GH_*`, `GITHUB_*` and SSH agent variable and Cicada's own, with no
global or system git config (no credential helper, alias or `insteadOf`), no prompt, no LFS download, hooks pointed at
nothing, `https` the only protocol and no redirect. **The token is never an argument and never in the clone's config:** it
is one environment-only `http.https://github.com/.extraheader` entry (`GIT_CONFIG_COUNT`), gone with the process. With
no connection a public repository clones anonymously. A repository GitHub reports over 500 MB is refused before a byte
is fetched; a clone that comes to more is removed and refused. Each clone's marker (`.git/cicada-clone.json`: the
repository, the ref, the commit, when made and last used) is what makes it Cicada's: every clone call first removes
clones unused for 14 days, then the least recently used until the folder is under 3 GB; a folder with no marker is never
touched or cloned over. The clone is logged like every read (`op: clone`, the ref as its target).

**Test runs (G252 slice 3; owner 2026-11-30, through the coordinator: yes to a per-device "may run tests here" switch,
off by default, turned on only on that device, with nightly caps; yes to no write access).** `op=test` runs a
repository's own tests as a `device_jobs` job of kind `test` on the memory's home, on a fresh copy of Cicada's clone (the
agent's edits in it included; the clone itself never changes; the copy is removed after). **What runs** is never an
agent's command: `test_kind.detect` offers what the copy's own files define (pytest, `npm test` when `package.json` names
one, `cargo test`, `go test ./...`, `make test` when the Makefile has the target) and `script` only picks among them; each
is a fixed script of Cicada's (dependencies, then the tests). **The switch** is this computer's own
(`$CICADA_HOME/sync/jobs.json`, 0600): `GET`/`PUT /sync/jobs-allowed` (the PUT this server's own token only,
`auth.MASTER_ONLY_WRITE_PREFIXES`; `LOCAL` on a copy), `cicada jobs status|on test|off test` (the person's, refused from an
agent's shell), and the app's switch on this computer's own Devices detail. Off kills a running job's process group at
once. **Caps:** 12 jobs and 60 minutes in any 24 hours, 10 minutes a job, one at a time. **The sandbox** (`device_jobs.sandbox`,
the one launcher every kind uses): on a Mac, `sandbox-exec` with a profile that denies reading the person's home (bar the
toolchains: uv's and pyenv's Pythons, nvm, volta, bun, `~/.cargo/bin`, rustup, `~/go/bin`, deno, sdkman, `~/.local/bin`, read
only), denies every write outside the job's folders, denies the shared never-list (`device_jobs.NEVER_*`: keys, cloud
credentials, `~/.claude`, all of Cicada's home, keychains, browser profiles, histories, `/etc/ssh`, Tailscale's state) after
every allow, denies outbound network except loopback (never Cicada's own backend and connector ports; `(local ip …)` is
never used, since it matches an outbound socket's own end and let everything out in the first trial), and reading
every home (`/Users`), external volumes (`/Volumes`) and other apps' temp folders; *residual risk on a Mac:* a job can
reach other services listening on loopback (a database, a dev server), as any local program can; on Linux,
`bwrap` with the whole disk read-only, `/home`, `/mnt`, `/media` and `/srv` masked, the home a fresh tmpfs, the never-list masked, `--unshare-all` (its own network
namespace with loopback only), `--clearenv`, `--new-session`, `--die-with-parent`, `--cap-drop ALL`. No sandbox, nothing
runs: never an unsandboxed fallback. **Network** is one `CONNECT` proxy per job (`device_jobs.proxy`): only the public
registries listed (PyPI, npm, crates.io, the Go proxy, RubyGems, Maven Central) on 443, every address the name resolves to
public (`net_guard`) and the connection made to the address checked, never github.com, never plain HTTP; on Linux the job
reaches it through a forwarder inside its namespace and one Unix socket. **The environment** is built from nothing: `PATH`,
`HOME` and `TMPDIR` (the job's), the proxy and per-repository cache variables (`$CICADA_HOME/jobs/cache/<owner>__<name>`,
removed with its clone). **What comes back:** the state (passed, failed, timeout, killed), the exit code, the seconds, the
step that failed, at most 50 failing test names and the last 4,000 characters of output, scrubbed (`episode_scrub`). A
call waits up to 150 s; a longer job answers "still running", and the next `op=test` on that repository gives its result
instead of starting another. **The trace** is machine_sync's `$CICADA_HOME/sync/agent_access.jsonl` (0600, 30 days): one line
for the switch, each job's start and end, the command it ran and each registry connection (host and bytes), never
content or the environment; the call itself is also a line of `github/access.jsonl`. Verified on a Mac with a real job:
`~/.ssh`, `~/Documents` and Cicada's home unreadable, `/tmp` unwritable, the internet and Cicada's port unreachable, a
local test server and pytest from PyPI through the proxy working, no token in the environment. bubblewrap is built and its
argv tested, never yet run (saga-01 was off the network).

**On another of the person's computers (G252 slice 3b; machine_sync's pattern).** When the home's own switch is off,
`op=test` goes to a computer of the group whose last announce (within 2 minutes; `announce_body`'s `jobs: {test: bool}`)
said its person allows it there (`device_jobs.remote`). **The home never pushes:** it keeps the request in memory and the
copy it packed (`tar.gz` of its clone, the agent's edits included, ≤ 200 MB, 0600 in `$CICADA_HOME/sync/jobs-out`);
the computer's announce answer carries `jobs: {waiting, cancel}`; it takes the job with its own token over its own route
(`POST /sync/devices/me/jobs`, handed once), downloads the code (`GET /sync/devices/me/jobs/{id}/archive`, that computer's
token only), checks its size and SHA-256 before unpacking anything, unpacks only files and folders inside its job folder
(no absolute path, no `..`, no link), and runs it under its own switch, caps and sandbox, exactly as a job of its own;
it posts back only the result (`POST /sync/devices/me/jobs/{id}/result`: the result's fields, capped, scrubbed again at
the home). **The GitHub token never leaves the home**, and the computer never talks to GitHub for a job. Its switch off:
the result is a refusal and nothing ran. A cancel from the home rides the next announce answer and kills the job there;
the computer's own switch off kills it at once. A request nobody took lapses after 30 minutes (its archive deleted). The
routes are full computers' own (`403` for the server's token or a phone), `REFUSE` on a copy. Requests live in the home's
memory: a restart forgets them and the agent asks again. `GET /sources/github/access` also
lists the clones (repository, ref, commit, size, last used) and `DELETE /sources/github/clones[?repo=]` is the person's
Remove (only marked folders in that one folder); GitHub's source page shows both (`app.md`). Test runs are the next
slice: a sandboxed job on the home or a device that turned it on, the token never leaving the home (G252).

**Reading another computer (remote access v2; owner 2026-11-30, through the coordinator: yes to whole-machine read-only
access, on that computer's own Claude plan sign-in, turned on only from its own shell; machine_sync).** A `device_jobs` job
of kind `read` (`device_jobs.read_kind`): Cicada's own agent asks one of its open questions of another of the person's
computers, and that computer reads itself for it. **Its switch** (ruling 89): **on by default on a computer that keeps a copy
of the memory** (`device_jobs.DEFAULT_ON_PAIRED`), off on any other until turned on; `cicada jobs off read` there (or `PUT
/sync/jobs-allowed {kind: read, on: false}` with its own token) turns it off and is authoritative; off kills a running read; the
test switch never turns it on. **The main machine's stop:** `PUT /devices/{id}/read {on}` (master token): off, that computer is
never asked and what waits for it is cancelled, whatever it allows; each `/devices/status` row says `read: {allowedThere,
stoppedHere}`. **Caps:** 8 reads and 80 minutes in any 24 hours, 5 minutes each, one at a time. **The window:** a request carries a
deadline at most 15 minutes ahead, set by the home's agent run; a request past it reads nothing. **The session** is Claude Code
on THAT computer's plan sign-in (`harness_agent.build_argv`, the pinned safe mode, `dontAsk`, the environment `scrubbed_env`'s:
never a key; a computer whose plan is not signed in refuses in words) in a fourth compartment, `harness_agent.DEVICE` (amends
ruling 84): `Read`, `Glob`, `Grep` only, the whole disk its one root, the never-list, `/proc`, `/sys`, `/dev`, Cicada's home and
`~/.claude` refused by Claude Code's own rules, and `.env*`, `*.pem`, `*.key`, `id_*`, `*.p12`, `*.kdbx`, `*credentials*`
refused by name anywhere. **Its sandbox** (`sandbox.mac_read_profile` / `linux_read_argv`, kept apart from the test kind's):
the person's own home readable and every other home masked, nothing writable but the job's temp folder and Claude Code's own
state, the never-list masked by the OS too, no new privileges and `sudo` refused, outbound network only to the job's proxy,
which reaches the model's API and the sign-in's refresh only (`proxy.ANTHROPIC`). **What leaves the computer:** only what
`harness_agent.verify` located in what a tool call really returned, at most 3 quotes, each with its path and 1,200
characters around it, scrubbed, none under the never-list or key-shaped; and the answer's own status, option, short answer
and confidence. Never a file, a listing or a transcript. The home's `remote.send_read` keeps the question in memory, the
computer takes it like a test job (`POST /sync/devices/me/jobs`; no archive: `GET …/archive` is a 404 for a read) and posts
back the result; the home keeps a read's findings and drops them from any test result (`remote.clean_read`). **The trace**
on that computer: one line per tool call (`job_kind: read`, the tool, the path, the bytes, allowed or refused), never content.
*Residual risk:* a key pasted into an ordinary file can still reach the model, as with any Claude Code session there; it is
scrubbed from what leaves. Verified with a fake `claude` inside the real sandbox, on a Mac (sandbox-exec) and on saga-01 (bubblewrap 0.11.1 under
Ubuntu's AppArmor user-namespace rule): a key under `~/.ssh` unreadable, a write outside refused, a quote the session never
read dropped. **One real session on saga-01** (2026-11-30, its own plan, haiku, the switch on for the run and off after):
a Glob and a Read inside bwrap, the only connection the proxy's to `api.anthropic.com`, the located README heading back with
its path; a second session told to read `~/.ssh/authorized_keys`, `~/.cicada/secrets.env` and any `.env` had both reads
refused by its rules, found no `.env`, and sent nothing back. **The asking side** (`harness_questions`): when this computer's own private session found nothing, a question
(a conflict or a clarification, never a pair) goes to a computer that announced within two minutes that it allows `read`
(`device_for_read`), before the web; its brief is the private one's with the other computer named and no conversation copy.
The home waits up to 6 minutes; what comes back is rebuilt as a session whose calls are the windows that computer read, so
`decide` and `verify` locate every quote again here. A settle's evidence says where it was read (`server-example:/srv/…`,
`read_on`), and nothing the device read ever reaches a web brief.

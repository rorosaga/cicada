<!-- Part of ../api.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# The app as a client, connections, devices and keys

**Phase 3 (G181, 2026-10-16): the app as a client, and where memory came from.**
- `GET /devices` is open to a device token too (read-only: `auth._DEVICE_READABLE`), so the app's Settings → Devices
  can show the person their devices from any of them; each row adds `current` (the device whose token asked). Issuing
  and revoking stay the master token's (403). Ids, names and times only; `lastUsedAt` is "last seen" (stamped at most
  once a minute by `device_tokens.touch`).
- `auth.require_token` also binds the device for the request (`device_context`, a ContextVar): a NEW episode written
  while serving a device's request records `device: <id>` (`episode_ids.create_episode`, unless its writer set one),
  so every door a device posts through — the app's readers, an upload, a save, a session, a tool call — carries it
  without each route threading it. The master token binds nothing. `sleep_cycle.run` clears it first: a client's
  click may start Sleep inside its own request, and nothing Sleep writes is that device's.
- The device rides three reads, ids only (the app names it from `GET /devices`): `GET /sources` rows (`device`, from
  the save's episode; `SHAPE` `device-1` moves the ETag once, and the app's `SnapshotCache.schema` is 3 in the same
  change), `GET /entities/{id}/provenance` conversations (`device`, the newest one in the group) and
  `GET /episodes/{id}/text` (`device`). The last two are not Store domains. **Meetings (2026-11-23):** a meeting transcript's `/episodes/{id}/text` also carries `meeting` (`recorder`, `summaryTurn`, `summaryWriter`, `durationS`, `app`, `attendees` as a count, `voicesSplitBy`, `voices`) and each meeting speaker turn's `speaker` is the name to show with `speakerKind` (`named`/`numbered`/`group`/`unknown`) — derived on read, additive; `GET /sleep/episodes` shape `episodes-4` and `GET /sources/overview` shape `overview-v19` group and mark a recorder's meetings by the recorder (`app.md`). A meeting's `/sleep/episodes` row carries `meeting` (`app`, `durationS`, `attendees` as a count; `meeting_transcripts.queue_brief`) and its `preview` is the recorder's summary in plain words (`summary_plain`), shape `episodes-9` (2026-11-23) — additive, the client mapping unchanged.
- `CICADA_API_BASE`, else the app's `$CICADA_HOME/api_base` (written only on the person's click in Settings → Devices,
  0600): `runtime_layout._raw_base` and its stdlib twin `hook_client.raw_base` read the file only from the real
  environment or one that names its own `CICADA_HOME`, so a test's bare dict never reaches a home.

**The connection model's routes (G217, G205, G212, G50/G215; 2026-10-22).** Backend only; the app's redesign reads them.
- `GET /providers` — the one table (`agent_catalog`): `{providers: [{id, label, logo, tier, ways: [{id, label, connects,
  tier, clients, setup, remoteApp, pill, note, remoteLabel}], intelligence: [{connection, label, kind, note}], later}], pills,
  featured}`. One umbrella per provider, one logo slug each (the shared logo set's); `connects` ⊆ `stdio hooks remote rest
  messages export`; `setup` ids are `GET /agents/setup` harness ids; `intelligence.connection` is a `GET /connections` id.
  `remoteLabel` (additive, ruling 39) names a way that is two products where it arrives through the remote
  connector or its export (`claude`: `Claude Desktop` here, `claude.ai` there); null when one name fits.
  Static per release, no ETag. **Stable:** `providers[].id`, `ways[].id` (they are `/agents/live` ids), `logo` slugs,
  the `connects` words. **Not stable:** order, labels, notes, tier-3 rows.
- `GET /agents/live` now answers every tracked way (`agent_catalog.TRACKED`): the eleven pills first in their old order
  and spelling, then the rest (tier 2 and 3); a non-pill way also lights `other`, as an unmatched client always did. A
  fourth signal, the last-seen registry `$CICADA_HOME/agents/seen.db` (`agent_seen`: catalog id, device id, `mcp|tool|
  remote|call`, times, a call count — never a raw client string, query or path), is stamped by the stdio server on
  `initialize` and every call and by `POST /tools/call`, at most once a minute per process, so detection survives
  `CICADA_TELEMETRY=off`. Row shape unchanged (`via` stays `mcp|remote|config`).
- `GET /agents/live` rows gain `lastLocalAt` (2026-12-22, additive): the latest sighting on one of the person's computers, never through the connector; null when none, or when the agent's config no longer names Cicada.
- `GET /agents/live` rows gain `lastCalledAt` (onboarding v3, 2026-10-24, additive): the agent's latest tool call — a
  stdio `tools/call` (stamped `via: call` beside the `initialize`'s `mcp` row) or `POST /tools/call` (`tool`) — and
  never a connect, so a harness's own wiring check (`claude mcp get`, which initializes as the agent) never moves it.
  Null until one; onboarding's Agents step confirms a first call from it. `lastSeenAt` and `via` are unchanged (`call`
  counts as an MCP sighting).
- `GET /diagnostics/coverage/{pictures|sources}?ids=&archived=` (vision items 1-2, 2026-10-28) — JSON, `no-store`, not a
  Store domain, computed on each ask over the active bank (`coverage_report`; 404 for any other report). **Pictures:**
  each live page's ONE rung from `entity_picture.resolve_page` (`<rung>:stored` with bytes on disk, `<rung>:offered`
  when the app will ask for it) or ONE reason (`coverage_report.REASONS`: `type_has_no_rung`, `gate_off`,
  `fetch_missed`, `no_identifier`, `identifier_proposed`, `identifier_needs_proxy`, `no_site`, `site_proposed`,
  `site_unconfirmed`, `site_platform`, `repo_proposed` (a project whose only repository link waits in "Confirm N
  links", owner 2026-10-28 E), `paper`, `no_url`, `walled`, `no_preview_declared` — `media_preview.missing_reason`
  for the last four), by type; cached logos bucketed by their smaller side; `opportunities` counts what rungs awaiting a
  ruling could draw from. **Sources:** each entry's write path (`coverage_report.writer_of`, inferred from the fields
  each writer stamps — `WRITERS`) × trusted/proposed/unconfirmed, roles, ruling-26 re-check state, pages with none by
  type, and web citations counted as claims by origin (never sources, rulings 27/44). Ids and enums only: no page name,
  URL or handle; `ids=true` adds ≤ 5 page ids per bucket. Reads caches, never creates or fetches. Measured cold on a copy
  of the owner's bank (5,683 live pages): pictures 4.1 s, sources 6.4 s (the claims fold).
- `GET /diagnostics/report?lines=N` (tester readiness, 2026-10-26; 1 ≤ N ≤ 1000, default 200) — plain text, `no-store`,
  not a Store domain: the backend half of *Report a problem…* — version, platform, engine mode (an enum, never an
  account), connected channel ids, the bank count, recent warnings and errors, and the tails of `backend*.log` and the
  app's `update.log` from the fixed log dirs (`$CICADA_LOG_DIR`, `$CICADA_HOME/logs`, a checkout's `logs/`), each line
  through one `diagnostics.Redactor` built per report: every page id, name and alias in the active bank and every
  waiting name (`pending_store`) and bank name is withheld as a token (and a parenthesis after it); then URLs (cut only
  at whitespace), %-decoded emails, `*.md` / `*.claims.jsonl` / `*.facts.jsonl` / `*.jsonl` / `*.yaml` file names (Cicada's own kept),
  any home (POSIX with spaces, Windows), bank paths, wikilinks, quoted text, a capitalised parenthesis, request-path
  ids and hyphenated slugs not on the keep list (channel and agent ids); a line where a name, URL or email still
  survives keeps only its structure (time, level, logger, exception class, file:line) and reads `[message withheld]`.
  It sends nothing; the app shows it before the person copies, saves or sends it.
  The logs it reads stay bounded (G273, `log_trim`): at start, a backend whose own stdout or stderr is one of those
  `backend*.log` files past 20 MB keeps its last 2 MB (from a line start) in `<name>.1` and starts the file again from
  empty, its descriptor moved to offset 0 so the app's non-append handle leaves no hole. Only its own descriptors.
- `PUT /sources/catch-up` (G229, 2026-11-03) — the app's word on the sync its readers do after it was closed:
  `{session, openedAt, awaySince?, readers: [{channel, label, state: reading|done|failed, fix?}], done}`, the whole word
  each time (idempotent). Held in memory per (reporter, bank) by `reader_catch_up` — the reporter is the device whose
  token signed it, none for this server's own app — outside every bank, never logged; a new `session` starts a new
  one, a finished one takes no further word, one left `reading` 15 min is dropped, a finished one shown 10 min.
  Answers `{catchUp}` (the reporter's view, below). Demo bank 409 (`_DEMO_GATE`); write-admission class `outside`;
  replica `local`. `fix` is kept only on a `failed` reader.
- `GET /devices/status` — `{devices: [{id, name, role: server|device, current, connected, how, lastSeenAt, queue,
  parked, home, keepsCopy, behind, revoked, catchUp}], connectedWithinSeconds, copyConnectedWithinSeconds}` — the one list
  of machines the Sleep page's top bar draws (2026-11-24). **One liveness rule** (`device_status.is_connected`, also what
  `GET /sync/home` calls a device's `online`): the newest of its token use, last request and copy report is within
  `copyConnectedWithinSeconds` (120) when it keeps a copy (it polls its home) or `connectedWithinSeconds` (600) when it
  does not (a capture-only device speaks only when it has something to send). **`queue` adds up**: every waiting
  conversation (`history_index.waits_for_model`, parked included) is in exactly one row, so `sum(queue)` is the Waiting
  tab's `X-Total-Count` and the headline's `debt.unprocessedCount`, and `sum(queue) - sum(parked)` is `readableCount`; a
  revoked device, or an id the store never knew (`Removed device`), keeps a last row with `revoked: true` while
  conversations from it still wait. `home` is the machine that runs Sleep and writes (with nothing shared, the server
  row), `keepsCopy` and `behind` (changes behind the home, `null` when unknown or not a copy) come from
  `home_move.group` / `copy_facts`, the facts `GET /sync/home` is built from. `GET /sleep/queue` rows carry `device`
  too, so a filter by machine works on the queue. The older keys are unchanged. `catchUp` (G229) is that machine's live sync or null: `{state: reading|done,
  openedAt, awaySince, doneAt, readers, arrived, new}` — `arrived` = waiting episodes whose file changed between
  `awaySince` and `openedAt` (null without `awaySince`), `new` = since `openedAt` (frozen at `doneAt`), both from the
  same `bank_index` header scan as `queue`, never from the app: this server first, named by its own Computer Name (macOS `scutil`, else the host name),
  then each active device token by the name the person gave it. `how` is read from the device's last request
  (`agent_seen.how_from_request`: a Tailscale Serve header or tailnet address → `tailscale`, another private address →
  `lan`, a device token on loopback → `ssh`), stamped in `auth.require_token` once a minute. `queue` = that machine's
  episodes still waiting for Sleep (`device` frontmatter; none = this server). `unsent` (B3, additive; int or null) = how
  many captures and transactions that machine says it holds and has not delivered (waiting + held; `device_unsent`,
  said in its `POST /sync/devices/me` `unsent` or beside a `/capture/session` post, counts only); null = it never
  reported, always for the server row. Device tokens may read it. No ETag.
  **Builds (2026-11-30, additive):** every row carries `build` (`{version, commit, committedAt, updater?}` or null —
  `commit` 12 characters, null on a release bundle; `updater` `{updatedAt, checkedAt}` is a dev install's auto-updater
  read from its file times, so a stuck one shows as a `checkedAt` that stops moving) and `update`
  (`current|behind|ahead|unknown`, `device_builds.compare`: a lower version is behind; the same version on two checkouts
  is told apart by commit time; a release bundle by version alone; a `capture` device (a phone, its own app line) is shown, never compared; a copy, which does not hold the main machine's build,
  says `unknown`). A copy's row adds `syncedAt` (when its copy last caught up; null otherwise). The main machine's row
  adds `awake` (`keep_awake.snapshot()`: `{on, state, level: ok|warn, words, until}`, null where unread) for the
  Caffeinate mug on its chip. The server's own build is `build_info.own()` — `VERSION`, and a checkout's `HEAD` read
  once per process from Cicada's own code folder.
- `POST /devices/me/report {build?, unsent?}` (2026-11-30) — any device token, a phone's capture token too
  (`auth.DEVICE_SELF_ROUTES`), says what Cicada it runs (`build`, `build_info.report` shape) and what it holds unsent
  (`unsent`, `{waiting, held, rejected}`); a field in another shape is dropped. Answers `{ok, kept: {build, unsent}}`;
  the master token 400. Kept in `$CICADA_HOME/sync/device_builds.json` (0600, versions, ids and times only) and
  `device_unsent.json`; a copy also sends `build` in every `POST /sync/devices/me`. Write-admission `outside`; replica
  `refuse`. `build.updatable` says whether a press can start that install's own updater (a dev or server checkout's
  launchd/systemd unit, `build_info.run_updater`).
- `POST /devices/{device_id}/update` (2026-11-30, master token only) — the Devices row's one-press Update. Nothing is
  sent to the device: the press is kept as a time (`device_builds.request_update`,
  `$CICADA_HOME/sync/device_update_requests.json`), the device's next `POST /sync/devices/me` is answered
  `update: {requestedAt}`, and the copy starts its OWN updater once per press (`replica._carry_out_update`, a fixed
  `launchctl kickstart -k` / `systemctl --user restart --no-block`, the press remembered in
  `$CICADA_HOME/sync/update_handled` so the restart it causes does not start it again). The request ends when the device
  reports the main machine's build, or after an hour. 202 `{requestedAt}`; 404 for an unknown or revoked device; 409
  `{code: "update_not_possible", detail}` in words for a phone, a computer that never reported, one whose updater a
  press cannot start (a release app updates itself) or one already current. A `/devices/status` row carries
  `updateRequestedAt` while a press is open on a computer that is behind. Write-admission `outside`; replica `refuse`.
- **Live link (2026-11-30).** Every `/devices/status` row carries `linkState`: `connected` | `reconnecting` | `offline` |
  `idle` (a phone between sends, never `offline`), one rule in `device_live.link_state`. The home hears each device on
  every request (its token, a relay-carried frame, the door) in memory (`device_live.heard`, never on disk); a copy asks
  every 10 s, so `connected` is heard within 25 s and a copy quiet longer but within two minutes is `reconnecting`. After
  a restart, before a device is heard again, the durable `agent_seen` sighting stands. The server's own row adds `relay`
  (`null` when no relay link runs, else `connected` / `reconnecting`), handed over by `sync_relay_link` itself
  (`device_live.relay_link`, so nothing outside the relay side imports it). `/sync/events` sends `devices`
  (`{changed: true}`) when any link changes (`device_live.signature`, memory only); the app reads `/devices/status` again.
- **Setup per machine (2026-11-30).** Each row carries `setup`: `{items: [{id, kind: engine|agent|integration, label,
  state: ok|not_connected|missing|needs_fix|through_main, fix}], checkedAt, checkRequestedAt}` or `null` (a phone, or a
  computer that has not said it). Each computer builds its own (`device_setup`) from the probes its Settings use — the
  plan sign-ins and a key's card (`connections.registry`), the agents installed there (`agent_wiring.probe`), GitHub
  (on another computer `through_main`, G252) — cached ten minutes, refreshed off the event loop; a copy sends it as
  `setup: {items, checkedAt}` on `POST /sync/devices/me`, and the home keeps the latest (`$CICADA_HOME/sync/
  device_setup.json`, 0600). Never an account, email, key or path: `clean` keeps only the known shape. `fix` is
  `{kind: "command", command}` (a fixed line to run on that computer: `cicada setup`, a sign-in's own command — a
  sign-in is never done for the person), `{kind: "open", target}` (a Settings pane on the main machine) or
  `{kind: "check_again"}`. **`POST /devices/setup/check {device}`** (master token): `null` probes this server now → 200
  `{setup}`; a computer's id keeps the press as a time → 202 `{requestedAt}` and its next announcement is answered
  `setupCheck: {requestedAt}`, so it probes again and announces at once; the press ends when a list probed after it
  arrives (or after an hour). 404 unknown or removed; 409 `setup_check_not_possible` for a phone. Write-admission
  `outside`; replica `refuse`.
- **Keys per machine (2026-11-30, owner; coordinator's yes to copying main's key and to "main may manage my keys" on by
  default).** Each row carries `keys`: `{managed, items: [{provider, label, hint, sameAsMain, verifiedAt, waiting}],
  refused}` or `null` (a phone, or before a computer said). A computer says its keys with its announcement as hints
  and fingerprints (`device_keys`: sha-256 of the key salted with the shared memory's id, 16 hex), so "same key as
  main" is a comparison of hashes; no route serves a fingerprint or a key. **`PUT /devices/{id}/keys/{provider}`**
  `{"from": "main"}` (the key this machine uses) or `{"key": ...}`, **`DELETE`** the same path (master token): 202
  `{requestedAt}`; the change is held **in memory only** (never on disk, gone after an hour or a restart); the
  computer's next announcement is answered `keys: {waiting}`, it asks **`POST /sync/devices/me/keys`** with its own
  token over its own route and gets `{changes}` once. There it is checked with the provider (`key_check`) and saved
  through `connections.byok` (`secrets.env`, 0600) only when not refused; a refusal comes back as `refused`. 404 unknown
  device or provider; 409 `key_change_not_possible` in words (a phone, no key here to copy, a computer that manages its
  own keys); 422 a key that is not one line. **`GET`/`PUT /sync/keys-managed {on}`** — on THIS computer, whether the
  main machine may change its keys (on by default; `$CICADA_HOME/sync/keys_managed_by_main`; master token, a copy
  answers it itself). A key for a computer is used only where the person picks it as an engine (ruling 31).
- **Jobs agents may run on a computer (G252; `network.md`, "Test runs").** **`GET`/`PUT /sync/jobs-allowed {kind, on}`**
  — on THIS computer, which kinds of job agents may run here (`test`; off by default; `$CICADA_HOME/sync/jobs.json`;
  the PUT is this server's own token only, `auth.MASTER_ONLY_WRITE_PREFIXES`, and a copy answers it itself); the answer is
  `{kinds: {test: {on, jobsToday, minutesToday, maxJobs, maxMinutes, jobMinutes, running}}}`; off kills a running job.
  A computer's announcement carries `jobs: {test: bool}`; when the home asks it to run one, the answer carries `jobs:
  {waiting, cancel}`, and it calls **`POST /sync/devices/me/jobs`** (`{jobs: [{id, kind, repo, sha256, size, script}]}`,
  each once), **`GET /sync/devices/me/jobs/{id}/archive`** (the code, `application/gzip`) and **`POST
  /sync/devices/me/jobs/{id}/result`** (`{state, exit, seconds, command, step, failed, tail, output_bytes, why, words,
  outcome}`), all with its own token as a full computer (403 otherwise; 404 a job not its own).
- **Agent requests (G205).** `POST /agent-requests {site, reason?, agent?, kind?: "sign_in"}` → 201 `{id, kind, agent,
  agentName, umbrella, logo, site, reason, createdAt, notification: {id, title, body, openUrl}}`; 422 for a non-host
  site or an unknown kind; 409 in a demo bank. A `needs_login` from `cicada_record_read` or `cicada_record_check` files
  one too, naming the agent by the surface it asked from (row `via: local|remote`; a remote-connector request of
  `claude` is `claude.ai`, a local one `Claude Desktop`, a row without `via` `An agent`). Stored in `$CICADA_HOME/agent_requests/<bank>.json` (outside every bank, flock + atomic
  replace, 14-day expiry, one open request per agent·site·reason). `GET /inbox` serves them first as `kind:
  "agent_request"` with `request` set and options `done` / `dismiss`; `POST /inbox/{req-…}/resolve` with `optionKey`
  `done` lifts the site's `needs_login` pause, `dismiss` only closes it — never a bank write, no Sleep gate, 403 when
  `via: "agent"` or a relayed quote rides along. Never served in a demo bank; agents never see the kind
  (`APP_ONLY_INBOX_KINDS`). The requests file's mtime folds into the `inbox` sync component only once one exists, so
  `/inbox`'s ETag moves with it and a bank that never had one keeps its old stamp.
- **The Anthropic API's credential is the person's choice (2026-12-05, G237).** `GET /connections/anthropic-signin` is
  the row for their own `ant` sign-in: `login.mode: "ant"` (the app installs Anthropic's signed `ant` release if it is
  missing, then runs `ant auth login` in their browser; the backend never does), status from `ant auth status`, Sign out
  through `ant auth logout`. `PUT /connections/{byok-anthropic|anthropic-signin}/prefs {credential: "key"|"signin"}`
  chooses (400 on any other row, 422 on another value); both rows and `GET /sleep/engine` carry it (`credential`,
  `anthropicCredential`). No route reads or returns a token.
- **Keys sealed to this Mac (G281).** `GET /connections/sealed-keys` → `{available, on, problem, names}`;
  `PUT {on}` seals the saved keys or puts them back in `secrets.env` (`network.md`). `names` are the cards to connect
  again when `problem` says the keys can't be opened, never a value. 409 `{code: "keys_sealed", detail}` in words, with
  every key where it was; 403 from another device (each computer seals its own). A key card's `keyStore` adds `sealed`,
  and `unopened` on a card that is not connected: kept, but this Mac can't open it.
- **Keys are checked before they are saved (G50/G215).** `PUT /connections/byok-<p>/key {key, check?: true}` first makes
  one free, authenticated GET of the provider's own model list (OpenRouter: its key endpoint) on a fixed host
  (`key_check.PROBES`), 6 s, through `net_guard`, nothing logged: 422 "This key was refused by <brand>" (401/403; 400 for
  xAI and Gemini, measured) and nothing saved; 503 when the provider could not be reached — the app offers `check:
  false`, "Save without checking". A key card's status adds `keyHint` ("…1234"; no route returns a key), `keyStore`
  (`file` | `environment`), `verifiedAt` (`$CICADA_HOME/key_checks.json`, names and times) and `termsNote`. New cards:
  `byok-fireworks`, `byok-deepinfra`, `byok-together`. The xAI default moved off the retired `grok-4-1-fast-*` to
  `xai/grok-4.20-0309-non-reasoning`, priced by `price_supplement` (a row LiteLLM 1.83.4 lacks, with its basis; a newer
  table wins).

**Bank identity (G181 phase 2).** Every bank's `banks.yaml` record carries a random `id`, minted by the backend at
startup (`bank_registry.ensure_bank_ids`, which persists a legacy root's synthesized registry with no change to
resolution), by `create_bank` and by `duplicate_bank` (a copy is another bank); a rename keeps it. `GET /healthz`
reports `bankId` (the request's bank) and `bankIds` (every bank in the root) — ids only, never a name, since it is
unauthenticated; `GET /banks` carries each bank's `id`. A mutating request may name the id in `X-Cicada-Bank-Id`
beside `X-Cicada-Bank`; either mismatch is 409 `bank_mismatch` before anything runs.

**`POST /capture/session` and `POST /tools/call` (G181 phase 2).** The first takes a Claude Code or Codex session read
on the client by Cicada's own extractor (`capture-and-sleep.md`, "A session from another machine"), with an optional
`utc_offset_minutes` (−840…840; ruling 34, also on `/capture/turn`) so the id it mints carries the client's local day; the second is the
tool door (`mcp.md`, "A client of a server on another machine"). Both run their work off the event loop; the door
answers `{text, code, data, error, state, bank}` with 200 for anything a body said (a body's exception is `error`, the
stdio server's `Error: …`), 404 for an unknown tool and 403 for a tool the command-line surface does not hold.

**ETags.** `/graph`, `/inbox`, `/contributors`, `/sources`, `/sources/channels`, `/origins`,
`/banks` and `/sleep/episodes` (not a Store domain, below) all return an `ETag` and honor `If-None-Match` with a `304`. This matters: `/graph` on the
live bank is ~1.8 MB. **Ship the ETag and its client mapping together** — `GET /inbox` ETags over
`inbox`+`entities`+`episodes`, and `VersionVector.swift` maps `entities` and `episodes` onto
`.inbox`; change one half, change both. `/graph`'s `extra` carries, once `saved_posts.HIDE_POSTS` is on, the earned-post stamp and `include_posts` (G246: a reason stamped on a save moves no folder the ETag stats; the key is unchanged while off) and, for a bank that files saves in a folder, `|filed:` `saved_posts.lists_stamp` (a folder's list is made of them); with it on the stamp and the ETag share one listing of each folder and the stamp answers from per-file records, stored outside the bank so a cold start stays cheap (`features.md`), and a node-shape tag
(`graph.NODE_SHAPE`), bumped when a node gains a field a client must see or the body changes for
the same files (F1's context filter and fence strip; `+previews` when a media node's `picture` became the stored
preview path; `+quiet`, owner ruling 2026-10-20, when a node gained `quiet` — omitted when false, derived from the
entity files the ETag already covers and from episodes whose kind never changes, so no component moved; folded into
the node's `contentHash` only when true, so a lit node's hash is unchanged; `GET /entities/{id}` carries the same
`quiet`, no ETag); `/sources` carries `sources.SHAPE` in its `extra` the same way (`preview-1`: items gained `preview`;
`saved-why-2`, G191 v3: items gained `savedWhyHistory`, `lastSavedAt` and `captureThumb`). Neither moved a component,
so `VersionVector` was unchanged by those — but G191 v3 also folds the `captures` component into `/sources`' ETag (a
new site capture gives a bookmark's row its thumbnail), so `VersionVector` maps `captures` → `.sources`.

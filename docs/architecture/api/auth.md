<!-- Part of ../api.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Auth, request bounds and pairing

**Auth.** Every endpoint except `GET /healthz`, `POST /capture/telegram`, an OAuth adapter's
`GET /sources/connectors/{id}/callback` (and, G232, Reddit's while the build carries its app's client id —
`connectors.base.signs_in`), and OpenRouter's sign-in landing
`GET /connections/byok-openrouter/callback/<nonce>` (R-AG10 — gated by its own single-use, 10-minute nonce
carried in the path, since OpenRouter appends only `code`; the PKCE verifier never leaves the backend) requires `Authorization: Bearer <token>`, from
`~/.cicada/api_token` (`CICADA_API_TOKEN` overrides; `CICADA_API_AUTH=off` for tests). The Telegram
webhook is exempt because Telegram's servers cannot send the header — today it is gated only by
Telegram being configured, not by a per-request secret (**see G57**). Each OAuth callback lands in
the user's browser, which likewise cannot send the header, so it is gated by its own single-use,
10-minute `state` nonce; `auth.py::_is_oauth_callback_path` resolves the exemption live against the
connectors registry rather than hardcoding a literal per adapter. The web UI's own files (`GET /ui`, `GET /ui/…`,
G187) are open too: they are code from `api/web/`, never memory, served under a this-origin-only content security
policy, and every route the page then reads sends its browser's device token (`headless.md`, "the web UI").
**`/healthz` is open but says more to a token**
(owner decision 3, 2026-10-16): without one (or with a wrong one) it answers only `status`, `version`, `bankId` and
`bankIds`; the memory's path and root, the counts, the embedding mode and model and the index state are filled only for
the master or an active device token (`auth.bearer_admits`; `response_model_exclude_none`, so an absent field is
absent, not null). Every client that reads those fields sends its token: the CLI's ruling-21a probe
(`cli_app.probe_backend`), `scripts/doctor.sh` (the header from `~/.cicada/api_token` through curl's stdin, never a
command line) and the app (`APIClient.fetchHealth`); the installers and the server check need only `status`, and the
app's server check only `version`.

**Bounds before any route (backend hunt, 2026-10-16; `request_limits`, a pure ASGI middleware).** A path segment
longer than a file name (255 bytes, decoded) is **404** before routing — a 3,000-character id used to reach
`Path.exists()` and answer 500 (`ENAMETOOLONG`). `POST /capture/session` (8 MB) and `PUT /sources/messages/photos`
(24 MB) refuse a body past their ceiling with **413**, at once from a declared `Content-Length` and, without one, the
moment the streamed bytes pass it; a Messages photo whose base64 is longer than a 256 KB photo can be is refused
before it is decoded (`messages_photos.B64_MAX`, 422 as before).

**`POST /ask` citations carry `support`** (2026-12-21, ruling 116, `ask_support`): the spans of the page whose own words
support this answer, best first, at most three, `[]` when none does. `evidence` stays the claim nearest the question, so it
is never quoted under an answer. Picked after the answer from the claims and lines the model was shown: the answer must
state the fact in one sentence and the span's visible words must carry it. `conversations` carry it too: their own
sentences, of those the model was shown, that share at least two things with the question and the answer, one of them what
the answer adds. No model call; a paraphrase or another language finds none.

**`POST /ask` can name an open question** (2026-12-22, ruling 120, `ask_question`). With `withQuestion: true` (off by
default, so agents' replies are unchanged) the answer carries `question: {id, gaps} | null`: the inbox id of the one open
question about the same subject, chosen by `mcp_tools.questions_about`, the check behind `cicada_check_nudges(mode="ask")`,
over the query and the cited pages, and the lines of `gaps` that say the same thing (the client leaves them out while the
question shows; `gaps` itself is whole). `skipQuestions` (at most 200 ids) are the ones this conversation has shown. `null`
when nothing the app may ask is about it (`catchup_queue.askable`; a conflict whose values can all be true is never asked), when `failure` is set and on any fault; the client reads the question from `GET /inbox` and answers
it at `/inbox/{id}/resolve`. No model call beyond the search model's; not counted as a fading question's offer.

**Schedule and reading options (ruling 4b, owner decision 2).** `GET/PUT /sleep/schedule` answer the schedule plus,
while it runs on its own, `warning` and `warningCode` when a scheduled run would have no engine it may use
(`ScheduleResponse`, `engine_readiness`); the PUT body is unchanged and the app never sends them back.
`GET/PUT /sleep/run-options` carry `spendLimitUsd` (ROR-102: a figure, or `null` for the person's off; 422 otherwise; `sleep_spend`), and `scheduledUsePlan` (machine-wide, on unless the person turned it off — ruling 4c,
2026-10-19; an off is stored as `false`; `null` is 422).
`POST /ask` with no engine — an API model with no key, or Auto with no plan and no local model (ruling 31: never a key
nobody chose) — answers that it has no engine, naming the pages it found, and calls nothing.
**Silence's switch (ruling 105 amended, 2026-12-21).** `GET /inbox/silence` answers `{state, waiting: {kind: n}, left: {why:
n}}`: `on`, `off`, or `held` (questions 30 days old were open before the rule arrived, so its first run waits). Counts
only. `POST /inbox/silence?on=true|false` sets it and answers the same; it settles nothing, the next Sleep does.
`GET ...?marks=true` adds `marks: {item id: mark}`, a digest of each question and of what would be done with it. A go whose
body is `{"only": marks}` (or part of them) is for those alone: any other question, or one that changed since it was read,
counts under `left.not_listed` and waits for a go without a list.
`POST /inbox/{id}/opened` (204) says the person has that question's card in front of them: its id and the day are kept in
Cicada's home (`question_seen`), once a day; an id with no open question is ignored.
**The web-check sweep (ruling 27b, 2026-10-19).** `POST /inbox/web-check?dryRun=true|false[&limit=N][&includeRecent=true]`
answers counts only (dry run) or `{"status": "started"}` and runs in the background; `GET /inbox/web-check` its counts.
409 while Sleep, the tidy or another sweep runs. Not a Store domain, no ETag (`features.md`).

**Device tokens (G181 phase 2, owner ruling 1, 2026-10-16).** A second machine of the person's never gets the master
token: each device gets its own **named, hashed, revocable** token (`device_tokens`, the G135 store's shape kept apart:
`$CICADA_HOME/devices/devices.db`, 0700/0600, sha256 only, `cic_dev_<id>_<secret>`, no expiry, revocation immediate).
Issuing is the person's act on the server (`POST /devices` answers `sameName`, the active devices already called that,
for the client to warn about): `cicada device add <name>` (person-only) or `POST /devices` with the master
token, which answers the token once (201); `GET /devices` lists (no token), `DELETE /devices/{id}` revokes, and
`PATCH /devices/{id} {name?, icon?}` (owner 2026-12-04, the Mac's Edit sheet after Rex's Edit Host) renames a device or
changes its picture, `this` for the server's own row (kept in `devices/this_machine.json`, which also names it to the
group); `icon` is one of `device_tokens.ICONS` (Rex's host pictures `globe`, `server.rack`, `cloud`, `macbook`,
`macmini`, `macstudio`, `desktopcomputer`, then `iphone`, `ipad`; `null` = the default), 400 off the list, and every
`/devices/status` and `/capture/devices` row carries the resolved `icon`, so the phone draws the same. A device
token opens every route but `/devices*` and the `POST`/`PUT`/`PATCH` writes under `/remote` (403: minting, rotating
or turning on a G135 connector would leave a credential that outlives the device's revocation; a device may still read
and revoke; ruling 103 lets a paired phone, and only a phone, approve a sign-in by its typed code, see **Connected apps
from a phone**) and `auth.require_token` puts the device on `request.state.device` — the
only way the server learns a call came from another of the person's machines; nothing in a header or body can claim
it. `/devices*` touch no bank (`bank_binding.NO_BANK_WRITE`). On the client the token is `CICADA_API_TOKEN`, else
`$CICADA_HOME/device_token` (0600, put there by the person), read by `runtime_layout.client_token` for the hooks, the
stdio MCP server and the CLI; the base URL is `CICADA_API_BASE` (`runtime_layout.api_base`: https, or http to a
loopback tunnel only). No installer creates, copies or logs either.

**Pairing a device with a one-time code (G212, 2026-10-22).** `POST /devices/pairing` (master token only, under
`/devices`; body `{url?}`) answers 201 `{pairing: {id, createdAt, expiresAt, state, deviceId}, code, qr: {v: 1, url,
code}}` — the app draws `qr` as a QR code (JSON, compact) and shows `code` (`XXXX-XXXX`, 31 unambiguous symbols, no
I/L/O/0/1) beside it. `url` is where the new device will reach this server (https, or http to loopback only — the
client rule; never fetched; null when omitted). The new device posts `POST /pair` `{code, name}` — an **open** path,
the code being its credential, any case, dash optional — and gets 201 `{device, token}`: its own `cic_dev_` token,
named by what the device reports (`clean_name`), exactly as `POST /devices` issues one. A code lives 10 minutes, is
spent by the first redeem in the statement that checks it, is kept only as its sha256 (`devices.db`, table
`pairings`), and at most five wait at once (409 past that). Unknown, used, cancelled and expired codes are one 404;
`/pair` answers at most ten a minute (429). `GET /devices/pairing/{id}` says `waiting | paired | cancelled | expired`
(and the device once paired, so the app closes its QR); `DELETE /devices/pairing/{id}` cancels. All outside every
bank (`NO_BANK_WRITE`). **Hyrum, mode A:** stable — the paths, `qr`'s keys (`v`, `url`, `code`, and `home` since G279, which
a phone app from before it ignores) and `v: 1`, the code's alphabet and
`XXXX-XXXX` spelling, `state`'s four words; not stable — the 10-minute life, the five-code cap, the rate.

**A phone is capture-only; the QR knows this machine's tailnet name (G212, owner 2026-10-22).** (TODO ruling 51,
2026-10-29, makes the phone a full device in G132's phase 4 — decided, not built; until then this is what runs.)
- **Said as it is (2026-12-10).** Where a phone is paired, the person reads what it may do, in words: `cicada device
  pair` and `cicada setup` from `device_tokens.PHONE_CAN`, the Mac's sheet from `Copy.DevicesPage.phoneCan`. A route
  added to a phone's list fails `test_phone_can_words.py` until a part of the sentence covers it. The 403's "may only
  send captures" stays word for word: shipped phone apps match it.
- **Kinds.** `POST /devices/pairing` takes `kind: "capture"` (the default — a phone) or `"full"` (another computer);
  the answer adds `kind` and the pairing and device wires carry it. `cicada device add` and `POST /devices` issue
  `full`, as before; a store from before the column reads every device as `full`. A **capture** token reaches exactly
  `POST /sources/save`, `POST /capture/note`, `POST /capture/file` (G91, ruling 38), `GET /capture/mine`,
  `GET /capture/queue`, `GET /capture/devices`, `GET /capture/save-options`, `GET /capture/sleep`, `GET /capture/privacy`,
  `GET /inbox/catchup/queue`, `POST /inbox/catchup/turn` and `POST /inbox/catchup/record` (`auth.CAPTURE_ROUTES`,
  exact paths) — and, since phone parity slice 5 (ruling 102, owner 2026-12-06, the phone may write a listed set), the
  Mac's own `GET`/`PUT /settings/owner`, `/sleep/schedule`, `/sleep/run-options` and `/sleep/engine` and `GET /providers`
  (see **Settings from a phone** below) — and Sleep's four run buttons `POST /sleep/trigger`, `/sleep/cancel`,
  `/sleep/run/end` and `/sleep/parked/retry` (the Mac's own handlers, each logging "from the phone" with the device id; the rest of
  Sleep's writes stay 403 except the settings listed there), the connected apps of ruling 103 (`GET /remote/status`,
  `GET /remote/connectors`, `POST /remote/oauth/match` and `POST /remote/oauth/approve`; see **Connected apps from a
  phone**), and the sources of ruling 104 (see **Sources from a phone**) — plus
  `GET /capture/mine/{episode}`, `GET /capture/pages/{page}` and `POST /inbox/inbox-{n}/resolve` (`auth.CAPTURE_ROUTE_PATTERNS`, one id each, never a
  prefix; the pages route is ruling 95, 2026-12-02: a phone reads every page, read-only; the resolve route is owner D2,
  2026-12-06: a phone answers Sleep's questions, by the file's own id only) — every
  other route, the device routes included, is 403 "this device may only send captures" — and `/healthz` gives it the
  open answer (status, version, bank ids; never the memory's path or counts). So a phone validates its token with
  `GET /capture/mine`, not `GET /devices`.
- **The home's key in the QR, and the sealed door inside HTTPS (G279, ruling 111d; `carried_door`).** `qr.home` is 43
  letters: the base64url sha256 of `"cicada-home-key-v1\0"`, the door's X25519 key and the home's P-256 signing key (x, y).
  A phone that reads it checks that the computer at `url` holds those keys before it sends the code, and from then on
  talks to it through the door of `network.md` ("The door"): same handshake, same frames, carried by three open posts.
  `POST /door/keys {home}` answers `{v, key, sign}` to whoever names the right fingerprint, else 404. `POST /door/hello`
  takes the hello's bytes and answers a 16-byte session id and the reply. `POST /door/frames/<session id in hex>` takes one
  request's frames (`Q B* E`) and streams the answer's (`S B* E`); anything that does not open is a 404 and ends the session.
  The pairing hello's tag is an HMAC keyed by `HKDF(code, "cicada-door-code-v1")`, and the code itself goes only inside. The phone
  gets its id and no token. **Before a caller is known** every refusal is one 404 (429 when limited) that says less than
  `/healthz`: the hello is read to its fixed length in 3 s, 32 at once; a failed handshake costs its source three of ten
  tokens (one back every 2 s), a good one nothing, and all failures together 3,000 a minute, because behind Cicada's own
  node a caller can name any source; a guessed code spends `/pair`'s ten a minute. Sessions: 128, 8 a device, 2 minutes
  idle, an hour at most, in memory. It is open whenever the backend is, adds no port, and needs no setting.
  **Both ways round:** a phone app from before reads `v`, `url` and `code` and posts to `/pair` as ever; a home from before
  sends no `home` and a newer app pairs as today. `POST /devices/me/report` answers `homeKey: true`, so a phone paired the
  old way can tell its person once that pairing again makes the link stronger. **Pairing again in place:** a hello that
  proves a code is a pairing even from a phone the home knows, and one that holds its row's key keeps that row (its name
  and last use renewed, what it held before still good, in case the answer never reaches it). **Typing the address and the code** carries
  no key: that pairing rests on the address's certificate, Tailscale's word on which computer holds the name, and a code
  that works once in ten minutes; it does not prove the home.
- **A removed device is told so (G279).** A 401 to the removed device itself (its very token, or its own key over a carrier)
  carries `Cicada-Device: removed`; no other refusal does, 60 days unused included. A phone deletes what it keeps only on that.
- **The QR's `url`.** With no `url` in the request the backend fills it from
  the person's own `tailscale serve` of the backend port: one bounded (2 s), read-only `tailscale funnel status
  --json` — the same ServeConfig read `GET /remote/status` already makes, no new command, no LocalAPI socket
  (`reach.tailnet_backend`). The ServeConfig is the only local answer that proves an address reaches the backend; the
  machine's DNS name alone would put a URL in the QR that leads nowhere until the port is served. A serve that is also
  **funnelled** is never used (`reach.public: true`): the backend has no public port (G181). The answer's `reach`
  (`{tailscale, url, public, serveCommand, via, skipped}`, null when the request named a `url`) says what the person would run when
  nothing serves the port: `tailscale serve --bg --https=8443 <port>` — tailnet only, 8443 because 443 is where the
  G135 listener's funnel goes and a port is served or funnelled, never both. Cicada never runs it. **Only an address
  that answered (2026-12-11):** Cicada's own node first, once a handshake on it worked (up to 6 s for one nearly
  ready), then the served address once this backend read its own `/healthz` through it; one left out is in
  `reach.skipped` as `{via: node|serve, url, why}`, `why` in words for the person. A `url` the person names is theirs
  and is not checked.
- **A thought in the person's words: `POST /capture/note`** `{text, title?, id?}` (demo-gated, Awake: no Sleep gate, no
  model). One `user:` turn — the person's own words, never `origin: mcp` — staged through `episode_staging` (scrub,
  one writer, `source_id` `note:<device>:<id>`), queued for Sleep, `device` stamped; `origin: phone` from a capture
  device, `note` from any other token. Its identity is `id`, else the `Idempotency-Key`, else the words themselves.
  `at` (aware ISO, optional) is when a paired phone wrote it: its outbox may hold a note for days, so the turn, the
  timestamp and the episode's id day say that time (decay counts from when it was said). `saved_at.capture_instant`
  bounds it, here and on `POST /sources/save`'s own `at` (a link saved with no reason; a `why.at` wins): never naive,
  never in the future (60 s of skew), never before the device was paired. A time outside that is ignored, never a 422,
  and the arrival time stands. An older Mac ignores the field.
  Answers `{status: created|updated|unchanged, episodeId}`. Links stay on `POST /sources/save` `{url, note?, why?}`. **A link carries its reason (G91, 2026-11-30):** `why: {reasons[]?, text?, at?}` is the reason given with the save (the phone's share sheet: one act, one queued item), written by `saved_why.attach` — the writer behind `POST /sources/saved-why` — in the save's own commit for a new link, alone for one already saved (a new dated reason; the same `at` again replaces itself). `via` is `phone` from a capture-only token, never the client's word. `at` is when the person saved it on the device: **not bounded by age** (an outbox never expires), and it dates a new link's episode too. A naive, unreadable or future time (a phone whose clock runs ahead) is ignored, never a 422 (`saved_at.capture_instant`, the same rule for a picture's `why.at` on `POST /capture/file`): a queued save has one body forever, so a refusal would hold it for good. When `why.text` is given, `note` is not written (it is what a server from before the field keeps); a reason of keys alone leaves `note` a note. The answer adds `savedWhy`; an empty or unknown reason is a 422 before anything is fetched or written.
  **A voice note (G91, ruling 38, 2026-10-23):** `kind: "voice"` (default `"text"`) when the phone transcribed the
  person's speech on the device — no audio is ever sent, and no model runs here; the episode records `note_kind:
  voice` and its default title is "Voice note". A typed note records nothing new; an older server ignores the field.

<!-- Part of ../api.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# What a paired phone may call

- **A photo or a file: `POST /capture/file`** (G91, ruling 38; demo-gated, Awake: no Sleep gate, no model reads the
  file). Multipart: `file` plus `caption?` (the person's own words, ≤ 16k), `title?`, `id?`. Accepted by the bytes,
  never the client's word: JPEG, PNG, HEIC (magic bytes), PDF (`%PDF-`), and plain text only when declared
  `text/plain` or `.txt` **and** valid UTF-8 with no NUL — anything else is 415; past 25 MB is 413 (`capture_files.
  MAX_BYTES`; `request_limits` refuses a declared body past 26 MB before it is spooled), empty is 400. Images are kept
  exactly as sent, HEIC included: the server keeps no image library, a headless Linux host has no `sips`, and a
  re-encode would lose the person's original for nothing capture needs.
  - **A picture is a save (2026-12-01, `saved_images`):** an image's episode is `origin: saved-image` with sections, not
    a turn (`capture-and-sleep.md`, "A picture saved from the phone"). It also takes `why` (JSON `{reasons?, text?,
    at?}`, the link save's reason; 422 when out of shape), `text` (the words the phone read from it, the picture's),
    `text_by` and `preview` (a JPEG ≤ 1600 px a side and ≤ 600 KB, kept as `<sha256>.preview.jpg` beside the bytes; 422
    otherwise), and answers `message`. `GET /capture/pictures/{episode}` serves the preview, else the picture
    (`?full=true`: the picture as sent), read from the episode's record, never a path a request names; not a capture
    route, so a capture-only phone token gets 403. A PDF or a text file is as below.
  - **Where the bytes live:** outside every bank and git repo, `$CICADA_HOME/files/<bank>/<sha256>.<ext>` (0700/0600,
    content-addressed, written atomically before the episode), never served back but a saved picture's (below). The rail is the one site captures
    and Messages photos keep: pixels the scrub cannot clean never enter the bank, so **no thumbnail in the bank either**
    (a site capture showing the person's account keeps even its thumbnail outside). A photo's EXIF stays with it.
  - **What the bank holds:** one episode through `episode_staging` (scrub, one id rule, queued for Sleep, `device`
    stamped, `source_id` `file:<device>:<id>`): a `user:` turn with the caption then `[image: <name>]` or
    `[file: <name>]` (Messages' attachment shape), the file in `turn_extras` (name, size, type, never a path), and
    `file: {kind: image|pdf|text, mime, name, size, sha256}`; a plain-text file's words are a second `user:` turn
    (scrubbed, first 16k characters), as a shared text already is. `origin: phone` from a capture device,
    `device-file` from any other token (its own Sources row, "Files from your devices"). Identity: `id`, else the
    `Idempotency-Key`, else the bytes (the same file twice is one episode). Answers `{status, episodeId, file: {kind,
    size, sha256}}`. Sleep reads the caption and a text file's words; describing a picture or reading a PDF's pages
    is G195's and G91's later business.
- **`GET /capture/mine`** (a device token): the asking device's newest captures, at most 20 of the newest 500
  episodes — `{captures: [{id, title, timestamp, processed, url}]}`, never a body, never another device's.
- **`GET /capture/mine/{episode}`** (a device token; 2026-12-02, the phone's detail view): ONE of the asking device's
  own captures in detail: `{id, title, url, origin, kind, timestamp, deviceName, text, why, state, pages, claims}`.
  `text` is the person's own lines of it (its `user:` turns, at most 4000 characters), `why` the reason as
  `saved_why.wire` gives it, `state` `waiting | read | consolidated` (read and at least one page lists it), `pages`
  `[{id, name, type}]` and `claims` `[{id, text, pageId, pageName}]` what `provenance.episode_citations` says this
  capture taught (current beliefs, at most 30). Any episode the asking device did not write (another device's, a
  source's, a missing one) is the same 404: a phone reads no other device's or source's capture.
- **`GET /capture/pages/{page}`** (a device token; ruling 95, owner 2026-12-02, the phone's page view): ONE page of the
  memory, read-only, as the Mac's card shows it: `{id, name, type, status, prose, claims, whereToCheck, related, links}`.
  `prose` is the page's text without its claims fence (`served_prose`), at most 6000 characters, or to its end with
  `?whole=1` (at most 200,000); `links` maps each `[[target]]` in it, as written, to the `{id, name}` it opens, leaving out
  a target no page or two pages answer to; `claims`
  `[{id, text, predicate, context, observer, validFrom}]` its current beliefs (`/entities/{id}/claims`'s selection,
  events left out, at most 200), `whereToCheck` `[{ref, kind, label, linkKind, proposed, entity}]` its declared sources
  (`/entities/{id}/sources`'s rows, cut), `related` `[{id, name, type}]` the related pages that exist (at most 40). A
  merged-away id answers the page it became; anything else missing is 404. It writes nothing, and every page write stays
  403 to a phone. Revoking the phone on the Mac ends it at the next request: the token is read from the store on each
  one, bearer and relay alike.
- **`POST /capture/pages/check`** `{held: [id], pages: {id: version}}` (a device token; ruling 117): `{gone, changed}` for the
  pages a phone keeps. `held` (at most 60) is answered by whether each page is still there, so deleted ones leave the phone
  first; `pages` (at most 5) are compared by `version`, the hash each `GET /capture/pages/{page}` answer carries; one
  the Mac can't read counts as changed, so it never costs the others their answer. One at a time per phone (429).
- **`GET /capture/memory`, `GET /capture/memory/{group}`, `POST /capture/find`, `POST /capture/ask`, `GET /capture/ask/{id}`**
  (a device token tied to its key; ruling 117, `phone_memory`): the phone's Memory tab, box and Ask. `memory` answers
  `{groups: [{key, count, pages: [{id, name, type, lastHeard}]}]}` (projects, people, ideas, saved, tools, organizations,
  places; five pages each, most recently heard first, archived and dropped left out), `/{group}` one of them by `offset` and
  `limit`. `find` takes `{query, whole}` and answers `{pages: [{id, name, type}]}`: names as the person types, by meaning too
  with `whole`; words go in a body so no access log holds them. `ask` takes `{id, query}` (an id the phone makes; the same
  id twice is one question) and answers 202; the answer is read at `ask/{id}`: `{id, state: working | done, answer: {text,
  confidence, gaps, pages: [{id, name}], conversations: [{title, day}], conversationCount, failure, resetsAt}}`, by the asking
  device only, for 15 minutes, in memory only. 429 past two at once or 40 an hour. Never a conversation's text or id.
  With `withQuestion` (ruling 120, 2026-12-22) the answer also has `question: {item, gaps} | null`: the one open question
  about its subject, chosen by `ask_question` as for the Mac, as a whole row of `/inbox/catchup/queue`, and the `gaps`
  lines it says already; `skipQuestions` names the ones the conversation has shown. Without it the key is absent.
  `text` and `gaps` are for a person, so their days are in words (`day_words`); agents' `/ask` keeps them exact.
  The times a phone asked are in `$CICADA_HOME/devices/phone_asks.json` (ids and times only). These routes are answered
  where they arrive (`replica_routes` `LOCAL`), never forwarded.
- **422** (every route, 2026-12-22): `detail` is `[{type, loc, msg}]`; what was sent is never repeated.
- **`GET /capture/devices`** (2026-12-02, the phone's Devices screen): `GET /devices/status`'s rows, one rule for
  connected, cut to `{id, name, icon, role, kind, current, connected, linkState, how, lastSeenAt, home, keepsCopy,
  revoked, queue}` (`capture.CAPTURE_DEVICE_FIELDS`): never a device's keys, setup, catch-up or unsent counts. Revoking stays a
  full device's.
- **`GET /capture/queue`** (a device token; 2026-11-30, the phone's read-only Sleep tab): what waits for tonight's
  Sleep, as **counts** per source, the asking phone's own items, and (ruling 101, 2026-12-06) **every waiting item by
  title** — `{total, sources: [{origin, count, mine}], mine: [{id, title, url, timestamp, waitingSince, state, origin}],
  items: [{id, title, origin, state, reason, attempts, change, waitingSince, device}], kept, keptPerNight}`. `items`
  is newest first; `change` is `new`, `updated` or `removed` (`episode_revision.waiting_state`, as `/sleep/episodes`);
  `device` is the sender's own name (the home's name for this computer). It never carries a link, a preview or a body
  for anyone's item, and only the phone's own captures open by id; a Cicada without `items` keeps the phone's earlier
  screen. The rows and the rules are `GET /sleep/queue`'s, one
  selection (`sleep_queue.collect`: the older-saves pile is `kept`, what no model reads is no row), cut to the rows
  that still WAIT (`sleep_queue.waiting`, 2026-12-02): a `filed` row a finished drain still lists is done and is no
  count, the Mac's own rule (its Queue hides `filed`), so the phone and the Mac say the same number with the same
  split; `sources` is those rows grouped by
  `sleep_cycle.queue_origin` (the key the Mac's Sleep page groups by), largest first, ties by key, `mine` the number of
  that source's rows the asking device sent (`device` stamp equal to its id); `mine[]` is the asking device's own waiting
  items, newest first, with the queue's `state` (`waiting | reading | read | filed | could_not_be_read | parked`).
  **The limit a capture-only token keeps (a lost phone reads no memory):** an item another device or source sent is a
  number in `count`, never an id, a title, a link or a time; the asking device's own link is the one URL it sees.
  Frontmatter only (the bank index), never a body; the master token has no device and gets 400. Hyrum, mode A: stable —
  the five keys, the three `sources` keys, the `mine` keys; not stable — the order inside a tie.
- **Settings from a phone** (2026-12-06, phone parity slice 5, ruling 102; `test_capture_settings.py`). Ten exact pairs
  join `auth.CAPTURE_ROUTES`: `GET`/`PUT /settings/owner` (name, handle, email; the commit's body says `via: phone
  <device id>`), `GET`/`PUT /sleep/schedule`, `GET`/`PUT /sleep/run-options`, `GET`/`PUT /sleep/engine`, `GET /providers`
  and `GET /capture/privacy` (`{connectorFetch, feedFetch, logoFetch, telemetry}`, booleans from the functions that
  enforce them; not `/status`, which also counts the inbox). The Mac's handlers answer, unchanged for the master token and a
  full device. A phone's `PUT /sleep/engine` is held by `sleep_engine_prefs.phone_choice_refusal`: Auto, or a card that is
  available and connected (the API-key card needs a key on the Mac); never `allowOverage: true`; anything else is 403
  with a sentence and nothing is stored. Each phone write logs `via phone <id>`. Still 403 to a phone, and tested:
  `/connections*`, `/devices/{id}`, `/storage*`, `/settings/editors`, `/settings/agent-folders`, `/settings/training-record`, `POST
  /sleep/engine/models/refresh`, `/status`.
- **`GET /inbox/unreadable`** (2026-12-11): `{count, items: [{id, reason}]}`, the open questions whose file the inbox cannot
  show (`reason`: `format`, or `value:<field>`), never a word of them. On demand, like `GET /inbox/settled`: no ETag, no
  Store domain. The app says the number under the Inbox's questions (`features.md`, "Open decisions").
- **`GET /inbox/catchup/queue`** (any token; a phone's since 2026-12-06, phone parity slice 4, owner D2): the questions Cicada
  asks in a sentence, in the served order (`question_order`, the most used pages first), with the one-tap answers under
  each — `{total, pages, items: [{itemId, kind, variant, entityId, entityName, line, reason, onPage, options: [{key,
  label}], taps: [{id, label, role: answer | notNow | skip, resolution | null, noted?, itemId?}], words, mergeSame,
  mergeDifferent, chain?, pairs?}], stopped}`. `stopped` (2026-12-22, ruling 120): `sensitive` while private text is held
  back, else `agent_request` while an app asks for more, else null; never how many. `catchup_queue` is the Mac's `HomeQuestions` (`askable`, `leads`) and
  `CatchupAnswers` (`chips`, `ownWords`, `noted`) in Python, pinned row for row by `test_catchup_queue.py`: a
  divergence, a fold, an agent's request, a shown-never-asked conflict and a merge with no other side are not in it (they
  wait in the Mac's list). A `resolution` is the resolve route's own body (`action`, `answer`, `optionKey`, `remindDays`,
  `mergeTarget`, `mergeSurvivor`); `words` says how typed words settle the question (the phone fills `answer`), null when
  it takes none. Never a cause, a quote or a row of evidence. Hyrum, mode A: stable — the keys above; not stable —
  which questions are in it (the order and the filter follow the Mac's).
- **A phone's answer** (`POST /inbox/inbox-{n}/resolve`, 2026-12-06, owner D2): the route is the Mac's own, the id is the
  file's own (`inbox-012`; an agent's request, a group or a decision has another shape and stays 403), and the answer is
  the person's, so a kind only the person answers (`sensitive`, `chat_follow`, `page_edit`) takes it; an agent still gets
  403. The route stamps it from the token that signed the request, never from the body (`via` is overwritten with
  `phone`, `deviceId` with the device's id, on every call): the commit carries `Cicada-Via: phone <device id>`, the
  ledger's resolution row `via: phone` and `device`, and the catch-up chat's episode (`POST /inbox/catchup/record`)
  `via` and `device`. A held answer's Undo is the phone's own (it sends nothing until its window passes), as the Mac's.
- **Connected apps from a phone** (2026-12-06, phone parity slice 6, ruling 103 amending ruling 32, on ruling 102's list;
  `test_phone_connect.py`). A paired phone reads `GET /remote/status` and `GET /remote/connectors`, removes one with
  `DELETE /remote/connectors/{id}` (8 lower-case letters or digits; an agent token, never listed, is 404 to a phone), and
  approves a sign-in the way the Mac does: `POST /remote/oauth/match` with the code its own browser page shows, then
  `POST /remote/oauth/approve` (the phone asks for Face ID first), or `POST /remote/oauth/requests/{ref}/deny` with the
  `ref` the match gave (`rq_` + 16 hex). The POSTs sit under the master token's write prefix, so they are let through
  for a capture-kind device alone (`auth.PHONE_REMOTE_WRITES`); a full device is still 403 there, and every other
  `/remote` route (Funnel, `/remote/settings`, a link connector's create and rotate, the waiting list, deny-all) is 403
  to a phone, which a test walking the router holds. The connector a phone approved says so: `approvedVia: "phone"` and
  `approvedDevice` (its id; both null for the Mac's), stored in the row's `approved_device`. **Removing the phone ends
  them (2026-12-10):** `DELETE /devices/{id}` revokes every app that phone approved, with its tokens, and names them in
  `endedApps` and `text`; the Mac's own and another phone's stay. The ledger's
  `connector_auth` event adds `via`/`device` for a phone's approve and revoke, and a deny logs a line. Wrong codes are
  limited per phone (10 a minute, the Mac's own bucket's shape, kept apart from it), and a phone that spent its bucket is
  answered 429 before its code is looked at, so a guessing loop learns nothing.
- **Sources from a phone** (2026-12-06, phone parity slice 7, ruling 104 / DECISION 5, amending rulings 95 and 32 for
  sources; `test_phone_sources.py`). A paired phone reads `GET /sources/connectors` (the rows the Mac shows; never a
  credential's value), and for a connector id in the registry (exact ids, `auth._phone_source_route`) starts a sign-in
  with `POST /sources/connectors/{id}/authorize` (its answer's `redirect` is the loopback address the phone's app listens
  on; additive, the Mac reads `authorizeUrl` and `state` as before), hands back what it caught with
  `POST /sources/connectors/{id}/finish` `{state, code}` or `{state, error}` (answers the connector's status; 400 in words
  for an unknown, spent, expired, other-device or Mac-started state, or a sign-in that ended without a code; the body is read
  by hand, so no refusal echoes it), and chooses what a new connection reads with `GET …/{id}/containers` and
  `PUT …/{id}/scope`. GitHub: `GET`, `POST` and `DELETE /sources/github/connect`, `POST /sources/github/connect/poll` and
  `POST /sources/github/connect/installation`. A source that needs the Mac first (Google's client file, an app's own
  credentials, a token source) answers the phone 409 "Set up <source> on the Mac first."; a phone starts at most 5
  sign-ins a minute (429). Credentials, the client file, Sync now, Disconnect and every other sources route stay 403 to a
  phone (a test walks both routers). A connect from the phone writes `connected_via: "phone"` and `connected_device` into
  the connector's `sync_state.json` entry; a connect on the Mac clears them.
- **`GET /capture/sleep`** (a device token or the master's; 2026-12-06, phone parity slice 1, ruling 95: reads): Sleep's
  state for the phone's room and Queue — `{status, stage, paused, cancelled, error, run: {read, total, perSource:
  [{origin, read, total}]} | null, lastCycleAt, scheduleOn, unprocessed, restedPercent, mood, sky, drain, cancelling, canContinue, continueWaits}`. `drain` is whether the running cycle reads
  everything waiting in batches (its one control is Pause, else Cancel), `cancelling` a stop already asked,
  `canContinue` whether a paused run can be continued (false for an engine that needs a fix), `continueWaits` that a
  weekly plan limit's reset is still ahead (ruling 102). `stage` is the
  active stage 1-5 while it runs (else null); `error` is only whether the last cycle failed (never its text); `run` is
  the cycle's `queue_by_origin` / `read_by_origin` while it runs, largest first; `scheduleOn` is the schedule's
  `enabled` (the lamp); `unprocessed` and `restedPercent` are `sleep_debt`'s. `mood` (`awake | sleeping | digesting |
  happy | hungry | reading | error`) is `sleep_mood.derive`, a port of the Mac's `deriveSleepPageMood` without its
  upload-in-flight hint, pinned by `test_sleep_mood.py` row for row; "just finished" is `SleepState.finished_monotonic`
  under 6 s. `sky` is `mist` while a cycle runs, `cheer` for one that just finished and was not cancelled, else `none`
  (the phone draws a rainbow or a shooting star by its own clock). Counts and words only: no title, no item.
  Hyrum, mode A: stable — the twelve keys, the mood and sky words; not stable — `perSource`'s order inside a tie.
- **`Idempotency-Key`** on `POST /sources/save`, `POST /capture/note` and `POST /capture/file`: a resend with the same key gets the first
  answer and writes nothing (`idempotency`). Measured on a scratch server: a link with a note resent **without** a key
  writes one more "Note on …" episode; with the key, none. Keys are scoped to the sender (`device:<id>` or `server`),
  the pinned bank's id (a replay after a bank switch runs in the bank now open) and the route, kept as sha256 with the answer's JSON in `$CICADA_HOME/idempotency/keys.db` (outside every bank),
  for 24 h; only a 2xx is kept, so a refused save (Sleep, a bad link) runs again.
- **Hyrum, mode A:** stable — the two kind words, `CAPTURE_ROUTES`' routes (`/capture/file` added 2026-10-23 and
  `/capture/queue` 2026-11-30, `/capture/sleep` 2026-12-06, additions only: no route left the set), `qr`'s keys, `reach`'s four keys, the note and mine shapes, the note's two
  `kind` words, the file route's form fields and answer keys, the episode's `file:` record keys, the header name; not
  stable — the 24 h TTL, the 20/500 limits, the suggested 8443, the 25 MB cap, the `$CICADA_HOME/files` layout.

**Key-bound device tokens, narrower pairing, the reach guide (G212, owner 2026-10-29).** Nothing here needs a third
party: no relay, no account, no public port (the T3-Connect comparison is in the G212 row).
- **Key-bound tokens (`device_proof`, RFC 9449's DPoP shape).** A device may bind its `cic_dev_` token to a P-256 key
  that never leaves it (the phone's Secure Enclave). `devices.db` keeps the key's RFC 7638 thumbprint beside the token's
  hash (`key_thumbprint`, `key_bound_at`; a store from before gains both columns, every old device reads unbound). A
  bound token works only with a `DPoP` header: a compact JWS, `typ: dpop+jwt`, `alg: ES256`, the public key as `jwk`
  (no private member), claims `htm`, `htu`, `iat`, `jti`, `ath` (the token's sha256). Checked: the signature and the
  thumbprint, the method, **the path only** (the person's `tailscale serve` terminates TLS, so the authority a phone
  signed is the overlay's), `iat` within 300 s, `jti` unseen in that window (one in-process cache; the backend runs one
  worker), `ath`. **Strict types (security review, 2026-10-29):** each part's JSON refuses NaN and ±Infinity outright;
  `iat` must be a whole number (not a bool, float or string, within 0…2^53) — Python's `json` reads NaN and every
  comparison with it passes, so a NaN proof would otherwise never expire; `htm`, `htu` and `ath` must be strings. `Authorization` may say `Bearer` or `DPoP`. Never a fall back to bearer: a bound token with no proof
  or a failing one is 401 `WWW-Authenticate: DPoP error="invalid_dpop_proof", error_description="<reason>"` (`missing`,
  `malformed`, `unsupported`, `bad_signature`, `wrong_request`, `stale`, `replayed`, `wrong_token`, `wrong_key`), checked
  before the kind and master-only 403s. `/healthz` gives a bound device its full answer only with its proof. Wires add
  `keyBound` and `keyBoundAt` to a device and to a `/devices/status` row (with `kind`); the thumbprint never.
- **Born bound, or bound later.** `POST /pair` with a `DPoP` proof (no `ath`: no token yet) mints a bound token; a
  proof that does not pass is 400 and spends nothing. `POST /devices/me/key {narrow?: "capture"}` (`auth.
  DEVICE_SELF_ROUTES`: any device token, about itself only; `NO_BANK_WRITE`) binds an unbound device once — the same key
  again is `changed: false`, another key 409 (a new key is a new pairing), the master token 400 — and may narrow it to
  capture-only. So an already-paired phone keeps working, reads "not yet key-bound", and upgrades by itself.
  **Until then a phone only sends (ruling 111b, 2026-12-10).** A `capture` token with no key reaches
  `auth.UNBOUND_PHONE_ROUTES` alone (save, note, file, book, and its own recent captures): a copy of it works anywhere,
  so it reads no page and changes nothing. Every other route is the 403 phone apps already read as "not yet".
  **A `full` device is never key-bound yet** (review 2026-10-29): its hooks, MCP server and CLI share its one token and
  cannot sign, so binding it could only break that computer's capture. `/pair` with a proof that would mint `full`, and
  `/devices/me/key` on a `full` device without `narrow: "capture"`, answer 409 `{code: "full_device", detail}`; the code
  still waits and nothing changes. A token someone else bound first is a lockout only the person ends: the phone says
  so ("revoke <name> on your Mac, then pair again"), and after a pairing the Mac offers to revoke an older active row of
  the same name, behind Revoke's own confirmation.
- **Face ID the home checks (ruling 111b).** `POST /devices/me/presence-key {jwk}` keeps the thumbprint of a second key
  the phone's Secure Enclave uses only after Face ID or the passcode: a bound phone only, once (another key is 409, pair
  again), never the phone's everyday key. From then on `auth.PRESENCE_ROUTES` (`POST /remote/oauth/approve`,
  `POST /sources/github/connect`, `PUT /sleep/engine`) and a source's `authorize` need a `Cicada-Presence` header: the
  `DPoP` shape signed by that key, plus `bh`, the body's sha256, so a yes to one request is no yes to another. Without
  it: 403 with the reason in `Cicada-Presence-Error` (the enum above, or `wrong_body`). A phone whose app is older than
  this sends no key and stays as it was; the device row's `faceIdChecked` says which.
  **The check is the same by every way in** (2026-12-11): a request the relay or the sealed door carried needs the header
  too (its proof names no token, since none travels). Until then those two skipped it
  (`test_phone_access`, every guarded route by every carrier).
- **60 days unused, pair again (ruling 111b).** A `capture` device with no admitted request for
  `device_tokens.UNUSED_PHONE_DAYS` is a 401 that says so; a refused try is not a use. Its rows carry `lapsed`. Never a
  computer, whose hooks run with nobody there to pair it.
- **A browser (G187).** `POST /pair` takes `browser: true` from the web UI: the device row is marked `browser` (on the
  wire `browser: true`, present only on a browser's row, and the `globe` icon unless the person chose one), it is otherwise a `full` device, and it opens no
  home-network door (a browser reaches this API only). A registry from before the column imports as not a browser.
- **Narrower scopes.** `POST /pair` takes `kind`: a device may only narrow its code (a phone asks for `capture`, so a
  computer's code shown by mistake still mints a capture-only phone), never widen it. Audit 2026-10-29: `capture`
  reaches exactly `CAPTURE_ROUTES`, `/healthz`'s open answer and the self route; `/v1/*` refuses device tokens (a
  connector's only); the bank headers check, never select. `full` stays every route but the master-only ones (ruling 28:
  the person's own machine counts as local; narrowing it needs a ruling). Revoking is read by the very next request
  (no cache in front of `devices.db`; tested).
- **The reach guide: `GET /devices/reach[?check=true]`** (master token, under `/devices`). `{tailscale, step, command,
  url, dnsName, check}`: `tailscale` from one bounded (2 s) read-only `tailscale status --json` (`BackendState`,
  `Self.DNSName`) — `missing | not-running | logged-out | stopped | running`; `step` one of `install, open, sign-in,
  turn-on, serve, unfunnel, ready` (`reach.GUIDE_STEPS`; `unfunnel` comes first whenever the backend port is
  funnelled, even beside a tailnet-only serve of it — every ServeConfig entry is read, and no address goes in a QR
  while it is open); `command` the exact command to copy (`tailscale serve --bg
  --https=8443 <port>`, or `tailscale funnel --https=<p> --set-path=/ off` for a funnelled backend port; each off leaves any other handler on the port); `url` only at `ready`, from
  the ServeConfig read `tailnet_backend` already makes. `check=true` fetches this machine's own served `/healthz` the
  way a phone would — no token, no redirect, no proxy env, 3 s (`reach.self_check`) — and answers `{ok, failed, ms}`,
  `failed` one of `dns, overlay, backend, not-cicada, other-cicada` (version and memory id compared). At `ready` it also
  carries `stopCommand` (`tailscale serve --https=<that mapping's port> --set-path=/ off`). Not a Store domain, no ETag.
- **One click: `POST /devices/reach/serve {action: serve|stop}`** (master token; owner 2026-10-29, "Yes, one click").
  Runs exactly the guide's `command` on the `serve` step or its `stopCommand` on `ready` (`reach.run_serve`: argv built
  from the backend's port and the ServeConfig, never from the body; argv only; 10 s; stdin closed), then answers
  `{ok, message, ran, reach}` — `reach` the fresh guide, checked when served. Any other step runs nothing and answers
  `ok: false` with the sentence; an unknown action is 422. Never `up` or `funnel`. Write admission: outside every bank.
- **The connector's public address: `GET /remote/funnel[?check=true]`, `POST /remote/funnel {action: on|off, shown}`
  (ruling 59; the POST is master-token, `network.md`).** `{step, message, command, stopCommand, url, answers, fixUrl}`:
  `step` one of `reach.FUNNEL_STEPS` (`install, open, sign-in, turn-on, update, port, unknown, address, taken, terminal,
  off, on`), `command` only at `off`, `stopCommand` only at `on`, `url` only when `check=true` and the probe passed,
  `answers` true, false, or null when nothing was asked, `otherProgram` true when the listener is down and something else
  holds its port, `others` every other public mapping on this machine, each `{url, port, message, command, kind}`, the
  command to copy. `PUT /remote/settings` turning the connector off also closes its address and answers `funnelNote` (null only when it read Tailscale and there was nothing to close, or Tailscale isn't installed). The POST answers `{ok, message, fixUrl, ran, funnel}`; an unknown
  action is 422, any other step runs nothing and says why. `/remote/status` keeps every field and meaning (Hyrum):
  `detectedUrl` stays the ServeConfig's say-so, and `funnelCommand` stays a non-empty string to copy, whose value now names
  a port safe on this machine, or is a harmless shell comment when none is (`network.md`). Not a Store domain, no ETag. Write
  admission: outside every bank; on a replica, refused.
- **Cost (measured 2026-10-29, TestClient in process, synthetic bank, N = 300 each, p95):** the proof verify alone
  0.06 ms; the device store's verify 0.98 → 0.57 ms (its DDL now runs once per process, not per request); a phone's
  `POST /capture/note` 5.62 ms before, 4.79 unbound, 5.44 bound; `GET /capture/mine` 4.76 / 3.92 / 4.94; a client's
  `POST /tools/call cicada_recall` 6.25 / 6.38 / 6.04 — within run-to-run noise of each other.
- **Hyrum, mode A:** stable — the header name and scheme words, the reason enum, `keyBound`, the self route's path and
  `narrow` word, `GUIDE_STEPS`, `CHECK_FAILURES`, the reach keys; not stable — the 300 s window, the cache sizes.

**The agent API (G213, 2026-10-22).** For an agent that speaks HTTP but not MCP. `POST /v1/<op>` with
`Authorization: Bearer <connector token>` and a JSON object body. **Generated from the remote tool table (ruling 38,
2026-10-23):** every `REMOTE_TOOLS` entry is exactly one operation unless `agent_api.EXCLUDED` names it with its reason
(only `cicada_handshake`: `GET /v1/me` and `llms.txt` carry it), so the same token gives the same powers on `/mcp` and
`/v1`, and the stdio-only tools (`continue`, `edit_page`, the saved-list and profile reads, explore, design, skills)
stay off both. 27 operations. **Stable, frozen as #424 shipped them:** `recall`, `ask`, `page`, `timeline`,
`project`, `save_note`, `save_url`, `write_claim`, `retract_claim`, `inbox`, `resolve_inbox` (`agent_api.STABLE`;
`cli_map`'s `api_op` column spells the seven that are not their CLI command). **Added, each its `cli_map` command
spelled with underscores (`Row.operation`):** `hub`, `perspective`, `source_list`, `source_add`, `source_change`,
`progress_add`, `backlog_list`, `backlog_add`, `backlog_note`, `inbox_record_check`, `video_queue`, `video_claim`,
`video_record`, `read_queue`, `read_record`, and `capture_turns` (`capture-turns` in `cli_map`, MCP only: a relayed turn
is stored `evidence_kind: assistant` with `relay.connector`, never the
person's own words). **One episode per conversation (ruling 32, G104):** `capture_turns` alone keeps the
`conversation` argument on `/v1`. `"conversation": "new"` starts one — Cicada mints the handle (`mint_handle`) and
answers it as `data.conversation` — and every later turn passes that handle back; a handle another token got (or any
other string) is 400 `invalid_arguments`, nothing written, never merged into someone else's record. With no
`conversation` a turn goes to the token's day bucket (`rc_<id>_<day>`) — the documented fallback, as on `/mcp` without
a handle — so a caller relaying two conversations a day must start each with `"new"`. `test_agent_api.py` pins the operation set to
`REMOTE_TOOLS − EXCLUDED`, the eleven names to their tools, each new name to its row, each operation's scope to
`catalog.TOOL_SCOPE`, and `/v1/openapi.json`'s validity; a tool added to one table and not the other fails CI.
Each operation is one remote tool (`api/remote/agent_api.OPS`), its arguments the remote schema's minus
`conversation` (except `capture_turns`, above), run through the shared
`RemoteRuntime` (scopes, G199 contract, Sleep and demo gates, the daily `ask` cap, fenced reads, `connector:` and
`origin: remote:<id>` provenance, one ids-only `remote_call` row). Every answer is `{text, isError, code, data}`:
200 (isError true for a body's refusal), 400 `invalid_arguments`, 401 `invalid_token`, 403 `denied` / `origin`,
404 `unknown_operation`, 409 `sleep_writing` (with `Retry-After`) / `demo`, 413 `too_large`, 429 `capped` /
`rate_limited`, 500 `error` (the class only). `GET /v1/me` names the token, its scopes, expiry and operations;
`GET /v1/openapi.json` (OpenAPI 3.1, generated from the remote schemas) and `GET /v1/llms.txt` = `GET /llms.txt`
describe it and are open. `/v1/*` sits outside the app-wide bearer check (`auth._OpenPaths`) and checks its own:
**only a connector token** — the master token and a device token are the person's machines, an agent is not, so both
are 401 there. Any `Origin` is refused. The same API rides the G135 listener (`network.md`). **No third door**
(ruling 38): an MCP client uses `/mcp`; everything else uses `/v1` and `/v1/openapi.json`. A scope-denied or malformed
call answers the same sentence and `code` on both doors (one `RemoteRuntime.call`, one `tool_contract`); `sources`
gates every verbatim word on `/v1` as on `/mcp` (`ToolContext.raw_excerpts`).
**Clients of `/v1` are not doors (ruling 38a, 2026-10-29).** A library that runs in an agent's own process and speaks
only `/v1` with an agent token adds no route and no power. The first is `clients/memory-tool` (Python and TypeScript):
Claude's API memory tool (`memory_20250818`) with `/memories` mapped onto `/v1` — `README.md` (`GET /v1/me`),
`recent.md` (`timeline`), `hubs/` (`hub`), `search/<words>.md` (`recall`), `pages/<id>.md` (`page`, `view_range` →
`start`), `sources/` (`source_list`), each listed only when the token's scopes reach it; writes only to `notes/` via
`save_note` (a revision is a new note, never an overwrite); delete and rename refused with a sentence; paths checked
client-side before any request. Its README is the setup. A client that needs more than `/v1` offers gets a `/v1`
operation (and its remote tool), never its own reach into the bank.
**Agent tokens:** `POST /agent-api/tokens` `{name, scopes?, expiresInDays?, baseUrl?}` (master only:
`MASTER_ONLY_WRITE_PREFIXES`) makes a connector row with `auth: "api"` and answers once `{token, agent, prompt,
baseUrl}` — `cic_api_<id>_<secret>`, scoped (default `search`/`read`/`record`), expiring 7/30/90, revocable at
`DELETE /agent-api/tokens/{id}`, listed at `GET /agent-api/tokens` and never in `GET /remote/connectors`; `prompt` is
the one paragraph the person gives the agent (base URL, the header, "read llms.txt first"). It opens `/v1` only,
never `/mcp`, and is never rotated (revoke and make a new one). Its writes carry `harness: agent-api` (an enum, for
frontmatter and the ledger) and `Cicada-Author: api:<name>` (the agent's name as the person typed it, `[a-z0-9-]`,
≤ 32), a `harness` contributor. **Why the connector token, not a device token:** a device counts as local (ruling 28:
the G198 trust list, every route); a third-party agent must be scoped, expiring and never the person's own words —
exactly a connector. **Hyrum, mode A:** stable — the paths, operation and argument names, the envelope's four keys,
the status codes and their `code` words, the `cic_api_` prefix, `api:` authors; not stable — reply wording (which may
name a `cicada_…` tool; `llms.txt` maps each to its operation), `data`'s shape, the documents' prose, the rate limits.
